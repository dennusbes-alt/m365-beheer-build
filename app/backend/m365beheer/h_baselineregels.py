"""Catalogus van baseline-regels (v2.162, Beveiliging > Baselines): elke regel is één instelling in Microsoft 365 die de app kan meten en
(meestal) goed kan zetten, met de licentie die ervoor nodig is.

Een regel: sleutel, product, titel, wat er verandert (wat), wat medewerkers merken (merkt), licentie-eisen (lic), meet(f) en zet(c, keus).
- meet(f) -> (status, tekst): status 'ok' | 'afwijking' | 'rapport' (voorwaardelijke toegang die nog alleen rapporteert) | 'onbekend'.
  `f` zijn de feiten van één klant (`feiten`), alleen opgehaald wat de gekozen regels nodig hebben (`nodig`).
- zet(c, keus) -> tekst (wat er gebeurde). None = handmatig (de app meet, maar zet niet: bijvoorbeeld DNS of een noodaccount).
- lic: lijst van eisen; ontbreekt er een, dan is de regel 'niet in licentie' en telt hij niet mee in de score.
    p1 = Entra ID P1, geen_p1 = juist zonder P1 (Security Defaults), intune, mdo = Defender for Office 365 P1, exo = Exchange Online,
    spo = SharePoint Online.
Hergebruikt wat de app al had: h_readiness (FIXES en controles), h_compliance (Secure Score-oplossingen), h_m365standaard (voorwaardelijke
toegang 'Justdata - ...' met behoud van eigen uitzonderingen), h_klantstandaard (Standaardinrichting van Intune).
NIET getest met een echte klant: de nieuwe regels (Safe Links/Attachments, imitatie, uitgaande limieten, SMTP AUTH, gastinstellingen,
SharePoint-verloop, sms/spraak, extra voorwaardelijke toegang, Windows-naleving).
"""
from __future__ import annotations

import logging
import re
import time

from . import h_compliance as HC
from . import h_m365standaard as M
from . import h_readiness as R
from .clients import ApiFout, parallel

log = logging.getLogger('m365beheer')
BETA = 'https://graph.microsoft.com/beta'
VOOR = 'Justdata - '
GA_ROL = '62e90394-69f5-4237-9190-012177145e10'
GAST_BEPERKT = '2af84b1e-32c8-42b7-82bc-daa82404023b'    # 'Toegang van gastgebruikers is beperkt tot eigen objecten' (strengste)
GAST_LIMIET = '10dae51f-b6af-4016-8d66-8c2a99b929b3'     # standaard: beperkte toegang
EIGEN_SL = VOOR + 'Safe Links'
EIGEN_SA = VOOR + 'Safe Attachments'
PHISH_STD = HC._PHISH   # 'Office365 AntiPhish Default'

PRODUCTEN = ['Entra ID', 'Exchange en Defender', 'SharePoint en OneDrive', 'Intune']
LIC_NL = {'p1': 'Entra ID P1 (o.a. Business Premium)', 'geen_p1': 'alleen zonder Entra ID P1', 'intune': 'Intune (o.a. Business Premium)',
          'mdo': 'Defender for Office 365 (o.a. Business Premium)', 'exo': 'Exchange Online', 'spo': 'SharePoint Online'}


# =====================================================================================================
# Licenties: wat kan deze klant (uit de servicePlans van de abonnementen)
# =====================================================================================================
def kan(skus: list | None) -> dict:
    """{p1, intune, mdo, exo, spo, geen_p1, product}: wat de abonnementen van de klant mogelijk maken. product = de 'hoogste' bundel."""
    from .h_wubeheer import heeft_intune
    aan = [s for s in skus or [] if s.get('capabilityStatus') in ('Enabled', 'Warning')]
    plannen = {str(p.get('servicePlanName') or '').upper() for s in aan for p in s.get('servicePlans') or []
               if str(p.get('provisioningStatus') or 'Success') != 'Disabled'}
    delen = {str(s.get('skuPartNumber') or '').upper() for s in aan}
    p1 = bool(plannen & {'AAD_PREMIUM', 'AAD_PREMIUM_P2'})
    r = {'p1': p1, 'geen_p1': not p1, 'intune': heeft_intune(aan), 'mdo': bool(plannen & {'ATP_ENTERPRISE', 'THREAT_INTELLIGENCE'}),
         'exo': any(p.startswith('EXCHANGE_S_') and p != 'EXCHANGE_S_FOUNDATION' for p in plannen),
         'spo': any(p.startswith('SHAREPOINT') and 'WAC' not in p for p in plannen)}
    if delen & {'SPB', 'SMB_BUSINESS_PREMIUM', 'MICROSOFT_365_BUSINESS_PREMIUM'} or any('BUSINESS_PREMIUM' in d and not d.startswith('O365') for d in delen):
        r['product'] = 'Business Premium'
    elif any(re.search(r'SPE_E[35]|MICROSOFT_365_E[35]', d) for d in delen):
        r['product'] = 'Microsoft 365 E3/E5'
    elif delen & {'O365_BUSINESS_PREMIUM', 'MICROSOFT_365_BUSINESS_STANDARD'} or any('BUSINESS_STANDARD' in d for d in delen):
        r['product'] = 'Business Standard'
    elif delen & {'O365_BUSINESS_ESSENTIALS', 'MICROSOFT_365_BUSINESS_BASIC'} or any('BUSINESS_BASIC' in d for d in delen):
        r['product'] = 'Business Basic'
    elif delen:
        r['product'] = 'Overig'
    else:
        r['product'] = 'Geen licenties'
    return r


# =====================================================================================================
# Feiten ophalen (alleen wat nodig is; elk deel mag mislukken)
# =====================================================================================================
def _exo(c, mdo: bool = True) -> dict:
    if not c.exo_ok:
        raise ApiFout('Exchange niet verbonden')
    x = c.x
    taken = {
        'audit': lambda: x.een('Get-AdminAuditLogConfig') or {},
        'org': lambda: x.een('Get-OrganizationConfig') or {},
        'ext': lambda: x.run('Get-ExternalInOutlook'),
        'out': lambda: x.een('Get-HostedOutboundSpamFilterPolicy', Identity='Default') or {},
        'mal': lambda: x.een('Get-MalwareFilterPolicy', Identity='Default') or {},
        'cf': lambda: x.een('Get-HostedContentFilterPolicy', Identity='Default') or {},
        'ap': lambda: x.run('Get-AntiPhishPolicy'),
        'owa': lambda: x.een('Get-OwaMailboxPolicy', Identity='OwaMailboxPolicy-Default') or {},
        'tc': lambda: x.een('Get-TransportConfig') or {},
        'dkim': lambda: x.run('Get-DkimSigningConfig'),
        'dom': lambda: x.run('Get-AcceptedDomain'),
    }
    if mdo:   # Defender for Office: alleen vragen als de klant het heeft (anders bestaan de opdrachten niet)
        taken.update({'sl': lambda: x.run('Get-SafeLinksPolicy'), 'slr': lambda: x.run('Get-SafeLinksRule'), 'sa': lambda: x.run('Get-SafeAttachmentPolicy'),
                      'sar': lambda: x.run('Get-SafeAttachmentRule'), 'atp': lambda: x.een('Get-AtpPolicyForO365') or {}})
    r = parallel(taken)
    return {k: (None if isinstance(v, Exception) else v) for k, v in r.items()}


def _sp_tenant(c) -> dict:
    from .h_sharepoint import tenant_lees
    return tenant_lees(c)


def _ga(c) -> list[dict]:
    return c.g.all(f"/directoryRoles(roleTemplateId='{GA_ROL}')/members?$select=id,displayName,userPrincipalName")


def _cpol(c) -> list[dict]:
    return c.g.all(BETA + '/deviceManagement/deviceCompliancePolicies?$expand=assignments')


def _ep(c) -> list[dict]:
    """Beleid uit de instellingencatalogus; van ASR-beleid dat niet van de app is ook de instellingen (om te zien of het streng genoeg is)."""
    pad = BETA + '/deviceManagement/configurationPolicies'
    lijst = c.g.all(pad + '?$expand=assignments&$top=100')
    ander = [p for p in lijst if p.get('name') != ASR_NAAM and _sjabloon(p) == SJ_ASR.lower() and p.get('assignments')]
    if ander:
        r = parallel({p['id']: (lambda i=p['id']: c.g.all(f"{pad}('{i}')/settings?$top=1000")) for p in ander})
        for p in ander:
            p['settings'] = r[p['id']] if isinstance(r[p['id']], list) else None
    return lijst


def _std(c) -> dict:
    from . import h_klantstandaard as KS
    return KS._stand(c)


def _dns(c) -> dict:
    eigen = [d['id'] for d in c.t.domeinen if not d['id'].lower().endswith('.onmicrosoft.com')]
    return R._mail_dns(eigen)


BRONNEN = {   # fn(c, k): k = wat de licenties van de klant mogelijk maken
    'ca': lambda c, k: M._ca_beleid(c),
    'sd': lambda c, k: M._security_defaults(c),
    'authz': lambda c, k: c.g.get('/policies/authorizationPolicy'),
    'authm': lambda c, k: c.g.get('/policies/authenticationMethodsPolicy'),
    'users': lambda c, k: M._gebruikers(c),
    'ga': lambda c, k: _ga(c),
    'dom': lambda c, k: c.g.all('/domains?$select=id,isVerified,isRoot,authenticationType,passwordValidityPeriodInDays'),
    'groups': lambda c, k: c.g.all("/groups?$filter=groupTypes/any(x:x eq 'Unified')&$select=id,displayName,visibility&$top=999"),
    'exo': lambda c, k: _exo(c, bool(k.get('mdo'))),
    'sp': lambda c, k: _sp_tenant(c),
    'mail': lambda c, k: _dns(c),
    'cpol': lambda c, k: _cpol(c) if k.get('intune') else [],
    'ep': lambda c, k: _ep(c) if k.get('intune') else [],
    'std': lambda c, k: _std(c) if k.get('intune') else {'parts': []},
}


def feiten(c, nodig: set) -> dict:
    """Eerst de licenties (wat kan de klant), dan alleen de bronnen die de regels nodig hebben, tegelijk. Mislukt een bron, dan is die None
    en staat de fout in f['_fout']."""
    from .clients import Draden
    try:
        skus = c.g.all('/subscribedSkus')
    except ApiFout as e:
        raise ApiFout(f'De licenties van de klant konden niet worden gelezen: {e}') from e
    k = kan(skus)

    def veilig(b):
        try:
            return BRONNEN[b](c, k)
        except Exception as e:  # noqa: BLE001 - één bron mag de rest niet tegenhouden
            return e
    lijst = sorted(set(nodig) & set(BRONNEN))
    r = {}
    if lijst:
        with Draden(max_workers=min(8, len(lijst))) as ex:   # eigen threads: de bronnen gebruiken zelf ook parallel() (maximaal 2 niveaus diep)
            r = dict(zip(lijst, ex.map(veilig, lijst)))
    f = {b: (None if isinstance(v, Exception) else v) for b, v in r.items()}
    f['_fout'] = {b: str(v)[:200] for b, v in r.items() if isinstance(v, Exception)}
    f['skus'], f['kan'] = skus, k
    return f


# =====================================================================================================
# Hulpjes voor meten
# =====================================================================================================
def _ok(goed: bool, ja: str, nee: str) -> tuple[str, str]:
    return ('ok', ja) if goed else ('afwijking', nee)


def _exof(f: dict, k: str):
    e = f.get('exo')
    return None if e is None else e.get(k)


def _geen_exo(f: dict) -> tuple[str, str]:
    return 'onbekend', 'Exchange Online kon niet worden gelezen.' + (f" ({f['_fout']['exo']})" if (f.get('_fout') or {}).get('exo') else '')


def _uit_readiness(fn):
    """Een controle uit h_readiness (ok/warn/err/unknown) als baseline-meting."""
    def meet(f: dict):
        r = fn({'exo': f.get('exo') or {}, 'sp': f.get('sp'), 'mail': f.get('mail'), 'groups': f.get('groups')})
        s = {'ok': 'ok', 'warn': 'afwijking', 'err': 'afwijking'}.get(r[0], 'onbekend')
        return s, r[1]
    return meet


def _cf(veld: str, goed, ja: str, nee: str):
    """Instelling van het standaard spambeleid ('Default')."""
    def meet(f: dict):
        cf = _exof(f, 'cf')
        if cf is None:
            return _geen_exo(f)
        return _ok(goed(cf.get(veld)), ja, nee)
    return meet


def _ap_std(f: dict) -> dict | None:
    lijst = _exof(f, 'ap')
    if lijst is None:
        return None
    return next((p for p in lijst if p.get('IsDefault') or p.get('Name') == PHISH_STD or p.get('Identity') == PHISH_STD), {})


def _authz(f: dict) -> dict | None:
    return f.get('authz')


def _dur(f: dict) -> dict:
    return (_authz(f) or {}).get('defaultUserRolePermissions') or {}


def _methode(f: dict, mid: str) -> dict | None:
    p = f.get('authm')
    if p is None:
        return None
    return next((x for x in p.get('authenticationMethodConfigurations') or [] if str(x.get('id') or '').lower() == mid.lower()), {})


def _sp(f: dict, veld: str):
    s = f.get('sp')
    return None if s is None else s.get(veld)


def _int(v, standaard: int = 0) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return standaard


def _eigen_domeinen(c) -> list[str]:
    return [str(d.get('DomainName') or d.get('Name')) for d in c.x.run('Get-AcceptedDomain')]


# =====================================================================================================
# Voorwaardelijke toegang ('Justdata - ...'), met de bestaande opzet van h_m365standaard
# =====================================================================================================
CA_EXTRA = {
    'ca_apparaat': (VOOR + 'Beheerd apparaat op Windows en macOS', 'Op Windows- en Mac-computers alleen toegang vanaf een apparaat dat in Intune voldoet (of hybride lid is van het domein).'),
    'ca_beheersessie': (VOOR + 'Beheerders vaker aanmelden', 'Beheerders melden zich elke 4 uur opnieuw aan en de browser onthoudt de aanmelding niet.'),
}
CA_NAAM = {k: v[0] for k, v in {**M.CA_BELEID, **CA_EXTRA}.items()}


def ca_model(sleutel: str, mode: str, uitsluiten: list[str]) -> dict:
    if sleutel in M.CA_BELEID:
        return M.model(sleutel, mode, uitsluiten)
    m = M.model('ca_mfa', mode, uitsluiten)
    m['name'] = CA_EXTRA[sleutel][0]
    if sleutel == 'ca_apparaat':
        m['users']['excludeGuests'] = True   # gasten hebben geen apparaat van de klant
        m['platforms'] = {'include': ['windows', 'macOS'], 'exclude': []}
        m['grant'] = {'block': False, 'controls': ['compliantDevice', 'domainJoinedDevice'], 'operator': 'OR', 'strength': ''}
    elif sleutel == 'ca_beheersessie':
        m['users'].update({'include': 'select', 'includeRoles': list(M.ROLLEN_BEHEER)})
        m['grant'] = {'block': False, 'controls': [], 'operator': 'OR', 'strength': ''}
        m['session'] = {'frequency': 4, 'frequencyType': 'hours', 'everyTime': False, 'persistentBrowser': 'never', 'appEnforced': False}
    return m


def ca_zet(c, sleutel: str, mode: str, uitsluiten: list[str]) -> str:
    """Zoals h_m365standaard._ca_zet: bijwerken als het al bestaat (eigen uitzonderingen blijven), nooit terug van Aan naar Alleen rapporteren."""
    from . import h_ca as CA
    beleid = M._ca_beleid(c)
    if beleid is None:
        raise ApiFout('Voorwaardelijke toegang is bij deze klant niet beschikbaar (Entra ID P1 nodig, bijvoorbeeld in Business Premium).')
    naam = CA_NAAM[sleutel]
    bestaand = next((p for p in beleid if p.get('displayName') == naam), None)
    m = ca_model(sleutel, mode, uitsluiten)
    if bestaand:
        if bestaand.get('state') == 'enabled':
            m['state'] = 'enabled'
        oud = CA._model(bestaand)
        M._behoud(m, oud)
        if sleutel == 'ca_beheersessie':
            m['session'] = ca_model(sleutel, mode, [])['session']   # de sessie-instelling IS deze regel
        body = CA._naar_graph(m, bestaand)
        M._ca_post(c, bestaand['id'], body)
        return f"{naam}: bijgewerkt ({CA.STATUS.get(body['state'], body['state'])})."
    body = CA._naar_graph(m)
    M._ca_post(c, None, body)
    return f"{naam}: aangemaakt ({CA.STATUS.get(body['state'], body['state'])})."


def _alle(lst) -> bool:
    return [str(x).lower() for x in lst or []] == ['all']


def _gelijk(sleutel: str, p: dict) -> bool:
    """Regelt een ander (eigen) beleid van de klant hetzelfde? Dan telt de regel als in orde."""
    cnd = p.get('conditions') or {}
    u, a = cnd.get('users') or {}, cnd.get('applications') or {}
    gc = p.get('grantControls') or {}
    ctrl = [str(x) for x in gc.get('builtInControls') or []]
    mfa = 'mfa' in ctrl or bool(gc.get('authenticationStrength'))
    if sleutel == 'ca_mfa':
        return _alle(u.get('includeUsers')) and _alle(a.get('includeApplications')) and mfa and not cnd.get('platforms') and not cnd.get('locations')
    if sleutel == 'ca_admin':
        return (_alle(u.get('includeUsers')) or set(M.ROLLEN_BEHEER) <= set(u.get('includeRoles') or [])) and _alle(a.get('includeApplications')) and mfa
    if sleutel == 'ca_legacy':
        return _alle(u.get('includeUsers')) and 'block' in ctrl and {'exchangeActiveSync', 'other'} <= set(cnd.get('clientAppTypes') or [])
    if sleutel == 'ca_apparaat':
        return _alle(u.get('includeUsers')) and bool({'compliantDevice', 'domainJoinedDevice'} & set(ctrl))
    return False


def _ca_meet(sleutel: str):
    def meet(f: dict):
        beleid = f.get('ca')
        if beleid is None:
            return 'onbekend', 'Voorwaardelijke toegang kon niet worden gelezen.'
        naam = CA_NAAM[sleutel]
        eigen = next((p for p in beleid if p.get('displayName') == naam), None)
        if eigen and eigen.get('state') == 'enabled':
            return 'ok', f'{naam} staat aan.'
        ander = next((p for p in beleid if p is not eigen and p.get('state') == 'enabled' and _gelijk(sleutel, p)), None)
        if ander:
            return 'ok', f"Geregeld door ander beleid: {ander.get('displayName')}."
        if eigen and eigen.get('state') == 'enabledForReportingButNotEnforced':
            return 'rapport', f'{naam} kijkt nog alleen mee (alleen rapporteren). Controleer de aanmeldingen en zet het aan.'
        if eigen:
            return 'afwijking', f'{naam} staat uit.'
        return 'afwijking', f'{naam} ontbreekt.'
    return meet


def _ca_meet_sd(sleutel: str):
    """Zoals _ca_meet, met de opmerking dat Security Defaults dit nu al regelt (bij het aanzetten van het beleid gaat dat uit)."""
    meet = _ca_meet(sleutel)

    def m(f: dict):
        s, t = meet(f)
        return s, t + (' Security Defaults staat nu aan en regelt dit intussen.' if s != 'ok' and f.get('sd') else '')
    return m


def _ca_regel(sleutel: str):
    return lambda c, k: ca_zet(c, sleutel, k['mode'], k['exclude'])


def _sd_meet(f: dict):
    sd = f.get('sd')
    if sd is None:
        return 'onbekend', 'Security Defaults kon niet worden gelezen.'
    if sd:
        return 'ok', 'Security Defaults staat aan: iedereen met MFA, oude aanmeldmethoden geblokkeerd.'
    if f.get('ca'):
        return 'afwijking', 'Security Defaults staat uit, maar er is wel beleid voor voorwaardelijke toegang. Controleer of dat MFA voor iedereen regelt.'
    return 'afwijking', 'Security Defaults staat uit en er is geen ander MFA-beleid: aanmelden kan zonder MFA.'


def _sd_zet(c, k) -> str:
    t = M._security_defaults_aan(c)
    if t.startswith('Security Defaults niet'):   # er is al eigen beleid: niets veranderd, dus niet als gelukt melden
        raise ApiFout('Niet aangezet: er bestaat al beleid voor voorwaardelijke toegang en dat kan niet samen met Security Defaults. Controleer of dat beleid MFA voor iedereen '
                      'regelt en accepteer dan de afwijking, of verwijder het beleid eerst.')
    return t


# =====================================================================================================
# Entra ID-instellingen
# =====================================================================================================
def _consent(f):
    if _authz(f) is None:
        return 'onbekend', 'Het autorisatiebeleid kon niet worden gelezen.'
    zelf = any(str(x).startswith('ManagePermissionGrantsForSelf.') for x in _dur(f).get('permissionGrantPoliciesAssigned') or [])
    return _ok(not zelf, 'Alleen beheerders geven toestemming aan apps.', 'Gebruikers kunnen zelf apps van buiten toegang geven tot hun gegevens.')


def _dur_vlag(veld: str, ja: str, nee: str):
    def meet(f):
        if _authz(f) is None:
            return 'onbekend', 'Het autorisatiebeleid kon niet worden gelezen.'
        return _ok(_dur(f).get(veld) is False, ja, nee)
    return meet


def _dur_zet(veld: str):
    def zet(c, k):
        HC.authz_zet(c, {'defaultUserRolePermissions': {veld: False}})
        return 'Aangepast in het autorisatiebeleid van Entra ID.'
    return zet


def _uitnodigen(f):
    a = _authz(f)
    if a is None:
        return 'onbekend', 'Het autorisatiebeleid kon niet worden gelezen.'
    v = a.get('allowInvitesFrom')
    return _ok(v != 'everyone', {'adminsGuestInvitersAndAllMembers': 'Leden (geen gasten) mogen gasten uitnodigen.', 'adminsAndGuestInviters': 'Alleen beheerders en Gastuitnodigers.',
                                 'none': 'Niemand mag gasten uitnodigen.'}.get(v, str(v)), 'Iedereen, ook gasten zelf, mag nieuwe gasten uitnodigen.')


def _gastrol(f):
    a = _authz(f)
    if a is None:
        return 'onbekend', 'Het autorisatiebeleid kon niet worden gelezen.'
    v = str(a.get('guestUserRoleId') or '').lower()
    return _ok(v == GAST_BEPERKT, 'Gasten zien alleen hun eigen gegevens in de directory.',
               'Gasten kunnen de lijst met medewerkers en groepen van de organisatie bekijken.' if v != GAST_LIMIET else
               'Gasten hebben de standaard (beperkte) toegang en zien nog groepslidmaatschappen.')


def _pw(f):
    d = f.get('dom')
    if d is None:
        return 'onbekend', 'Domeinen konden niet worden gelezen.'
    nog = [str(x.get('id')) for x in HC.verloop_domeinen(d) if _int(x.get('passwordValidityPeriodInDays')) < 2147483647]
    return _ok(not nog, 'Wachtwoorden verlopen niet (advies van Microsoft en NIST, samen met MFA).',
               f"Wachtwoorden verlopen nog periodiek bij {', '.join(nog[:5])}; dat leidt tot zwakkere wachtwoorden.")


def _authenticator(f):
    m = _methode(f, 'MicrosoftAuthenticator')
    if m is None:
        return 'onbekend', 'Het beleid voor verificatiemethoden kon niet worden gelezen.'
    return _ok(m.get('state') == 'enabled', 'Microsoft Authenticator staat aan als aanmeldmethode.', 'Microsoft Authenticator staat uit als aanmeldmethode.')


def _authenticator_zet(c, k):
    c.g.patch('/policies/authenticationMethodsPolicy/authenticationMethodConfigurations/MicrosoftAuthenticator',
              {'@odata.type': '#microsoft.graph.microsoftAuthenticatorAuthenticationMethodConfiguration', 'state': 'enabled'})
    return 'Microsoft Authenticator staat aan.'


def _sms(f):
    s, v = _methode(f, 'Sms'), _methode(f, 'Voice')
    if s is None:
        return 'onbekend', 'Het beleid voor verificatiemethoden kon niet worden gelezen.'
    aan = [n for n, x in (('sms', s), ('spraakoproep', v)) if (x or {}).get('state') == 'enabled']
    oud = (f.get('authm') or {}).get('policyMigrationState') not in (None, '', 'migrationComplete')
    if aan:
        return 'afwijking', f"Aanmelden met {' en '.join(aan)} kan nog; die zijn te onderscheppen."
    return 'ok', 'Sms en spraakoproep staan uit als aanmeldmethode.' + (' Let op: de oude MFA-instellingen (per gebruiker) gelden nog naast dit beleid.' if oud else '')


def _sms_zet(c, k):
    for mid, typ in (('Sms', 'smsAuthenticationMethodConfiguration'), ('Voice', 'voiceAuthenticationMethodConfiguration')):
        try:
            c.g.patch(f'/policies/authenticationMethodsPolicy/authenticationMethodConfigurations/{mid}', {'@odata.type': '#microsoft.graph.' + typ, 'state': 'disabled'})
        except ApiFout as e:
            if e.status != 404:
                raise
    return 'Sms en spraakoproep staan uit als aanmeldmethode.'


def _nood(f):
    u = f.get('users')
    if u is None:
        return 'onbekend', 'Gebruikers konden niet worden gelezen.'
    n = M._noodaccounts(u)
    return _ok(bool(n), f"Noodaccount: {', '.join(x['upn'] for x in n)}.", 'Geen noodaccount gevonden (naam met nood of breakglass). Zonder noodaccount kun je jezelf buitensluiten.')


def _ga_tel(f):
    g = f.get('ga')
    if g is None:
        return 'onbekend', 'De rol Global Administrator kon niet worden gelezen.'
    n = len(g)
    return _ok(2 <= n <= 4, f'{n} Global Administrators.', f'{n} Global Administrator(s); advies is 2 tot 4' + (' (minstens één reserve).' if n < 2 else ' (elk extra account is een extra risico).'))


# =====================================================================================================
# Exchange Online en Defender for Office 365
# =====================================================================================================
def _veld(bron: str, veld: str, goed, ja: str, nee: str):
    def meet(f):
        x = _exof(f, bron)
        if x is None:
            return _geen_exo(f)
        return _ok(goed(x.get(veld)), ja, nee)
    return meet


def _uitgaand(f):
    o = _exof(f, 'out')
    if o is None:
        return _geen_exo(f)
    ext, dag = _int(o.get('RecipientLimitExternalPerHour')), _int(o.get('RecipientLimitPerDay'))
    goed = 0 < ext <= 500 and 0 < dag <= 1000 and str(o.get('ActionWhenThresholdReached') or '') == 'BlockUser'
    return _ok(goed, 'Wie ineens heel veel mail verstuurt (bijv. een overgenomen account), wordt automatisch geblokkeerd.',
               'Geen eigen limiet voor uitgaande mail: een overgenomen account kan duizenden spamberichten versturen voordat Microsoft ingrijpt.')


def _uitgaand_zet(c, k):
    c.x.run('Set-HostedOutboundSpamFilterPolicy', Identity='Default', RecipientLimitExternalPerHour=500, RecipientLimitInternalPerHour=1000,
            RecipientLimitPerDay=1000, ActionWhenThresholdReached='BlockUser')
    return 'Uitgaande limieten: 500 externe ontvangers per uur, 1000 per dag; daarboven wordt de afzender geblokkeerd.'


def _phish_std_meet(veld: str, goed, ja: str, nee: str):
    def meet(f):
        p = _ap_std(f)
        if p is None:
            return _geen_exo(f)
        return _ok(goed(p.get(veld)), ja, nee)
    return meet


def _imitatie(f):
    p = _ap_std(f)
    if p is None:
        return _geen_exo(f)
    goed = p.get('EnableOrganizationDomainsProtection') and p.get('EnableMailboxIntelligenceProtection') and p.get('HonorDmarcPolicy') is not False
    return _ok(bool(goed), 'Mail die zich voordoet als een eigen domein of een bekende relatie wordt herkend en tegengehouden.',
               'Imitatiebescherming staat uit: een nagemaakt domein (bijv. met een 1 in plaats van een l) wordt niet herkend.')


def _imitatie_zet(c, k):
    c.x.run('Set-AntiPhishPolicy', Identity=PHISH_STD, EnableOrganizationDomainsProtection=True, TargetedDomainProtectionAction='Quarantine',
            EnableMailboxIntelligenceProtection=True, MailboxIntelligenceProtectionAction='MoveToJmf', EnableSimilarUsersSafetyTips=True,
            EnableSimilarDomainsSafetyTips=True, EnableUnusualCharactersSafetyTips=True, HonorDmarcPolicy=True)
    return 'Imitatiebescherming aan in het standaard antiphishingbeleid (eigen domeinen, postvakintelligentie, veiligheidstips).'


def _regel_aan(regels: list | None, polis: list | None, veld_pol: str, is_goed) -> tuple[bool, str]:
    """Is er een ingeschakelde regel waarvan het beleid goed staat? (Safe Links / Safe Attachments)"""
    goed = {str(p.get('Name') or p.get('Identity')) for p in polis or [] if is_goed(p)}
    for r in regels or []:
        if str(r.get('State') or 'Enabled') == 'Enabled' and str(r.get(veld_pol) or '') in goed:
            return True, str(r.get(veld_pol))
    return False, ''


def _safelinks(f):
    e = f.get('exo')
    if e is None:
        return _geen_exo(f)
    if e.get('sl') is None:
        return 'onbekend', 'Safe Links kon niet worden gelezen.'
    ja, naam = _regel_aan(e.get('slr'), e.get('sl'), 'SafeLinksPolicy', lambda p: p.get('EnableSafeLinksForEmail') and not p.get('AllowClickThrough'))
    return _ok(ja, f'Links in mail, Teams en Office worden bij het klikken gecontroleerd ({naam}).',
               'Geen eigen Safe Links-beleid: alleen de basisbescherming van Microsoft (doorklikken naar een gevaarlijke site blijft mogelijk).')


def _straks(fn, keer: int = 5):
    """Een net gemaakt beleid is bij Exchange soms pas na enkele seconden bekend bij de volgende opdracht."""
    for i in range(keer):
        try:
            return fn()
        except ApiFout as e:
            if i == keer - 1 or not re.search(r"couldn.?t be found|could not be found|not found|doesn.?t exist|does not exist|niet gevonden|bestaat niet", str(e), re.I):
                raise
            time.sleep(3 + 3 * i)


def _domeinen_regel(c) -> list[str]:
    return [d for d in _eigen_domeinen(c) if d]


def _safelinks_zet(c, k):
    x = c.x
    instel = dict(EnableSafeLinksForEmail=True, EnableSafeLinksForTeams=True, EnableSafeLinksForOffice=True, TrackClicks=True, AllowClickThrough=False,
                  ScanUrls=True, EnableForInternalSenders=True, DeliverMessageAfterScan=True, DisableUrlRewrite=False)
    if any(str(p.get('Name')) == EIGEN_SL for p in x.run('Get-SafeLinksPolicy')):
        x.run('Set-SafeLinksPolicy', Identity=EIGEN_SL, **instel)
    else:
        x.run('New-SafeLinksPolicy', Name=EIGEN_SL, **instel)
    dom = _domeinen_regel(c)
    regel = next((r for r in x.run('Get-SafeLinksRule') if str(r.get('Name')) == EIGEN_SL), None)
    if regel:
        x.run('Set-SafeLinksRule', Identity=EIGEN_SL, RecipientDomainIs=dom)
        if str(regel.get('State') or '') != 'Enabled':
            x.run('Enable-SafeLinksRule', Identity=EIGEN_SL)
    else:
        _straks(lambda: x.run('New-SafeLinksRule', Name=EIGEN_SL, SafeLinksPolicy=EIGEN_SL, RecipientDomainIs=dom, Priority=0))
    return f"Safe Links ingesteld voor {len(dom)} domein(en): links worden gecontroleerd bij het klikken, ook in Teams en Office."


def _safeattach(f):
    e = f.get('exo')
    if e is None:
        return _geen_exo(f)
    if e.get('sa') is None:
        return 'onbekend', 'Safe Attachments kon niet worden gelezen.'
    ja, naam = _regel_aan(e.get('sar'), e.get('sa'), 'SafeAttachmentPolicy', lambda p: p.get('Enable') and str(p.get('Action') or '') in ('Block', 'DynamicDelivery'))
    return _ok(ja, f'Bijlagen worden in een afgeschermde omgeving geopend voordat ze aankomen ({naam}).',
               'Geen eigen Safe Attachments-beleid: alleen de basisbescherming van Microsoft.')


def _safeattach_zet(c, k):
    x = c.x
    instel = dict(Enable=True, Action='Block', Redirect=False)
    if any(str(p.get('Name')) == EIGEN_SA for p in x.run('Get-SafeAttachmentPolicy')):
        x.run('Set-SafeAttachmentPolicy', Identity=EIGEN_SA, **instel)
    else:
        x.run('New-SafeAttachmentPolicy', Name=EIGEN_SA, **instel)
    dom = _domeinen_regel(c)
    regel = next((r for r in x.run('Get-SafeAttachmentRule') if str(r.get('Name')) == EIGEN_SA), None)
    if regel:
        x.run('Set-SafeAttachmentRule', Identity=EIGEN_SA, RecipientDomainIs=dom)
        if str(regel.get('State') or '') != 'Enabled':
            x.run('Enable-SafeAttachmentRule', Identity=EIGEN_SA)
    else:
        _straks(lambda: x.run('New-SafeAttachmentRule', Name=EIGEN_SA, SafeAttachmentPolicy=EIGEN_SA, RecipientDomainIs=dom, Priority=0))
    return f'Safe Attachments ingesteld voor {len(dom)} domein(en): gevaarlijke bijlagen worden tegengehouden.'


def _atp_spo(f):
    e = f.get('exo')
    if e is None:
        return _geen_exo(f)
    a = e.get('atp')
    if a is None:
        return 'onbekend', 'De instelling kon niet worden gelezen.'
    return _ok(bool(a.get('EnableATPForSPOTeamsODB')), 'Bestanden in SharePoint, OneDrive en Teams worden gecontroleerd op schadelijke inhoud.',
               'Bestanden in SharePoint, OneDrive en Teams worden niet extra gecontroleerd.')


# =====================================================================================================
# SharePoint en OneDrive
# =====================================================================================================
def sp_zet(c, waarden: list[tuple[str, str, object]]) -> None:
    """Tenantinstellingen van SharePoint met het juiste type (Enum / Boolean / Int32), via de CSOM-beheer-API (zoals Set-SPOTenant)."""
    from .h_sharepoint import tenant_zet
    tenant_zet(c, waarden)


def _sp_geen(f):
    return 'onbekend', 'SharePoint-instellingen konden niet worden gelezen (rol SharePoint Administrator nodig).'


def _anoniem_verloop(f):
    if f.get('sp') is None:
        return _sp_geen(f)
    if _int(_sp(f, 'SharingCapability')) != 2 and _int(_sp(f, 'OneDriveSharingCapability')) != 2:
        return 'ok', 'Anonieme links (iedereen met de link) zijn uitgeschakeld.'
    d = _int(_sp(f, 'RequireAnonymousLinksExpireInDays'))
    return _ok(0 < d <= 30, f'Anonieme links verlopen na {d} dagen.', 'Anonieme links (iedereen met de link) verlopen nooit.')


def _doordelen(f):
    if f.get('sp') is None:
        return _sp_geen(f)
    return _ok(bool(_sp(f, 'PreventExternalUsersFromResharing')), 'Gasten kunnen gedeelde bestanden niet verder delen.', 'Gasten kunnen wat met hen gedeeld is, zelf weer met anderen delen.')


def _gast_verloop(f):
    if f.get('sp') is None:
        return _sp_geen(f)
    aan, d = bool(_sp(f, 'ExternalUserExpirationRequired')), _int(_sp(f, 'ExternalUserExpireInDays'))
    return _ok(aan and 0 < d <= 90, f'Toegang van gasten verloopt na {d} dagen (verlengen kan door de eigenaar).', 'Toegang van gasten tot sites en bestanden verloopt nooit.')


def _sp_lees(fn):
    def meet(f):
        if f.get('sp') is None:
            return _sp_geen(f)
        return _uit_readiness(fn)(f)
    return meet


def _openbaar(f):
    from .h_readiness import c_openbaar
    g = f.get('groups')
    if g is None:
        return 'onbekend', 'Groepen konden niet worden gelezen.'
    r = c_openbaar({'groups': g})
    return ('ok' if r[0] == 'ok' else 'afwijking'), r[1]


# =====================================================================================================
# Intune (Standaardinrichting) en apparaatbeleid
# =====================================================================================================
STD_DELEN = {'in_office': 'office', 'in_edge': 'edge', 'in_onedrive': 'onedrive', 'in_officebeleid': 'officebeleid', 'in_edgebeleid': 'edgebeleid',
             'in_hello': 'hello', 'in_bitlocker': 'bitlocker'}


def _vervang_actie(k: dict | None) -> str:
    """Hoe herstellen een bestaand profiel of een bestaande app die het anders regelt vervangt ('' = niet vanzelf). Altijd met een bewaarde kopie."""
    if not k or k.get('keep') or k.get('chosen'):
        return ''
    soort, kan_ = str(k.get('id')).split(':', 1)[0], k.get('can') or []
    if 'eruit' in kan_:   # alleen de dubbele instellingen eruit, de rest van het profiel blijft
        return 'eruit'
    if soort == 'app' and kan_:
        return kan_[0]
    return 'weg' if soort == 'dc' and 'weg' in kan_ and not k.get('extra') else ''


def std_oordeel(s: dict, p: dict) -> dict:
    """v2.163.2: hoe staat dit onderdeel er voor de baseline voor: {stand, tekst, vervang: {id: actie}, vast: [...]}.
    Dubbel geregeld (hetzelfde in meer profielen), een eigen installatiepakket en een strengere BitLocker-start zijn GEEN afwijking maar een opmerking:
    de instelling geldt gewoon. vast = staat anders en is niet vanzelf te herstellen (met uitleg wat je doet)."""
    from . import h_klantstandaard as KS
    deel, kand = p.get('key'), {x.get('id'): x for x in s.get('existing') or []}
    punten = p.get('points') or []
    pincode = KS.BITLOCKER[2]['tekst']
    met_pin = {x.get('pid') for x in punten if deel == 'bitlocker' and x.get('s') == 'anders' and x.get('text') == pincode}
    open_, vast, opm, weet_niet, vervang = [], [], [], [], {}
    for x in punten:
        st, t, why = x.get('s'), str(x.get('text') or x.get('t') or ''), str(x.get('why') or '')
        if st == 'ok':
            continue
        if st == 'dubbel':
            opm.append(why or 'Dit is op meer plekken hetzelfde geregeld')
        elif st == 'onbekend':
            weet_niet.append(f'{t} ({why})' if why else t)
        elif st == 'anders':
            k = kand.get(x.get('pid'))
            if x.get('pid') in met_pin and t == pincode:
                opm.append(f'Opstarten met pincode of sleutel is hier anders geregeld ({why[:1].lower() + why[1:]}); de schijf is dan net zo goed beveiligd')
            elif 'eigen pakket' in why:
                opm.append(why)
            elif 'Bewust anders' in why or (k or {}).get('chosen'):
                vast.append(f'{t}: {why}. Dat is bij de Standaardinrichting bewust zo gehouden; accepteer de afwijking of kies daar alsnog voor Vervangen')
            elif _vervang_actie(k) and x.get('pid') not in met_pin:
                vervang[k['id']] = _vervang_actie(k)
                open_.append(f'{t} ({why})')
            else:
                meer = f" Het regelt ook: {', '.join((k or {}).get('extra') or [])[:120]}." if (k or {}).get('extra') else ''
                vast.append(f'{t}: {why}.{meer} Dit past de app niet vanzelf aan; doe het in Intune of accepteer de afwijking')
        else:
            open_.append(f'{t} ({why})' if why else t)
    if open_ or vast or (not punten and p.get('state') not in ('ok', 'onbekend')):
        tekst = '; '.join(open_ + vast) or ('Nog niet ingericht.' if p.get('state') == 'mist' else 'Deels ingericht.')
        if vervang:
            namen = ', '.join(f"'{kand[i].get('name')}'" for i in vervang)
            hoe = ('Herstellen haalt deze instellingen daar weg en zet de standaard ervoor in de plaats' if 'eruit' in vervang.values() else 'Herstellen zet de standaard ervoor in de plaats')
            tekst += f'. {hoe}: {namen} (een kopie blijft bewaard, terugzetten kan bij Standaardinrichting)'
        return {'stand': 'afwijking', 'tekst': tekst[:900], 'vervang': vervang, 'vast': vast, 'open': open_}
    if weet_niet or p.get('state') == 'onbekend':
        return {'stand': 'onbekend', 'tekst': '; '.join(weet_niet) or 'Niet te beoordelen.', 'vervang': {}, 'vast': [], 'open': []}
    return {'stand': 'ok', 'tekst': (p.get('what') or 'In orde.') + (f" Opmerking: {'; '.join(opm)}."[:500] if opm else ''), 'vervang': {}, 'vast': [], 'open': []}


def _std_meet(deel: str):
    def meet(f):
        s = f.get('std')
        if s is None:
            return 'onbekend', 'De Standaardinrichting van Intune kon niet worden gelezen.' + (f" ({f['_fout']['std']})" if (f.get('_fout') or {}).get('std') else '')
        p = next((x for x in s.get('parts') or [] if x.get('key') == deel), None)
        if not p:
            return 'onbekend', 'Niet te beoordelen.'
        r = std_oordeel(s, p)
        return r['stand'], r['tekst']
    return meet


def _std_zet(deel: str):
    def zet(c, k):
        from . import h_klantstandaard as KS
        s = BRONNEN['std'](c, {'intune': True})
        p = next((x for x in s.get('parts') or [] if x.get('key') == deel), None)
        o = std_oordeel(s, p) if p else {'vervang': {}, 'vast': [], 'open': ['']}
        if o.get('stand') == 'afwijking' and o['vast'] and not o['open']:   # er valt niets te doen: zeg dat, in plaats van 'gelukt'
            raise ApiFout('; '.join(o['vast'])[:400])
        keus = {'doel': dict(KS.ALLE), 'office': 'alle', 'sjabloon': '', 'site': '', 'beheerder': False, 'vervang': o['vervang'], 'later': None}
        r = KS._uitvoeren(c, deel, keus)
        return str(r.get('tekst') or 'Ingericht.')
    return zet


NALEVING = VOOR + 'Windows-naleving'


def _naleving(f):
    p = f.get('cpol')
    if p is None:
        return 'onbekend', 'Nalevingsbeleid kon niet worden gelezen (Intune).'
    win = [x for x in p if str(x.get('@odata.type') or '').endswith('windows10CompliancePolicy') and x.get('assignments')]
    if not win:
        return 'afwijking', 'Er is geen toegewezen nalevingsbeleid voor Windows: niet vast te stellen of computers versleuteld en bijgewerkt zijn.'
    goed = [x for x in win if x.get('bitLockerEnabled') and (x.get('defenderEnabled') or x.get('antivirusRequired'))]
    return _ok(bool(goed), f"Nalevingsbeleid voor Windows: {', '.join(str(x.get('displayName')) for x in (goed or win)[:3])}.",
               'Het nalevingsbeleid voor Windows controleert niet op BitLocker en een actieve virusscanner.')


def _naleving_zet(c, k):
    g = c.g
    pad = BETA + '/deviceManagement/deviceCompliancePolicies'
    body = {'@odata.type': '#microsoft.graph.windows10CompliancePolicy', 'displayName': NALEVING,
            'description': 'Gemaakt door Justdata beheer (Baselines). Niet handmatig aanpassen.',
            'bitLockerEnabled': True, 'secureBootEnabled': True, 'codeIntegrityEnabled': True, 'tpmRequired': True,
            'activeFirewallRequired': True, 'antivirusRequired': True, 'antiSpywareRequired': True, 'defenderEnabled': True, 'rtpEnabled': True,
            'signatureOutOfDate': True, 'osMinimumVersion': '10.0.19045'}
    bestaand = next((x for x in g.all(pad) if x.get('displayName') == NALEVING), None)
    if bestaand:
        g.patch(f"{pad}/{bestaand['id']}", {k2: v for k2, v in body.items() if k2 != '@odata.type'} | {'@odata.type': body['@odata.type']})
        pid, tekst = bestaand['id'], 'bijgewerkt'
    else:
        body['scheduledActionsForRule'] = [{'ruleName': 'PasswordRequired', 'scheduledActionConfigurations': [
            {'actionType': 'block', 'gracePeriodHours': 72, 'notificationTemplateId': '00000000-0000-0000-0000-000000000000', 'notificationMessageCCList': []}]}]
        pid, tekst = g.post(pad, body)['id'], 'aangemaakt'
    g.post(f'{pad}/{pid}/assign', {'assignments': [{'target': {'@odata.type': '#microsoft.graph.allDevicesAssignmentTarget'}}]})
    return f'{NALEVING}: {tekst} en toegewezen aan alle apparaten (een computer die niet voldoet krijgt 3 dagen de tijd).'


# =====================================================================================================
# Endpoint security (Intune): ASR-regels en Microsoft Defender Antivirus
# Definities geverifieerd met openbare exports van echte tenants (OpenIntuneBaseline) en de Graph-definities (DCv2).
# =====================================================================================================
SJ_ASR = 'e8c053d6-9f95-42b1-a7f1-ebfd71c67a4b_1'
SJ_AV = '804339ad-1553-4478-a742-138fb5807418_1'
ASR_NAAM = VOOR + 'ASR-regels'
AV_NAAM = VOOR + 'Microsoft Defender Antivirus'
_ASR = 'device_vendor_msft_policy_config_defender_attacksurfacereductionrules'
_ASR_SJ = '19600663-e264-4c02-8f55-f2983216d6d7'
# regel: (standaard, streng). Standaard = de drie 'standard protection'-regels van Microsoft blokkeren, de rest eerst vastleggen (audit).
ASR_REGELS = {
    'blockabuseofexploitedvulnerablesigneddrivers': ('block', 'block'),
    'blockcredentialstealingfromwindowslocalsecurityauthoritysubsystem': ('block', 'block'),
    'blockpersistencethroughwmieventsubscription': ('block', 'block'),
    'blockadobereaderfromcreatingchildprocesses': ('audit', 'block'),
    'blockallofficeapplicationsfromcreatingchildprocesses': ('audit', 'block'),
    'blockexecutablecontentfromemailclientandwebmail': ('audit', 'block'),
    'blockexecutionofpotentiallyobfuscatedscripts': ('audit', 'block'),
    'blockjavascriptorvbscriptfromlaunchingdownloadedexecutablecontent': ('audit', 'block'),
    'blockofficeapplicationsfromcreatingexecutablecontent': ('audit', 'block'),
    'blockofficeapplicationsfrominjectingcodeintootherprocesses': ('audit', 'block'),
    'blockofficecommunicationappfromcreatingchildprocesses': ('audit', 'block'),
    'blockuntrustedunsignedprocessesthatrunfromusb': ('audit', 'block'),
    'blockwin32apicallsfromofficemacros': ('audit', 'block'),
    'useadvancedprotectionagainstransomware': ('audit', 'block'),
    'blockwebshellcreationforservers': ('audit', 'block'),
    # vaak vals alarm of botst met beheersoftware (RMM, installaties): ook streng alleen vastleggen
    'blockexecutablefilesrunningunlesstheymeetprevalenceagetrustedlistcriterion': ('audit', 'audit'),
    'blockprocesscreationsfrompsexecandwmicommands': ('audit', 'audit'),
    'blockuseofcopiedorimpersonatedsystemtools': ('audit', 'audit'),
    'blockrebootingmachineinsafemode': ('audit', 'audit'),
}
# instelling: (waarde, settingInstanceTemplateId); waarde int = keuze '_N', ('getal', n) = geheel getal
AV_INSTEL = {
    'allowrealtimemonitoring': (1, 'f0790e28-9231-4d37-8f44-84bb47ca1b3e'),
    'allowbehaviormonitoring': (1, '8eef615a-1aa0-46f4-a25a-12cbe65de5ab'),
    'allowcloudprotection': (1, '7da139f1-9b7e-407d-853a-c2e5037cdc70'),
    'cloudblocklevel': (2, 'c7a37009-c16e-4145-84c8-89a8c121fb15'),
    'cloudextendedtimeout': (('getal', 50), 'f61c2788-14e4-4e80-a5a7-bf2ff5052f63'),
    'puaprotection': (1, 'c0135c2a-f802-44f4-9b71-b0b976411b8c'),
    'enablenetworkprotection': (1, 'f53ab20e-8af6-48f5-9fa1-46863e1e517e'),
    'allowioavprotection': (1, 'fa06231d-aed4-4601-b631-3a37e85b62a0'),
    'allowscriptscanning': (1, '000cf176-949c-4c08-a5d4-90ed43718db7'),
    'submitsamplesconsent': (1, 'bc47ce7d-a251-4cae-a8a2-6e8384904ab7'),
    'checkforsignaturesbeforerunningscan': (1, '4fea56e3-7bb6-4ad3-88c6-e364dd2f97b9'),
}
_G = '#microsoft.graph.deviceManagementConfiguration'


def asr_body(stand: str) -> dict:
    i = 0 if stand == 'standaard' else 1
    kinderen = [{'@odata.type': _G + 'ChoiceSettingInstance', 'settingDefinitionId': f'{_ASR}_{k}',
                 'choiceSettingValue': {'@odata.type': _G + 'ChoiceSettingValue', 'value': f'{_ASR}_{k}_{v[i]}', 'children': []}} for k, v in ASR_REGELS.items()]
    return {'name': ASR_NAAM, 'description': f'Gemaakt door Justdata beheer (Baselines, stand {stand}). Niet handmatig aanpassen.',
            'platforms': 'windows10', 'technologies': 'mdm,microsoftSense', 'templateReference': {'templateId': SJ_ASR},
            'settings': [{'@odata.type': _G + 'Setting', 'settingInstance': {
                '@odata.type': _G + 'GroupSettingCollectionInstance', 'settingDefinitionId': _ASR,
                'settingInstanceTemplateReference': {'settingInstanceTemplateId': _ASR_SJ},
                'groupSettingCollectionValue': [{'@odata.type': _G + 'GroupSettingValue', 'children': kinderen}]}}]}


def av_body() -> dict:
    inst = []
    for k, (v, sj) in AV_INSTEL.items():
        did = 'device_vendor_msft_policy_config_defender_' + k
        ref = {'settingInstanceTemplateId': sj}
        if isinstance(v, tuple):
            inst.append({'@odata.type': _G + 'SimpleSettingInstance', 'settingDefinitionId': did, 'settingInstanceTemplateReference': ref,
                         'simpleSettingValue': {'@odata.type': _G + 'IntegerSettingValue', 'value': v[1]}})
        else:
            inst.append({'@odata.type': _G + 'ChoiceSettingInstance', 'settingDefinitionId': did, 'settingInstanceTemplateReference': ref,
                         'choiceSettingValue': {'@odata.type': _G + 'ChoiceSettingValue', 'value': f'{did}_{v}', 'children': []}})
    return {'name': AV_NAAM, 'description': 'Gemaakt door Justdata beheer (Baselines). Niet handmatig aanpassen.',
            'platforms': 'windows10', 'technologies': 'mdm,microsoftSense', 'templateReference': {'templateId': SJ_AV},
            'settings': [{'@odata.type': _G + 'Setting', 'settingInstance': x} for x in inst]}


def _sjabloon(p: dict) -> str:
    return str(((p.get('templateReference') or {}).get('templateId')) or '').lower()


def _ep_van(f: dict, sj: str) -> tuple[dict | None, list[dict]]:
    """(ons beleid, ander toegewezen beleid) voor een endpoint security-sjabloon."""
    lijst = f.get('ep') or []
    eigen = next((p for p in lijst if p.get('name') == (ASR_NAAM if sj == SJ_ASR else AV_NAAM)), None)
    ander = [p for p in lijst if p is not eigen and _sjabloon(p) == sj.lower() and p.get('assignments')]
    return eigen, ander


def _asr_mist(p: dict) -> list[str] | None:
    """Welke regels in dit (niet door de app gemaakte) ASR-beleid nog niet op blokkeren staan; None = niet te lezen."""
    from .h_klantstandaard import _plat, staart
    if p.get('settings') is None:
        return None
    waarden: list = []
    for s in p['settings']:
        _plat(s.get('settingInstance') or {}, waarden)
    w = dict(waarden)
    return [k for k, v in ASR_REGELS.items() if v[1] == 'block' and w.get(staart(f'{_ASR}_{k}')) != '_block']


def _voor_alle(p: dict) -> bool:
    return any(str((a.get('target') or {}).get('@odata.type') or '').endswith(('allDevicesAssignmentTarget', 'allLicensedUsersAssignmentTarget')) for a in p.get('assignments') or [])


def _asr_streng(eigen: dict | None, ander: list[dict]) -> tuple[str, str]:
    zelf = bool(eigen and eigen.get('assignments') and 'stand streng' in str(eigen.get('description') or ''))
    mist = [(p, _asr_mist(p)) for p in ander]
    slecht = [(p, m) for p, m in mist if m]
    if any(m is None for _, m in mist) and not slecht:
        return 'onbekend', 'Het bestaande ASR-beleid kon niet worden gelezen.'
    if slecht:
        return 'afwijking', ('; '.join(f"'{p.get('name')}' blokkeert {len(m)} aanvalstechnieken nog niet" for p, m in slecht[:3])
                             + '. Herstellen zet die regels daar op blokkeren (een kopie blijft bewaard).')
    if zelf or any(_voor_alle(p) for p in ander):
        return 'ok', f'{ASR_NAAM} is toegewezen (streng).' if zelf else f"Strenge ASR-regels via ander beleid: {', '.join(str(p.get('name')) for p in ander[:3])}."
    if eigen and eigen.get('assignments'):
        return 'afwijking', f'{ASR_NAAM} staat op de standaardstand (de meeste regels alleen vastleggen).'
    if ander:
        return 'afwijking', f"De strenge ASR-regels gelden nog niet voor alle computers (alleen via {', '.join(str(p.get('name')) for p in ander[:3])})."
    return 'afwijking', 'Er zijn geen ASR-regels ingesteld.'


def _asr_meet(stand: str):
    def meet(f):
        if f.get('ep') is None:
            return 'onbekend', 'Endpoint security-beleid kon niet worden gelezen (Intune).'
        eigen, ander = _ep_van(f, SJ_ASR)
        if stand == 'streng':
            return _asr_streng(eigen, ander)
        if eigen and eigen.get('assignments'):
            return 'ok', f"{ASR_NAAM} is toegewezen ({'streng' if 'stand streng' in str(eigen.get('description') or '') else 'standaard'})."
        if ander:
            return 'ok', f"ASR-regels via ander beleid: {', '.join(str(p.get('name')) for p in ander[:3])}."
        return 'afwijking', 'Er zijn geen ASR-regels ingesteld.'
    return meet


def _asr_aanvullen(c, p: dict, regels: list[str]) -> None:
    """In bestaand ASR-beleid van de klant alleen de ontbrekende regels op blokkeren zetten; uitzonderingen en de rest blijven. Eerst een kopie."""
    from . import h_klantvervang as V
    vol, regel = V._kopie(c, 'sc', p['id'], 'eruit')
    inst = next((s['settingInstance'] for s in vol['settings'] if str((s.get('settingInstance') or {}).get('settingDefinitionId') or '').lower() == _ASR), None)
    groepen = (inst or {}).get('groupSettingCollectionValue') or []
    if not groepen:
        raise ApiFout(f"De ASR-regels in '{p.get('name')}' zijn niet aan te passen; pas dat beleid aan in Intune.")
    kids = groepen[0].setdefault('children', [])
    for k in regels:
        did = f'{_ASR}_{k}'
        kind = next((x for x in kids if str(x.get('settingDefinitionId') or '').lower() == did), None)
        if kind:
            kind.setdefault('choiceSettingValue', {'@odata.type': _G + 'ChoiceSettingValue', 'children': []})['value'] = f'{did}_block'
        else:
            kids.append({'@odata.type': _G + 'ChoiceSettingInstance', 'settingDefinitionId': did,
                         'choiceSettingValue': {'@odata.type': _G + 'ChoiceSettingValue', 'value': f'{did}_block', 'children': []}})
    V._bijhouden(c.tid, lambda lijst: lijst + [regel])
    c.g.req('PUT', f"{BETA}/deviceManagement/configurationPolicies/{p['id']}", V._sc_body(vol, vol['settings']))


def _asr_streng_zet(c, k) -> str:
    eigen, ander = _ep_van({'ep': _ep(c)}, SJ_ASR)
    gedaan = []
    for p in ander:
        m = _asr_mist(p)
        if m:
            _asr_aanvullen(c, p, m)
            gedaan.append(f"'{p.get('name')}': {len(m)} regels op blokkeren gezet (kopie bewaard).")
    if eigen or not any(_voor_alle(p) for p in ander):
        gedaan.append(_ep_zet(c, SJ_ASR, asr_body('streng'), 'ASR', ernaast=True))
    return ' '.join(gedaan) or 'Alle strenge regels stonden al goed.'


def _ep_zet(c, sj: str, body: dict, wat: str, ernaast: bool = False) -> str:
    """ernaast = ander beleid mag blijven staan (het heeft dan precies dezelfde waarden, dus geen conflict)."""
    pad = BETA + '/deviceManagement/configurationPolicies'
    lijst = c.g.all(pad + '?$expand=assignments&$top=100')
    eigen, ander = _ep_van({'ep': lijst}, sj)
    if ander and not ernaast:
        raise ApiFout(f"Er staat al ander {wat}-beleid ({', '.join(str(p.get('name')) for p in ander[:3])}). Twee beleidsregels voor dezelfde "
                      'instellingen geven een conflict in Intune: pas dat beleid aan of haal het weg, en probeer het dan opnieuw.')
    if eigen:
        c.g.req('PUT', f"{pad}/{eigen['id']}", body)   # instellingen vervangen: PUT met het hele beleid
        pid, tekst = eigen['id'], 'bijgewerkt'
    else:
        pid, tekst = c.g.post(pad, body)['id'], 'aangemaakt'
    c.g.post(f'{pad}/{pid}/assign', {'assignments': [{'target': {'@odata.type': '#microsoft.graph.allDevicesAssignmentTarget'}}]})
    return f"{body['name']}: {tekst} en toegewezen aan alle apparaten."


def _asr_zet(stand: str):
    return _asr_streng_zet if stand == 'streng' else lambda c, k: _ep_zet(c, SJ_ASR, asr_body(stand), 'ASR')


def _av_meet(f):
    if f.get('ep') is None:
        return 'onbekend', 'Endpoint security-beleid kon niet worden gelezen (Intune).'
    eigen, ander = _ep_van(f, SJ_AV)
    if eigen and eigen.get('assignments'):
        return 'ok', f'{AV_NAAM} is toegewezen.'
    if ander:
        return 'ok', f"Antivirus via ander beleid: {', '.join(str(p.get('name')) for p in ander[:3])}."
    return 'afwijking', 'Er is geen antivirusbeleid voor Microsoft Defender ingesteld.'


def _av_zet(c, k):
    return _ep_zet(c, SJ_AV, av_body(), 'antivirus')


# =====================================================================================================
# De catalogus
# =====================================================================================================
def _fix(sleutel: str):
    def zet(c, k):
        R.FIXES[sleutel]['fn'](c)
        return 'Toegepast: ' + R.FIXES[sleutel]['what']
    return zet


def _opl(sleutel: str):
    def zet(c, k):
        HC.OPLOSSINGEN[sleutel]['fn'](c)
        return 'Toegepast: ' + HC.OPLOSSINGEN[sleutel]['wat']
    return zet


def _sp_set(*waarden):
    def zet(c, k):
        sp_zet(c, list(waarden))
        return 'Toegepast in de SharePoint-instellingen.'
    return zet


def _exo_cmd(cmdlet: str, tekst: str, **p):
    def zet(c, k):
        c.x.run(cmdlet, **p)
        return tekst
    return zet


def r(key, product, titel, wat, merkt, lic, bron, meet, zet, hand: str = '') -> dict:
    return {'key': key, 'product': product, 'title': titel, 'what': wat, 'notice': merkt, 'lic': list(lic), 'bron': set(bron), 'meet': meet, 'zet': zet, 'manual': hand}


E, X, S, I = PRODUCTEN
_opl_wat = {k: v['wat'] for k, v in HC.OPLOSSINGEN.items()}
_opl_nadeel = {k: v['nadeel'] for k, v in HC.OPLOSSINGEN.items()}
_fx = R.FIXES

REGELS: list[dict] = [
    # ---------------- Entra ID: aanmelden
    r('sd', E, 'MFA via Security Defaults', 'Security Defaults aan: iedereen registreert MFA, beheerders altijd met MFA, oude aanmeldmethoden geblokkeerd.',
      'Medewerkers zonder MFA stellen bij de volgende aanmelding de Authenticator-app in.', ['geen_p1'], ['sd', 'ca'], _sd_meet, _sd_zet),
    r('ca_mfa', E, 'MFA voor alle gebruikers', M.CA_BELEID['ca_mfa'][1], 'Medewerkers zonder MFA stellen bij de volgende aanmelding de Authenticator-app in.',
      ['p1'], ['ca', 'sd'], _ca_meet_sd('ca_mfa'), _ca_regel('ca_mfa')),
    r('ca_admin', E, 'MFA voor beheerders', M.CA_BELEID['ca_admin'][1], 'Niets voor gewone medewerkers.', ['p1'], ['ca', 'sd'], _ca_meet_sd('ca_admin'), _ca_regel('ca_admin')),
    r('ca_legacy', E, 'Oude aanmeldmethoden blokkeren', M.CA_BELEID['ca_legacy'][1], 'Oude mailprogramma\'s (POP/IMAP, oude ActiveSync) werken niet meer.',
      ['p1'], ['ca', 'sd'], _ca_meet_sd('ca_legacy'), _ca_regel('ca_legacy')),
    r('ca_apparaat', E, 'Alleen beheerde computers', CA_EXTRA['ca_apparaat'][1],
      'Op een eigen (niet beheerde) Windows- of Mac-computer kan niet meer worden aangemeld bij Microsoft 365. Telefoons en het web op een telefoon werken gewoon.',
      ['p1', 'intune'], ['ca'], _ca_meet('ca_apparaat'), _ca_regel('ca_apparaat')),
    r('ca_beheersessie', E, 'Beheerders vaker aanmelden', CA_EXTRA['ca_beheersessie'][1], 'Alleen beheerders: elke 4 uur opnieuw aanmelden.',
      ['p1'], ['ca'], _ca_meet('ca_beheersessie'), _ca_regel('ca_beheersessie')),
    r('authenticator', E, 'Microsoft Authenticator aan', 'Microsoft Authenticator is beschikbaar als aanmeldmethode (met nummervergelijking).',
      'Niets: de meeste medewerkers gebruiken de app al.', [], ['authm'], _authenticator, _authenticator_zet),
    r('sms_uit', E, 'Geen sms of spraakoproep voor MFA', 'Sms en spraakoproep zijn uitgezet als aanmeldmethode: die zijn te onderscheppen (simswap).',
      'Medewerkers die alleen sms gebruiken, moeten de Authenticator-app instellen. Controleer dit eerst bij Gebruikers en MFA.', [], ['authm'], _sms, _sms_zet),
    r('nood', E, 'Noodaccount aanwezig', 'Een cloud-account met Global Administrator, buiten voorwaardelijke toegang, met een lang wachtwoord in de kluis.',
      'Niets.', [], ['users'], _nood, None, 'Maak een noodaccount aan via Gebruikers (naam met "nood" of "breakglass") en leg het wachtwoord vast in IT Glue.'),
    r('ga_aantal', E, '2 tot 4 Global Administrators', 'Genoeg om niet buitengesloten te raken, zo weinig mogelijk om het risico klein te houden.',
      'Niets.', [], ['ga'], _ga_tel, None, 'Pas de beheerders aan via Gebruikers > Rollen.'),
    # ---------------- Entra ID: instellingen
    r('consent', E, 'Geen toestemming aan apps door gebruikers', HC.OPLOSSINGEN['integratedapps']['wat'], HC.OPLOSSINGEN['integratedapps']['nadeel'],
      [], ['authz'], _consent, _opl('integratedapps')),
    r('apps_maken', E, 'Geen app-registraties door gebruikers', _fx['apps_create']['what'], _fx['apps_create']['impact'], [], ['authz'],
      _dur_vlag('allowedToCreateApps', 'Alleen beheerders kunnen apps registreren.', 'Iedere gebruiker kan apps registreren in Entra ID.'), _dur_zet('allowedToCreateApps')),
    r('tenants_maken', E, 'Geen eigen tenants door gebruikers', 'Gebruikers kunnen geen nieuwe Entra-tenants (organisaties) aanmaken.', 'Vrijwel niemand: alleen beheerders kunnen dat nog.',
      [], ['authz'], _dur_vlag('allowedToCreateTenants', 'Gebruikers kunnen geen tenants aanmaken.', 'Iedere gebruiker kan een nieuwe tenant aanmaken.'), _dur_zet('allowedToCreateTenants')),
    r('gast_uitnodigen', E, 'Gasten nodigen geen gasten uit', 'Alleen medewerkers (geen gasten) mogen nieuwe gasten uitnodigen.', 'Niets voor medewerkers; gasten kunnen zelf niemand meer uitnodigen.',
      [], ['authz'], _uitnodigen, lambda c, k: HC.authz_zet(c, {'allowInvitesFrom': 'adminsGuestInvitersAndAllMembers'}) or 'Alleen medewerkers mogen gasten uitnodigen.'),
    r('gast_rechten', E, 'Gasten zien alleen zichzelf', 'Gasten kunnen de lijst met medewerkers, groepen en lidmaatschappen niet meer bekijken.',
      'Niets voor medewerkers. Samenwerken met gasten in Teams en SharePoint blijft werken.', [], ['authz'], _gastrol,
      lambda c, k: HC.authz_zet(c, {'guestUserRoleId': GAST_BEPERKT}) or 'Gasten zien alleen hun eigen gegevens.'),
    r('bitlocker_zelf', E, 'Herstelsleutel alleen via de servicedesk', 'Gebruikers kunnen de BitLocker-herstelsleutel van hun eigen apparaat niet zelf opvragen.',
      'Wie de herstelsleutel nodig heeft, belt de servicedesk.', [], ['authz'],
      _dur_vlag('allowedToReadBitlockerKeysForOwnedDevice', 'Herstelsleutels zijn alleen voor beheerders.', 'Gebruikers kunnen de herstelsleutel van hun eigen apparaat zelf opvragen.'),
      _dur_zet('allowedToReadBitlockerKeysForOwnedDevice')),
    r('wachtwoord', E, 'Wachtwoorden verlopen niet', HC.OPLOSSINGEN['pwagepolicynew']['wat'], HC.OPLOSSINGEN['pwagepolicynew']['nadeel'], [], ['dom'], _pw, _opl('pwagepolicynew')),
    # ---------------- Exchange en Defender
    r('ual', X, 'Auditlog aan', _fx['ual']['what'], _fx['ual']['impact'], ['exo'], ['exo'],
      _veld('audit', 'UnifiedAuditLogIngestionEnabled', bool, 'De Unified Audit Log staat aan.', 'De Unified Audit Log staat uit: activiteiten worden niet vastgelegd.'), _fix('ual')),
    r('postvakaudit', X, 'Postvak-auditing aan', _fx['mailboxaudit']['what'], _fx['mailboxaudit']['impact'], ['exo'], ['exo'],
      _veld('org', 'AuditDisabled', lambda v: v is False or str(v).lower() == 'false', 'Postvak-auditing staat aan.', 'Postvak-auditing staat uit.'), _fix('mailboxaudit')),
    r('doorsturen', X, 'Extern doorsturen geblokkeerd', _fx['autoforward']['what'], _fx['autoforward']['impact'], ['exo'], ['exo'],
      _veld('out', 'AutoForwardingMode', lambda v: str(v) == 'Off', 'Automatisch doorsturen naar buiten is geblokkeerd.', 'Automatisch doorsturen naar externe adressen is niet expliciet geblokkeerd.'), _fix('autoforward')),
    r('bijlagen', X, 'Gevaarlijke bijlagen tegenhouden', _fx['attachments']['what'], _fx['attachments']['impact'], ['exo'], ['exo'],
      _veld('mal', 'EnableFileFilter', bool, 'Gevaarlijke bijlagen (.exe, .js, .iso e.d.) worden tegengehouden.', 'Het filter voor gevaarlijke bijlagen staat uit.'), _fix('attachments')),
    r('extern_label', X, 'Externe afzenders markeren', _fx['externaltag']['what'], _fx['externaltag']['impact'], ['exo'], ['exo'],
      lambda f: _geen_exo(f) if _exof(f, 'ext') is None else _ok(any(x.get('Enabled') for x in _exof(f, 'ext')), 'Mail van buiten krijgt het label "Extern".', 'Externe afzenders worden niet gemarkeerd.'),
      _fix('externaltag')),
    r('dkim', X, 'DKIM aan voor alle domeinen', _fx['dkim']['what'], _fx['dkim']['impact'], ['exo'], ['exo'], _uit_readiness(R.c_dkim), _fix('dkim')),
    r('mailtips', X, 'E-mailtips aan', _opl_wat['exo_mailtipsenabled'], _opl_nadeel['exo_mailtipsenabled'], ['exo'], ['exo'],
      _veld('org', 'MailTipsExternalRecipientsTipsEnabled', bool, 'E-mailtips staan aan.', 'E-mailtips (zoals "deze ontvanger is extern") staan uit.'), _opl('exo_mailtipsenabled')),
    r('modern_auth', X, 'Moderne verificatie aan', _opl_wat['exo_oauth2clientprofileenabled'], _opl_nadeel['exo_oauth2clientprofileenabled'], ['exo'], ['exo'],
      _veld('org', 'OAuth2ClientProfileEnabled', bool, 'Moderne verificatie staat aan.', 'Moderne verificatie staat uit.'), _opl('exo_oauth2clientprofileenabled')),
    r('opslag_owa', X, 'Geen externe opslag in Outlook op het web', _opl_wat['exo_storageproviderrestricted'], _opl_nadeel['exo_storageproviderrestricted'], ['exo'], ['exo'],
      _veld('owa', 'AdditionalStorageProvidersAvailable', lambda v: v is False or str(v).lower() == 'false', 'Alleen OneDrive als opslag in Outlook op het web.', 'Dropbox, Google Drive e.d. kunnen worden gekoppeld in Outlook op het web.'),
      _opl('exo_storageproviderrestricted')),
    r('zap_spam', X, 'Spam achteraf weghalen (ZAP)', _opl_wat['mdo_zapspam'], _opl_nadeel['mdo_zapspam'], ['exo'], ['exo'],
      _cf('SpamZapEnabled', bool, 'Al afgeleverde spam wordt achteraf verplaatst.', 'Al afgeleverde spam blijft staan.'), _opl('mdo_zapspam')),
    r('zap_phish', X, 'Phishing achteraf weghalen (ZAP)', _opl_wat['mdo_zapphish'], _opl_nadeel['mdo_zapphish'], ['exo'], ['exo'],
      _cf('PhishZapEnabled', bool, 'Al afgeleverde phishing wordt achteraf in quarantaine gezet.', 'Al afgeleverde phishing blijft staan.'), _opl('mdo_zapphish')),
    r('hc_spam', X, 'Zekere spam naar quarantaine', _opl_wat['mdo_highconfidencespamaction'], _opl_nadeel['mdo_highconfidencespamaction'], ['exo'], ['exo'],
      _cf('HighConfidenceSpamAction', lambda v: str(v) == 'Quarantine', 'Spam met hoge zekerheid gaat naar quarantaine.', 'Spam met hoge zekerheid komt in Ongewenste e-mail.'), _opl('mdo_highconfidencespamaction')),
    r('hc_phish', X, 'Zekere phishing naar quarantaine', _opl_wat['mdo_highconfidencephishaction'], _opl_nadeel['mdo_highconfidencephishaction'], ['exo'], ['exo'],
      _cf('HighConfidencePhishAction', lambda v: str(v) == 'Quarantine', 'Phishing met hoge zekerheid gaat naar quarantaine.', 'Phishing met hoge zekerheid gaat niet altijd naar quarantaine.'), _opl('mdo_highconfidencephishaction')),
    r('phish_actie', X, 'Phishing naar quarantaine', _opl_wat['mdo_phishspamaction'], _opl_nadeel['mdo_phishspamaction'], ['exo'], ['exo'],
      _cf('PhishSpamAction', lambda v: str(v) == 'Quarantine', 'Herkende phishing gaat naar quarantaine.', 'Herkende phishing komt in Ongewenste e-mail.'), _opl('mdo_phishspamaction')),
    r('bulk', X, 'Strenger op bulkmail', _opl_wat['mdo_bulkthreshold'], _opl_nadeel['mdo_bulkthreshold'], ['exo'], ['exo'],
      _cf('BulkThreshold', lambda v: 0 < _int(v, 9) <= 6, 'Bulkmail-drempel staat op 6 of strenger.', 'Bulkmail-drempel staat op de soepele standaard (7).'), _opl('mdo_bulkthreshold')),
    r('spoof', X, 'Vervalste afzenders herkennen', _opl_wat['mdo_spoofintelligence'], _opl_nadeel['mdo_spoofintelligence'], ['exo'], ['exo'],
      _phish_std_meet('EnableSpoofIntelligence', bool, 'Spoofintelligentie staat aan.', 'Spoofintelligentie staat uit.'), _opl('mdo_spoofintelligence')),
    r('uitgaand', X, 'Limiet op uitgaande mail', 'Wie meer dan 500 externe ontvangers per uur of 1000 per dag mailt, wordt geblokkeerd (zoals het standaardadvies van Microsoft).',
      'Alleen bij massaal mailen vanuit Outlook (bijv. een nieuwsbrief) wordt de afzender geblokkeerd; gebruik daarvoor een mailingdienst.', ['exo'], ['exo'], _uitgaand, _uitgaand_zet),
    r('smtp_auth', X, 'Geen SMTP-aanmelding met wachtwoord', 'SMTP AUTH (verzenden via smtp.office365.com met gebruikersnaam en wachtwoord) staat uit voor de hele organisatie.',
      'Scanners, printers of programma\'s die zo mailen werken niet meer, tenzij SMTP AUTH voor dat ene postvak aan wordt gezet (Postvakken > instellingen).',
      ['exo'], ['exo'], _veld('tc', 'SmtpClientAuthenticationDisabled', bool, 'SMTP AUTH staat uit voor de organisatie.', 'SMTP AUTH staat aan: een gestolen wachtwoord kan zonder MFA mail versturen.'),
      _exo_cmd('Set-TransportConfig', 'SMTP AUTH staat uit voor de organisatie.', SmtpClientAuthenticationDisabled=True)),
    r('phish_drempel', X, 'Strengere phishingdetectie', _opl_wat['mdo_phisthresholdlevel'], _opl_nadeel['mdo_phisthresholdlevel'], ['exo', 'mdo'], ['exo'],
      _phish_std_meet('PhishThresholdLevel', lambda v: _int(v, 1) >= 2, 'Phishingdrempel staat op agressief of strenger.', 'Phishingdrempel staat op de standaard.'), _opl('mdo_phisthresholdlevel')),
    r('postvakintel', X, 'Postvakintelligentie aan', _opl_wat['mdo_mailboxintelligence'], _opl_nadeel['mdo_mailboxintelligence'], ['exo', 'mdo'], ['exo'],
      _phish_std_meet('EnableMailboxIntelligence', bool, 'Postvakintelligentie staat aan.', 'Postvakintelligentie staat uit.'), _opl('mdo_mailboxintelligence')),
    r('imitatie', X, 'Imitatiebescherming', 'Mail die zich voordoet als een eigen domein of een vaste relatie wordt in quarantaine gezet; medewerkers zien veiligheidstips.',
      'Bij een nieuwe of verdachte afzender verschijnt een waarschuwing boven het bericht.', ['exo', 'mdo'], ['exo'], _imitatie, _imitatie_zet),
    r('safelinks', X, 'Safe Links', 'Links in mail, Teams en Office worden bij het klikken gecontroleerd; doorklikken naar een gevaarlijke site kan niet.',
      'Links in mail zien er anders uit (beginnen met safelinks.protection.outlook.com). Een gevaarlijke site wordt geblokkeerd.', ['exo', 'mdo'], ['exo'], _safelinks, _safelinks_zet),
    r('safeattach', X, 'Safe Attachments', 'Bijlagen worden eerst in een afgeschermde omgeving geopend; schadelijke bijlagen worden tegengehouden.',
      'Mail met een bijlage kan een paar minuten later aankomen.', ['exo', 'mdo'], ['exo'], _safeattach, _safeattach_zet),
    r('atp_bestanden', X, 'Bestanden in SharePoint en Teams controleren', 'Defender controleert bestanden in SharePoint, OneDrive en Teams en blokkeert schadelijke bestanden.',
      'Een schadelijk bestand kan niet meer worden geopend of gedownload.', ['mdo'], ['exo'], _atp_spo,
      _exo_cmd('Set-AtpPolicyForO365', 'Bestanden in SharePoint, OneDrive en Teams worden gecontroleerd.', Identity='Default', EnableATPForSPOTeamsODB=True)),
    r('spf', X, 'SPF voor alle domeinen', 'Het SPF-record in de DNS zegt welke servers namens het domein mogen mailen.', 'Niets.', [], ['mail'],
      _uit_readiness(R.c_spf), None, 'SPF staat in de DNS: zet het juiste record via Domeinen (de app toont het record).'),
    r('dmarc', X, 'DMARC op quarantine of reject', 'Met DMARC weigeren ontvangers mail die zich voordoet als jullie domein.', 'Niets.', [], ['mail'],
      _uit_readiness(R.c_dmarc), None, 'DMARC staat in de DNS: minimaal p=quarantine. Zie E-mailbeveiliging (DMARC) voor de rapporten.'),
    # ---------------- SharePoint en OneDrive
    r('sp_anoniem_verloop', S, 'Anonieme links verlopen', 'Links voor "iedereen met de link" verlopen na 30 dagen.', 'Een anonieme link werkt na 30 dagen niet meer; opnieuw delen kan.',
      ['spo'], ['sp'], _anoniem_verloop, _sp_set(('RequireAnonymousLinksExpireInDays', 'Int32', 30))),
    r('sp_anoniem', S, 'SharePoint: geen anonieme links', _fx['sp_sharing']['what'], _fx['sp_sharing']['impact'], ['spo'], ['sp'], _sp_lees(R.c_sp), _fix('sp_sharing')),
    r('od_anoniem', S, 'OneDrive: geen anonieme links', _fx['od_sharing']['what'], _fx['od_sharing']['impact'], ['spo'], ['sp'], _sp_lees(R.c_od), _fix('od_sharing')),
    r('sp_linktype', S, 'Standaard deellink: specifieke personen', _fx['sp_linktype']['what'], _fx['sp_linktype']['impact'], ['spo'], ['sp'], _sp_lees(R.c_linktype), _fix('sp_linktype')),
    r('sp_doordelen', S, 'Gasten delen niet verder', 'Gasten kunnen bestanden die met hen gedeeld zijn niet zelf met anderen delen.', 'Niets voor medewerkers.',
      ['spo'], ['sp'], _doordelen, _sp_set(('PreventExternalUsersFromResharing', 'Boolean', True))),
    r('sp_gast_verloop', S, 'Toegang van gasten verloopt', 'Toegang van gasten tot sites en bestanden verloopt na 90 dagen; de eigenaar kan verlengen.',
      'Een gast die langer dan 90 dagen toegang heeft, moet opnieuw worden uitgenodigd of verlengd.', ['spo'], ['sp'], _gast_verloop,
      _sp_set(('ExternalUserExpirationRequired', 'Boolean', True), ('ExternalUserExpireInDays', 'Int32', 90))),
    r('groepen_prive', S, 'Geen openbare groepen of Teams', _fx['public_groups']['what'], _fx['public_groups']['impact'], [], ['groups'], _openbaar, _fix('public_groups')),
    # ---------------- Intune
    r('in_office', I, 'Microsoft 365 Apps', 'Word, Excel, PowerPoint, Outlook (klassiek), OneNote en Teams in het Nederlands op elke computer.', 'Office staat er vanzelf op.',
      ['intune'], ['std'], _std_meet('office'), _std_zet('office')),
    r('in_edge', I, 'Microsoft Edge', 'De browser, altijd de nieuwste versie.', 'Niets.', ['intune'], ['std'], _std_meet('edge'), _std_zet('edge')),
    r('in_onedrive', I, 'OneDrive instellen', 'Meldt zich zelf aan en bewaart Bureaublad, Documenten en Afbeeldingen in de cloud.', 'Mappen verhuizen op de achtergrond naar OneDrive.',
      ['intune'], ['std'], _std_meet('onedrive'), _std_zet('onedrive')),
    r('in_officebeleid', I, 'Office en Outlook instellen', 'Meldt zich zelf aan en bewaart altijd als .docx, .xlsx en .pptx.', 'Geen vragen meer bij de eerste keer openen.',
      ['intune'], ['std'], _std_meet('officebeleid'), _std_zet('officebeleid')),
    r('in_edgebeleid', I, 'Edge instellen', 'Aangemeld met het werkaccount en de favorietenbalk in beeld.', 'Edge zoekt overal met Google. Dat staat vast.',
      ['intune'], ['std'], _std_meet('edgebeleid'), _std_zet('edgebeleid')),
    r('in_hello', I, 'Windows Hello', 'Inloggen met gezicht, vinger of pincode.', 'Elke gebruiker stelt bij de volgende keer inloggen een pincode in.',
      ['intune'], ['std'], _std_meet('hello'), _std_zet('hello')),
    r('in_bitlocker', I, 'BitLocker', 'De schijf is versleuteld en de herstelsleutel staat in Entra ID.', 'Niets: versleutelen gebeurt op de achtergrond.',
      ['intune'], ['std'], _std_meet('bitlocker'), _std_zet('bitlocker')),
    r('naleving', I, 'Nalevingsbeleid Windows', 'Een computer voldoet alleen met BitLocker, Secure Boot, firewall, actieve virusscanner en een ondersteunde Windows-versie.',
      'Een computer die niet voldoet krijgt een melding en 3 dagen de tijd. Met "Alleen beheerde computers" verliest hij daarna de toegang.',
      ['intune'], ['cpol'], _naleving, _naleving_zet),
    r('asr', I, 'ASR-regels (standaard)', 'Regels tegen aanvalstechnieken: misbruik van stuurprogramma\'s, wachtwoorddiefstal en blijvende aanvallers worden geblokkeerd; de rest wordt eerst alleen vastgelegd.',
      'Niets merkbaar. Werkt alleen als Microsoft Defender de virusscanner is (niet met een andere virusscanner).', ['intune'], ['ep'], _asr_meet('standaard'), _asr_zet('standaard')),
    r('asr_streng', I, 'ASR-regels (streng)', 'Alle gangbare ASR-regels blokkeren: Office mag geen programma\'s starten of code injecteren, geen scripts uit mail of downloads, geen onbekende programma\'s van een USB-stick.',
      'Een oude macro of een add-in die programma\'s start, kan worden geblokkeerd. De medewerker ziet dan een melding van Windows-beveiliging.', ['intune'], ['ep'], _asr_meet('streng'), _asr_zet('streng')),
    r('antivirus', I, 'Microsoft Defender Antivirus', 'Realtimebeveiliging, gedragsbewaking, cloudbescherming (hoog), netwerkbescherming en blokkeren van ongewenste software.',
      'Niets merkbaar. Alleen bij klanten waar Microsoft Defender de virusscanner is (niet bij een andere virusscanner zoals Datto AV).', ['intune'], ['ep'], _av_meet, _av_zet),
]
PER_SLEUTEL = {x['key']: x for x in REGELS}


def meet(regel: dict, f: dict) -> tuple[str, str]:
    try:
        uit = regel['meet'](f)
    except Exception as e:  # noqa: BLE001 - één regel mag de rest niet stoppen
        log.info('Baseline-regel %s meten: %s', regel['key'], e)
        return 'onbekend', f'Meten mislukt: {str(e)[:150]}'
    return uit[0], uit[1]


_DEHYDRATED = re.compile(r'Enable-OrganizationCustomization|OrganizationCustomization|dehydrated', re.I)


def zet(regel: dict, c, keus: dict) -> str:
    """Een regel goed zetten. Weigert Exchange omdat de organisatie nog nooit is aangepast (Enable-OrganizationCustomization, eenmalig per klant),
    dan doet de app dat eerst en probeert het daarna opnieuw."""
    try:
        return regel['zet'](c, keus) or ''
    except ApiFout as e:
        if not _DEHYDRATED.search(str(e)):
            raise
    try:
        c.x.run('Enable-OrganizationCustomization')
        c.L('Exchange: de organisatie is klaargezet voor eigen instellingen (Enable-OrganizationCustomization, eenmalig).')
    except ApiFout as e:
        log.info('Enable-OrganizationCustomization: %s', e)   # al gedaan
    for i in range(4):
        time.sleep(10 + 10 * i)
        try:
            return regel['zet'](c, keus) or ''
        except ApiFout as e:
            if not _DEHYDRATED.search(str(e)):
                raise
    raise ApiFout('Exchange wordt bij deze klant voor het eerst klaargezet voor eigen instellingen. Dat kan bij Microsoft een paar uur duren; klik daarna opnieuw op Herstellen.')


def _samenvoegen(a: dict, b: dict) -> dict:
    for k, v in b.items():
        a[k] = _samenvoegen(a.get(k) or {}, v) if isinstance(v, dict) else v
    return a


def zet_authz_samen(regels: list[dict], c, keus: dict) -> dict:
    """v2.169.4: alle regels op het autorisatiebeleid (apps, tenants, gasten) in een wijziging; los na elkaar weigert Microsoft de helft.
    Geeft {regelsleutel: tekst of fout}. Wordt een van de waarden geweigerd, dan alsnog per regel, zodat de rest wel doorgaat."""
    uit, per = {}, {}
    for r in regels:
        if r['zet'] is None or 'authz' not in (r.get('bron') or []):
            continue
        try:
            with HC.authz_verzamel() as lijst:
                tekst = zet(r, c, keus)
            per[r['key']] = (tekst, lijst)
        except Exception as e:  # noqa: BLE001 - de rest gaat door
            uit[r['key']] = e

    def samen(sleutels) -> dict:
        body: dict = {}
        for k in sleutels:
            for b in per[k][1]:
                _samenvoegen(body, b)
        return body
    alles = samen(per)
    try:
        if alles:
            HC.authz_zet(c, alles, 45)
        uit.update({k: t for k, (t, _) in per.items()})
    except ApiFout as e:
        if isinstance(e, HC.RolOntbreekt) or HC.authz_druk(e) or len(per) < 2:
            uit.update({k: e for k in per})
            return uit
        log.info('Autorisatiebeleid in een keer geweigerd (%s); per onderdeel', str(e)[:200])
        for k, (t, _) in per.items():
            try:
                HC.authz_zet(c, samen([k]), 20)
                uit[k] = t
            except ApiFout as e2:
                uit[k] = e2
    return uit


def zet_of(samen: dict, regel: dict, c, keus: dict) -> str:
    """Uitkomst uit zet_authz_samen als de regel daarbij zat, anders gewoon zetten."""
    if regel['key'] not in samen:
        return zet(regel, c, keus)
    if isinstance(samen[regel['key']], Exception):
        raise samen[regel['key']]
    return samen[regel['key']]


def licentie_mist(regel: dict, k: dict) -> list[str]:
    return [x for x in regel['lic'] if not k.get(x)]
