"""Cross-tenant mailboxmigratie (v2.89): Exchange Online naar Exchange Online, van tenant naar tenant, zoals Microsoft het voorschrijft.

De app werkt vanuit de DOELtenant (de gekozen klant). De brontenant is een andere klant (GDAP) of een vreemde tenant.
Stappen (allemaal herhaalbaar; de status laat zien wat er al staat):
  1. Doel: migratie-app (multi-tenant app-registratie met Exchange-recht Mailbox.Migration), toestemming, geheim.
  2. Bron: toestemming voor die app, beveiligingsgroep met de te verhuizen postvakken (scope), organisatierelatie (RemoteOutbound).
     Zonder GDAP bij de bron: toestemmingslink en een kant-en-klaar PowerShell-script voor de beheerder van de bron.
  3. Doel: organisatierelatie (Inbound) en migratie-eindpunt (outlook.office.com, met app-ID en geheim).
  4. Doel: e-mailgebruikers (MailUser) met dezelfde ExchangeGuid/ArchiveGuid als de bron en het LegacyExchangeDN als x500-adres.
  5. Migratiebatch (ExchangeRemoteMove) met TargetDeliveryDomain <doel>.mail.onmicrosoft.com; volgen in Migratie.
Licentie: Microsoft vraagt per gebruiker 'Cross-Tenant User Data Migration' (in bron of doel); de app waarschuwt als die niet gevonden wordt.
Het geheim van de migratie-app wordt alleen direct aan Exchange gegeven (eindpunt) en nergens bewaard of gelogd.
NIET getest met echte tenants.
"""
from __future__ import annotations

import csv
import io
import logging
import re
import secrets
import string
from datetime import datetime, timedelta, timezone

import requests

from .clients import ApiFout, parallel
from .context import Ctx, Tenant, api
from .h_migapp import na_aanmaak, sp_maak
from .h_migratie import _bytes_varianten, _cred_varianten, _run_met

log = logging.getLogger('m365beheer')
EXO_APP = '00000002-0000-0ff1-ce00-000000000000'
APPNAAM = 'Justdata cross-tenant migratie'


def _s(v) -> str:
    return '' if v is None else str(v)


# ---------------------------------------------------------------- tenants
def tenant_id(domein: str) -> str:
    """Tenant-ID bij een domein (openbare OpenID-configuratie van Microsoft)."""
    d = str(domein or '').strip().lower()
    if re.fullmatch(r'[0-9a-f-]{36}', d):
        return d
    if not re.fullmatch(r'[a-z0-9.-]+\.[a-z]{2,}', d):
        raise ApiFout('Vul het domein (bijv. bedrijf.nl of bedrijf.onmicrosoft.com) of de tenant-ID van de bron in.')
    try:
        r = requests.get(f'https://login.microsoftonline.com/{d}/v2.0/.well-known/openid-configuration', timeout=15)
        m = re.search(r'login\.microsoftonline\.com/([0-9a-f-]{36})/', r.json().get('issuer') or r.json().get('token_endpoint') or '')
    except (requests.RequestException, ValueError) as e:
        raise ApiFout('Microsoft is niet bereikbaar om de tenant op te zoeken.') from e
    if not m:
        raise ApiFout(f'Geen Microsoft 365-tenant gevonden voor {d}.')
    return m.group(1)


def _bron(c: Ctx, b: dict) -> dict:
    """{source: {id?, domain?}} -> {'id', 'name', 'ctx' (of None zonder GDAP)}."""
    s = b.get('source') or {}
    tid = str(s.get('id') or '') or tenant_id(s.get('domain'))
    if tid == c.t.id:
        raise ApiFout('Bron en doel zijn dezelfde tenant.')
    k = next((k for k in (c.staat.klanten or []) if k.get('id') == tid), None)
    naam = (k or {}).get('name') or s.get('domain') or tid
    ctx = None
    if k and k.get('access') is not False:
        t = c.staat.tenants.get(tid)
        try:
            if not t:
                t = Tenant(c.staat.auth, tid, naam, geen_browser=True)
                t.openen()
                with c.staat.lock:
                    c.staat.tenants.setdefault(tid, t)
            ctx = Ctx(c.staat, c.naam, tid)
            ctx.g.get('/organization?$select=id')
        except Exception as e:  # noqa: BLE001 - geen toegang: handmatig via script
            log.info('Cross-tenant: brontenant %s niet te openen: %s', tid, str(e)[:160])
            ctx = None
    return {'id': tid, 'name': naam, 'ctx': ctx}


def _moera(ctx: Ctx) -> tuple[str, str]:
    """(<naam>.onmicrosoft.com, <naam>.mail.onmicrosoft.com) van een tenant."""
    ruw = ctx.g.all('/domains?$select=id,isInitial')
    doms = [d.get('id') for d in ruw]
    init = next((d['id'] for d in ruw if d.get('isInitial')), '') or \
        next((d for d in doms if d.endswith('.onmicrosoft.com') and not d.endswith('.mail.onmicrosoft.com') and '.' not in d[:-len('.onmicrosoft.com')]), '')
    mail = next((d for d in doms if d.endswith('.mail.onmicrosoft.com')), init.replace('.onmicrosoft.com', '.mail.onmicrosoft.com') if init else '')
    return init, mail


# ---------------------------------------------------------------- migratie-app
def _exo_rol(ctx: Ctx) -> tuple[str, str]:
    """(service principal-ID van Exchange Online, app-rol-ID van Mailbox.Migration) in deze tenant."""
    l = ctx.g.all(f"/servicePrincipals?$filter=appId eq '{EXO_APP}'&$select=id,appRoles")
    if not l:
        raise ApiFout('Exchange Online staat niet in deze tenant.')
    rol = next((r['id'] for r in l[0].get('appRoles') or [] if r.get('value') == 'Mailbox.Migration'), '')
    if not rol:
        raise ApiFout('Het recht Mailbox.Migration is niet gevonden bij Exchange Online.')
    return l[0]['id'], rol


def _app(c: Ctx) -> dict | None:
    l = c.g.all(f"/applications?$filter=displayName eq '{APPNAAM}'&$select=id,appId,passwordCredentials,requiredResourceAccess")
    return l[0] if l else None


def _toestemming(ctx: Ctx, app_id: str) -> bool:
    try:
        sp = ctx.g.all(f"/servicePrincipals?$filter=appId eq '{app_id}'&$select=id")
        if not sp:
            return False
        exo, rol = _exo_rol(ctx)
        return any(x.get('appRoleId') == rol and x.get('resourceId') == exo for x in ctx.g.all(f"/servicePrincipals/{sp[0]['id']}/appRoleAssignments"))
    except ApiFout:
        return False


def _geef_toestemming(ctx: Ctx, app_id: str) -> None:
    sp = ctx.g.all(f"/servicePrincipals?$filter=appId eq '{app_id}'&$select=id")
    sp_id = sp[0]['id'] if sp else sp_maak(ctx.g, app_id)
    exo, rol = _exo_rol(ctx)
    if not _toestemming(ctx, app_id):
        na_aanmaak(lambda: ctx.g.post(f'/servicePrincipals/{exo}/appRoleAssignedTo', {'principalId': sp_id, 'resourceId': exo, 'appRoleId': rol}))


def _orgrel(ctx: Ctx, ander_tid: str) -> dict | None:
    for r in ctx.x.run('Get-OrganizationRelationship'):
        if any(ander_tid.lower() in _s(d).lower() for d in r.get('DomainNames') or []):
            return r
    return None


def _licentie(ctx: Ctx) -> bool | None:
    try:
        for s in ctx.g.all('/subscribedSkus?$select=skuPartNumber,servicePlans'):
            namen = [s.get('skuPartNumber') or ''] + [p.get('servicePlanName') or '' for p in s.get('servicePlans') or []]
            if any('CROSS_TENANT' in n.upper() or 'CROSSTENANT' in n.upper() for n in namen):
                return True
        return False
    except ApiFout:
        return None


def _scopegroep_naam(doel_naam: str) -> str:
    return ('Justdata migratie naar ' + re.sub(r'[^A-Za-z0-9 -]', '', doel_naam))[:60].strip()


# ---------------------------------------------------------------- status
@api('ct.status')
def ct_status(c: Ctx, b: dict) -> dict:
    """{source}: wat staat er al klaar, per stap. Ook de gegevens voor het script en de toestemmingslink."""
    br = _bron(c, b)
    s = br['ctx']
    doel_init, doel_mail = _moera(c)
    app = _app(c)
    app_id = (app or {}).get('appId') or ''
    r = parallel({
        'tconsent': lambda: _toestemming(c, app_id) if app_id else False,
        'trel': lambda: _orgrel(c, br['id']),
        'tep': lambda: [e for e in c.x.run('Get-MigrationEndpoint') if _s(e.get('EndpointType')) == 'ExchangeRemoteMove' and 'outlook.office.com' in _s(e.get('RemoteServer')).lower()],
        'tlic': lambda: _licentie(c),
        'sconsent': lambda: _toestemming(s, app_id) if s and app_id else None,
        'srel': lambda: _orgrel(s, c.t.id) if s else None,
        'smoera': lambda: _moera(s) if s else None,
        'slic': lambda: _licentie(s) if s else None,
    })
    fout = {k: str(v)[:200] for k, v in r.items() if isinstance(v, Exception)}
    val = {k: (None if isinstance(v, Exception) else v) for k, v in r.items()}
    trel, srel = val['trel'] or {}, val['srel'] or {}
    bron_init = (val['smoera'] or ('', ''))[0] or _s(b.get('source', {}).get('domain'))
    ep = (val['tep'] or [])
    groep = _scopegroep_naam(c.t.naam)
    stappen = {
        'app': bool(app_id),
        'doelToestemming': bool(val['tconsent']),
        'bronToestemming': val['sconsent'],
        'bronRelatie': None if not s else bool(srel and srel.get('MailboxMoveEnabled') and 'RemoteOutbound' in _s(srel.get('MailboxMoveCapability')) and _s(srel.get('OAuthApplicationId')) == app_id),
        'doelRelatie': bool(trel and trel.get('MailboxMoveEnabled') and 'Inbound' in _s(trel.get('MailboxMoveCapability'))),
        'eindpunt': bool(ep),
    }
    return {'source': {'id': br['id'], 'name': br['name'], 'access': bool(s), 'domain': bron_init},
            'target': {'id': c.t.id, 'name': c.t.naam, 'domain': doel_init, 'delivery': doel_mail},
            'appId': app_id, 'steps': stappen, 'endpoint': _s(ep[0].get('Identity')) if ep else '', 'scopeGroup': _s(srel.get('MailboxMovePublishedScopes')) or groep,
            'license': {'target': val['tlic'], 'source': val['slic']}, 'errors': fout,
            'consentUrl': f'https://login.microsoftonline.com/{br["id"]}/adminconsent?client_id={app_id}&redirect_uri=https://office.com' if app_id else '',
            'script': _script(app_id, c.t.id, groep) if app_id else ''}


def _script(app_id: str, doel_tid: str, groep: str) -> str:
    alias = re.sub(r'[^A-Za-z0-9]', '', groep)[:60]
    return f"""# Voor de beheerder van de BRONtenant (Exchange Online PowerShell als Exchange-beheerder of globale beheerder)
# 1. Eerst toestemming geven via de link die je van Justdata kreeg (inloggen als globale beheerder).
Install-Module ExchangeOnlineManagement -Scope CurrentUser   # alleen als die nog niet geïnstalleerd is
Connect-ExchangeOnline

# 2. Groep met de postvakken die naar de nieuwe omgeving verhuizen
New-DistributionGroup -Name "{groep}" -Alias "{alias}" -Type Security
# Per postvak (vervang het adres):
Add-DistributionGroupMember -Identity "{alias}" -Member "medewerker@bedrijf.nl"

# 3. Organisatierelatie: verhuizen naar de doeltenant toestaan
New-OrganizationRelationship -Name "Justdata migratie naar {doel_tid}" -Enabled:$true -MailboxMoveEnabled:$true `
  -MailboxMoveCapability RemoteOutbound -DomainNames "{doel_tid}" -OAuthApplicationId "{app_id}" -MailboxMovePublishedScopes "{alias}"

# 4. Gegevens van de postvakken voor Justdata (stuur het bestand mailboxen.csv terug)
Get-Mailbox -ResultSize Unlimited | Where-Object {{ (Get-DistributionGroupMember "{alias}").PrimarySmtpAddress -contains $_.PrimarySmtpAddress }} |
  Select-Object DisplayName,Alias,PrimarySmtpAddress,UserPrincipalName,ExchangeGuid,ArchiveGuid,ArchiveStatus,LegacyExchangeDN,@{{n='EmailAddresses';e={{$_.EmailAddresses -join ';'}}}},RecipientTypeDetails |
  Export-Csv -NoTypeInformation -Encoding UTF8 mailboxen.csv
"""


# ---------------------------------------------------------------- voorbereiden
@api('ct.prepare')
def ct_prepare(c: Ctx, b: dict) -> dict:
    """{source, step: app|bron|doel}: één stap uitvoeren (herhaalbaar). Geeft per onderdeel wat er gebeurde."""
    stap = b.get('step')
    br = _bron(c, b)
    s = br['ctx']
    gedaan: list[str] = []
    if stap == 'app':
        app = _app(c)
        exo, rol = _exo_rol(c)
        if not app:
            app = c.g.post('/applications', {'displayName': APPNAAM, 'signInAudience': 'AzureADMultipleOrgs', 'web': {'redirectUris': ['https://office.com']},
                                              'requiredResourceAccess': [{'resourceAppId': EXO_APP, 'resourceAccess': [{'id': rol, 'type': 'Role'}]}],
                                              'notes': 'Aangemaakt door Justdata beheer voor een cross-tenant mailboxmigratie. Na de migratie verwijderen.'})
            gedaan.append('migratie-app aangemaakt')
        _geef_toestemming(c, app['appId'])
        gedaan.append('toestemming in de doeltenant')
        return {'done': gedaan, 'appId': app['appId']}
    app = _app(c)
    if not app:
        raise ApiFout('Maak eerst de migratie-app aan (stap 1).')
    app_id = app['appId']
    if stap == 'bron':
        if not s:
            raise ApiFout('Geen toegang tot de brontenant via GDAP. Stuur de toestemmingslink en het script naar de beheerder van de bron.')
        try:
            _geef_toestemming(s, app_id)
            gedaan.append('toestemming in de brontenant')
        except ApiFout as e:
            raise ApiFout(f'Toestemming geven in de bron lukte niet ({str(e)[:150]}). Laat een globale beheerder van de bron de toestemmingslink openen.') from e
        groep = _scopegroep_naam(c.t.naam)
        alias = re.sub(r'[^A-Za-z0-9]', '', groep)[:60]
        if not _ontvanger(s, alias):
            s.x.run('New-DistributionGroup', Name=groep, Alias=alias, Type='Security')
            gedaan.append(f"groep '{groep}' aangemaakt")
        rel = _orgrel(s, c.t.id)
        p = {'Enabled': True, 'MailboxMoveEnabled': True, 'MailboxMoveCapability': 'RemoteOutbound', 'OAuthApplicationId': app_id, 'MailboxMovePublishedScopes': alias}
        if rel:
            s.x.run('Set-OrganizationRelationship', Identity=_s(rel.get('Identity')), **p)
            gedaan.append('organisatierelatie in de bron bijgewerkt')
        else:
            s.x.run('New-OrganizationRelationship', Name=f'Justdata migratie naar {c.t.naam}'[:60], DomainNames=[c.t.id], **p)
            gedaan.append('organisatierelatie in de bron aangemaakt')
        c.L(f'Cross-tenant migratie vanuit {br["name"]}: bron voorbereid ({", ".join(gedaan)}).')
        return {'done': gedaan}
    if stap == 'doel':
        rel = _orgrel(c, br['id'])
        if rel:
            c.x.run('Set-OrganizationRelationship', Identity=_s(rel.get('Identity')), Enabled=True, MailboxMoveEnabled=True, MailboxMoveCapability='Inbound')
            gedaan.append('organisatierelatie in het doel bijgewerkt')
        else:
            c.x.run('New-OrganizationRelationship', Name=f'Justdata migratie van {br["name"]}'[:60], DomainNames=[br['id']], Enabled=True, MailboxMoveEnabled=True,
                    MailboxMoveCapability='Inbound')
            gedaan.append('organisatierelatie in het doel aangemaakt')
        bron_init = (_moera(s)[0] if s else '') or str((b.get('source') or {}).get('domain') or '')
        if not bron_init.endswith('.onmicrosoft.com'):
            raise ApiFout('Vul het onmicrosoft.com-domein van de bron in (bijv. bedrijf.onmicrosoft.com); dat heeft het eindpunt nodig.')
        naam = f'Justdata CTM {bron_init.split(".")[0]}'[:60]
        if not any(_s(e.get('Identity')) == naam for e in c.x.run('Get-MigrationEndpoint')):
            eind = (datetime.now(timezone.utc) + timedelta(days=365)).strftime('%Y-%m-%dT%H:%M:%SZ')
            geheim = c.g.post(f"/applications/{app['id']}/addPassword", {'passwordCredential': {'displayName': f'Eindpunt {naam}', 'endDateTime': eind}}).get('secretText') or ''
            try:
                _run_met(c, 'New-MigrationEndpoint', {'Credentials': _cred_varianten(app_id, geheim)}, Name=naam, RemoteServer='outlook.office.com',
                         RemoteTenant=bron_init, ExchangeRemoteMove=True, ApplicationId=app_id)
            except ApiFout as e:
                raise ApiFout(f'Het migratie-eindpunt kon niet worden gemaakt: {str(e)[:250]}. Controleer of de bron toestemming heeft gegeven en de organisatierelatie '
                              'in de bron klaarstaat (een nieuwe toestemming kan tot een uur nodig hebben).', e.status) from e
            gedaan.append(f"migratie-eindpunt '{naam}' aangemaakt")
        c.L(f'Cross-tenant migratie vanuit {br["name"]}: doel voorbereid ({", ".join(gedaan)}).')
        return {'done': gedaan}
    raise ApiFout('Onbekende stap.')


def _ontvanger(ctx: Ctx, ident: str) -> dict | None:
    try:
        l = ctx.x.run('Get-Recipient', Identity=ident)
        return l[0] if l else None
    except ApiFout:
        return None


# ---------------------------------------------------------------- postvakken
VELDEN = ['DisplayName', 'Alias', 'PrimarySmtpAddress', 'UserPrincipalName', 'ExchangeGuid', 'ArchiveGuid', 'ArchiveStatus', 'LegacyExchangeDN', 'EmailAddresses', 'RecipientTypeDetails']


def _pv(m: dict) -> dict:
    adressen = m.get('EmailAddresses') or []
    if isinstance(adressen, str):
        adressen = [x for x in adressen.split(';') if x]
    arch = _s(m.get('ArchiveGuid'))
    return {'name': _s(m.get('DisplayName')), 'alias': _s(m.get('Alias')), 'mail': _s(m.get('PrimarySmtpAddress')).lower(), 'upn': _s(m.get('UserPrincipalName')),
            'guid': _s(m.get('ExchangeGuid')), 'archive': arch if arch and arch != '00000000-0000-0000-0000-000000000000' and _s(m.get('ArchiveStatus')) != 'None' else '',
            'legacyDN': _s(m.get('LegacyExchangeDN')), 'x500': [a for a in (str(x) for x in adressen) if a.lower().startswith('x500:')],
            'type': _s(m.get('RecipientTypeDetails'))}


@api('ct.mailboxes')
def ct_mailboxes(c: Ctx, b: dict) -> dict:
    """{source, csv?}: postvakken van de bron (via GDAP, of uit het CSV-bestand van het script) met de stand in het doel."""
    if b.get('csv'):
        rijen = list(csv.DictReader(io.StringIO(str(b['csv']).lstrip('﻿'))))
        if not rijen or 'ExchangeGuid' not in rijen[0]:
            raise ApiFout('Dit is niet het bestand mailboxen.csv uit het script (kolom ExchangeGuid ontbreekt).')
        bron = [_pv(r) for r in rijen]
        scope = None
    else:
        br = _bron(c, b)
        if not br['ctx']:
            raise ApiFout('Geen toegang tot de bron: laat de beheerder het script draaien en laad mailboxen.csv.')
        s = br['ctx']
        bron = [_pv(m) for m in s.x.run('Get-Mailbox', ResultSize='Unlimited', RecipientTypeDetails=['UserMailbox', 'SharedMailbox'], Properties=VELDEN)]
        alias = re.sub(r'[^A-Za-z0-9]', '', _scopegroep_naam(c.t.naam))[:60]
        try:
            scope = {_s(x.get('PrimarySmtpAddress')).lower() for x in s.x.run('Get-DistributionGroupMember', Identity=alias, ResultSize='Unlimited')}
        except ApiFout:
            scope = set()
    doel: dict = {}
    for r in c.x.run('Get-Recipient', ResultSize='Unlimited', RecipientTypeDetails=['UserMailbox', 'SharedMailbox', 'MailUser']):
        for a in r.get('EmailAddresses') or []:
            a = str(a)
            if a.lower().startswith('smtp:'):
                doel[a[5:].lower()] = {'type': _s(r.get('RecipientTypeDetails')), 'guid': _s(r.get('ExchangeGuid'))}
        doel.setdefault(_s(r.get('PrimarySmtpAddress')).lower(), {'type': _s(r.get('RecipientTypeDetails')), 'guid': _s(r.get('ExchangeGuid'))})
    uit = []
    for m in bron:
        m['inScope'] = None if scope is None else m['mail'] in scope
        uit.append(m)
    uit.sort(key=lambda x: x['name'].lower())
    return {'mailboxes': uit, 'target': doel, 'domains': [d.get('id') for d in c.t.domeinen or []] or [d.get('id') for d in c.g.all('/domains?$select=id')]}


def _wachtwoord() -> str:
    tekens = string.ascii_letters + string.digits + '!@#$%&*?'
    while True:
        w = ''.join(secrets.choice(tekens) for _ in range(20))
        if any(x.isupper() for x in w) and any(x.islower() for x in w) and any(x.isdigit() for x in w) and any(x in '!@#$%&*?' for x in w):
            return w


@api('ct.users')
def ct_users(c: Ctx, b: dict) -> dict:
    """{source, rows: [{mail, name, alias, guid, archive, legacyDN, x500, target}]}: e-mailgebruikers in het doel klaarzetten
    (MailUser met dezelfde ExchangeGuid/ArchiveGuid en x500-adressen) en in de bron in de scopegroep zetten."""
    br = _bron(c, b)
    s = br['ctx']
    rijen = b.get('rows') or []
    if not rijen:
        raise ApiFout('Kies minimaal één postvak.')
    doel_init, _ = _moera(c)
    alias_groep = re.sub(r'[^A-Za-z0-9]', '', _scopegroep_naam(c.t.naam))[:60]
    uit = []
    for r in rijen[:500]:
        doel = str(r.get('target') or '').strip().lower()
        res = {'mail': r.get('mail'), 'target': doel, 'ok': False, 'text': ''}
        try:
            if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[a-z]{2,}', doel):
                raise ApiFout('Ongeldig doeladres.')
            if not re.fullmatch(r'[0-9a-fA-F-]{36}', str(r.get('guid') or '')):
                raise ApiFout('ExchangeGuid van de bron ontbreekt.')
            bestaand = _ontvanger(c, doel)
            soort = _s((bestaand or {}).get('RecipientTypeDetails'))
            if soort in ('UserMailbox', 'SharedMailbox'):
                raise ApiFout('Heeft in het doel al een postvak. Haal de Exchange-licentie weg en verwijder het postvak, of kies een ander adres.')
            if bestaand and soort != 'MailUser':
                raise ApiFout(f'Bestaat in het doel al als {soort}; kies een ander adres.')
            alias = re.sub(r'[^A-Za-z0-9._-]', '', str(r.get('alias') or doel.split('@')[0]))[:60] or doel.split('@')[0]
            if not bestaand:
                _run_met(c, 'New-MailUser', {'Password': [_wachtwoord(), {'@odata.type': '#Exchange.SecureString', 'Value': _wachtwoord()}]},
                         Name=str(r.get('name') or alias)[:64], DisplayName=str(r.get('name') or alias)[:256], Alias=alias, MicrosoftOnlineServicesID=doel,
                         ExternalEmailAddress=f"SMTP:{r.get('mail')}")
                res['text'] = 'e-mailgebruiker aangemaakt'
            huidig = _ontvanger(c, doel) or {}
            adressen = [str(a) for a in huidig.get('EmailAddresses') or []]
            erbij = [f"x500:{r['legacyDN']}"] if r.get('legacyDN') else []
            erbij += [a if a.lower().startswith('x500:') else f'x500:{a}' for a in r.get('x500') or []]
            if doel_init:
                erbij.append(f'smtp:{alias}@{doel_init}')
            alle = list(dict.fromkeys(adressen + erbij))
            p = {'Identity': doel, 'ExchangeGuid': r['guid'], 'EmailAddresses': alle}
            if r.get('archive'):
                p['ArchiveGuid'] = r['archive']
            c.x.run('Set-MailUser', **p)
            res['text'] = (res['text'] + ', ' if res['text'] else '') + 'GUID en x500-adressen gezet'
            if s:
                try:
                    s.x.run('Add-DistributionGroupMember', Identity=alias_groep, Member=r.get('mail'))
                    res['text'] += ', in de scopegroep van de bron'
                except ApiFout as e:
                    if 'already a member' not in str(e).lower():
                        res['text'] += f' (scopegroep: {str(e)[:100]})'
            res['ok'] = True
        except ApiFout as e:
            res['text'] = str(e)[:300]
        uit.append(res)
    ok = sum(1 for x in uit if x['ok'])
    c.L(f'Cross-tenant migratie vanuit {br["name"]}: {ok} van {len(uit)} e-mailgebruiker(s) klaargezet.')
    return {'results': uit}


@api('ct.batch')
def ct_batch(c: Ctx, b: dict) -> dict:
    """{source, name, targets: [doeladressen], autoComplete, notify}: migratiebatch starten."""
    naam = str(b.get('name') or '').strip()
    if not naam:
        raise ApiFout('Geef de migratie een naam.')
    doelen = [str(x).strip().lower() for x in b.get('targets') or [] if str(x).strip()]
    if not doelen:
        raise ApiFout('Kies minimaal één postvak.')
    ep = [e for e in c.x.run('Get-MigrationEndpoint') if _s(e.get('EndpointType')) == 'ExchangeRemoteMove' and 'outlook.office.com' in _s(e.get('RemoteServer')).lower()]
    if not ep:
        raise ApiFout('Er is nog geen migratie-eindpunt (stap 3).')
    _, levering = _moera(c)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\r\n')
    w.writerow(['EmailAddress'])
    for d in doelen:
        w.writerow([d])
    vast = {'Name': naam[:64], 'SourceEndpoint': _s(ep[0].get('Identity')), 'TargetDeliveryDomain': levering, 'AutoStart': True, 'AutoComplete': bool(b.get('autoComplete'))}
    if b.get('notify'):
        vast['NotificationEmails'] = [x.strip() for x in str(b['notify']).replace(';', ',').split(',') if x.strip()]
    _run_met(c, 'New-MigrationBatch', {'CSVData': _bytes_varianten(buf.getvalue().encode('utf-8'))}, **vast)
    c.L(f"Cross-tenant migratie '{naam}' gestart voor {len(doelen)} postvak(ken).")
    return {'name': naam}
