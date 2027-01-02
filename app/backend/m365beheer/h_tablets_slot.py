"""Android-tablets (v2.173): hoe gaat een tablet open? Meteen bruikbaar, met een pincode of met een wachtwoord, per set. Zie h_tablets.

Alles staat in hetzelfde kioskprofiel (androidDeviceOwnerGeneralDeviceConfiguration), dus later alsnog een pincode verplichten is gewoon de set aanpassen. Volgens Microsoft vraagt een
kiosktablet die al in gebruik is er dan zelf om en kan de medewerker pas verder als de code goed is. Andersom niet: een pincode die al op een tablet staat, haalt Android er nooit vanzelf af.
Vingerafdruk en gezicht zijn bij Microsoft onderdelen van het vergrendelscherm die je kunt uitzetten (passwordBlockKeyguardFeatures); ze komen altijd naast een pincode of wachtwoord.

`lees` en `wijziging` zijn zuiver en los te testen. wijziging geeft alleen velden die echt anders worden; een eis die dit scherm niet kent (customPassword, patroon) blijft staan zolang niemand hem wijzigt.
"""
from __future__ import annotations

from .clients import ApiFout

PIN = {'numericComplex': 'Geen makkelijke reeks zoals 1234 of 0000', 'numeric': 'Elke pincode mag'}
WOORD = {'alphanumeric': 'Letters en cijfers', 'alphanumericWithSymbols': 'Letters, cijfers en leestekens', 'alphabetic': 'Alleen letters is genoeg'}
ANDERS = {'required': 'Pincode, wachtwoord of patroon', 'lowSecurityBiometric': 'Eenvoudige biometrie is genoeg', 'customPassword': 'Eigen eisen, ingesteld in Intune'}   # alleen getoond als een profiel dit al heeft
ZONDER_LENGTE = ('required', 'lowSecurityBiometric')   # Android kent hier geen lengte
SOORTEN = ('open', 'pin', 'wachtwoord', 'vrij')
TEKENS = tuple(f'passwordMinimum{x}Characters' for x in ('Letter', 'LowerCase', 'NonLetter', 'Numeric', 'Symbol', 'UpperCase'))
GETAL = (('min', 'passwordMinimumLength', 4, 16, 'De lengte'), ('fouten', 'passwordSignInFailureCountBeforeFactoryReset', 4, 11, 'Wissen na foute pogingen'),
         ('geldig', 'passwordExpirationDays', 1, 365, 'Opnieuw kiezen na'), ('vorige', 'passwordPreviousPasswordCountToBlock', 0, 24, 'Niet hergebruiken'))
ONDERDELEN = ('camera', 'notifications', 'unredactedNotifications', 'trustAgents', 'fingerprint', 'remoteInput', 'face', 'iris')
LEEG = {'eis': '', 'min': '', 'fouten': '', 'geldig': '', 'vorige': '', 'vinger': True, 'gezicht': True, 'verberg': False}


def _eis(p: dict) -> str:
    e = p.get('passwordRequiredType')
    return '' if e in (None, '', 'deviceDefault') else e


def lees(p: dict) -> dict:
    eis, uit = _eis(p), set(p.get('passwordBlockKeyguardFeatures') or [])
    alles = 'allFeatures' in uit
    getallen = {k: p.get(v) if isinstance(p.get(v), int) else '' for k, v, *_ in GETAL}
    return {**LEEG, 'soort': ('pin' if eis in PIN else 'wachtwoord') if eis else 'open' if p.get('passwordBlockKeyguard') else 'vrij', 'eis': eis, **getallen,
            'vinger': not (alles or uit & {'fingerprint', 'biometrics'}), 'gezicht': not (alles or uit & {'face', 'biometrics'}), 'verberg': alles or 'unredactedNotifications' in uit}


def keur(s) -> dict | None:
    """Keuze uit het scherm; None = niet meegestuurd, dan blijft alles zoals het is."""
    if not isinstance(s, dict) or s.get('soort') not in SOORTEN:
        return None
    if s['soort'] in ('open', 'vrij'):
        return {**LEEG, 'soort': s['soort']}
    kan = PIN if s['soort'] == 'pin' else {**WOORD, **ANDERS}
    eis = s.get('eis') if s.get('eis') in kan else next(iter(kan))
    uit = {**LEEG, 'soort': s['soort'], 'eis': eis, **{k: bool(s.get(k, LEEG[k])) for k in ('vinger', 'gezicht', 'verberg')}}
    for k, _, van, tot, naam in GETAL:
        w = str(s.get(k) if s.get(k) is not None else '').strip()
        if w and (not w.isdigit() or not van <= int(w) <= tot):
            raise ApiFout(f"Vergrendeling: '{naam}' is een getal van {van} tot {tot}.")
        uit[k] = int(w) if w else ''
    if eis in ZONDER_LENGTE:
        uit['min'] = ''
    return uit


def wijziging(s: dict | None, oud: dict | None) -> dict:
    """Velden voor Microsoft; alleen wat anders is dan nu."""
    oud = oud or {}
    nu = lees(oud)
    if s is None or s == nu or s['soort'] == nu['soort'] in ('open', 'vrij'):
        return {}
    b: dict = {}
    eist = s['soort'] in ('pin', 'wachtwoord')
    if s['min'] == '' and eist and s['eis'] not in (*ZONDER_LENGTE, 'customPassword') and (s['eis'] != nu['eis'] or nu['min'] != ''):
        s = {**s, 'min': 6}   # Microsoft wil bij een nieuwe eis ook een lengte
    if s['soort'] != nu['soort'] and (eist or s['soort'] == 'open' or oud.get('passwordBlockKeyguard') is not None):
        b['passwordBlockKeyguard'] = s['soort'] == 'open'
    if eist and oud.get('passwordBlockKeyguard'):   # een overgeslagen vergrendelscherm vraagt nergens om
        b['passwordBlockKeyguard'] = False
    if s['eis'] != nu['eis']:
        b['passwordRequiredType'] = s['eis'] or 'deviceDefault'
        b |= {t: None for t in TEKENS if oud.get(t) is not None}   # eigen eisen horen bij customPassword
        if not eist and oud.get('passwordRequireUnlock') not in (None, 'deviceDefault'):
            b['passwordRequireUnlock'] = 'deviceDefault'
    b |= {v: None if s[k] == '' else s[k] for k, v, *_ in GETAL if s[k] != nu[k]}
    if any(s[k] != nu[k] for k in ('vinger', 'gezicht', 'verberg')):
        nog = set(oud.get('passwordBlockKeyguardFeatures') or []) - {'notConfigured'}
        if 'allFeatures' in nog:
            nog = set(ONDERDELEN)
        if 'biometrics' in nog:
            nog = nog - {'biometrics'} | {'fingerprint', 'face', 'iris'}
        for k, delen in (('vinger', {'fingerprint'}), ('gezicht', {'face', 'iris'})):
            nog = nog - delen if s[k] else nog | delen
        nog = nog | {'unredactedNotifications'} if s['verberg'] else nog - {'unredactedNotifications'}
        b['passwordBlockKeyguardFeatures'] = [x for x in ONDERDELEN if x in nog]
    return b


def zin(s: dict) -> str:
    """In gewone taal, voor het overzicht en het logboek."""
    if s['soort'] == 'open':
        return 'meteen bruikbaar, zonder pincode'
    if s['soort'] == 'vrij':
        return 'niet geregeld, de tablet bepaalt het'
    lengte = f" van minstens {s['min']} {'cijfers' if s['soort'] == 'pin' else 'tekens'}" if s['min'] else ''
    bio = ' of '.join(n for k, n in (('vinger', 'vingerafdruk'), ('gezicht', 'gezicht')) if s[k])
    return f"{'met een pincode' if s['soort'] == 'pin' else 'met een wachtwoord'}{lengte}{f' ({bio} mag ook)' if bio else ''}"


def eist(p: dict) -> bool:
    return bool(_eis(p))


def definitie() -> dict:
    lijst = lambda d: [{'v': k, 'l': t} for k, t in d.items()]  # noqa: E731
    return {'pin': lijst(PIN), 'wachtwoord': lijst(WOORD), 'anders': lijst(ANDERS), 'getallen': {k: [van, tot] for k, _, van, tot, _ in GETAL}}
