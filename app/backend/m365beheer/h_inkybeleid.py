"""INKY-instellingen per organisatie (v2.173): zien hoe het staat, in gewone taal aanpassen en terugdraaien.

De openbare API van INKY kent deze instellingen niet; het beheerscherm wel. Net als bij de handtekening (h_inkyvenster) opent de app dat scherm in een
eigen venster en logt de medewerker daar ZELF in. Daarna verdwijnt het venster uit beeld en blijft het open zolang het scherm gebruikt wordt, zodat je
maar een keer hoeft in te loggen voor alle klanten. Na een half uur zonder gebruik, of als de app sluit, gaat het dicht.
- Welke instellingen er zijn en wat ze betekenen: h_inkykeuzes.
- Opslaan: alleen wat gewijzigd is, daarna opnieuw lezen en vergelijken. Wijzigde iemand het intussen in INKY zelf, dan stopt de app.
- INKY kent overerving: wat bij een klant niet is ingesteld, komt van de hoofdorganisatie of van INKY. `bron` zegt per instelling waar die vandaan komt.
- Elke wijziging staat in het logboek van de klant (gedeeld, 'ik-beleid:<klant>') met de oude waarde, zodat je hem kunt terugdraaien.
Lezen live gecontroleerd op 2-1-2027; opslaan is nog niet bij een echte klant gedaan: eerst bij een klant proberen.
"""
from __future__ import annotations

import ipaddress
import logging
import re
import threading
import time
import uuid

from . import h_handtekening as HT, h_inky as IK, h_inkykeuzes as KZ, h_inkyvenster as V
from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, wijzig_vers

log = logging.getLogger('m365beheer')
STIL_MIN = 30
LANG_TALEN = {'nl': 'Nederlands', 'nl-be': 'Nederlands (België)', 'en-us': 'Engels (VS)', 'en-gb': 'Engels (VK)', 'de': 'Duits', 'fr': 'Frans', 'es-es': 'Spaans', 'it': 'Italiaans', 'pl': 'Pools', 'pt': 'Portugees',
              'tr': 'Turks', 'ar': 'Arabisch', 'uk': 'Oekraïens', 'ro': 'Roemeens', 'bg': 'Bulgaars', 'da': 'Deens', 'sv': 'Zweeds', 'no': 'Noors', 'fi': 'Fins', 'hu': 'Hongaars', 'cs': 'Tsjechisch', 'ru': 'Russisch', 'zh': 'Chinees'}

_KERN = ' '.join(f"bannerConfiguration {{ {' '.join(KZ.BANNER)} }}" if k == 'bannerConfiguration' else k for k in KZ.LEZEN)
_LEES = f'query JdBeleid($teamId: ID!) {{ team(teamId: $teamId) {{ teamId policySettings {{ {_KERN} availableLanguageOptions {{ languageCode }} }} policySettingsLineage {{ key sourceTeamId }} }} }}'
# los van de instellingen: weigert INKY een van deze vragen, dan blijft de rest gewoon werken
_EXTRA = {
    'leer': 'query JdLeer($teamId: ID!) { team(teamId: $teamId) { teamInfo { learningMode learningModeUntil } } }',
    'logo': 'query JdLogo($teamId: ID!) { team(teamId: $teamId) { bannerRenderingData { bannerLogo { sourceTeamId dataUri } } } }',
    'tips': ('query AiRecommendations($teamId: ID!, $limit: Int) { aiRecommendations(teamId: $teamId, limit: $limit) { total recommendations { recommendationKey category title rationale evidence { label } '
             'confidenceBand action { list sender scope summary scopeKind } } } }'),
}
_MUT = {
    'zet': V._ZET,
    'erf': 'mutation removePolicySettingOverrides($input: RemovePolicySettingOverridesInput!) { removePolicySettingOverrides(input: $input) { success message } }',
    'leer': 'mutation UpdateLearningMode($input: UpdateLearningModeInput!) { updateLearningMode(input: $input) { message } }',
    'tip': 'mutation ApplyAiRecommendation($input: ApplyAiRecommendationInput!) { applyAiRecommendation(input: $input) { success message noop } }',
    'tipweg': 'mutation DismissAiRecommendation($input: DismissAiRecommendationInput!) { dismissAiRecommendation(input: $input) { success message } }',
    'beeld': V._BEELD,
    'beeldweg': 'mutation deleteImage($input: DeleteImageInput!) { deleteImage(input: $input) { success message } }',
}
_OPNIEUW = re.compile(r'status 401|jwt|expired|unauthenticated|not authenticated|sign.?in|opnieuw geladen', re.I)


# ---------------------------------------------------------------- de verbinding: een venster, een keer inloggen
class _Sessie:
    def __init__(self):
        self.pg, self.fase, self.fout, self.gebruikt = None, '', '', 0.0
        self.slot, self.start_slot, self.stop = threading.RLock(), threading.Lock(), False

    def start(self) -> None:
        with self.start_slot:
            if self.fase in ('inloggen', 'klaar') and self.pg and not self.pg.dicht:
                return
            url = IK.CONSOLE.get((IK._sleutels() or {}).get('region', 'eu'), '')
            self.fase, self.fout, self.stop = 'inloggen', '', False
            threading.Thread(target=self._open, args=(url,), daemon=True, name='inky-instellingen').start()

    def _open(self, url: str) -> None:
        pg = None
        try:
            pg = self.pg = V.Pagina(url, 'INKY: inloggen')
            self._wacht(pg, V.INLOG_MIN * 60)
            self.gebruikt, self.fase = time.time(), 'klaar'
            while not pg.dicht and not self.stop and time.time() - self.gebruikt < STIL_MIN * 60:
                time.sleep(1)
        except Exception as e:  # noqa: BLE001 - naar het scherm
            if not isinstance(e, ApiFout):
                log.exception('INKY-instellingen: verbinden')
            self.fout = '' if self.stop else str(e)[:300] if isinstance(e, ApiFout) else 'INKY kon niet worden geopend.'
        finally:
            if pg:
                pg.stop()
            if self.pg is pg:
                self.pg, self.fase = None, 'fout' if self.fout else ''

    def _wacht(self, pg, tijd: float) -> None:
        begin = por = time.time()
        n = 0
        while not pg.klaar():
            if self.stop or pg.dicht:
                raise ApiFout('Het inloggen bij INKY is gestopt.')
            if time.time() - begin > tijd:
                raise ApiFout('Er is niet ingelogd bij INKY.')
            if time.time() - por > 6:
                por, n = time.time(), n + 1
                pg.porren(n % 3 == 0)
            time.sleep(0.25)
        pg.beeld(False)

    def vraag(self, query: str, v: dict, wacht: int = 60) -> dict:
        with self.slot:
            pg = self.pg
            if not pg or pg.dicht or self.fase != 'klaar':
                raise ApiFout('Log eerst in bij INKY.')
            self.gebruikt = time.time()
            try:
                return pg.vraag(query, v, wacht)
            except ApiFout as e:
                if not _OPNIEUW.search(str(e)):
                    raise
            # de aanmelding bij INKY is verlopen: de pagina vernieuwt die meestal zelf, anders komt het venster weer in beeld
            pg.porren(True)
            time.sleep(0.5)
            try:
                self._wacht(pg, 25)
            except ApiFout:
                if not self.stop and not pg.dicht:
                    self.fase = 'inloggen'
                    pg.beeld(True)
                    threading.Thread(target=self._weer, args=(pg,), daemon=True, name='inky-opnieuw').start()
                raise ApiFout('Je aanmelding bij INKY is verlopen. Log opnieuw in, in het venster van INKY.') from None
            return pg.vraag(query, v, wacht)

    def _weer(self, pg) -> None:
        try:
            self._wacht(pg, V.INLOG_MIN * 60)
            self.gebruikt, self.fase = time.time(), 'klaar'
        except ApiFout as e:
            self.fout, self.stop = str(e), True


S = _Sessie()


def sluit() -> None:
    """De app gaat dicht of er is afgemeld: ook het (onzichtbare) venster van INKY sluiten, anders blijft de app op de achtergrond draaien."""
    S.stop = True
    _KENNIS.clear()
    if S.pg:
        S.pg.stop()


# ---------------------------------------------------------------- waarden
def _plat(p: dict) -> dict:
    """Instellingen van INKY -> wat het scherm gebruikt: de balk uitgesplitst, kommalijsten als lijst, leeg altijd gelijk."""
    uit = {}
    for k in KZ.LEZEN:
        if k != 'bannerConfiguration':
            uit[k] = p.get(k)
    for k in KZ.BANNER:
        uit[f'bannerConfiguration.{k}'] = (p.get('bannerConfiguration') or {}).get(k)
    for v in KZ.VELDEN:
        if v['s'] in ('lijst', 'landen'):
            w = uit.get(v['k'])
            uit[v['k']] = [x.strip() for x in (re.split(r'[,;\n]+', w) if isinstance(w, str) else w or []) if str(x).strip()]
        elif v['s'] in ('tekst', 'koppel'):
            uit[v['k']] = uit.get(v['k']) or ''
    return uit


_AFZ = re.compile(r'^(?:[^\s,;@<>]+@)?(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}$')
_HOST = re.compile(r'^(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}(?::\d{1,5})?$')


def _een(vorm: str, x: str, label: str) -> str:
    x = str(x).strip().strip('"\'<>')
    if vorm == 'host':
        x = re.sub(r'^https?://', '', x, flags=re.I).split('/')[0]
    if vorm == 'tenant':
        x = re.sub(r'(-my)?\.sharepoint\.com.*$|\.onmicrosoft\.com$', '', re.sub(r'^https?://', '', x, flags=re.I), flags=re.I)
    if vorm == 'tld':
        x = x.lstrip('.')
    if vorm == 'afzender':
        x = x.lstrip('@*.') if '@' not in x[1:] else x
    goed = {'afzender': _AFZ.match, 'host': _HOST.match, 'mail': lambda s: '@' in s and _AFZ.match(s), 'tenant': re.compile(r'^[A-Za-z0-9-]{1,63}$').match,
            'tld': re.compile(r'^[A-Za-z]{2,}(\.[A-Za-z]{2,})?$').match, 'land': re.compile(r'^[A-Z]{2}$').match}.get(vorm)
    if vorm == 'ip':
        try:
            n = ipaddress.ip_network(x, strict=False)
        except ValueError:
            raise ApiFout(f"'{x}' bij {label} is geen IP-adres.") from None
        if n.num_addresses > 65536 and n.version == 4:
            raise ApiFout(f"'{x}' is een te groot bereik. Daarmee zou vrijwel alle e-mail als intern tellen.")
        return x
    if not goed(x):
        raise ApiFout(f"'{x}' klopt niet bij {label}. " + {'afzender': 'Vul een e-mailadres of domein in, bijvoorbeeld leverancier.nl.', 'host': 'Vul alleen de website in, bijvoorbeeld leverancier.nl.', 'mail': 'Vul een e-mailadres in.',
                                                           'tenant': 'Vul alleen de naam voor .sharepoint.com in.', 'tld': 'Vul alleen het einde in, bijvoorbeeld xyz.', 'land': 'Kies een land uit de lijst.'}[vorm])
    return x.lower() if vorm != 'land' else x


def _koppel(t: str) -> str:
    """'klant.nl: pakket.nl, ander.nl;' - per regel een eigen domein met de domeinen die namens de klant mogen mailen."""
    uit = []
    for regel in re.split(r'[;\n]+', str(t or '')):
        if not regel.strip():
            continue
        eigen, dp, rest = regel.partition(':')
        anderen = [_een('afzender', x, 'systemen die namens de klant mailen') for x in re.split(r'[,\s]+', rest) if x.strip()]
        if not dp or not anderen:
            raise ApiFout('Geef per eigen domein op welk domein namens de klant mailt.')
        uit.append(f"{_een('host', eigen, 'eigen domein')}: {', '.join(dict.fromkeys(anderen))};")
    return ' '.join(uit)


def keur(k: str, w, talen: list[str] | None = None):
    """Een waarde van het scherm nakijken. Geeft terug wat er in INKY komt."""
    if k == 'defaultOU':
        if w != 'NONE':
            raise ApiFout('De app kan de stille stand alleen uitzetten.')
        return w
    if k == 'imageLeftIconPack':
        raise ApiFout('Onbekende instelling.')
    eigenaar = next((v for v in KZ.VELDEN if v.get('url') == k), None)
    if eigenaar:
        w = str(w or '').strip()
        if w and not re.match(r'^https://[^\s<>"]+\.[^\s<>"]+$', w):
            raise ApiFout(f"De link bij '{eigenaar['l']}' moet beginnen met https://.")
        return w[:500]
    v = KZ.VELD.get(k)
    if not v:
        raise ApiFout('Onbekende instelling.')
    s, lab = v['s'], f"'{v['l']}'"
    if s == 'aan':
        return bool(w)
    if s == 'keuze':
        if not any(o[0] == w and type(o[0]) is type(w) for o in v['o']):
            raise ApiFout(f'Kies een geldige waarde bij {lab}.')
        return w
    if s == 'schaal':
        if not re.match(r'^INDEX[0-8]$', str(w)):
            raise ApiFout(f'Kies een geldige waarde bij {lab}.')
        return w
    if s == 'getal':
        try:
            n = int(w)
        except (TypeError, ValueError):
            n = -1
        if not v['min'] <= n <= v['max']:
            raise ApiFout(f"Vul bij {lab} een getal in van {v['min']} tot en met {v['max']}.")
        return n
    if s == 'taal':
        if str(w) not in (talen or LANG_TALEN):
            raise ApiFout('Deze taal kent INKY niet.')
        return w
    if s == 'koppel':
        return _koppel(w)
    if s in ('lijst', 'landen'):
        return list(dict.fromkeys(_een('land' if s == 'landen' else v['vorm'], x, lab) for x in (w if isinstance(w, list) else re.split(r'[,;\s]+', str(w or ''))) if str(x).strip()))[:500]
    t = str(w or '').strip()
    if re.search(r'<(?!/?(u|i|b|br)\s*/?>)', t, re.I):
        raise ApiFout(f'Gebruik bij {lab} alleen gewone tekst.')
    return t[:600]


def naar_inky(zet: dict, nu: dict) -> dict:
    """Wijzigingen van het scherm -> velden van INKY. De balk gaat altijd in zijn geheel; lijsten in de vorm waarin INKY ze bewaart."""
    uit, balk = {}, {}
    for k, w in zet.items():
        if k.startswith('bannerConfiguration.'):
            balk[k.split('.')[1]] = w
        elif KZ.VELD.get(k, {}).get('tekst'):
            uit[k] = ', '.join(w)
        else:
            uit[k] = w
    if balk:
        heel = {k: nu.get(f'bannerConfiguration.{k}') for k in KZ.BANNER}
        heel = {**heel, **balk}
        uit['bannerConfiguration'] = {k: v for k, v in {**heel, 'imageLeftIconPack': heel.get('imageLeftIconPack') or 'symbols'}.items() if v is not None}
    return uit


def _gelijk(a, b) -> bool:
    if isinstance(a, list) or isinstance(b, list):
        return sorted(map(str, a or [])) == sorted(map(str, b or []))
    if isinstance(a, str) and isinstance(b, str):
        return re.sub(r'\s+', ' ', a).strip(' ;') == re.sub(r'\s+', ' ', b).strip(' ;')
    return a == b or (a in (None, '') and b in (None, ''))


def _wortel(k: str) -> str:
    return k.split('.')[0]


# ---------------------------------------------------------------- het oordeel (ook in het scherm, zelfde regels)
def punten(w: dict) -> list[dict]:
    def raak(slecht, x):
        return x not in slecht[1:] if slecht[:1] == ['!'] else any(x == s and isinstance(x, bool) == isinstance(s, bool) for s in slecht)
    return [p for p in KZ.PUNTEN if all(k in w and raak(s, w[k]) for k, s in p['als'].items())]


def strengheid(w: dict) -> dict:
    """Bij welke stand ligt deze klant het dichtst? Met het aantal instellingen dat daarvan afwijkt."""
    af = {p: [k for k, v in d['zet'].items() if w.get(k) is not None and not _gelijk(w[k], v)] for p, d in KZ.PROFIEL.items()}
    # houdt INKY niets tegen, dan is het hoe dan ook soepel
    best = 'soepel' if w.get('useInkyResultsForDelivery') is False else min(('advies', 'streng', 'soepel'), key=lambda p: len(af[p]))
    return {'profiel': best, 'afwijkend': len(af[best]), 'vanAdvies': len(af['advies'])}


# ---------------------------------------------------------------- lezen
_KENNIS: dict = {}   # teamId -> laatst gelezen stand (alleen in het geheugen)
_ALLE = {'bezig': False, 'n': 0, 'tot': 0, 'fout': '', 'at': 0.0}


def _team(b: dict) -> dict:
    tid = str(b.get('teamId') or '')
    if tid and tid == IK._root():
        return {'id': tid, 'name': 'Alle klanten (standaard)', 'org': True, 'domains': []}
    return HT._team(b)


def _bron(tid: str, lijn: list) -> dict:
    uit = {}
    for x in lijn or []:
        s = str(x.get('sourceTeamId') or '')
        uit[x.get('key')] = 'eigen' if s == tid else 'inky' if s.startswith(('$global', '$base')) else 'hoofd'
    return uit


def _basis(tid: str) -> dict:
    t = (S.vraag(_LEES, {'teamId': tid}) or {}).get('team') or {}
    if t.get('teamId') != tid or not t.get('policySettings'):
        raise ApiFout('INKY geeft de instellingen van deze klant niet terug. Heeft jouw INKY-account toegang tot deze klant?')
    p = t['policySettings']
    w = _plat(p)
    talen = [x.get('languageCode') for x in p.get('availableLanguageOptions') or [] if x.get('languageCode')]
    r = _KENNIS[tid] = {'w': w, 'bron': _bron(tid, t.get('policySettingsLineage')), 'talen': talen, 'at': time.time()}
    return r


def _extra(tid: str, soort: str, **v) -> dict:
    try:
        return S.vraag(_EXTRA[soort], {'teamId': tid, **v}) or {}
    except ApiFout as e:
        log.info('INKY-instellingen: %s niet gelezen: %s', soort, e)
        return {}


_TIP = {'known_external_sender': 'Bekende afzender maken', 'allow_list': 'Toestaan', 'block_list': 'Blokkeren', 'trusted_third_party': 'Mag namens de klant mailen', 'cleanup': 'Opruimen'}


def _tips(ruw: dict) -> list[dict]:
    uit = []
    for r in ((ruw.get('aiRecommendations') or {}).get('recommendations')) or []:
        a = r.get('action') or {}
        wie = a.get('sender') or ''
        n = re.search(r'(\d+) (caution messages|emails) delivered', ' '.join(str(e.get('label')) for e in r.get('evidence') or []))
        wat = {'known_external_sender': f'{wie} is een bekende afzender', 'allow_list': f'{wie} krijgt onterecht een waarschuwing', 'block_list': f'{wie} kun je beter blokkeren',
               'trusted_third_party': f'{wie} mailt namens de klant'}.get(r.get('category')) if wie else ''
        uit.append({'key': r.get('recommendationKey'), 'soort': r.get('category'), 'titel': wat or r.get('title') or '', 'doe': _TIP.get(r.get('category'), 'Doorvoeren'),
                    'uitleg': (f"{n[1]} e-mails ontvangen. " if n else '') + {'known_external_sender': 'De balk wordt blauw in plaats van grijs.', 'allow_list': 'INKY waarschuwt niet meer' + (' voor spam' if 'Spam' in str(a.get('scope')) else '') + ', zolang de afzender echt is.',
                                                                              'block_list': 'E-mail van deze afzender wordt tegengehouden.'}.get(r.get('category'), ''),
                    'zeker': r.get('confidenceBand') == 'high', 'alle': a.get('scopeKind') == 'org', 'origineel': a.get('summary') or r.get('rationale') or ''})
    return uit


def _beeld(t: dict, r: dict, met_extra: bool = True) -> dict:
    tid, w = t['id'], r['w']
    uit = {'team': {'id': tid, 'name': t['name'], 'org': bool(t.get('org')), 'domains': t.get('domains') or []}, 'w': w, 'bron': r['bron'], 'talen': [[c, LANG_TALEN.get(c, c)] for c in sorted(r['talen'], key=lambda c: (c != 'nl', c not in LANG_TALEN, LANG_TALEN.get(c, c)))],
           'streng': strengheid(w), 'at': r['at']}
    if met_extra:
        ti = ((_extra(tid, 'leer').get('team') or {}).get('teamInfo')) or {}
        uit['leer'] = {'aan': bool(ti.get('learningMode')), 'tot': ti.get('learningModeUntil') or 0} if ti else None
        lg = (((_extra(tid, 'logo').get('team') or {}).get('bannerRenderingData')) or {}).get('bannerLogo') or {}
        uit['logo'] = {'eigen': lg.get('sourceTeamId') == tid, 'beeld': lg.get('dataUri') or ''}
        uit['tips'] = _tips(_extra(tid, 'tips', limit=50))
        uit['vips'] = _vips(tid) if not t.get('org') else None
    return uit


def _vips(tid: str) -> int | None:
    try:
        return len(IK._bewaar(('vips', f'/beta/teams/{IK._p(tid)}/vips'), 300, lambda: IK._alles(f'/beta/teams/{IK._p(tid)}/vips', 'vips')))
    except Exception as e:  # noqa: BLE001 - alleen een extra hint
        log.info('INKY-instellingen: VIP-lijst niet gelezen: %s', type(e).__name__)
        return None


# ---------------------------------------------------------------- logboek
def _sleutel(tid: str) -> str:
    return 'ik-beleid:' + tid


def _logboek(tid: str) -> list[dict]:
    try:
        import json
        w = GEDEELD.lees_raw(_sleutel(tid))
        return ((json.loads(w) if isinstance(w, str) else w) or {}).get('log') or []
    except Exception:  # noqa: BLE001 - zonder logboek werkt de rest
        return []


def _bewaar_log(c: Ctx, tid: str, regel: dict) -> None:
    regel = {'id': uuid.uuid4().hex, 'at': HT._nu(), 'by': HT._wie(c), **regel}

    def doe(d):
        d['log'] = [regel, *(d.get('log') or [])][:40]
    try:
        wijzig_vers(_sleutel(tid), doe, g=GEDEELD)
    except Exception:  # noqa: BLE001 - de wijziging zelf staat al in INKY
        log.exception('INKY-instellingen: logboek niet bijgewerkt')


# ---------------------------------------------------------------- acties
@api('ik.beleid.stand')
def beleid_stand(c: Ctx, b: dict) -> dict:
    """{} -> {fase: '' | inloggen | klaar | fout, kan, keuzes?}"""
    HT._zet_auth(c)
    uit = {'fase': S.fase, 'fout': S.fout, 'kan': V.VENSTER is not None}
    if b.get('keuzes'):
        uit['keuzes'] = {'groepen': KZ.GROEPEN, 'velden': KZ.VELDEN, 'profiel': KZ.PROFIEL, 'punten': KZ.PUNTEN, 'klachten': KZ.KLACHTEN}
        uit['root'] = IK._root()
    return uit


@api('ik.beleid.start')
def beleid_start(c: Ctx, b: dict) -> dict:
    """{}: venster van INKY openen; de medewerker logt zelf in. {stop: true}: sluiten."""
    HT._zet_auth(c)
    if b.get('stop'):
        sluit()
        return {'fase': '', 'fout': '', 'kan': V.VENSTER is not None}
    if V.VENSTER is None:
        raise ApiFout('Dit kan alleen in de app zelf, niet in een browser.')
    S.start()
    return {'fase': S.fase, 'fout': S.fout, 'kan': True}


@api('ik.beleid.lees')
def beleid_lees(c: Ctx, b: dict) -> dict:
    """{teamId} -> huidige instellingen, waar ze vandaan komen, oordeel, voorstellen van INKY en het logboek."""
    HT._zet_auth(c)
    t = _team(b)
    return {**_beeld(t, _basis(t['id'])), 'log': _logboek(t['id'])}


def _opslaan(c: Ctx, t: dict, zet: dict, erf: list[str], versie, wat: str) -> dict:
    tid = t['id']
    voor = _basis(tid)
    if versie is not None and voor['w'].get('lastModified') != versie:
        raise ApiFout('Iemand heeft de instellingen in INKY net gewijzigd. Ze zijn opnieuw opgehaald; kijk ze na en sla opnieuw op.')
    zet = {k: keur(k, w, voor['talen']) for k, w in zet.items()}
    zet = {k: w for k, w in zet.items() if not _gelijk(w, voor['w'].get(k))}
    erf = [k for k in dict.fromkeys(map(_wortel, erf)) if voor['bron'].get(k) == 'eigen' and k not in {_wortel(x) for x in zet}]
    if not zet and not erf:
        raise ApiFout('Er is niets gewijzigd.')
    lm = voor['w'].get('lastModified')
    if zet:
        S.vraag(_MUT['zet'], {'input': {'teamId': tid, 'policySettingsInput': {'lastModified': lm, **naar_inky(zet, voor['w'])}}}, 90)
        lm = _basis(tid)['w'].get('lastModified')
    if erf:
        r = (S.vraag(_MUT['erf'], {'input': {'teamId': tid, 'lastModified': lm, 'keys': erf}}, 90) or {}).get('removePolicySettingOverrides') or {}
        if not r.get('success'):
            raise ApiFout(f"INKY kon de standaard niet terugzetten: {str(r.get('message') or 'geen reden opgegeven')[:200]}")
    na = _basis(tid)
    anders = [_naam(k) for k, w in zet.items() if not _gelijk(w, na['w'].get(k))]
    if anders:
        log.warning('INKY-instellingen: anders teruggelezen: %s', [k for k, w in zet.items() if not _gelijk(w, na['w'].get(k))])
    regels = [{'k': k, 'van': voor['w'].get(k), 'naar': na['w'].get(k), 'bron': voor['bron'].get(_wortel(k)) or ''} for k in [*zet, *[v['k'] for v in KZ.VELDEN if _wortel(v['k']) in erf]] if not _gelijk(voor['w'].get(k), na['w'].get(k))]
    _bewaar_log(c, tid, {'wat': wat, 'regels': regels})
    c.L(f"INKY: {len(zet) + len(erf)} instelling{'en' if len(zet) + len(erf) != 1 else ''} van {t['name']} gewijzigd: {', '.join(_naam(k) for k in [*zet, *erf])[:400]}")
    return {**_beeld(t, na), 'log': _logboek(tid), 'anders': anders, 'n': len(regels)}


def _naam(k: str) -> str:
    v = KZ.VELD.get(k) or next((x for x in KZ.VELDEN if x.get('url') == k or _wortel(x['k']) == k), None)
    n = 'Stille stand' if k == 'defaultOU' else v['l'] if v else k
    return f"{n} ({'van buiten' if v['kant'] == 'External' else 'van collega’s'})" if v and v.get('kant') else n


@api('ik.beleid.zet')
def beleid_zet(c: Ctx, b: dict) -> dict:
    """{teamId, versie, zet: {veld: waarde}, erf: [veld]}: wijzigen; erf = weer de standaard van de hoofdorganisatie of INKY volgen."""
    HT._zet_auth(c)
    return _opslaan(c, _team(b), dict(b.get('zet') or {}), list(b.get('erf') or []), b.get('versie'), str(b.get('wat') or '')[:120])


@api('ik.beleid.terug')
def beleid_terug(c: Ctx, b: dict) -> dict:
    """{teamId, id}: een eerdere wijziging uit het logboek terugdraaien."""
    HT._zet_auth(c)
    t = _team(b)
    r = next((x for x in _logboek(t['id']) if x.get('id') == b.get('id') and x.get('regels')), None)
    if not r:
        raise ApiFout('Deze wijziging staat niet meer in het logboek.')
    nu = _basis(t['id'])
    later = [x['k'] for x in r['regels'] if not _gelijk(x.get('naar'), nu['w'].get(x['k']))]
    if later and not b.get('door'):
        return {'vraag': f"Na deze wijziging is nog iets aangepast: {', '.join(_naam(k) for k in later)}. Toch terugzetten naar hoe het toen stond?"}
    zet = {x['k']: x.get('van') for x in r['regels'] if x.get('bron') not in ('hoofd', 'inky')}
    erf = [x['k'] for x in r['regels'] if x['k'] not in zet]
    return _opslaan(c, t, zet, erf, None, f"Teruggedraaid: wijziging van {r['at'][8:10]}-{r['at'][5:7]} {r['at'][11:16]}")


@api('ik.beleid.leer')
def beleid_leer(c: Ctx, b: dict) -> dict:
    """{teamId, dagen: 7 | 14 | 0}: leerstand van INKY aan of uit."""
    HT._zet_auth(c)
    t, n = _team(b), int(b.get('dagen') or 0)
    if n not in (0, 7, 14):
        raise ApiFout('Kies een of twee weken.')
    S.vraag(_MUT['leer'], {'input': {'teamId': t['id'], 'enabled': bool(n), **({'days': n} if n else {})}})
    _bewaar_log(c, t['id'], {'wat': f'Leerstand {n} dagen aan' if n else 'Leerstand uit', 'regels': []})
    c.L(f"INKY: leerstand van {t['name']} {'aan' if n else 'uit'}gezet")
    return {**_beeld(t, _basis(t['id'])), 'log': _logboek(t['id'])}


@api('ik.beleid.tip')
def beleid_tip(c: Ctx, b: dict) -> dict:
    """{teamId, key, titel, weg?}: voorstel van INKY doorvoeren of wegklikken."""
    HT._zet_auth(c)
    t, weg = _team(b), bool(b.get('weg'))
    naam = 'dismissAiRecommendation' if weg else 'applyAiRecommendation'
    r = (S.vraag(_MUT['tipweg' if weg else 'tip'], {'input': {'teamId': t['id'], 'recommendationKey': str(b.get('key') or '')}}) or {}).get(naam) or {}
    if not r.get('success') and not r.get('noop'):
        raise ApiFout(f"INKY voerde dit niet door: {str(r.get('message') or 'geen reden opgegeven')[:200]}")
    if not weg:
        _bewaar_log(c, t['id'], {'wat': str(b.get('titel') or 'Voorstel van INKY')[:160], 'regels': []})
        c.L(f"INKY: voorstel doorgevoerd bij {t['name']}: {str(b.get('titel') or '')[:160]}")
        with IK._lock:   # de lijsten in de andere tabbladen zijn nu oud
            for k in [k for k in IK._CACHE if isinstance(k, tuple) and k[0] in ('lijst', 'vips')]:
                IK._CACHE.pop(k, None)
    return {**_beeld(t, _basis(t['id'])), 'log': _logboek(t['id'])}


@api('ik.beleid.logo')
def beleid_logo(c: Ctx, b: dict) -> dict:
    """{teamId, beeld: data-url | ''}: logo rechts in de balk (48 pixels hoog); leeg = weer het standaardlogo."""
    HT._zet_auth(c)
    t, beeld = _team(b), str(b.get('beeld') or '')
    if beeld:
        if not beeld.startswith('data:image/png;base64,') or len(beeld) > 40_000:
            raise ApiFout('Het logo moet een PNG van hooguit 30 kB zijn.')
        r = (S.vraag(_MUT['beeld'], {'input': {'teamId': t['id'], 'imageDataUrl': beeld, 'imageFileName': 'logo.png', 'imageFileType': 'image/png', 'purpose': 'banner_logo'}}, 90) or {}).get('uploadLogo') or {}
    else:
        r = (S.vraag(_MUT['beeldweg'], {'input': {'teamId': t['id'], 'purpose': 'banner_logo'}}) or {}).get('deleteImage') or {}
    if not r.get('success'):
        raise ApiFout(f"INKY nam het logo niet aan: {str(r.get('message') or 'geen reden opgegeven')[:200]}")
    _bewaar_log(c, t['id'], {'wat': 'Logo in de balk gewijzigd' if beeld else 'Logo in de balk weggehaald', 'regels': []})
    c.L(f"INKY: logo in de balk van {t['name']} {'gewijzigd' if beeld else 'weggehaald'}")
    return {**_beeld(t, _basis(t['id'])), 'log': _logboek(t['id'])}


def _alles_lezen(teams: list[dict]) -> None:
    try:
        for t in teams:
            if S.stop or S.fase != 'klaar':
                _ALLE['fout'] = 'Gestopt: de verbinding met INKY is gesloten.'
                break
            try:
                _basis(t['id'])
            except ApiFout as e:
                _KENNIS[t['id']] = {'fout': str(e)[:160], 'at': time.time()}
            _ALLE['n'] += 1
    finally:
        _ALLE.update(bezig=False, at=time.time())


@api('ik.beleid.alle')
def beleid_alle(c: Ctx, b: dict) -> dict:
    """{start?}: alle klanten naast elkaar. Lezen gaat op de achtergrond; het scherm vraagt de stand op."""
    HT._zet_auth(c)
    teams = IK._klantteams()
    if b.get('start') and not _ALLE['bezig']:
        if S.fase != 'klaar':
            raise ApiFout('Log eerst in bij INKY.')
        _ALLE.update(bezig=True, n=0, tot=len(teams), fout='')
        threading.Thread(target=_alles_lezen, args=(teams,), daemon=True, name='inky-alle').start()
    rijen = []
    for t in teams:
        r = _KENNIS.get(t['id'])
        if not r:
            continue
        if r.get('fout'):
            rijen.append({'id': t['id'], 'name': t['name'], 'fout': r['fout']})
            continue
        w = r['w']
        pt = punten(w)
        rijen.append({'id': t['id'], 'name': t['name'], 'streng': strengheid(w), 'hoog': [p['t'] for p in pt if p['e'] == 'hoog'], 'overig': [p['t'] for p in pt if p['e'] != 'hoog'],
                      'balk': w.get('bannerConfiguration.verbosityLevel'), 'taal': LANG_TALEN.get(w.get('defaultLanguageCode'), w.get('defaultLanguageCode')), 'spam': w.get('spamSensitivity'),
                      'buiten': w.get('minimumThreatLevelToInjectExternally'), 'binnen': w.get('minimumThreatLevelToInjectInternally'), 'uitz': sum(len(w.get(v['k']) or []) for v in KZ.VELDEN if v['g'] == 'uitzondering' and v['s'] == 'lijst'),
                      'eigen': sum(1 for x in r['bron'].values() if x == 'eigen'), 'at': r['at']})
    return {**{k: _ALLE[k] for k in ('bezig', 'n', 'tot', 'fout')}, 'rijen': rijen, 'klanten': len(teams)}
