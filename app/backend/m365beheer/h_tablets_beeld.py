"""Android-tablets (v2.173, 'tablet.beeld*'): een afbeelding uploaden als achtergrond of schermbeveiliging. Zie h_tablets.

Intune neemt voor een tablet alleen een webadres aan dat zonder inloggen te openen is; een bestand meesturen kan niet. De app zet de afbeelding daarom bij de klant zelf neer, in de huisstijl van de
aanmeldpagina (Entra company branding): die afbeeldingen staan op een openbaar adres van Microsoft (aadcdn.msauthimages.net), want de aanmeldpagina toont ze voor iemand is ingelogd. Getest op 2-1-2027.
De gewone huisstijl verandert niet: de afbeelding komt bij een taal die hier niemand gebruikt (`TALEN`). Een browser die in die taal staat, ziet hem bij het aanmelden als achtergrond.
Per taal past een afbeelding. Een plek is vrij als geen enkel profiel de afbeelding nog gebruikt; een taal waarin iemand zelf iets heeft ingesteld, blijft altijd met rust.
Voor de app het adres invult, haalt hij de afbeelding zonder inloggen op: lukt dat niet, dan lukt het de tablet ook niet. NIET bewezen: uploaden bij een echte klant en het beeld op een echte tablet.
"""
from __future__ import annotations

import base64
import binascii
import logging
import re
import time

from . import h_handtekening_site as HS
from .clients import GB, ApiFout, _sessie, _verstuur
from .context import Ctx, api
from .h_huisstijl import _org

log = logging.getLogger('m365beheer')
TALEN = ('eu-ES', 'gl-ES', 'kk-KZ', 'et-EE', 'lv-LV', 'ms-MY')
ANDERE = ('bannerLogo', 'squareLogo', 'squareLogoDark', 'favicon', 'headerLogo', 'customCSS')
TEKSTEN = ('signInPageText', 'usernameHintText', 'backgroundColor', 'customPrivacyAndCookiesText', 'customTermsOfUseText', 'customCannotAccessYourAccountText', 'customForgotMyPasswordText')
VELDEN = ('kioskModeWallpaperUrl', 'kioskModeScreenSaverImageUrl', 'kioskModeManagedHomeScreenSignInBackground', 'kioskModeManagedHomeScreenSignInBrandingLogo')
MAX = 300 * 1024
ROL = 'De afbeelding kan hier niet worden geplaatst: in de GDAP-relatie met deze klant ontbreekt de rol Organizational Branding Administrator. Je kunt wel een webadres invullen.'


def soort_van(data: bytes) -> str:
    return next((s for b, s in HS.BEELD.items() if data.startswith(b) and (s != 'image/webp' or data[8:12] == b'WEBP')), '')


def _foto(tekst) -> bytes:
    try:
        data = base64.b64decode(str(tekst or '').split(',')[-1], validate=True)
    except (ValueError, binascii.Error):
        data = b''
    if soort_van(data) not in ('image/jpeg', 'image/png'):
        raise ApiFout('Kies een afbeelding (JPG of PNG).')
    if len(data) > MAX:
        raise ApiFout('De afbeelding is te groot: Microsoft neemt hooguit 300 kB aan.')
    return data


def adres(x: dict) -> str:
    cdn, rel = (x.get('cdnList') or [''])[0], x.get('backgroundImageRelativeUrl') or ''
    return f"https://{cdn.rstrip('/')}/{rel.lstrip('/')}" if re.fullmatch(r'[\w.-]+/?', cdn) and rel else ''


def _kaal(url) -> str:
    return str(url or '').split('?')[0].lower()


def kies_taal(lijst: list[dict], gebruikt: set) -> tuple[str, dict | None]:
    """Een vrije plek: eerst een taal die er nog niet is, anders een plek van de app die geen profiel meer gebruikt."""
    per = {str(x.get('id') or '').lower(): x for x in lijst}
    vast = per.get('0') or per.get('default') or {}
    vrij = None
    for t in TALEN:
        x = per.get(t.lower())
        if x is None:
            return t, None
        # een spatie als tekst (met eventueel de kleur erbij) is hoe de app de plek zelf maakte, zie `_plek`
        spatie = bool(x.get('signInPageText')) and not x['signInPageText'].strip()
        eigen = any(str(x.get(k) or '').strip() and x.get(k) != vast.get(k) and not (spatie and k == 'backgroundColor') for k in (*TEKSTEN, *(a + 'RelativeUrl' for a in ANDERE)))
        if not vrij and not eigen and _kaal(adres(x)) not in gebruikt:
            vrij = (t, x)
    if not vrij:
        raise ApiFout('Alle plekken voor afbeeldingen zijn bij deze klant in gebruik. Haal bij een andere set de achtergrond weg, of vul een webadres in.')
    return vrij


def haal(url: str) -> bytes:
    """De afbeelding ophalen zoals de tablet het doet: zonder inloggen."""
    data, _, eind = HS._haal(url, 8_000_000, 20)
    if not soort_van(data) or not eind.startswith('https://'):
        raise ApiFout('Op dit adres staat geen afbeelding, maar bijvoorbeeld een inlogpagina. De tablet kan hem dan ook niet ophalen. Kies het bestand zelf, dan zet de app het op een goede plek.')
    return data


def _plek(c: Ctx, basis: str, taal: str) -> None:
    """Een nieuwe taal maken. Alleen {'id'} weigert Microsoft ('Provide at least one property to configure branding', gezien op 2-1-2027), dus gaat er een onzichtbare tekst mee (een spatie, zoals in het voorbeeld
    van Microsoft). Is dat niet genoeg, dan ook een kleur: die is alleen te zien bij een browser in deze taal en zonder achtergrond."""
    try:
        c.g.post(basis, {'id': taal, 'signInPageText': ' '})
    except ApiFout as e:
        if e.status != 400:
            raise
        log.info('Plek voor de tabletachtergrond geweigerd, nu met een kleur erbij: %s', str(e)[:200])
        c.g.post(basis, {'id': taal, 'signInPageText': ' ', 'backgroundColor': '#FFFFFF'})


def zet(c: Ctx, beelden: list[bytes], gebruikt: set) -> str:
    """beelden: dezelfde afbeelding, de beste eerst; weigert Microsoft die op de afmeting, dan de volgende. Geeft het openbare adres."""
    basis = f'/organization/{_org(c)}/branding/localizations'
    try:
        lijst = c.g.all(basis)
    except ApiFout as e:
        if e.status in (401, 403):
            raise ApiFout(ROL, e.status) from None
        if e.status != 404:
            raise
        lijst = []   # nog helemaal geen huisstijl
    taal, oud = kies_taal(lijst, gebruikt)
    try:
        if not oud:
            _plek(c, basis, taal)
    except ApiFout as e:
        raise ApiFout(ROL, e.status) if e.status in (401, 403) else ApiFout(f'Microsoft nam de afbeelding niet aan: {str(e)[:200]} Je kunt ook een webadres invullen.', e.status) from None
    for i, data in enumerate(beelden):
        for poging in range(4):   # een plek die net is gemaakt, kent Microsoft soms nog niet
            r = _verstuur(_sessie(), 'PUT', f'{GB}{basis}/{taal}/backgroundImage', data=data, headers={'Authorization': 'Bearer ' + c.g._token(), 'Content-Type': soort_van(data)}, timeout=120)
            if r.status_code != 404 or poging == 3:
                break
            time.sleep(3)
        if r.status_code < 400:
            break
        log.info('Achtergrond voor tablets geweigerd (%s), afbeelding %s van %s', r.status_code, i + 1, len(beelden))
        if r.status_code in (401, 403):
            raise ApiFout(ROL, r.status_code)
        if r.status_code not in (400, 413, 415) or i == len(beelden) - 1:
            raise ApiFout(f'Microsoft nam de afbeelding niet aan (fout {r.status_code}). Probeer een andere afbeelding, of vul een webadres in.', r.status_code)
    was, url = adres(oud or {}), ''
    for _ in range(20):
        try:
            url = adres(c.g.get(f'{basis}/{taal}'))
            if url and url != was:
                haal(url)
                c.L('Afbeelding voor de tablets klaargezet bij de klant.')
                return url
        except ApiFout as e:
            log.info('Achtergrond voor tablets nog niet openbaar: %s', e)
        time.sleep(3)
    raise ApiFout('De afbeelding is geplaatst, maar Microsoft geeft hem nog niet vrij. Aan de tablets is niets veranderd. Probeer het over een paar minuten opnieuw.')


@api('tablet.beeld')
def tablet_beeld(c: Ctx, b: dict) -> dict:
    """{url}: de afbeelding op dit adres, opgehaald zonder inloggen (voor het voorbeeld en als controle)."""
    url = str(b.get('url') or '').strip()
    if not re.fullmatch(r'https://[^\s"<>]{4,1000}', url):
        raise ApiFout('Vul een adres in dat begint met https://.')
    data = haal(url)
    return {'image': f'data:{soort_van(data)};base64,' + base64.b64encode(data).decode(), 'kb': round(len(data) / 1024)}


@api('tablet.beeld.zet')
def tablet_beeld_zet(c: Ctx, b: dict) -> dict:
    """{images: [data-url, kleinere data-url?]}: plaatsen en het openbare adres teruggeven. Het kioskprofiel verandert hier nog niet door."""
    from .h_tablets import BETA, SOORT, _probeer
    beelden = [_foto(x) for x in (b.get('images') or [])[:3]]
    if not beelden:
        raise ApiFout('Kies een afbeelding (JPG of PNG).')
    gebruikt = {_kaal(p.get(v)) for p in _probeer(c, lambda: c.g.all(BETA + '/deviceManagement/deviceConfigurations')) if p.get('@odata.type') == SOORT for v in VELDEN} - {''}
    return {'url': zet(c, beelden, gebruikt)}
