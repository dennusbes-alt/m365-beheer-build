"""Inloggen, klantenoverzicht (GDAP) en wisselen van klant."""
from __future__ import annotations

import logging
import threading
import time
from .clients import Draden as ThreadPoolExecutor
from datetime import datetime, timezone

from . import __version__, lokaal
from .clients import ACHTER_POOL, POOL, ApiFout, Graph, achtergrond, parallel, achtergrond_fn
from .common import voorladen
from .gdap import KOPPEL_ROLLEN, STATUS_NL, effectieve_rollen, goedkeuringslink
from .context import Ctx, Tenant, api
from .rechten import is_scherm

log = logging.getLogger('m365beheer')

AGENDA_ROLLEN = [
    ('Owner', 'Eigenaar - alles, ook rechten beheren'),
    ('PublishingEditor', 'Publicerende bewerker - maken, bewerken, verwijderen, submappen'),
    ('Editor', 'Bewerker - maken, bewerken en verwijderen van alle afspraken'),
    ('PublishingAuthor', 'Publicerende auteur - maken, eigen afspraken bewerken, submappen'),
    ('Author', 'Auteur - maken, eigen afspraken bewerken en verwijderen'),
    ('NonEditingAuthor', 'Auteur zonder bewerken - maken, eigen afspraken verwijderen'),
    ('Reviewer', 'Lezer - alle afspraken lezen'),
    ('Contributor', 'Bijdrager - alleen afspraken aanmaken'),
    ('LimitedDetails', 'Beperkte details - vrij/bezet, onderwerp en locatie'),
    ('AvailabilityOnly', 'Alleen beschikbaarheid - alleen vrij/bezet'),
    ('None', 'Geen toegang'),
]

# Entra-rolsjablonen (roleDefinitionId in GDAP) -> leesbare naam
ROLNAMEN = {
    '62e90394-69f5-4237-9190-012177145e10': 'Global Administrator',
    'fe930be7-5e62-47db-91af-98c3a49a38b1': 'User Administrator',
    '4d6ac14f-3453-41d0-bef9-a3e0c569773a': 'License Administrator',
    '29232cdf-9323-42fd-ade2-1d097af3e4de': 'Exchange Administrator',
    '3a2c62db-5318-420d-8d74-23affee5d9d5': 'Intune Administrator',
    'fdd7a751-b60b-444a-984c-02652fe8fa1c': 'Groups Administrator',
    '729827e3-9c14-49f7-bb1b-9608f156bbb8': 'Helpdesk Administrator',
    'c4e39bd9-1100-46d3-8c65-fb160da0071f': 'Authentication Administrator',
    '7be44c8a-adaf-4e2a-84d6-ab2649e08a13': 'Privileged Authentication Administrator',
    '7698a772-787b-4ac8-901f-60d6b08affd2': 'Cloud Device Administrator',
    'f2ef992c-3afb-46b9-b7cf-a126ee74c451': 'Global Reader',
    '4a5d8f65-41da-4de4-8968-e035b65339cf': 'Reports Reader',
    '88d8e3e3-8f55-4a1e-953a-9b9898b8876b': 'Directory Readers',
    '194ae4cb-b126-40b2-bd5b-6091b380977d': 'Security Administrator',
    'f28a1f50-f6e7-4571-818b-6a12f2af6b6c': 'SharePoint Administrator',
    '69091246-20e8-4a56-aa4d-066075b2a7a8': 'Teams Administrator',
    'b0f54661-2d74-4c50-afa3-1ec803f12efe': 'Billing Administrator',
    'e8611ab8-c189-46e8-94e1-60213ab1f814': 'Privileged Role Administrator',
    '158c047a-c907-4556-b7ef-446551a6b5f7': 'Cloud Application Administrator',
    '9b895d92-2cd3-44c7-9d02-a6ac2d5ea5c3': 'Application Administrator',
    'f023fd81-a637-4b56-95fd-791ac0226033': 'Service Support Administrator',
}
# Rollen die (samen) alle onderdelen van de app afdekken
NODIG = {
    'Koppelen': {'Application Administrator', 'Cloud Application Administrator'},   # automatische app-koppeling via Partner Center
    'Gebruikers': {'User Administrator'},
    'Licenties': {'License Administrator', 'User Administrator'},
    'Exchange': {'Exchange Administrator'},
    'Apparaten': {'Intune Administrator', 'Cloud Device Administrator'},
    'MFA': {'Authentication Administrator', 'Privileged Authentication Administrator'},
}


def _partner(c: Ctx) -> Graph:
    a = c.staat.auth
    return Graph(lambda: a.token(a.home_tenant, 'partner'))


@api('auth.status')
def status(c: Ctx, b: dict) -> dict:
    s = c.staat
    return {'loggedIn': s.auth.ingelogd, 'user': s.beheerder, 'tenant': s.tenant.id if s.tenant else None, 'version': __version__, 'tv': s.auth.geen_browser,
            'tvAccount': bool((lokaal.lees('scherm.json', {}) or {}).get('account')) if s.auth.geen_browser else False}


@api('auth.login')
def login(c: Ctx, b: dict) -> dict:
    s = c.staat
    from .h_backup import _zet_auth, vergeet_koppelingen
    vergeet_koppelingen()          # niets van een vorige login meenemen
    s.beheerder = s.auth.login()
    _zet_auth(c)   # v2.169.3: meteen, niet pas na het klantenoverzicht: app.rol leest direct na het inloggen wie de administratie is
    if is_scherm(s):   # tv-account: alleen het dashboard, dus geen klanten (GDAP), Exchange of opwarmen
        s.beheerder = {**s.beheerder, 'scherm': True}
        return {'user': s.beheerder, 'exo': False}
    return {'user': s.beheerder, 'exo': _na_login(c, s)}


def tv_klaar(s, flow: dict, antwoord: dict) -> None:
    """Aanmelding vanaf het scherm (Linux) afronden. Alleen de accountnaam wordt onthouden (aanmelden gaat de volgende keer vanzelf via het
    browserprofiel van het scherm); tokens staan zoals altijd alleen in het geheugen."""
    from .h_backup import vergeet_koppelingen
    vorige = (s.beheerder or {}).get('upn')
    nieuw = s.auth.login_eind(flow, antwoord)
    if vorige != nieuw.get('upn'):
        vergeet_koppelingen()
    s.beheerder = {**nieuw, **({'scherm': True} if is_scherm(s) else {})}
    if is_scherm(s):
        lokaal.schrijf('scherm.json', {'account': nieuw.get('upn') or ''})
    else:
        _na_login(Ctx(s, 'auth.login'), s)


def _na_login(c: Ctx, s) -> bool:
    # Klantenoverzicht al ophalen terwijl de gebruiker de Exchange-login in de browser afrondt
    fut = _start_klanten(s)

    def opwarmen(_f=None):   # daarna back-up, e-mailbeveiliging, afvinklijst en Autotask alvast ophalen
        import threading
        from .clients import achtergrond_fn
        from .h_backup import opwarmen as warm
        threading.Thread(target=achtergrond_fn(lambda: warm(s)), daemon=True, name='opwarmen').start()
    try:
        fut.add_done_callback(opwarmen)
    except AttributeError:
        opwarmen()
    exo = True
    try:
        s.auth.login_exchange()
    except Exception as e:  # zonder Exchange werkt een deel van de app nog
        exo = False
        c.log.append(f'FOUT Exchange-login: {e}')
    return exo


@api('auth.opnieuw')
def opnieuw(c: Ctx, b: dict) -> dict:
    """Opnieuw aanmelden met hetzelfde account (aanmelding verlopen door voorwaardelijke toegang / aanmeldfrequentie)."""
    c.staat.auth.opnieuw()
    c.L('Opnieuw aangemeld bij Microsoft.')
    return {}


@api('auth.logout')
def logout(c: Ctx, b: dict) -> dict:
    c.staat.reset()
    lokaal.wis('scherm.json')
    from .h_backup import vergeet_koppelingen
    vergeet_koppelingen()   # sleutels en gegevens van Datto, Unitrends, Autotask en EasyDMARC uit het geheugen
    return {}


def _cachebestand(s) -> str:
    return f'klanten-{s.auth.home_tenant}.json'


def _zichtbaar(s, lijst: list) -> list:
    """De eigen tenant alleen voor wie hem mag beheren; ook in een lijst die eerder op deze pc is bewaard."""
    from .rechten import mag_klant
    return [k for k in lijst if mag_klant(s.auth, k.get('id'))]


def _start_klanten(s, opnieuw: bool = False):
    """Start (of hergebruik) één lopende ophaalactie van het klantenoverzicht."""
    with s.lock:
        taak = s.klanten_taak
        if taak is None or (taak.done() and (opnieuw or taak.exception() is not None)):
            taak = s.klanten_taak = ACHTER_POOL.submit(achtergrond_fn(_klanten_ophalen), s)
        return taak


@api('customers')
def klanten(c: Ctx, b: dict) -> dict:
    s = c.staat
    if s.klanten is not None and not b.get('fresh'):
        return {'customers': s.klanten, 'home': s.auth.home_tenant}
    if not b.get('fresh') and not b.get('noCache'):
        # Lokale cache van een vorige sessie: direct tonen, de interface ververst daarna op de achtergrond
        d = lokaal.lees(_cachebestand(s))
        if isinstance(d, dict) and isinstance(d.get('customers'), list):
            _start_klanten(s)   # alvast verversen
            return {'customers': _zichtbaar(s, d['customers']), 'home': s.auth.home_tenant, 'cached': True, 'cachedAt': d.get('at', '')}
    lijst, fout = _start_klanten(s, opnieuw=bool(b.get('fresh'))).result()
    if fout:
        c.log.append('FOUT bij ophalen klanten: ' + fout + ' (Je hebt hiervoor in de Justdata-tenant een rol nodig die GDAP-relaties mag lezen, bijv. Admin Agent.)')
    return {'customers': lijst, 'home': s.auth.home_tenant}


def _klanten_ophalen(s) -> tuple[list[dict], str]:
    a = s.auth
    p = Graph(lambda: a.token(a.home_tenant, 'partner'))
    # Alles tegelijk: dit waren vier aanvragen na elkaar
    r = parallel({
        # Alle relaties: actieve geven toegang, nieuwe (wacht op goedkeuring / wordt geactiveerd) tonen we als status
        'rels': lambda: p.all_of('/tenantRelationships/delegatedAdminRelationships?$top=300',
                                 '/tenantRelationships/delegatedAdminRelationships'),
        'klanten': lambda: p.all('/tenantRelationships/delegatedAdminCustomers'),
        'contracten': lambda: p.all('/contracts?$select=customerId,defaultDomainName,displayName&$top=999'),
        'org': lambda: p.get('/organization?$select=displayName'),
        'mijn': lambda: {g['id'] for g in p.all('/me/transitiveMemberOf/microsoft.graph.group?$select=id&$top=999')},
        'aa': lambda: ((p.get("/groups?$filter=displayName eq 'AdminAgents'&$select=id").get('value') or [{}])[0]).get('id'),
    })
    per: dict[str, dict] = {}
    fout = ''
    rels = r['rels']
    if isinstance(rels, Exception):
        rels, fout = [], str(rels)
    onderweg = [rel for rel in rels if rel.get('status') in ('created', 'approvalPending', 'activating')]
    rels = [rel for rel in rels if str(rel.get('status', '')).lower() == 'active']
    # Werkelijke rechten: alleen rollen die via een toegangstoewijzing aan een van jouw groepen gelden
    mijn = r['mijn'] if isinstance(r['mijn'], set) else set()
    effectief = effectieve_rollen(p, rels, mijn) if mijn else {}
    aa_id = r['aa'] if isinstance(r['aa'], str) else None
    if aa_id:   # v2.126.5: hebben de collega's (groep AdminAgents) toegang? Anders regelt auto_toegang dat (ook als jij zelf al toegang hebt)
        from .gdap import groep_toegang
        if aa_id not in mijn:
            effectieve_rollen(p, rels, {aa_id})   # toewijzingen van relaties waar jij wel toegang hebt staan al in de cache
        team = groep_toegang(rels, aa_id)
    else:
        team = {}
    nu = datetime.now(timezone.utc)
    for rel in rels:
        cu = rel.get('customer') or {}
        tid = cu.get('tenantId')
        if not tid:
            continue
        k = per.setdefault(tid, {'id': tid, 'name': cu.get('displayName') or tid, 'domain': '', 'roles': set(), 'end': '', 'rels': 0,
                                 'relrollen': set()})
        k['rels'] += 1
        k['relrollen'] |= {ur.get('roleDefinitionId', '') for ur in (rel.get('accessDetails') or {}).get('unifiedRoles') or []}
        k['roles'] = {ROLNAMEN[x] for x in effectief.get(tid, set()) if x in ROLNAMEN}
        end = rel.get('endDateTime') or ''
        if end and (not k['end'] or end > k['end']):
            k['end'] = end
    for rel in onderweg:   # nieuwe relatie die nog niet actief is
        cu = rel.get('customer') or {}
        tid = cu.get('tenantId')
        if not tid:
            continue
        k = per.setdefault(tid, {'id': tid, 'name': cu.get('displayName') or tid, 'domain': '', 'roles': set(), 'end': '', 'rels': 0,
                                 'relrollen': set()})
        st = rel.get('status')
        k['pending'] = {'status': st, 'text': STATUS_NL.get(st, st), 'name': rel.get('displayName') or '',
                        'link': goedkeuringslink(rel['id']) if st == 'approvalPending' else ''}
    if isinstance(r['klanten'], list):
        for cu in r['klanten']:
            tid = cu.get('tenantId') or cu.get('id')
            if tid and tid not in per:
                per[tid] = {'id': tid, 'name': cu.get('displayName') or tid, 'domain': '', 'roles': set(), 'end': '', 'rels': 0,
                            'relrollen': set()}
    else:
        fout = fout or str(r['klanten'])
    if isinstance(r['contracten'], list):   # oude DAP-contracten geven het standaarddomein
        for co in r['contracten']:
            tid = co.get('customerId')
            if tid in per:
                per[tid]['domain'] = co.get('defaultDomainName') or ''
    lijst = []
    for k in per.values():
        rollen = sorted(k['roles'])
        dagen = None
        if k['end']:
            try:
                dagen = (datetime.fromisoformat(k['end'].replace('Z', '+00:00')) - nu).days
            except ValueError:
                pass
        toegang = bool(effectief.get(k['id']))
        ontbreekt = [deel for deel, nodig in NODIG.items()
                     if 'Global Administrator' not in rollen and not (nodig & set(rollen))] if toegang else []
        # Kan de app het zelf regelen? Dan moet de relatie een rol bevatten om te koppelen
        regelbaar = bool(KOPPEL_ROLLEN & k['relrollen'])
        lijst.append({'id': k['id'], 'name': k['name'], 'domain': k['domain'], 'roles': rollen, 'end': k['end'][:10],
                      'days': dagen, 'missing': ontbreekt, 'own': False, 'access': toegang, 'fixable': regelbaar,
                      'team': team.get(k['id'], True) if k['rels'] else True,
                      'pending': k.get('pending')})
    lijst.sort(key=lambda x: x['name'].lower())
    try:   # v2.126.6: Autotask-naam (klantkoppeling) direct mee, zodat zoeken op de Autotask-naam altijd werkt
        from .h_autotask import _klanten as _at_klanten
        from .rechten import is_justdata
        atn = {t: str(v.get('name') or '') for t, v in _at_klanten().items() if isinstance(v, dict)} if is_justdata(s) else {}
        for k in lijst:
            if atn.get(k['id']):
                k['atName'] = atn[k['id']]
    except Exception as e:  # noqa: BLE001
        log.info('Autotask-namen bij klanten: %s', e)
    eigen_naam = 'Eigen tenant'
    if isinstance(r['org'], dict):
        eigen_naam = (r['org'].get('value') or [{}])[0].get('displayName') or eigen_naam
    eigen = {'id': a.home_tenant, 'name': eigen_naam, 'domain': (s.beheerder.get('upn') or '@').split('@')[-1],
             'roles': [], 'end': '', 'days': None, 'missing': [], 'own': True, 'access': True, 'fixable': False}
    s.klanten = _zichtbaar(s, [eigen] + [k for k in lijst if k['id'] != a.home_tenant])
    if fout and not lijst:
        return s.klanten, fout
    lokaal.schrijf(_cachebestand(s), {'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'customers': s.klanten})
    # Recente klanten alvast stil openen, zodat het wisselen ernaar direct gaat
    bekend = {k['id'] for k in s.klanten}
    recent = [i for i in (lokaal.lees('voorkeuren.json', {}) or {}).get('recent', []) if i in bekend]
    s.vooraf_openen(recent)
    try:
        from .h_koppel import koppel_achter
        koppel_achter(s)   # Autotask <-> Microsoft 365 <-> Pax8 automatisch koppelen
    except Exception as e:  # noqa: BLE001
        log.info('Klantkoppeling: %s', e)
    auto_toegang(s)   # na goedkeuring van een GDAP-relatie: AdminAgents en koppeling vanzelf regelen
    return s.klanten, ''


def _info(c: Ctx) -> dict:
    t = c.t
    return {'tenantId': t.id, 'tenant': t.naam, 'account': c.staat.beheerder.get('upn', ''), 'exo': t.exo_status, 'linked': t.gekoppeld,
            'exoError': t.exo_fout, 'domains': t.domeinen, 'defaultDomain': t.standaard_domein,
            'roles': [{'key': k, 'label': v} for k, v in AGENDA_ROLLEN]}


@api('tenant.select')
def kies(c: Ctx, b: dict) -> dict:
    tid = str(b.get('id') or '').strip()
    if not tid:
        raise ApiFout('Geen klant gekozen.')
    naam = next((k['name'] for k in (c.staat.klanten or []) if k['id'] == tid), '')
    if b.get('fresh'):
        c.staat.tenants.pop(tid, None)
    c.staat.kies(tid, naam)
    c.tid = tid
    voorladen(c)   # gebruikers, licenties en groepen alvast ophalen (alleen als de cache verlopen is)
    from . import h_autotask
    ACHTER_POOL.submit(achtergrond_fn(lambda: h_autotask.opwarmen_klant(tid)))   # open tickets en projecttaken alvast
    return _info(c)   # ontbreekt Exchange, dan toont de interface een balk bovenaan


@api('tenant.progress')
def voortgang(c: Ctx, b: dict) -> dict:
    """Welke stap loopt er nu bij het openen van deze klant (de interface vraagt dit elke 2 seconden op)."""
    v = c.staat.voortgang.get(str(b.get('id') or ''))
    return {'text': v['tekst'], 'seconds': int(time.time() - v['begin'])} if v else {}


@api('info')
def info(c: Ctx, b: dict) -> dict:
    t = c.staat.tenants.get(c.tid) if c.tid else None
    if t is not None:
        t.exo_herstellen()   # Exchange niet verbonden: op de achtergrond opnieuw proberen (max. eens per 20 s)
    return _info(c)


@api('activity')
def activiteit(c: Ctx, b: dict) -> dict:
    return {'items': list(reversed(c.staat.activiteit.regels))}


@api('tenant.prefetch')
def vooraf(c: Ctx, b: dict) -> dict:
    """De klant die je aanwijst in het overzicht alvast stil openen (zonder browserlogin)."""
    if c.staat.auth.ingelogd:
        c.staat.vooraf_openen([str(i) for i in (b.get("ids") or []) if i][:6])
    return {}


# ---------- Toegang regelen voor alle klanten (achtergrondklus met voortgang) ----------
_KLUS: dict = {'bezig': False, 'totaal': 0, 'klaar': 0, 'ok': [], 'fouten': []}
_klus_lock = threading.Lock()


_GEPROBEERD: set = set()     # klanten waarvoor de app deze sessie al automatisch toegang probeerde te regelen
_WACHTER: dict = {'loopt': False}


_WACHTEND: dict = {'vorige': None}


def _relaties_veranderd(s) -> bool:
    """Is er iets veranderd aan de wachtende GDAP-relaties (goedgekeurd, geactiveerd, nieuw, weg)? Eén lichte opvraging."""
    a = s.auth
    p = Graph(lambda: a.token(a.home_tenant, 'partner'))
    with achtergrond():
        rels = p.all_of('/tenantRelationships/delegatedAdminRelationships?$top=300&$select=id,status',
                        '/tenantRelationships/delegatedAdminRelationships?$select=id,status')
    nu = frozenset((r.get('id'), r.get('status')) for r in rels if r.get('status') in ('created', 'approvalPending', 'activating'))
    vorige, _WACHTEND['vorige'] = _WACHTEND['vorige'], nu
    if vorige is not None and nu != vorige:
        log.info('GDAP-wachter: wachtende relaties veranderd (%d -> %d)', len(vorige), len(nu))
        return True
    return False


def auto_toegang(s) -> None:
    """Automatisch (op de achtergrond, eens per klant per sessie): bij klanten met een actieve GDAP-relatie maar zonder toegang de
    groep AdminAgents toewijzen aan alle rollen van de relatie (behalve Global Administrator) en de app koppelen. Daarnaast elke
    10 minuten het klantenoverzicht verversen zolang er relaties op goedkeuring wachten, zodat dit direct na goedkeuring gebeurt."""
    try:
        if not s.auth.ingelogd:
            return
        doel = [k for k in (s.klanten or []) if not k.get('own') and not k.get('access') and k.get('fixable') and k['id'] not in _GEPROBEERD]
        if doel and not _KLUS['bezig']:
            _GEPROBEERD.update(k['id'] for k in doel)
            log.info('GDAP: automatisch toegang regelen voor %d klant(en)', len(doel))
            _start_klus(s, doel)
        team = [k for k in (s.klanten or []) if not k.get('own') and k.get('access') and k.get('team') is False and k.get('fixable')
                and ('t:' + k['id']) not in _GEPROBEERD]
        if team:   # v2.126.5: jij hebt toegang, je collega's (AdminAgents) niet: toewijzing aan AdminAgents regelen
            _GEPROBEERD.update('t:' + k['id'] for k in team)
            log.info('GDAP: toegang voor de collega-groep (AdminAgents) regelen bij %d klant(en)', len(team))

            def voor_team(lijst=team) -> None:
                from .clients import achtergrond
                from .gdap import GdapInfo, toegang_regelen
                info = GdapInfo(Graph(lambda: s.auth.token(s.auth.home_tenant, 'partner')))

                def een(k):
                    try:
                        with achtergrond():
                            toegang_regelen(info, k['id'], max_sec=240)
                        k['team'] = True
                        log.info('GDAP: AdminAgents heeft nu toegang bij %s', k['name'])
                    except Exception as e:  # noqa: BLE001
                        log.info('GDAP: AdminAgents bij %s niet geregeld: %s', k['name'], str(e)[:200])
                with ThreadPoolExecutor(max_workers=3) as ex:
                    list(ex.map(een, lijst))
            threading.Thread(target=voor_team, daemon=True, name='gdap-team').start()
        if not _WACHTER['loopt'] and any((k.get('pending') or {}).get('status') in ('approvalPending', 'activating') for k in (s.klanten or [])):
            _WACHTER['loopt'] = True

            def wacht() -> None:
                # v2.124.3: alleen de lijst met relaties bekijken (1 aanvraag). Het hele klantenoverzicht (~150 aanvragen) pas
                # opnieuw ophalen als een wachtende relatie echt van status veranderd is.
                try:
                    try:
                        _relaties_veranderd(s)   # beginstand vastleggen
                    except Exception as e:  # noqa: BLE001
                        log.info("GDAP-wachter: %s", e)
                    while s.auth.ingelogd and any((k.get('pending') or {}).get('status') in ('approvalPending', 'activating') for k in (s.klanten or [])):
                        time.sleep(600)
                        try:
                            if _relaties_veranderd(s):
                                _start_klanten(s, opnieuw=True)   # goedgekeurd = actief -> auto_toegang
                        except Exception as e:  # noqa: BLE001
                            log.info('GDAP-wachter: %s', e)
                finally:
                    _WACHTER['loopt'] = False
            threading.Thread(target=wacht, daemon=True, name='gdap-wachter').start()
    except Exception as e:  # noqa: BLE001 - mag het klantenoverzicht nooit hinderen
        log.info('Automatisch toegang regelen: %s', e)


@api('gdap.alles')
def gdap_alles(c: Ctx, b: dict) -> dict:
    """Voor alle klanten zonder toegang: GDAP-toewijzing (AdminAgents) en app-koppeling regelen."""
    s = c.staat
    with _klus_lock:
        if _KLUS['bezig']:
            return dict(_KLUS)
        doel = [k for k in (s.klanten or []) if not k.get('own') and not k.get('access') and k.get('fixable')]
    _start_klus(s, doel)
    return dict(_KLUS)


def _start_klus(s, doel: list) -> None:
    with _klus_lock:
        if _KLUS['bezig']:
            return
        _KLUS.update(bezig=True, totaal=len(doel), klaar=0, ok=[], fouten=[])

    def een(k: dict) -> None:
        try:
            with s._slot(k['id']):
                if k['id'] not in s.tenants:
                    # toewijzing (AdminAgents) en koppeling regelen gaat via Partner Center; nooit een browserlogin bij de klant
                    # openen (die geeft 'account bestaat niet in tenant ...' zolang de GDAP-toegang er nog niet is)
                    t = Tenant(s.auth, k['id'], k['name'], geen_browser=True)
                    t.openen()
                    t.geen_browser = False   # vanaf nu mag een actie van de gebruiker wel om inloggen vragen
                    with s.lock:
                        s.tenants[k['id']] = t
            k['access'] = True
            _KLUS['ok'].append(k['name'])
        except Exception as e:  # noqa: BLE001
            _KLUS['fouten'].append({'name': k['name'], 'error': str(e)[:300]})
        finally:
            _KLUS['klaar'] += 1
            s.activiteit.add(k['name'], 'gdap.alles', ('Toegang geregeld' if k.get('access') else 'FOUT: toegang niet geregeld'))

    def alles() -> None:
        try:
            with ThreadPoolExecutor(max_workers=3) as ex:
                list(ex.map(achtergrond_fn(een), doel))
        finally:
            _KLUS['bezig'] = False
            if s.klanten:
                lokaal.schrijf(_cachebestand(s), {'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'customers': s.klanten})
    threading.Thread(target=alles, daemon=True, name='gdap-alles').start()


@api('gdap.status')
def gdap_status(c: Ctx, b: dict) -> dict:
    return {**_KLUS, 'customers': c.staat.klanten if not _KLUS['bezig'] else None}
