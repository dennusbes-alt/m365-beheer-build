"""Contract samenstellen op basis van de offertepagina van Justdata (https://justdata.vibeweb.nl/offerte).

- Prijsmodel: gelezen uit de openbare code van de offertepagina (het object met setupCosts, base, perUser, perServer, extraVeilig,
  extraVeiligPlus, dmarcProtection, m365Licenses). Geen sleutels of database van de site: alleen wat de pagina zelf publiceert.
  1 uur in het geheugen; laatst gelezen versie gedeeld bewaard ('prijslijst') als terugval, daarna de ingebouwde standaard.
- Berekening is dezelfde als op de pagina: staffel klein (1-10) / middel (11-50) / groot (51-150) met minimum aantal gebruikers
  per staffel; 1-2 gebruikers = organisatieprijs naar rato; Extra Veilig(++) tot 4 gebruikers met het xsmall-organisatietarief;
  EasyDMARC alleen bij het basispakket; setup = setupkosten per gebruiker (per niveau) + DMARC-setup; licenties per maand.
- Contract (`sa.contract.samenstellen`): Recurring Service 'Full Service - Klantnaam' als standaardcontract, setupFee = setup,
  per onderdeel een Autotask-dienst (Service; ontbreekt die, dan maakt de app hem aan met een vaste naam) met aantal en prijs,
  after hours / emergency uitgesloten. NIET getest met een echte Autotask (Services aanmaken, aantallen via
  ContractServiceAdjustments).
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import requests

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_sales

log = logging.getLogger('m365beheer')
SITE = 'https://justdata.vibeweb.nl'
_S = requests.Session()
_CACHE: dict = {}
_lock = threading.Lock()

# Stand van de offertepagina op 28-11-2026 (terugval als de pagina niet te lezen is)
STANDAARD = {
    'setupCosts': {'none': 100, 'extra': 150, 'extraPlus': 175},
    'dmarcProtection': {'monthly': 29, 'setup': 385, 'extraDomain': 19.5},
    'tiers': {'small': {'min': 1, 'max': 10, 'minUsers': 3}, 'medium': {'min': 11, 'max': 50, 'minUsers': 11}, 'large': {'min': 51, 'max': 150, 'minUsers': 51}},
    'base': {'small': 90, 'medium': 179, 'large': 299}, 'perUser': {'small': 37.5, 'medium': 36, 'large': 35}, 'perServer': {'base': 69},
    'extraVeilig': {'perOrg': {'xsmall': 65, 'small': 159, 'medium': 199, 'large': 259}, 'perUser': 19, 'perServer': 49},
    'extraVeiligPlus': {'perOrg': {'xsmall': 149, 'small': 369, 'medium': 445, 'large': 799}, 'perUser': 39, 'perServer': 65},
    'm365Licenses': {
        'businessPremium': {'name': 'Microsoft Business Premium', 'yearly': {'perYear': 247.21, 'perMonth': 21.65}, 'flexible': {'perMonth': 24.75}},
        'businessStandard': {'name': 'Microsoft Business Standard', 'yearly': {'perYear': 140.4, 'perMonth': 12.5}, 'flexible': {'perMonth': 14.25}},
        'businessBasic': {'name': 'Microsoft Business Basic', 'yearly': {'perYear': 67.2, 'perMonth': 5.9}, 'flexible': {'perMonth': 6.75}},
        'exchangeP1': {'name': 'Microsoft Exchange Online P1', 'yearly': {'perYear': 44.4, 'perMonth': 3.9}, 'flexible': {'perMonth': 4.5}},
        'exchangeP2': {'name': 'Microsoft Exchange Online P2', 'yearly': {'perYear': 90, 'perMonth': 7.88}, 'flexible': {'perMonth': 9}},
        'copilot': {'name': 'Microsoft 365 Copilot', 'yearly': {'perYear': 337.2, 'perMonth': 28.1}, 'flexible': {'perMonth': 29.51}}},
}
NIVEAUS = {'none': 'Basis pakket', 'extra': 'Extra Veilig', 'extraPlus': 'Extra Veilig++'}
# Het pakket staat in Autotask als Service Bundle met de diensten van dat pakket eronder; aantal = gebruikers
BUNDEL = {'none': 'Basis', 'extra': 'Extra Veilig', 'extraPlus': 'Extra Veilig++'}   # namen zoals op de offertepagina
# Eerdere namen van de app: zo'n bundel wordt hernoemd naar de juiste naam (nooit dubbel aanmaken)
BUNDEL_OUD = {'none': ['Pakket Basis', 'Basis pakket'], 'extra': ['Pakket Veilig'], 'extraPlus': ['Pakket Extra Veilig', 'Pakket Extra Veilig++', 'Extra Veilig ++']}
INBEGREPEN = {
    'none': {'org': ['Beheer & monitoring netwerkcomponenten', 'Documentatiesysteem', 'Jaarlijks basis alignement (Security)', 'Audit: Secure7',
                     'Back-up controle/strategie', 'Rapportage', 'Opvolging alerts'],
             'user': ['Monitoring desktop/notebook', 'Installatie (Microsoft) updates', 'Software t.b.v. remote ondersteuning', 'Antivirus & anti-malware',
                      'Endpoint Detection & Response (EDR)', 'Ransomware detection', 'All-in support']},
    'extra': {'org': ['Beheer Microsoft 365 Intune/Teams/SharePoint', 'SPF, DKIM en DMARC monitoring', 'Jaarlijks alignement t.b.v. NIS2, ISO, AVG'],
              'user': ['SaaS Alerts', 'Security Awareness training', 'BitLocker audit', 'Windows policy audit'],
              'server': ['Endpoint Detection and Response', 'Vulnerability scanner']},
    'extraPlus': {'org': ['Beheer Microsoft 365 Intune/Teams/SharePoint', 'SPF, DKIM en DMARC monitoring', 'Jaarlijks alignement t.b.v. NIS2, ISO, AVG',
                          'Managed UniFi Ultimate Firewall', 'Managed SOC', 'Jaarlijkse netwerk-pentest'],
                  'user': ['SaaS Alerts', 'Security Awareness training', 'BitLocker audit', 'Windows policy audit', 'Managed SOC (user focus)', 'Password manager'],
                  'server': ['Endpoint Detection and Response', 'Vulnerability scanner', 'Managed SOC']},
}


# ---------------------------------------------------------------- prijsmodel van de offertepagina
def _js_object(tekst: str, start: int) -> dict:
    """Object-literal uit geminificeerde JavaScript ({setupCosts:{none:100,...},...}) naar een dict."""
    diepte, i = 0, start
    in_str = None
    while i < len(tekst):
        ch = tekst[i]
        if in_str:
            if ch == '\\':
                i += 2
                continue
            if ch == in_str:
                in_str = None
        elif ch in '"\'':
            in_str = ch
        elif ch == '{':
            diepte += 1
        elif ch == '}':
            diepte -= 1
            if diepte == 0:
                break
        i += 1
    js = tekst[start:i + 1]
    js = re.sub(r'([{,])\s*([A-Za-z_$][\w$]*)\s*:', r'\1"\2":', js)       # sleutels tussen aanhalingstekens
    js = re.sub(r'(?<=[:\[,])\s*\.(\d)', r'0.\1', js)                       # .5 -> 0.5
    js = js.replace('!0', 'true').replace('!1', 'false')
    return json.loads(js)


def _van_site() -> dict:
    r = _S.get(f'{SITE}/offerte', timeout=15)
    r.raise_for_status()
    idx = re.search(r'/assets/index-[\w-]+\.js', r.text)
    if not idx:
        raise ValueError('index-script niet gevonden')
    j = _S.get(SITE + idx.group(0), timeout=20).text
    off = re.search(r'assets/Offerte-[\w-]+\.js', j)
    if not off:
        raise ValueError('offerte-script niet gevonden')
    code = _S.get(f'{SITE}/{off.group(0)}', timeout=20).text
    pos = code.find('{setupCosts:')
    if pos < 0:
        raise ValueError('prijsobject niet gevonden')
    m = _js_object(code, pos)
    for k in ('base', 'perUser', 'perServer', 'extraVeilig', 'extraVeiligPlus', 'm365Licenses', 'setupCosts', 'dmarcProtection', 'tiers'):
        if k not in m:
            raise ValueError(f'onderdeel {k} ontbreekt')
    return m


def model(vers: bool = False) -> tuple[dict, str]:
    """(prijsmodel, bron): 'site' (net gelezen), 'bewaard' (laatst gelezen) of 'standaard'."""
    with _lock:
        item = _CACHE.get('m')
        if item and not vers and time.time() - item[0] < 3600:
            return _met_pax8(item[1], item[2])
        try:
            m, bron = _van_site(), 'site'
            try:
                if GEDEELD.lees_raw('prijslijst', 3600) != json.dumps(m, sort_keys=True):
                    GEDEELD.schrijf_raw('prijslijst', json.dumps(m, sort_keys=True))
            except Exception:  # noqa: BLE001 - bewaren is een extraatje
                pass
        except Exception as e:  # noqa: BLE001
            log.info('Prijzen offertepagina niet gelezen (%s); terugval', e)
            try:
                w = GEDEELD.lees_raw('prijslijst', 86400)
                m, bron = (json.loads(w), 'bewaard') if w else (STANDAARD, 'standaard')
            except Exception:  # noqa: BLE001
                m, bron = STANDAARD, 'standaard'
        _CACHE['m'] = (time.time(), m, bron)
        return _met_pax8(m, bron)


def _met_pax8(m: dict, bron: str) -> tuple[dict, str]:
    """Microsoft 365-licenties met de actuele Pax8-prijzen (maand, jaar maandelijks, jaar vooraf); elke keer uit de Pax8-caches."""
    try:
        from .h_pax8 import licentieprijzen
        m2 = licentieprijzen(m)
        if any(v.get('pax8') for v in (m2.get('m365Licenses') or {}).values()):
            return m2, bron + ' + Pax8'
    except Exception as e:  # noqa: BLE001
        log.info('Pax8-licentieprijzen: %s', e)
    return m, bron


# ---------------------------------------------------------------- berekening (zoals de offertepagina)
def _staffel(n: int) -> str:
    return 'small' if n <= 10 else 'medium' if n <= 50 else 'large'


def bereken(m: dict, cfg: dict) -> dict:
    n = max(1, int(cfg.get('users') or 1))
    servers = max(0, int(cfg.get('servers') or 0)) if cfg.get('hasServers') else 0
    niveau = cfg.get('level') if cfg.get('level') in NIVEAUS else 'none'
    st = _staffel(n)
    klein = n <= 2
    teller = n if klein else max(n, int(m['tiers'][st]['minUsers']))   # minimum aantal gebruikers per staffel
    regels = []
    pakket = cfg.get('pakket', True) is not False   # False = geen pakket: Time & Materials (uurtje factuurtje) + losse diensten

    def regel(sleutel, naam, aantal, prijs, eenheid, **extra):
        if aantal and prijs:
            regels.append({'key': sleutel, 'name': naam, 'qty': aantal, 'price': round(float(prijs), 2), 'unit': eenheid,
                           'amount': round(float(prijs) * aantal, 2), **extra})   # extra period='year': jaarprijs (jaar-jaar), telt niet in het maandbedrag
    if not pakket:
        niveau = 'geen'
    org = m['base']['small'] / 3 * n if klein else m['base'][st]
    if not pakket:
        org = 0
    regel('base.org', 'Basis pakket - per organisatie', 1, org, 'organisatie')
    if pakket:
        regel('base.user', 'Basis pakket - per gebruiker', teller, m['perUser'][st], 'gebruiker')
        regel('base.server', 'Basis pakket - per server', servers, m['perServer']['base'], 'server')
    if niveau in ('extra', 'extraPlus'):
        p = m['extraVeilig'] if niveau == 'extra' else m['extraVeiligPlus']
        naam = NIVEAUS[niveau]
        po = p['perOrg']['xsmall'] if n <= 4 and p['perOrg'].get('xsmall') is not None else p['perOrg'][st]
        regel(f'{niveau}.org', f'{naam} - per organisatie', 1, po, 'organisatie')
        regel(f'{niveau}.user', f'{naam} - per gebruiker', teller, p['perUser'], 'gebruiker')
        regel(f'{niveau}.server', f'{naam} - per server', servers, p['perServer'], 'server')
    dmarc_setup = 0
    if niveau in ('none', 'geen') and cfg.get('dmarc'):
        dom = max(1, int(cfg.get('domains') or 1))
        regel('dmarc.first', 'EasyDMARC - eerste domein', 1, m['dmarcProtection']['monthly'], 'domein')
        regel('dmarc.extra', 'EasyDMARC - extra domein', dom - 1, m['dmarcProtection']['extraDomain'], 'domein')
        dmarc_setup = float(m['dmarcProtection']['setup'])
    for k, lic in (m.get('m365Licenses') or {}).items():
        sel = (cfg.get('licenses') or {}).get(k) or {}
        regel(f'lic.{k}.year', f"{lic['name']} (jaarcommitment)", int(sel.get('yearly') or 0), lic['yearly']['perMonth'], 'licentie')
        regel(f'lic.{k}.flex', f"{lic['name']} (maandelijks opzegbaar)", int(sel.get('flexible') or 0), lic['flexible']['perMonth'], 'licentie')
        if lic.get('upfront'):   # jaarcontract, jaarlijks vooraf betaald (alleen met Pax8-prijzen)
            regel(f'lic.{k}.upfront', f"{lic['name']} (jaarcommitment, jaarlijks vooraf)", int(sel.get('upfront') or 0), lic['upfront']['perYear'], 'licentie', period='year')
    for x in cfg.get('pax8') or []:   # licenties = de Pax8-diensten in Autotask (product + termijn), elk een eigen service op het contract
        try:
            regel(f"lic.px.{int(x['serviceId'])}", str(x.get('name') or '')[:150], int(x.get('qty') or 0), float(x.get('price') or 0), 'licentie', serviceId=int(x['serviceId']),
                  **({'period': 'year'} if x.get('term') == 'yearUpfront' else {}))
        except (KeyError, TypeError, ValueError):
            continue
    try:   # eigen abonnementen (v2.105): {key: aantal} of {key: {qty, price}}; elk een losse dienst op het standaardcontract
        from .h_abonnementen import lijst as _abo
        for a in _abo():
            w = (cfg.get('abonnementen') or {}).get(a['key'])
            n_, p_ = (w.get('qty'), w.get('price')) if isinstance(w, dict) else (w, None)
            regel(f"abo.{a['key']}", a['name'], int(n_ or 0), float(p_ if p_ not in (None, '') else a['price']), a.get('unit') or 'stuk', aboKey=a['key'])
    except Exception as e:  # noqa: BLE001 - zonder abonnementenlijst gewoon verder
        log.info('Abonnementen in de berekening: %s', e)
    for x in cfg.get('services') or []:   # losse diensten uit Autotask (bijv. back-up, firewallbeheer), aantal x prijs
        try:
            regel(f"svc.{int(x['id'])}", str(x.get('name') or '')[:150], int(x.get('qty') or 0), float(x.get('price') or 0), 'stuk', serviceId=int(x['id']))
        except (KeyError, TypeError, ValueError):
            continue
    per_gebr = float(m['setupCosts'][niveau]) if pakket else 0.0
    setup = round(per_gebr * n + dmarc_setup, 2)
    return {'lines': regels, 'monthly': round(sum(r['amount'] for r in regels if r.get('period') != 'year'), 2),
            'yearly': round(sum(r['amount'] for r in regels if r.get('period') == 'year'), 2), 'setup': setup, 'setupPerUser': per_gebr,
            'dmarcSetup': dmarc_setup, 'tier': st, 'countedUsers': teller, 'level': niveau, 'levelName': NIVEAUS.get(niveau, 'Geen pakket'),
            'bundle': BUNDEL.get(niveau) if pakket else None, 'pakket': pakket}


@api('sa.prijzen')
def sa_prijzen(c: Ctx, b: dict) -> dict:
    """Prijsmodel + berekening voor een samenstelling (voor de samensteller)."""
    _zet_auth(c)
    m, bron = model(bool(b.get('fresh')))
    try:
        from .h_abonnementen import lijst as _abo
        abonnementen = [{k: x.get(k) for k in ('key', 'name', 'unit', 'unitLabel', 'price', 'note')} for x in _abo()]
    except Exception:  # noqa: BLE001
        abonnementen = []
    return {'source': bron, 'site': f'{SITE}/offerte', 'levels': NIVEAUS, 'included': INBEGREPEN, 'subscriptions': abonnementen,
            'licenses': {k: {'name': v['name'], 'year': v['yearly']['perMonth'], 'flex': v['flexible']['perMonth'], 'upfront': (v.get('upfront') or {}).get('perYear'), 'pax8': v.get('pax8')} for k, v in m['m365Licenses'].items()},
            'calc': _met_kaseya(bereken(m, b.get('cfg') or {}), b.get('cfg') or {})}


def _met_kaseya(calc: dict, cfg: dict) -> dict:
    """Kaseya-inkoop per maand van het gekozen pakket en de marge (alleen informatie voor Justdata, niet op de offerte)."""
    try:
        from .h_kaseya import kosten
        if calc.get('pakket'):
            k = kosten(calc['level'], calc['countedUsers'], max(0, int(cfg.get('servers') or 0)) if cfg.get('hasServers') else 0)
            pakket = sum(r['amount'] for r in calc['lines'] if r['key'].split('.')[0] in ('base', 'extra', 'extraPlus'))
            if k['lines'] or k['missing']:
                calc['kaseya'] = {**k, 'packageMonthly': round(pakket, 2), 'margin': round(pakket - k['total'], 2)}
    except Exception as e:  # noqa: BLE001
        log.info('Kaseya-inkoop: %s', e)
    return calc


# ---------------------------------------------------------------- contract in Autotask
_WERKSOORT: dict = {}


def _werksoort(at):
    """Werksoort (billingCodeID) voor nieuwe diensten en Service Bundles (Autotask eist die): de werksoort van bestaande actieve
    diensten, anders een actieve werksoort van een recurring/service-soort. 1 uur onthouden."""
    import time as _t
    if _WERKSOORT.get('at') and _t.time() - _WERKSOORT['at'] < 3600:
        return _WERKSOORT['id']
    code = None
    try:
        r = at.query('Services', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'billingCodeID'], 50)
        tel: dict = {}
        for x in r:
            if x.get('billingCodeID'):
                tel[x['billingCodeID']] = tel.get(x['billingCodeID'], 0) + 1
        code = max(tel, key=tel.get) if tel else None
    except ApiFout as e:
        log.info('Werksoort van diensten: %s', e)
    if code is None:
        from .h_sales import getal
        try:
            soort = next((getal(p['value']) for p in at.picklists('BillingCodes').get('useType', []) if re.search(r'recurring|service|dienst', str(p.get('label') or ''), re.I)), None)
            if soort is not None:
                cr = at.query('BillingCodes', [{'op': 'eq', 'field': 'useType', 'value': soort}, {'op': 'eq', 'field': 'isActive', 'value': True}], ['id'], 1)
                code = cr[0]['id'] if cr else None
        except ApiFout as e:
            log.info('Werksoort zoeken: %s', e)
    _WERKSOORT.update(at=_t.time(), id=code)
    log.info('Werksoort voor nieuwe diensten/pakketten: %s', code)
    return code


def _dienst(at, regel: dict, cache: dict) -> int:
    """Autotask-dienst (Service) met de vaste naam van dit onderdeel; ontbreekt hij, dan aanmaken."""
    naam = regel['name'][:150]
    if naam in cache:
        return cache[naam]
    r = at.query('Services', [{'op': 'eq', 'field': 'name', 'value': naam}], ['id', 'isActive'], 5)
    r = [x for x in r if x.get('isActive') is not False]   # een inactieve dienst kan niet op een contract
    if r:
        cache[naam] = r[0]['id']
        return r[0]['id']
    from .h_contracten import _label
    periode = (_label(at, 'Services', 'periodType', r'year|annual|jaar') if regel.get('period') == 'year' else None) or _label(at, 'Services', 'periodType', r'month|maand')
    code = _werksoort(at)
    body = {'name': naam, 'description': f"Per {regel['unit']}", 'unitPrice': regel['price'], 'unitCost': 0,
            'periodType': periode, 'isActive': True, 'billingCodeID': code}
    res = at.req('POST', 'Services', {k: v for k, v in body.items() if v is not None})
    sid = (res or {}).get('itemId')
    if not sid:
        raise ApiFout(f'Dienst {naam} niet aangemaakt.')
    log.info('Autotask-dienst aangemaakt: %s', naam)
    cache[naam] = sid
    return sid


def _bundel(at, naam: str, diensten: list[int], prijs: float) -> int:
    """Service Bundle met deze naam (bijv. 'Basis'); ontbreekt hij, dan aanmaken. De diensten van het pakket hangen eronder
    (ServiceBundleServices); ontbrekende diensten worden toegevoegd. Prijs op het contract = adjustedPrice per gebruiker."""
    from .h_contracten import _label, _post_kind
    r = at.query('ServiceBundles', [{'op': 'eq', 'field': 'name', 'value': naam}], ['id'], 1)
    niveau = next((k for k, v in BUNDEL.items() if v == naam), None)
    if not r and niveau:   # bundel met een oude naam van de app: hernoemen
        for oud in BUNDEL_OUD.get(niveau, []):
            o = at.query('ServiceBundles', [{'op': 'eq', 'field': 'name', 'value': oud}], ['id'], 1)
            if o:
                try:
                    at.req('PATCH', 'ServiceBundles', {'id': o[0]['id'], 'name': naam})
                    log.info('Service Bundle %s hernoemd naar %s', oud, naam)
                    r = o
                    break
                except ApiFout as e:
                    log.info('Service Bundle %s hernoemen: %s', oud, e)
    if r:
        bid = r[0]['id']
    else:
        res = at.req('POST', 'ServiceBundles', {k: v for k, v in {'name': naam, 'description': 'Pakket van Justdata (offertemodel), per gebruiker per maand',
                                                                    'unitPrice': round(prijs, 2), 'unitCost': 0, 'isActive': True, 'billingCodeID': _werksoort(at),
                                                                    'periodType': _label(at, 'ServiceBundles', 'periodType', r'month|maand') or
                                                                    _label(at, 'Services', 'periodType', r'month|maand')}.items() if v is not None})
        bid = (res or {}).get('itemId')
        if not bid:
            raise ApiFout(f'Service Bundle {naam} niet aangemaakt.')
        log.info('Autotask Service Bundle aangemaakt: %s', naam)
    try:
        al = {x.get('serviceID') for x in at.query('ServiceBundleServices', [{'op': 'eq', 'field': 'serviceBundleID', 'value': bid}], ['serviceID'], 200)}
    except ApiFout:
        al = set()
    for sid in diensten:
        if sid not in al:
            try:
                _post_kind(at, 'ServiceBundles', bid, 'Services', 'ServiceBundleServices', {'serviceBundleID': bid, 'serviceID': sid})
            except ApiFout as e:
                log.info('Dienst %s aan bundel %s: %s', sid, naam, e)
    return bid


_PAKKETTEN: dict = {}


def pakketten(at) -> list[dict]:
    """De drie pakketten van Justdata als Service Bundle (Basis, Extra Veilig, Extra Veilig++). Eén opvraging op naam; ontbreekt
    er een, dan wordt hij één keer aangemaakt met de diensten van dat pakket (prijs per gebruiker volgens het offertemodel).
    Gelukt: 1 uur onthouden; mislukt: 15 min (dan niet bij elke opening opnieuw proberen; fout in `pakket_fout()`)."""
    import time as _t
    if _PAKKETTEN.get('at') and _t.time() - _PAKKETTEN['at'] < (900 if _PAKKETTEN.get('fout') else 3600):
        return _PAKKETTEN['lijst']
    namen = list(BUNDEL.values())
    try:
        bestaat = {x.get('name'): x for x in at.query('ServiceBundles', [{'op': 'in', 'field': 'name', 'value': namen}], ['id', 'name', 'unitPrice', 'isActive'], 20)}
    except ApiFout as e:
        log.info('Pakketten opzoeken: %s', e)
        bestaat = {}
    uit, fout, cache = [], '', {}
    m = None
    for niveau, naam in BUNDEL.items():
        x = bestaat.get(naam)
        if x:
            uit.append({'id': x['id'], 'name': naam, 'price': x.get('unitPrice'), 'level': niveau})
            continue
        try:
            if m is None:
                m, _ = model()
            calc = bereken(m, {'users': 5, 'servers': 1, 'hasServers': True, 'level': niveau, 'pakket': True})
            regels = [r for r in calc['lines'] if r['key'].split('.')[0] in ('base', 'extra', 'extraPlus')]
            per = round(sum(r['amount'] for r in regels if not r['key'].endswith('.server')) / 5, 2)
            bid = _bundel(at, naam, [_dienst(at, r, cache) for r in regels], per)
            uit.append({'id': bid, 'name': naam, 'price': per, 'level': niveau})
        except ApiFout as e:
            fout = f'{naam}: {str(e)[:160]}'
            log.info('Pakket %s klaarzetten in Autotask: %s', naam, e)
    _PAKKETTEN.update(at=_t.time(), lijst=uit, fout=fout)
    return uit


def pakket_fout() -> str:
    return _PAKKETTEN.get('fout') or ''


def _rollen_l1_l2(at) -> dict:
    """Autotask-rollen voor Level 1 en Level 2 support (op naam), voor de uurtarieven van een Time & Materials-contract."""
    uit = {}
    try:
        for r in at.query('Roles', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name', 'hourlyRate'], 200):
            n = str(r.get('name') or '')
            if re.search(r'(level|niveau|tier|lijn)\s*(1|i)\b|\bl1\b|eerste\s*lijn', n, re.I):
                uit.setdefault('l1', r)
            elif re.search(r'(level|niveau|tier|lijn)\s*(2|ii)\b|\bl2\b|tweede\s*lijn', n, re.I):
                uit.setdefault('l2', r)
    except ApiFout as e:
        log.info('Rollen L1/L2: %s', e)
    return uit


def _diensten_op_contract(at, cid: int, regels: list[dict], start: datetime, fouten: list, cache: dict) -> int:
    """Losse diensten op een Recurring Service-contract, elk met aantal (een nieuwe regel begint in Autotask met 0 eenheden)."""
    from .h_contracten import _iso, _post_kind
    gelukt = 0
    for regel in regels:
        try:
            if regel.get('serviceId'):
                sid = regel['serviceId']
            elif regel.get('aboKey'):   # eigen abonnement: de vaste dienst (met inkoop) van Instellingen > Abonnementen
                from .h_abonnementen import dienst_voor
                sid = dienst_voor(at, regel['aboKey'])
            else:
                sid = _dienst(at, regel, cache)
            _post_kind(at, 'Contracts', cid, 'Services', 'ContractServices', {'contractID': cid, 'serviceID': sid, 'adjustedPrice': regel['price'],
                                                                              'invoiceDescription': regel['name'][:1000]})
            try:
                at.req('POST', 'ContractServiceAdjustments', {'contractID': cid, 'serviceID': sid, 'effectiveDate': _iso(start), 'unitChange': regel['qty'],
                                                              'adjustedUnitPrice': regel['price']})
            except ApiFout as e:
                fouten.append(f"{regel['name']}: aantal {regel['qty']} niet gezet ({str(e)[:100]}); controleer in Autotask")
            gelukt += 1
        except ApiFout as e:
            fouten.append(f"{regel['name']}: {str(e)[:140]}")
    return gelukt


def _contract(at, company: int, naam: str, soort_: str, start: datetime, maanden: int, standaard: bool, setup: float, omschrijving: str) -> int:
    from .h_contracten import _actief, _iso, _label, eis_klant, soort
    eis_klant(at, company)
    typ = _label(at, 'Contracts', 'contractType', r'time\s*(and|&)\s*material|t\s*&\s*m', 1) if soort_ == 'tm' else soort(at, 'full')
    body = {'companyID': company, 'contractName': naam[:100], 'contractType': typ, 'status': _actief(at),
            'startDate': _iso(start), 'endDate': _iso(start + timedelta(days=round(30.44 * maanden)) - timedelta(days=1)), 'isDefaultContract': standaard,
            'timeReportingRequiresStartAndStopTimes': 0, 'description': omschrijving[:2000]}
    if soort_ != 'tm':
        body.update(setupFee=setup, contractPeriodType=_label(at, 'Contracts', 'contractPeriodType', r'month|maand'))
    else:   # Autotask eist bij Time & Materials een schatting (zelftest 01-12-2026)
        body.update(estimatedRevenue=0, estimatedCost=0, estimatedHours=0)
    r = at.req('POST', 'Contracts', {k: v for k, v in body.items() if v is not None})
    cid = (r or {}).get('itemId')
    if not cid:
        raise ApiFout('Autotask gaf geen contractnummer terug.')
    return cid


@api('sa.diensten')
def sa_diensten(c: Ctx, b: dict) -> dict:
    """Actieve Autotask-diensten (Services) om los af te nemen, bijv. alleen EasyDMARC of back-up."""
    from . import h_autotask as A
    _zet_auth(c)
    from .h_kaseya import is_pakketonderdeel, service_ids
    from .h_pax8 import _koppeling, _licentieachtig, _sleutels, app_dienst
    r = A._at().query('Services', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name', 'unitPrice'], 2000, 2000)
    gekoppeld = {int(s) for s in _koppeling()['services']} if _sleutels() else set()
    kaseya = service_ids()
    # licenties kies je bij 'Licenties' (Pax8); hier de overige diensten, Kaseya-producten en geen losse onzinlicenties of pakketonderdelen
    lijst = [x for x in r if not is_pakketonderdeel(x.get('name')) and x['id'] not in gekoppeld
             and (x['id'] in kaseya or not _licentieachtig(x.get('name') or '') or (not _sleutels() and app_dienst(x.get('name'))))]
    return {'services': sorted([{'id': x['id'], 'name': x.get('name') or '', 'price': x.get('unitPrice') or 0, 'kaseya': x['id'] in kaseya} for x in lijst],
                               key=lambda x: (not x['kaseya'], x['name'].lower()))}


@api('sa.contract.samenstellen')
def sa_contract_samenstellen(c: Ctx, b: dict) -> dict:
    """{companyId, companyName?, cfg, start, months}.
    Met pakket (cfg.pakket niet False): Recurring Service 'Full Service - Klantnaam' (standaardcontract) met het pakket als Service Bundle
    ('Basis' / 'Extra Veilig' / 'Extra Veilig++', aantal = gebruikers, prijs per gebruiker = pakketbedrag / gebruikers) en
    licenties en losse diensten als losse services met hun aantal; after hours / emergency uitgesloten.
    Zonder pakket: Time & Materials-contract 'Time & Materials - Klantnaam' (standaardcontract, uurtje factuurtje, tarieven L1/L2 als
    contracttarief) en, als er losse diensten zijn (bijv. alleen EasyDMARC, of EasyDMARC + Business Premium), een apart
    Recurring Service-contract 'Diensten - Klantnaam' (geen standaardcontract) met die diensten."""
    from . import h_autotask as A
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Contracten maken doen sales en de directie.')
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies de klant.')
    company = int(b['companyId'])
    m, bron = model()
    cfg = b.get('cfg') or {}
    calc = bereken(m, cfg)
    at = A._at()
    return maak_contracten(c, at, company, str(b.get('companyName') or ''), calc, cfg, bron, b)


def maak_contracten(c: Ctx, at, company: int, naam_klant: str, calc: dict, cfg: dict, bron: str, b: dict, herkomst: str = '') -> dict:
    """Contract(en) in Autotask volgens een berekening (samensteller of offerte): Full Service met pakket (Service Bundle) + losse diensten,
    of Time & Materials + 'Diensten - klant'. b: {start, months, default, name}. Elk nieuw contract komt bij de maandwijzigingen voor Exact
    (Ready to Invoice-ticket 'Nieuw contract')."""
    from .h_contracten import _iso, _post_kind, buiten_uren_codes
    klant = (at.req('GET', f'Companies/{company}').get('item') or {}).get('companyName') or naam_klant.strip()
    start = datetime.fromisoformat(str(b.get('start') or datetime.now().strftime('%Y-%m-01'))[:10]).replace(tzinfo=timezone.utc)
    maanden = max(1, int(b.get('months') or 12))
    std = bool(b.get('default', True))   # wordt dit het standaardcontract van de servicedesk (nieuwe tickets en tijd)?
    eigen_naam = str(b.get('name') or '').strip()[:100]
    n = max(1, int(cfg.get('users') or calc.get('countedUsers') or 1))
    fouten, cache, gemaakt, uitgesloten = [], {}, [], []
    pakketregels = [r for r in calc['lines'] if r['key'].split('.')[0] in ('base', 'extra', 'extraPlus')]
    losse = [r for r in calc['lines'] if r not in pakketregels]
    if calc['pakket']:
        if not pakketregels:
            raise ApiFout('Er staat geen pakket in het contract.')
        oms = (f"{calc['bundle']}, {n} gebruiker(s). {herkomst or f'Samengesteld volgens {SITE}/offerte (prijzen: {bron}).'} Maandbedrag € {calc['monthly']:.2f}{(' + per jaar vooraf € ' + format(calc['yearly'], '.2f')) if calc.get('yearly') else ''}, "
               f"setup € {calc['setup']:.2f}.")
        naam = eigen_naam or f'Full Service - {klant}'.strip(' -')
        cid = _contract(at, company, naam, 'full', start, maanden, std, calc['setup'], oms)
        gemaakt.append({'id': cid, 'name': naam, 'kind': 'full', 'default': std})
        totaal = sum(r['amount'] for r in pakketregels)
        per_gebruiker = round(totaal / n, 2)   # pakket per gebruiker (organisatie- en serverdelen erin verrekend)
        try:
            diensten = [_dienst(at, r, cache) for r in pakketregels]
            from .h_kaseya import producten as _kaseya   # Kaseya-producten van dit pakket horen ook onder de bundel
            diensten += [int(p['serviceId']) for p in _kaseya() if calc['level'] in (p.get('packages') or []) and p.get('serviceId')]
            bid = _bundel(at, calc['bundle'], diensten, per_gebruiker)
            _post_kind(at, 'Contracts', cid, 'ServiceBundles', 'ContractServiceBundles', {'contractID': cid, 'serviceBundleID': bid, 'adjustedPrice': per_gebruiker})
            at.req('POST', 'ContractServiceBundleAdjustments', {'contractID': cid, 'serviceBundleID': bid, 'effectiveDate': _iso(start), 'unitChange': n,
                                                                'adjustedUnitPrice': per_gebruiker})
        except ApiFout as e:
            fouten.append(f"{calc['bundle']}: {str(e)[:160]}")
        _diensten_op_contract(at, cid, losse, start, fouten, cache)
        tarieven_op_contract(at, cid, fouten)   # L1 75 / L2 127,50 ook op Full Service (uitgesloten werk); uren binnen het contract worden nooit gefactureerd
        for code in buiten_uren_codes(at):
            try:
                _post_kind(at, 'Contracts', cid, 'ExclusionBillingCodes', 'ContractExclusionBillingCodes', {'contractID': cid, 'billingCodeID': code['id']})
                uitgesloten.append(code['name'])
            except ApiFout as e:
                fouten.append(f"uitsluiten {code['name']}: {str(e)[:100]}")
    else:
        naam = eigen_naam or f'Time & Materials - {klant}'.strip(' -')
        tm = _contract(at, company, naam, 'tm', start, maanden, std, 0,
                       'Geen pakket: ondersteuning op basis van nacalculatie (uurtje factuurtje), tarief Level 1 en Level 2 support.')
        gemaakt.append({'id': tm, 'name': naam, 'kind': 'tm', 'default': std})
        tarieven_op_contract(at, tm, fouten)
        if losse:
            cid = _contract(at, company, f'Diensten - {klant}'.strip(' -'), 'full', start, maanden, False, calc['setup'],
                            f"Losse diensten: {', '.join(r['name'] for r in losse)}. Maandbedrag € {calc['monthly']:.2f}{(' + per jaar vooraf € ' + format(calc['yearly'], '.2f')) if calc.get('yearly') else ''}.")
            gemaakt.append({'id': cid, 'name': f'Diensten - {klant}', 'kind': 'services'})
            _diensten_op_contract(at, cid, losse, start, fouten, cache)
    from .h_contracten import enig_standaard
    if std:
        enig_standaard(at, company, gemaakt[0]['id'], fouten)
    from .h_afwijkingen import muteer
    rij = {'company': company, 'cfg': cfg, 'monthly': calc['monthly'], 'setup': calc['setup'], 'source': bron, 'at': datetime.now().isoformat(timespec='minutes')}
    try:
        muteer('contract-samenstelling', lambda d: d.update({str(x['id']): rij for x in gemaakt}))
    except ApiFout as e:   # de contracten staan al in Autotask: geen fout die tot een tweede contract leidt
        log.info('Samenstelling van contract %s niet bewaard: %s', gemaakt[0]['id'], e)
    from .h_wijzigingen import los   # nieuw contract: moet in Exact (Facturatie > Abonnementswijzigingen, Ready to Invoice-ticket)
    regels_tekst = '; '.join(f"{r['qty']}x {r['name']}" for r in calc['lines'])
    los(at, company, klant, 'contract', f"Nieuw contract: {', '.join(x['name'] for x in gemaakt)}; € {calc['monthly']:.2f} per maand"
        + (f" + € {calc['yearly']:.2f} per jaar" if calc.get('yearly') else '') + (f", eenmalig/setup € {calc['setup']:.2f}" if calc['setup'] else '')
        + (f". Regels: {regels_tekst}" if regels_tekst else ''), 0, contract=gemaakt[0]['name'], source='contract')
    c.L(f"Contract(en) voor {klant}: {', '.join(x['name'] for x in gemaakt)}; € {calc['monthly']:.2f} per maand" + (f", setup € {calc['setup']:.2f}" if calc['setup'] else '') + '.')
    return {'contract': gemaakt[0], 'contracts': gemaakt, 'calc': calc, 'excluded': uitgesloten, 'errors': fouten}


# Vaste tarieven van Justdata (excl. btw), op ELK nieuw contract (Full Service en Time & Materials): Level 1 support EUR 75,
# Level 2 support EUR 127,50. Bij Full Service vallen de uren binnen het contract (nooit gefactureerd); de tarieven gelden daar
# voor uitgesloten werk (after hours / spoed). Time & Materials en tickets zonder contract: uurtje factuurtje tegen deze tarieven.
TARIEF_VAST = {'l1': 75.0, 'l2': 127.5}


def tarieven_op_contract(at, cid: int, fouten: list | None = None) -> None:
    """Contracttarieven per rol (v2.79, h_tarieven): Level 2 EUR 127,50, iedereen anders EUR 75. Alleen Time & Materials / vaste prijs
    (Autotask staat ContractRates niet toe op Recurring Service of Block Hours)."""
    from .h_tarieven import contract_tarieven
    try:
        typ = str(((at.req('GET', f'Contracts/{int(cid)}') or {}).get('item') or {}).get('contractType'))
        label = next((str(p.get('label') or '') for p in at.picklists('Contracts').get('contractType', []) if str(p.get('value')) == typ), '')
        if re.search(r'recurring|block|blok|terugkerend', label, re.I):
            return
        from .h_tarieven import EIGEN_TARIEF
        if EIGEN_TARIEF.search(str(((at.req('GET', f'Contracts/{int(cid)}') or {}).get('item') or {}).get('contractName') or '')):
            return   # after hours / spoed: eigen tarieven
        contract_tarieven(at, int(cid), True)
    except ApiFout as e:
        if fouten is not None:
            fouten.append(f'tarieven per rol: {str(e)[:160]}')
        log.info('Tarieven op contract %s: %s', cid, e)


def tm_contract(at, company: int, klant: str, standaard: bool = True) -> int:
    """Nieuw Time & Materials-contract met de tarieven per rol. standaard=True: het standaardcontract (klant zonder contract);
    False: naast Full Service, voor werk buiten het contract (h_tarieven.buiten_contract)."""
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    tm = _contract(at, company, f'Time & Materials - {klant}'.strip(' -'), 'tm', start, 12, standaard, 0,
                   'Ondersteuning op basis van nacalculatie (uurtje factuurtje), tarief per rol (Level 1 / Level 2).' if standaard else
                   'Werk buiten het Full Service-contract (uurtje factuurtje), tarief per rol (Level 1 / Level 2).')
    tarieven_op_contract(at, tm)
    log.info('Time & Materials-contract aangemaakt voor %s', klant)
    return tm


def diensten_contract(at, company: int, klant: str) -> int:
    """Het Recurring Service-contract 'Diensten - klant' voor losse diensten naast Time & Materials (bestaand of nieuw)."""
    from .h_contracten import _actief
    naam = f'Diensten - {klant}'.strip(' -')
    r = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': company}, {'op': 'eq', 'field': 'status', 'value': _actief(at)},
                               {'op': 'eq', 'field': 'contractName', 'value': naam}], ['id'], 1)
    if r:
        return r[0]['id']
    start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    return _contract(at, company, naam, 'full', start, 12, False, 0, 'Losse diensten (licenties en producten) naast Time & Materials.')


def vergeet() -> None:
    _CACHE.clear()
