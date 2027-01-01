"""Gebruikers: kopiëren van een bestaande medewerker, bulkacties en OneDrive."""
from __future__ import annotations

import logging
import re
import secrets

from . import common as C
from . import klussen
from .clients import ApiFout, parallel
from .context import Ctx, api
from .h_gebruikers import user_create, wachtwoord_zetten

log = logging.getLogger('m365beheer')


def wachtwoord(lengte: int = 16) -> str:
    sets = ['abcdefghijkmnopqrstuvwxyz', 'ABCDEFGHJKLMNPQRSTUVWXYZ', '23456789', '!@#$%&*?']
    alles = ''.join(sets)
    w = [secrets.choice(s) for s in sets] + [secrets.choice(alles) for _ in range(lengte - len(sets))]
    secrets.SystemRandom().shuffle(w)
    return ''.join(w)


# ---------------- Nieuwe gebruiker op basis van een bestaande medewerker ----------------
@api('user.template')
def user_template(c: Ctx, b: dict) -> dict:
    """Alles van een bestaande medewerker dat je voor een nieuwe collega wilt overnemen."""
    uid = b['id']
    r = parallel({
        'u': lambda: c.g.get(f'/users/{uid}?$select=id,displayName,userPrincipalName,jobTitle,department,officeLocation,companyName,'
                            'usageLocation,assignedLicenses,licenseAssignmentStates'),
        'lid': lambda: {m['id'] for m in c.g.all(f'/users/{uid}/memberOf?$select=id&$top=999')},
        'groepen': lambda: C.groepen(c),
    })
    for k in ('u', 'lid', 'groepen'):
        if isinstance(r[k], Exception):
            raise r[k]
    u = r['u']
    staten = u.get('licenseAssignmentStates') or []   # licenties via een groep komen mee met de groep: niet ook nog rechtstreeks toewijzen
    direct = sorted({s['skuId'] for s in staten if not s.get('assignedByGroup')}) if staten else [x['skuId'] for x in u.get('assignedLicenses') or []]
    groepen = [g for g in r['groepen'] if g['id'] in r['lid'] and g['edit']]
    gedeeld = []
    if c.exo_ok:
        upn = (u.get('userPrincipalName') or '').lower()
        try:
            kaart = C.rechtenkaart(c)
            for m in C.gedeeld_lijst(c):
                x = kaart.get(m['mail'].lower()) or {}
                if upn in x.get('full', ()) or upn in x.get('send', ()):
                    gedeeld.append({'mail': m['mail'], 'name': m['name'], 'full': upn in x.get('full', ()), 'send': upn in x.get('send', ())})
        except ApiFout as e:
            c.log.append(f'FOUT gedeelde postvakken van het voorbeeld ophalen: {e}')
    return {'name': u.get('displayName'), 'upn': u.get('userPrincipalName'), 'title': u.get('jobTitle') or '',
            'dept': u.get('department') or '', 'office': u.get('officeLocation') or '', 'company': u.get('companyName') or '',
            'loc': u.get('usageLocation') or 'NL', 'skus': direct, 'groups': [{'id': g['id'], 'name': g['name'], 'type': g['type']} for g in groepen],
            'shared': gedeeld}


# ---------------- Bulk ----------------
@api('users.bulkcreate')
def bulk_create(c: Ctx, b: dict) -> dict:
    """Meerdere gebruikers aanmaken (elke rij zoals bij 'Nieuwe gebruiker'). Loopt op de achtergrond, 3 tegelijk."""
    rijen = [r for r in b.get('rows') or [] if r.get('alias') and r.get('domain')]
    if not rijen:
        raise ApiFout('Geen geldige rijen (inlognaam en domein zijn verplicht).')

    def een(sub: Ctx, r: dict) -> dict:
        r = dict(r)
        r.setdefault('password', wachtwoord())
        r['bulk'] = True
        if not r.get('name'):
            r['name'] = f"{r.get('given', '')} {r.get('sur', '')}".strip() or r['alias']
        uit = user_create(sub, r)
        C.gebruiker_gewijzigd(sub.t.id, uit.get('id'))   # M16: nieuw account meteen in Gebruikers, Uit dienst en Mappen (lijst van Microsoft loopt achter)
        return {'upn': uit['upn'], 'password': r['password'], 'problems': uit.get('problems', [])}
    k = klussen.start(c, f'{len(rijen)} gebruikers aanmaken', rijen, een, lambda r: f"{r['alias']}@{r['domain']}", tegelijk=3)
    c.t.weg('users', 'skus')
    return k


@api('users.bulkdelete')
def bulk_delete(c: Ctx, b: dict) -> dict:
    ids = list(b.get('ids') or [])
    alle = {u['id']: u for u in C.gebruikers(c)}

    def een(sub: Ctx, uid: str) -> dict:
        sub.g.delete(f'/users/{uid}')
        sub.L(f"Verwijderd: {alle.get(uid, {}).get('upn', uid)}")
        return {}
    k = klussen.start(c, f'{len(ids)} gebruikers verwijderen', ids, een, lambda i: alle.get(i, {}).get('name', i), tegelijk=6)
    c.t.weg('users', 'skus')
    return k


@api('users.bulklicense')
def bulk_license(c: Ctx, b: dict) -> dict:
    ids = list(b.get('ids') or [])
    add = [{'skuId': s, 'disabledPlans': []} for s in b.get('add') or []]
    rem = list(b.get('remove') or [])
    if not add and not rem:
        raise ApiFout('Kies minimaal één licentie om toe te voegen of te verwijderen.')
    alle = {u['id']: u for u in C.gebruikers(c)}
    try:
        namen = {x['id']: x['name'] for x in C.licenties(c)}
    except ApiFout:
        namen = {}

    def een(sub: Ctx, uid: str) -> dict:
        C.gebruikslocatie(sub, uid)
        heeft = set(alle.get(uid, {}).get('lic', []))
        weg = [s for s in rem if s in heeft]
        groep: list[str] = []
        if weg:   # M10: alleen direct toegewezen licenties weghalen; via een groep gaat via die groep (Microsoft weigert anders de hele aanroep)
            st = sub.g.get(f'/users/{uid}?$select=licenseAssignmentStates').get('licenseAssignmentStates') or []
            direct = {s['skuId'] for s in st if not s.get('assignedByGroup')}
            groep = [s for s in weg if s not in direct]
            weg = [s for s in weg if s in direct]
        erbij = [a for a in add if a['skuId'] not in heeft]
        if weg:
            try:
                sub.g.post(f'/users/{uid}/assignLicense', {'addLicenses': [], 'removeLicenses': weg})
            except ApiFout as e:
                raise C.uitleg_licentie(e) from e
        problemen: list[str] = []
        toegevoegd = 0
        for a in erbij:   # M9: per licentie, zodat een licentie zonder vrije plek de andere niet tegenhoudt
            try:
                sub.g.post(f'/users/{uid}/assignLicense', {'addLicenses': [a], 'removeLicenses': []})
                toegevoegd += 1
            except ApiFout as e:
                problemen.append(f"{namen.get(a['skuId'], a['skuId'])}: {C.uitleg_licentie(e)}")
        if problemen and not toegevoegd and not weg:
            raise ApiFout('; '.join(problemen))
        uit = {'added': toegevoegd, 'removed': len(weg)}
        if groep:
            uit['viaGroep'] = len(groep)
        if problemen:
            uit['problems'] = problemen
        return uit
    k = klussen.start(c, f'Licenties voor {len(ids)} gebruikers', ids, een, lambda i: alle.get(i, {}).get('name', i), tegelijk=6)
    c.t.weg('users', 'skus')
    return k


@api('users.bulkpassword')
def bulk_password(c: Ctx, b: dict) -> dict:
    """Nieuw wachtwoord per gebruiker (willekeurig, of één opgegeven wachtwoord voor iedereen)."""
    ids = list(b.get('ids') or [])
    vast = str(b.get('password') or '')
    if vast and (len(vast) < 8 or sum(bool(re.search(p, vast)) for p in (r'[a-z]', r'[A-Z]', r'[0-9]', r'[^A-Za-z0-9]')) < 3):   # M16: zoals Microsoft
        raise ApiFout('Het wachtwoord moet minimaal 8 tekens hebben en 3 van de 4: kleine letter, hoofdletter, cijfer, leesteken.')
    forceer = bool(b.get('force', True))
    alle = {u['id']: u for u in C.gebruikers(c)}

    def een(sub: Ctx, uid: str) -> dict:
        ww = vast or wachtwoord()
        wachtwoord_zetten(sub.g, uid, {'passwordProfile': {'password': ww, 'forceChangePasswordNextSignIn': forceer}})
        if b.get('revoke'):
            C.intrekken(sub, uid)
        return {'upn': alle.get(uid, {}).get('upn', uid), 'password': ww}
    return klussen.start(c, f'Wachtwoorden van {len(ids)} gebruikers', ids, een, lambda i: alle.get(i, {}).get('name', i), tegelijk=6)


# ---------------- OneDrive ----------------
def _gb(n) -> float:
    return round(float(n or 0) / 1024 ** 3, 2)


def _od_site(c: Ctx, upn: str) -> dict | None:
    """OneDrive (persoonlijke site) van een gebruiker via de SharePoint-beheer-API (een beheerder kan via Graph
    niet in andermans OneDrive kijken). Eerst het adres uit het gebruikersprofiel, anders het standaardadres."""
    from urllib.parse import quote
    from .h_sharepoint import _sp
    url = ''
    try:
        acc = quote(f"'i:0#.f|membership|{upn}'", safe="'|:.@")
        p = _sp(c, 'GET', f"/_api/SP.UserProfiles.PeopleManager/GetPropertiesFor(accountName=@v)?@v={acc}&$select=PersonalUrl").json()
        url = str(p.get('PersonalUrl') or '').rstrip('/')
    except ApiFout:
        pass
    if '/personal/' not in url:
        my = c.t.sp_admin().replace('-admin.sharepoint.com', '-my.sharepoint.com')
        url = f"{my}/personal/{re.sub(r'[^a-z0-9]', '_', upn.lower())}"
    body = {'speFilter': {'IncludePersonalSite': 1, 'IncludeDetail': True, 'StartIndex': None, 'Template': None, 'Filter': f"Url -eq '{url}'"}}
    v = _sp(c, 'POST', '/_api/SPO.Tenant/GetSitePropertiesFromSharePointByFilters', json=body).json().get('value') or []
    return v[0] if v else None


def _od_aanvraag(c: Ctx, upn: str, token: str = '') -> None:
    """Net als Request-SPOPersonalSite: Tenant.RequestPersonalSites (CSOM). SharePoint antwoordt ook bij een weigering met 200; de reden
    staat dan in ErrorInfo."""
    from xml.sax.saxutils import escape
    from .h_sharepoint import TENANT_TYPE, _sp
    xml = (f'<Request AddExpandoFieldTypeSuffix="true" SchemaVersion="15.0.0.0" LibraryVersion="16.0.0.0" ApplicationName="M365Beheer" '
           f'xmlns="http://schemas.microsoft.com/sharepoint/clientquery/2009"><Actions><ObjectPath Id="4" ObjectPathId="3" /><ObjectPath Id="6" ObjectPathId="5" />'
           f'<Query Id="7" ObjectPathId="5"><Query SelectAllProperties="true"><Properties /></Query></Query></Actions><ObjectPaths>'
           f'<Constructor Id="3" TypeId="{TENANT_TYPE}" /><Method Id="5" ParentId="3" Name="RequestPersonalSites"><Parameters><Parameter Type="Array">'
           f'<Object Type="String">{escape(upn)}</Object></Parameter></Parameters></Method></ObjectPaths></Request>')
    r = _sp(c, 'POST', '/_vti_bin/client.svc/ProcessQuery', data=xml.encode('utf-8'), ctype='text/xml', token=token)
    try:
        j = r.json()
    except ValueError:
        raise ApiFout('SharePoint gaf geen leesbaar antwoord op het aanmaken van OneDrive.') from None
    fout = next((x['ErrorInfo'] for x in j if isinstance(x, dict) and x.get('ErrorInfo')), None) if isinstance(j, list) else {'ErrorMessage': str(j)[:200]}
    if fout:
        tekst = str(fout.get('ErrorMessage') or fout)[:250]
        geweigerd = bool(re.search(r'unauthorized|access.?denied|toegang geweigerd', f"{tekst} {fout.get('ErrorTypeName') or ''}", re.I))
        raise ApiFout(f'SharePoint: {tekst}', 403 if geweigerd else 400)


def _od_profiel(c: Ctx, upn: str, token: str = '') -> None:
    from .h_sharepoint import _sp
    _sp(c, 'POST', '/_api/SP.UserProfiles.ProfileLoader.GetProfileLoader/CreatePersonalSiteEnqueueBulk', json={'emailIDs': [upn]}, token=token)


def _od_sessie(c: Ctx) -> tuple[str, str]:
    """Token van Microsofts SharePoint-beheertool. OneDrive aanmaken vraagt het interne recht AllProfiles.Manage; dat krijgt een eigen
    app-registratie nooit, ook niet met een globale beheerder (gezien: 403 met GDAP-account en met klantbeheerder)."""
    from .h_spmappen import KlantLoginNodig
    token, wie = c.staat.auth.spo_token(c.t.id)
    if not token:
        raise KlantLoginNodig('Microsoft laat OneDrive alleen aanmaken via zijn eigen SharePoint-beheertool. Log daar een keer in voor deze klant '
                              '(Gebruikers beheren > gebruiker > OneDrive); dat geldt tot je de app sluit.', 403)
    return token, wie


def _od_aanmaken(c: Ctx, upn: str) -> str:
    """OneDrive laten aanmaken met de aanmelding bij Microsofts beheertool: de officiele opdracht, anders die via het gebruikersprofiel."""
    from .h_spmappen import KlantLoginNodig
    token, wie = _od_sessie(c)
    fouten = []
    for naam, fn in (('beheeropdracht', _od_aanvraag), ('profiel', _od_profiel)):
        try:
            fn(c, upn, token)
            log.info('OneDrive aanmaken bij %s: geaccepteerd (%s)', c.t.naam, naam)
            return naam
        except ApiFout as e:
            log.info('OneDrive aanmaken bij %s: %s niet gelukt (%s): %s', c.t.naam, naam, e.status, str(e)[:200])
            fouten.append(e)
    if any(e.status in (401, 403) for e in fouten):
        raise KlantLoginNodig(f'Microsoft weigert dit voor {wie or "dit account"}. Kies een ander account: een globale beheerder of SharePoint-beheerder van de klant, '
                              f'bij voorkeur met een licentie waar SharePoint in zit. Zonder beheerder kan het ook: laat de medewerker een keer OneDrive openen op '
                              f'office.com, dan maakt Microsoft hem direct aan. (Microsoft: {str(fouten[0])[:200]})', 403)
    raise fouten[0]


@api('user.onedrivelogin')
def user_onedrivelogin(c: Ctx, b: dict) -> dict:
    """Een keer inloggen bij Microsofts SharePoint-beheertool voor deze klant. other = zelf een account kiezen, anders je Justdata-account."""
    wie = c.staat.auth.spo_login(c.t.id, c.t.sp_admin(), bool(b.get('other')))
    c.L(f'Voor OneDrive ingelogd bij de SharePoint-beheertool van Microsoft met {wie} (alleen deze sessie).')
    return {'account': wie}


def _od_kan(d: dict) -> None:
    """Microsoft slaat accounts zonder licentie of met geblokkeerde aanmelding stil over: dan nu al zeggen waarom het niet kan."""
    if d.get('accountEnabled') is False:
        raise ApiFout('Aanmelden is geblokkeerd voor deze gebruiker. Microsoft maakt dan geen OneDrive aan. Hef de blokkade op en probeer het opnieuw.')
    if 'assignedPlans' in d and not any(p.get('service') == 'SharePoint' and p.get('capabilityStatus') in ('Enabled', 'Warning') for p in d['assignedPlans'] or []):
        raise ApiFout('Deze gebruiker heeft geen licentie met OneDrive. Geef eerst een licentie; is die net toegewezen, probeer het dan over een paar minuten opnieuw.')


@api('user.onedrive')
def user_onedrive(c: Ctx, b: dict) -> dict:
    """OneDrive-gegevens (adres en opslag, zoals in het beheercentrum). Met provision=True wordt OneDrive aangemaakt als die
    er nog niet is (_od_aanmaken, met een eigen aanmelding). Vereist de rol SharePoint Administrator."""
    u = c.g.get(f"/users/{b['id']}?$select=id,userPrincipalName,accountEnabled,assignedPlans") if b.get('provision') or not b.get('upn') else {}
    upn = u.get('userPrincipalName') or b['upn']
    s = _od_site(c, upn)
    if not s and b.get('provision'):
        _od_kan(u)
        _od_aanmaken(c, upn)
        c.L(f'OneDrive voor {upn} wordt aangemaakt (meestal binnen enkele minuten klaar).')
        return {'exists': False, 'queued': True}
    if not s:
        return {'exists': False}
    if b.get('provision'):
        c.L(f'{upn} heeft al een OneDrive.')
    gebruikt, max_ = float(s.get('StorageUsage') or 0), float(s.get('StorageMaximumLevel') or 0)
    return {'exists': True, 'url': s.get('Url', ''), 'usedGb': round(gebruikt / 1024, 2), 'usedMb': round(gebruikt), 'totalGb': round(max_ / 1024, 2),
            'deletedGb': 0, 'state': 'normal' if not max_ or gebruikt / max_ < 0.9 else 'nearing',
            'modified': s.get('LastContentModifiedDate', ''), 'created': ''}


@api('users.bulkonedrive')
def bulk_onedrive(c: Ctx, b: dict) -> dict:
    """OneDrive aanmaken voor meerdere gebruikers (bijv. na het in bulk aanmaken van accounts)."""
    ids = list(b.get('ids') or [])
    _od_sessie(c)   # nog niet ingelogd: nu vragen, niet per gebruiker een fout
    alle = {u['id']: u for u in C.gebruikers(c)}

    def een(sub: Ctx, uid: str) -> dict:
        d = user_onedrive(sub, {'id': uid, 'upn': alle.get(uid, {}).get('upn'), 'provision': True})
        if d.get('queued'):
            return {'status': 'Wordt aangemaakt'}
        return {'status': 'Bestond al', 'url': d.get('url', ''), 'gebruikt': f"{d.get('usedGb', 0)} GB"}
    return klussen.start(c, f'OneDrive aanmaken voor {len(ids)} gebruikers', ids, een, lambda i: alle.get(i, {}).get('name', i), tegelijk=6)
