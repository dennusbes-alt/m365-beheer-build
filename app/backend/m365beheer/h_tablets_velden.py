"""Android-tablets (v2.170): alle overige instellingen van het kioskprofiel in gewone taal, om te lezen en te wijzigen. Zie h_tablets.

Elke regel: (veld bij Microsoft, naam in de app, soort, keuzes of grenzen, uitleg). Soorten:
  mag    = Microsoft noemt het 'geblokkeerd'; in de app is aan = het mag
  aan    = gewoon aan of uit
  keuze  = vaste waarden van Microsoft met een Nederlandse naam
  getal  = heel getal met onder- en bovengrens; leeg = niet ingesteld
  adres  = https-adres van een afbeelding; leeg = geen
  tijd   = minuten na middernacht, getoond als uu:mm
  lader  = scherm blijft aan zolang de tablet laadt
Wat al een eigen plek in het scherm heeft (wifi, volume, camera, indeling) staat hier bewust niet. De waarden komen uit de documentatie van Graph (beta).
"""
from __future__ import annotations

import re

from .clients import ApiFout

GROEPEN = (
    ('scherm', 'Uiterlijk en gedrag', (
        ('kioskModeWallpaperUrl', 'Achtergrond', 'adres', None, 'Adres van een afbeelding die zonder inloggen te openen is, liefst 1920 bij 1080.'),
        ('kioskModeFolderIcon', 'Vorm van mappen', 'keuze', (('notConfigured', 'Standaard'), ('darkSquare', 'Donker vierkant'), ('darkCircle', 'Donker rond'), ('lightSquare', 'Licht vierkant'), ('lightCircle', 'Licht rond')), ''),
        ('kioskModeShowAppNotificationBadge', 'Aantal ongelezen meldingen op de apps', 'aan', None, ''),
        ('kioskModeVirtualHomeButtonEnabled', 'Startknop op het scherm', 'aan', None, 'Handig als de knoppen onderin uit staan: zo komt de medewerker terug bij het startscherm.'),
        ('kioskModeVirtualHomeButtonType', 'Soort startknop', 'keuze', (('notConfigured', 'Standaard'), ('swipeUp', 'Omhoog vegen'), ('floating', 'Zwevende knop')), ''),
        ('kioskCustomizationSystemNavigation', 'Knoppen onderin', 'keuze', (('notConfigured', 'Geen'), ('homeButtonOnly', 'Alleen de startknop'), ('navigationEnabled', 'Startknop en recente apps')), 'Nodig als je meldingen toont.'),
        ('stayOnModes', 'Scherm blijft aan als de tablet aan de lader ligt', 'lader', None, ''),
        ('passwordMinutesOfInactivityBeforeScreenTimeout', 'Scherm gaat uit na (minuten)', 'getal', (1, 60), 'Leeg = de stand van de tablet zelf.'),
        ('passwordBlockKeyguard', 'Vergrendelscherm overslaan', 'aan', None, 'Dan komt de tablet meteen op het startscherm.'),
        ('kioskModeScreenSaverConfigurationEnabled', 'Schermbeveiliging', 'aan', None, ''),
        ('kioskModeScreenSaverImageUrl', 'Afbeelding van de schermbeveiliging', 'adres', None, 'Adres van een afbeelding die zonder inloggen te openen is.'),
        ('kioskModeScreenSaverStartDelayInSeconds', 'Schermbeveiliging start na (seconden)', 'getal', (1, 86400), ''),
        ('kioskModeScreenSaverDisplayTimeInSeconds', 'Schermbeveiliging duurt (seconden)', 'getal', (0, 86400), '0 = tot iemand het scherm aanraakt.'))),
    ('veilig', 'Wat de tablet toelaat', (
        ('screenCaptureBlocked', 'Schermafdrukken maken', 'mag', None, ''),
        ('microphoneForceMute', 'Microfoon gebruiken', 'mag', None, 'Nodig om te bellen en voor spraak.'),
        ('kioskCustomizationPowerButtonActionsBlocked', 'Uitzetten en herstarten met de aan-uitknop', 'mag', None, ''),
        ('storageBlockUsbFileTransfer', 'Bestanden overzetten via usb', 'mag', None, ''),
        ('storageBlockExternalMedia', 'Geheugenkaart gebruiken', 'mag', None, ''),
        ('bluetoothBlockContactSharing', 'Contacten delen via bluetooth', 'mag', None, ''),
        ('cellularBlockWiFiTethering', 'Internet delen met andere apparaten', 'mag', None, ''),
        ('dataRoamingBlocked', 'Mobiel internet in het buitenland', 'mag', None, ''),
        ('wifiBlockEditPolicyDefinedConfigurations', 'Vaste wifi-netwerken van het beheer wijzigen', 'mag', None, ''),
        ('dateTimeConfigurationBlocked', 'Datum en tijd wijzigen', 'mag', None, ''),
        ('accountsBlockModification', 'Accounts toevoegen of wijzigen', 'mag', None, ''),
        ('usersBlockAdd', 'Gebruikers toevoegen', 'mag', None, ''),
        ('usersBlockRemove', 'Gebruikers verwijderen', 'mag', None, ''),
        ('factoryResetBlocked', 'Terugzetten naar fabrieksinstellingen', 'mag', None, ''),
        ('securityDeveloperSettingsEnabled', 'Ontwikkelaarsopties en veilige modus', 'aan', None, 'Liever uit: hiermee kan iemand uit de kiosk komen.'),
        ('appsAllowInstallFromUnknownSources', 'Apps van buiten Google Play installeren', 'aan', None, 'Liever uit.'),
        ('securityRequireVerifyApps', 'Apps laten controleren op virussen', 'aan', None, ''))),
    ('update', 'Bijwerken', (
        ('appsAutoUpdatePolicy', 'Apps bijwerken', 'keuze', (('notConfigured', 'Standaard'), ('wiFiOnly', 'Alleen via wifi'), ('always', 'Altijd, ook mobiel'), ('userChoice', 'De gebruiker kiest'), ('never', 'Nooit')), ''),
        ('systemUpdateInstallType', 'Android bijwerken', 'keuze', (('deviceDefault', 'Standaard van de tablet'), ('automatic', 'Meteen en vanzelf'), ('windowed', 'In een vast tijdvak'), ('postpone', '30 dagen uitstellen')), 'In een vast tijdvak is het prettigst: dan herstart de tablet niet onder het werk.'),
        ('systemUpdateWindowStartMinutesAfterMidnight', 'Tijdvak begint om', 'tijd', None, ''),
        ('systemUpdateWindowEndMinutesAfterMidnight', 'Tijdvak eindigt om', 'tijd', None, ''))),
    ('aanmelden', 'Aanmelden op de tablet', (
        ('kioskModeManagedHomeScreenSignInEnabled', 'Medewerkers melden zich aan met hun werkaccount', 'aan', None, 'Alleen voor tablets die zijn ingeschreven voor gedeeld gebruik met Entra. Laat dit anders uit.'),
        ('kioskModeManagedHomeScreenPinRequired', 'Zelf een pincode kiezen tijdens het aanmelden', 'aan', None, ''),
        ('kioskModeManagedHomeScreenPinComplexity', 'Soort pincode', 'keuze', (('notConfigured', 'Standaard'), ('simple', 'Eenvoudig'), ('complex', 'Sterk')), ''),
        ('kioskModeManagedHomeScreenAutoSignout', 'Vanzelf afmelden', 'aan', None, ''),
        ('kioskModeManagedHomeScreenInactiveSignOutDelayInSeconds', 'Afmelden na (seconden zonder gebruik)', 'getal', (30, 86400), ''))),
)
REGELS = {v: (naam, soort, extra) for _, _, rij in GROEPEN for v, naam, soort, extra, _ in rij}
# Deze regels hebben alleen zin als een andere aan staat: veld -> (ander veld, waarde)
ALS = {'kioskModeVirtualHomeButtonType': ('kioskModeVirtualHomeButtonEnabled', True), 'systemUpdateWindowStartMinutesAfterMidnight': ('systemUpdateInstallType', 'windowed'),
       'systemUpdateWindowEndMinutesAfterMidnight': ('systemUpdateInstallType', 'windowed'), 'kioskModeManagedHomeScreenPinComplexity': ('kioskModeManagedHomeScreenPinRequired', True),
       'kioskModeManagedHomeScreenPinRequired': ('kioskModeManagedHomeScreenSignInEnabled', True), 'kioskModeManagedHomeScreenAutoSignout': ('kioskModeManagedHomeScreenSignInEnabled', True),
       'kioskModeManagedHomeScreenInactiveSignOutDelayInSeconds': ('kioskModeManagedHomeScreenAutoSignout', True),
       **{v: ('kioskModeScreenSaverConfigurationEnabled', True) for v in ('kioskModeScreenSaverImageUrl', 'kioskModeScreenSaverStartDelayInSeconds', 'kioskModeScreenSaverDisplayTimeInSeconds')}}


def definitie() -> list[dict]:
    """Voor het scherm: welke instellingen er zijn."""
    return [{'key': k, 'titel': t, 'velden': [{'v': v, 'l': naam, 's': soort, 'u': uitleg, **({'o': [{'v': a, 'l': b} for a, b in extra]} if soort == 'keuze' else {'van': extra[0], 'tot': extra[1]} if soort == 'getal' else {}),
                                              **({'als': list(ALS[v])} if v in ALS else {})} for v, naam, soort, extra, uitleg in rij]} for k, t, rij in GROEPEN]


def _lees(p: dict, veld: str):
    soort, extra = REGELS[veld][1:]
    w = p.get(veld)
    if soort == 'mag':
        return not w
    if soort == 'aan':
        return bool(w)
    if soort == 'lader':
        return bool(set(w or []) - {'notConfigured'})
    if soort == 'keuze':
        return w if w in {a for a, _ in extra} else extra[0][0]
    if soort == 'tijd':
        return f'{int(w) // 60 % 24:02}:{int(w) % 60:02}' if isinstance(w, int) else ''
    return '' if w is None else w


def lees(p: dict) -> dict:
    return {v: _lees(p, v) for v in REGELS}


def keur(w) -> dict:
    """Alleen bekende velden met een waarde die Microsoft kent; anders een duidelijke melding."""
    uit = {}
    for v, x in (w if isinstance(w, dict) else {}).items():
        if v not in REGELS:
            continue
        naam, soort, extra = REGELS[v]
        if soort in ('mag', 'aan', 'lader'):
            uit[v] = bool(x)
        elif soort == 'keuze':
            if x not in {a for a, _ in extra}:
                raise ApiFout(f"Kies een geldige waarde bij '{naam}'.")
            uit[v] = x
        elif x in (None, ''):
            uit[v] = ''
        elif soort == 'getal':
            if not re.fullmatch(r'\d{1,6}', str(x)) or not extra[0] <= int(x) <= extra[1]:
                raise ApiFout(f"'{naam}' is een getal van {extra[0]} tot {extra[1]}.")
            uit[v] = int(x)
        elif soort == 'tijd':
            if not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', str(x)):
                raise ApiFout(f"Vul bij '{naam}' een tijd in, bijvoorbeeld 02:00.")
            uit[v] = str(x)
        else:
            x = str(x).strip()
            if not re.fullmatch(r'https://[^\s"<>]{4,1000}', x):
                raise ApiFout(f"'{naam}' moet een adres zijn dat begint met https://.")
            uit[v] = x
    if uit.get('systemUpdateInstallType') == 'windowed' and not (uit.get('systemUpdateWindowStartMinutesAfterMidnight') and uit.get('systemUpdateWindowEndMinutesAfterMidnight')):
        raise ApiFout('Vul bij Android bijwerken in wanneer het tijdvak begint en eindigt.')
    return uit


def _terug(veld: str, x):
    soort = REGELS[veld][1]
    if soort == 'mag':
        return not x
    if soort == 'lader':
        return ['ac', 'usb', 'wireless'] if x else []
    if soort == 'tijd':
        return int(x[:2]) * 60 + int(x[3:]) if x else None
    return None if x == '' else x


def wijziging(w: dict, oud: dict | None) -> dict:
    """Gekozen waarden -> velden voor Microsoft; alleen wat anders is dan nu."""
    nu = lees(oud or {})
    return {v: _terug(v, x) for v, x in w.items() if x != nu[v]}
