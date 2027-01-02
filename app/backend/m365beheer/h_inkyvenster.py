"""Handtekening vanzelf in INKY zetten (v2.170.1).

De openbare API van INKY kent geen handtekeningen. Het beheerscherm zelf wel: Admin Center > Email Signatures bewaart alles in een keer
(nagekeken in het echte scherm op 2-1-2027, met toestemming). De app opent dat scherm in een eigen venster, de medewerker logt daar ZELF in, en
de app doet daarna vanuit die pagina precies wat de knop 'Save Changes' doet:
1. lezen wat er nu staat (staat er al een handtekening aan, dan vraagt de app eerst of die vervangen mag, en bewaart de oude stand op deze computer);
2. logo en banner uploaden; 3. alle instellingen opslaan; 4. opnieuw lezen en vergelijken. Wat anders terugkomt, meldt de app.

- De app ziet het wachtwoord niet. Het toegangsbewijs van INKY blijft in de pagina: `_HAAK` onthoudt het daar en geeft het nooit aan Python door.
- Dit is geen gedocumenteerde koppeling. Verandert INKY het scherm, dan meldt de app dat en blijft de lijst met stappen (h_handtekening.stappen) bruikbaar.
- `naar_inky()` maakt van een ontwerp de instellingen van INKY; zonder venster te testen.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
import uuid
from urllib.parse import unquote, urlparse

from . import h_handtekening as HT, h_inky as IK, lokaal
from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger('m365beheer')
VENSTER = None   # main.py: fn(url, titel, bij_sluiten) -> venster met evaluate_js, load_url en destroy
INLOG_MIN = 10   # zo lang wacht de app op het inloggen

# ---------------------------------------------------------------- ontwerp -> instellingen van INKY
VELD = {'naam': 'full_name', 'functie': 'job_title', 'afdeling': 'department', 'email': 'primary_email', 'vast': 'work_phone', 'mobiel': 'mobile_phone',
        'linkedin': 'user_linkedin_link', 'adres': 'address', 'website': 'company_website_link', 'cta': 'company_cta_link', 'social': 'social_block'}
PERSOON = ('full_name', 'primary_email', 'department', 'job_title', 'work_phone', 'mobile_phone', 'fax_number', 'pronouns', 'user_license_fine_print', 'address', 'user_linkedin_link', 'user_custom_link')
STIJL = ('company_name', 'address', 'company_website_link', 'company_cta_link', 'license_fine_print', 'footer_html', 'required_disclaimer', 'full_name', 'pronouns', 'job_title', 'department',
         'user_location', 'work_phone', 'mobile_phone', 'fax_number', 'primary_email', 'user_linkedin_link', 'user_custom_link', 'user_license_fine_print')
LETTER = {'Arial': 'Arial, sans-serif', 'Verdana': 'Verdana, sans-serif', 'Helvetica': 'Helvetica, sans-serif', 'Calibri': 'Calibri, Arial, sans-serif', 'Segoe UI': 'Segoe UI, Arial, sans-serif',
          'Aptos': 'Aptos, Calibri, Arial, sans-serif', 'Century Gothic': 'Century Gothic, Futura, Arial, sans-serif', 'Georgia': 'Georgia, serif'}
# platform -> (naam in INKY, waar de gebruikersnaam in het adres staat): INKY bewaart alleen de naam en maakt zelf het adres
SOCIAL = {'LinkedIn': (('linkedin_company', r'linkedin\.com/company/([^/?#]+)'), ('linkedin', r'linkedin\.com/in/([^/?#]+)')), 'Facebook': (('facebook', r'facebook\.com/(?!profile\.php|share|groups/)([^?#]+?)/?(?:[?#]|$)'),),
          'Instagram': (('instagram', r'instagram\.com/([^/?#]+)'),), 'YouTube': (('youtube', r'youtube\.com/@([^/?#]+)'),), 'Twitter (X)': (('x', r'(?:twitter|x)\.com/([^/?#]+)'),),
          'TikTok': (('tiktok', r'tiktok\.com/@([^/?#]+)'),)}


def _sleutel(veld: str) -> str:
    return 'signatureFieldStyle' + ''.join(x.capitalize() for x in veld.split('_'))


def social_naam(p: str, url: str) -> dict | None:
    """Adres van een pagina -> wat INKY bewaart. None = dit adres kan INKY niet weergeven (bijv. een YouTube-kanaal zonder @naam)."""
    for naam, patroon in SOCIAL.get(p) or ():
        m = re.search(patroon, url, re.I)
        if m:
            return {'platform': naam, 'handle': unquote(m[1])}
    return None


def naar_inky(d: dict, logo: bool, banner: bool, veld=0, iedereen: bool = False) -> tuple[dict, list[str]]:
    """Ontwerp uit de app -> (instellingen van INKY, wat INKY niet kan)."""
    d, niet = HT.heel(d), []
    bn = d['banner'] if banner and d['banner'] else None
    socials = []
    for s in d['socials']:
        x = social_naam(s['p'], s['url'])
        if x:
            socials.append(x)
        else:
            niet.append(f"{s['p']}: INKY kan dit adres niet tonen ({s['url']})")
    leeg = {v for v, k in (('adres', d['adres']), ('website', d['websiteUrl']), ('cta', d['ctaUrl']), ('social', socials)) if not k}
    naam = {**VELD, 'werkdagen': f'custom_attribute_{HT._nr(veld) or 15}'}

    def regels(lijst):
        return [{'fields': [] if v == 'wit' else [naam[v]], 'separator': ''} for v in lijst if v not in leeg]
    kol2 = [v for v in d['kolom2'] if v not in leeg]
    alle = {v for v in [*d['nieuw'], *kol2, *d['antwoord']] if v != 'wit'} - leeg
    gebruikt = {naam[v] for v in alle} & set(PERSOON) - {'address'}   # 'address' is hier het adres van de medewerker, niet dat van het bedrijf
    ongebruikt = [v for v in PERSOON if v not in gebruikt]

    def indeling(soort, met_logo, met_banner, met_voet):
        return '-'.join([soort, *(['logo_image'] if met_logo else []), *(['footer_image'] if met_banner else []), *(['footer_html'] if met_voet else [])])
    beeld = bool(logo or d['foto'])
    antwoord = indeling('minimal', beeld and d['logoAntwoord'], bool(bn) and d['bannerAntwoord'], bool(d['voettekst']) and d['voetAntwoord'])
    lijn = bool(logo and d['lijn'] and d['logoPlek'] == 'links')
    uit = {
        'signatureEnableTeamSignature': True, 'signatureDeploymentMode': 'REQUIRED' if iedereen else 'OPT_IN',
        'signatureCompanyName': d['bedrijf'], 'signatureCompanyLocation': d['adres'], 'signatureCompanyWebsiteLinkText': d['websiteTekst'], 'signatureCompanyWebsiteURL': d['websiteUrl'],
        'signatureCompanyCtaLinkText': d['ctaTekst'], 'signatureCompanyCtaURL': d['ctaUrl'],
        'signatureIncludeLogoImage': bool(logo), 'signatureLogoImageMaxHeight': d['logoHoogte'], 'signatureLogoImagePosition': 'LEFT' if d['logoPlek'] == 'links' else 'RIGHT',
        'signatureIncludeFooterImage': bool(bn), 'signatureFooterImageLinkURL': bn['url'] if bn else '', **({'signatureFooterImageMaxHeight': bn['hoogte']} if bn else {}),
        'signatureFooterHtml': HT.voet_html(d['voettekst']) if d['voettekst'] else '', 'signatureRequiredDisclaimer': d['disclaimer'],
        'signatureIncludeImagesOnReplies': (beeld and d['logoAntwoord']) or (bool(bn) and d['bannerAntwoord']), 'signatureIncludeImagesOnForwards': (beeld and d['logoAntwoord']) or (bool(bn) and d['bannerAntwoord']),
        'signatureIncludeFooterHtmlOnReplies': bool(d['voettekst']) and d['voetAntwoord'], 'signatureIncludeFooterHtmlOnForwards': bool(d['voettekst']) and d['voetAntwoord'],
        'signatureLayoutNew': indeling('verbose', beeld, bool(bn), bool(d['voettekst'])), 'signatureLayoutReply': antwoord, 'signatureLayoutForward': antwoord,
        'signatureUseCustomBodyCell': True, 'signatureCustomBodyCellVerbose': regels(d['nieuw']), 'signatureCustomBodyCellMinimal': regels(d['antwoord']),
        'signatureCustomBodyCellVerboseAlignment': 'LEFT', 'signatureCustomBodyCellMinimalAlignment': 'LEFT',
        'signatureUseCustomBodyCellColumn2': bool(kol2), 'signatureCustomBodyCellVerboseColumn2': regels(kol2), 'signatureCustomBodyCellMinimalColumn2': [],
        'signatureCustomBodyCellVerboseColumn2Alignment': 'LEFT', 'signatureCustomBodyCellMinimalColumn2Alignment': 'LEFT',
        'signatureEnableUserSignatures': True, 'signatureUseApiForUserSignatureData': True, 'signatureUserSignatureRequired': iedereen, 'signatureRequireUserOptIn': False,
        'signatureUseApiForUserPhotos': bool(d['foto']), **({'signatureUserPhotoCircular': True, 'signatureUserPhotoMaxHeight': d['fotoHoogte'],
                                                             'signatureUserPhotoPlacement': 'OPPOSITE' if d['foto'] == 'tegenover' else 'OVERRIDE'} if d['foto'] else {}),
        'signatureReadOnlyUserFields': [v for v in PERSOON if v in gebruikt and v != 'user_linkedin_link'], 'signatureUnusedUserFields': ongebruikt,
        'signatureIgnoreDirectoryDataFields': [],   # alles wat in de handtekening staat, komt uit Microsoft 365
        'signatureIncludeCustomAttributes': 'werkdagen' in alle,
        'signatureIncludeSocialBlock': 'social' in alle, 'signatureSocialHandles': socials, 'signatureSocialRenderFormat': 'icon' if d['socialVorm'] == 'icoon' else 'link_platform', 'signatureSocialPrefixHtml': '',
        'signatureSocialIconUseSingleColor': bool(d['socialKleur'] and d['socialVorm'] == 'icoon'), 'signatureSocialIconColor': d['socialKleur'] if d['socialVorm'] == 'icoon' else '',
        'signatureFontFamily': LETTER[d['letter']], 'signatureFontSize': f"{d['grootte']}pt", 'signatureTextColor': d['kleur'], 'signatureLinkColor': d['linkKleur'],
        'signatureLinkUnderline': d['linkStreep'], 'signatureNameBold': d['naamVet'], 'signatureBackgroundColor': 'none', 'signatureMaxWidth': d['breedte'],
        'signatureUseVerticalSeparator': lijn, **({'signatureVerticalSeparatorWidth': d['lijnDikte'], 'signatureVerticalSeparatorColor': d['lijnKleur']} if lijn else {}),
        'signatureWorkPhonePrefixHtml': f"{d['vastLabel']} " if d['vastLabel'] else '', 'signatureMobilePhonePrefixHtml': f"{d['mobielLabel']} " if d['mobielLabel'] else '',
    }
    stijl = {}
    for v, x in d['stijl'].items():
        if v in VELD and v != 'social':
            stijl[VELD[v]] = {**({'fontSize': f"{x['pt']}pt"} if x.get('pt') else {}), **({'fontFamily': LETTER[x['letter']]} if x.get('letter') in LETTER else {}),
                              **({'color': x['kleur']} if x.get('kleur') else {}), **({'fontWeight': 'bold'} if x.get('vet') else {})}
    stijl['full_name'] = {**stijl.get('full_name', {}), 'fontSize': f"{d['naamGrootte']}pt", 'color': d['naamKleur'], 'fontWeight': 'bold' if d['naamVet'] else 'normal'}
    uit.update({_sleutel(v): stijl.get(v) or None for v in STIJL})
    return uit, niet


def _net(w):
    if isinstance(w, dict):
        return {k: _net(v) for k, v in w.items() if k != '__typename' and v not in (None, '')}
    if isinstance(w, list):
        return [_net(x) for x in w]
    return w.strip().lower() if isinstance(w, str) else w


def verschil(gewild: dict, nu: dict) -> list[str]:
    """Instellingen die na het opslaan anders in INKY staan dan bedoeld (volgorde telt alleen waar die zichtbaar is)."""
    def gelijk(k, a, b):
        a, b = _net(a), _net(b)
        if k.endswith('Fields') and isinstance(a, list) and isinstance(b, list):
            return set(a) == set(b)
        return a == b or (not a and not b)
    return [k for k, w in gewild.items() if not gelijk(k, w, nu.get(k))]


# ---------------------------------------------------------------- de pagina van INKY
# Draait IN de pagina. Het toegangsbewijs (header) blijft in die pagina; Python krijgt alleen of het er is.
_HAAK = r"""
(function () {
  if (window.__jd) return window.__jd.h ? 'klaar' : 'wacht';
  var J = window.__jd = { h: null, url: '', uit: {} }, echt = window.fetch;
  window.fetch = function (u, o) {
    try {
      var adres = String((u && u.url) || u), h = o && o.headers, a = h && (h.authorization || h.Authorization || (h.get && h.get('authorization')));
      if (a && /graphql/.test(adres) && new URL(adres, location.href).origin === location.origin) {
        J.h = {}; J.url = adres;
        if (h.forEach) h.forEach(function (w, k) { J.h[k] = w; }); else Object.keys(h).forEach(function (k) { J.h[k] = h[k]; });
      }
    } catch (e) { /* niet voor ons */ }
    return echt.apply(this, arguments);
  };
  J.vraag = function (id, body) {
    J.uit[id] = { klaar: false };
    echt(J.url, { method: 'POST', headers: Object.assign({}, J.h, { 'content-type': 'application/json' }), body: JSON.stringify(body) })
      .then(function (r) { return r.json().then(function (j) { J.uit[id] = { klaar: true, status: r.status, data: j.data || null, fout: (j.errors || []).map(function (e) { return String(e.message || e.statusCode || e).slice(0, 300); }) }; }); })
      .catch(function (e) { J.uit[id] = { klaar: true, status: 0, data: null, fout: [String(e).slice(0, 200)] }; });
    return 'ok';
  };
  return 'wacht';
})()
"""
_VELDEN = ' '.join(['lastModified', *dict.fromkeys(k for k in naar_inky({**HT.STANDAARD, 'foto': 'tegenover', 'lijn': True, 'banner': {'hoogte': 60, 'url': ''}}, True, True)[0]
                                                   if not k.startswith('signatureFieldStyle') and not k.startswith('signatureCustomBodyCellVerbose') and not k.startswith('signatureCustomBodyCellMinimal') and k != 'signatureSocialHandles'),
                    'signatureSocialHandles { platform handle }', *[f'signatureCustomBodyCell{s}{k} {{ separator fields }} signatureCustomBodyCell{s}{k}Alignment' for s in ('Verbose', 'Minimal') for k in ('', 'Column2')],
                    *[f'{_sleutel(v)} {{ fontSize fontFamily color fontWeight }}' for v in STIJL]])
_LEES = ('query JdHandtekening($teamId: ID!) { team(teamId: $teamId) { teamId policySettings { ' + _VELDEN + ' } '
         'signatureRenderingData { logoImage { sourceTeamId dataUri } footerImage { sourceTeamId dataUri } userStats { totalActiveUsers } } } }')
_ZET = 'mutation UpdateTeamPolicySettings($input: UpdatePolicySettingsInput!) { updatePolicySettings(input: $input) { teamId } }'
_BEELD = 'mutation uploadLogo($input: UploadLogoInput!) { uploadLogo(input: $input) { success message } }'


class Pagina:
    """INKY in een eigen venster. Alles wat de app vraagt, loopt via de pagina zelf."""

    def __init__(self, url: str, titel: str):
        if VENSTER is None:
            raise ApiFout('Dit kan alleen in de app zelf, niet in een browser.')
        self.url, self.dicht, self.nr = url.rstrip('/'), False, 0
        self.w = VENSTER(self.url + '/settings/signatures', titel, self._dicht)

    def _dicht(self) -> None:
        self.dicht = True

    def _js(self, code: str):
        if self.dicht:
            raise ApiFout('Het venster van INKY is gesloten. Er is verder niets gewijzigd.')
        try:
            return self.w.evaluate_js(code)
        except Exception as e:  # noqa: BLE001 - de pagina is net aan het laden
            log.debug('INKY-venster: %s', type(e).__name__)
            return None

    def klaar(self) -> bool:
        """Is de medewerker ingelogd? Alleen op de pagina van INKY zelf; op een inlogpagina doet de app niets."""
        host = json.dumps(urlparse(self.url).netloc)
        return self._js(f"location.host === {host} ? {_HAAK.strip()} : 'elders'") == 'klaar'

    def porren(self, hard: bool) -> None:
        """INKY is open, maar de pagina had haar gegevens al binnen voor de app meekeek: een ander scherm laten openen (`hard`: opnieuw laden)."""
        if self._js('location.host') == urlparse(self.url).netloc:
            self._js(f"location.assign({json.dumps(self.url + '/settings/signatures')})" if hard else
                     "(function () { var a = document.querySelector('a[href$=\"/overview\"]'); if (a) a.click(); })()")

    def vraag(self, query: str, variables: dict, wacht: int = 60) -> dict:
        self.nr += 1
        naam = f'v{self.nr}'
        if self._js(f'window.__jd && window.__jd.h ? window.__jd.vraag({json.dumps(naam)}, {json.dumps({"query": query, "variables": variables})}) : null') != 'ok':
            raise ApiFout('De pagina van INKY is tussendoor opnieuw geladen. Probeer het nog een keer.')
        eind = time.time() + wacht
        while time.time() < eind:
            r = json.loads(self._js(f'JSON.stringify((window.__jd && window.__jd.uit[{json.dumps(naam)}]) || null)') or 'null')
            if r and r.get('klaar'):
                if r.get('fout') or not r.get('data'):
                    log.warning('INKY-venster: status %s, %s', r.get('status'), r.get('fout'))
                    raise ApiFout('INKY weigerde dit: ' + ('; '.join(r.get('fout') or []) or f"status {r.get('status')}")[:400])
                return r['data']
            time.sleep(0.3)
        raise ApiFout('INKY gaf geen antwoord. Kijk in INKY of de handtekening goed staat.')

    def beeld(self, aan: bool) -> None:
        """Venster laten zien of verbergen (INKY-instellingen: na het inloggen werkt de app op de achtergrond door)."""
        try:
            self.w.show() if aan else self.w.hide()
        except Exception as e:  # noqa: BLE001 - dan blijft het venster zoals het is
            log.info('INKY-venster: %s', type(e).__name__)

    def stop(self) -> None:
        if not self.dicht:
            try:
                self.w.destroy()
            except Exception:  # noqa: BLE001
                pass


# ---------------------------------------------------------------- de klus
_JOBS: dict = {}   # teamId -> stand
_lock = threading.Lock()


def _map():
    p = lokaal.app_map() / 'inky-handtekeningen'
    p.mkdir(parents=True, exist_ok=True)
    return p


def _vorige(tid: str):
    return _map() / f"{re.sub(r'[^A-Za-z0-9_.-]', '_', tid)[:80]}.json"


def _lees(pg, tid: str) -> tuple[dict, dict]:
    t = (pg.vraag(_LEES, {'teamId': tid}) or {}).get('team') or {}
    if t.get('teamId') != tid or not t.get('policySettings'):
        raise ApiFout('INKY geeft de handtekeninginstellingen van deze klant niet terug. Heeft jouw INKY-account toegang tot deze klant?')
    return t['policySettings'], t.get('signatureRenderingData') or {}


def _beeld(pg, tid: str, doel: str, data_url: str, naam: str) -> None:
    soort = re.match(r'data:(image/[a-z]+);base64,', data_url)
    r = (pg.vraag(_BEELD, {'input': {'teamId': tid, 'imageDataUrl': data_url, 'imageFileName': naam, 'imageFileType': soort[1] if soort else 'image/png', 'purpose': doel}}, 90) or {}).get('uploadLogo') or {}
    if not r.get('success'):
        raise ApiFout(f"INKY nam de afbeelding '{naam}' niet aan: {str(r.get('message') or 'geen reden opgegeven')[:200]}")


def _zet(pg, tid: str, nieuw: dict, nu: dict) -> list[str]:
    """Opslaan en nalezen. Geeft de instellingen terug die anders in INKY staan."""
    pg.vraag(_ZET, {'input': {'teamId': tid, 'policySettingsInput': {'lastModified': nu.get('lastModified'), **nieuw}}}, 90)
    return verschil(nieuw, _lees(pg, tid)[0])


def _werk(j: dict, team: dict, rec: dict, url: str, klaar) -> None:
    pg, tid = None, team['id']
    try:
        pg = Pagina(url, f"INKY: handtekening van {team['name']}")
        begin = por = time.time()
        porren = 0
        while not pg.klaar():
            if j['stop'] or time.time() - begin > INLOG_MIN * 60:
                raise ApiFout('Gestopt. Er is niets gewijzigd in INKY.' if j['stop'] else 'Er is niet ingelogd bij INKY. Er is niets gewijzigd.')
            if time.time() - por > 6:   # al ingelogd, maar de pagina was eerder klaar dan de app
                por, porren = time.time(), porren + 1
                pg.porren(porren % 3 == 0)
            time.sleep(0.25)
        j['fase'] = 'lezen'
        nu, beeld = _lees(pg, tid)
        if j['wat'] == 'vorige':
            oud = json.loads(_vorige(tid).read_text(encoding='utf-8'))
            j['fase'] = 'opslaan'
            for doel, k in (('signature_logo', 'logo'), ('signature_footer', 'banner')):
                if oud.get(k):
                    _beeld(pg, tid, doel, oud[k], k + '.png')
            j['anders'] = _zet(pg, tid, oud['instellingen'], nu)
            _vorige(tid).unlink(missing_ok=True)
        else:
            nieuw, j['niet'] = naar_inky(rec['design'], bool(rec.get('logo')), bool(rec.get('banner')), rec.get('dagenVeld'), j['wat'] == 'iedereen')
            j['mensen'] = ((beeld.get('userStats') or {}).get('totalActiveUsers')) or 0
            actief = bool(nu.get('signatureEnableTeamSignature')) and nu.get('signatureDeploymentMode') in ('REQUIRED', 'OPT_OUT')
            van_app = (rec.get('inky') or {}).get('at')
            if actief and not van_app:
                j.update(fase='vraag', bestaand=nu.get('signatureCompanyName') or team['name'])
                while not j['door']:
                    if j['stop'] or pg.dicht:
                        raise ApiFout('Gestopt. De handtekening in INKY is niet gewijzigd.')
                    time.sleep(0.3)
            if not van_app and nu.get('signatureEnableTeamSignature'):   # alleen wat er stond voor de app er iets in zette
                _vorige(tid).write_text(json.dumps({'at': HT._nu(), 'klant': team['name'], 'instellingen': {k: v for k, v in nu.items() if k != 'lastModified'},
                                                    'logo': (beeld.get('logoImage') or {}).get('dataUri') or '', 'banner': (beeld.get('footerImage') or {}).get('dataUri') or ''}, ensure_ascii=False), encoding='utf-8')
            j['fase'] = 'afbeeldingen'
            for doel, k in (('signature_logo', 'logo'), ('signature_footer', 'banner')):
                if rec.get(k) and (k == 'logo' or HT.heel(rec['design'])['banner']):
                    _beeld(pg, tid, doel, 'data:image/png;base64,' + base64.b64encode(HT._logo(rec[k])).decode(), k + '.png')
            j['fase'] = 'opslaan'
            j['anders'] = _zet(pg, tid, nieuw, nu)
        if j['anders']:
            log.warning('INKY-handtekening: anders teruggelezen: %s', j['anders'])
        klaar(j)
        j['fase'] = 'klaar'
    except Exception as e:  # noqa: BLE001 - naar het scherm
        if not isinstance(e, ApiFout):
            log.exception('INKY-handtekening')
        j.update(fase='fout', fout=str(e)[:500] if isinstance(e, ApiFout) else 'Het invullen in INKY is mislukt. Kijk in INKY of de handtekening goed staat.')
    finally:
        if pg:
            pg.stop()


def _toon(tid: str) -> dict:
    j = _JOBS.get(tid) or {'fase': ''}
    return {**{k: j.get(k) for k in ('fase', 'wat', 'fout', 'bestaand', 'mensen')}, 'niet': j.get('niet') or [], 'anders': j.get('anders') or [], 'vorige': _vorige(tid).exists(), 'kan': VENSTER is not None}


@api('ik.ht.inky.start')
def inky_start(c: Ctx, b: dict) -> dict:
    """{teamId, wat: proef|iedereen|vorige}: de handtekening in INKY zetten (op proef of voor iedereen), of terugzetten wat er eerst stond. Voortgang via ik.ht.inky.stand."""
    HT._zet_auth(c)
    t, wat = HT._team(b), b.get('wat')
    if wat not in ('proef', 'iedereen', 'vorige'):
        raise ApiFout('Onbekende keuze.')
    rec = HT._lees(t['id'], vers=True)
    if wat == 'vorige' and not _vorige(t['id']).exists():
        raise ApiFout('Op deze computer is geen eerdere handtekening van deze klant bewaard.')
    if wat != 'vorige' and not rec.get('design'):
        raise ApiFout('Maak en bewaar eerst een ontwerp.')
    url = IK.CONSOLE.get((IK._sleutels() or {}).get('region', 'eu'), '')
    wie, vinger = HT._wie(c), HT._vinger(rec['design'], rec.get('logo'), rec.get('banner')) if rec.get('design') else ''

    def klaar(j):
        def zet(r):
            if wat == 'vorige':
                for k in ('inky', 'klaar'):
                    r.pop(k, None)
                if r.get('stand') == 'ingesteld':
                    r['stand'] = 'ontwerp'
                return
            r['inky'] = {'at': HT._nu(), 'by': wie, 'wat': wat}
            if not r.get('design') or HT._vinger(r['design'], r.get('logo'), r.get('banner')) != vinger:   # intussen aangepast: niet als gedaan melden
                return
            stappen = HT.stappen(r['design'], t['name'], r.get('logo'), r.get('banner'), r.get('dagenVeld'))
            r['klaar'] = {x['key']: x['merk'] for s in (stappen if wat == 'iedereen' else stappen[:-1]) for x in s['items']}
            if wat == 'iedereen':
                r['stand'] = 'ingesteld'
        HT._wijzig(t['id'], zet)
    with _lock:
        bezig = _JOBS.get(t['id'])
        if bezig and bezig['fase'] not in ('klaar', 'fout'):
            return _toon(t['id'])
        if any(x['fase'] not in ('klaar', 'fout') for x in _JOBS.values()):
            raise ApiFout('De app is al met een andere klant bezig in INKY. Wacht tot dat klaar is.')
        j = _JOBS[t['id']] = {'id': uuid.uuid4().hex, 'fase': 'inloggen', 'wat': wat, 'stop': False, 'door': False}
    threading.Thread(target=_werk, args=(j, t, rec, url, klaar), daemon=True, name='inky-handtekening').start()
    c.L(f"INKY: handtekening van {t['name']} {'terugzetten' if wat == 'vorige' else 'invullen'} gestart")
    return _toon(t['id'])


@api('ik.ht.inky.stand')
def inky_stand(c: Ctx, b: dict) -> dict:
    """{teamId, door?: true = bestaande handtekening vervangen, stop?: true}"""
    HT._zet_auth(c)
    t = HT._team(b)
    j = _JOBS.get(t['id'])
    if j:
        j['door'] = j['door'] or bool(b.get('door'))
        if b.get('door') and j['fase'] == 'vraag':
            j['fase'] = 'afbeeldingen'
        j['stop'] = j['stop'] or bool(b.get('stop'))
    return _toon(t['id'])
