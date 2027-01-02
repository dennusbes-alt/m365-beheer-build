"""v2.173: beheerdersrollen per gebruiker (Entra ID) bekijken, geven en weghalen: Gebruikers beheren > gebruiker > Beheerdersrollen.

- Lezen gaat met de gewone koppeling (GET /roleManagement/directory/roleAssignments, Directory.Read.All).
- Wijzigen eist bij Microsoft het recht RoleManagement.ReadWrite.Directory en een account met Privileged Role Administrator of Global Administrator
  (learn.microsoft.com/graph/api/rbacapplication-post-roleassignments). Dat zit bewust niet in GDAP en niet in de app-registratie. Daarom logt de
  medewerker voor het wijzigen in met een beheerder van de klant zelf (auth.rol_login: Microsofts eigen Graph-beheertool, alleen dit ene recht, alleen in
  het geheugen, alleen deze sessie).
- Vangnetten: de laatste actieve Global Administrator en je eigen Global Administrator-rol gaan er nooit af.
"""
from __future__ import annotations

import logging
import re
import time

from .clients import ApiFout, Graph
from .context import Ctx, api

log = logging.getLogger('m365beheer')
GA = '62e90394-69f5-4237-9190-012177145e10'
ROLLEN = '/roleManagement/directory'
# Engelse naam bij Microsoft -> (groep, naam in gewone taal, wat mag je ermee, zware rol)
BEKEND = {
    'Global Administrator': ('Alles', 'Globale beheerder (Global Administrator)', 'Mag alles: alle instellingen, alle gegevens en alle andere beheerders. Geef deze rol aan zo weinig mogelijk mensen.', True),
    'Global Reader': ('Alles', 'Alles bekijken (Global Reader)', 'Mag alle instellingen bekijken, maar niets wijzigen.', False),
    'User Administrator': ('Gebruikers', 'Gebruikersbeheer (User Administrator)', 'Gebruikers en groepen aanmaken, wijzigen en verwijderen en wachtwoorden opnieuw instellen.', False),
    'Helpdesk Administrator': ('Gebruikers', 'Helpdesk (Helpdesk Administrator)', 'Wachtwoorden van gewone gebruikers opnieuw instellen en storingen melden bij Microsoft.', False),
    'Password Administrator': ('Gebruikers', 'Wachtwoorden (Password Administrator)', 'Alleen wachtwoorden van gewone gebruikers opnieuw instellen.', False),
    'Authentication Administrator': ('Gebruikers', 'MFA van gebruikers (Authentication Administrator)', 'Aanmeldmethoden (MFA) van gewone gebruikers bekijken en opnieuw laten instellen.', True),
    'License Administrator': ('Gebruikers', 'Licenties (License Administrator)', 'Licenties geven en weghalen.', False),
    'Groups Administrator': ('Gebruikers', 'Groepen (Groups Administrator)', 'Groepen aanmaken en beheren.', False),
    'Guest Inviter': ('Gebruikers', 'Gasten uitnodigen (Guest Inviter)', 'Gasten uitnodigen, ook als dat voor anderen uitstaat.', False),
    'Exchange Administrator': ('E-mail en samenwerken', 'E-mail (Exchange Administrator)', 'Postvakken, gedeelde postvakken en alle e-mailinstellingen beheren.', False),
    'SharePoint Administrator': ('E-mail en samenwerken', 'SharePoint en OneDrive (SharePoint Administrator)', 'Sites, OneDrive en delen met anderen beheren.', False),
    'Teams Administrator': ('E-mail en samenwerken', 'Teams (Teams Administrator)', 'Teams, vergaderingen en bellen beheren.', False),
    'Office Apps Administrator': ('E-mail en samenwerken', 'Office-programma\'s (Office Apps Administrator)', 'Instellingen van Word, Excel, Outlook en andere Office-programma\'s beheren.', False),
    'Power Platform Administrator': ('E-mail en samenwerken', 'Power Apps en Power Automate (Power Platform Administrator)', 'Power Apps, Power Automate en Copilot Studio beheren.', False),
    'Fabric Administrator': ('E-mail en samenwerken', 'Power BI (Fabric Administrator)', 'Power BI en Fabric beheren.', False),
    'AI Administrator': ('E-mail en samenwerken', 'Copilot (AI Administrator)', 'Instellingen van Microsoft 365 Copilot en agents beheren.', False),
    'Intune Administrator': ('Apparaten', 'Apparaten (Intune Administrator)', 'Computers, telefoons, tablets en apps in Intune beheren.', True),
    'Cloud Device Administrator': ('Apparaten', 'Apparaten in Entra (Cloud Device Administrator)', 'Apparaten in- en uitschakelen of verwijderen en BitLocker-sleutels lezen.', True),
    'Microsoft Entra Joined Device Local Administrator': ('Apparaten', 'Lokale beheerder op alle computers', 'Is op elke computer van de organisatie lokale beheerder.', False),
    'Azure AD Joined Device Local Administrator': ('Apparaten', 'Lokale beheerder op alle computers', 'Is op elke computer van de organisatie lokale beheerder.', False),
    'Printer Administrator': ('Apparaten', 'Printers (Printer Administrator)', 'Printers in Universal Print beheren.', False),
    'Security Administrator': ('Beveiliging', 'Beveiliging (Security Administrator)', 'Beveiligingsinstellingen en meldingen in Defender en Entra beheren.', True),
    'Security Reader': ('Beveiliging', 'Beveiliging bekijken (Security Reader)', 'Beveiligingsinstellingen en meldingen alleen bekijken.', True),
    'Conditional Access Administrator': ('Beveiliging', 'Voorwaardelijke toegang (Conditional Access Administrator)', 'Regels voor het aanmelden beheren.', True),
    'Compliance Administrator': ('Beveiliging', 'Compliance (Compliance Administrator)', 'Bewaarbeleid, labels en onderzoeken in Purview beheren.', False),
    'Privileged Role Administrator': ('Beveiliging', 'Rollen uitdelen (Privileged Role Administrator)', 'Mag iedereen elke rol geven, ook globale beheerder. Net zo zwaar als globale beheerder.', True),
    'Privileged Authentication Administrator': ('Beveiliging', 'MFA van beheerders (Privileged Authentication Administrator)', 'Wachtwoord en MFA van iedereen opnieuw instellen, ook van globale beheerders. Net zo zwaar als globale beheerder.', True),
    'Application Administrator': ('Beveiliging', 'App-koppelingen (Application Administrator)', 'App-registraties en koppelingen met andere software beheren.', True),
    'Cloud Application Administrator': ('Beveiliging', 'App-koppelingen zonder proxy (Cloud Application Administrator)', 'App-registraties en koppelingen met andere software beheren.', True),
    'Hybrid Identity Administrator': ('Beveiliging', 'Koppeling met eigen server (Hybrid Identity Administrator)', 'De koppeling tussen de eigen server (Active Directory) en Microsoft 365 beheren.', True),
    'Billing Administrator': ('Facturen en rapporten', 'Facturen (Billing Administrator)', 'Abonnementen kopen en facturen en betaalgegevens beheren.', False),
    'Reports Reader': ('Facturen en rapporten', 'Gebruiksrapporten (Reports Reader)', 'Rapporten over het gebruik bekijken.', False),
    'Service Support Administrator': ('Facturen en rapporten', 'Storingen (Service Support Administrator)', 'Storingen bekijken en melden bij Microsoft.', False),
    'Message Center Reader': ('Facturen en rapporten', 'Berichtencentrum (Message Center Reader)', 'Aankondigingen van Microsoft over wijzigingen lezen.', False),
}
GROEPEN = ['Alles', 'Gebruikers', 'E-mail en samenwerken', 'Apparaten', 'Beveiliging', 'Facturen en rapporten', 'Overige rollen']
# Rollen die Microsoft zelf gebruikt of heeft uitgefaseerd: nooit aanbieden
NIET = re.compile(r'^(device (join|managers|users)|workplace device join|partner tier\d support|directory synchronization accounts|on premises directory sync account|guest user|'
                  r'restricted guest user|user|azure ad joined device local administrator \(old\)|exchange backup administrator \(old\)|microsoft 365 migration administrator \(old\))$', re.I)
_NET: dict = {}   # (tenant, gebruiker) -> {'t', 'bij': {roleId: assignmentId}, 'weg': {assignmentId}}: de lijst van Microsoft loopt even achter


class RolLoginNodig(ApiFout):
    """Rollen wijzigen kan alleen met een beheerder van de klant zelf; het scherm biedt het inloggen aan."""
    klant_login = True


def naam_van(d: dict) -> dict:
    en = str(d.get('displayName') or '')
    groep, naam, uitleg, zwaar = BEKEND.get(en) or ('Overige rollen', en, str(d.get('description') or ''), bool(d.get('isPrivileged')))
    return {'id': d.get('id'), 'name': naam, 'group': groep, 'text': uitleg, 'heavy': zwaar, 'ga': (d.get('templateId') or d.get('id')) == GA}


def _definities(c: Ctx) -> dict[str, dict]:
    l = c.t.cache('roldefinities', lambda: c.g.all(ROLLEN + '/roleDefinitions?$select=id,templateId,displayName,description,isEnabled,isBuiltIn'), 3600)
    return {d['id']: d for d in l}


def _gid(s) -> str:
    s = str(s or '')
    if not re.fullmatch(r'[0-9A-Za-z_-]{2,64}', s):
        raise ApiFout('Onbekende gebruiker.')
    return s


def _toewijzingen(g, uid: str) -> list[dict]:
    return [a for a in g.all(f"{ROLLEN}/roleAssignments?$filter=principalId eq '{uid}'") if a.get('principalId') in (None, uid)]


def _login(c: Ctx) -> tuple[str, str]:
    return c.staat.auth.rol_account(c.tid)


def _net(c: Ctx, uid: str, lijst: list[dict]) -> list[dict]:
    n = _NET.get((c.tid, uid))
    if not n or time.time() - n['t'] > 120:
        return lijst
    er = {a['roleDefinitionId'] for a in lijst if a.get('directoryScopeId') in (None, '/')}
    return [a for a in lijst if a['id'] not in n['weg']] + [{'id': i, 'roleDefinitionId': r, 'directoryScopeId': '/'} for r, i in n['bij'].items() if r not in er]


@api('user.rollen')
def rollen(c: Ctx, b: dict) -> dict:
    """{id}: rollen van deze gebruiker, via welke groep, en alle rollen die je kunt geven."""
    uid = _gid(b.get('id'))
    defs = _definities(c)
    mijn = []
    for a in _net(c, uid, _toewijzingen(c.g, uid)):
        d = defs.get(a['roleDefinitionId']) or {'id': a['roleDefinitionId'], 'displayName': 'Onbekende rol'}
        mijn.append({**naam_van(d), 'assignmentId': a['id'], 'part': a.get('directoryScopeId') not in (None, '/')})
    via, direct = [], {r['id'] for r in mijn}
    weg: set = set()
    n = _NET.get((c.tid, uid))
    if n and time.time() - n['t'] <= 120:
        weg = set(n.get('wegRol') or ())
    try:   # rollen die via een groep komen
        for r in c.g.all(f'/users/{uid}/transitiveMemberOf/microsoft.graph.directoryRole?$select=id,displayName,roleTemplateId,description'):
            rid = r.get('roleTemplateId')
            if rid and rid not in direct and rid not in weg:
                via.append(naam_van({**r, 'id': rid}))
    except ApiFout as e:
        log.info('Rollen via een groep niet gelezen: %s', e)
    wie, token = _login(c)
    kan = []
    if token:   # rollen die iemand zelf tijdelijk kan aanzetten (PIM); alleen te lezen met het recht uit de extra aanmelding
        try:
            for x in _graph(c).all(f"{ROLLEN}/roleEligibilityScheduleInstances?$filter=principalId eq '{uid}'"):
                kan.append(naam_van(defs.get(x['roleDefinitionId']) or {'id': x['roleDefinitionId'], 'displayName': 'Onbekende rol'}))
        except ApiFout as e:
            log.info('PIM-rollen niet gelezen: %s', e)
    alle = sorted((naam_van(d) for d in defs.values() if d.get('isEnabled') is not False and not NIET.match(str(d.get('displayName') or ''))), key=lambda r: (GROEPEN.index(r['group']), not r['ga'], r['name'].lower()))
    return {'roles': sorted(mijn, key=lambda r: (not r['ga'], r['name'].lower())), 'via': via, 'eligible': kan, 'all': alle, 'groups': GROEPEN, 'account': wie if token else '', 'admins': _globale(c)}


def _globale(c: Ctx) -> int | None:
    try:
        return len([u for u in _ga_leden(c.g) if u.get('accountEnabled') is not False])
    except ApiFout:
        return None


def _ga_leden(g) -> list[dict]:
    return [u for u in g.all(f"/directoryRoles(roleTemplateId='{GA}')/members?$select=id,displayName,userPrincipalName,accountEnabled") if 'servicePrincipal' not in str(u.get('@odata.type') or '')]


def _graph(c: Ctx) -> Graph:
    a = c.staat.auth

    def token() -> str:
        t = a.rol_account(c.tid)[1]
        if not t:
            raise RolLoginNodig('Rollen wijzigen mag van Microsoft alleen met een Global Administrator van de klant zelf. Log daar een keer mee in; dat blijft alleen deze sessie.')
        return t
    return Graph(token)


@api('user.rollen.login')
def rollen_login(c: Ctx, b: dict) -> dict:
    """Inloggen met een Global Administrator van de klant, alleen voor rollen en alleen in deze sessie."""
    eigen = c.tid == getattr(c.staat.auth, 'home_tenant', None)
    wie = c.staat.auth.rol_login(c.tid, ander=not eigen or bool(b.get('ander')))
    c.L(f'Voor beheerdersrollen ingelogd met {wie}. Alleen in deze sessie.')
    return {'account': wie}


@api('user.rollen.zet')
def rollen_zet(c: Ctx, b: dict) -> dict:
    """{id, name?, add: [roleId], remove: [assignmentId]}: rollen geven en weghalen. Geeft per rol wat gelukt is."""
    uid, bij, weg = _gid(b.get('id')), list(dict.fromkeys(b.get('add') or [])), set(b.get('remove') or [])
    if not bij and not weg:
        raise ApiFout('Er is niets gewijzigd.')
    g = _graph(c)
    g._token()   # meteen vragen om in te loggen, voordat er iets is gedaan
    defs = _definities(c)
    nu = _net(c, uid, _toewijzingen(g, uid))
    op = {a['id']: a for a in nu}
    heeft = {a['roleDefinitionId'] for a in nu if a.get('directoryScopeId') in (None, '/')}
    for r in bij:
        if r not in defs or NIET.match(str(defs[r].get('displayName') or '')):
            raise ApiFout('Deze rol bestaat niet bij deze klant. Er is niets gewijzigd.')
    te_weg = [op[i] for i in weg if i in op]
    if any((defs.get(a['roleDefinitionId']) or {}).get('templateId', a['roleDefinitionId']) == GA for a in te_weg):
        if uid == c.staat.auth.rol_oid(c.tid):
            raise ApiFout('Dit is het account waarmee je nu bent ingelogd. Je eigen rol als globale beheerder haalt de app er niet af; log daarvoor in met een andere globale beheerder.')
        if not [u for u in _ga_leden(g) if u.get('id') != uid and u.get('accountEnabled') is not False]:
            raise ApiFout('Dit is de laatste actieve globale beheerder van deze klant. Geef eerst iemand anders deze rol, anders kan niemand er meer bij. Er is niets gewijzigd.')
    wie = str(b.get('name') or uid)
    net = _NET[(c.tid, uid)] = {'t': time.time(), 'bij': {}, 'weg': set(), 'wegRol': set()}
    goed, fout = [], []
    for r in bij:   # eerst geven, dan weghalen: bij een fout halverwege houdt iemand eerder te veel dan te weinig toegang
        naam = naam_van(defs[r])['name']
        if r in heeft:
            continue
        try:
            x = g.req('POST', ROLLEN + '/roleAssignments', {'@odata.type': '#microsoft.graph.unifiedRoleAssignment', 'principalId': uid, 'roleDefinitionId': r, 'directoryScopeId': '/'}) or {}
            net['bij'][r] = x.get('id') or ''
            goed.append(f'{naam} gegeven')
        except ApiFout as e:
            if not re.search(r'already exist|conflicting object', str(e), re.I):
                fout.append(f'{naam}: {_uitleg(c, e)}')
    for a in te_weg:
        naam = naam_van(defs.get(a['roleDefinitionId']) or {'displayName': 'Onbekende rol'})['name']
        try:
            g.req('DELETE', f"{ROLLEN}/roleAssignments/{a['id']}")
            net['weg'].add(a['id'])
            net['wegRol'].add(a['roleDefinitionId'])
            goed.append(f'{naam} weggehaald')
        except ApiFout as e:
            fout.append(f'{naam}: {_uitleg(c, e)}')
    for x in goed:
        c.L(f'Beheerdersrol van {wie}: {x}.')
    if fout and not goed:
        raise ApiFout('Niet gelukt. ' + ' '.join(fout))
    return {'done': goed, 'errors': fout}


def _uitleg(c: Ctx, e: ApiFout) -> str:
    t = str(e)
    if re.search(r'insufficient privileges|authorization_requestdenied|not authorized|forbidden', t, re.I):
        wie = _login(c)[0]
        c.staat.auth.rol_vergeet(c.tid)
        return f'{wie or "dit account"} mag bij deze klant geen rollen uitdelen. Probeer het opnieuw en log in met een Global Administrator van de klant.'
    return t
