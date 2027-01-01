"""Authenticatiemethoden: beleid per methode (aan/uit, groepen) en selfservice-wachtwoordherstel (SSPR)."""
from __future__ import annotations

import re

from .clients import ApiFout, parallel
from .context import Ctx, api

POL = '/policies/authenticationMethodsPolicy'
NAMEN = {
    'MicrosoftAuthenticator': ('Microsoft Authenticator', 'Pushmelding of code in de Authenticator-app.'),
    'Fido2': ('Passkey / FIDO2-beveiligingssleutel', 'Phishingbestendig inloggen met een sleutel of passkey.'),
    'Sms': ('Sms', 'Code per sms (minder veilig).'),
    'Voice': ('Spraakoproep', 'Code via een telefoontje (minder veilig).'),
    'Email': ('Eenmalige code per e-mail', 'Alleen voor gasten en wachtwoordherstel.'),
    'TemporaryAccessPass': ('Tijdelijke toegangspas (TAP)', 'Tijdelijke code om een nieuwe telefoon of passkey te registreren.'),
    'SoftwareOath': ('Authenticator-app met code (OATH)', 'Codes uit apps van derden, zoals Google Authenticator.'),
    'HardwareOath': ('Hardwaretoken (OATH)', 'Fysieke tokens met codes.'),
    'X509Certificate': ('Certificaat', 'Inloggen met een certificaat (smartcard).'),
    'QRCodePin': ('QR-code met pincode', 'Voor frontline-medewerkers op gedeelde apparaten.'),
}
FOUT_ROL = ('Hiervoor heb je bij deze klant de rol Authentication Policy Administrator (of Global Administrator) nodig. '
            'Controleer de GDAP-relatie.')


def _groepnamen(c: Ctx, ids: set[str]) -> dict[str, str]:
    ids = {i for i in ids if i and i not in ('all_users',)}
    r = parallel({i: (lambda g=i: c.g.get(f'/groups/{g}?$select=displayName')) for i in ids})
    return {i: (v.get('displayName') if isinstance(v, dict) else i) for i, v in r.items()}


@api('auth.methods')
def methoden(c: Ctx, b: dict) -> dict:
    try:
        p = c.g.get(POL)
    except ApiFout as e:
        if e.status in (401, 403):
            raise ApiFout(FOUT_ROL)
        raise
    confs = p.get('authenticationMethodConfigurations') or []
    ids = {t.get('id') for x in confs for t in (x.get('includeTargets') or []) + (x.get('excludeTargets') or [])}
    namen = _groepnamen(c, ids)
    namen['all_users'] = 'Alle gebruikers'

    def doelen(lijst: list[dict]) -> list[dict]:
        return [{'id': t.get('id'), 'name': namen.get(t.get('id'), t.get('id')), 'required': bool(t.get('isRegistrationRequired'))} for t in lijst or []]
    uit = []
    for x in confs:
        n = NAMEN.get(x['id'], (x['id'], ''))
        uit.append({'id': x['id'], 'name': n[0], 'desc': n[1], 'type': x.get('@odata.type', ''), 'state': x.get('state', 'disabled'),
                    'include': doelen(x.get('includeTargets')), 'exclude': doelen(x.get('excludeTargets'))})
    uit.sort(key=lambda m: (m['state'] != 'enabled', m['name']))
    return {'methods': uit, 'migration': p.get('policyMigrationState', ''), 'updated': p.get('lastModifiedDateTime', '')}


@api('auth.method.set')
def methode_zetten(c: Ctx, b: dict) -> dict:
    """Methode aan/uit zetten en bepalen voor welke groepen (include) en uitzonderingen (exclude)."""
    mid = b['id']
    huidig = c.g.get(f'{POL}/authenticationMethodConfigurations/{mid}')
    body: dict = {'@odata.type': huidig.get('@odata.type'), 'state': 'enabled' if b.get('enabled') else 'disabled'}

    def doelen(nieuw: list[dict] | None, oud: list[dict]) -> list[dict] | None:
        if nieuw is None:
            return None
        bestaand = {t.get('id'): t for t in oud or []}
        uit = []
        for t in nieuw:
            basis = {k: v for k, v in (bestaand.get(t['id']) or {}).items() if not k.startswith('@')}
            basis.update({'id': t['id'], 'targetType': 'group'})
            basis.setdefault('isRegistrationRequired', False)
            if huidig.get('@odata.type', '').endswith('microsoftAuthenticatorAuthenticationMethodConfiguration'):
                basis.setdefault('authenticationMode', 'any')
            uit.append(basis)
        return uit
    inc = doelen(b.get('include'), huidig.get('includeTargets'))
    exc = doelen(b.get('exclude'), huidig.get('excludeTargets'))
    if inc is not None and 'includeTargets' in huidig:
        body['includeTargets'] = inc
    if exc is not None and 'excludeTargets' in huidig:
        body['excludeTargets'] = [{'id': t['id'], 'targetType': 'group'} for t in exc]
    try:
        c.g.patch(f'{POL}/authenticationMethodConfigurations/{mid}', body)
    except ApiFout as e:
        if e.status in (401, 403):
            raise ApiFout(FOUT_ROL)
        raise
    c.L(f"{NAMEN.get(mid, (mid,))[0]}: {'ingeschakeld' if b.get('enabled') else 'uitgeschakeld'}.")
    return {}


@api('auth.sspr')
def sspr(c: Ctx, b: dict) -> dict:
    """SSPR. Microsoft biedt (nog) geen API voor de tenantbrede instelling Geen/Geselecteerd/Iedereen; die openen we in het portal.
    Wel via Graph: of beheerders SSPR mogen gebruiken (authorizationPolicy.allowedToUseSSPR)."""
    if 'admins' in b:
        from .h_compliance import authz_zet
        authz_zet(c, {'allowedToUseSSPR': bool(b['admins'])})
        c.L(f"Selfservice-wachtwoordherstel voor beheerders {'aan' if b['admins'] else 'uit'}gezet.")
    p = c.g.get('/policies/authorizationPolicy?$select=allowedToUseSSPR,allowEmailVerifiedUsersToJoinOrganization')
    tid = c.t.id
    return {'admins': bool(p.get('allowedToUseSSPR')),
            'portal': f'https://portal.azure.com/#@{tid}/view/Microsoft_AAD_IAM/PasswordResetMenuBlade/~/Properties',
            'registratie': f'https://portal.azure.com/#@{tid}/view/Microsoft_AAD_IAM/PasswordResetMenuBlade/~/AuthenticationMethods'}


def _merksite(host: str) -> bool:
    """Driver- en supportsites van printermerken (h_printbeheer.MERKEN): ricoh.com, support.hp.com, canon.nl ..."""
    from urllib.parse import urlparse
    from .h_printbeheer import MERKEN
    for _merk, adres in MERKEN.values():
        basis = '.'.join((urlparse(adres).hostname or '').split('.')[-2:])
        if basis and (host == basis or host.endswith('.' + basis)):
            return True
    return False


def _portaal_host(c: Ctx, host: str) -> bool:
    """Het portaaladres van Kaseya SIEM / SaaS Alerts dat de app-beheerder zelf instelde: precies die host, geen subdomeinen."""
    from urllib.parse import urlparse
    try:
        from .h_backup import _zet_auth
        from .h_siem import _koppeling
        _zet_auth(c)
        return bool(host) and any((urlparse(str(sl.get('portal') or '')).hostname or '').lower() == host for sl in _koppeling().values())
    except Exception:  # noqa: BLE001 - instellingen niet te lezen: dan alleen de vaste lijst
        return False


def url_toegestaan(c: Ctx, url: str) -> bool:
    """Mag de app deze link openen? Alleen https, en de host staat exact in de lijst of is een echt subdomein van een bekende dienst."""
    from urllib.parse import urlparse
    try:
        u = urlparse(url)
        host = (u.hostname or '').lower()
    except ValueError:
        return False
    if u.scheme != 'https' or not host or '@' in u.netloc or '\\' in u.netloc:   # '@' en '\\' laten een ander adres zien dan er opent
        return False
    toegestaan = {'portal.azure.com', 'entra.microsoft.com', 'admin.microsoft.com', 'security.microsoft.com', 'admin.exchange.microsoft.com',
                  'partner.microsoft.com', 'intune.microsoft.com', 'endpoint.microsoft.com', 'purview.microsoft.com',
                  'compliance.microsoft.com', 'learn.microsoft.com', 'unifi.ui.com', 'kubus.justdata.nl',
                  'identity.apple.com', 'business.apple.com', 'postnl.nl', 'gls-group.com', 'dpdgroup.com', 'www.dpdgroup.com'}
    # Toestemmingslink van Microsoft voor een app bij de klant (migraties, mappen): alleen die ene pagina, niet heel de aanmeldsite
    if host == 'login.microsoftonline.com':
        return bool(re.fullmatch(r'/[0-9a-zA-Z.-]+(/v2\.0)?/adminconsent', u.path))
    # Servicedesk: tickets in Autotask en kennisdocumenten in IT Glue
    return (host in toegestaan or host.endswith(('.sharepoint.com', '.autotask.net', '.itglue.com', '.centrastage.net', '.datto.com', '.infocyte.com', '.dattobackup.com', '.backup.net', '.inkyphishfence.com', '.backupify.com', '.signifyapp.com', '.kaseyasiem.com', '.saasalerts.com', '.postnl.nl', '.dhl.com', '.dhl.nl', '.dhl.de', '.dpd.nl', '.dpd.com', '.ups.com', '.gls-info.nl', '.gls-group.eu', '.gls-group.com', '.fedex.com', '.trunkrs.nl', '.budbee.com', '.dhlparcel.nl', '.dhlecommerce.nl', '.sendcloud.sc', '.sendcloud.com', '.myparcel.me', '.myparcel.nl'))
            or _merksite(host) or _portaal_host(c, host))


@api('open.url')
def open_url(c: Ctx, b: dict) -> dict:
    """Een beheerpagina openen in de standaardbrowser (alleen bekende diensten, zie url_toegestaan)."""
    import webbrowser
    url = str(b.get('url') or '')
    if not url_toegestaan(c, url):
        raise ApiFout('Deze link mag de app niet openen.')
    if webbrowser.open(url) is False:
        raise ApiFout('De browser kon niet worden geopend. Open de pagina zelf in je browser.')
    return {}
