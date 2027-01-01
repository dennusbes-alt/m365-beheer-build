"""MyGlue-extensie en -app via Intune uitrollen bij een klant (v2.149, Wachtwoordmanager > stap 'Extensie en app via Intune').

- Windows: één platformscript (deviceManagementScripts, als SYSTEM) dat de MyGlue-extensie toevoegt aan het beleid
  ExtensionInstallForcelist van Microsoft Edge en Google Chrome (HKLM\\SOFTWARE\\Policies\\...). Bestaande regels blijven staan;
  het script voegt alleen toe wat er nog niet in staat. Werkt bij elke start van de klant opnieuw veilig (idempotent).
- iPhone/iPad: de App Store-app 'MyGlue' als iosStoreApp (bundle-ID via de openbare iTunes-zoekdienst), beschikbaar in de
  Bedrijfsportal of verplicht (verplicht installeert alleen stil op beheerde/supervised toestellen).
- Android: er is geen MyGlue-app (alleen de IT Glue-app); medewerkers gebruiken MyGlue in de browser.
- Firefox: het add-on-ID is niet bevestigd, dus niet automatisch; de uitleg linkt naar de add-on.

Opnieuw uitrollen werkt het bestaande script / de bestaande app bij (op naam gevonden) en vervangt de toewijzing.
NIET getest met een echte tenant: of Edge/Chrome de forcelist accepteren op niet-domeingekoppelde (alleen Intune) apparaten,
en de iosStoreApp-velden.
"""
from __future__ import annotations

import base64
import time

from .clients import ApiFout
from .context import Ctx, api

BETA = 'https://graph.microsoft.com/beta'
EDGE_ID = 'cmlcidhhlakmcjlleagkjefaolnggpgh'
CHROME_ID = 'bfcdaalpeodhimbiipneeaoeogkkminc'
IOS_ID = '1334883072'
IOS_URL = f'https://apps.apple.com/nl/app/myglue/id{IOS_ID}'
SCRIPT_NAAM = 'Justdata - MyGlue-extensie (Edge en Chrome)'
APP_NAAM = 'MyGlue'
_BUNDEL: dict = {}


def script_inhoud() -> str:
    """Pure functie: PowerShell (ASCII) dat de MyGlue-extensie in Edge en Chrome laat installeren via het browserbeleid."""
    return f"""# Justdata beheer: MyGlue-extensie verplicht installeren in Microsoft Edge en Google Chrome
$ErrorActionPreference = 'Stop'
$lijst = @(
  @{{ Pad = 'HKLM:\\SOFTWARE\\Policies\\Microsoft\\Edge\\ExtensionInstallForcelist'; Waarde = '{EDGE_ID};https://edge.microsoft.com/extensionwebstorebase/v1/crx' }},
  @{{ Pad = 'HKLM:\\SOFTWARE\\Policies\\Google\\Chrome\\ExtensionInstallForcelist'; Waarde = '{CHROME_ID};https://clients2.google.com/service/update2/crx' }}
)
foreach ($b in $lijst) {{
  if (-not (Test-Path $b.Pad)) {{ New-Item -Path $b.Pad -Force | Out-Null }}
  $item = Get-Item -Path $b.Pad
  $id = $b.Waarde.Split(';')[0]
  $al = $false
  $hoogste = 0
  foreach ($n in $item.GetValueNames()) {{
    $v = [string]$item.GetValue($n)
    if ($v.StartsWith($id)) {{ $al = $true }}
    $g = 0
    if ([int]::TryParse($n, [ref]$g) -and $g -gt $hoogste) {{ $hoogste = $g }}
  }}
  if (-not $al) {{
    New-ItemProperty -Path $b.Pad -Name ([string]($hoogste + 1)) -Value $b.Waarde -PropertyType String -Force | Out-Null
    Write-Output "Toegevoegd: $($b.Pad)"
  }} else {{
    Write-Output "Stond er al: $($b.Pad)"
  }}
}}
"""


def doel_van(doel: str, soort: str) -> dict:
    """Pure functie: Intune-toewijzingsdoel. doel = 'apparaten' | 'gebruikers' | groep-ID; soort = 'script' | 'app'."""
    if doel == 'apparaten':
        return {'@odata.type': '#microsoft.graph.allDevicesAssignmentTarget'}
    if doel == 'gebruikers':
        return {'@odata.type': '#microsoft.graph.allLicensedUsersAssignmentTarget'}
    if not doel:
        raise ApiFout('Kies voor wie het is: alle apparaten, alle gebruikers of een groep.')
    return {'@odata.type': '#microsoft.graph.groupAssignmentTarget', 'groupId': doel}


def _cx(c: Ctx, b: dict) -> Ctx:
    from .h_aankondiging import _klant
    from .h_wachtwoord import stand
    d = stand(str(b['orgId']))
    cx, _naam, _cid = _klant(c, {'company': d.get('name') or '', 'tid': b.get('tid') or d.get('tid') or ''})
    return cx


def _bundel_id() -> str:
    if _BUNDEL.get('id'):
        return _BUNDEL['id']
    import requests
    try:
        r = requests.get(f'https://itunes.apple.com/lookup?id={IOS_ID}&country=nl', timeout=15).json()
        bid = ((r.get('results') or [{}])[0]).get('bundleId') or ''
    except Exception as e:  # noqa: BLE001
        raise ApiFout(f'De gegevens van de MyGlue-app in de App Store konden niet worden opgehaald ({e}).') from e
    if not bid:
        raise ApiFout('De MyGlue-app is niet gevonden in de App Store.')
    _BUNDEL['id'] = bid
    return bid


def _zoek(cx: Ctx, pad: str, naam: str) -> dict | None:
    for x in cx.g.all(BETA + pad):
        if (x.get('displayName') or '') == naam:
            return x
    return None


def _stand(cx: Ctx) -> dict:
    sc = _zoek(cx, '/deviceManagement/deviceManagementScripts?$select=id,displayName,lastModifiedDateTime', SCRIPT_NAAM)
    app = None
    for x in cx.g.all(BETA + "/deviceAppManagement/mobileApps?$filter=isof('microsoft.graph.iosStoreApp')"):
        if IOS_ID in str(x.get('appStoreUrl') or ''):
            app = x
            break
    uit = {'script': None, 'app': None}
    if sc:
        st = {}
        try:
            st = cx.g.get(BETA + f"/deviceManagement/deviceManagementScripts/{sc['id']}/runSummary") or {}
        except ApiFout:
            pass
        uit['script'] = {'id': sc['id'], 'ok': st.get('successDeviceCount'), 'fout': st.get('errorDeviceCount'), 'at': sc.get('lastModifiedDateTime')}
    if app:
        uit['app'] = {'id': app['id'], 'name': app.get('displayName')}
    return uit


@api('wm.intune.stand')
def wm_intune_stand(c: Ctx, b: dict) -> dict:
    """{orgId}: wat er al in Intune staat bij deze klant, plus groepen om aan toe te wijzen."""
    cx = _cx(c, b)
    try:
        st = _stand(cx)
        groepen = [{'id': g['id'], 'name': g.get('displayName') or ''} for g in
                   cx.g.all("/groups?$filter=securityEnabled eq true&$select=id,displayName&$top=999")]
    except ApiFout as e:
        return {'error': f'Intune van deze klant is niet te lezen: {e}', 'groups': []}
    return {**st, 'groups': sorted(groepen, key=lambda g: g['name'].lower()),
            'links': {'edge': f'https://microsoftedge.microsoft.com/addons/detail/{EDGE_ID}',
                      'chrome': f'https://chromewebstore.google.com/detail/myglue-chrome-extension/{CHROME_ID}', 'ios': IOS_URL}}


@api('wm.intune.uitrollen')
def wm_intune_uitrollen(c: Ctx, b: dict) -> dict:
    """{orgId, extensie: bool, ios: bool, doel: apparaten|gebruikers|groupId, iosDoel?, iosVerplicht?}: uitrollen of bijwerken."""
    from .h_wachtwoord import _bewaar, stand
    cx = _cx(c, b)
    naam = stand(str(b['orgId'])).get('name') or ''
    gedaan = []
    st = _stand(cx)
    if b.get('extensie'):
        body = {'displayName': SCRIPT_NAAM, 'description': 'MyGlue-wachtwoordmanager in Edge en Chrome, uitgerold door Justdata beheer',
                'runAsAccount': 'system', 'enforceSignatureCheck': False, 'runAs32Bit': False, 'fileName': 'justdata-myglue-extensie.ps1',
                'scriptContent': base64.b64encode(script_inhoud().encode('utf-8')).decode()}
        if st['script']:
            sid = st['script']['id']
            cx.g.patch(BETA + f'/deviceManagement/deviceManagementScripts/{sid}', body)
        else:
            sid = cx.g.post(BETA + '/deviceManagement/deviceManagementScripts', body)['id']
        cx.g.post(BETA + f'/deviceManagement/deviceManagementScripts/{sid}/assign',
                  {'deviceManagementScriptAssignments': [{'target': doel_van(str(b.get('doel') or ''), 'script')}]})
        gedaan.append('extensie in Edge en Chrome (Windows)')
    if b.get('ios'):
        if st['app']:
            aid = st['app']['id']
        else:
            body = {'@odata.type': '#microsoft.graph.iosStoreApp', 'displayName': APP_NAAM, 'publisher': 'ITG Software Inc',
                    'description': 'Wachtwoordmanager MyGlue (IT Glue). Uitgerold door Justdata beheer.', 'appStoreUrl': IOS_URL,
                    'bundleId': _bundel_id(), 'applicableDeviceType': {'iPad': True, 'iPhoneAndIPod': True},
                    'minimumSupportedOperatingSystem': {'v14_0': True}, 'isFeatured': False}
            aid = cx.g.post(BETA + '/deviceAppManagement/mobileApps', body)['id']
            from .h_intune import wacht_op_publicatie
            wacht_op_publicatie(cx, aid)
        intent = 'required' if b.get('iosVerplicht') else 'available'
        cx.g.post(BETA + f'/deviceAppManagement/mobileApps/{aid}/assign', {'mobileAppAssignments': [{
            '@odata.type': '#microsoft.graph.mobileAppAssignment', 'intent': intent,
            'target': doel_van(str(b.get('iosDoel') or b.get('doel') or 'gebruikers').replace('apparaten', 'gebruikers'), 'app'),
            'settings': {'@odata.type': '#microsoft.graph.iosStoreAppAssignmentSettings', 'uninstallOnDeviceRemoval': False}}]})
        gedaan.append('app op iPhone/iPad (' + ('verplicht' if intent == 'required' else 'in de Bedrijfsportal') + ')')
    if not gedaan:
        raise ApiFout('Kies wat je wilt uitrollen: de extensie, de app of allebei.')
    from .h_mail import afzender
    ik = afzender(c.staat)
    _bewaar(str(b['orgId']), lambda x: x.update(intune={'at': time.time(), 'by': ik, 'what': gedaan, 'doel': b.get('doel')}))
    c.L(f"Wachtwoordmanager {naam}: via Intune uitgerold: {', '.join(gedaan)}.")
    return {'done': gedaan, **_stand(cx)}
