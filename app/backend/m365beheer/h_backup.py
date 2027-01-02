"""Back-upoverzicht voor de servicedesk: Datto BCDR, Datto Endpoint Backup (Direct-to-Cloud), Datto SaaS Protection
en Unitrends (UniView), met een gedeelde afvinklijst in SharePoint (Justdata).

- API-sleutels staan in de kluis van het besturingssysteem (Windows Referentiebeheer / Mac-sleutelhanger) via keyring,
  nooit in bestanden van de app en nooit in het logboek.
- Datto: https://api.datto.com/v1, basic auth met openbare + geheime sleutel (Partner Portal > Admin > Integrations).
- Unitrends: OAuth2 client credentials op https://login.backup.net/connect/token, API https://public-api.backup.net (beschrijving:
  https://apidoc-public-api.backup.net). Twee losse delen: /v1 = back-up via een appliance, /api/epb/v1 = Endpoint Backup (rechtstreeks naar de cloud).
- Datto documenteert de veldnamen van de antwoorden niet openbaar: velden worden daarom flexibel gelezen (meerdere
  mogelijke namen) en bij de eerste opvraging worden de veldNAMEN (niet de waarden) in het logboek gezet.
"""
from __future__ import annotations

import json
import logging
from types import SimpleNamespace

import requests
import re
import sys
import threading
import time
import zlib
from .clients import Draden as ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from typing import Any

from . import lokaal
from .clients import ApiFout, Graph, _sessie, _verstuur, achtergrond_fn
from .context import Ctx, api
from .rechten import eis_beheerder, eis_justdata, is_beheerder, is_justdata

log = logging.getLogger('m365beheer')
DIENST = 'Justdata M365 Beheer'
BRONNEN = {
    'datto': {'naam': 'Datto (BCDR, Endpoint Backup en SaaS Protection)', 'velden': [('a', 'Openbare API-sleutel'), ('b', 'Geheime API-sleutel')],
              'uitleg': 'Datto Partner Portal > Admin > Integrations > API Keys.'},
    'unitrends': {'naam': 'Unitrends (UniView)', 'velden': [('a', 'Client-ID'), ('b', 'Client secret')],
                  'uitleg': 'UniView-portal > instellingen > API Access > + New. Het secret is maar één keer zichtbaar.'},
}
DATTO = 'https://api.datto.com/v1'
UT_TOKEN = 'https://login.backup.net/connect/token'
UT = 'https://public-api.backup.net'
OK_UUR, WAARSCHUW_UUR = 26, 72      # laatste geslaagde back-up: tot 26 uur = goed, tot 72 uur = waarschuwing, daarna fout
LIJST = 'M365BeheerBackupControles'
LOKAAL = 'backupcontroles.json'


# ---------------------------------------------------------------- Kluis (keyring)
def _kluis():
    import keyring
    try:   # expliciet de juiste kluis (in de gebouwde app werkt automatisch zoeken niet altijd)
        if sys.platform == 'win32':
            from keyring.backends import Windows
            keyring.set_keyring(Windows.WinVaultKeyring())
        elif sys.platform == 'darwin':
            from keyring.backends import macOS
            keyring.set_keyring(macOS.Keyring())
    except Exception:  # noqa: BLE001
        pass
    return keyring


def _kluis_lees(bron: str) -> tuple[str, str] | None:
    try:
        w = _kluis().get_password(DIENST, f'backup-{bron}')
        if not w:
            return None
        d = json.loads(w)
        return d['a'], d['b']
    except Exception:  # noqa: BLE001
        return None


def _kluis_weg(bron: str) -> None:
    try:
        _kluis().delete_password(DIENST, f'backup-{bron}')
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------- Gedeelde koppelingen (SharePoint Justdata)
# De sleutels staan in een verborgen lijst op de Justdata-SharePoint, zodat één beheerder koppelt en alle collega's
# (met hun eigen Justdata-login) direct verder kunnen. Alleen in het geheugen gelezen (10 min), nooit gelogd.
SLEUTELLIJST = 'M365BeheerKoppelingen'
_AUTH: dict = {}


def _zet_auth(c: Ctx) -> None:
    _AUTH['auth'] = c.staat.auth


_ROOT: dict = {}
_root_lock = threading.Lock()


def _root_site(g: Graph) -> str:
    """ID van de Justdata-rootsite, één keer per sessie opgevraagd (gedeeld door koppelingen en afvinklijst)."""
    with _root_lock:
        if not _ROOT.get('id'):
            _ROOT['id'] = g.get('/sites/root?$select=id')['id']
        return _ROOT['id']


class Botsing(ApiFout):
    """v2.160: een collega (andere app) wijzigde dit gedeelde gegeven net na ons lezen: opnieuw lezen en opnieuw proberen."""


class Gedeeld:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.site = self.lijst_id = ''
        self.cache: dict[str, tuple[float, Any]] = {}
        self.ids: dict[str, str] = {}    # v2.160: item-id per titel, van de laatste lezing (voor schrijf_als)
        self.versie: dict[str, tuple] = {}   # v2.160: (waarde, eTag) per titel uit dezelfde lezing: altijd een passend paar
        self.zonder_versie = False   # v2.160: SharePoint weigerde If-Match (niet de verwachte vorm): deze sessie schrijven zoals vroeger
        self.lees_lock = threading.Lock()
        self.geladen = 0.0
        self.ververst_bezig = False
        self.fout = ''   # waarom lezen mislukte (bijv. geen toegang tot de Justdata-site): getoond in plaats van 'niet gekoppeld'

    def _g(self) -> Graph:
        a = _AUTH.get('auth')
        if not a or not a.ingelogd:
            raise ApiFout('Niet aangemeld.')
        eis_justdata(SimpleNamespace(auth=a))   # gedeelde koppelingen staan alleen in de Justdata-tenant
        return Graph(lambda: a.token(a.home_tenant, 'partner'))

    def _lijst(self) -> tuple[Graph, str, str]:
        g = self._g()
        with self.lock:
            if not self.lijst_id:
                site = _root_site(g)
                l = g.get(f"/sites/{site}/lists?$filter=displayName eq '{SLEUTELLIJST}'&$select=id").get('value') or []
                if l:
                    lid = l[0]['id']
                elif not is_beheerder(SimpleNamespace(auth=_AUTH.get('auth'))):
                    # niet gevonden: zonder rechten op de lijst ziet een collega hem niet. Nooit een tweede lijst aanmaken.
                    raise ApiFout('NIETGEVONDEN')
                else:
                    lid = g.post(f'/sites/{site}/lists', {'displayName': SLEUTELLIJST, 'description': 'Koppelingen van de app Microsoft 365 beheer (niet wijzigen)',
                                                          'columns': [{'name': 'Waarde', 'text': {'allowMultipleLines': True, 'textType': 'plain'}}],
                                                          'list': {'template': 'genericList', 'hidden': True}})['id']
                    log.info('SharePoint-lijst %s aangemaakt (verborgen)', SLEUTELLIJST)
                self.site, self.lijst_id = site, lid
            return g, self.site, self.lijst_id

    def _items(self) -> list[dict]:
        g, site, lid = self._lijst()
        return g.all(f'/sites/{site}/lists/{lid}/items?$expand=fields($select=Title,Waarde)&$top=50')

    def alles_lezen(self, forceer: bool = False) -> bool:
        """Alle koppelingen in één opvraging lezen (was: één volledige opvraging per koppeling, na elkaar)."""
        with self.lees_lock:   # gelijktijdige verzoeken wachten op één ophaalactie
            if not forceer and time.time() - self.geladen < 5:
                return True
            try:
                items = self._items()
            except Exception as e:  # noqa: BLE001 - niet aangemeld of geen rechten
                tekst = str(e)
                log.info('Gedeelde gegevens lezen niet gelukt (%s: %s)', type(e).__name__, tekst[:200])
                if re.search(r'NIETGEVONDEN|403|404|access|permission|toegang', tekst, re.I):
                    self.fout = ('Je account kan de gedeelde koppelingen van Justdata beheer (Autotask, Datto, IT Glue, ...) nog niet lezen: geen rechten op de '
                                 f'verborgen lijst {SLEUTELLIJST} op de Justdata-site. Dit regelt de app vanzelf zodra iemand van de directie de app opent '
                                 "(of via Instellingen > Autotask > Toegang voor collega's). Daarna werkt het hier binnen een minuut, zonder opnieuw te starten.")
                elif tekst != 'Niet aangemeld.':
                    self.fout = f'De gedeelde koppelingen konden niet worden gelezen ({tekst[:120] or type(e).__name__}). Probeer het later opnieuw.'
                return False
            self.fout = ''
            nu = time.time()
            gezien = set()
            for it in items:
                f = it.get('fields') or {}
                if f.get('Title'):
                    self.ids[f['Title']] = str(it.get('id') or '')
                    self.versie[f['Title']] = (f.get('Waarde') or None, str(it.get('eTag') or it.get('@odata.etag') or ''))
                if f.get('Title') and f.get('Waarde'):
                    self.cache['raw:' + f['Title']] = (nu, f['Waarde'])
                    gezien.add('raw:' + f['Title'])
            for k in [k for k in self.cache if k.startswith('raw:') and k not in gezien]:
                self.cache[k] = (nu, None)
            titels = {(it.get('fields') or {}).get('Title') for it in items}
            for k in [k for k in self.versie if k not in titels]:
                self.versie.pop(k, None)
            for k in [k for k in self.cache if not k.startswith('raw:')]:
                self.cache.pop(k, None)   # afgeleide waarden opnieuw bepalen
            self.geladen = nu
            return True

    def lees_raw(self, titel: str, ttl: int = 600) -> str | None:
        item = self.cache.get('raw:' + titel)
        if ttl <= 0:   # echt vers (vóór een wijziging): anders overschrijf je wat een collega net heeft opgeslagen
            if not self.alles_lezen(True):
                raise ApiFout('De gedeelde gegevens zijn nu niet vers te lezen; er is niets gewijzigd. Probeer het opnieuw.')
            item = self.cache.get('raw:' + titel)
            return item[1] if item else None
        if item and time.time() - item[0] < ttl:
            return item[1]
        if item:
            # verouderd: direct de bekende waarde geven en op de achtergrond verversen
            if not self.ververst_bezig:
                self.ververst_bezig = True

                def ververs():
                    try:
                        self.alles_lezen()
                    finally:
                        self.ververst_bezig = False
                threading.Thread(target=achtergrond_fn(ververs), daemon=True).start()
            return item[1]
        if self.geladen and time.time() - self.geladen < ttl:
            return None   # bij de laatste lezing niet aanwezig
        self.alles_lezen()
        item = self.cache.get('raw:' + titel)
        return item[1] if item else None

    def lees_json(self, titel: str, ttl: int = 600, standaard=None):
        """Als lees_raw, maar de opgeslagen JSON-tekst als object (lijst/dict). Kapot of leeg = standaard ({})."""
        w = self.lees_raw(titel, ttl)
        if isinstance(w, (dict, list)):
            return w
        try:
            v = json.loads(w) if w else None
        except (ValueError, TypeError):
            v = None
        return v if v is not None else ({} if standaard is None else standaard)

    def schrijf_raw(self, titel: str, waarde: str | None) -> None:
        if waarde is not None and not isinstance(waarde, str):   # SharePoint wil tekst: objecten altijd als JSON (gaf 'Invalid request')
            waarde = json.dumps(waarde, ensure_ascii=False, separators=(',', ':'))
        g, site, lid = self._lijst()
        bestaand = [it for it in self._items() if (it.get('fields') or {}).get('Title') == titel]
        for it in (bestaand[1:] if waarde is not None else bestaand):
            g.delete(f"/sites/{site}/lists/{lid}/items/{it['id']}")
        if waarde is not None:
            if bestaand:
                g.patch(f"/sites/{site}/lists/{lid}/items/{bestaand[0]['id']}/fields", {'Waarde': waarde})
            else:
                g.post(f'/sites/{site}/lists/{lid}/items', {'fields': {'Title': titel, 'Waarde': waarde}})
        self.cache['raw:' + titel] = (time.time(), waarde)
        if titel.startswith('backup-'):
            self.cache.pop(titel[7:], None)

    def lees_vers_tag(self, titel: str) -> tuple[str | None, str]:
        """v2.160: vers lezen, met de versie (eTag) van het item uit dezelfde lezing: geef die aan schrijf_als mee."""
        if not self.alles_lezen(True):
            raise ApiFout('De gedeelde gegevens zijn nu niet vers te lezen; er is niets gewijzigd. Probeer het opnieuw.')
        w, tag = self.versie.get(titel) or (None, '')
        return w, tag

    def schrijf_als(self, titel: str, waarde: str | None, tag: str) -> None:
        """v2.160: alleen schrijven als niemand het item sinds ons lezen heeft gewijzigd (If-Match op de eTag); anders Botsing (opnieuw
        lezen en opnieuw proberen). Zo overschrijven twee apps (collega's) elkaars wijziging niet. Zonder bekende versie (nieuw item,
        testmodus) gewoon schrijven."""
        iid = self.ids.get(titel)
        if not tag or not iid or waarde is None or self.zonder_versie:
            self.schrijf_raw(titel, waarde)
            return
        if not isinstance(waarde, str):
            waarde = json.dumps(waarde, ensure_ascii=False, separators=(',', ':'))
        g, site, lid = self._lijst()
        try:
            g.req('PATCH', f"/sites/{site}/lists/{lid}/items/{iid}/fields", {'Waarde': waarde}, headers={'If-Match': tag})
        except ApiFout as e:
            if e.status in (409, 412):
                raise Botsing('Een collega wijzigde dit net; opnieuw lezen.', 412) from None
            if e.status == 404:   # item weg (bijv. opgeruimd): gewoon opnieuw aanmaken
                self.ids.pop(titel, None)
                self.schrijf_raw(titel, waarde)
                return
            if e.status in (400, 405, 428, 501):   # versiecontrole in deze vorm niet ondersteund: niet blokkeren, schrijven zoals vroeger
                log.warning('Gedeeld: schrijven met versiecontrole (If-Match) geweigerd (%s): %s; deze sessie zonder versiecontrole', e.status, str(e)[:200])
                self.zonder_versie = True
                self.schrijf_raw(titel, waarde)
                return
            raise
        self.cache['raw:' + titel] = (time.time(), waarde)
        self.versie[titel] = (waarde, '')   # nieuwe versie onbekend: wie hierna wil schrijven, leest eerst vers

    def lees(self, bron: str) -> tuple[str, str] | None:
        item = self.cache.get(bron)
        if item and time.time() - item[0] < 600:
            return item[1]
        w = self.lees_raw(f'backup-{bron}')
        try:
            d = json.loads(w) if w else None
            v = (d['a'], d['b']) if d else None
        except (ValueError, KeyError, TypeError):
            v = None
        self.cache[bron] = (time.time(), v)
        return v

    def schrijf(self, bron: str, a: str, b: str | None) -> None:
        self.schrijf_raw(f'backup-{bron}', json.dumps({'a': a, 'b': b}) if b is not None else None)
        self.cache[bron] = (time.time(), (a, b) if b is not None else None)


GEDEELD = Gedeeld()


def wijzig_vers(titel: str, fn, leeg=dict, g=None):
    """Gedeelde stand vers lezen, met fn(stand) aanpassen en wegschrijven; was een collega net eerder, dan opnieuw. Is wat er staat niet te
    lezen, dan stoppen in plaats van met een lege stand overschrijven (dan was alles van iedereen weg)."""
    g = g or GEDEELD
    for poging in range(6):
        w, tag = g.lees_vers_tag(titel)
        try:
            d = (json.loads(w) if isinstance(w, str) else w) if w else leeg()
        except ValueError:
            d = None
        if not isinstance(d, type(leeg())):
            log.error('Gedeeld: %s is niet leesbaar; niets gewijzigd', titel)
            raise ApiFout('De gedeelde gegevens hiervan zijn beschadigd. Er is niets gewijzigd; meld dit bij de beheerder van de app.')
        uit = fn(d)
        try:
            g.schrijf_als(titel, json.dumps(d, ensure_ascii=False, separators=(',', ':')), tag)
            return uit
        except Botsing:
            time.sleep(0.3 * (poging + 1))
    raise ApiFout('Een collega wijzigde dit tegelijk. Probeer het opnieuw.')


def _sleutels(bron: str) -> tuple[str, str] | None:
    """Gedeelde koppeling (SharePoint Justdata); staat die er nog niet maar wel in de eigen kluis, dan wordt die gedeeld."""
    if not is_justdata(SimpleNamespace(auth=_AUTH.get('auth'))):
        return None   # zonder Justdata-login: geen sleutels, ook niet uit de eigen kluis
    w = GEDEELD.lees(bron)
    if w:
        return w
    eigen = _kluis_lees(bron)
    if eigen and _AUTH.get('auth') and is_beheerder(SimpleNamespace(auth=_AUTH['auth'])):
        try:
            GEDEELD.schrijf(bron, eigen[0], eigen[1])
            _kluis_weg(bron)
            log.info('Koppeling %s uit de eigen kluis gedeeld met alle collega\'s.', bron)
        except Exception as e:  # noqa: BLE001
            log.info('Koppeling %s delen niet gelukt (%s)', bron, type(e).__name__)
    return eigen


@api('bk.keys.status')
def bk_keys_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    return {'admin': is_beheerder(c.staat), 'sources': [{'key': k, 'name': v['naam'], 'fields': [{'key': f, 'label': l} for f, l in v['velden']], 'help': v['uitleg'],
                         'set': _sleutels(k) is not None} for k, v in BRONNEN.items()]}


@api('bk.keys.set')
def bk_keys_set(c: Ctx, b: dict) -> dict:
    eis_beheerder(c)
    bron = str(b.get('source'))
    if bron not in BRONNEN:
        raise ApiFout('Onbekende bron.')
    a, s = str(b.get('a') or '').strip(), str(b.get('b') or '').strip()
    if not a or not s:
        raise ApiFout('Vul beide velden in.')
    # Eerst testen, dan pas bewaren
    try:
        (_datto_get('/bcdr/device', {'_page': 1, '_perPage': 1}, (a, s)) if bron == 'datto' else _ut_token((a, s), vers=True))
    except ApiFout as e:
        raise ApiFout(f"De sleutels werken niet: {e}")
    _zet_auth(c)
    try:
        GEDEELD.schrijf(bron, a, s)
        _kluis_weg(bron)
        waar = 'gedeeld met alle Justdata-collega\'s (verborgen SharePoint-lijst)'
    except Exception as e:  # noqa: BLE001 - SharePoint niet beschikbaar: alleen op deze computer
        log.info('Gedeelde koppeling opslaan niet gelukt (%s), eigen kluis gebruikt', type(e).__name__)
        _kluis().set_password(DIENST, f'backup-{bron}', json.dumps({'a': a, 'b': s}))
        waar = 'opgeslagen in de kluis van deze computer (delen via SharePoint lukte niet)'
    if bron == 'unitrends':   # het oude token hoort bij de oude sleutels
        _UT_TOKEN.clear()
    with _job_lock:
        _JOB['bronnen'] = {}
    c.L(f"API-sleutels voor {BRONNEN[bron]['naam']} {waar}.")
    return {}


@api('bk.keys.delete')
def bk_keys_delete(c: Ctx, b: dict) -> dict:
    eis_beheerder(c)
    bron = str(b.get('source'))
    if bron not in BRONNEN:
        raise ApiFout('Onbekende bron.')
    _zet_auth(c)
    try:
        GEDEELD.schrijf(bron, '', None)
    except Exception as e:  # noqa: BLE001 - niet melden dat hij weg is terwijl collega's hem nog gebruiken
        log.info('Gedeelde koppeling verwijderen niet gelukt: %s', str(e)[:200])
        raise ApiFout(f"De koppeling met {BRONNEN[bron]['naam']} is niet verwijderd: de gedeelde gegevens zijn nu niet te wijzigen. Probeer het opnieuw.") from None
    _kluis_weg(bron)
    if bron == 'unitrends':
        _UT_TOKEN.clear()
    with _job_lock:
        _JOB['bronnen'] = {}
    c.L('Koppeling verwijderd (voor alle collega\'s).')
    return {}


# ---------------------------------------------------------------- Hulpfuncties
def _tijd(v) -> datetime | None:
    if v in (None, '', 0, '0'):
        return None
    if isinstance(v, dict):
        v = v.get('timestamp') or v.get('time') or v.get('date')
    try:
        if isinstance(v, (int, float)) or (isinstance(v, str) and v.isdigit()):
            x = float(v)
            return datetime.fromtimestamp(x / 1000 if x > 1e12 else x, tz=timezone.utc)
        s = str(v).strip().replace(' ', 'T', 1)
        d = datetime.fromisoformat(s.replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (ValueError, OSError):
        return None


def _veld(d: dict, *namen, standaard=None):
    for n in namen:
        if isinstance(d, dict) and d.get(n) not in (None, ''):
            return d[n]
    return standaard


_GEZIEN: set[str] = set()


def _velden_loggen(soort: str, item: dict) -> None:
    """Eén keer per soort de veldnamen in het logboek (geen waarden), om de koppeling te kunnen verfijnen."""
    if soort not in _GEZIEN and isinstance(item, dict):
        _GEZIEN.add(soort)
        log.info('Back-up %s: velden %s', soort, sorted(item.keys())[:60])


def _klasse(status) -> str:
    if isinstance(status, bool):   # Datto Endpoint Backup: backupStatus True/False
        return 'ok' if status else 'err'
    s = str(status if status is not None else '').lower()
    if s in ('true', 'false'):
        return 'ok' if s == 'true' else 'err'
    if re.search(r'fail|error|fout|missed|critical', s):
        return 'err'
    if re.search(r'warn|partial|incomplete|skipped', s):
        return 'warn'
    if re.search(r'success|perfect|ok|complete|good', s):
        return 'ok'
    return 'unknown'


def _beoordeel(laatste_ok: datetime | None, nu: datetime, fout: str = '', gepauzeerd: bool = False) -> tuple[str, str]:
    if gepauzeerd:
        return 'paused', 'Back-up staat op pauze.'
    if not laatste_ok:
        return 'err', fout or 'Geen geslaagde back-up gevonden.'
    uur = (nu - laatste_ok).total_seconds() / 3600
    if uur <= OK_UUR:
        return ('warn', fout) if fout else ('ok', '')
    if uur <= WAARSCHUW_UUR:
        return 'warn', fout or f'Laatste geslaagde back-up {int(uur)} uur geleden.'
    return 'err', fout or f'Laatste geslaagde back-up {int(uur // 24)} dagen geleden.'


# ---------------------------------------------------------------- Datto
def _datto_sessie() -> requests.Session:
    """Eigen sessie voor Datto: geen automatische herhalingen met lange pauzes (dat doen we zelf, sneller)."""
    from requests.adapters import HTTPAdapter
    s_ = requests.Session()
    s_.headers['User-Agent'] = 'M365Beheer'
    s_.mount('https://', HTTPAdapter(pool_connections=2, pool_maxsize=4, max_retries=0))
    return s_


_DATTO_SESSIE = _datto_sessie()
_DATTO_SLOT = threading.BoundedSemaphore(3)   # maximaal 3 aanvragen tegelijk naar Datto


STORING = 'Storing bij Datto zelf. Je ziet de laatst bekende stand; de app probeert het elke paar minuten vanzelf opnieuw.'


def _datto_get(pad: str, params: dict | None = None, sleutels=None) -> Any:
    sl = sleutels or _sleutels('datto')
    if not sl:
        raise ApiFout('Geen Datto-sleutels ingesteld.')
    # Datto breekt verbindingen af als er te veel tegelijk lopen (SSL EOF). Dan kort wachten en opnieuw (max. 5 keer), zonder lange pauzes.
    # Een storing bij Datto zelf (5xx, gezien bij Endpoint Backup) duurt meestal maar even: ook dan opnieuw, met wat meer tijd ertussen.
    for poging in range(5):
        wacht = 0.4 * (poging + 1)
        try:
            with _DATTO_SLOT:
                r = _DATTO_SESSIE.get(DATTO + pad, params=params or {}, auth=sl, headers={'Accept': 'application/json'}, timeout=60)
            if r.status_code < 500 or poging == 4:
                break
            wacht = 2.0 * (poging + 1)
        except requests.exceptions.RequestException as e:
            if poging == 4:
                raise ApiFout(f'Datto is niet bereikbaar: {type(e).__name__}') from None
        time.sleep(wacht)
    if r.status_code in (401, 403):
        raise ApiFout(f'Datto weigert de toegang ({r.status_code}). Controleer de API-sleutels.', r.status_code)
    if r.status_code >= 500:
        log.info('Datto %s bij %s: %s', r.status_code, pad, r.text[:200])
        raise ApiFout(STORING, r.status_code)
    if r.status_code == 429:
        raise ApiFout('Datto: te veel aanvragen achter elkaar. Probeer het over een paar minuten opnieuw.', 429)
    if r.status_code >= 400:
        raise ApiFout(f'Datto {r.status_code}: {r.text[:200]}', r.status_code)
    try:
        return r.json() if r.content else {}
    except ValueError:
        raise ApiFout('Datto gaf een onleesbaar antwoord. Probeer het opnieuw.') from None


def _datto_alle(pad: str, params: dict | None = None) -> list[dict]:
    uit, pagina = [], 1
    while pagina <= 50:
        j = _datto_get(pad, {**(params or {}), '_page': pagina, '_perPage': 100})
        items = j if isinstance(j, list) else (j.get('items') or j.get('data') or [])
        uit.extend(items)
        pag = j.get('pagination') if isinstance(j, dict) else None
        totaal = _veld(pag or {}, 'totalPages', 'total_pages', standaard=1)
        if isinstance(j, list) or pagina >= int(totaal or 1) or not items:
            break
        pagina += 1
    return uit


def _week(punten: list, nu: datetime) -> list[dict]:
    """Afgelopen 7 dagen per dag: 'ok' (minstens één geslaagde back-up), 'err' (alleen mislukt), 'warn' (gedeeltelijk), '' (geen back-up) of
    '?' (niet bekend: Datto geeft alleen de laatste paar back-ups door, dus over de dagen daarvoor zegt de lijst niets)."""
    eerste = min((t for t, _ in punten if t), default=None)
    eerste = eerste.astimezone().date().isoformat() if eerste else '9999'
    dagen = {(nu - timedelta(days=i)).astimezone().date().isoformat(): [] for i in range(6, -1, -1)}
    for t, k in punten:
        if t:
            d = t.astimezone().date().isoformat()
            if d in dagen:
                dagen[d].append(k)
    uit = []
    for d, ks in dagen.items():
        # alleen runs zonder oordeel ('unknown') = niet bekend, niet 'geen back-up'
        s = 'ok' if 'ok' in ks else 'warn' if 'warn' in ks else 'err' if 'err' in ks else '?' if (d < eerste or ks) else ''
        uit.append({'d': d, 's': s, 'n': len(ks)})
    return uit


ALGEMEEN = re.compile(r'^(srv|server|dc|ad|fs|file|files|ts|rds|rdp|app|sql|db|hv|hyperv|host|exch|exchange|mail|print|web|vm|win|esx|nas|data|backup|test|[-_ 0-9])+$')


def _eigen_naam(naam, wederverkoper='') -> bool:
    """Is dit geen klant maar Justdata zelf? Datto vult de wederverkoper in als er bij een BCDR-apparaat geen klant staat."""
    n = str(naam or '').strip().lower()
    return not n or n == str(wederverkoper or '').strip().lower() or bool(re.match(r'justdata\b', n))


NOG = 'Nog geen klant gekozen'


def _klantzoeker():
    """v2.135: zoek(server) -> klantnaam of ''. Voor onderdelen die in Datto op naam van Justdata staan. Volgorde: 1. de klantnaam in de
    servernaam (KLANT-DC), 2. de computer met dezelfde naam in Datto RMM; IP en domein beslissen als een naam als DC01 vaker voorkomt."""
    per_naam: dict = {}
    sites: dict = {}
    bedrijven: list = []
    try:
        from . import h_rmm as R
        if R._sleutels():   # noqa: SLF001
            for p in R._apparaten():   # noqa: SLF001
                per_naam.setdefault(str(p.get('name') or '').split('.')[0].lower(), []).append(p)
                sites[(p.get('siteUid') or '', p.get('site') or '')] = p.get('site') or ''
    except Exception as e:  # noqa: BLE001 - zonder Datto RMM verder op naam
        log.info('Back-up: Datto RMM niet te lezen: %s', str(e)[:120])
    try:
        from . import h_autotask as A
        from .h_management import alle_bedrijven
        bedrijven = [n for n in alle_bedrijven(A._at()).values() if n]   # noqa: SLF001
    except Exception as e:  # noqa: BLE001
        log.info('Back-up: Autotask-bedrijven niet te lezen: %s', str(e)[:120])
    from .h_rmm import naam_woorden, zelfde_naam

    def klantnaam(site) -> str:
        try:
            from . import h_rmm as R
            return (R._bedrijf(*site) or {}).get('name') or site[1]   # noqa: SLF001
        except Exception:  # noqa: BLE001
            return site[1]

    def uit_naam(naam: str) -> str:
        """'KLANT-RDS' -> de klant, alleen als er precies een past. Klanten uit Datto RMM gaan voor op de lange bedrijvenlijst."""
        w = [re.sub(r'(?<=\w{4})bv$', '', x) for x in re.findall(r'[a-z]+', str(naam or '').lower()) if not ALGEMEEN.match(x)]
        for woord in dict.fromkeys([' '.join(w), *w[:1]]):
            if len(woord.replace(' ', '')) < 3:
                continue
            kaal = woord.replace(' ', '')
            namen = [(n, s) for s, n in sites.items()] + [(n, None) for n in bedrijven]
            for lijst in (namen[:len(sites)], namen[len(sites):]):
                gelijk = [x for x in lijst if not _eigen_naam(x[0]) and ''.join(re.findall(r'[a-z0-9]+', ' '.join(sorted(naam_woorden(x[0]), key=x[0].lower().find)))) == kaal]
                m = gelijk or ([x for x in lijst if not _eigen_naam(x[0]) and zelfde_naam(woord, x[0])] if len(kaal) >= 4 else [])
                m = {klantnaam(s) if s else n for n, s in m}
                if len(m) == 1:
                    return m.pop()
        return ''

    def zoek(a: dict) -> str:
        vol = str(_veld(a, 'fqdn', 'hostname', 'name', 'agentName', standaard='') or '').strip().lower()
        uit = uit_naam(str(a.get('name') or '').split('.')[0] or vol.split('.')[0])
        if uit:
            return uit
        naam, _, domein = vol.partition('.')
        ip = str(a.get('localIp') or '')
        punten: dict = {}
        for k in {naam, str(a.get('name') or '').split('.')[0].strip().lower()} - {''}:
            for p in per_naam.get(k, []):
                s = 1 + 2 * bool(ip and p.get('ip') == ip) + 2 * bool(domein and str(p.get('domain') or '').lower() in (domein, domein.split('.')[0]))
                if s == 1 and ALGEMEEN.match(k):   # DC01 komt bij veel klanten voor: alleen met hetzelfde IP of domein
                    continue
                sl = (p.get('siteUid') or '', p.get('site') or '')
                punten[sl] = max(punten.get(sl, 0), s)
        top = [k for k, w in punten.items() if w == max(punten.values())]
        return klantnaam(top[0]) if len(top) == 1 else ''
    zoek.naam = uit_naam
    return zoek


def _bcdr_klanten(apparaten: list[dict]) -> None:
    """Apparaten zonder eigen klant in Datto: de klant per server bepalen (`_klant` per server, `klant` voor het apparaat zelf). Een apparaat
    met servers van meer klanten is van Justdata; de servers staan dan bij hun eigen klant. Niet te vinden = apart, klaar om toe te wijzen."""
    open_ = []
    for x in apparaten:
        d = x['d']
        x['klant'] = next((str(w).strip() for w in (d.get('clientCompanyName'), d.get('organizationName'), d.get('clientName'), d.get('customerName'))
                           if not _eigen_naam(w, d.get('resellerCompanyName'))), '')
        if not x['klant']:
            open_.append(x)
    if not open_:
        return
    zoek = _klantzoeker()
    gevonden = niet = 0
    for x in open_:
        for a in x['assets'] or []:
            a['_klant'] = zoek(a)
        echt = {a['_klant'] for a in x['assets'] or [] if a['_klant']}
        toestel = str(_veld(x['d'], 'name', 'hostname', standaard='') or '')
        x['klant'] = echt.pop() if len(echt) == 1 else 'Justdata' if echt else zoek.naam(toestel) or NOG
        for a in x['assets'] or []:
            a['_klant'] = a['_klant'] or (NOG if x['klant'] == 'Justdata' else x['klant'])
            gevonden, niet = gevonden + (a['_klant'] != NOG), niet + (a['_klant'] == NOG)
    log.info('Back-up BCDR: %d van %d apparaten zonder klant in Datto; servers bij een klant gezet: %d, nog te kiezen: %d', len(open_), len(apparaten), gevonden, niet)


def _bcdr(nu: datetime) -> list[dict]:
    apparaten = [d for d in _datto_alle('/bcdr/device', {'showHiddenDevices': 0}) if not d.get('hidden')]
    if apparaten:
        _velden_loggen('BCDR-apparaat', apparaten[0])

    def lees(d: dict) -> dict:
        try:
            return {'d': d, 'assets': _datto_alle(f"/bcdr/device/{_veld(d, 'serialNumber', 'serial', standaard='')}/asset"), 'fout': ''}
        except ApiFout as e:
            return {'d': d, 'assets': [], 'fout': str(e)}

    def per(x: dict) -> list[dict]:
        d, assets, klant = x['d'], x['assets'], x['klant']
        serie = _veld(d, 'serialNumber', 'serial', standaard='')
        naam = _veld(d, 'name', 'hostname', standaard=serie)
        gezien = _tijd(_veld(d, 'lastSeenDate', 'lastSeen', 'lastCheckin'))
        regels = []
        offline = not gezien or (nu - gezien) > timedelta(hours=2)
        regels.append({'source': 'Datto BCDR', 'customer': klant, 'name': f'{naam} (appliance)', 'kind': 'Appliance', 'serial': serie,
                       'last': gezien.isoformat() if gezien else '', 'lastOk': gezien.isoformat() if gezien else '',
                       'status': 'err' if offline and (not gezien or (nu - gezien) > timedelta(hours=24)) else ('warn' if offline else 'ok'),
                       'message': ('Appliance niet online gezien sinds ' + gezien.strftime('%d-%m %H:%M')) if offline and gezien else
                                  ('Appliance nooit online gezien.' if not gezien else ''),
                       'alerts': int(_veld(d, 'alertCount', standaard=0) or 0)})
        if x['fout']:
            regels[0].update(status='warn', message=f"Agents konden niet worden gelezen: {x['fout']}")
            return regels
        if assets:
            _velden_loggen('BCDR-agent', assets[0])
        for a in assets:
            if a.get('isArchived'):
                continue
            backups = a.get('backups') or []
            if backups:
                _velden_loggen('BCDR-backup', backups[0])
            laatste_ok, laatste, fout = None, None, ''
            punten = []
            for bk in backups:
                st0 = (bk.get('backup') or {}).get('status') if isinstance(bk.get('backup'), dict) else bk.get('status')
                punten.append((_tijd(bk.get('timestamp')), _klasse(st0)))
            for bk in sorted(backups, key=lambda x: _tijd(x.get('timestamp')) or datetime.min.replace(tzinfo=timezone.utc), reverse=True):
                t = _tijd(bk.get('timestamp'))
                st = (bk.get('backup') or {}).get('status') if isinstance(bk.get('backup'), dict) else bk.get('status')
                laatste = laatste or t
                if _klasse(st) == 'ok' and not laatste_ok:
                    laatste_ok = t
                if not fout and _klasse(st) == 'err':
                    fout = str((bk.get('backup') or {}).get('errorMessage') or 'Laatste back-up mislukt.')[:200]
            if not laatste_ok:
                laatste_ok = _tijd(_veld(a, 'lastSnapshot', 'lastBackup', 'latestSnapshot'))
            status, melding = _beoordeel(laatste_ok, nu, fout if laatste_ok is None or (laatste and laatste > laatste_ok) else '', bool(a.get('isPaused')))
            schot = str(_veld(a, 'lastScreenshotAttemptStatus', standaard='')).lower()
            if status == 'ok' and schot in ('false', 'failed', '0'):
                status, melding = 'warn', 'Screenshotverificatie mislukt.'
            regels.append({'source': 'Datto BCDR', 'customer': a.get('_klant') or klant, 'name': _veld(a, 'name', 'agentName', 'hostname', 'volume', standaard='?'),
                           'kind': 'Share' if str(a.get('type', '')).lower() == 'share' else 'Agent', 'device': naam,
                           'last': laatste.isoformat() if laatste else '', 'lastOk': laatste_ok.isoformat() if laatste_ok else '',
                           'offsite': (_tijd(_veld(a, 'latestOffsite', 'lastOffsite')) or None) and _tijd(_veld(a, 'latestOffsite', 'lastOffsite')).isoformat(),
                           'status': status, 'message': melding, 'week': _week(punten, nu), 'serial': serie, 'restore': 'bcdr'})
        return regels
    with ThreadPoolExecutor(max_workers=3) as ex:
        gelezen = list(ex.map(lees, apparaten))
    _bcdr_klanten(gelezen)
    return [y for x in gelezen for y in per(x)]


def _dtc(nu: datetime) -> list[dict]:
    assets = _datto_alle('/dtc/assets')
    if assets:
        _velden_loggen('Endpoint-asset', assets[0])
    uit = []
    zoek = None
    for a in assets:
        if a.get('isArchived') or a.get('archived'):
            continue
        klant = _veld(a, 'organizationName', 'clientName', 'customerName', 'companyName', standaard='(onbekende klant)')
        if _eigen_naam(klant):   # staat in Datto onder Justdata: kijken van welke klant de computer is
            zoek = zoek or _klantzoeker()
            klant = zoek(a) or klant
        hist = [h for h in (a.get('last10Backups') or []) if isinstance(h, dict)]
        if hist:
            _velden_loggen('Endpoint-backup', hist[0])
        if isinstance(a.get('lastBackup'), dict):
            _velden_loggen('Endpoint-lastBackup', a['lastBackup'])
        laatste_ok, fout = None, ''
        for h in sorted(hist, key=lambda h: _tijd(_veld(h, 'timestamp', 'endTime', 'startTime', 'time')) or datetime.min.replace(tzinfo=timezone.utc), reverse=True):
            t = _tijd(_veld(h, 'timestamp', 'endTime', 'startTime', 'time'))
            k = _klasse(_veld(h, 'status', 'state', 'result', 'backupStatus', standaard=''))
            if k == 'ok' and t:
                laatste_ok = t
                break
            if k == 'err' and not fout:
                fout = str(_veld(h, 'errorMessage', 'message', 'error', standaard='Een of meer recente back-ups zijn mislukt.'))[:200]
        lb = a.get('lastBackup')
        if not laatste_ok and not hist:
            lbk = _klasse(_veld(lb, 'status', 'state', standaard='')) if isinstance(lb, dict) else 'unknown'
            laatste_ok = _tijd(lb) if lbk in ('ok', 'unknown') else None
        st = str(_veld(a, 'backupState', 'backupStatus', 'lastBackupStatus', standaard=''))
        if not fout and _klasse(st) == 'err':
            fout = f'Back-upstatus: {st}'
        gepauzeerd = bool(_veld(a, 'isPaused', 'paused', standaard=False)) or 'pause' in st.lower()
        status, melding = _beoordeel(laatste_ok, nu, fout, gepauzeerd)
        if status == 'ok' and a.get('screenshotSuccess') is False:
            status, melding = 'warn', 'Screenshotverificatie mislukt.'
        punten = [(_tijd(_veld(h, 'timestamp', 'endTime', 'startTime', 'time')), _klasse(_veld(h, 'status', 'state', 'result', 'backupStatus', standaard=''))) for h in hist]
        uit.append({'source': 'Datto Endpoint Backup', 'customer': klant,
                    'name': _veld(a, 'hostname', 'name', 'agentName', standaard='?'), 'kind': 'Endpoint',
                    'last': laatste_ok.isoformat() if laatste_ok else '', 'lastOk': laatste_ok.isoformat() if laatste_ok else '', 'status': status, 'message': melding,
                    'week': _week(punten, nu), 'restore': 'dtc'})
    return uit


def _historie(o: Any, pad: str = '') -> list[tuple[str, list]]:
    """Zoekt in een willekeurig antwoord alle 'backupHistory'-lijsten op, met de naam van het onderdeel erbij."""
    gevonden = []
    if isinstance(o, dict):
        if isinstance(o.get('backupHistory'), list):
            gevonden.append((str(_veld(o, 'appType', 'type', 'name', 'suiteType', 'application', 'serviceType', standaard=pad or 'Back-up')), o['backupHistory']))
        for k, v in o.items():
            if k != 'backupHistory':
                gevonden += _historie(v, str(_veld(o, 'appType', 'type', standaard=pad)) if isinstance(v, (list, dict)) else pad)
    elif isinstance(o, list):
        for v in o:
            gevonden += _historie(v, pad)
    return gevonden


SAAS_STATUS_NL = {'perfect': 'alles volledig', 'partial': 'gedeeltelijk', 'failed': 'mislukt',
                  'insufficient history': 'nog te weinig historie om te beoordelen'}


def _saas_tellers(h: dict) -> tuple:
    """(actief, volledig, met back-up) van één back-uprun van Datto SaaS Protection."""
    return (h.get('activeServiceCount') or h.get('totalServiceCount'), h.get('activeServiceWithPerfectBackupCount'),
            h.get('activeServiceWithBackupCount'))


def _saas_klasse(h: dict) -> str:
    """Oordeel over één back-uprun. De tellers van Datto gaan voor de statustekst: 'Insufficient History' zegt niets over of de
    back-ups gelukt zijn (bij 14 van 15 met back-up gaf Datto die status, en alle dagen werden daardoor grijs)."""
    kk = _klasse(_veld(h, 'status', 'result', standaard=''))
    tt, pp, mm = _saas_tellers(h)
    if kk == 'err' or not tt or pp is None:
        return kk
    if pp >= tt:
        return 'ok'
    return 'warn' if (mm or pp) else 'err'


def _saas_melding(st: str, totaal, perfect, met) -> str:
    nl = SAAS_STATUS_NL.get(str(st or '').strip().lower())
    if not totaal or perfect is None:
        return f'Laatste status: {st or "onbekend"}{f" ({nl})" if nl else ""}.'
    status = f'Datto: {st}.' if st else ''
    zonder = totaal - (met or 0)
    deel = [f'{perfect} van {totaal} volledig']
    if zonder > 0:
        deel.append(f'{zonder} nog zonder back-up')
    if met is not None and met > perfect:
        deel.append(f'{met - perfect} gedeeltelijk')
    return f'{", ".join(deel)}. {status}'.strip()


def _saas(nu: datetime) -> list[dict]:
    domeinen = _datto_alle('/saas/domains')
    if domeinen:
        _velden_loggen('SaaS-domein', domeinen[0])

    def per(d: dict) -> list[dict]:
        sid = _veld(d, 'saasCustomerId', 'customerId', 'id')
        klant = _veld(d, 'organizationName', 'saasCustomerName', 'customerName', 'domain', standaard='(onbekende klant)')
        _SAAS_INFO[str(sid)] = {'domain': str(_veld(d, 'domain', standaard='') or '').lower(), 'sub': _veld(d, 'externalSubscriptionId', 'subscriptionId', standaard=''),
                                'customer': klant}
        product = _veld(d, 'productType', 'product', standaard='SaaS')
        try:
            j = _datto_get(f'/saas/{sid}/applications', {'daysUntil': 7})
        except ApiFout as e:
            return [{'source': 'Datto SaaS Protection', 'customer': klant, 'name': str(product), 'kind': 'SaaS', 'last': '', 'lastOk': '',
                     'status': 'unknown', 'message': f'Status kon niet worden gelezen: {e}'}]
        if isinstance(j, dict) and 'SaaS-toepassing' not in _GEZIEN:
            eerste = j if 'items' not in j else ((j.get('items') or [{}])[0] or {})
            _velden_loggen('SaaS-toepassing', eerste)
            if isinstance(eerste.get('suites'), list) and eerste['suites'] and isinstance(eerste['suites'][0], dict):
                _velden_loggen('SaaS-suite', eerste['suites'][0])
            if isinstance(d.get('backupStats'), dict):
                _velden_loggen('SaaS-backupStats', d['backupStats'])
        regels = []
        for app, hist in _historie(j):
            hist = [h for h in hist if isinstance(h, dict)]
            if hist:
                _velden_loggen('SaaS-historie', hist[0])
            hist = sorted(hist, key=lambda h: str(_veld(h, 'endTime', 'startTime', 'timeWindow', 'date', standaard='')))
            laatste = hist[-1] if hist else {}
            st = str(_veld(laatste, 'status', 'result', standaard='') or '')
            k = _saas_klasse(laatste)
            totaal, perfect, met = _saas_tellers(laatste)
            eind = _tijd(_veld(laatste, 'endTime', 'startTime'))
            # laatste run waarin alles een volledige back-up had, en de laatste run waarin er wel back-ups waren
            ok_t = next((_tijd(_veld(h, 'endTime', 'startTime')) for h in reversed(hist) if _saas_klasse(h) == 'ok'), None)
            deels_t = next((_tijd(_veld(h, 'endTime', 'startTime')) for h in reversed(hist) if (_saas_tellers(h)[2] or 0) > 0), None)
            punten = [(_tijd(_veld(h, 'endTime', 'startTime', 'timeWindow', 'date')), _saas_klasse(h)) for h in hist]
            regels.append({'source': 'Datto SaaS Protection', 'customer': klant, 'name': f'{product} - {app}', 'kind': 'SaaS', 'saasId': sid,
                           'week': _week(punten, nu), 'restore': 'saas',
                           'seats': {'total': totaal, 'perfect': perfect, 'withBackup': met}, 'dattoStatus': st,
                           'last': eind.isoformat() if eind else str(_veld(laatste, 'timeWindow', standaard='')),
                           'lastOk': ok_t.isoformat() if ok_t else '',
                           'lastPartial': deels_t.isoformat() if deels_t and deels_t != ok_t and not (ok_t and deels_t < ok_t) else '',
                           'status': k if k != 'unknown' else 'warn', 'message': '' if k == 'ok' else _saas_melding(st, totaal, perfect, met)})
        if not regels:
            regels.append({'source': 'Datto SaaS Protection', 'customer': klant, 'name': str(product), 'kind': 'SaaS', 'saasId': sid, 'last': '', 'lastOk': '',
                           'status': 'unknown', 'message': 'Geen back-uphistorie ontvangen.'})
        return regels
    with ThreadPoolExecutor(max_workers=3) as ex:
        return [x for l in ex.map(per, domeinen) for x in l]


_SAAS_INFO: dict = {}   # saasCustomerId -> {domain, sub (externalSubscriptionId), customer}
SEAT_SOORTEN = [('User', 'Gebruiker'), ('SharedMailbox', 'Gedeeld postvak'), ('Site', 'SharePoint-site'), ('TeamSite', 'Teamsite'), ('Team', 'Team')]
_SEATS: dict = {}


def _seat(s: dict, soort: str, label: str, nu: datetime) -> dict:
    """Eén beschermd onderdeel (gebruiker, postvak, site, team). De back-upstatus per seat is niet openbaar gedocumenteerd:
    meerdere veldnamen proberen en de veldnamen loggen."""
    naam = _veld(s, 'name', 'displayName', 'seatName', 'mainId', 'email', 'remoteId', standaard='(zonder naam)')
    adres = _veld(s, 'mainId', 'email', 'url', 'siteUrl', standaard='')
    staat = str(_veld(s, 'seatState', 'state', 'protectionStatus', standaard='') or '')
    bst = _veld(s, 'backupStatus', 'lastBackupStatus', 'status', 'lastBackupResult')
    laatste = _tijd(_veld(s, 'lastBackupDate', 'lastSuccessfulBackup', 'lastBackup', 'lastBackupTime', 'lastBackupDateTime'))
    fout = str(_veld(s, 'errorMessage', 'lastError', 'error', standaard='') or '')
    k = _klasse(bst) if bst is not None else 'unknown'
    melding = fout
    if re.search(r'pause', staat, re.I):
        k, melding = 'paused', 'Back-up staat op pauze.'
    elif re.search(r'archiv', staat, re.I):
        k, melding = 'archived', 'Gearchiveerd: gegevens bewaard, geen nieuwe back-ups (bijv. uit dienst).'
    elif re.search(r'unprotect|inactive|unlicens', staat, re.I):
        k, melding = 'unprotected', 'Niet beschermd.'
    elif laatste and k in ('ok', 'unknown'):
        k2, m2 = _beoordeel(laatste, nu, fout)
        k, melding = k2, m2 or melding
    if k in ('err', 'warn') and not melding and bst:
        melding = f'Laatste back-up: {bst}.'
    return {'name': str(naam), 'address': str(adres) if adres != naam else '', 'type': soort, 'typeLabel': label, 'state': staat,
            'status': k, 'message': melding, 'last': laatste.isoformat() if laatste else '', 'remoteId': str(_veld(s, 'remoteId', 'id', 'seatId', standaard='') or '')}


def _gelicentieerd(c: Ctx, sid: str, seats: list[dict]) -> tuple[set, str]:
    """E-mailadressen met een Microsoft 365-licentie bij de klant van deze SaaS-klant (tenant via het domein, 15 min onthouden)."""
    info = _SAAS_INFO.get(str(sid)) or {}
    doms = {info.get('domain') or ''} | {str(s['address'] or s['name']).split('@')[-1].lower() for s in seats if '@' in str(s['address'] or s['name'])}
    doms.discard('')
    tid = ''
    for k in (getattr(c.staat, 'klanten', None) or []):
        if not k.get('own') and str(k.get('domain') or '').lower() in doms:
            tid = k['id']
            break
    if not tid:
        for t in list((getattr(c.staat, 'tenants', None) or {}).values()):
            if any(str(d['id']).lower() in doms for d in (getattr(t, 'domeinen', None) or [])):
                tid = t.id
                break
    if not tid:
        return set(), ''
    item = _LIC.get(tid)
    if item and time.time() - item[0] < 900:
        return item[1], tid
    a = c.staat.auth
    try:
        g = Graph(lambda: a.token(tid, 'graph', interactief=False))
        users = g.all('/users?$select=userPrincipalName,mail,proxyAddresses,assignedLicenses,accountEnabled&$top=999')
    except Exception as e:  # noqa: BLE001 - geen toegang: dan zonder licentiecontrole
        log.info('Licenties voor SaaS-controle (%s): %s', tid, str(e)[:150])
        return set(), ''
    met = set()
    for u in users:
        if u.get('assignedLicenses') and u.get('accountEnabled', True):
            for x in [u.get('userPrincipalName'), u.get('mail')] + [p[5:] for p in (u.get('proxyAddresses') or []) if str(p).lower().startswith('smtp:')]:
                if x:
                    met.add(str(x).lower())
    _LIC[tid] = (time.time(), met)
    return met, tid


_LIC: dict = {}
# v2.149: 'Unlicense' is NIET archiveren: de seat wordt 'niet beschermd' en Datto wist de back-ups na 30 dagen (archiveren kan niet via de API;
# Datto archiveert zelf als de gebruiker uit Microsoft 365 verwijderd is). 'archiveren' blijft als oude naam voor 'stoppen'.
SEAT_ACTIE = {'activeren': ('License', 'beschermd (actief)'), 'stoppen': ('Unlicense', 'uit de back-up gehaald (Datto wist de gegevens na 30 dagen)'),
              'archiveren': ('Unlicense', 'uit de back-up gehaald (Datto wist de gegevens na 30 dagen)'), 'pauzeren': ('Pause', 'gepauzeerd (gegevens blijven bewaard, telt nog als licentie)')}


SEATS_PER_KEER = 100   # Datto neemt hooguit 100 onderdelen per bulkSeatChange


def seats_wijzigen(sid: str, sub: str, soort: str, actie: str, ids: list[str]) -> tuple[int, str]:
    """Onderdelen in Datto wijzigen, in blokken van 100: (aantal gelukt, foutmelding of ''). Stopt bij het eerste blok dat niet lukt."""
    import requests
    sl = _sleutels('datto')
    n, fout = 0, ''
    for i in range(0, len(ids), SEATS_PER_KEER):
        deel = ids[i:i + SEATS_PER_KEER]
        try:
            with _DATTO_SLOT:
                r = _DATTO_SESSIE.put(f'{DATTO}/saas/{sid}/{sub}/bulkSeatChange', json={'seat_type': soort, 'action_type': actie, 'ids': deel}, auth=sl,
                                      headers={'Accept': 'application/json'}, timeout=60)
        except requests.exceptions.RequestException as e:
            log.info('Datto bulkSeatChange %s %s: %s', sid, actie, type(e).__name__)
            fout = 'Datto gaf geen antwoord. Mogelijk is het toch doorgevoerd: kijk de stand na voordat je het opnieuw doet.'
            break
        if r.status_code >= 400:
            log.info('Datto bulkSeatChange %s %s: %s %s', sid, actie, r.status_code, r.text[:300])
            fout = f'Datto weigert de wijziging ({r.status_code}): {r.text[:200]}'
            break
        n += len(deel)
    _SEATS.pop(sid, None)
    return n, fout


@api('bk.saas.seat')
def bk_saas_seat(c: Ctx, b: dict) -> dict:
    """{id (saasCustomerId), type (User/SharedMailbox/Site/TeamSite/Team), ids: [remoteId], actie: activeren|stoppen|pauzeren}:
    seats in Datto SaaS Protection beschermen, uit de back-up halen of pauzeren (Datto bulkSeatChange; let op: actief kost een licentie).
    Geeft {ok: aantal gelukt, failed: aantal niet, error}."""
    _zet_auth(c)
    sid = str(b.get('id') or '')
    actie = SEAT_ACTIE.get(b.get('actie'))
    ids = list(dict.fromkeys(str(x) for x in (b.get('ids') or []) if str(x)))
    if not sid or not actie or not ids:
        raise ApiFout('Kies de onderdelen en wat er moet gebeuren.')
    sub = (_SAAS_INFO.get(sid) or {}).get('sub')
    if not sub:
        for d in _datto_alle('/saas/domains'):
            if str(_veld(d, 'saasCustomerId', 'customerId', 'id')) == sid:
                sub = _veld(d, 'externalSubscriptionId', 'subscriptionId', standaard='')
                break
    if not sub:
        raise ApiFout('Het Datto-abonnement van deze klant is niet gevonden (externalSubscriptionId).')
    n, fout = seats_wijzigen(sid, sub, str(b.get('type') or 'User'), actie[0], ids)
    if not n:
        raise ApiFout(fout)
    c.L(f"Datto SaaS Protection: {n} onderdeel/onderdelen {actie[1]}" + (f'; {len(ids) - n} niet: {fout}' if fout else '') + '.')
    return {'ok': n, 'failed': len(ids) - n, 'error': fout}


# Datto geeft per gebruiker geen back-upresultaat (velden per seat: billable, dateAdded, mainId, name, remoteId, seatState, seatType).
# Per dienst (Exchange, OneDrive, SharePoint, Teams) wel, per dag. Actieve onderdelen krijgen daarom de status en de week van de
# dienst(en) waar ze in zitten: gebruiker = Exchange + OneDrive, gedeeld postvak = Exchange, site = SharePoint, team = Teams.
DIENST_VAN = {'User': r'exchange|mail|onedrive', 'SharedMailbox': r'exchange|mail', 'Site': r'sharepoint|site', 'TeamSite': r'sharepoint|site', 'Team': r'teams'}
_RANG = {'err': 3, 'warn': 2, 'ok': 1, '': 0}


def _dienst_status(sid: str, seats: list[dict], nu: datetime) -> None:
    try:
        j = _datto_get(f'/saas/{sid}/applications', {'daysUntil': 7})
    except ApiFout as e:
        log.info('SaaS-diensten voor seats (%s): %s', sid, e)
        return
    diensten = []
    for app, hist in _historie(j):
        hist = [h for h in hist if isinstance(h, dict)]

        def klasse_dag(h):
            kk = _klasse(_veld(h, 'status', 'result', standaard=''))
            tt, pp = h.get('activeServiceCount') or h.get('totalServiceCount'), h.get('activeServiceWithPerfectBackupCount')
            return 'warn' if kk == 'ok' and tt and pp is not None and pp < tt else kk
        punten = [(_tijd(_veld(h, 'endTime', 'startTime', 'timeWindow', 'date')), klasse_dag(h)) for h in hist]
        laatste = sorted(hist, key=lambda h: str(_veld(h, 'endTime', 'startTime', 'timeWindow', 'date', standaard='')))[-1] if hist else {}
        eind = _tijd(_veld(laatste, 'endTime', 'startTime')) if laatste else None
        diensten.append({'app': str(app), 'week': _week(punten, nu), 'status': klasse_dag(laatste) if laatste else 'unknown', 'last': eind})
    if not diensten:
        return
    for s in seats:
        if s['status'] not in ('ok', 'unknown'):   # pauze, gearchiveerd, niet beschermd: geen dienststatus
            continue
        bij = [d for d in diensten if re.search(DIENST_VAN.get(s['type'], r'^$'), d['app'], re.I)]
        if not bij:
            continue
        dagen: dict = {}
        for d in bij:
            for x in d['week'] or []:
                o = dagen.get(x['d'])
                if not o or _RANG.get(x['s'], 0) > _RANG.get(o['s'], 0):
                    dagen[x['d']] = dict(x)
        st = max((d['status'] for d in bij), key=lambda k: _RANG.get(k, 0))
        laatst = max((d['last'] for d in bij if d['last']), default=None)
        namen = ' + '.join(d['app'] for d in bij)
        s.update(week=[dagen[k] for k in sorted(dagen)], viaService=namen, last=s['last'] or (laatst.isoformat() if laatst else ''),
                 status=st if st in ('ok', 'warn', 'err') else s['status'],
                 message=s['message'] or ('' if st == 'ok' else f'{namen}: laatste back-up {"gedeeltelijk" if st == "warn" else "mislukt"} (resultaat van de dienst; Datto geeft geen resultaat per gebruiker).'))


@api('bk.saas.seats')
def bk_saas_seats(c: Ctx, b: dict) -> dict:
    """SaaS Protection per gebruiker, gedeeld postvak, SharePoint-site en team; problemen bovenaan. 5 min in het geheugen."""
    _zet_auth(c)
    sid = str(b.get('id') or '').strip()
    if not sid:
        raise ApiFout('Geen SaaS-klant opgegeven.')
    oud = _SEATS.get(sid)
    if oud and not b.get('fresh') and time.time() - oud['t'] < 300:
        return oud['r']
    nu = datetime.now(timezone.utc)

    def soort(x):
        code, label = x
        try:
            lijst = _datto_alle(f'/saas/{sid}/seats', {'seatType': code})
        except ApiFout as e:
            if e.status in (400, 404):   # soort bestaat niet bij deze klant (bijv. geen Teams)
                return [], ''
            return [], f'{label}: {e}'
        if lijst:
            _velden_loggen('SaaS-seat', lijst[0])
        return [_seat(s, code, label, nu) for s in lijst if isinstance(s, dict)], ''
    with ThreadPoolExecutor(max_workers=3) as ex:
        res = list(ex.map(soort, SEAT_SOORTEN))
    seats = [s for l, _ in res for s in l]
    met_lic, tid = _gelicentieerd(c, sid, [s for s in seats if s['type'] in ('User', 'SharedMailbox')]) if seats else (set(), '')
    for s in seats:
        if s['status'] == 'unprotected' and s['type'] == 'User':
            adres = str(s['address'] or s['name']).lower()
            if adres in met_lic:
                s.update(status='err', licensed=True, message='Niet beschermd, maar heeft wel een Microsoft 365-licentie: beschermen. Uit dienst? Dan eerst de licentie eraf halen.')
            elif tid:
                s['message'] = 'Niet beschermd (geen Microsoft 365-licentie): geen actie nodig.'
    _dienst_status(sid, seats, nu)
    volgorde = {'err': 0, 'warn': 1, 'paused': 2, 'unprotected': 3, 'unknown': 4, 'archived': 5, 'ok': 6}
    seats.sort(key=lambda s: (volgorde.get(s['status'], 3), s['typeLabel'], s['name'].lower()))
    tel = {k: sum(1 for s in seats if s['status'] == k) for k in volgorde}
    per = {label: sum(1 for s in seats if s['typeLabel'] == label) for _, label in SEAT_SOORTEN}
    r = {'seats': seats, 'counts': tel, 'perType': {k: v for k, v in per.items() if v}, 'errors': [f for _, f in res if f],
         'statusKnown': any(s['status'] not in ('unknown', 'archived', 'unprotected') for s in seats), 'licenseChecked': bool(tid)}
    _SEATS[sid] = {'t': time.time(), 'r': r}
    return r


# ---------------------------------------------------------------- Unitrends (UniView)
_UT_TOKEN: dict = {}


def _ut_token(sleutels=None, vers: bool = False) -> str:
    if not vers and _UT_TOKEN.get('tot', 0) > time.time() + 60:
        return _UT_TOKEN['token']
    sl = sleutels or _sleutels('unitrends')
    if not sl:
        raise ApiFout('Geen Unitrends-sleutels ingesteld.')
    r = _verstuur(_sessie(), 'POST', UT_TOKEN, data={'grant_type': 'client_credentials'}, auth=sl, timeout=30)
    if r.status_code >= 400:
        raise ApiFout(f'Unitrends-aanmelding mislukt ({r.status_code}). Controleer Client-ID en secret.', r.status_code)
    j = r.json()
    if sleutels is None:
        _UT_TOKEN.update(token=j['access_token'], tot=time.time() + int(j.get('expires_in') or 3600))
    return j['access_token']


def _ut_alle(pad: str, params: dict | None = None) -> list[dict]:
    uit, pagina = [], 1
    while pagina <= 100:
        r = _verstuur(_sessie(), 'GET', UT + pad, params={**(params or {}), 'page_number': pagina, 'page_size': 500},
                      headers={'Authorization': 'Bearer ' + _ut_token(), 'Accept': 'application/json'}, timeout=60)
        if r.status_code >= 400:
            raise ApiFout(f'Unitrends {r.status_code}: {r.text[:200]}', r.status_code)
        items = r.json() if r.content else []
        if not isinstance(items, list):   # nooit stil als 'niets gevonden' tonen
            raise ApiFout('Unitrends gaf een onverwacht antwoord bij ' + pad)
        uit.extend(items)
        totaal = int(r.headers.get('Paging-Total-Pages') or 1)
        if pagina >= totaal or not items:
            break
        pagina += 1
    return uit


def _unitrends(nu: datetime) -> list[dict]:
    van = (nu - timedelta(days=7)).strftime('%Y-%m-%dT%H:%M:%SZ')
    with ThreadPoolExecutor(max_workers=4) as ex:
        fk = ex.submit(_ut_alle, '/v1/customers')
        fa = ex.submit(_ut_alle, '/v1/appliances')
        fs = ex.submit(_ut_alle, '/v1/assets', {'include[backups]': 'last'})
        fb = ex.submit(_ut_alle, '/v1/backups', {'status': 'Successful', 'start_time_from': van})
        klanten, apps, assets, gelukt = fk.result(), fa.result(), fs.result(), fb.result()
    log.info('Back-up Unitrends: %d klanten, %d appliances, %d onderdelen, %d geslaagde back-ups in 7 dagen', len(klanten), len(apps), len(assets), len(gelukt))
    namen = {k.get('id'): k.get('name') or '(onbekende klant)' for k in klanten}
    laatste_ok: dict[str, datetime] = {}
    for b in gelukt:
        t = _tijd(b.get('complete_time') or b.get('start_time'))
        k = b.get('asset_key')   # asset_tag is het nummer van de appliance, niet van de server
        if t and k and (k not in laatste_ok or t > laatste_ok[k]):
            laatste_ok[k] = t
    uit = []
    for a in apps:
        uit.append({'source': 'Unitrends', 'customer': namen.get(a.get('customer_id'), '(onbekende klant)'), 'name': f"{a.get('name') or a.get('asset_tag')} (appliance)",
                    'kind': 'Appliance', 'last': '', 'lastOk': '', 'status': 'ok' if a.get('is_online') else 'err',
                    'message': '' if a.get('is_online') else 'Appliance offline.'})
    for s in assets:
        lb = s.get('last_backup') or {}
        ok_t = laatste_ok.get(s.get('key'))
        if _klasse(lb.get('status')) == 'ok':
            ok_t = ok_t or _tijd(lb.get('complete_time') or lb.get('start_time'))
        fout = '' if _klasse(lb.get('status')) in ('ok', 'unknown') else f"Laatste back-up: {lb.get('status')}"
        status, melding = _beoordeel(ok_t, nu, fout)
        if not lb and not ok_t:
            status, melding = 'unknown', 'Geen back-up in de afgelopen 7 dagen gevonden (mogelijk niet beveiligd).'
        uit.append({'source': 'Unitrends', 'customer': namen.get(s.get('customer_id'), '(onbekende klant)'), 'name': s.get('name') or s.get('asset_tag') or '?',
                    'kind': s.get('type') or 'Asset', 'last': (_tijd(lb.get('start_time')) or '') and _tijd(lb.get('start_time')).isoformat(),
                    'lastOk': ok_t.isoformat() if ok_t else '', 'status': status, 'message': melding, 'restore': 'unitrends'})
    return uit


def _uniview_epb(nu: datetime) -> list[dict]:
    """UniView Endpoint Backup: servers en pc's die rechtstreeks naar de cloud gaan. Staat NIET in /v1/assets."""
    assets = _ut_alle('/api/epb/v1/assets')
    log.info('Back-up UniView Endpoint Backup: %d onderdelen, statussen %s', len(assets), sorted({str(a.get('status')) for a in assets})[:12])
    uit = []
    for a in assets:
        ok_t, online = _tijd(a.get('lastSuccessfulBackupTimestamp')), _tijd(a.get('lastOnlineTimestamp'))
        if a.get('backupEnabled') is False:
            status, melding = 'paused', 'Back-up staat uit in UniView.'
        else:
            status, melding = _beoordeel(ok_t, nu, f"Status in UniView: {a.get('status')}" if _klasse(a.get('status')) == 'err' else '')
            if status in ('warn', 'err') and online and (nu - online) > timedelta(hours=OK_UUR):
                melding += f' Laatst online: {int((nu - online).total_seconds() // 86400)} dag(en) geleden.'
        uit.append({'source': 'UniView Endpoint Backup', 'customer': a.get('customerName') or '(onbekende klant)', 'name': a.get('name') or a.get('id') or '?', 'uid': a.get('id') or '',
                    'kind': 'Server' if 'server' in str(a.get('os') or '').lower() else 'Endpoint', 'last': ok_t.isoformat() if ok_t else '', 'lastOk': ok_t.isoformat() if ok_t else '',
                    'status': status, 'message': melding, 'restore': 'unitrends'})
    return uit


# ---------------------------------------------------------------- Overzicht (achtergrondklus)
# Het ophalen kan bij veel klanten minuten duren (Datto geeft per apparaat de agents apart). Daarom draait het op de
# achtergrond (eigen verbindingen) en toont het scherm direct wat er al binnen is; elke bron vult zich zodra die klaar is.
_CACHE: dict = {}
_JOB: dict = {'bezig': False, 'start': 0.0, 'eind': 0.0, 'bronnen': {}}
_job_lock = threading.Lock()
OPNIEUW, OPNIEUW_SEC = 5, 180   # na een storing bij de bron: zo vaak en met zoveel seconden ertussen
VERS_SEC = 300   # zolang wordt een afgerond overzicht hergebruikt (Vernieuwen haalt altijd opnieuw op)


def _taken() -> dict:
    t = {}
    if _sleutels('datto'):
        t.update({'Datto BCDR': _bcdr, 'Datto Endpoint Backup': _dtc, 'Datto SaaS Protection': _saas})
    if _sleutels('unitrends'):
        t.update({'Unitrends': _unitrends, 'UniView Endpoint Backup': _uniview_epb})
    return t


def _start() -> None:
    taken = _taken()
    with _job_lock:
        if _JOB['bezig']:
            return
        oud = _JOB['bronnen']
        _JOB.update(bezig=True, start=time.time(), bronnen={k: {'status': 'bezig', 'items': (oud.get(k) or {}).get('items') or [], 'fout': '', 'sec': 0} for k in taken})
    nu = datetime.now(timezone.utc)

    def een(naam: str, fn) -> None:
        begin = time.time()
        try:
            items = fn(nu)
            with _job_lock:
                _JOB['bronnen'][naam].update(status='klaar', fout='', items=items, sec=round(time.time() - begin))
            try:
                _dagen_bewaren(items)
            except Exception as e:  # noqa: BLE001
                log.info('Back-up: dagen bewaren: %s', str(e)[:120])
        except Exception as e:  # noqa: BLE001
            log.info('Back-up %s niet gelukt: %s', naam, str(e)[:300])
            with _job_lock:
                _JOB['bronnen'][naam].update(status='fout', fout=str(e)[:300], sec=round(time.time() - begin))
        log.info('Back-up %s: %.0f s', naam, time.time() - begin)

    def alles() -> None:
        try:
            with ThreadPoolExecutor(max_workers=4) as ex:
                list(ex.map(achtergrond_fn(lambda kv: een(*kv)), taken.items()))
        finally:
            with _job_lock:
                _JOB.update(bezig=False, eind=time.time())
                gestart = _JOB['start']
                kapot = [k for k, v in _JOB['bronnen'].items() if v['fout'] == STORING]
        for _ in range(OPNIEUW):   # alleen de bron met een storing opnieuw, tot hij het weer doet
            if not kapot:
                return
            time.sleep(OPNIEUW_SEC)
            if _JOB['start'] != gestart or _JOB['bezig']:   # intussen vernieuwd of afgemeld
                return
            for naam in kapot:
                achtergrond_fn(lambda n=naam: een(n, taken[n]))()
            kapot = [k for k in kapot if (_JOB['bronnen'].get(k) or {}).get('fout') == STORING]
    threading.Thread(target=alles, daemon=True, name='backup').start()


# ---------------------------------------------------------------- Toewijzing van onderdelen aan een klant (gedeeld)
# Datto Endpoint Backup kent alleen de Datto-organisatie; staan de apparaten van veel klanten in één organisatie
# (bijv. die van Justdata zelf), dan wijs je ze hier per apparaat toe aan de echte klant. Gedeeld via SharePoint.
def item_sleutel(it: dict) -> str:
    return f"{it.get('source') or ''}|{it.get('device') or it.get('uid') or ''}|{it.get('name') or ''}".lower()


def toewijzingen() -> dict:
    try:
        w = GEDEELD.lees_raw('backup-toewijzing', 120)
        return json.loads(w) if w else {}
    except Exception:  # noqa: BLE001 - zonder toewijzingen gewoon de Datto-indeling
        return {}


# v2.135: wat de app per dag heeft gezien, gedeeld met collega's. Zo blijft de week compleet, ook al geeft Datto alleen de laatste back-ups door.
DAGEN = 'backup-dagen'
_LETTER = {'ok': 'o', 'warn': 'w', 'err': 'e'}
_DAG_LOCK = threading.Lock()


def _dagsleutel(it: dict) -> str:
    return format(zlib.crc32(item_sleutel(it).encode()), '08x')


def _dagen_lezen(vers: bool = False) -> dict:
    try:
        w = GEDEELD.lees_raw(DAGEN, 0 if vers else 300)
        return json.loads(w) if w else {}
    except Exception:  # noqa: BLE001 - dan alleen wat de bron zelf geeft
        if vers:
            raise
        return {}


def _dagen_bewaren(items: list) -> None:
    """{dag: {onderdeel: letter}}: alleen schrijven als er iets nieuws bij komt (een dag kan van mislukt naar geslaagd gaan)."""
    nieuw = {}
    for it in items:
        for x in it.get('week') or []:
            if x['s'] in _LETTER:
                nieuw[(x['d'], _dagsleutel(it))] = _LETTER[x['s']]
    beter = lambda a, b: 'ewo'.index(a) > 'ewo'.index(b) if b else True  # noqa: E731
    bekend = _dagen_lezen()
    if not any(beter(v, (bekend.get(d) or {}).get(k)) for (d, k), v in nieuw.items()):
        return
    with _DAG_LOCK:
        al = _dagen_lezen(True)
        grens = (date.today() - timedelta(days=8)).isoformat()
        al = {d: v for d, v in al.items() if d >= grens}
        for (d, k), v in nieuw.items():
            if d >= grens and beter(v, al.get(d, {}).get(k)):
                al.setdefault(d, {})[k] = v
        GEDEELD.schrijf_raw(DAGEN, json.dumps(al, separators=(',', ':')))


def _week_aanvullen(it: dict, dagen: dict) -> dict:
    if not any(x['s'] == '?' for x in it.get('week') or []):
        return it
    k = _dagsleutel(it)
    woord = {v: n for n, v in _LETTER.items()}
    return {**it, 'week': [{**x, 's': woord.get((dagen.get(x['d']) or {}).get(k), '?')} if x['s'] == '?' else x for x in it['week']]}


def _stand() -> dict:
    with _job_lock:
        bronnen = {k: dict(v) for k, v in _JOB['bronnen'].items()}
        bezig = _JOB['bezig']
        eind = _JOB['eind']
    toew, dagen = toewijzingen(), _dagen_lezen()
    items = []
    for v in bronnen.values():
        if v['status'] == 'fout':
            continue
        for it in v['items']:
            sl = item_sleutel(it)
            it = {**_week_aanvullen(it, dagen), 'key': sl}
            doel = toew.get(sl)
            if not doel and it.get('source') == 'Datto BCDR' and it.get('device') and it['customer'] in (NOG, '(onbekende klant)'):
                doel = toew.get(f"datto bcdr||{it['device']} (appliance)".lower())   # apparaat toegewezen: ook de servers waarvan de klant niet bekend is
            if doel:
                it.update(origin=it['customer'], customer=doel)
            items.append(it)
    klanten: dict[str, dict] = {}
    volgorde = {'err': 0, 'warn': 1, 'unknown': 2, 'paused': 3, 'ok': 4}
    for it in items:
        naam = str(it['customer'] or '(onbekende klant)').strip()
        k = klanten.setdefault(naam.lower(), {'name': naam, 'sources': set(), 'counts': {'ok': 0, 'warn': 0, 'err': 0, 'unknown': 0, 'paused': 0}, 'items': []})
        k['sources'].add(it['source'])
        k['counts'][it['status']] = k['counts'].get(it['status'], 0) + 1
        k['items'].append(it)
    lijst = []
    for k in klanten.values():
        k['items'].sort(key=lambda x: (volgorde.get(x['status'], 9), x['source'], str(x['name']).lower()))
        k['status'] = 'err' if k['counts']['err'] else 'warn' if k['counts']['warn'] else 'unknown' if k['counts']['unknown'] else 'ok'
        k['sources'] = sorted(k['sources'])
        lijst.append(k)
    lijst.sort(key=lambda k: (volgorde.get(k['status'], 9), k['name'].lower()))
    return {'customers': lijst, 'busy': bezig, 'progress': {k: {'status': v['status'], 'sec': v['sec'], 'count': len(v['items'])} for k, v in bronnen.items()},
            'errors': {k: v['fout'] for k, v in bronnen.items() if v['status'] == 'fout'}, 'sources': list(bronnen),
            'at': datetime.fromtimestamp(eind).strftime('%H:%M') if eind else '', 'configured': bool(bronnen) or bool(_taken())}


@api('bk.overzicht')
def bk_overzicht(c: Ctx, b: dict) -> dict:
    """Geeft direct de huidige stand terug en start zo nodig een nieuwe ophaalklus (de interface vraagt elke 2 s opnieuw)."""
    _zet_auth(c)
    with _job_lock:
        bezig, eind, leeg = _JOB['bezig'], _JOB['eind'], not _JOB['bronnen']
    if not bezig and (b.get('fresh') or leeg or time.time() - eind > VERS_SEC):
        _start()
    return _stand()


# ---------------------------------------------------------------- Controles afvinken (SharePoint Justdata, gedeeld)
class Controles:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.site = self.lijst_id = ''
        self._mij: dict = {}

    def _g(self, c: Ctx) -> Graph:
        a = c.staat.auth
        eis_justdata(c.staat)
        return Graph(lambda: a.token(a.home_tenant, 'partner'))

    def _lijst(self, c: Ctx) -> tuple[Graph, str, str]:
        g = self._g(c)
        with self.lock:
            if not self.lijst_id:
                site = _root_site(g)
                l = g.get(f"/sites/{site}/lists?$filter=displayName eq '{LIJST}'&$select=id").get('value') or []
                if l:
                    lid = l[0]['id']
                else:
                    lid = g.post(f'/sites/{site}/lists', {'displayName': LIJST, 'description': 'Back-upcontroles van de servicedesk (app Microsoft 365 beheer)',
                                                          'columns': [{'name': 'Klant', 'text': {}}, {'name': 'Uitkomst', 'text': {}},
                                                                      {'name': 'Opmerking', 'text': {'allowMultipleLines': True, 'textType': 'plain'}},
                                                                      {'name': 'Ticket', 'text': {}}],
                                                          'list': {'template': 'genericList', 'hidden': False}})['id']
                    log.info('SharePoint-lijst %s aangemaakt', LIJST)
                self.site, self.lijst_id = site, lid
            return g, self.site, self.lijst_id

    def lijst(self, c: Ctx, dagen: int = 45) -> tuple[list[dict], str]:
        k = self._mij.get(dagen)
        if k and time.time() - k[0] < 60:
            return k[1], k[2]
        uit = self._lijst_ophalen(c, dagen)
        self._mij[dagen] = (time.time(), *uit)
        return uit

    def _lijst_ophalen(self, c: Ctx, dagen: int = 45) -> tuple[list[dict], str]:
        grens = (datetime.now(timezone.utc) - timedelta(days=dagen)).strftime('%Y-%m-%dT%H:%M:%SZ')
        try:
            g, site, lid = self._lijst(c)
            items = [it for it in g.all(f"/sites/{site}/lists/{lid}/items?$expand=fields($select=Title,Klant,Uitkomst,Opmerking,Ticket)&$top=500")
                     if str(it.get('createdDateTime') or '') >= grens]
            items.sort(key=lambda it: str(it.get('createdDateTime') or ''), reverse=True)
            uit = [{'id': it['id'], 'customer': (it.get('fields') or {}).get('Klant') or '', 'result': (it.get('fields') or {}).get('Uitkomst') or '',
                    'note': (it.get('fields') or {}).get('Opmerking') or '', 'ticket': (it.get('fields') or {}).get('Ticket') or '',
                    'at': it.get('createdDateTime') or '', 'by': ((it.get('createdBy') or {}).get('user') or {}).get('displayName') or ''} for it in items]
            return uit, 'sharepoint'
        except Exception as e:  # noqa: BLE001
            log.info('Back-upcontroles: SharePoint niet beschikbaar (%s), lokaal', str(e)[:200])
            alle = lokaal.lees(LOKAAL, []) or []
            return [x for x in alle if x.get('at', '') >= grens], 'lokaal'

    def toevoegen(self, c: Ctx, rij: dict) -> str:
        velden = {'Title': f"{rij['customer']} {datetime.now():%Y-%m-%d}", 'Klant': rij['customer'], 'Uitkomst': rij['result'],
                  'Opmerking': rij.get('note') or '', 'Ticket': rij.get('ticket') or ''}
        try:
            g, site, lid = self._lijst(c)
            g.post(f'/sites/{site}/lists/{lid}/items', {'fields': velden})
            self._mij.clear()
            return 'sharepoint'
        except Exception as e:  # noqa: BLE001
            log.info('Back-upcontrole: opslaan in SharePoint niet gelukt (%s), lokaal', str(e)[:200])
            with _LOKAAL_LOCK:   # afvinken gaat voor meer klanten tegelijk
                alle = lokaal.lees(LOKAAL, []) or []
                alle.append({**rij, 'at': datetime.now(timezone.utc).isoformat(), 'by': (c.staat.auth.account or {}).get('username', '')})
                lokaal.schrijf(LOKAAL, alle[-3000:])
            return 'lokaal'


_LOKAAL_LOCK = threading.Lock()
CONTROLES = Controles()


@api('bk.toewijzen')
def bk_toewijzen(c: Ctx, b: dict) -> dict:
    """Onderdelen (sleutels uit het overzicht) toewijzen aan een klant, of de toewijzing opheffen (customer leeg)."""
    _zet_auth(c)
    sleutels = [str(k).lower() for k in (b.get('keys') or []) if str(k).strip()]
    klant = str(b.get('customer') or '').strip()[:120]
    if not sleutels:
        raise ApiFout('Kies eerst een of meer onderdelen.')

    def zet(m):
        for k in sleutels:
            if klant:
                m[k] = klant
            else:
                m.pop(k, None)
    wijzig_vers('backup-toewijzing', zet)   # echt vers: een collega kan net iets hebben toegewezen
    c.L(f'{len(sleutels)} onderdeel/onderdelen toegewezen aan {klant}.' if klant else f'Toewijzing van {len(sleutels)} onderdeel/onderdelen opgeheven.')
    return {'state': _stand()}   # meteen de nieuwe indeling: het onderdeel staat direct onder de klant


@api('bk.controles')
def bk_controles(c: Ctx, b: dict) -> dict:
    l, waar = CONTROLES.lijst(c, int(b.get('days') or 45))
    return {'checks': l, 'storage': waar}


@api('bk.afvinken')
def bk_afvinken(c: Ctx, b: dict) -> dict:
    klanten = [str(k) for k in (b.get('customers') or []) if str(k).strip()]
    uitkomst = str(b.get('result') or '')
    if not klanten or uitkomst not in ('OK', 'Actie nodig', 'Opgelost'):
        raise ApiFout('Kies een klant en een uitkomst.')
    notitie = str(b.get('note') or '')[:2000]
    with ThreadPoolExecutor(max_workers=6) as ex:
        plekken = list(ex.map(lambda k: CONTROLES.toevoegen(c, {'customer': k, 'result': uitkomst, 'note': notitie}), klanten))
    alleen_hier = [k for k, p in zip(klanten, plekken) if p != 'sharepoint']
    waar = 'lokaal' if alleen_hier else 'sharepoint'
    c.L(f"Back-upcontrole afgevinkt voor {len(klanten)} klant(en): {uitkomst}"
        + (f" (let op: {len(alleen_hier)} alleen op deze computer bewaard, SharePoint werkte niet mee)" if alleen_hier else '') + '.')
    geregistreerd = False
    try:
        from .h_autotask import bk_afgevinkt
        geregistreerd = bk_afgevinkt(klanten, uitkomst, notitie)
    except Exception as e:  # noqa: BLE001
        log.info('Back-upcontrole verzamelen: %s', e)
    return {'storage': waar, 'localOnly': alleen_hier, 'session': geregistreerd}


def opwarmen(staat) -> None:
    """Direct na het inloggen (op de achtergrond): koppelingen, afvinklijst, back-upoverzicht, e-mailbeveiliging en
    Autotask alvast ophalen, zodat die tabbladen meteen gevuld zijn."""
    begin = time.time()
    _AUTH['auth'] = staat.auth
    if not is_justdata(staat):
        return
    try:   # directie: collega's toegang geven tot de gedeelde lijsten als die ontbreekt (eens per sessie)
        from . import h_toegang
        threading.Thread(target=achtergrond_fn(lambda: h_toegang.auto(staat)), daemon=True).start()
    except Exception:  # noqa: BLE001
        pass
    if not GEDEELD.alles_lezen():
        return
    try:
        from .h_declaratie import start_sync
        start_sync(staat)   # declaraties die via de e-mailknoppen zijn afgehandeld ophalen (elke minuut)
    except Exception:  # noqa: BLE001
        pass
    try:
        from .h_klantrapportage import start as rapportplanner
        rapportplanner(staat)   # geplande klantrapportages versturen (elke 15 minuten kijken)
    except Exception:  # noqa: BLE001
        pass
    try:
        from .h_pfsense import start as pfsense
        pfsense(staat)   # dagelijkse back-up en uitlezen van de pfSenses (ook voor de netwerkdocumentatie)
    except Exception:  # noqa: BLE001
        pass
    try:
        from .h_draytek import start as draytek
        draytek(staat)   # geplande firmware en herstarts, en twee keer per dag uitlezen
    except Exception:  # noqa: BLE001
        pass
    try:
        from .h_orbi import start as orbi
        orbi(staat)   # Orbi's: dataverbruik en satellieten elk half uur
    except Exception:  # noqa: BLE001
        pass
    try:
        from .h_baselinebewaking import start as baselines
        baselines(staat)   # baselines: dagelijkse back-up en controle (na 01:00, één app tegelijk)
    except Exception:  # noqa: BLE001
        pass
    try:
        try:
            from .h_aankondiging import planner as akplanner
            akplanner(staat)   # geplande aankondigingen aan medewerkers van klanten versturen (elke 5 minuten kijken)
        except Exception:  # noqa: BLE001
            pass
        try:
            from .h_saasbeleid import planner as saasplanner
            saasplanner(staat)   # Datto SaaS Protection gelijk houden met de mailboxlicenties (klanten met beleid 'automatisch')
        except Exception:  # noqa: BLE001
            pass
        try:
            from .h_printbeheer import planner as printerplanner
            printerplanner(staat)   # uitgelezen printers naar nieuwe groepsleden en eerder offline computers (elk uur)
        except Exception:  # noqa: BLE001
            pass
        try:
            from .h_portaal import planner as portaalplanner
            portaalplanner(staat)   # klantenportaal: aanvragen ophalen en de gegevens per klant eens per dag klaarzetten (elke 5 minuten kijken)
        except Exception:  # noqa: BLE001
            pass
        from .h_wulokaal import planner as updateplanner
        updateplanner(staat)   # patchbeheer instellen op computers die eerder uit stonden (elk uur)
    except Exception:  # noqa: BLE001
        pass
    c = SimpleNamespace(staat=staat)
    taken = [lambda: CONTROLES.lijst(c, 45)]
    if _taken():
        taken.append(_start)
    try:
        from . import h_dmarc
        if h_dmarc._sleutels():
            taken.append(lambda: h_dmarc._start(30))
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import h_autotask
        if h_autotask._sleutel():
            taken.append(lambda: (h_autotask._instellingen(), h_autotask._klanten(), h_autotask._ik(h_autotask._at())))
            def mijn_dag():   # startpagina alvast ophalen (dash.mijn start de onderdelen op de achtergrond)
                from .context import API as _API, Ctx as _Ctx
                _API['dash.mijn'](_Ctx(staat, 'dash.mijn'), {'warm': True})
            taken.insert(0, mijn_dag)
            taken.append(lambda: (__import__('m365beheer.h_pax8', fromlist=['x']).opwarmen(), __import__('m365beheer.h_pax8', fromlist=['x']).auto_bijwerken()))
            taken.append(lambda: __import__('m365beheer.h_pax8inkoop', fromlist=['x']).opwarmen(staat))   # Pax8-scherm direct gevuld
            taken.append(lambda: __import__('m365beheer.h_voorraad', fromlist=['x']).herstel_alles(h_autotask._at()))
            taken.append(lambda: __import__('m365beheer.h_documentatie', fromlist=['x']).inhalen())   # audit B11: geplande projectdocumentatie na een herstart   # v2.126.3: tickets en voorraad rechtzetten
            def vooraf():   # bedrijfsnamen, apparaten en eigen tickets: daarna openen die schermen direct
                from . import h_management, h_omgevingen, h_rmm
                h_management.alle_bedrijven(h_autotask._at())
                if h_rmm._sleutels():
                    h_rmm._sites()
                    h_rmm._apparaten()
                    h_omgevingen.auto_servers()
                h_autotask.druk_meten(h_autotask._at())
            taken.insert(0, vooraf)
            for ent in ('Tickets', 'Projects', 'Tasks'):   # keuzelijsten (statussen e.d.): één keer per sessie
                taken.append(lambda ent=ent: h_autotask._at().picklists(ent))
    except Exception:  # noqa: BLE001
        pass
    with ThreadPoolExecutor(max_workers=7) as ex:
        for f in [ex.submit(achtergrond_fn(t)) for t in taken]:
            try:
                f.result()
            except Exception as e:  # noqa: BLE001
                log.info('Opwarmen: %s', str(e)[:200])
    log.info('Opwarmen na inloggen: %.1f s', time.time() - begin)


def vergeet_koppelingen() -> None:
    """Bij afmelden en vóór elke nieuwe login: alle sleutels, tokens en opgehaalde gegevens van de
    Justdata-koppelingen uit het geheugen wissen (een volgende login, bijv. van een andere organisatie, ziet niets)."""
    try:
        from . import h_console
        h_console.sluit_alles('afgemeld')   # eerst, zolang de koppelingen er nog zijn (verslag op het ticket)
    except Exception:  # noqa: BLE001
        pass
    _AUTH.clear()
    _ROOT.clear()
    try:
        from . import h_edr, h_unifi
        h_edr.vergeet()
        h_unifi.vergeet()
        from . import h_pfsense
        h_pfsense.vergeet()
        from . import h_draytek
        h_draytek.vergeet()
        from . import h_orbi
        h_orbi.vergeet()
        from . import h_winupdates
        h_winupdates.vergeet()
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import h_pax8concept, h_rmminfo, h_rmmmeldingen, h_siemsoc, h_ticketextra
        for m in (h_rmminfo, h_rmmmeldingen, h_ticketextra, h_siemsoc, h_pax8concept):
            m.vergeet()
    except Exception:  # noqa: BLE001
        pass
    try:
        from . import h_inky
        h_inky.vergeet()
        from . import h_inkybeleid
        h_inkybeleid.sluit()
    except Exception:  # noqa: BLE001
        pass
    g = GEDEELD
    with g.lock:
        g.site = g.lijst_id = ''
        g.cache.clear()
        g.geladen = 0.0
    with CONTROLES.lock:
        CONTROLES.site = CONTROLES.lijst_id = ''
        CONTROLES._mij.clear()
    for d in (_UT_TOKEN, _CACHE):
        d.clear()
    with _job_lock:
        _JOB.update(bezig=False, start=0.0, eind=0.0, bronnen={})
    for naam in ('h_dmarc', 'h_autotask', 'h_itglue', 'h_advies', 'h_servicecall', 'h_rmm', 'h_voorraad', 'h_inventaris', 'h_sales', 'h_todo', 'h_meldingen', 'h_inlog', 'h_scherm'):
        try:
            import importlib
            importlib.import_module(f'.{naam}', __package__).vergeet()
        except Exception as e:  # noqa: BLE001
            log.info('Wissen %s: %s', naam, e)


# ---------------------------------------------------------------- Restore (v2.70)
# De Datto-API's (BCDR, Endpoint Backup, SaaS Protection) hebben geen restore-functie: terugzetten gebeurt in de Datto-portal.
# De app regelt de rest: ticket (actief, bestaand of snel nieuw), notitie en tijdregistratie vanaf de start tot 'Klaar', en
# opent de juiste portal-pagina. Adressen per soort instelbaar (gedeeld 'backup-portal'), {serial} / {saas} / {naam} worden ingevuld.
# v2.75.4/5 (keuze Justdata): BCDR naar de apparaatstatus in de Datto-portal, Endpoint Backup (v1) naar status/endpoint-backup, Unitrends naar het UniView-dashboard
# van Justdata, SaaS Protection per klant naar de eigen restore-pagina (backupify, per klant een andere server; staat niet in de
# API, dus eenmalig per klant geplakt en gedeeld bewaard in 'saas-restore' {saasCustomerId: url}). Geen algemene pagina's meer.
PORTAL_STD = {'bcdr': 'https://portal.dattobackup.com/device/status/combined', 'dtc': 'https://portal.dattobackup.com/status/endpoint-backup',
              'saas': '', 'unitrends': 'https://justdatanl.backup.net/app/dbp/dashboard'}
_PORTAL_OUD = {'https://portal.dattobackup.com/continuity/devices', 'https://portal.dattobackup.com/', 'https://saasprotection.datto.com/',
               'https://login.backup.net/'}


def _portal() -> dict:
    try:
        eigen = json.loads(GEDEELD.lees_raw('backup-portal', 600) or '{}')
    except (ValueError, ApiFout):
        eigen = {}
    return {**PORTAL_STD, **{k: v for k, v in eigen.items() if k != 'saas' and v and v not in _PORTAL_OUD}}


def _saas_links() -> dict:
    try:
        return json.loads(GEDEELD.lees_raw('saas-restore', 600) or '{}') or {}
    except (ValueError, ApiFout):
        return {}


def saas_link_schoon(url: str, sid: str) -> str:
    """https://<server>.backupify.com/<saasCustomerId>/... -> https://<server>.backupify.com/<id>/o365 (moet bij deze klant horen)."""
    from urllib.parse import urlsplit
    u = urlsplit(str(url or '').strip())
    delen = [d for d in u.path.split('/') if d]
    if u.scheme != 'https' or not u.hostname or not u.hostname.endswith('.backupify.com') or not delen or not delen[0].isdigit():
        raise ApiFout('Dit is geen restore-link van Datto SaaS Protection. Die ziet eruit als https://...backupify.com/<nummer>/o365')
    if sid and delen[0] != str(sid) and delen[0] in _SAAS_INFO:   # aantoonbaar de link van een andere klant
        raise ApiFout(f'Deze link hoort bij klantnummer {delen[0]}, maar deze klant heeft in Datto SaaS Protection nummer {sid}. Open de juiste klant en kopieer die link.')
    return f'https://{u.hostname}/{delen[0]}/{delen[1] if len(delen) > 1 and re.fullmatch(r"[a-z0-9]+", delen[1]) else "o365"}'


@api('bk.saas.link')
def bk_saas_link(c: Ctx, b: dict) -> dict:
    """{saasId, url?}: restore-pagina van een klant in Datto SaaS Protection lezen of (iedereen bij Justdata) eenmalig vastleggen."""
    _zet_auth(c)
    sid = str(b.get('saasId') or '').strip()
    if not sid:
        raise ApiFout('Geen klantnummer van Datto SaaS Protection.')
    if b.get('url'):
        url = saas_link_schoon(b['url'], sid)
        wijzig_vers('saas-restore', lambda d: d.__setitem__(sid, url))
        c.L(f'Restore-pagina Datto SaaS Protection vastgelegd voor klantnummer {sid}.')
        return {'url': url}
    return {'url': _saas_links().get(sid) or ''}


@api('bk.portal')
def bk_portal(c: Ctx, b: dict) -> dict:
    """Lezen of (app-beheerder) instellen: adressen van de Datto-portal per soort, met {serial}, {saas}, {naam}."""
    _zet_auth(c)
    if b.get('set') is not None:
        from .rechten import eis_beheerder
        eis_beheerder(c)
        if any(str(v or '').strip() and not str(v).strip().startswith('https://') for k, v in b['set'].items() if k in PORTAL_STD):
            raise ApiFout('Een portal-adres begint met https://. Er is niets gewijzigd.')
        d = {k: str(v).strip() for k, v in b['set'].items() if k in PORTAL_STD and str(v or '').strip()}
        GEDEELD.schrijf_raw('backup-portal', json.dumps(d) if d else None)
        c.L('Adressen Datto-portal (restore) opgeslagen.')
    return {'portal': _portal()}


@api('bk.restore.start')
def bk_restore_start(c: Ctx, b: dict) -> dict:
    """{item: {source, name, customer, kind, serial?, saasId?, restore}, what, scope, ticketId?, ticketNumber?, new?: {companyId, companyName, title}}:
    restore vastleggen op een ticket (bestaand of nieuw), de registratie start (tijd tot 'Klaar') en het portal-adres terug."""
    from . import h_autotask as A
    from .h_ticketlog import voeg
    _zet_auth(c)
    it = b.get('item') or {}
    if (it.get('restore') or '') == 'saas' and not _saas_links().get(str(it.get('saasId') or '')):
        raise ApiFout('De restore-pagina van deze klant in Datto SaaS Protection is nog niet bekend. Plak hem eerst in het restorevenster.')
    wat = str(b.get('what') or '').strip()
    scope = str(b.get('scope') or '').strip()
    naam = str(it.get('name') or '')
    tekst = f"Restore gestart ({it.get('source') or 'back-up'}): {naam}" + (f" - {scope}" if scope else '') + (f". Wat: {wat}" if wat else '') + '.'
    ticket, notitie_fout = None, ''
    if b.get('new'):
        from .h_servicedesk import sd_ticket
        n = b['new']
        r = sd_ticket(c, {'companyId': n.get('companyId'), 'companyName': n.get('companyName'), 'title': str(n.get('title') or f'Restore {naam}')[:250],
                          'description': tekst, 'started': True})
        ticket = {'id': r['ticket']['id'], 'number': r['ticket'].get('number') or '', 'title': r['ticket'].get('title') or '', 'company': n.get('companyName') or ''}
    elif b.get('ticketId'):
        ticket = {'id': int(b['ticketId']), 'number': str(b.get('ticketNumber') or ''), 'title': str(b.get('ticketTitle') or ''), 'company': str(it.get('customer') or '')}
    if ticket:
        try:
            at = A._at()
            A._notitie(at, int(ticket['id']), f'Restore gestart: {naam}'[:250], tekst + '\nTerugzetten gebeurt in de Datto-portal; de tijd loopt in de app tot je op Klaar klikt.', A._instellingen())
        except ApiFout as e:
            log.info('Notitie bij restore: %s', e)
            notitie_fout = f'De notitie staat nog niet op het ticket: {str(e)[:200]}'
        voeg(int(ticket['id']), tekst[:1500], nummer=ticket.get('number') or '', wacht=True)
    if (it.get('restore') or '') == 'saas':
        url = _saas_links().get(str(it.get('saasId') or ''))
        if not url:
            raise ApiFout('De restore-pagina van deze klant in Datto SaaS Protection is nog niet bekend. Plak hem eerst in het restorevenster.')
    else:
        url = _portal().get(it.get('restore') or 'bcdr') or PORTAL_STD['bcdr']
    from urllib.parse import quote
    url = url.replace('{serial}', quote(str(it.get('serial') or ''))).replace('{saas}', quote(str(it.get('saasId') or ''))).replace('{naam}', quote(naam))
    c.L(tekst + (f" Ticket {ticket.get('number') or ticket['id']}." if ticket else ''))
    return {'ticket': ticket, 'url': url, 'kind': it.get('restore') or 'bcdr', 'noteError': notitie_fout}

