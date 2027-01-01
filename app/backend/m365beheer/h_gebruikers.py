"""Gebruikers, licenties, MFA, nieuwe gebruiker, uit dienst en inactieve gebruikers."""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone

from . import common as C
from .clients import ApiFout, hashtabel, parallel
from .context import Ctx, api


@api('skus')
def skus(c: Ctx, b: dict) -> dict:
    return {'skus': C.licenties(c, vers=bool(b.get('fresh')))}


@api('users')
def users(c: Ctx, b: dict) -> dict:
    return {'users': C.gebruikers(c, vers=bool(b.get('fresh')))}


@api('shared.list')
def gedeeld(c: Ctx, b: dict) -> dict:
    return {'shared': C.gedeeld_lijst(c, vers=bool(b.get('fresh')))}


@api('user.get')
def user_get(c: Ctx, b: dict) -> dict:
    u = c.g.get(f"/users/{b['id']}?$select=id,displayName,givenName,surname,userPrincipalName,mail,jobTitle,department,officeLocation,"
                "mobilePhone,businessPhones,accountEnabled,usageLocation,assignedLicenses,licenseAssignmentStates,proxyAddresses,onPremisesSyncEnabled,userType")
    al = [{'addr': re.sub(r'(?i)^smtp:', '', p), 'primary': p.startswith('SMTP:')}
          for p in u.get('proxyAddresses') or [] if p.lower().startswith('smtp:')]
    states = u.get('licenseAssignmentStates') or []
    lic = []
    for l in u.get('assignedLicenses') or []:
        st = [s for s in states if s.get('skuId') == l['skuId']]
        lic.append({'sku': l['skuId'], 'direct': any(not s.get('assignedByGroup') for s in st) or not st})
    item = c.t._cache.get('users')   # wijkt de lijst af van wat er echt staat, dan deze gebruiker voortaan apart nalezen
    if item and any(x['id'] == u['id'] and x['on'] != (u.get('accountEnabled') is not False) for x in item[1]):
        C.gebruiker_gewijzigd(c.t.id, u['id'])
        c.t.weg('users')
    return {'id': u['id'], 'name': u.get('displayName') or '', 'given': u.get('givenName') or '', 'sur': u.get('surname') or '',
            'upn': u.get('userPrincipalName') or '', 'mail': u.get('mail') or '', 'title': u.get('jobTitle') or '',
            'dept': u.get('department') or '', 'office': u.get('officeLocation') or '', 'mobile': u.get('mobilePhone') or '',
            'phone': next(iter(u.get('businessPhones') or []), '') or '', 'on': u.get('accountEnabled') is not False, 'loc': u.get('usageLocation') or '', 'aliases': al, 'licenses': lic,
            'sync': bool(u.get('onPremisesSyncEnabled')), 'guest': u.get('userType') == 'Guest'}


@api('user.update')
def user_update(c: Ctx, b: dict) -> dict:
    kaart = {'name': 'displayName', 'given': 'givenName', 'sur': 'surname', 'title': 'jobTitle', 'dept': 'department',
             'office': 'officeLocation', 'mobile': 'mobilePhone'}
    p = {v: (str(b[k]).strip() or None) for k, v in kaart.items() if k in b}
    if p.get('displayName') is None:
        p.pop('displayName', None)  # weergavenaam mag niet leeg
    if 'phone' in b:   # vast nummer: Microsoft bewaart er precies een, als lijst
        vast = str(b['phone'] or '').strip()
        p['businessPhones'] = [vast] if vast else []
    if b.get('upn'):
        p['userPrincipalName'] = str(b['upn']).strip()
    if not p:
        return {}
    try:
        c.g.patch(f"/users/{b['id']}", p)
    except ApiFout as e:
        raise C.uitleg_ad(e) from e
    c.L('Gegevens opgeslagen.')
    return {}


@api('user.block')
def user_block(c: Ctx, b: dict) -> dict:
    blok = bool(b.get('blocked'))
    try:
        c.g.patch(f"/users/{b['id']}", {'accountEnabled': not blok})
    except ApiFout as e:
        raise C.uitleg_ad(e) from e
    if blok:
        C.intrekken(c, b['id'])
    c.L('Aanmelden geblokkeerd en sessies ingetrokken.' if blok else 'Aanmelden weer toegestaan.')
    return {}


@api('user.revoke')
def user_revoke(c: Ctx, b: dict) -> dict:
    C.intrekken(c, b['id'])
    c.L('Alle sessies afgemeld: de gebruiker moet opnieuw inloggen.')
    return {}


def wachtwoord_zetten(g, uid: str, body: dict) -> None:
    """Wachtwoord wijzigen via Graph; een weigering van Microsoft in gewone taal (ook voor de bulkactie)."""
    try:
        g.patch(f'/users/{uid}', body)
    except ApiFout as e:
        t = str(e)
        if re.search(r'on-premises|dirsync|directory sync|synchroni[sz]ed|writeback', t, re.I):
            raise ApiFout('Het wachtwoord van dit account wordt beheerd in de Active Directory van de klant (eigen server). Wijzig het daar. '
                          f'Via Microsoft 365 kan het alleen als de klant wachtwoord terugschrijven (password writeback) heeft. (Microsoft meldt: {t})', e.status) from e
        if re.search(r'federat', t, re.I):
            raise ApiFout(f'Deze gebruiker logt in via een ander aanmeldsysteem (federatie). Wijzig het wachtwoord daar. (Microsoft meldt: {t})', e.status) from e
        if re.search(r'complexity|banned|too weak|does not comply|previously used|password history', t, re.I):
            raise ApiFout('Microsoft vindt dit wachtwoord te zwak of te voorspelbaar, of het is al eens gebruikt. Kies een ander wachtwoord of laat de app er een maken. '
                          f'(Microsoft meldt: {t})', e.status) from e
        if e.status == 403 or '403' in t or 'Insufficient privileges' in t:
            raise ApiFout('Microsoft weigert het wachtwoord te wijzigen. Bij een beheerder (bijv. Global Administrator) mag dat alleen met de rol '
                          'Privileged Authentication Administrator; anders ontbreekt de GDAP-rol User Administrator / Password Administrator.', e.status) from e
        raise


@api('user.password')
def user_password(c: Ctx, b: dict) -> dict:
    """{id, password?, force, revoke, noExpire}: nieuw wachtwoord voor één gebruiker. Zonder wachtwoord maakt de app er een.
    force=False = de gebruiker hoeft het niet te wijzigen bij de volgende aanmelding; noExpire = wachtwoord verloopt niet."""
    from .h_gebruikers_bulk import wachtwoord
    ww = str(b.get('password') or '') or wachtwoord()
    if len(ww) < 8:
        raise ApiFout('Het wachtwoord moet minimaal 8 tekens hebben.')
    soorten = sum(bool(re.search(p, ww)) for p in (r'[a-z]', r'[A-Z]', r'[0-9]', r'[^A-Za-z0-9]'))
    if soorten < 3:
        raise ApiFout('Microsoft eist minimaal 3 van de 4: kleine letter, hoofdletter, cijfer, leesteken.')
    body: dict = {'passwordProfile': {'password': ww, 'forceChangePasswordNextSignIn': bool(b.get('force', True))}}
    if b.get('noExpire'):   # alleen aanzetten; bestaand beleid nooit wissen
        body['passwordPolicies'] = 'DisablePasswordExpiration'
    wachtwoord_zetten(c.g, b['id'], body)
    if b.get('revoke'):
        C.intrekken(c, b['id'])
    c.L(f"Wachtwoord opnieuw ingesteld{'' if b.get('force', True) else ' (hoeft niet gewijzigd te worden)'}{'; sessies afgemeld' if b.get('revoke') else ''}.")
    return {'password': ww}


_POSTVAK = {'UserMailbox', 'SharedMailbox', 'RoomMailbox', 'EquipmentMailbox'}
_SOORT = {'UserMailbox': 'postvak', 'SharedMailbox': 'gedeeld postvak', 'RoomMailbox': 'ruimte', 'EquipmentMailbox': 'apparatuur', 'GroupMailbox': 'Microsoft 365-groep',
          'MailUniversalDistributionGroup': 'distributielijst', 'MailUniversalSecurityGroup': 'beveiligingsgroep', 'MailContact': 'contactpersoon', 'MailUser': 'e-mailgebruiker', 'GuestMailUser': 'gast'}


def _adres_bij(c: Ctx, adres: str) -> dict | None:
    """Wie heeft dit e-mailadres nu? None = niet te vinden."""
    try:
        r = c.x.een('Get-Recipient', Identity=adres)
    except ApiFout:
        return None
    if not r:
        return None
    soort = str(r.get('RecipientTypeDetails') or '')
    adressen = [str(x) for x in r.get('EmailAddresses') or []]
    if not any(x.lower() == f'smtp:{adres}' for x in adressen):
        return None
    primair = any(x == f'SMTP:{x[5:]}' and x[5:].lower() == adres for x in adressen)
    rest = [x[5:] for x in adressen if x.lower().startswith('smtp:') and x[5:].lower() != adres]
    rest.sort(key=lambda x: (x.lower().endswith('.onmicrosoft.com'), x.lower()))
    uid = str(r.get('ExternalDirectoryObjectId') or '')
    uit = {'id': uid, 'name': r.get('DisplayName') or '', 'kind': _SOORT.get(soort, soort), 'primary': primair, 'next': rest[0] if rest else '', 'upn': '', 'on': None, 'can': soort in _POSTVAK, 'why': ''}
    if not uit['can']:
        uit['why'] = 'Haal het adres daar eerst zelf weg.'
        return uit
    u = c.g.get(f'/users/{uid}?$select=id,userPrincipalName,accountEnabled,onPremisesSyncEnabled')
    uit.update(upn=u.get('userPrincipalName') or '', on=u.get('accountEnabled') is not False)
    if u.get('onPremisesSyncEnabled'):
        uit.update(can=False, why='Dit account komt uit de eigen server van de klant (Active Directory). Haal het adres daar weg.')
    elif uit['upn'].lower() == adres and uit['on'] and soort == 'UserMailbox':
        uit.update(can=False, why='Het is de inlognaam van een actieve gebruiker. Wijzig eerst die inlognaam.')
    elif primair and not rest:
        uit.update(can=False, why='Het is daar het enige adres. Geef dat postvak eerst een ander adres.')
    uit['login'] = uit['upn'].lower() == adres   # de inlognaam moet dan ook anders
    return uit


def _alias_verplaatsen(c: Ctx, upn: str, adres: str) -> None:
    """Adres weghalen bij wie het heeft en bij deze gebruiker zetten. Lukt het laatste niet, dan gaat het terug."""
    bij = _adres_bij(c, adres)
    if not bij:
        raise ApiFout(f'Het is niet te vinden wie {adres} nu heeft. Zoek het op in het Exchange-beheercentrum (ook bij verwijderde postvakken).')
    if not bij['can']:
        raise ApiFout(f"Het adres {adres} kan niet worden weggehaald bij {bij['name']}. {bij['why']}")
    if bij['login']:
        domein = next((d['id'] for d in c.t.domeinen if str(d['id']).lower().endswith('.onmicrosoft.com') and '.mail.' not in str(d['id']).lower()), '')
        if not domein:
            raise ApiFout('Het onmicrosoft.com-domein van deze klant is niet gevonden, dus de inlognaam is niet te wijzigen.')
        nieuw = f"{adres.split('@')[0]}.{bij['id'][:4]}@{domein}"
        c.g.patch(f"/users/{bij['id']}", {'userPrincipalName': nieuw})
        C.gebruiker_gewijzigd(c.t.id, bij['id'])
        c.L(f"Inlognaam van {bij['name']} is nu {nieuw}.")
    if bij['primary']:
        c.x.run('Set-Mailbox', Identity=bij['id'], WindowsEmailAddress=bij['next'] or nieuw)
        c.L(f"{bij['name']} heeft nu {bij['next'] or nieuw} als primair adres.")
    c.x.run('Set-Mailbox', Identity=bij['id'], EmailAddresses=hashtabel(Remove=f'smtp:{adres}'))
    c.L(f"{adres} weggehaald bij {bij['name']}.")
    for poging in range(8):   # Exchange geeft een adres niet altijd direct vrij
        try:
            c.x.run('Set-Mailbox', Identity=upn, EmailAddresses=hashtabel(Add=f'smtp:{adres}'))
            return
        except ApiFout as e:
            if poging == 7 or 'al in gebruik' not in str(e):
                try:
                    c.x.run('Set-Mailbox', Identity=bij['id'], EmailAddresses=hashtabel(Add=f'smtp:{adres}'))
                    terug = f"Het adres staat weer bij {bij['name']}."
                except ApiFout:
                    terug = f"LET OP: het adres staat nu bij niemand, ook niet meer bij {bij['name']}. Probeer het over een paar minuten opnieuw toe te voegen."
                raise ApiFout(f'Toevoegen lukte niet: {e} {terug}') from e
            time.sleep(WACHT_ADRES)


WACHT_ADRES = 5


@api('user.alias')
def user_alias(c: Ctx, b: dict) -> dict:
    """{upn, action: add|remove|primary|move, alias}. Is een adres bij add al bezet, dan geen fout maar {conflict: wie het heeft}; met move
    gaat het adres daar weg en naar deze gebruiker."""
    a = str(b.get('alias') or '').strip().lower()
    upn = b['upn']
    actie = b.get('action')
    if actie == 'add':
        try:
            c.x.run('Set-Mailbox', Identity=upn, EmailAddresses=hashtabel(Add=f'smtp:{a}'))
        except ApiFout as e:
            bij = _adres_bij(c, a) if 'al in gebruik' in str(e) or 'Invalid Operation' in str(e) else None
            if not bij:
                raise
            return {'conflict': {'alias': a, **bij}}
        c.L(f'Alias {a} toegevoegd.')
    elif actie == 'move':
        _alias_verplaatsen(c, upn, a)
        c.L(f'Alias {a} toegevoegd.')
    elif actie == 'remove':
        c.x.run('Set-Mailbox', Identity=upn, EmailAddresses=hashtabel(Remove=f'smtp:{a}'))
        c.L(f'Alias {a} verwijderd.')
    elif actie == 'primary':
        c.x.run('Set-Mailbox', Identity=upn, WindowsEmailAddress=a)
        c.L(f'{a} is nu het primaire e-mailadres.')
    return {}


MFA_PAD = {
    'microsoftAuthenticatorAuthenticationMethod': 'microsoftAuthenticatorMethods', 'phoneAuthenticationMethod': 'phoneMethods',
    'softwareOathAuthenticationMethod': 'softwareOathMethods', 'fido2AuthenticationMethod': 'fido2Methods',
    'windowsHelloForBusinessAuthenticationMethod': 'windowsHelloForBusinessMethods',
    'temporaryAccessPassAuthenticationMethod': 'temporaryAccessPassMethods', 'emailAuthenticationMethod': 'emailMethods',
    'platformCredentialAuthenticationMethod': 'platformCredentialMethods', 'hardwareOathAuthenticationMethod': 'hardwareOathMethods',
}


def _mfa(c: Ctx, uid: str) -> list[dict]:
    uit = []
    for m in c.g.get(f'/users/{uid}/authentication/methods').get('value', []):
        t = str(m.get('@odata.type', '')).replace('#microsoft.graph.', '')
        if t == 'passwordAuthenticationMethod':
            continue
        dn = f" ({m['displayName']})" if m.get('displayName') else ''
        naam = {
            'microsoftAuthenticatorAuthenticationMethod': 'Microsoft Authenticator-app' + dn,
            'phoneAuthenticationMethod': 'Telefoon (sms/bellen): ' + str(m.get('phoneNumber') or ''),
            'softwareOathAuthenticationMethod': 'Authenticator-app met code (OATH)',
            'fido2AuthenticationMethod': 'Beveiligingssleutel (FIDO2)' + dn,
            'windowsHelloForBusinessAuthenticationMethod': 'Windows Hello for Business' + dn,
            'temporaryAccessPassAuthenticationMethod': 'Tijdelijke toegangspas',
            'emailAuthenticationMethod': 'E-mail: ' + str(m.get('emailAddress') or ''),
            'platformCredentialAuthenticationMethod': 'Aanmelden met de Mac (Platform SSO)' + dn,
            'hardwareOathAuthenticationMethod': 'Codesleutel (hardware-token)' + dn,
            'externalAuthenticationMethod': 'Externe MFA-dienst' + dn,
            'qrCodePinAuthenticationMethod': 'QR-code met pincode',
            'x509CertificateAuthenticationMethod': 'Certificaat' + dn,
        }.get(t, t)
        uit.append({'id': m['id'], 'type': t, 'name': naam, 'supported': t in MFA_PAD})
    return uit


@api('user.mfa')
def user_mfa(c: Ctx, b: dict) -> dict:
    return {'methods': _mfa(c, b['id'])}


@api('user.mfareset')
def user_mfareset(c: Ctx, b: dict) -> dict:
    alle = _mfa(c, b['id'])
    ids = b.get('ids')
    doel = [m for m in alle if m['id'] in ids] if ids else alle
    fout = 0
    over: list[str] = []
    for m in doel:
        if not m['supported']:
            c.L(f"Overgeslagen (niet te verwijderen via dit scherm): {m['name']}")
            over.append(m['name'])
            continue
        try:
            c.g.delete(f"/users/{b['id']}/authentication/{MFA_PAD[m['type']]}/{m['id']}")
            c.L(f"Verwijderd: {m['name']}")
        except ApiFout as e:
            fout += 1
            c.L(f"FOUT bij {m['name']}: {e}")
    if b.get('revoke'):
        try:
            C.intrekken(c, b['id'])
            c.L('Alle aanmeldsessies ingetrokken: de gebruiker moet opnieuw inloggen en MFA opnieuw instellen.')
        except ApiFout as e:
            c.L(f'FOUT bij sessies intrekken: {e}')
    if not doel:
        c.L('Er waren geen MFA-methoden geregistreerd.')
    return {'failed': fout, 'skipped': over}


def _datum(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace('Z', '+00:00'))
    except ValueError:
        return None


def _inactief(c: Ctx, dagen: int) -> dict:
    nu = datetime.now(timezone.utc)
    grens = nu - timedelta(days=dagen)
    g = c.g

    def beheerders_ophalen() -> set[str]:
        rollen = g.get('/directoryRoles?$select=id').get('value', [])
        r = parallel({x['id']: (lambda rid=x['id']: g.all(f'/directoryRoles/{rid}/members?$select=id')) for x in rollen})
        if any(isinstance(v, Exception) for v in r.values()):
            raise ApiFout('rollen')
        return {m['id'] for leden in r.values() for m in leden}

    def postvakken() -> set[str]:
        if not c.exo_ok:
            raise ApiFout('geen exchange')
        return {str(mb.get('ExternalDirectoryObjectId') or '')
                for mb in c.x.run('Get-Mailbox', RecipientTypeDetails=['SharedMailbox', 'RoomMailbox', 'EquipmentMailbox'], ResultSize='Unlimited')}

    # Alles tegelijk ophalen (dit gebeurde eerder na elkaar)
    r = parallel({
        'alle': lambda: g.all('/users?$select=id,displayName,userPrincipalName,accountEnabled,userType,assignedLicenses,createdDateTime,'
                              'signInActivity,externalUserState,onPremisesSyncEnabled&$top=500'),
        'eigen': lambda: g.get('/me?$select=id').get('id', ''),   # via GDAP bestaat je eigen account niet in de klant-tenant
        'beheer': beheerders_ophalen,
        'postvak': postvakken,
    })
    if isinstance(r['alle'], Exception):
        raise ApiFout(f"Inlogdatums ophalen is niet gelukt: {r['alle']} - Dit vraagt Entra ID P1 (zit in Microsoft 365 Business Premium) "
                      'en een rol die inloggegevens mag lezen (bijv. Reports Reader of Global Reader).')
    alle = r['alle']
    eigen = '' if isinstance(r['eigen'], Exception) else r['eigen']
    rol_check = not isinstance(r['beheer'], Exception)
    beheerders = r['beheer'] if rol_check else set()
    mb_check = not isinstance(r['postvak'], Exception)
    postvak = r['postvak'] if mb_check else set()
    lic, leden, gasten = [], [], []
    for u in alle:
        sa = u.get('signInActivity') or {}
        data = [d for d in (_datum(sa.get(k)) for k in ('lastSignInDateTime', 'lastNonInteractiveSignInDateTime', 'lastSuccessfulSignInDateTime')) if d]
        laatst = max(data) if data else None
        aangemaakt = _datum(u.get('createdDateTime'))
        ref = laatst or aangemaakt
        if not ref or ref >= grens:
            continue
        uid = u['id']
        gast = u.get('userType') == 'Guest'
        licenties = [x['skuId'] for x in u.get('assignedLicenses') or []]
        reden = ''
        if uid == eigen:
            reden = 'Dit is je eigen account'
        elif uid in beheerders:
            reden = 'Heeft een beheerdersrol'
        elif u.get('onPremisesSyncEnabled'):
            reden = 'Komt van de on-premises AD (daar verwijderen)'
        elif not gast and not licenties and uid in postvak:
            reden = 'Gedeeld postvak of ruimte/apparaat'
        elif not gast and not licenties and not mb_check:
            reden = 'Exchange niet verbonden: kan gedeelde postvakken niet uitsluiten'
        item = {'id': uid, 'name': u.get('displayName') or '', 'upn': u.get('userPrincipalName') or '', 'on': u.get('accountEnabled') is not False,
                'last': laatst.strftime('%Y-%m-%d') if laatst else '', 'created': aangemaakt.strftime('%Y-%m-%d') if aangemaakt else '',
                'days': (nu - ref).days, 'never': laatst is None, 'lic': licenties, 'guest': gast, 'reason': reden,
                'pending': u.get('externalUserState') == 'PendingAcceptance'}
        (gasten if gast else lic if licenties else leden).append(item)
    srt = lambda l: sorted(l, key=lambda x: -x['days'])
    return {'licensed': srt(lic), 'members': srt(leden), 'guests': srt(gasten), 'mbCheck': mb_check, 'roleCheck': rol_check,
            'total': len(alle), 'days': dagen}


@api('inactive')
def inactive(c: Ctx, b: dict) -> dict:
    return _inactief(c, int(b.get('days') or 90))


@api('inactive.delete')
def inactive_delete(c: Ctx, b: dict) -> dict:
    d = int(b.get('days') or 90)
    if d < 30:
        raise ApiFout('Kies minimaal 30 dagen.')
    r = _inactief(c, d)
    soort = b.get('kind')
    if soort not in ('members', 'guests'):
        raise ApiFout('Onbekende soort.')
    toegestaan = {x['id']: x for x in r[soort] if not x['reason']}
    ok = fout = 0
    for uid in b.get('ids') or []:
        x = toegestaan.get(uid)
        if not x:
            c.L(f'Overgeslagen (geen kandidaat meer of beschermd): {uid}')
            continue
        try:
            c.g.delete(f'/users/{uid}')
            ok += 1
            c.L(f"Verwijderd: {x['name']} ({x['upn']})")
        except ApiFout as e:
            fout += 1
            c.L(f"FOUT bij {x['upn']}: {e}")
    c.L(f'{ok} verwijderd, {fout} mislukt.')
    return {'deleted': ok, 'failed': fout}


@api('user.license')
def user_license(c: Ctx, b: dict) -> dict:
    C.gebruikslocatie(c, b['id'])
    add = [{'skuId': s, 'disabledPlans': []} for s in b.get('add') or [] if s]
    rem = [s for s in b.get('remove') or [] if s]
    try:
        c.g.post(f"/users/{b['id']}/assignLicense", {'addLicenses': add, 'removeLicenses': rem})
    except ApiFout as e:
        raise C.uitleg_licentie(e) from e
    c.L(f'Licenties bijgewerkt (+{len(add)} / -{len(rem)}).')
    return {}


def _lid_van(c: Ctx, uid: str) -> set[str]:
    return {m['id'] for m in c.g.all(f'/users/{uid}/memberOf?$select=id&$top=999')}


@api('user.groups')
def user_groups(c: Ctx, b: dict) -> dict:
    r = parallel({'alle': lambda: C.groepen(c), 'mijn': lambda: _lid_van(c, b['id'])})
    for v in r.values():
        if isinstance(v, Exception):
            raise v
    return {'groups': [g for g in r['alle'] if g['id'] in r['mijn']], 'all': r['alle']}


@api('user.group')
def user_group(c: Ctx, b: dict) -> dict:
    g = next((x for x in C.groepen(c) if x['id'] == b.get('groupId')), None)
    if not g:
        raise ApiFout('Groep niet gevonden.')
    u = C.gebruiker(c, b['userId'])
    if b.get('action') == 'add':
        C.lid_toevoegen(c, g['type'], g['id'], g['mail'], u)
        c.L(f"Toegevoegd aan {g['name']}.")
    else:
        C.lid_verwijderen(c, g['type'], g['id'], g['mail'], u)
        c.L(f"Verwijderd uit {g['name']}.")
    return {}


@api('user.sharedscan')
def user_sharedscan(c: Ctx, b: dict) -> dict:
    """Op welke gedeelde postvakken heeft deze gebruiker rechten? Uit de rechtenkaart van de klant
    (eenmalig opgehaald voor alle postvakken), dus voor elke volgende gebruiker direct klaar."""
    upn = str(b['upn']).lower()
    kaart = C.rechtenkaart(c, vers=bool(b.get('fresh')))
    mails = b.get('mailboxes') or [m['mail'] for m in C.gedeeld_lijst(c)]
    res = []
    for mail in mails:
        r = kaart.get(str(mail).lower()) or {}
        res.append({'mail': mail, 'full': upn in r.get('full', ()), 'send': upn in r.get('send', ()),
                    **({'fout': True} if r.get('fout') else {})})   # fout = de rechten van dit postvak waren niet te lezen
    return {'results': res}


@api('user.sharedset')
def user_sharedset(c: Ctx, b: dict) -> dict:
    full, send = bool(b.get('full')), bool(b.get('send'))
    if b.get('action') == 'add':
        C.gedeeld_rechten(c, b['mailbox'], b['upn'], full, send, bool(b.get('auto')))
        C.rechten_bijwerken(c, b['mailbox'], b['upn'], full, send, erbij=True)
        c.L(f"Rechten ingesteld op {b['mailbox']}.")
    else:
        x = c.x
        taken = {}
        if full:
            taken['f'] = lambda: x.run('Remove-MailboxPermission', Identity=b['mailbox'], User=b['upn'], AccessRights=['FullAccess'], InheritanceType='All', Confirm=False)
        if send:
            taken['s'] = lambda: x.run('Remove-RecipientPermission', Identity=b['mailbox'], Trustee=b['upn'], AccessRights=['SendAs'], Confirm=False)
        fouten = [r for r in parallel(taken).values() if isinstance(r, Exception)]
        if fouten:
            raise fouten[0]
        C.rechten_bijwerken(c, b['mailbox'], b['upn'], full, send, erbij=False)
        c.L(f"Rechten verwijderd van {b['mailbox']}.")
    return {}


@api('user.create')
def user_create(c: Ctx, b: dict) -> dict:
    upn = f"{b['alias']}@{b['domain']}".lower()
    if c.g.get(f"/users?$filter=userPrincipalName eq '{upn.replace(chr(39), chr(39) * 2)}'&$select=id").get('value'):
        raise ApiFout(f'Er bestaat al een gebruiker met adres {upn}.')
    problemen: list[str] = []
    p = {'accountEnabled': True, 'displayName': b['name'], 'givenName': b['given'], 'surname': b['sur'], 'userPrincipalName': upn,
         'mailNickname': b['alias'], 'usageLocation': b.get('loc') or 'NL',
         'passwordProfile': {'password': b['password'], 'forceChangePasswordNextSignIn': bool(b.get('force'))}}
    for k, v in (('title', 'jobTitle'), ('dept', 'department'), ('office', 'officeLocation'), ('mobile', 'mobilePhone')):
        if b.get(k):
            p[v] = b[k]
    if str(b.get('phone') or '').strip():   # vast nummer: Microsoft bewaart er precies een, als lijst
        p['businessPhones'] = [str(b['phone']).strip()[:60]]
    if str(b.get('dagen') or '').strip():   # werkdagen voor de e-mailhandtekening: eigen veld van deze klant (h_handtekening.dagen_veld)
        from .h_handtekening import _nr, dagen_tekst
        if _nr(b.get('dagenVeld')) and dagen_tekst(b['dagen']):
            p['onPremisesExtensionAttributes'] = {f"extensionAttribute{_nr(b['dagenVeld'])}": dagen_tekst(b['dagen'])}
    # M11: groepen ophalen vóór het aanmaken; mislukt dat, dan is er nog geen half account (opnieuw proberen gaf 'bestaat al')
    gr = {g['id']: g for g in C.groepen(c, vers=not b.get('bulk'))} if b.get('groups') else {}   # bij bulk: groepenlijst uit de cache
    skus = [s for s in (b.get('skus') or ([b['sku']] if b.get('sku') else [])) if s]
    nieuw = c.g.post('/users', p)
    c.L(f'Gebruiker {upn} aangemaakt.')
    from .h_inlog import nieuw_m365   # meteen op het ticket, niet pas na het wachten op het postvak
    inlog = nieuw_m365(c, upn, b, len(skus))
    gedaan = {'account'}
    try:   # M11: wat na het aanmaken misgaat komt als probleem in het resultaat; het account bestaat dan al
        gedaan |= _na_aanmaken(c, b, upn, nieuw, gr, skus, problemen)
    except Exception as e:  # noqa: BLE001
        c.L(f'FOUT na het aanmaken: {e}')
        problemen.append(f'Gestopt na het aanmaken van het account: {e}. Het account bestaat; maak de rest af via Gebruikers beheren.')
    # M6: 'gedaan' = de stappen van de afvinklijst die helemaal gelukt zijn; licFout = de gekozen licentie(s) niet (allemaal) toegewezen
    return {'upn': upn, 'id': nieuw['id'], 'problems': problemen, 'inlog': inlog, 'gedaan': sorted(gedaan), 'licFout': not skus or 'licentie' not in gedaan}


def _na_aanmaken(c: Ctx, b: dict, upn: str, nieuw: dict, gr: dict, skus: list[str], problemen: list[str]) -> set:
    """Licenties, groepen en gedeelde postvakken na het aanmaken van het account. Geeft de afvinklijst-sleutels van wat helemaal gelukt is."""
    gedaan: set = set()
    u = {'id': nieuw['id'], 'userPrincipalName': upn}
    gelukt: list[str] = []
    if skus:
        try:
            namen = {x['id']: x['name'] for x in C.licenties(c)}
        except ApiFout:
            namen = {}
        for s in skus:   # M9: per licentie, zodat een licentie zonder vrije plek de andere niet tegenhoudt
            try:
                c.g.post(f"/users/{nieuw['id']}/assignLicense", {'addLicenses': [{'skuId': s, 'disabledPlans': []}], 'removeLicenses': []})
                gelukt.append(s)
            except ApiFout as e0:
                e = C.uitleg_licentie(e0)
                c.L(f'FOUT licentie {namen.get(s, s)}: {e}')
                problemen.append(f'Licentie {namen.get(s, s)}: {e}')
        if gelukt:
            c.L(f'{len(gelukt)} licentie(s) toegewezen.')
        if len(gelukt) == len(skus):
            gedaan.add('licentie')
    heeft_lic = bool(gelukt)
    groep_fout = postvak_fout = False
    wacht = []
    for gid in b.get('groups') or []:
        g = gr.get(gid)
        if not g:
            groep_fout = True
            problemen.append('Een gekozen groep bestaat niet meer en is overgeslagen.')
            continue
        if g['type'] in ('M365', 'Beveiliging'):
            try:
                C.lid_toevoegen(c, g['type'], g['id'], g['mail'], u)
                c.L(f"Toegevoegd aan {g['name']}.")
            except ApiFout as e:
                c.L(f"FOUT groep {g['name']}: {e}")
                problemen.append(f"Groep {g['name']}: {e}")
                groep_fout = True
        else:
            wacht.append(g)
    smb = list(b.get('shared') or [])
    try:
        postvak = {x['id'] for x in C.licenties(c) if x.get('mailbox')}
        heeft_mail = heeft_lic and any(s in postvak for s in gelukt)
    except ApiFout:
        heeft_mail = heeft_lic
    if (wacht or smb) and heeft_lic and not heeft_mail:   # bijv. alleen een Cloud PC- of Copilot-licentie: er komt nooit een postvak
        c.L('Geen postvak: de gekozen licentie bevat geen Exchange. Distributielijsten en gedeelde postvakken overgeslagen.')
        reden = 'overgeslagen, de gekozen licentie bevat geen Exchange-postvak (nodig: bijv. Exchange Online, Business Basic/Standard/Premium, E3/E5, A1/A3)'
        problemen += [f"{g['name']}: {reden}" for g in wacht] + [f'Gedeeld postvak {sm}: {reden}' for sm in smb]
        groep_fout, postvak_fout = groep_fout or bool(wacht), postvak_fout or bool(smb)
        wacht, smb = [], []
    if wacht or smb:
        if heeft_lic and c.exo_ok:
            c.L('Wachten tot het postvak bestaat (Microsoft maakt het aan na de licentie; meestal 1 tot 5 minuten, hooguit 10)...')
            if C.wacht_op_mailbox(c, upn):
                for g in wacht:
                    try:
                        C.lid_toevoegen(c, g['type'], g['id'], g['mail'], u)
                        c.L(f"Toegevoegd aan {g['name']}.")
                    except ApiFout as e:
                        c.L(f"FOUT {g['name']}: {e}")
                        problemen.append(f"Groep {g['name']}: {e}")
                        groep_fout = True
                for sm in smb:
                    try:
                        rr = (b.get('sharedRights') or {}).get(sm) or {}   # per postvak (bij kopiëren van een medewerker)
                        C.gedeeld_rechten(c, sm, upn, bool(rr.get('full', b.get('full'))), bool(rr.get('send', b.get('send'))), bool(b.get('auto')))
                        C.rechten_bijwerken(c, sm, upn, bool(rr.get('full', b.get('full'))), bool(rr.get('send', b.get('send'))), erbij=True)
                        c.L(f'Rechten op {sm} ingesteld.')
                    except ApiFout as e:
                        c.L(f'FOUT {sm}: {e}')
                        problemen.append(f'Gedeeld postvak {sm}: {e}')
                        postvak_fout = True
            else:
                c.L('Het postvak bestaat na 10 minuten nog niet; de gebruiker is wel aangemaakt.')
                problemen += [f"{g['name']}: nog niet toegevoegd, het postvak bestond na 10 minuten nog niet (later toevoegen via Gebruikers beheren)" for g in wacht] + [f'Gedeeld postvak {sm}: nog niet toegevoegd, het postvak bestond na 10 minuten nog niet (later toevoegen via Gebruikers beheren)' for sm in smb]
                groep_fout, postvak_fout = groep_fout or bool(wacht), postvak_fout or bool(smb)
        else:
            problemen += [f"Overgeslagen (geen mailbox/Exchange): {g['name']}" for g in wacht] + [f'Overgeslagen (geen mailbox/Exchange): {sm}' for sm in smb]
            groep_fout, postvak_fout = groep_fout or bool(wacht), postvak_fout or bool(smb)
    if b.get('groups') and not groep_fout:
        gedaan.add('groepen')
    if b.get('shared') and not postvak_fout:
        gedaan.add('postvakken')
    return gedaan


def _bytes(tekst: str) -> float:
    m = re.search(r'\(([\d,.\s]+) bytes\)', tekst)
    return float(re.sub(r'\D', '', m.group(1))) if m else 0


@api('offboard')
def offboard(c: Ctx, b: dict) -> dict:
    """Uit dienst. De toegang gaat er als eerste af (blokkeren, sessies); daarna pas postvak, naam, groepen en licenties. Elke stap staat op zich:
    mislukt er een, dan gaan de andere door en staat in 'problems' wat er nog open is. Alleen als er niets lukte is het een fout."""
    u = c.g.get(f"/users/{b['id']}?$select=id,displayName,userPrincipalName,assignedLicenses,licenseAssignmentStates")
    upn = u['userPrincipalName']
    naam = u.get('displayName') or upn
    problemen: list[str] = []   # M11: wat niet (helemaal) lukte, voor het scherm
    gedaan: list[str] = []      # M11: wat al gedaan is, ook als een latere stap misgaat
    sleutels: set = set()       # M6: afvinklijst-sleutels van wat helemaal gelukt is

    def mislukt(stap: str, e: Exception | str) -> None:
        c.L(f'FOUT bij {stap}: {e}')
        problemen.append(f'{stap[0].upper()}{stap[1:]}: {e}')

    if b.get('shared') and not b.get('force'):   # de vraag komt voordat er iets gewijzigd is
        try:
            st = c.x.een('Get-MailboxStatistics', Identity=upn) or {}
            if _bytes(str(st.get('TotalItemSize', ''))) > 50 * 1024 ** 3:
                return {'confirm': 'Het postvak is groter dan 50 GB. Een gedeeld postvak boven 50 GB heeft een licentie nodig. Toch doorgaan?'}
        except Exception as e:  # noqa: BLE001 - geen postvak of Exchange even niet bereikbaar: dat mag het blokkeren niet tegenhouden
            c.L(f'De grootte van het postvak is niet te lezen: {e}')

    if b.get('block'):
        try:
            c.g.patch(f"/users/{u['id']}", {'accountEnabled': False})
            c.L('Aanmelden geblokkeerd.')
            gedaan.append('aanmelden geblokkeerd')
            sleutels.add('blokkeren')
        except ApiFout as e:
            mislukt('aanmelden blokkeren', C.uitleg_ad(e))
    afgemeld = False
    if b.get('block') or b.get('revoke'):
        try:
            C.intrekken(c, u['id'])
            c.L('Alle sessies afgemeld: de gebruiker moet opnieuw inloggen.')
            gedaan.append('alle sessies afgemeld')
            afgemeld = True   # M6: de stap 'sessies afgemeld en wachtwoord gewijzigd' is pas klaar na een nieuw wachtwoord (M16)
        except ApiFout as e:
            mislukt('sessies afmelden', e)

    postvak_open = False   # omzetten mislukt: dan blijft de licentie staan, anders is het postvak na 30 dagen weg
    if b.get('shared'):
        try:
            c.x.run('Set-Mailbox', Identity=upn, Type='Shared')
            c.L('Postvak is nu een gedeeld postvak.')
            gedaan.append('postvak omgezet naar gedeeld postvak')
            toegang_ok = True
            for a in b.get('access') or []:
                try:
                    C.gedeeld_rechten(c, upn, str(a), bool(b.get('full')), bool(b.get('send')), bool(b.get('auto')))
                    c.L(f'Toegang gegeven aan {a}.')
                except ApiFout as e:
                    c.L(f'FOUT toegang {a}: {e}')
                    problemen.append(f'Toegang tot het postvak voor {a}: {e}')
                    toegang_ok = False
            if toegang_ok:
                sleutels.add('postvak')
        except ApiFout as e:
            if C.GEEN_POSTVAK.search(str(e)):
                c.L('Deze medewerker heeft geen postvak in Exchange Online; er is niets om te zetten.')
                problemen.append('Postvak omzetten: deze medewerker heeft geen postvak in Exchange Online, er is dus geen gedeeld postvak gemaakt.')
            else:
                postvak_open = True
                mislukt('postvak omzetten naar gedeeld postvak', e)

    if b.get('rename'):
        voor = str(b['rename'])
        if naam.startswith(voor.strip()):
            c.L('De naam heeft deze tekst al, niet opnieuw hernoemd.')
        else:
            nieuw = (voor + naam).strip()
            try:
                c.g.patch(f"/users/{u['id']}", {'displayName': nieuw})
                c.L(f'Naam gewijzigd naar: {nieuw}')
                gedaan.append('naam gewijzigd')
            except ApiFout as e:
                mislukt('naam wijzigen', C.uitleg_ad(e))

    staat = u.get('licenseAssignmentStates') or []
    via_groep = {s['assignedByGroup']: set() for s in staat if s.get('assignedByGroup')}
    for s in staat:
        if s.get('assignedByGroup'):
            via_groep[s['assignedByGroup']].add(s['skuId'])
    uit_groep: set = set()   # groepen waar de gebruiker uit gehaald is
    if b.get('groups'):
        try:
            gr = {g['id']: g for g in C.groepen(c, vers=True)}
            groep_ok = True
            for gid in _lid_van(c, u['id']):
                g = gr.get(gid)
                if not g:
                    continue
                if postvak_open and gid in via_groep:
                    c.L(f"Overgeslagen: {g['name']} geeft een licentie en het postvak is nog niet omgezet.")
                    problemen.append(f"Groep {g['name']}: nog lid. Deze groep geeft een licentie en het postvak is nog niet omgezet.")
                    groep_ok = False
                    continue
                if not g['edit']:
                    c.L(f"Overgeslagen (niet wijzigbaar): {g['name']}")
                    problemen.append(f"Groep {g['name']}: niet te wijzigen vanuit de app (bijv. dynamisch of uit de lokale AD), nog lid")
                    groep_ok = False
                    continue
                try:
                    C.lid_verwijderen(c, g['type'], g['id'], g['mail'], u)
                    uit_groep.add(gid)
                    c.L(f"Verwijderd uit {g['name']}.")
                except ApiFout as e:
                    c.L(f"FOUT {g['name']}: {e}")
                    problemen.append(f"Groep {g['name']}: {e}")
                    groep_ok = False
            if groep_ok or uit_groep:
                gedaan.append('uit groepen gehaald' + ('' if groep_ok else ' (niet allemaal)'))
            if groep_ok:
                sleutels.add('groepen')
        except ApiFout as e:
            mislukt('uit groepen halen', e)

    if b.get('licenses'):
        alle = u.get('assignedLicenses') or []
        direct = sorted({s['skuId'] for s in staat if not s.get('assignedByGroup')})
        if postvak_open and alle:
            c.L('Licenties niet verwijderd: het postvak is nog niet omgezet.')
            problemen.append('Licenties: niet verwijderd, want het postvak is nog geen gedeeld postvak. Zonder licentie zou het postvak na 30 dagen verdwijnen. '
                             'Los het omzetten eerst op en voer Uit dienst daarna opnieuw uit.')
        else:
            if direct:
                try:
                    c.g.post(f"/users/{u['id']}/assignLicense", {'addLicenses': [], 'removeLicenses': direct})
                    c.L(f'{len(direct)} licentie(s) verwijderd.')
                    gedaan.append(f'{len(direct)} licentie(s) verwijderd')
                except ApiFout as e:
                    mislukt('licenties verwijderen', C.uitleg_licentie(e))
            rest = set().union(*(v for k, v in via_groep.items() if k not in uit_groep)) if via_groep else set()
            if rest:
                c.L(f'Let op: {len(rest)} licentie(s) komen via een groep en vervallen zodra de gebruiker uit die groep is.')
                problemen.append(f'{len(rest)} licentie(s) komen via een groep en vervallen pas als de gebruiker uit die groep is.')
            elif via_groep:
                c.L('De licenties die via een groep kwamen vervallen nu vanzelf.')
            if not alle:
                c.L('De gebruiker had geen licenties.')

    if problemen and not gedaan:
        raise ApiFout(f"{naam} is niet uit dienst gemeld, er is niets gewijzigd. {' '.join(p if p.endswith('.') else p + '.' for p in problemen)}")
    c.L(f'KLAAR: {naam} is uit dienst gemeld.' + (f' Let op: {len(problemen)} punt(en) niet gelukt.' if problemen else ''))
    return {'problems': problemen, 'done': gedaan, 'gedaan': sorted(sleutels), 'afgemeld': afgemeld}
