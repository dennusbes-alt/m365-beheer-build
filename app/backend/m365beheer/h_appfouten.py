"""Fouten van collega's zichtbaar voor de app-beheerder (v2.170, Instellingen > Werkt alles?).

server._uitvoeren meldt elke mislukte actie hier (`meld`). Alleen echte fouten: een storing (ApiFout 5xx) of een onverwachte uitzondering. Geen
validatiemeldingen ('Vul ... in'), geen rolmeldingen (403), geen verlopen aanmelding of een klant die nog gekoppeld moet worden.
Het melden zelf kost niets: het komt in het geheugen en een eigen thread schrijft hooguit eens per minuut gebundeld naar de gedeelde lijst
(GEDEELD 'app-fouten'). Lukt dat niet, dan merkt niemand er iets van en gaat het de volgende minuut opnieuw.
Uit elke melding gaan e-mailadressen, telefoonnummers, GUID's, sleutels, webadressen, IP-adressen en klant- en persoonsnamen."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from .clients import ApiFout, achtergrond_fn

log = logging.getLogger('m365beheer')
TITEL = 'app-fouten'
MAX_REGELS = 300
MAX_TEKENS = 60000        # een tekstveld in SharePoint is niet onbeperkt: oudste regels vallen dan eerder af
MINUUT = 60.0
EERSTE = 5.0              # eerste melding na een rustige periode: kort wachten, zodat een reeks samen gaat
NOOIT = ('auth.', 'lt.', 'ping', 'app.rol', 'update.')
VALIDATIE = re.compile(r'^(vul|kies|geef|selecteer|vink|schrijf|beschrijf|typ|bevestig|niets (gekozen|geselecteerd))\b', re.I)

_BUF: dict[str, dict] = {}
_LK = threading.Lock()
_TIMER: dict = {'t': None, 'laatst': 0.0}

_MAIL = re.compile(r"[\w.+\-']+@[\w\-]+(?:\.[\w\-]+)+")
_GUID = re.compile(r'\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b', re.I)
_URL = re.compile(r'\bhttps?://[^\s\'"<>)]+', re.I)
_IP = re.compile(r'\b\d{1,3}(?:\.\d{1,3}){3}\b')
_BEARER = re.compile(r'\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{8,}', re.I)
_GEHEIM = re.compile(r'\b(wachtwoord|password|secret|geheim|token|api[-_ ]?key|sleutel|client_secret)\b(\s*[=:]\s*|\s+is\s+)["\']?[^\s"\',;]+', re.I)
_LANG = re.compile(r'\b(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{24,}\b')
_JWT = re.compile(r'\beyJ[A-Za-z0-9._\-]{20,}')
_DOMEIN = re.compile(r'\b(?:[a-z0-9\-]+\.)+(?:nl|com|eu|be|de|net|org|info|onmicrosoft\.com|local|nu|amsterdam)\b', re.I)
_BEKEND_DOMEIN = re.compile(r'(microsoft|office|windows|datto|autotask|itglue|pax8|easydmarc|infocyte|kaseya|centrastage|backup\.net|inky|anthropic|sharepoint\.com$)', re.I)
_AANHAAL = re.compile(r"(?<!\w)(['\"\u2018\u201c])([^'\"\u2018\u2019\u201c\u201d]{2,120})(['\"\u2019\u201d])(?!\w)")   # niet de komma in collega's
_TECHNISCH = re.compile(r'^[A-Za-z_$@][A-Za-z0-9_.$@\-/]*$')


def namen_van(staat) -> list[str]:
    """Klant- en persoonsnamen die de app al in het geheugen heeft (geen opvraging), langste eerst."""
    uit: set[str] = set()

    def erbij(n) -> None:
        n = ' '.join(str(n or '').split())
        if len(n) >= 4:
            uit.add(n)
            kort = re.sub(r'\s+(b\.?v\.?|n\.?v\.?|v\.?o\.?f\.?|holding|groep|group)$', '', n, flags=re.I).strip()
            if len(kort) >= 4:
                uit.add(kort)
    try:
        for k in list(getattr(staat, 'klanten', None) or []):
            erbij(k.get('name'))
        for t in list((getattr(staat, 'tenants', None) or {}).values()):
            erbij(getattr(t, 'naam', ''))
            item = (getattr(t, '_cache', None) or {}).get('users')
            for u in (item[1] if item else [])[:5000]:
                erbij(u.get('name'))
    except Exception:  # noqa: BLE001 - namen zijn een extra zeef, nooit een reden om te stoppen
        pass
    try:
        from . import h_itglue as IG
        for o in list(IG._INDEX.get('orgs') or []) + list(IG._ORGS.get('lijst') or []):   # noqa: SLF001
            erbij(o.get('name'))
    except Exception:  # noqa: BLE001
        pass
    return sorted((n for n in uit if n.lower() not in EIGEN_NAMEN), key=len, reverse=True)


EIGEN_NAMEN = {'justdata', 'justdata b.v.', 'justdata bv', 'microsoft', 'autotask', 'datto', 'default', 'test', 'intern'}


def schoon(tekst, namen: list[str] | None = None, n: int = 300) -> str:
    """Foutmelding zonder adressen, nummers, sleutels en namen. Technische woorden (veldnamen, cmdlets) blijven staan."""
    t = ' '.join(str(tekst or '').split())[:4000]
    t = _JWT.sub('[sleutel]', t)
    t = _BEARER.sub(lambda m: m[1] + ' [sleutel]', t)
    t = _GEHEIM.sub(lambda m: f'{m[1]}{m[2]}[sleutel]', t)
    t = _URL.sub(lambda m: '[adres van ' + (re.sub(r'^https?://(www\.)?', '', m[0]).split('/')[0].split(':')[0] if _BEKEND_DOMEIN.search(m[0].split('/')[2]) and 'sharepoint' not in m[0].split('/')[2].lower() else 'een website') + ']', t)
    t = _GUID.sub('[id]', t)
    t = _MAIL.sub('[e-mail]', t)
    for naam in namen or []:
        if naam.lower() in t.lower():
            t = re.sub(r'(?<![A-Za-z0-9])' + re.escape(naam) + r'(?![A-Za-z0-9])', '[naam]', t, flags=re.I)
    t = _AANHAAL.sub(lambda m: m[0] if _TECHNISCH.match(m[2]) or m[2].startswith('[') else f'{m[1]}…{m[3]}', t)
    t = _IP.sub('[ip-adres]', t)
    t = _DOMEIN.sub(lambda m: m[0] if _BEKEND_DOMEIN.search(m[0]) and 'onmicrosoft' not in m[0].lower() and 'sharepoint' not in m[0].lower() else '[domein]', t)
    t = _LANG.sub('[sleutel]', t)
    try:
        from .h_advies import schoon as _basis   # telefoonnummers en wat er nog aan adressen in stond
        t = _basis(t, 4000)
    except Exception:  # noqa: BLE001
        pass
    return t[:n].strip()


def telt(naam: str, e: BaseException) -> bool:
    """Is dit een fout om te bewaren? Een storing of een onverwachte uitzondering; geen invoer-, rol- of aanmeldmelding."""
    if naam.startswith(NOOIT):
        return False
    from .auth import AANMELD_TEKST, LoginFout
    tekst = str(e)
    if isinstance(e, LoginFout) or AANMELD_TEKST in tekst or 'AADSTS' in tekst or 'interaction_required' in tekst:
        return False
    if isinstance(e, ApiFout):
        return int(e.status or 0) >= 500 and not VALIDATIE.match(tekst)
    return isinstance(e, Exception)


def plek(e: BaseException) -> str:
    """Soort fout en de laatste plek in onze eigen code: 'KeyError in h_groepen.py:281'."""
    try:
        rijen = [f for f in traceback.extract_tb(e.__traceback__) if 'm365beheer' in f.filename.replace('\\', '/')]
        waar = f' in {Path(rijen[-1].filename).name}:{rijen[-1].lineno}' if rijen else ''
    except Exception:  # noqa: BLE001
        waar = ''
    st = int(getattr(e, 'status', 0) or 0)
    return f'{type(e).__name__}{f" {st}" if st else ""}{waar}'


def _sleutel(actie: str, melding: str) -> str:
    return hashlib.sha256(f"{actie}|{re.sub(r'[0-9]+', '#', melding.lower())}".encode('utf-8')).hexdigest()[:16]


def meld(staat, naam: str, e: BaseException) -> bool:
    """Vanuit server._uitvoeren: onthouden en direct terug. Nooit een uitzondering, nooit wachten op het netwerk."""
    try:
        if not telt(naam, e):
            return False
        from .rechten import is_justdata, is_scherm
        if not is_justdata(staat) or is_scherm(staat):
            return False
        con = naam.startswith('con.')   # bestandsnamen en computernamen van klanten: alleen de soort fout
        item = {'actie': naam, 'ruw': '' if con else (str(e) or type(e).__name__), 'soort': type(e).__name__, 'technisch': plek(e),
                'status': int(getattr(e, 'status', 0) or 0), 'wie': _wie(staat), 't': datetime.now().isoformat(timespec='seconds'), 'staat': staat}
        with _LK:
            k = f"{naam}|{type(e).__name__}|{item['ruw'][:300]}"
            oud = _BUF.get(k)
            if oud:
                oud.update(n=oud['n'] + 1, t=item['t'])
            elif len(_BUF) < 200:
                _BUF[k] = {**item, 'n': 1, 'eerst': item['t']}
            _plan()
        return True
    except Exception as x:  # noqa: BLE001 - een fout bij het melden mag de actie nooit raken
        log.info('Foutenlijst: %s', type(x).__name__)
        return False


def _wie(staat) -> str:
    try:
        return str(getattr(staat.auth, 'naam', '') or (staat.beheerder or {}).get('name') or '')[:60] or 'onbekend'
    except Exception:  # noqa: BLE001
        return 'onbekend'


def _plan(minstens: float = 0.0) -> None:
    """(binnen _LK) Een keer wegschrijven plannen: kort na de eerste fout, en nooit vaker dan eens per minuut."""
    if _TIMER['t'] is not None:
        return
    wacht = max(EERSTE, minstens, MINUUT - (time.time() - _TIMER['laatst']))
    t = threading.Timer(wacht, achtergrond_fn(wegschrijven))
    t.daemon = True
    t.name = 'app-fouten'
    _TIMER['t'] = t
    t.start()


def _naar_regel(x: dict, versie: str, namen: list[str]) -> dict:
    tekst = schoon(x['ruw'], [n for n in namen if n.lower() != x['wie'].lower()], 240) if x['ruw'] else f"Onverwachte fout ({x['soort']})"
    return {'id': _sleutel(x['actie'], tekst), 'actie': x['actie'][:60], 'melding': tekst or x['soort'], 'technisch': schoon(x['technisch'], None, 160), 'status': x['status'],
            'n': x['n'], 'eerst': x['eerst'], 'laatst': x['t'], 'wie': [x['wie']], 'versie': versie}


def samen(lijst: list[dict], nieuw: list[dict]) -> list[dict]:
    """Nieuwe regels bij dezelfde actie + melding optellen; nieuwste bovenaan, hooguit MAX_REGELS."""
    kaart = {r['id']: dict(r) for r in lijst if isinstance(r, dict) and r.get('id')}
    for x in nieuw:
        r = kaart.get(x['id'])
        if r:
            r.update(n=int(r.get('n') or 0) + x['n'], laatst=max(str(r.get('laatst') or ''), x['laatst']), versie=x['versie'], technisch=x['technisch'],
                     wie=([w for w in x['wie'] if w not in (r.get('wie') or [])] + list(r.get('wie') or []))[:6])
        else:
            kaart[x['id']] = dict(x)
    uit = sorted(kaart.values(), key=lambda r: str(r.get('laatst') or ''), reverse=True)[:MAX_REGELS]
    while len(uit) > 20 and len(json.dumps(uit, ensure_ascii=False, separators=(',', ':'))) > MAX_TEKENS:
        uit = uit[:-10]
    return uit


def _wijzig(fn) -> list[dict]:
    """Gedeelde lijst vers lezen, aanpassen en terugschrijven; een collega die net schreef gaat voor (dan opnieuw)."""
    from .h_backup import GEDEELD, Botsing
    for poging in range(5):
        w, tag = GEDEELD.lees_vers_tag(TITEL)
        try:
            l = json.loads(w) if w else []
        except ValueError:
            l = []
        l = l if isinstance(l, list) else []
        nieuw = fn(l)
        if nieuw == l:
            return l
        try:
            GEDEELD.schrijf_als(TITEL, json.dumps(nieuw, ensure_ascii=False, separators=(',', ':')), tag)
            return nieuw
        except Botsing:
            time.sleep(0.3 * (poging + 1))
    raise ApiFout('De foutenlijst werd steeds door een collega bijgewerkt. Probeer het zo opnieuw.')


def wegschrijven() -> bool:
    """(eigen thread) Alles wat in het geheugen staat naar de gedeelde lijst. Mislukt dat, dan blijft het staan voor de volgende minuut."""
    with _LK:
        _TIMER['t'] = None
        items = dict(_BUF)
        _BUF.clear()
        _TIMER['laatst'] = time.time()
    if not items:
        return True
    try:
        from . import __version__
        from .rechten import is_justdata
        staat = next(iter(items.values()))['staat']
        if not is_justdata(staat):   # intussen afgemeld: niets meer schrijven
            return False
        namen = namen_van(staat)
        nieuw = [_naar_regel(x, __version__, namen) for x in items.values()]
        _wijzig(lambda l: samen(l, nieuw))
        return True
    except Exception as e:  # noqa: BLE001 - nooit hinderlijk: later opnieuw
        log.info('Foutenlijst wegschrijven niet gelukt (%s), later opnieuw', type(e).__name__)
        with _LK:
            for k, x in items.items():
                if k in _BUF:
                    _BUF[k]['n'] += x['n']
                elif len(_BUF) < 200:
                    _BUF[k] = x
            _plan(MINUUT)
        return False


def lijst(vers: bool = False) -> list[dict]:
    from .h_backup import GEDEELD
    l = GEDEELD.lees_json(TITEL, 0 if vers else 60, [])
    return l if isinstance(l, list) else []


def weg(ids: list[str]) -> list[dict]:
    """'Opgelost': regel(s) uit de gedeelde lijst halen. Komt de fout daarna terug, dan staat hij er vanzelf weer in."""
    s = {str(i) for i in ids}
    return _wijzig(lambda l: [r for r in l if r.get('id') not in s])
