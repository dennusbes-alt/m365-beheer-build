"""Toegang voor alle Justdata-collega's tot de gedeelde lijsten van de app (koppelingen, afvinklijst back-up, automatiseringen).

De sleutels (Autotask, Datto, ...) en gedeelde gegevens staan in verborgen SharePoint-lijsten op de Justdata-rootsite en worden gelezen met
de eigen login van de collega. Heeft een collega geen rechten op die site, dan ziet hij 'Autotask is nog niet gekoppeld'. Daarom geeft de app
(met de login van de directie, die eigenaar van de site is) de groep 'Iedereen behalve externe gebruikers' de rol Bijdragen op precies die
lijsten (niet op de rest van de site). Gebeurt vanzelf als de directie de app opent, en via Instellingen > Autotask > Toegang voor collega's.
- `toegang.status` (directie): per lijst of collega's erbij kunnen.
- `toegang.regelen` (directie): rechten zetten.
"""
from __future__ import annotations

import logging
import re
import threading
import time

from .clients import ApiFout, Graph, _sessie, _verstuur
from .context import Ctx, api
from .rechten import eis_beheerder, is_directie

log = logging.getLogger('m365beheer')

LIJSTEN = ['M365BeheerKoppelingen', 'M365BeheerBackupControles', 'M365BeheerAutomatiseringen']
BIJDRAGEN = 3   # RoleTypeKind Contributor
GENOEG = {3, 5, 6, 7}   # Bijdragen, Bewerken, Volledig beheer (en Ontwerpen): lezen en schrijven
_GEDAAN: dict = {}
_lock = threading.Lock()


GROEP_NICK = 'justdata-beheer-collegas'
GROEP_NAAM = "Justdata beheer - alle collega's"
REGEL = '(user.userType -eq "Member") and (user.accountEnabled -eq true)'


def _iedereen(tid: str) -> str:
    return f'c:0-.f|rolemanager|spo-grid-all-users/{tid}'


def _groep_claim(gid: str) -> str:
    return f'c:0t.c|tenant|{gid}'


class _Sp:
    def __init__(self, auth) -> None:
        self.auth = auth
        g = Graph(lambda: auth.token(auth.home_tenant, 'partner', interactief=False))
        self.g = g
        s = g.get('/sites/root?$select=id,webUrl')
        self.site_id, self.web = s['id'], s['webUrl'].rstrip('/')
        self.host = '/'.join(self.web.split('/')[:3])

    def req(self, methode: str, pad: str, json=None):
        tok = self.auth.token(self.auth.home_tenant, 'sp:' + self.host, interactief=False)
        h = {'Authorization': 'Bearer ' + tok, 'Accept': 'application/json;odata=nometadata'}
        if json is not None:
            h['Content-Type'] = 'application/json;odata=nometadata'
        elif methode == 'POST':
            h['Content-Length'] = '0'
        r = _verstuur(_sessie(), methode, self.web + pad, json=json, headers=h, timeout=60)
        if r.status_code >= 400:
            try:
                ms = (r.json().get('odata.error') or {}).get('message', {}).get('value') or r.text
            except ValueError:
                ms = r.text
            raise ApiFout(f'SharePoint ({r.status_code}): {str(ms)[:250]}', r.status_code)
        return r.json() if r.content else {}

    def lijst_id(self, naam: str) -> str | None:
        l = self.g.get(f"/sites/{self.site_id}/lists?$filter=displayName eq '{naam}'&$select=id").get('value') or []
        return l[0]['id'] if l else None

    # 'Iedereen behalve externe gebruikers' kan in een tenant verborgen zijn (ShowEveryoneExceptExternalUsersClaim uit): dan zegt
    # ensureuser 'kan de opgegeven gebruiker niet vinden' (v2.103.4). Terugval: een eigen beveiligingsgroep met alle medewerkers.
    def groep(self, maken: bool) -> dict | None:
        """Beveiligingsgroep met alle actieve medewerkers (geen gasten): dynamisch als dat kan (Entra ID P1), anders vast en bijgehouden."""
        l = self.g.get(f"/groups?$filter=mailNickname eq '{GROEP_NICK}'&$select=id,groupTypes").get('value') or []
        if l:
            return {'id': l[0]['id'], 'dynamic': 'DynamicMembership' in (l[0].get('groupTypes') or [])}
        if not maken:
            return None
        basis = {'displayName': GROEP_NAAM, 'description': "Alle medewerkers van Justdata (geen gasten). Toegang tot de gedeelde koppelingen van Justdata beheer.",
                 'mailEnabled': False, 'securityEnabled': True, 'mailNickname': GROEP_NICK}
        try:
            g = self.g.post('/groups', {**basis, 'groupTypes': ['DynamicMembership'], 'membershipRule': REGEL, 'membershipRuleProcessingState': 'On'})
            log.info("Toegang collega's: dynamische groep '%s' aangemaakt", GROEP_NAAM)
            return {'id': g['id'], 'dynamic': True, 'new': True}
        except ApiFout as e:
            log.info("Toegang collega's: dynamische groep lukt niet (%s), vaste groep", str(e)[:200])
        g = self.g.post('/groups', {**basis, 'groupTypes': []})
        log.info("Toegang collega's: vaste groep '%s' aangemaakt", GROEP_NAAM)
        return {'id': g['id'], 'dynamic': False, 'new': True}

    def leden_bijwerken(self, gid: str) -> dict:
        """Vaste groep: alle ingeschakelde medewerkers (geen gasten) met een licentie erin, wie weg is eruit."""
        mensen = {u['id'] for u in self.g.all('/users?$select=id,userType,accountEnabled,assignedLicenses&$top=999')
                  if u.get('userType') == 'Member' and u.get('accountEnabled') and u.get('assignedLicenses')}
        nu = {m['id'] for m in self.g.all(f'/groups/{gid}/members?$select=id&$top=999')}
        bij, af = mensen - nu, nu - mensen
        for uid in bij:
            try:
                self.g.post(f'/groups/{gid}/members/$ref', {'@odata.id': f'https://graph.microsoft.com/v1.0/directoryObjects/{uid}'})
            except ApiFout as e:
                log.info("Toegang collega's: lid toevoegen mislukt: %s", str(e)[:150])
        for uid in af:
            try:
                self.g.delete(f'/groups/{gid}/members/{uid}/$ref')
            except ApiFout as e:
                log.info("Toegang collega's: lid weghalen mislukt: %s", str(e)[:150])
        return {'added': len(bij), 'removed': len(af), 'members': len(mensen)}

    def collegas(self) -> list[dict]:
        """Alle ingeschakelde medewerkers (geen gasten); één keer per controle opgehaald."""
        if getattr(self, '_mensen', None) is None:
            self._mensen = [{'upn': u['userPrincipalName'], 'name': u.get('displayName') or u['userPrincipalName']}
                            for u in self.g.all('/users?$select=id,displayName,userPrincipalName,userType,accountEnabled&$top=999')
                            if u.get('userType') == 'Member' and u.get('accountEnabled') and u.get('userPrincipalName')
                            and '#EXT#' not in u['userPrincipalName']]
        return self._mensen

    def persoonlijk(self, lid: str, regelen: bool) -> list[str]:
        """v2.103.7: elke collega ook persoonlijk Bijdragen op de lijst. Een nieuwe (dynamische) groep wordt door Microsoft pas na
        een tijd gevuld en SharePoint onthoudt groepslidmaatschap een poos; een persoonlijk recht werkt direct. Geeft de namen
        van wie (nog) geen persoonlijk recht heeft."""
        obj = f"/_api/web/lists(guid'{lid}')"
        ra = self.req('GET', obj + '/roleassignments?$expand=Member,RoleDefinitionBindings').get('value') or []
        heeft = {str((x.get('Member') or {}).get('LoginName') or '').lower().rsplit('|', 1)[-1] for x in ra
                 if {d.get('RoleTypeKind') for d in x.get('RoleDefinitionBindings') or []} & GENOEG}
        mist = [m for m in self.collegas() if m['upn'].lower() not in heeft]
        if not regelen or not mist:
            return [m['name'] for m in mist]
        rol = self.rol_bijdragen()
        nog = []
        for m in mist:
            try:
                pid = int(self.req('POST', '/_api/web/ensureuser', json={'logonName': f"i:0#.f|membership|{m['upn']}"})['Id'])
                self.req('POST', obj + f'/roleassignments/addroleassignment(principalid={pid},roledefid={rol})')
            except ApiFout as e:
                log.info("Toegang collega's: persoonlijk recht voor een collega mislukt: %s", str(e)[:150])
                nog.append(m['name'])
        if len(mist) > len(nog):
            log.info("Toegang collega's: %s collega('s) persoonlijk toegang gegeven", len(mist) - len(nog))
        return nog

    def rol_bijdragen(self) -> int:
        if getattr(self, '_rol', None) is None:
            defs = self.req('GET', '/_api/web/roledefinitions?$select=Id,RoleTypeKind').get('value') or []
            self._rol = next((d['Id'] for d in defs if d.get('RoleTypeKind') == BIJDRAGEN), None)
            if not self._rol:
                raise ApiFout('De rol Bijdragen bestaat niet op de Justdata-site.')
        return self._rol

    def stand(self, lid: str, tid: str) -> dict:
        obj = f"/_api/web/lists(guid'{lid}')"
        uniek = bool(self.req('GET', obj + '?$select=HasUniqueRoleAssignments').get('HasUniqueRoleAssignments'))
        bron = obj if uniek else '/_api/web'
        ra = self.req('GET', bron + '/roleassignments?$expand=Member,RoleDefinitionBindings').get('value') or []
        doelen = {_iedereen(tid).lower()} | ({_groep_claim(self.gid).lower()} if getattr(self, 'gid', None) else set())
        soorten = set()
        for x in ra:
            if str((x.get('Member') or {}).get('LoginName') or '').lower() in doelen:
                soorten |= {d.get('RoleTypeKind') for d in x.get('RoleDefinitionBindings') or []}
        return {'unique': uniek, 'ok': bool(soorten & GENOEG), 'read': bool(soorten)}

    def geef(self, lid: str, tid: str) -> None:
        obj = f"/_api/web/lists(guid'{lid}')"
        if not self.req('GET', obj + '?$select=HasUniqueRoleAssignments').get('HasUniqueRoleAssignments'):
            # eigen rechten op deze lijst (wie nu toegang heeft, houdt die); de rest van de site blijft zoals hij is
            self.req('POST', obj + '/breakroleinheritance(copyRoleAssignments=true,clearSubscopes=true)')
        try:
            pid = int(self.req('POST', '/_api/web/ensureuser', json={'logonName': _iedereen(tid)})['Id'])
        except ApiFout as e:
            if getattr(e, 'status', None) != 400:
                raise
            g = self.groep(True)   # 'Iedereen behalve externe gebruikers' bestaat hier niet: eigen groep
            self.gid = g['id']
            pid = None
            for poging in range(6):   # een nieuwe groep is niet meteen bekend in SharePoint
                try:
                    pid = int(self.req('POST', '/_api/web/ensureuser', json={'logonName': _groep_claim(g['id'])})['Id'])
                    break
                except ApiFout:
                    if poging == 5:
                        raise
                    time.sleep(10)
        self.req('POST', obj + f'/roleassignments/addroleassignment(principalid={pid},roledefid={self.rol_bijdragen()})')


def _overzicht(auth, regelen: bool) -> dict:
    sp = _Sp(auth)
    tid = auth.home_tenant
    uit, fouten = [], []
    groep = None
    try:
        groep = sp.groep(False)
        if groep:
            sp.gid = groep['id']
            if regelen and not groep['dynamic']:
                groep = {**groep, **sp.leden_bijwerken(groep['id'])}
    except ApiFout as e:
        fouten.append(f"Groep {GROEP_NAAM}: {e}")
    for naam in LIJSTEN:
        try:
            lid = sp.lijst_id(naam)
            if not lid:
                uit.append({'name': naam, 'exists': False, 'ok': True})
                continue
            st = sp.stand(lid, tid)
            if regelen and not st['ok']:
                sp.geef(lid, tid)
                st = {**sp.stand(lid, tid), 'changed': True}
                log.info('Toegang collega\'s: %s nu Bijdragen voor iedereen binnen Justdata', naam)
            if st['unique']:   # persoonlijke rechten kunnen alleen op een lijst met eigen rechten
                try:
                    st['missing'] = sp.persoonlijk(lid, regelen)
                except ApiFout as e:
                    log.info("Toegang collega's: persoonlijke rechten %s: %s", naam, str(e)[:200])
                    st['missing'] = None
                if st['missing'] is not None:   # ok = elke collega heeft persoonlijk toegang (werkt direct, los van de groep)
                    st['ok'] = not st['missing']
            uit.append({'name': naam, 'exists': True, **st})
        except ApiFout as e:
            if getattr(e, 'status', None) in (401, 403) or re.search(r'40[13]|access denied|unauthorized', str(e), re.I):
                e = ApiFout('je account mag de rechten van deze lijst niet wijzigen. Maak je account eigenaar (sitebeheerder) van de Justdata-site '
                            f'({sp.web}) in het SharePoint-beheercentrum en probeer het opnieuw.')
            fouten.append(f'{naam}: {e}')
            uit.append({'name': naam, 'exists': True, 'ok': False, 'error': str(e)[:200]})
    if regelen and getattr(sp, 'gid', None) and not groep:   # net aangemaakt in geef()
        try:
            groep = sp.groep(False)
            if groep and not groep['dynamic']:
                groep = {**groep, **sp.leden_bijwerken(groep['id'])}
        except ApiFout as e:
            fouten.append(f"Groep {GROEP_NAAM}: {e}")
    return {'lists': uit, 'ok': all(x['ok'] for x in uit) and not fouten, 'errors': fouten, 'site': sp.web,
            'group': {'name': GROEP_NAAM, **groep} if groep else None}


def auto(staat) -> None:
    """Na het inloggen van de directie (op de achtergrond, één keer per sessie): rechten zetten als ze ontbreken."""
    if not is_directie(staat):
        return
    with _lock:
        if _GEDAAN.get('mail') == (staat.auth.account or {}).get('username'):
            return
        _GEDAAN['mail'] = (staat.auth.account or {}).get('username')
    try:
        r = _overzicht(staat.auth, True)
        if r['errors']:
            log.info('Toegang collega\'s niet helemaal geregeld: %s', '; '.join(r['errors'])[:400])
    except Exception as e:  # noqa: BLE001 - mag het opstarten nooit hinderen
        log.info('Toegang collega\'s controleren niet gelukt: %s', str(e)[:300])


@api('toegang.status')
def toegang_status(c: Ctx, b: dict) -> dict:
    eis_beheerder(c)
    return _overzicht(c.staat.auth, False)


@api('toegang.regelen')
def toegang_regelen(c: Ctx, b: dict) -> dict:
    eis_beheerder(c)
    r = _overzicht(c.staat.auth, True)
    from .h_backup import GEDEELD
    GEDEELD.fout = ''
    c.L('Toegang voor collega\'s tot de gedeelde koppelingen ' + ('geregeld.' if r['ok'] else 'niet helemaal gelukt: ' + '; '.join(r['errors'])[:300]))
    return r


__all__ = ['auto']
