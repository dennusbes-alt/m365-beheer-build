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

from .clients import ApiFout, Graph, _sessie, _verstuur
from .context import Ctx, api
from .rechten import eis_beheerder, is_directie

log = logging.getLogger('m365beheer')

LIJSTEN = ['M365BeheerKoppelingen', 'M365BeheerBackupControles', 'M365BeheerAutomatiseringen']
BIJDRAGEN = 3   # RoleTypeKind Contributor
GENOEG = {3, 5, 6, 7}   # Bijdragen, Bewerken, Volledig beheer (en Ontwerpen): lezen en schrijven
_GEDAAN: dict = {}
_lock = threading.Lock()


def _iedereen(tid: str) -> str:
    return f'c:0-.f|rolemanager|spo-grid-all-users/{tid}'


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

    def stand(self, lid: str, tid: str) -> dict:
        obj = f"/_api/web/lists(guid'{lid}')"
        uniek = bool(self.req('GET', obj + '?$select=HasUniqueRoleAssignments').get('HasUniqueRoleAssignments'))
        bron = obj if uniek else '/_api/web'
        ra = self.req('GET', bron + '/roleassignments?$expand=Member,RoleDefinitionBindings').get('value') or []
        doel = _iedereen(tid).lower()
        soorten = set()
        for x in ra:
            if str((x.get('Member') or {}).get('LoginName') or '').lower() == doel:
                soorten |= {d.get('RoleTypeKind') for d in x.get('RoleDefinitionBindings') or []}
        return {'unique': uniek, 'ok': bool(soorten & GENOEG), 'read': bool(soorten)}

    def geef(self, lid: str, tid: str) -> None:
        obj = f"/_api/web/lists(guid'{lid}')"
        if not self.req('GET', obj + '?$select=HasUniqueRoleAssignments').get('HasUniqueRoleAssignments'):
            # eigen rechten op deze lijst (wie nu toegang heeft, houdt die); de rest van de site blijft zoals hij is
            self.req('POST', obj + '/breakroleinheritance(copyRoleAssignments=true,clearSubscopes=true)')
        pid = int(self.req('POST', '/_api/web/ensureuser', json={'logonName': _iedereen(tid)})['Id'])
        defs = self.req('GET', '/_api/web/roledefinitions?$select=Id,RoleTypeKind').get('value') or []
        rol = next((d['Id'] for d in defs if d.get('RoleTypeKind') == BIJDRAGEN), None)
        if not rol:
            raise ApiFout('De rol Bijdragen bestaat niet op de Justdata-site.')
        self.req('POST', obj + f'/roleassignments/addroleassignment(principalid={pid},roledefid={rol})')


def _overzicht(auth, regelen: bool) -> dict:
    sp = _Sp(auth)
    tid = auth.home_tenant
    uit, fouten = [], []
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
            uit.append({'name': naam, 'exists': True, **st})
        except ApiFout as e:
            if getattr(e, 'status', None) in (401, 403) or re.search(r'40[13]|access denied|unauthorized', str(e), re.I):
                e = ApiFout('je account mag de rechten van deze lijst niet wijzigen. Maak je account eigenaar (sitebeheerder) van de Justdata-site '
                            f'({sp.web}) in het SharePoint-beheercentrum en probeer het opnieuw.')
            fouten.append(f'{naam}: {e}')
            uit.append({'name': naam, 'exists': True, 'ok': False, 'error': str(e)[:200]})
    return {'lists': uit, 'ok': all(x['ok'] for x in uit), 'errors': fouten, 'site': sp.web}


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
