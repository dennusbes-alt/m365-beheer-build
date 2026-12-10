"""Is een DrayTek aan vervanging toe? Alleen als er geen nieuwere firmware meer is EN die laatste firmware te oud of kwetsbaar is.

Bronnen (openbaar, alleen model en firmwareversie gaan mee, nooit een klant of adres):
- levensduurtabel van DrayTek (draytek.co.uk): tot wanneer beveiligingsupdates zeker zijn, en welk model de opvolger is;
- de oudere vervangingslijst van DrayTek, voor modellen die niet meer in die tabel staan;
- de Amerikaanse kwetsbaarhedendatabase NVD, voor lekken die in precies deze firmware nog openstaan.
Een model dat DrayTek nog gewoon levert, wordt nooit voorgedragen. Ontbreken de gegevens, dan ook niet: liever geen aanvraag dan een verkeerde.
"""
from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
from datetime import date, datetime

import requests

from . import draytek_fw as FW

log = logging.getLogger('m365beheer')
TABEL = 'https://www.draytek.co.uk/support/product-lifecycle'
OUDER = 'https://www.draytek.co.uk/information/eol-product-equivalents'
NVD = 'https://services.nvd.nist.gov/rest/json/cves/2.0'
VERS = 24 * 3600
OUD_NA_EINDE = 182        # dagen: ondersteuning voorbij en al zo lang geen nieuwe firmware
OUD = 365                 # dagen: niet meer in de verkoop en al zo lang geen nieuwe firmware
ERNSTIG = 7.0             # CVSS-score vanaf 'hoog'
_CACHE: dict = {}
_slot = threading.Lock()
_KOP = {'User-Agent': 'Mozilla/5.0'}


# ---------------------------------------------------------------- levensduur
def _cellen(pagina: str) -> list[list[str]]:
    uit = []
    for rij in re.findall(r'<tr\b.*?</tr>', pagina, re.S | re.I):
        c = [re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', x)).replace('\xa0', ' ')).strip() for x in re.findall(r'<t[dh]\b.*?</t[dh]>', rij, re.S | re.I)]
        if c:
            uit.append(c)
    return uit


def _dag(t: str) -> str:
    """'09/12/2026' -> '2026-12-09'"""
    m = re.fullmatch(r'(\d{2})/(\d{2})/(\d{4})', str(t or '').strip())
    return f'{m[3]}-{m[2]}-{m[1]}' if m else ''


def _model(naam: str) -> tuple[str, str]:
    """('2862', 'L') voor 'Vigor2862 LTE Series'; toevoegingen in kleine letters, behalve dat LTE als 'l' telt."""
    serie, soort = FW.model(naam)
    return serie, 'l' if re.search(r'\blte\b', naam, re.I) else re.sub(r'series?$', '', soort.lower())


def lees_tabel(pagina: str) -> list[dict]:
    uit = []
    for c in _cellen(pagina):
        if len(c) < 10 or c[1].lower() != 'router':
            continue
        serie, soort = _model(c[0])
        if serie:
            uit.append({'series': serie, 'suffix': soort, 'status': c[2], 'eos': _dag(c[6]), 'eol': _dag(c[8]), 'new': '' if c[9].upper() == 'N/A' else c[9], 'bron': TABEL})
    return uit


def lees_ouder(pagina: str) -> list[dict]:
    uit = []
    for c in _cellen(pagina):
        if len(c) < 4 or c[0].lower().startswith(('old', 'models')):
            continue
        for naam in re.findall(r'Vigor\s*\d{3,4}[A-Za-z]*', c[0]):
            serie, soort = _model(naam)
            if serie and ('expired' in c[2].lower() or _dag(c[2])):
                uit.append({'series': serie, 'suffix': soort, 'status': 'End of Life' if 'expired' in c[2].lower() else '', 'eos': _dag(c[1]), 'eol': _dag(c[2]),
                            'new': '' if c[3].lower() == 'none' else c[3], 'bron': OUDER})
    return uit


def _haal(sleutel: str, url: str, lees) -> list[dict]:
    try:
        r = requests.get(url, headers=_KOP, timeout=30)
        r.raise_for_status()
        uit = lees(r.text)
        if len(uit) < 15:   # andere opbouw van de pagina: niets uit afleiden
            raise ValueError(f'maar {len(uit)} modellen herkend')
        return uit
    except (requests.RequestException, ValueError) as e:
        log.info('DrayTek-levensduur (%s): %s', sleutel, str(e)[:150])
        return []


def levensduur(wacht: bool = True) -> dict:
    """{'tabel': [...], 'ouder': [...]}. wacht=False: alleen wat al bekend is."""
    item = _CACHE.get('duur')
    if item and (time.time() - item[0] < VERS or not wacht):
        return item[1]
    if not wacht:
        return {}
    with _slot:
        item = _CACHE.get('duur')
        if item and time.time() - item[0] < VERS:
            return item[1]
        d = {'tabel': _haal('tabel', TABEL, lees_tabel), 'ouder': _haal('ouder', OUDER, lees_ouder)}
        if not d['tabel']:   # zonder de actuele tabel is niet te zien of een model nog geleverd wordt
            d = item[1] if item else {}
        _CACHE['duur'] = (time.time() if d else time.time() - VERS + 1800, d)
        return d


def regel(modelnaam: str, d: dict) -> dict | None:
    serie, soort = _model(modelnaam)
    if not serie:
        return None
    for lijst in (d.get('tabel') or [], d.get('ouder') or []):
        kand = [x for x in lijst if x['series'] == serie]
        if kand:
            return next((x for x in kand if x['suffix'] == soort), None) or (next((x for x in kand if x['suffix'].startswith('l')), None) if soort.startswith('l') else None) \
                or next((x for x in kand if not x['suffix']), None) or kand[0]
    return None


# ---------------------------------------------------------------- kwetsbaarheden
def _raakt(m: dict, v: tuple, gepubliceerd: str, fw_datum: str) -> bool:
    """Geldt deze regel uit NVD voor precies deze versie? Zonder versiegrens telt hij alleen als het lek na de laatste firmware bekend werd."""
    if not m.get('vulnerable'):
        return False
    eigen = m['criteria'].split(':')[5]
    if eigen not in ('*', '-'):
        return FW.versie(eigen) == v
    van, tot, tm = (FW.versie(m.get(k)) for k in ('versionStartIncluding', 'versionEndExcluding', 'versionEndIncluding'))
    if van and v < van:
        return False
    if tot or tm:
        return v < tot if tot else v <= tm
    return bool(fw_datum) and gepubliceerd > fw_datum


def lees_nvd(d: dict, serie: str, versie: str, fw_datum: str) -> list[dict]:
    uit, v = [], FW.versie(versie)
    for x in d.get('vulnerabilities') or []:
        c = x.get('cve') or {}
        score = max([float((m.get('cvssData') or {}).get('baseScore') or 0) for k in (c.get('metrics') or {}).values() for m in k if isinstance(m, dict)] or [0])
        dag = str(c.get('published') or '')[:10]
        regels = [m for conf in c.get('configurations') or [] for n in conf.get('nodes') or [] for m in n.get('cpeMatch') or [] if f':vigor{serie.lower()}_firmware:' in m.get('criteria', '')]
        if c.get('vulnStatus') != 'Rejected' and score >= ERNSTIG and any(_raakt(m, v, dag, fw_datum) for m in regels):
            uit.append({'id': c['id'], 'score': score, 'date': dag})
    return sorted(uit, key=lambda i: -i['score'])


def lekken(modelnaam: str, versie: str, fw_datum: str, wacht: bool = True) -> list[dict]:
    serie = FW.model(modelnaam)[0]
    kaal = '.'.join(str(x) for x in FW.versie(versie))
    if not serie or not kaal:
        return []
    item = _CACHE.get(('nvd', serie, kaal))
    if item and (time.time() - item[0] < VERS or not wacht):
        return item[1]
    if not wacht:
        return []
    with _slot:
        time.sleep(max(0.0, 7 - (time.time() - _CACHE.get('nvd-laatst', 0))))   # NVD: hooguit 5 vragen per halve minuut
        try:
            r = requests.get(NVD, params={'virtualMatchString': f'cpe:2.3:o:draytek:vigor{serie.lower()}_firmware:{kaal}'}, headers=_KOP, timeout=40)
            r.raise_for_status()
            uit = lees_nvd(r.json(), serie, kaal, fw_datum)
            _CACHE[('nvd', serie, kaal)] = (time.time(), uit)
        except (requests.RequestException, json.JSONDecodeError, KeyError) as e:
            log.info('Kwetsbaarheden Vigor%s %s: %s', serie, kaal, str(e)[:150])
            uit = item[1] if item else []
        finally:
            _CACHE['nvd-laatst'] = time.time()
        return uit


# ---------------------------------------------------------------- oordeel
def nl(d: str) -> str:
    return f'{d[8:10]}-{d[5:7]}-{d[:4]}' if d else ''


def oordeel(modelnaam: str, versie: str, fw: dict, wacht: bool = True, vandaag: date | None = None) -> dict:
    """fw = FW.stand(...). {nodig, redenen[], nieuw, eol, status, bronnen[]}; nodig alleen als er echt niets nieuwers is."""
    uit = {'nodig': False, 'redenen': [], 'nieuw': '', 'eol': '', 'status': '', 'bronnen': []}
    nu = (vandaag or date.today()).isoformat()
    d = levensduur(wacht)
    if not modelnaam or not versie or not d or not FW.lijst():
        return uit
    r = regel(modelnaam, d)
    if r:
        uit.update(nieuw=r['new'], eol=r['eol'], status=r['status'])
    if fw['state'] not in ('ok', 'onbekend') or (r and r['status'].lower().startswith(('available', 'last available'))):
        return uit   # eerst bijwerken, of DrayTek levert en onderhoudt dit model nog gewoon
    voorbij = bool(r and (r['status'].lower() == 'end of life' or (r['eol'] and r['eol'] < nu)))
    if fw['state'] == 'onbekend':
        if voorbij and not fw.get('latest'):
            uit['redenen'].append('DrayTek levert voor dit model geen firmware meer en de ondersteuning is gestopt' + (f" op {nl(r['eol'])}" if r['eol'] else '') + '.')
            uit.update(nodig=True, bronnen=[r['bron']])
        return uit
    if not fw.get('date'):
        return uit
    dagen = (date.fromisoformat(nu) - datetime.strptime(fw['date'], '%Y-%m-%d').date()).days
    leeftijd = f"De nieuwste firmware ({fw['latest']}) is van {nl(fw['date'])}, ruim {max(1, round(dagen / 30.4))} maanden oud, en staat al op de router."
    if voorbij and dagen > OUD_NA_EINDE:
        uit['redenen'] += ['DrayTek geeft voor dit model geen beveiligingsupdates meer' + (f" (gegarandeerd tot {nl(r['eol'])})" if r['eol'] else '') + '.', leeftijd]
    elif dagen > OUD:
        uit['redenen'] += ['Dit model is uit de verkoop en krijgt al langer dan een jaar geen nieuwe firmware.' if r else 'Dit model staat niet meer in de productlijst van DrayTek en krijgt al langer dan een jaar geen nieuwe firmware.', leeftijd]
    if uit['redenen'] and r:
        uit['bronnen'].append(r['bron'])
    if voorbij or dagen > OUD_NA_EINDE:   # een recente firmware van een onderhouden model: DrayTek dicht zo'n lek zelf nog
        cve = lekken(modelnaam, versie, fw['date'], wacht)
        if cve:
            uit['redenen'].append(f"In deze laatste firmware {'staan' if len(cve) > 1 else 'staat'} {len(cve)} ernstig{'e' if len(cve) > 1 else ''} beveiligingslek{'ken' if len(cve) > 1 else ''} open waar geen oplossing meer voor is: "
                                  + ', '.join(f"{x['id']} (ernst {x['score']:g} van 10)" for x in cve[:5]) + ('' if len(cve) <= 5 else ' en meer') + '.')
            uit['bronnen'].append('https://nvd.nist.gov/vuln/detail/' + cve[0]['id'])
    uit['nodig'] = bool(uit['redenen'])
    return uit
