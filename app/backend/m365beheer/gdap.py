"""GDAP-toegang: welke rollen heb jij werkelijk bij een klant, en ontbrekende toegangstoewijzingen regelen.

Een GDAP-relatie bevat rollen, maar die gelden pas als ze via een "toegangstoewijzing" aan een beveiligingsgroep
in de Justdata-tenant zijn toegewezen. Zonder toewijzing aan een groep waar jij in zit heb je bij die klant niets.

Afspraak (Justdata): ontbrekende toewijzingen gaan naar de groep AdminAgents, met alle rollen uit de relatie
behalve Global Administrator. Daarmee werken alle functies van de app, inclusief het automatisch koppelen
(Application Administrator / Cloud Application Administrator).
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timezone

from .clients import ApiFout, Graph, parallel

log = logging.getLogger('m365beheer')

GROEP_NAAM = 'AdminAgents'
GLOBAL_ADMIN = '62e90394-69f5-4237-9190-012177145e10'
KOPPEL_ROLLEN = {'9b895d92-2cd3-44c7-9d02-a6ac2d5ea5c3', '158c047a-c907-4556-b7ef-446551a6b5f7'}   # (Cloud) Application Administrator
REL = '/tenantRelationships/delegatedAdminRelationships'


class GdapInfo:
    """Gegevens uit de Justdata-tenant: jouw groepen en de AdminAgents-groep (eenmalig per sessie opgehaald)."""

    def __init__(self, partner: Graph):
        self.p = partner
        self._lock = threading.Lock()
        self._groepen: set[str] | None = None
        self._admin_agents: str | None = None

    def mijn_groepen(self) -> set[str]:
        with self._lock:
            if self._groepen is None:
                self._groepen = {g['id'] for g in self.p.all('/me/transitiveMemberOf/microsoft.graph.group?$select=id&$top=999')}
            return self._groepen

    def admin_agents(self) -> str:
        with self._lock:
            if self._admin_agents is None:
                v = self.p.get(f"/groups?$filter=displayName eq '{GROEP_NAAM}'&$select=id").get('value') or []
                if not v:
                    raise ApiFout(f'De groep {GROEP_NAAM} bestaat niet in de Justdata-tenant.')
                self._admin_agents = v[0]['id']
            return self._admin_agents


def toewijzingen(p: Graph, rel_id: str) -> list[dict]:
    return [a for a in p.all(f'{REL}/{rel_id}/accessAssignments') if a.get('status') not in ('deleted', 'deleting', 'error')]


_AA_CACHE: dict[str, tuple[float, list]] = {}
AA_TTL = 1800


def _heeft_toegang(aa: list, mijn: set[str]) -> bool:
    return any(a.get('status') == 'active' and (a.get('accessContainer') or {}).get('accessContainerId') in mijn for a in aa)


def groep_toegang(relaties: list[dict], groep: str) -> dict[str, bool]:
    """v2.126.5: per klant: heeft de groep (AdminAgents) een actieve toewijzing met een koppelrol? Alleen uit wat effectieve_rollen al
    ophaalde (_AA_CACHE), dus zonder extra aanvragen."""
    uit: dict[str, bool] = {}
    for rel in relaties:
        tid = (rel.get('customer') or {}).get('tenantId')
        aa = (_AA_CACHE.get(rel['id']) or (0, []))[1]
        ok = any(a.get('status') == 'active' and (a.get('accessContainer') or {}).get('accessContainerId') == groep
                 and KOPPEL_ROLLEN & {x['roleDefinitionId'] for x in (a.get('accessDetails') or {}).get('unifiedRoles') or []} for a in aa)
        uit[tid] = uit.get(tid, False) or ok
    return uit


def vergeet_toewijzingen(rel_id: str | None = None) -> None:
    if rel_id:
        _AA_CACHE.pop(rel_id, None)
    else:
        _AA_CACHE.clear()


def effectieve_rollen(p: Graph, relaties: list[dict], mijn: set[str]) -> dict[str, set[str]]:
    """Per klant: de rol-ID's die jij via je groepen werkelijk hebt (alle relaties, parallel opgehaald)."""
    # v2.124.3: per relatie ~1,5 s bij Microsoft en ~150 relaties. Relaties waar je al toegang hebt veranderen zelden: die
    # 30 minuten onthouden. Relaties zonder toegang (daar kan net iets geregeld zijn) worden altijd vers opgehaald.
    nu = time.time()
    r: dict = {}
    vers_nodig = []
    for rel in relaties:
        c = _AA_CACHE.get(rel['id'])
        if c and nu - c[0] < AA_TTL and _heeft_toegang(c[1], mijn):
            r[rel['id']] = c[1]
        else:
            vers_nodig.append(rel['id'])
    if vers_nodig:
        vers = parallel({rid: (lambda rid=rid: toewijzingen(p, rid)) for rid in vers_nodig})
        for rid, aa in vers.items():
            r[rid] = aa
            if not isinstance(aa, Exception):
                _AA_CACHE[rid] = (nu, aa)
    uit: dict[str, set[str]] = {}
    for rel in relaties:
        tid = (rel.get('customer') or {}).get('tenantId')
        rollen = uit.setdefault(tid, set())
        aa = r.get(rel['id'])
        if isinstance(aa, Exception):
            continue
        for a in aa:
            if a.get('status') == 'active' and (a.get('accessContainer') or {}).get('accessContainerId') in mijn:
                rollen |= {x['roleDefinitionId'] for x in (a.get('accessDetails') or {}).get('unifiedRoles') or []}
    return uit


# v2.104.7: rollen die Microsoft bij een relatie niet aan een groep wil toewijzen (de toewijzing wordt actief zonder die rol).
# Zonder dit onthouden vulde de app de toewijzing elke 10 minuten opnieuw aan (logboek: steeds 'aangemaakt/aangevuld').
GEWEIGERD: dict[str, set[str]] = {}
HANGT_MIN = 15   # toewijzing langer dan dit op 'pending' = vastgelopen bij Microsoft: weghalen en opnieuw aanmaken


def _minuten_oud(a: dict) -> int:
    # Microsoft geeft 7 cijfers achter de komma (fromisoformat weigert dat): alleen tot op de seconde lezen, altijd UTC.
    # Aanmaaktijd: een toewijzing die nooit actief werd, telt vanaf het begin (lastModified verspringt bij elke poging).
    t = str(a.get('createdDateTime') or a.get('lastModifiedDateTime') or '')[:19]
    try:
        return int((datetime.now(timezone.utc) - datetime.strptime(t, '%Y-%m-%dT%H:%M:%S').replace(tzinfo=timezone.utc)).total_seconds() // 60)
    except ValueError:
        log.info('GDAP-toewijzing: tijd niet te lezen (%r)', t)
        return 0


def _toewijzing_weg(p: Graph, rid: str, a: dict) -> None:
    """Toewijzing verwijderen en wachten tot Microsoft hem kwijt is (anders weigert een nieuwe met dezelfde groep)."""
    try:
        p.req('DELETE', f"{REL}/{rid}/accessAssignments/{a['id']}", headers={'If-Match': a.get('@odata.etag', '*')})
    except ApiFout as e:
        log.warning('Vastgelopen GDAP-toewijzing verwijderen: %s', str(e)[:300])
    begin = time.time()
    while time.time() - begin < 180:
        try:
            st = p.get(f"{REL}/{rid}/accessAssignments/{a['id']}").get('status')
        except ApiFout:
            return   # weg (404)
        if st in ('deleted', None):
            return
        time.sleep(5)


def _beste_relatie(relaties: list[dict]) -> dict:
    """Voorkeur: een eigen relatie (niet die van Lighthouse) met de meeste rollen."""
    def score(r: dict) -> tuple:
        rollen = (r.get('accessDetails') or {}).get('unifiedRoles') or []
        return (not str(r.get('displayName', '')).startswith('NC-LHSetup'), bool(KOPPEL_ROLLEN & {x['roleDefinitionId'] for x in rollen}), len(rollen))
    return max(relaties, key=score)


STATUS_NL = {'created': 'aangemaakt, maar nog niet naar de klant verstuurd', 'approvalPending': 'wacht op goedkeuring door de klant',
             'activating': 'is goedgekeurd en wordt door Microsoft geactiveerd', 'active': 'actief', 'expired': 'verlopen',
             'terminated': 'beëindigd', 'terminationRequested': 'wordt beëindigd'}


def goedkeuringslink(rel_id: str) -> str:
    """Link die de klant (Global Administrator) opent om een GDAP-relatie goed te keuren."""
    return f'https://admin.microsoft.com/AdminPortal/Home#/partners/invitation/granularAdminRelationships/{rel_id}'


def relaties_van(p: Graph, tid: str) -> list[dict]:
    """Alle relaties met deze klant die nog lopen of eraan komen (dus niet verlopen of beëindigd)."""
    return [r for r in p.all(REL) if (r.get('customer') or {}).get('tenantId') == tid
            and r.get('status') in ('created', 'approvalPending', 'activating', 'active')]


class GdapMelding(ApiFout):
    """Duidelijke uitleg over de GDAP-situatie bij een klant, met eventueel een goedkeuringslink."""
    def __init__(self, tekst: str, link: str = '', status: str = ''):
        super().__init__(tekst)
        self.link, self.gdap_status = link, status


def toegang_regelen(info: GdapInfo, tid: str, voortgang=None, max_sec: int = 300) -> bool:
    """Zorgt dat AdminAgents bij deze klant een actieve toewijzing heeft met alle rollen uit de relatie behalve
    Global Administrator. Geeft True als er iets is aangemaakt of aangevuld. Wacht tot de toewijzing actief is."""
    meld = voortgang or (lambda t: None)
    p = info.p
    meld('GDAP-relaties van de klant controleren...')
    alle = relaties_van(p, tid)
    relaties = [r for r in alle if r.get('status') == 'active']
    onderweg = [r for r in alle if r.get('status') != 'active' and KOPPEL_ROLLEN & {x['roleDefinitionId'] for x in (r.get('accessDetails') or {}).get('unifiedRoles') or []}]
    groep = info.admin_agents()
    mijn = info.mijn_groepen()
    # Heb je via bestaande toewijzingen al ALLE rollen van de relatie (behalve Global Administrator)? Dan hoeft er niets te gebeuren.
    # (v2.104.6: eerder was alleen de koppelrol genoeg, waardoor bij een nieuwe relatie Exchange, gebruikers enz. konden ontbreken.)
    # v2.126.5: het gaat om de groep AdminAgents (daar zitten alle collega's in), niet alleen om jezelf. De directie had bij sommige
    # klanten toegang via een andere groep; dan regelde de app niets en kregen collega's bij die klanten geen toegang.
    if relaties:
        eff = effectieve_rollen(p, relaties, {groep}).get(tid, set())
        if KOPPEL_ROLLEN & eff:
            beste = _beste_relatie(relaties)
            nodig = {x['roleDefinitionId'] for x in (beste.get('accessDetails') or {}).get('unifiedRoles') or []} - {GLOBAL_ADMIN}
            if nodig - GEWEIGERD.get(beste['id'], set()) <= eff:
                if groep not in mijn and not (KOPPEL_ROLLEN & effectieve_rollen(p, relaties, mijn).get(tid, set())):
                    raise GdapMelding(f'Je account zit niet in de groep {GROEP_NAAM} in de Justdata-tenant. Vraag de directie om je toe te voegen.')
                return False
    bruikbaar = [r for r in relaties if KOPPEL_ROLLEN & {x['roleDefinitionId'] for x in (r.get('accessDetails') or {}).get('unifiedRoles') or []}]
    if not bruikbaar:
        if onderweg:   # er komt een nieuwe relatie aan: precies uitleggen waar die staat
            r = onderweg[0]
            st = r.get('status')
            if st == 'approvalPending':
                raise GdapMelding(f"De nieuwe GDAP-relatie '{r.get('displayName')}' {STATUS_NL[st]}. Stuur de klant de goedkeuringslink; "
                                  'zodra de klant heeft goedgekeurd regelt de app de rest automatisch.', goedkeuringslink(r['id']), st)
            if st == 'activating':
                raise GdapMelding(f"De nieuwe GDAP-relatie '{r.get('displayName')}' {STATUS_NL[st]}. Dat duurt meestal enkele minuten; "
                                  'probeer het daarna opnieuw.', '', st)
            raise GdapMelding(f"De nieuwe GDAP-relatie '{r.get('displayName')}' is {STATUS_NL.get(st, st)}. Verstuur hem in het partnerportaal "
                              'naar de klant (Goedkeuring aanvragen).', 'https://partner.microsoft.com/dashboard/v2/customers/list', st)
        if not relaties:
            raise GdapMelding('Er is geen actieve GDAP-relatie met deze klant. Maak er een aan in het partnerportaal en laat de klant hem goedkeuren.',
                              'https://partner.microsoft.com/dashboard/v2/customers/list', 'none')
        raise GdapMelding('De GDAP-relatie met deze klant bevat geen Application Administrator of Cloud Application Administrator. '
                          'Daardoor kan de app niet gekoppeld worden. Maak in het partnerportaal een nieuwe relatie met die rol en laat de klant hem goedkeuren.',
                          'https://partner.microsoft.com/dashboard/v2/customers/list', 'roles')
    rel = _beste_relatie(bruikbaar)
    gewenst = [x['roleDefinitionId'] for x in (rel.get('accessDetails') or {}).get('unifiedRoles') or [] if x['roleDefinitionId'] != GLOBAL_ADMIN]
    bestaand = next((a for a in toewijzingen(p, rel['id']) if (a.get('accessContainer') or {}).get('accessContainerId') == groep), None)
    body = {'accessDetails': {'unifiedRoles': [{'roleDefinitionId': x} for x in gewenst]}}
    if bestaand:
        heeft = {x['roleDefinitionId'] for x in (bestaand.get('accessDetails') or {}).get('unifiedRoles') or []}
        if set(gewenst) - GEWEIGERD.get(rel['id'], set()) <= heeft and bestaand.get('status') == 'active':
            if groep not in mijn and not (KOPPEL_ROLLEN & effectieve_rollen(p, relaties, mijn).get(tid, set())):
                raise GdapMelding(f'Je account zit niet in de groep {GROEP_NAAM}. Vraag een beheerder om je toe te voegen.')
            return False
        oud = _minuten_oud(bestaand)
        if bestaand.get('status') in ('pending', 'created', 'error') and (bestaand.get('status') == 'error' or oud >= HANGT_MIN):
            # v2.104.8: Microsoft liet een toewijzing bij een klant ruim een half uur op 'pending' staan (0 rollen). Weghalen en opnieuw.
            log.warning('GDAP-toewijzing %s bij %s staat al %d min op %s; verwijderen en opnieuw aanmaken', bestaand['id'], tid, oud, bestaand.get('status'))
            meld(f"De GDAP-toewijzing hangt al {oud} minuten bij Microsoft; opnieuw aanmaken...")
            _toewijzing_weg(p, rel['id'], bestaand)
            bestaand = None
        elif set(gewenst) <= heeft and bestaand.get('status') in ('pending', 'created'):
            meld('Er loopt al een GDAP-toewijzing; wachten tot Microsoft die heeft geactiveerd...')   # niet opnieuw aanmaken
        else:
            meld(f"GDAP-toewijzing aanvullen op relatie '{rel.get('displayName')}'...")
            p.req('PATCH', f"{REL}/{rel['id']}/accessAssignments/{bestaand['id']}", body, headers={'If-Match': bestaand.get('@odata.etag', '*')})
    heeft_al = bool(bestaand)
    if bestaand:
        aid = bestaand['id']
    else:
        meld(f"GDAP-toewijzing aanmaken op relatie '{rel.get('displayName')}' (AdminAgents, {len(gewenst)} rollen)...")
        nieuw = p.post(f"{REL}/{rel['id']}/accessAssignments",
                       {**body, 'accessContainer': {'accessContainerId': groep, 'accessContainerType': 'securityGroup'}})
        aid = nieuw['id']
    log.info('GDAP-toewijzing aangemaakt/aangevuld voor %s (relatie %s, %d rollen; bestond: %s, status %s, had %d)', tid, rel.get('displayName'), len(gewenst),
             heeft_al, (bestaand or {}).get('status'), len(heeft) if bestaand else 0)
    # Wachten tot Microsoft de toewijzing heeft verwerkt (in de praktijk 1 tot 3 minuten)
    begin = time.time()
    while time.time() - begin < max_sec:
        a = p.get(f"{REL}/{rel['id']}/accessAssignments/{aid}")
        if a.get('status') == 'active':
            na = {x['roleDefinitionId'] for x in (a.get('accessDetails') or {}).get('unifiedRoles') or []}
            weg = set(gewenst) - na
            if weg and na:
                GEWEIGERD[rel['id']] = weg
                log.warning('GDAP-toewijzing bij %s actief, maar Microsoft wees %d rol(len) niet toe: %s', tid, len(weg), ', '.join(sorted(weg)))
            return True
        if a.get('status') == 'error':
            raise GdapMelding('Microsoft kon de GDAP-toewijzing niet verwerken. Probeer het later opnieuw.')
        meld(f'Wachten tot Microsoft de GDAP-toewijzing activeert ({int(time.time() - begin)} s, meestal 1 tot 3 minuten)...')
        time.sleep(5)
    raise GdapMelding('De GDAP-toewijzing is aangemaakt, maar Microsoft heeft hem na 5 minuten nog niet geactiveerd. '
                      'Probeer het later opnieuw; de app gaat dan verder waar hij was.', '', 'pending')
