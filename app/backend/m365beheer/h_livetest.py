"""Livetest 'Werkt alles?' (Instellingen, alleen de app-beheerder): bewijst per product dat de app met de ECHTE koppelingen werkt.

Twee soorten stappen (h_livetest_lees en h_livetest_schrijf):
- lezen ('Alleen kijken'): haalt echte gegevens op via dezelfde handlers als de schermen en controleert de velden die de app gebruikt.
- schrijven ('Ook aanmaken en opruimen'): maakt uitsluitend eigen testobjecten met een vaste naam, leest terug, wijzigt, leest opnieuw, ruimt op.

Veiligheid zit hier, niet in de stappen zelf:
- Microsoft: elke aanvraag loopt door VeiligeGraph/VeiligeExchange. Een leestenant laat alleen lezen door. Een schrijftenant controleert vlak voor
  elke wijziging of het de eigen Justdata-tenant is (appid.PARTNER_TENANT), of de actie op de vaste lijst staat en of het object van deze test is.
- Autotask: VeiligeAT, alleen het eigen interne testticket. IT Glue: alleen de eigen Justdata-organisatie.
- Het register (livetest-objecten.json) bewaart van elk testobject soort, id en naam. Opruimen gebeurt altijd (ook na een fout of na stoppen) en alleen
  bij dezelfde naam EN hetzelfde id.
De handlers worden rechtstreeks aangeroepen (niet via server._uitvoeren): geen werkregistratie, geen afvinklijst, geen ticket."""
from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
import traceback
from contextlib import contextmanager, nullcontext
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote

from . import lokaal
from .appid import PARTNER_TENANT
from .auth import AANMELD_TEKST, AanmeldenNodig, KoppelingNodig, LoginFout
from .clients import ApiFout, Draden, Exchange, Graph, achtergrond
from .context import API, Ctx, Tenant, api
from .rechten import is_beheerder

log = logging.getLogger('m365beheer')

PREFIX = 'TEST Justdata beheer'
NAAM = re.compile(r'^TEST Justdata beheer \d{2}-\d{2}-\d{4} \d{2}\.\d{2}\.\d{2}( [a-z]{2,20}){0,2}$')
ALIAS = re.compile(r'^testjustdatabeheer\d{14}[a-z]{0,4}$')
BESTAND, OBJECTEN = 'livetest.json', 'livetest-objecten.json'
MELDING_ROL = 'Alleen de app-beheerder kan de livetest gebruiken.'
LEES_MAX = 240     # een leesstap die langer duurt telt als niet gelukt (hij verandert niets, dus loslaten kan)
TEGELIJK = 3       # producten tegelijk
# Haken voor de testmodus (mock_livetest): nep-Microsoft en een ander bestand, zodat de testmodus nooit echte objecten in het register zet
NEP: dict[str, Any] = {}
STATUS = {'wacht': 'wacht', 'bezig': 'bezig', 'ok': 'gelukt', 'let': 'let op', 'fout': 'niet gelukt', 'over': 'overgeslagen'}


class Geweigerd(ApiFout):
    """De beveiliging van de livetest hield een wijziging tegen (verkeerde tenant, niet van de test, of niet op de vaste lijst)."""


class Overslaan(Exception):
    """Deze stap kan hier niet getest worden, met de reden."""


class LetOp(Exception):
    """Gelukt, maar er is iets om naar te kijken."""


def eis(c: Ctx) -> None:
    if not is_beheerder(c.staat):
        raise ApiFout(MELDING_ROL, 403)


# ---------------------------------------------------------------- register van testobjecten
class Register:
    """Alles wat de test heeft aangemaakt: soort, id en exacte naam. Staat op schijf, zodat een afgebroken test later alsnog opruimt."""
    _lk = threading.RLock()

    def __init__(self, run: str):
        self.run = run

    @staticmethod
    def bestand() -> str:
        return NEP.get('objecten') or OBJECTEN

    @classmethod
    def alles(cls) -> list[dict]:
        with cls._lk:
            l = lokaal.lees(cls.bestand(), []) or []
            return [x for x in l if isinstance(x, dict) and x.get('soort') and x.get('naam')]

    @classmethod
    def _bewaar(cls, l: list[dict]) -> None:
        lokaal.schrijf(cls.bestand(), l)
        if (lokaal.lees(cls.bestand(), None) or []) != l:   # niet te bewaren = niet op te ruimen na een storing: dan ook niets aanmaken
            raise ApiFout('Het lijstje met testobjecten is op deze computer niet te bewaren. Zonder dat lijstje maakt de test niets aan.')

    def voornemen(self, soort: str, naam: str, **extra) -> None:
        """Vlak voor het aanmaken: zo is ook na een storing bekend wat er kan zijn blijven staan."""
        with self._lk:
            l = self.alles()
            l.append({'soort': soort, 'id': '', 'naam': naam, 'namen': [naam], 'run': self.run, 'at': datetime.now().isoformat(timespec='seconds'), **extra})
            self._bewaar(l)

    def gemaakt(self, soort: str, oid, naam: str, **extra) -> None:
        with self._lk:
            l = self.alles()
            x = next((x for x in l if x['soort'] == soort and x['naam'] == naam and x.get('run') == self.run and str(x.get('id') or '') in ('', str(oid))), None)
            if x is None:
                x = {'soort': soort, 'naam': naam, 'namen': [naam], 'run': self.run, 'at': datetime.now().isoformat(timespec='seconds')}
                l.append(x)
            x.update(id=str(oid), **extra)
            self._bewaar(l)

    @contextmanager
    def maken(self, soort: str, naam: str, **extra):
        """Voornemen opschrijven, aanmaken, en bij een duidelijke weigering (er is dus niets gemaakt) de regel weer weghalen."""
        self.voornemen(soort, naam, **extra)
        try:
            yield
        except ApiFout as e:
            if 400 <= int(getattr(e, 'status', 0) or 0) < 500 or isinstance(e, Geweigerd):
                with self._lk:
                    l = self.alles()
                    x = next((x for x in reversed(l) if x['soort'] == soort and x['naam'] == naam and x.get('run') == self.run and x.get('id', '') == extra.get('id', '')), None)
                    if x:
                        l.remove(x)
                        self._bewaar(l)
            raise

    def hernoemd(self, soort: str, oid, naam: str) -> None:
        with self._lk:
            l = self.alles()
            for x in l:
                if x['soort'] == soort and str(x.get('id')) == str(oid) and naam not in (x.get('namen') or []):
                    x['namen'] = (x.get('namen') or [x['naam']]) + [naam]
            self._bewaar(l)

    def weg(self, x: dict) -> None:
        with self._lk:
            self._bewaar([y for y in self.alles() if not (y['soort'] == x['soort'] and y['naam'] == x['naam'] and str(y.get('id')) == str(x.get('id')))])

    def zoek(self, soort: str, oid) -> dict | None:
        return next((x for x in self.alles() if x['soort'] == soort and x.get('id') and str(x['id']).lower() == str(oid).lower()), None)

    def naam_klopt(self, x: dict, echt) -> bool:
        """Exact een van de namen die de test dit object gaf, en die naam volgt het vaste patroon."""
        return bool(echt) and str(echt) in (x.get('namen') or [x['naam']]) and bool(NAAM.match(str(echt)) or ALIAS.match(str(echt)) or str(echt).startswith('livetest-proef-'))


# ---------------------------------------------------------------- bewaking
def _pad(path: str) -> str:
    """Graph-pad zonder adres, versie en query. Een ander adres dan Graph, of een pad met trucs erin, wordt geweigerd."""
    p = str(path or '')
    if p.startswith('http'):
        m = re.match(r'^https://graph\.microsoft\.com/(?:v1\.0|beta)(/.*)$', p)
        if not m:
            raise Geweigerd('De test wilde een adres buiten Microsoft Graph aanroepen.')
        p = m[1]
    p = unquote(p.split('?')[0].split('#')[0])
    if '..' in p or '//' in p or '\\' in p:
        raise Geweigerd('De test wilde een ongeldig pad aanroepen.')
    return p.rstrip('/') or '/'


def _token_tenant(tok) -> str:
    """Tenant uit het token zelf (claim tid), als het een leesbaar JWT is."""
    try:
        deel = str(tok).split('.')[1]
        return str(json.loads(base64.urlsafe_b64decode(deel + '=' * (-len(deel) % 4))).get('tid') or '').lower()
    except Exception:  # noqa: BLE001
        return ''


# POST-aanvragen die alleen lezen
LEES_POST = re.compile(r'^/(directoryObjects/(getByIds|validateProperties)|(users|groups|directoryObjects)/[^/]+/(getMemberGroups|getMemberObjects|checkMemberGroups|checkMemberObjects)'
                       r'|deviceManagement/reports/get[A-Za-z]+|security/runHuntingQuery|security/auditLog/queries)$', re.I)
SOORT_NIEUW = {'/users': 'gebruiker', '/groups': 'groep', '/deviceManagement/groupPolicyConfigurations': 'profiel'}   # Graph-pad -> soort in het register
USER_NIEUW = {'accountEnabled', 'displayName', 'givenName', 'surname', 'userPrincipalName', 'mailNickname', 'usageLocation', 'passwordProfile', 'jobTitle',
              'department', 'officeLocation', 'mobilePhone'}
USER_VELDEN = {'displayName', 'givenName', 'surname', 'jobTitle', 'department', 'officeLocation', 'mobilePhone', 'accountEnabled'}
GROEP_NIEUW = {'displayName', 'mailNickname', 'mailEnabled', 'securityEnabled', 'groupTypes', 'description'}

# Exchange: cmdlet -> (toegestane parameters, parameter met de persoon die erbij of eraf gaat)
EXO_MAG: dict[str, tuple[set, str]] = {
    'New-DistributionGroup': ({'Name', 'DisplayName', 'Alias', 'PrimarySmtpAddress', 'Type'}, ''),
    'New-Mailbox': ({'Name', 'DisplayName', 'Alias', 'PrimarySmtpAddress', 'Shared'}, ''),
    'Set-DistributionGroup': ({'Identity', 'DisplayName', 'BypassSecurityGroupManagerCheck'}, ''),
    'Set-Mailbox': ({'Identity', 'DisplayName'}, ''),
    'Add-DistributionGroupMember': ({'Identity', 'Member', 'BypassSecurityGroupManagerCheck'}, 'Member'),
    'Remove-DistributionGroupMember': ({'Identity', 'Member', 'BypassSecurityGroupManagerCheck', 'Confirm'}, 'Member'),
    'Add-MailboxPermission': ({'Identity', 'User', 'AccessRights', 'InheritanceType', 'AutoMapping'}, 'User'),
    'Remove-MailboxPermission': ({'Identity', 'User', 'AccessRights', 'InheritanceType', 'Confirm'}, 'User'),
    'Add-RecipientPermission': ({'Identity', 'Trustee', 'AccessRights', 'Confirm'}, 'Trustee'),
    'Remove-RecipientPermission': ({'Identity', 'Trustee', 'AccessRights', 'Confirm'}, 'Trustee'),
    'Add-MailboxFolderPermission': ({'Identity', 'User', 'AccessRights'}, 'User'),
    'Set-MailboxFolderPermission': ({'Identity', 'User', 'AccessRights'}, 'User'),
    'Remove-MailboxFolderPermission': ({'Identity', 'User', 'Confirm'}, 'User'),
    'Set-MailboxAutoReplyConfiguration': ({'Identity', 'AutoReplyState', 'InternalMessage', 'ExternalMessage', 'ExternalAudience', 'StartTime', 'EndTime'}, ''),
    'Remove-DistributionGroup': ({'Identity', 'BypassSecurityGroupManagerCheck', 'Confirm'}, ''),
    'Remove-Mailbox': ({'Identity', 'Confirm'}, ''),
}


class Bewaker:
    """Beslist vlak voor elke wijziging of die mag. `schrijven` False = er mag helemaal niets gewijzigd worden."""

    def __init__(self, staat, tid: str, schrijven: bool, register: Register):
        self.staat, self.tid, self.schrijven, self.reg = staat, str(tid or ''), bool(schrijven), register
        self.mijn_id = ''        # eigen account (de ingelogde beheerder) in de Justdata-tenant
        self.geteld = 0          # aantal wijzigingen dat erdoor mocht

    @property
    def mij(self) -> str:
        return str((self.staat.auth.account or {}).get('username') or '').strip().lower()

    def eis(self, wat: str, tenant: str | None = None, token: Callable[[], str] | None = None) -> None:
        """Mag er nu iets gewijzigd worden, en is het echt de eigen Justdata-tenant? Alles wordt op dit moment opnieuw bekeken."""
        if not self.schrijven:
            raise Geweigerd(f"Tegengehouden: 'Alleen kijken' mag niets wijzigen ({wat}).")
        eigen = str(PARTNER_TENANT or '').strip().lower()
        a = self.staat.auth
        if not eigen or not a.ingelogd or not is_beheerder(self.staat):
            raise Geweigerd(f'Tegengehouden: geen aanmelding van de app-beheerder met een Justdata-account ({wat}).')
        plekken = [self.tid, str(a.home_tenant or '')] + ([str(tenant or '')] if tenant is not None else [])
        if any(p.strip().lower() != eigen for p in plekken):
            raise Geweigerd(f'Tegengehouden: aanmaken en wijzigen mag alleen in de eigen Justdata-omgeving, nooit bij een klant ({wat}).')
        if token is not None:
            uit_token = _token_tenant(token())
            if uit_token and uit_token != eigen:
                raise Geweigerd(f'Tegengehouden: de aanmelding hoort bij een andere omgeving dan Justdata ({wat}).')
        self.geteld += 1

    def _van_ons(self, soort: str, oid: str, wat: str) -> dict:
        x = self.reg.zoek(soort, oid)
        if not x:
            raise Geweigerd(f'Tegengehouden: dit is niet door de test aangemaakt ({wat}).')
        return x

    # ---------- Graph
    def graph(self, echt, m: str, path: str, body, tenant: str, token) -> Any:
        """Controle vlak voor een Graph-wijziging. Geeft de (zo nodig aangescherpte) inhoud terug, of gooit Geweigerd."""
        pad = _pad(path)
        wat = f'{m} {re.sub(r"/[0-9a-fA-F-]{20,}", "/…", pad)[:70]}'
        self.eis(wat, tenant, token)
        b = dict(body) if isinstance(body, dict) else body

        def mag_naam(n) -> None:
            if not NAAM.match(str(n or '')):
                raise Geweigerd(f'Tegengehouden: de naam is geen testnaam ({wat}).')

        def velden(toegestaan: set) -> None:
            extra = set(b or {}) - toegestaan
            if extra:
                raise Geweigerd(f"Tegengehouden: {', '.join(sorted(extra))[:80]} hoort niet bij de test ({wat}).")

        def naam_nu(x: dict, bron: str) -> None:
            """Vlak voor verwijderen: staat er echt nog ons testobject achter dit nummer?"""
            try:
                n = (echt.req('GET', bron) or {}).get('displayName')
            except ApiFout as e:
                if e.status == 404:
                    return   # al weg: verwijderen geeft dan zelf 404
                raise
            if not self.reg.naam_klopt(x, n):
                raise Geweigerd(f'Tegengehouden: achter dit nummer staat iets met een andere naam; er is niets verwijderd ({wat}).')

        if m == 'POST' and pad == '/users':
            velden(USER_NIEUW)
            mag_naam(b.get('displayName'))
            if not ALIAS.match(str(b.get('userPrincipalName') or '').split('@')[0]) or not ALIAS.match(str(b.get('mailNickname') or '')):
                raise Geweigerd(f'Tegengehouden: het adres is geen testadres ({wat}).')
            b['accountEnabled'] = False   # een testgebruiker staat altijd uit: er kan nooit mee ingelogd worden
            return b
        if g := re.match(r'^/users/([^/]+)$', pad):
            x = self._van_ons('gebruiker', g[1], wat)
            if m == 'PATCH':
                velden(USER_VELDEN)
                if 'displayName' in b:
                    mag_naam(b['displayName'])
                if b.get('accountEnabled'):
                    raise Geweigerd(f'Tegengehouden: een testgebruiker blijft uitgeschakeld ({wat}).')
                return b
            if m == 'DELETE':
                naam_nu(x, f'/users/{g[1]}?$select=id,displayName')
                return b
        if (g := re.match(r'^/users/([^/]+)/revokeSignInSessions$', pad)) and m == 'POST':
            self._van_ons('gebruiker', g[1], wat)
            return b
        if g := re.match(r'^/directory/deletedItems/([^/]+)(/restore)?$', pad):
            x = self.reg.zoek('gebruiker', g[1]) or self._van_ons('groep', g[1], wat)
            if m == 'POST' and g[2] and not b:
                return b
            if m == 'DELETE' and not g[2]:
                naam_nu(x, f'/directory/deletedItems/{g[1]}')
                return b
        if m == 'POST' and pad == '/groups':
            velden(GROEP_NIEUW)
            mag_naam(b.get('displayName'))
            if not ALIAS.match(str(b.get('mailNickname') or '')) or b.get('mailEnabled') or not b.get('securityEnabled') or b.get('groupTypes'):
                raise Geweigerd(f'Tegengehouden: de test maakt alleen een lege beveiligingsgroep ({wat}).')
            return b
        if g := re.match(r'^/groups/([^/]+)$', pad):
            x = self._van_ons('groep', g[1], wat)
            if m == 'PATCH':
                velden({'displayName'})
                mag_naam(b.get('displayName'))
                return b
            if m == 'DELETE':
                naam_nu(x, f'/groups/{g[1]}?$select=id,displayName')
                return b
        if g := re.match(r'^/groups/([^/]+)/members(?:/([^/]+))?/\$ref$', pad):
            self._van_ons('groep', g[1], wat)
            wie = g[2] or str((b or {}).get('@odata.id') or '').rstrip('/').split('/')[-1]
            if (wie.lower() != self.mijn_id.lower() or not self.mijn_id) and not self.reg.zoek('gebruiker', wie):
                raise Geweigerd(f'Tegengehouden: alleen het eigen account of de testgebruiker mag in de testgroep ({wat}).')
            if (m == 'POST' and not g[2] and set(b or {}) == {'@odata.id'}) or (m == 'DELETE' and g[2]):
                return b
        if pad == '/deviceManagement/groupPolicyConfigurations' and m == 'POST':
            velden({'displayName', 'description'})
            mag_naam(b.get('displayName'))
            return b
        if g := re.match(r'^/deviceManagement/groupPolicyConfigurations/([^/]+)$', pad):
            x = self._van_ons('profiel', g[1], wat)
            if m == 'PATCH':
                velden({'displayName', 'description'})
                mag_naam(b.get('displayName'))
                return b
            if m == 'DELETE':
                naam_nu(x, f'https://graph.microsoft.com/beta/deviceManagement/groupPolicyConfigurations/{g[1]}?$select=id,displayName')
                return b
        if re.match(r'^/drives/[^/]+/root/children$', pad) and m == 'POST':
            velden({'name', 'folder', '@microsoft.graph.conflictBehavior'})
            mag_naam(b.get('name'))
            if b.get('folder') != {} or b.get('@microsoft.graph.conflictBehavior') != 'fail':
                raise Geweigerd(f'Tegengehouden: de test maakt alleen een lege map ({wat}).')
            return b
        if (g := re.match(r'^/drives/([^/]+)/items/([^/]+)$', pad)) and m == 'DELETE':
            x = self._van_ons('map', f'{g[1]}|{g[2]}', wat)
            try:
                i = echt.req('GET', f'/drives/{g[1]}/items/{g[2]}?$select=id,name,folder')
            except ApiFout as e:
                if e.status == 404:
                    return b
                raise
            if not self.reg.naam_klopt(x, i.get('name')) or (i.get('folder') or {}).get('childCount'):
                raise Geweigerd(f'Tegengehouden: deze map heeft een andere naam of is niet leeg; er is niets verwijderd ({wat}).')
            return b
        raise Geweigerd(f'Tegengehouden: deze wijziging staat niet op de vaste lijst van de test ({wat}).')

    def graph_na(self, m: str, path: str, body, r) -> None:
        """Na een geslaagde wijziging: meteen in het register, voordat er iets anders gebeurt."""
        pad, r = _pad(path), r if isinstance(r, dict) else {}
        soort = SOORT_NIEUW.get(pad)
        if m == 'POST' and soort and r.get('id'):
            self.reg.gemaakt(soort, r['id'], body['displayName'])
        elif m == 'POST' and (g := re.match(r'^/drives/([^/]+)/root/children$', pad)) and r.get('id'):
            self.reg.gemaakt('map', f"{g[1]}|{r['id']}", body['name'])
        elif m == 'PATCH' and isinstance(body, dict) and body.get('displayName'):
            soort = 'gebruiker' if pad.startswith('/users/') else 'groep' if pad.startswith('/groups/') else 'profiel'
            self.reg.hernoemd(soort, pad.rsplit('/', 1)[-1], body['displayName'])

    # ---------- Exchange
    def exchange(self, echt, cmdlet: str, p: dict, tenant: str, token) -> None:
        self.eis(cmdlet, tenant, token)
        regel = EXO_MAG.get(cmdlet)
        if not regel:
            raise Geweigerd(f'Tegengehouden: deze opdracht staat niet op de vaste lijst van de test ({cmdlet}).')
        mag, wie = regel
        extra = {k for k, v in p.items() if v is not None} - mag
        if extra:
            raise Geweigerd(f"Tegengehouden: {', '.join(sorted(extra))[:80]} hoort niet bij de test ({cmdlet}).")
        if p.get('DisplayName') is not None and not NAAM.match(str(p['DisplayName'])):
            raise Geweigerd(f'Tegengehouden: de naam is geen testnaam ({cmdlet}).')
        if wie and str(p.get(wie) or '').strip().lower() != self.mij:
            raise Geweigerd(f'Tegengehouden: alleen het eigen account mag erbij of eraf ({cmdlet}).')
        if cmdlet.startswith('New-'):
            if not ALIAS.match(str(p.get('PrimarySmtpAddress') or '').split('@')[0]) or not p.get('DisplayName') or (cmdlet == 'New-Mailbox' and p.get('Shared') is not True):
                raise Geweigerd(f'Tegengehouden: het adres is geen testadres ({cmdlet}).')
            return
        adres = str(p.get('Identity') or '').split(':')[0].strip().lower()
        soort = 'lijst' if 'DistributionGroup' in cmdlet else 'postvak'
        x = self._van_ons(soort, adres, cmdlet)
        if cmdlet in ('Remove-Mailbox', 'Remove-DistributionGroup'):   # vlak voor verwijderen: staat er echt ons testobject op dit adres?
            try:
                nu = echt.een('Get-Mailbox' if soort == 'postvak' else 'Get-DistributionGroup', Identity=adres) or {}
            except ApiFout as e:
                if is_weg(e):
                    return
                raise
            if nu and not self.reg.naam_klopt(x, nu.get('DisplayName')):
                raise Geweigerd(f'Tegengehouden: op dit adres staat iets met een andere naam; er is niets verwijderd ({cmdlet}).')

    def exchange_na(self, cmdlet: str, p: dict, r) -> None:
        if cmdlet in ('New-DistributionGroup', 'New-Mailbox'):
            soort = 'lijst' if cmdlet == 'New-DistributionGroup' else 'postvak'
            self.reg.gemaakt(soort, str(p['PrimarySmtpAddress']).lower(), p['DisplayName'])
            oid = str(((r or [{}])[0] or {}).get('ExternalDirectoryObjectId') or '')
            if soort == 'postvak' and len(oid) > 20:   # bij een gedeeld postvak hoort een (uitgeschakeld) account
                self.reg.gemaakt('gebruiker', oid, p['DisplayName'], bij='postvak')
        elif p.get('DisplayName'):
            soort, adres = 'lijst' if 'DistributionGroup' in cmdlet else 'postvak', str(p.get('Identity') or '').lower()
            self.reg.hernoemd(soort, adres, p['DisplayName'])
            x = self.reg.zoek(soort, adres) or {}
            for u in self.reg.alles():   # het account dat bij een gedeeld postvak hoort krijgt dezelfde nieuwe naam
                if soort == 'postvak' and u.get('bij') == 'postvak' and u['naam'] == x.get('naam'):
                    self.reg.hernoemd('gebruiker', u['id'], p['DisplayName'])


def is_weg(e: Exception) -> bool:
    """Is het object er niet (meer)?"""
    return getattr(e, 'status', 0) == 404 or bool(re.search(r"couldn't be found|could not be found|not found|does ?n.t exist|does not exist|niet gevonden|bestaat niet|ManagementObjectNotFound", str(e), re.I))


class VeiligeGraph(Graph):
    """Graph-client die elke wijziging eerst langs de bewaker stuurt; lezen gaat gewoon door."""

    def __init__(self, echt, bewaker: Bewaker, tenant: str):   # noqa: D107 - geen super().__init__: de echte client heeft de verbinding
        self.echt, self.bewaker, self.tenant = echt, bewaker, tenant
        self._token = getattr(echt, '_token', None)
        self.s = getattr(echt, 's', None)

    def req(self, method: str, path: str, body: Any = None, headers: dict | None = None) -> Any:
        m = str(method).upper()
        if m != 'GET':
            pad = _pad(path)
            alleen_lezen = m == 'POST' and (bool(LEES_POST.match(pad)) or (pad == '/$batch' and all(str(x.get('method', '')).upper() == 'GET' for x in (body or {}).get('requests') or [{}])))
            if not alleen_lezen:
                body = self.bewaker.graph(self.echt, m, path, body, self.tenant, self._token)
                soort = SOORT_NIEUW.get(pad) or ('map' if pad.endswith('/root/children') else '') if m == 'POST' else ''
                with self.bewaker.reg.maken(soort, body.get('displayName') or body.get('name')) if soort else nullcontext():
                    r = self.echt.req(m, path, body, **({'headers': headers} if headers else {}))
                    self.bewaker.graph_na(m, path, body, r)
                return r
        return self.echt.req(m, path, body, **({'headers': headers} if headers else {}))


class VeiligeExchange(Exchange):
    """Exchange-client die alleen Get-opdrachten vrij doorlaat; al het andere gaat eerst langs de bewaker."""

    def __init__(self, echt, bewaker: Bewaker):   # noqa: D107
        self.echt, self.bewaker = echt, bewaker
        self.tenant_id, self.url = getattr(echt, 'tenant_id', ''), getattr(echt, 'url', '')
        self._token, self.s, self.anker_domein = getattr(echt, '_token', None), getattr(echt, 's', None), getattr(echt, 'anker_domein', '')

    def run(self, cmdlet: str, **params: Any) -> list[dict]:
        if re.match(r'^(Get-[A-Za-z0-9]+|Search-UnifiedAuditLog)$', cmdlet):
            return self.echt.run(cmdlet, **params)
        self.bewaker.exchange(self.echt, cmdlet, params, self.tenant_id, getattr(self.echt, '_token', None))
        soort = {'New-DistributionGroup': 'lijst', 'New-Mailbox': 'postvak'}.get(cmdlet)
        with self.bewaker.reg.maken(soort, params['DisplayName'], id=str(params['PrimarySmtpAddress']).lower()) if soort else nullcontext():
            r = self.echt.run(cmdlet, **params)
            self.bewaker.exchange_na(cmdlet, params, r)
        return r


class StilleAuth:
    """De aanmelding van de beheerder, maar dan zonder ooit een browser te openen of een klant te koppelen: dat is een wijziging bij de klant."""

    def __init__(self, echt):
        self._echt = echt

    def __getattr__(self, k):
        if k in ('login', 'login_begin', 'login_eind', 'login_klant', 'login_exchange', 'opnieuw', 'afmelden', 'afmelden_klant', 'spo_login', '_interactief'):
            raise Geweigerd('Tegengehouden: de test meldt nooit iemand aan of af.')
        return getattr(self._echt, k)

    def token(self, tenant: str, soort: str = 'graph', interactief: bool = True) -> str:
        try:
            return self._echt.token(tenant, soort, interactief=False)
        except KoppelingNodig:
            raise ApiFout('De app is bij deze klant nog niet (volledig) gekoppeld. Open de klant een keer in de app; dan regelt de app dat zelf.', 403) from None


class TestTenant(Tenant):
    """Klant openen zoals de app dat doet, maar stil (nooit koppelen of inloggen) en met de bewaker op elke aanvraag."""

    def __init__(self, auth, tid: str, bewaker: Bewaker, naam: str = ''):
        self._bewaker, self._g, self._x = bewaker, None, None
        super().__init__(auth, tid, naam, stil=True)

    @property
    def graph(self):
        return self._g

    @graph.setter
    def graph(self, g) -> None:
        self._g = g if g is None or isinstance(g, VeiligeGraph) else VeiligeGraph(g, self._bewaker, self.id)

    @property
    def exo(self):
        return self._x

    @exo.setter
    def exo(self, x) -> None:
        self._x = x if x is None or isinstance(x, VeiligeExchange) else VeiligeExchange(x, self._bewaker)

    def rechten_starten(self) -> None:
        self.rechten_status = 'compleet'
        self.rechten_klaar.set()

    def rechten_nu(self, max_sec: float = 90) -> str | None:
        return None   # rechten aanvullen is een wijziging bij de klant: de test meldt het alleen

    def exo_herstellen(self, wacht: bool = False) -> None:
        return None

    def sp_token(self) -> str:
        return self._auth.token(self.id, 'sp:' + self.sp_admin(), interactief=False)


class _EigenLog:
    """Activiteitenlog van de test zelf: testacties horen niet tussen het gewone werk te staan."""

    def __init__(self) -> None:
        self.regels: list[str] = []

    def add(self, tenant: str, actie: str, tekst: str) -> None:
        self.regels.append(tekst)


class TestStaat:
    """De app-toestand zoals de handlers die verwachten, met alleen de testtenant erin."""

    def __init__(self, echt, auth, tenants: dict):
        self._echt, self.auth, self.tenants, self.activiteit = echt, auth, tenants, _EigenLog()

    def __getattr__(self, k):
        return getattr(self._echt, k)

    def kies(self, *a, **k):
        raise Geweigerd('Tegengehouden: de test opent geen andere klanten.')

    def vooraf_openen(self, tids) -> None:
        return None

    @property
    def klanten(self) -> list:
        """Alleen wat al geladen is. Zelf ophalen start ook het automatisch regelen van toegang (GDAP) en klantkoppelingen: dat is geen 'alleen kijken'."""
        return self._echt.klanten or []


SOORT_AT = {'SecondaryResources': 'tweede', 'TicketSecondaryResources': 'tweede', 'ChecklistItems': 'checklist', 'TicketChecklistItems': 'checklist',
            'Notes': 'notitie', 'TicketNotes': 'notitie', 'TimeEntries': 'tijd'}


class VeiligeAT:
    """Autotask: lezen vrij, wijzigen alleen op het eigen interne testticket (titel en bedrijf vlak ervoor gecontroleerd)."""

    def __init__(self, at, bewaker: Bewaker, ticket: int):
        self.at, self.bewaker, self.ticket = at, bewaker, int(ticket)

    def __getattr__(self, k):
        return getattr(self.at, k)

    def controle(self, wat: str) -> None:
        from .h_autotask import _instellingen
        from .h_zelftest import TITEL
        self.bewaker.eis(wat)
        t = (self.at.req('GET', f'Tickets/{self.ticket}') or {}).get('item') or {}
        if t.get('title') != TITEL or int(t.get('companyID') if t.get('companyID') is not None else -1) not in {0, int(_instellingen().get('internCompanyID') or 0)}:
            raise Geweigerd(f'Tegengehouden: dit is niet het interne testticket van de app ({wat}).')

    def req(self, methode: str, pad: str, body: Any = None) -> Any:
        m, p = str(methode).upper(), str(pad).strip('/')
        if m == 'GET' or (m == 'POST' and p.endswith('/query')):
            return self.at.req(methode, pad, body)
        b, wat = body if isinstance(body, dict) else {}, f'Autotask {m} {re.sub(r"[0-9]+", "#", p)[:60]}'
        g = re.match(r'^(?:Tickets/(\d+)/)?([A-Za-z]+)(?:/(\d+))?$', p)
        kind, los, nr = (g[1], g[2], g[3]) if g else (None, '', None)
        soort, van_ons = SOORT_AT.get(los), lambda i, s=None: bool(self.bewaker.reg.zoek(s or SOORT_AT.get(los), i))
        goed = b.get('ticketID') in (None, self.ticket) and kind in (None, str(self.ticket))
        if los == 'Tickets' and not kind and not nr:
            goed = goed and m == 'PATCH' and b.get('id') == self.ticket and not set(b) - {'id', 'status', 'description'}
        elif soort and m == 'POST' and not nr:
            goed = goed and (kind is not None or b.get('ticketID') == self.ticket)
        elif soort and m == 'PATCH' and not nr:
            goed = goed and van_ons(b.get('id'))
        elif soort and m == 'DELETE' and nr:
            goed = goed and van_ons(nr)
        elif los == 'BillingItemApprovalLevels' and m == 'POST' and not kind:
            goed = van_ons(b.get('timeEntryID'), 'tijd')
        else:
            goed = False
        if not goed:
            raise Geweigerd(f'Tegengehouden: dit hoort niet bij het interne testticket ({wat}).')
        self.controle(wat)
        if not (soort and m == 'POST'):
            return self.at.req(methode, pad, body)
        reg = self.bewaker.reg
        with reg.maken(soort, reg.run, ticket=self.ticket):
            r = self.at.req(methode, pad, body)
            nieuw = (r or {}).get('itemId') or ((r or {}).get('item') or {}).get('id')
            if nieuw:
                reg.gemaakt(soort, nieuw, reg.run, ticket=self.ticket)
        return r


# ---------------------------------------------------------------- fouten in gewone taal
def uitleg(e: BaseException, product: str = '', recht: str = '') -> tuple[str, str]:
    """(tekst voor de beheerder, technische details), beide zonder namen, adressen en sleutels."""
    from .h_appfouten import plek, schoon
    ruw, st = str(e) or type(e).__name__, int(getattr(e, 'status', 0) or 0)
    tech = f'{plek(e)}: {schoon(ruw, NEP.get("namen") or _NAMEN["l"], 700)}'
    hulp = f' Nodig: {recht}.' if recht else ''
    if isinstance(e, Geweigerd):
        return schoon(ruw, None, 300), tech
    if isinstance(e, AanmeldenNodig) or AANMELD_TEKST in ruw or 'interaction_required' in ruw:
        return 'Je Microsoft-aanmelding is verlopen. Meld je opnieuw aan en start de test nog een keer.', tech
    if isinstance(e, LoginFout):
        return f'Microsoft geeft geen toegang voor dit onderdeel.{hulp}', tech
    if getattr(e, 'klant_login', False):
        return 'SharePoint laat je account niet in de inhoud van de sites. Regel dit in Mapmachtigingen > Toegang via de Justdata-app.', tech
    if st in (401, 403) or re.search(r'insufficient privileges|access ?denied|unauthori[sz]ed|forbidden|geen rechten|not authorized|(401|403)\b', ruw, re.I):
        return f'Geen rechten: {product or "de dienst"} weigert deze vraag.{hulp or " Controleer de rol van je account of de rechten van de API-sleutel."}', tech
    if isinstance(e, (KeyError, TypeError, AttributeError, IndexError, NameError, ValueError, ZeroDivisionError)) and not isinstance(e, ApiFout):
        return 'Fout in de app zelf: het antwoord heeft een andere vorm dan de app verwacht. Geef de technische details door.', tech
    if st == 404:
        return f'{product or "De dienst"} kent dit niet (404). Het onderdeel staat uit, of het adres in de app klopt niet.', tech
    if st == 429:
        return f'{product or "De dienst"} is te druk (te veel vragen tegelijk). Probeer het over een paar minuten opnieuw.', tech
    if st >= 500:
        return f'Storing bij {product or "de dienst"} ({st}). Probeer het later opnieuw.', tech
    return schoon(ruw, NEP.get('namen') or _NAMEN['l'], 300), tech


_NAMEN: dict = {'l': []}   # klant- en persoonsnamen uit het geheugen, bij de start van een run gevuld


# ---------------------------------------------------------------- producten en stappen
PRODUCTEN: dict[str, dict] = {}


def product(key: str, naam: str, groep: str, maakt: list[str] | None = None, waar: str = '', niet: list[tuple] | None = None, m365: bool = False, dienst: str = '') -> None:
    PRODUCTEN[key] = {'key': key, 'naam': naam, 'groep': groep, 'maakt': maakt or [], 'waar': waar, 'm365': m365, 'dienst': dienst or naam,
                      'niet': [{'wat': a, 'waarom': b, 'zelf': z} for a, b, z in niet or []], 'lezen': [], 'schrijven': []}


def _stap(soort: str, prod: str, naam: str, na: str | None, sleutel: str, recht: str):
    def deco(fn):
        l = PRODUCTEN[prod][soort]
        l.append({'id': f'{prod}.{soort}.{sleutel or len(l) + 1}', 'sleutel': sleutel or f'{soort}{len(l) + 1}', 'product': prod, 'soort': soort, 'naam': naam, 'na': na, 'recht': recht, 'fn': fn})
        return fn
    return deco


def lees(prod: str, naam: str, na: str | None = None, sleutel: str = '', recht: str = ''):
    """Leesstap. De eerste leesstap van een product is de verbinding: lukt die niet, dan worden de andere overgeslagen."""
    return _stap('lezen', prod, naam, na, sleutel, recht)


def schrijf(prod: str, naam: str, na: str | None = None, sleutel: str = '', recht: str = ''):
    return _stap('schrijven', prod, naam, na, sleutel, recht)


def rijen(d: Any, sleutel: str) -> list:
    """Lijst uit een antwoord van een handler, met de vaste signalen 'niet gekoppeld' en 'fout' eruit vertaald."""
    if not isinstance(d, dict):
        raise ApiFout('Het antwoord is geen gegevensblok.')
    if d.get('configured') is False:
        raise Overslaan('niet gekoppeld in Instellingen')
    fout = d.get('error') or d.get('problem')
    if fout and not d.get(sleutel):
        raise ApiFout(str(fout))
    if sleutel not in d:
        raise ApiFout(f"Het antwoord mist '{sleutel}' (wel: {', '.join(sorted(map(str, d))[:12])}).")
    v = d[sleutel]
    return list(v.values()) if isinstance(v, dict) else list(v or [])


def velden(l: list, verplicht: str = '', graag: str = '') -> list[str]:
    """Heeft elk verplicht veld in minstens een regel een waarde? Ontbreekt er een, dan klopt het beeld van de app niet met de echte koppeling.
    Geeft de 'graag'-velden terug die overal leeg zijn."""
    def leeg(v: str) -> bool:
        return not any(isinstance(x, dict) and x.get(v) not in (None, '', [], {}) for x in l)
    mist = [v for v in verplicht.split() if leeg(v)]
    if mist:
        bekend = sorted({str(k) for x in l[:50] if isinstance(x, dict) for k in x})[:30]
        raise ApiFout(f"Deze velden zijn overal leeg terwijl de app ze nodig heeft: {', '.join(mist)}. Aanwezige velden: {', '.join(bekend)}.")
    return [v for v in graag.split() if leeg(v)]


def lijst(prod: str, naam: str, actie: str, sleutel: str, verplicht: str = '', graag: str = '', wat: str = 'regels', body: Any = None, leeg: str = 'ok',
          bewaar: str = '', na: str | None = None, recht: str = '', k: str = '') -> None:
    """De gewone leesstap: handler aanroepen, lijst eruit, velden nakijken, aantal melden. leeg: wat betekent nul regels ('ok', 'let' of 'fout')?"""
    def doe(r: 'Run') -> str:
        d = r.roep(actie, body(r) if callable(body) else body)
        l = rijen(d, sleutel)
        r.geheugen[bewaar or actie] = l
        if not l:
            tekst = f'Antwoord ontvangen, maar er zijn geen {wat}.'
            if leeg == 'fout':
                raise ApiFout(f'Er kwamen geen {wat} terug, terwijl die er altijd horen te zijn.')
            if leeg == 'let':
                raise LetOp(tekst + ' Of de velden kloppen is dus niet te zien.')
            return tekst
        mist = velden(l, verplicht, graag)
        tekst = f'{len(l)} {wat}' + (f', {len(verplicht.split())} velden gecontroleerd' if verplicht else '') + '.'
        if d.get('error') or d.get('errors'):
            raise LetOp(f"{tekst} De dienst meldde ook een fout: {str(d.get('error') or d.get('errors'))[:300]}")
        if mist:
            raise LetOp(f"{tekst} Overal leeg: {', '.join(mist)}.")
        return tekst
    lees(prod, naam, na, k, recht)(doe)


# ---------------------------------------------------------------- de test zelf
class Run:
    def __init__(self, staat, producten: list[str], schrijven: bool, tid: str = ''):
        self.staat, self.keuze, self.schrijven = staat, producten, bool(schrijven)
        nu = datetime.now()
        self.stempel = nu.strftime('%Y%m%d%H%M%S')
        self.naam = f'{PREFIX} {nu:%d-%m-%Y %H.%M.%S}'
        self.alias = f'testjustdatabeheer{self.stempel}'
        self.tid = str(tid or PARTNER_TENANT)
        self.eigen = self.tid.lower() == str(PARTNER_TENANT or '').lower()
        self.at = nu.isoformat(timespec='seconds')
        self.stop, self.bezig, self.fout = threading.Event(), True, ''
        self.geheugen: dict[str, Any] = {}
        self.register = Register(self.naam)
        self.stappen: list[dict] = []
        self._tenants: dict[str, Any] = {}
        self._tslot = {'lezen': threading.Lock(), 'schrijven': threading.Lock()}
        self._lk = threading.Lock()
        for p in producten:
            P = PRODUCTEN[p]
            for s in P['lezen'] + (P['schrijven'] if self.schrijven else []):
                self.stappen.append({**{k: v for k, v in s.items() if k != 'fn'}, 'status': 'wacht', 'tekst': '', 'technisch': '', 'ms': 0, '_fn': s['fn']})

    # ---------- wat stappen gebruiken
    def tenant(self, soort: str = 'lezen'):
        """Eigen (of gekozen) Microsoft 365-omgeving, een keer per run geopend: los voor lezen en voor schrijven."""
        with self._tslot[soort]:
            if soort not in self._tenants:
                schrijf_ = soort == 'schrijven'
                tid = str(PARTNER_TENANT) if schrijf_ else self.tid
                b = Bewaker(self.staat, tid, schrijf_ and self.schrijven, self.register)
                if NEP.get(soort):
                    self._tenants[soort] = NEP[soort](self, b)
                else:
                    t = TestTenant(StilleAuth(self.staat.auth), tid, b)
                    t.openen()
                    self._tenants[soort] = t
            return self._tenants[soort]

    def ctx(self, actie: str, soort: str = 'lezen', m365: bool = True) -> Ctx:
        if not m365:
            return Ctx(TestStaat(self.staat, self.staat.auth, {}), actie, '')   # type: ignore[arg-type]
        t = self.tenant(soort)
        return Ctx(TestStaat(self.staat, StilleAuth(self.staat.auth), {t.id: t}), actie, t.id)   # type: ignore[arg-type]

    def roep(self, actie: str, body: dict | None = None) -> dict:
        """Een leesactie van de app, via dezelfde handler als het scherm. Alleen acties die de server als lezen kent."""
        from .server import LEES
        if actie not in LEES and actie not in ('un.status', 'un.overzicht'):
            raise Geweigerd(f'Tegengehouden: {actie} is geen leesactie.')
        fn = API.get(actie)
        if not fn:
            raise ApiFout(f'De actie {actie} bestaat niet in deze versie.')
        m365 = bool(PRODUCTEN[self.nu()]['m365'])
        c, b = self.ctx(actie, 'lezen', m365), dict(body or {})
        return (NEP['roep'](self, actie, fn, c, b) if NEP.get('roep') else fn(c, b)) or {}

    def doe(self, actie: str, body: dict) -> dict:
        """Een wijziging in de testomgeving via de echte handler van de app. De bewaker zit in de tenant zelf."""
        fn = ECHT.get(actie)
        if not fn:
            raise Geweigerd(f'Tegengehouden: {actie} hoort niet bij de test.')
        m365 = actie.split('.')[0] not in ('sd', 'sc', 'doc', 'mail')   # die vier controleert h_livetest_schrijf vlak ervoor op ticket, organisatie of adres
        c = self.ctx(actie, 'schrijven', m365)
        if m365:
            c.t._bewaker.eis(actie, c.t.id)
        else:
            self.bewaker.eis(actie)
        r = fn(c, body) or {}
        fout = [x for x in c.log if str(x).startswith(('FOUT', 'Niet gelukt'))]   # sommige acties melden een deelfout alleen in het log
        if fout:
            raise ApiFout(' '.join(fout)[:400])
        return r

    @property
    def bewaker(self) -> Bewaker:
        """Bewaker voor alles buiten Microsoft 365 (Autotask, IT Glue, agenda, opslag)."""
        with self._lk:
            if '_b' not in self.__dict__:
                self.__dict__['_b'] = Bewaker(self.staat, str(PARTNER_TENANT), self.schrijven, self.register)
            return self.__dict__['_b']

    def nu(self) -> str:
        return getattr(_LOKAAL, 'product', '')

    def meld(self, tekst: str) -> None:
        """Tussenstand in de lopende stap ('Exchange heeft het postvak nog niet klaar...')."""
        s = getattr(_LOKAAL, 'stap', None)
        if s is not None:
            s['tekst'] = tekst

    def herhaal(self, fn: Callable[[], Any], sec: float = 90, pauze: float = 4, wat: str = '', klopt: Callable[[Any], bool] = bool, door: bool = False) -> Any:
        """Microsoft en Autotask laten een wijziging soms pas na even zien: opnieuw vragen tot het klopt, met een harde grens.
        door: ook na stoppen doorgaan (alleen bij opruimen)."""
        eind, laatste = time.time() + sec, None
        pauze = NEP.get('pauze', pauze)
        while True:
            try:
                v, laatste = fn(), None
                if klopt(v):
                    return v
            except ApiFout as e:
                if isinstance(e, Geweigerd) or getattr(e, 'status', 0) in (401, 403):
                    raise
                laatste = e
            if self.stop.is_set() and not door:
                raise Overslaan('je hebt de test gestopt')
            if time.time() + pauze > eind:
                if laatste:
                    raise laatste
                raise ApiFout(f"{wat or 'De wijziging'} is na {int(sec)} seconden nog niet terug te zien.")
            if wat:
                self.meld(f'{wat}: nog niet zichtbaar, opnieuw kijken...')
            time.sleep(pauze)

    # ---------- uitvoeren
    def _een(self, s: dict, uitkomst: dict) -> None:
        P = PRODUCTEN[s['product']]
        eerst = PRODUCTEN[s['product']][s['soort']][0]['sleutel']
        nodig = s['na'] or (eerst if s['sleutel'] != eerst else '')
        if self.stop.is_set() and not s['sleutel'].startswith('opruimen'):
            s.update(status='over', tekst='Je hebt de test gestopt.')
        elif nodig and uitkomst.get((s['soort'], nodig)) not in ('ok', 'let') and not s['sleutel'].startswith('opruimen'):
            vorige = next((x for x in self.stappen if x['product'] == s['product'] and x['soort'] == s['soort'] and x['sleutel'] == nodig), {})
            reden = vorige.get('tekst') if vorige.get('status') == 'over' else ''
            s.update(status='over', tekst=reden or f"Dit bouwt voort op '{vorige.get('naam') or nodig}', en dat lukte niet.")
        else:
            self._uitvoeren(s, P)
        uitkomst[(s['soort'], s['sleutel'])] = s['status']

    def _uitvoeren(self, s: dict, P: dict) -> None:
        s['status'] = 'bezig'
        t0, klaar = time.time(), {}

        def werk() -> None:
            _LOKAAL.product, _LOKAAL.stap = s['product'], s
            try:
                with achtergrond():
                    klaar['r'] = s['_fn'](self)
            except BaseException as e:  # noqa: BLE001
                klaar['e'] = e
        if s['soort'] == 'lezen':   # een leesstap verandert niets: bij stoppen of te lang wachten kan de test verder zonder hem
            th = threading.Thread(target=werk, daemon=True, name=f"livetest-{s['id']}"[:40])
            th.start()
            while th.is_alive():
                th.join(0.15)
                if self.stop.is_set() and th.is_alive():
                    s.update(status='over', tekst='Je hebt de test gestopt.', ms=int((time.time() - t0) * 1000))
                    return
                if time.time() - t0 > LEES_MAX:
                    s.update(status='fout', tekst=f'Geen antwoord binnen {LEES_MAX // 60} minuten.', technisch='time-out van de test', ms=int((time.time() - t0) * 1000))
                    return
        else:
            werk()
        s['ms'] = int((time.time() - t0) * 1000)
        from .h_appfouten import schoon
        namen = NEP.get('namen') or _NAMEN['l']
        e = klaar.get('e')
        if e is None:
            s.update(status='ok', tekst=schoon(klaar.get('r') or 'Gelukt.', namen, 400))
        elif isinstance(e, Overslaan):
            s.update(status='over', tekst=(lambda x: x[:1].upper() + x[1:])(schoon(e, namen, 300).rstrip('.') + '.'))
        elif isinstance(e, LetOp):
            s.update(status='let', tekst=schoon(e, namen, 400))
        else:
            tekst, tech = uitleg(e, P['dienst'], s['recht'])
            s.update(status='fout', tekst=tekst, technisch=tech)
            log.info('Livetest %s: niet gelukt (%s)', s['id'], tech[:300])
            if not isinstance(e, (ApiFout, LoginFout)):
                log.info('Livetest %s: %s', s['id'], ' | '.join(f'{Path(f.filename).name}:{f.lineno}' for f in traceback.extract_tb(e.__traceback__)[-5:]))

    def _product(self, p: str) -> None:
        _LOKAAL.product = p
        mijn = [s for s in self.stappen if s['product'] == p]
        uitkomst: dict = {}
        try:
            for s in [x for x in mijn if x['soort'] == 'lezen']:
                self._een(s, uitkomst)
            for s in [x for x in mijn if x['soort'] == 'schrijven']:
                self._een(s, uitkomst)
        finally:
            if self.schrijven and PRODUCTEN[p]['schrijven']:   # vangnet: wat de opruimstap niet haalde (of wat na een fout bleef staan)
                try:
                    from .h_livetest_schrijf import opruimen
                    with achtergrond():
                        rest = opruimen(self, p)
                    if rest['fout']:
                        log.info('Livetest %s: %d testobject(en) niet opgeruimd', p, len(rest['fout']))
                except Exception as e:  # noqa: BLE001
                    log.info('Livetest opruimen %s: %s', p, type(e).__name__)
            for s in mijn:
                if s['status'] in ('wacht', 'bezig'):
                    s.update(status='over', tekst=s['tekst'] or 'Overgeslagen.')
            _bewaar(self, p)

    def draai(self) -> None:
        from .h_appfouten import namen_van
        from .h_backup import _AUTH
        echt_auth = self.staat.auth
        try:
            _NAMEN['l'] = namen_van(self.staat)
            _AUTH['auth'] = echt_auth
            with achtergrond():
                with Draden(max_workers=TEGELIJK) as ex:
                    for f in [ex.submit(self._product, p) for p in self.keuze]:
                        try:
                            f.result()
                        except Exception as e:  # noqa: BLE001
                            log.info('Livetest product: %s', type(e).__name__)
        except Exception as e:  # noqa: BLE001
            self.fout = uitleg(e)[0]
        finally:
            if isinstance(_AUTH.get('auth'), StilleAuth):   # de schermen werken altijd met de gewone aanmelding
                _AUTH['auth'] = echt_auth
            self.bezig = False
            t = telling(self.stappen)
            log.info('Livetest klaar (%s): %d gelukt, %d let op, %d niet gelukt, %d overgeslagen', 'met aanmaken' if self.schrijven else 'alleen kijken', t['ok'], t['let'], t['fout'], t['over'])


_LOKAAL = threading.local()
_RUN: dict[str, Any] = {'r': None}
_slot = threading.Lock()


def telling(stappen: list[dict]) -> dict:
    return {k: sum(1 for s in stappen if s['status'] == k) for k in ('ok', 'let', 'fout', 'over', 'wacht', 'bezig')} | {'ms': sum(int(s.get('ms') or 0) for s in stappen)}


def _stap_uit(s: dict) -> dict:
    return {k: s.get(k) for k in ('id', 'product', 'soort', 'naam', 'status', 'tekst', 'technisch', 'ms')}


def _bestand() -> str:
    return NEP.get('bestand') or BESTAND


def _bewaar(r: Run, p: str) -> None:
    """Uitkomst per product bewaren op deze computer; andere producten houden hun laatste uitkomst."""
    from . import __version__
    with _slot:
        d = lokaal.lees(_bestand(), {}) or {}
        d = d if isinstance(d, dict) else {}
        mijn = [_stap_uit(s) for s in r.stappen if s['product'] == p]
        d.setdefault('producten', {})[p] = {'at': r.at, 'versie': __version__, 'schrijven': r.schrijven, 'klant': not r.eigen, 'stappen': mijn}
        lokaal.schrijf(_bestand(), d)


def stand() -> dict:
    """Laatste uitkomst per product, met de lopende test er live overheen."""
    from . import __version__
    r: Run | None = _RUN['r']
    d = (lokaal.lees(_bestand(), {}) or {}).get('producten') or {}
    uit = {k: v for k, v in d.items() if k in PRODUCTEN and isinstance(v, dict)}
    if r and (r.bezig or r.at):
        for p in r.keuze:
            if r.bezig or p not in uit:
                uit[p] = {'at': r.at, 'versie': __version__, 'schrijven': r.schrijven, 'klant': not r.eigen, 'stappen': [_stap_uit(s) for s in r.stappen if s['product'] == p]}
    lijst_ = [{'key': k, 'naam': PRODUCTEN[k]['naam'], **uit[k], 'telling': telling(uit[k]['stappen'])} for k in PRODUCTEN if k in uit]
    bezig = bool(r and r.bezig)
    return {'bezig': bezig, 'stopt': bool(bezig and r.stop.is_set()), 'schrijven': bool(r and r.schrijven), 'keuze': list(r.keuze) if r else [], 'fout': r.fout if r else '',
            'producten': lijst_, 'telling': telling([s for p in lijst_ for s in p['stappen']]), 'nu': telling(r.stappen) if bezig else None, 'totaal': len(r.stappen) if bezig else 0}


def als_tekst(alleen_fout: bool = False) -> str:
    """Uitkomst als gewone tekst om te kopieren (geen klant- of persoonsnamen: die staan er nergens in)."""
    from . import __version__
    st = stand()
    t = st['telling']
    regels = [f'Werkt alles? Justdata beheer {__version__}, {datetime.now():%d-%m-%Y %H:%M}', f"Totaal: {t['ok']} gelukt, {t['let']} let op, {t['fout']} niet gelukt, {t['over']} overgeslagen"]
    for p in st['producten']:
        stappen = [s for s in p['stappen'] if not alleen_fout or s['status'] in ('fout', 'let')]
        if not stappen:
            continue
        x = p['telling']
        regels += ['', f"{p['naam']} ({datetime.fromisoformat(p['at']):%d-%m-%Y %H:%M}, {'kijken en aanmaken' if p['schrijven'] else 'alleen kijken'}"
                       f"{', bij een klant' if p.get('klant') else ''}): {x['ok']} gelukt, {x['let']} let op, {x['fout']} niet gelukt, {x['over']} overgeslagen"]
        for s in stappen:
            regels.append(f"- [{STATUS.get(s['status'], s['status'])}] {s['naam']}: {s['tekst']} ({s['ms'] / 1000:.1f} s)")
            if s.get('technisch') and s['status'] == 'fout':
                regels.append(f"    technisch: {s['technisch']}")
    return '\n'.join(regels)


# Echte handlers voor de schrijfstappen, vastgelegd bij het laden: de testmodus vervangt API later, de livetest bewijst altijd de echte code
ECHT: dict[str, Callable] = {}
SCHRIJF_ACTIES = ('user.create', 'user.get', 'user.update', 'user.block', 'user.restore', 'users.bulkdelete', 'group.create', 'group.members', 'group.add', 'group.remove',
                  'group.rename', 'group.delete', 'cal.get', 'cal.set', 'cal.remove', 'ar.get', 'ar.set', 'spm.folders', 'spm.libs', 'spm.perms', 'spm.grant', 'spm.revoke', 'spm.inherit',
                  'in.profile.new', 'in.profile.save', 'in.profile.detail', 'in.profile.delete',
                  'sd.notitie.wijzig', 'sd.notitie.weg', 'sd.tijd.wijzig', 'sd.tijd.weg', 'sc.nieuw', 'sc.wijzig', 'sc.verwijder', 'sc.lijst', 'doc.nieuw', 'mail.test')


def _vastleggen() -> None:
    from . import (h_afwezig, h_documentatie, h_gebruikers, h_gebruikers_bulk, h_groepen, h_intune, h_m365extra, h_mail, h_profielbewerken,  # noqa: F401
                   h_servicecall, h_spmappen, h_ticket)
    for a in SCHRIJF_ACTIES:
        if a in API:
            ECHT.setdefault(a, API[a])


_vastleggen()
from . import h_livetest_lees, h_livetest_schrijf  # noqa: E402,F401  (vullen PRODUCTEN)


# ---------------------------------------------------------------- acties voor het scherm
@api('lt.opties')
def lt_opties(c: Ctx, b: dict) -> dict:
    """Wat er te testen is: per product de stappen, wat er wordt aangemaakt, en wat alleen met de hand te proberen is."""
    eis(c)
    klanten = [{'id': k['id'], 'name': k.get('name') or ''} for k in (c.staat.klanten or []) if k.get('id') and not k.get('own') and k.get('access')]
    return {'producten': [{'key': p['key'], 'naam': p['naam'], 'groep': p['groep'], 'm365': p['m365'], 'lezen': [s['naam'] for s in p['lezen']],
                           'schrijven': [s['naam'] for s in p['schrijven']], 'maakt': p['maakt'], 'waar': p['waar'], 'niet': p['niet']} for p in PRODUCTEN.values()],
            'klanten': sorted(klanten, key=lambda k: k['name'].lower()), 'naam': f'{PREFIX} <datum en tijd>',
            'resten': len([x for x in Register.alles()]) if not (_RUN['r'] and _RUN['r'].bezig) else 0}


@api('lt.start')
def lt_start(c: Ctx, b: dict) -> dict:
    """{producten: [key], schrijven, akkoord, tid?}: test starten (een tegelijk). Aanmaken alleen na akkoord en alleen in de eigen omgeving."""
    eis(c)
    keuze = [p for p in PRODUCTEN if p in set(map(str, b.get('producten') or []))]
    if not keuze:
        raise ApiFout('Kies minstens een product.')
    schrijven, tid = b.get('schrijven') is True, str(b.get('tid') or '').strip()
    if schrijven and b.get('akkoord') is not True:
        raise ApiFout('Bevestig eerst wat de test aanmaakt.')
    if schrijven and tid and tid.lower() != str(PARTNER_TENANT or '').lower():
        raise Geweigerd('Aanmaken en opruimen kan alleen in de eigen Justdata-omgeving, nooit bij een klant.')
    if tid and tid.lower() != str(PARTNER_TENANT or '').lower() and not any(k.get('id') == tid for k in c.staat.klanten or []):
        raise ApiFout('Deze klant staat niet in het klantenoverzicht.')
    with _slot:
        if _RUN['r'] and _RUN['r'].bezig:
            raise ApiFout('Er loopt al een test. Wacht tot die klaar is, of stop hem.')
        r = _RUN['r'] = Run(c.staat, keuze, schrijven, tid)
    log.info('Livetest gestart: %s (%s)', ', '.join(keuze), 'met aanmaken en opruimen' if schrijven else 'alleen kijken')
    threading.Thread(target=r.draai, daemon=True, name='livetest').start()
    return stand()


@api('lt.stand')
def lt_stand(c: Ctx, b: dict) -> dict:
    eis(c)
    return stand()


@api('lt.stop')
def lt_stop(c: Ctx, b: dict) -> dict:
    """Stoppen: lopende stap afmaken, de rest overslaan. Wat is aangemaakt wordt wel opgeruimd."""
    eis(c)
    if _RUN['r'] and _RUN['r'].bezig:
        _RUN['r'].stop.set()
    return stand()


@api('lt.tekst')
def lt_tekst(c: Ctx, b: dict) -> dict:
    eis(c)
    return {'text': als_tekst(bool(b.get('fout')))}


@api('lt.fouten')
def lt_fouten(c: Ctx, b: dict) -> dict:
    """Fouten die collega's in de app kregen (gedeelde lijst, zie h_appfouten)."""
    eis(c)
    from . import h_appfouten as F
    from .h_backup import _zet_auth
    _zet_auth(c)
    return {'fouten': F.lijst(bool(b.get('fresh')))}


@api('lt.fout.weg')
def lt_fout_weg(c: Ctx, b: dict) -> dict:
    """{ids}: 'Opgelost'. Komt de fout daarna terug, dan verschijnt hij opnieuw."""
    eis(c)
    from . import h_appfouten as F
    from .h_backup import _zet_auth
    _zet_auth(c)
    ids = [str(i) for i in b.get('ids') or ([b['id']] if b.get('id') else [])]
    if not ids:
        raise ApiFout('Kies de regel die is opgelost.')
    return {'fouten': F.weg(ids)}
