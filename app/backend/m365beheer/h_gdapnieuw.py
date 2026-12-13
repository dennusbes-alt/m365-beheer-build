"""Klanten die in de app ontbreken, en een nieuwe GDAP-relatie aanmaken (de oplossing die in de praktijk werkt).

- `gdap.ontbrekend`: klanten die wel in Pax8 staan (actief) maar niet in het klantenoverzicht van de app (geen GDAP-relatie, of
  die is verlopen/beëindigd), plus klanten met alleen een verlopen relatie. Koppeling op naam (h_rmm.zelfde_naam) of domein.
- `gdap.nieuw {name, tenantId?}` (directie): nieuwe GDAP-relatie vanuit de Justdata-tenant met de rollen die de app nodig heeft
  (`ROLLEN`, zonder Global Administrator zodat de relatie automatisch verlengd kan worden: 730 dagen + steeds 180 dagen),
  direct klaargezet voor goedkeuring (requests: lockForApproval). De klant (Global Administrator) opent de goedkeuringslink;
  daarna regelt de app de toegang zelf bij het openen van de klant (toegangstoewijzing AdminAgents + koppeling).
NIET getest met een echte partner-tenant: vereist de rol Admin Agent in de Justdata-tenant en het recht
DelegatedAdminRelationship.ReadWrite.All.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime

import json

from .clients import ApiFout, Graph
from .h_backup import GEDEELD
from .context import Ctx, api
from .gdap import REL, STATUS_NL, goedkeuringslink
from .rechten import is_directie

log = logging.getLogger('m365beheer')
_CACHE: dict = {}

# Rollen in een nieuwe relatie (roleDefinitionId = template-id van de Entra-rol). Geen Global Administrator: dan kan Microsoft
# de relatie automatisch verlengen. Dekt alle onderdelen van de app (gebruikers, Exchange, SharePoint, Teams, Intune, beveiliging,
# voorwaardelijke toegang, domeinen, huisstijl, licenties, rapportage en het koppelen van de app).
ROLLEN = {
    'fe930be7-5e62-47db-91af-98c3a49a38b1': 'User Administrator',
    '29232cdf-9323-42fd-ade2-1d097af3e4de': 'Exchange Administrator',
    'f28a1f50-f6e7-4571-818b-6a12f2af6b6c': 'SharePoint Administrator',
    '69091246-20e8-4a56-aa4d-066075b2a7a8': 'Teams Administrator',
    '3a2c62db-5318-420d-8d74-23affee5d9d5': 'Intune Administrator',
    '9b895d92-2cd3-44c7-9d02-a6ac2d5ea5c3': 'Application Administrator',
    '158c047a-c907-4556-b7ef-446551a6b5f7': 'Cloud Application Administrator',
    '194ae4cb-b126-40b2-bd5b-6091b380977d': 'Security Administrator',
    'b1be1c3e-b65d-4f19-8427-f6fa0d97feb9': 'Conditional Access Administrator',
    'c4e39bd9-1100-46d3-8c65-fb160da0071f': 'Authentication Administrator',
    '0526716b-113d-4c15-b2c8-68e3c22b9f80': 'Authentication Policy Administrator',
    '729827e3-9c14-49f7-bb1b-9608f156bbb8': 'Helpdesk Administrator',
    '4d6ac14f-3453-41d0-bef9-a3e0c569773a': 'License Administrator',
    'fdd7a751-b60b-444a-984c-02652fe8fa1c': 'Groups Administrator',
    '88d8e3e3-8f55-4a1e-953a-9b9898b8876b': 'Directory Readers',
    'f2ef992c-3afb-46b9-b7cf-a126ee74c451': 'Global Reader',
    '8329153b-31d0-4727-b945-745eb3bc5f31': 'Domain Name Administrator',
    '92ed04bf-c94a-4b82-9729-b799a7a4c178': 'Organizational Branding Administrator',
    'f023fd81-a637-4b56-95fd-791ac0226033': 'Service Support Administrator',
    '4a5d8f65-41da-4de4-8968-e035b65339cf': 'Reports Reader',
    '17315797-102d-40b4-93e0-432062caca18': 'Compliance Administrator',
    '7698a772-787b-4ac8-901f-60d6b08affd2': 'Cloud Device Administrator',
    '11451d60-acb2-45eb-a7d6-43d0f0125c13': 'Windows 365 Administrator',
    '5d6b6bb7-de71-4623-b4af-96380a352509': 'Security Reader',
    '644ef478-e28f-4e28-b9dc-3fdde9aa0b1f': 'Printer Administrator',   # v2.89: Universal Print
    # v2.104.10: wachtwoord/MFA van beheerders resetten (Microsoft: nodig voor de eerste GDAP-relatie); blokkeert verlengen niet
    '7be44c8a-adaf-4e2a-84d6-ab2649e08a13': 'Privileged Authentication Administrator',
}


def _klant_tenant(waarde) -> str:
    """Tenant-ID of domein van de klant -> tenant-ID (verplicht voor een werkende goedkeuringslink)."""
    from .h_crosstenant import tenant_id
    w = str(waarde or '').strip()
    if not w:
        raise ApiFout('Vul het domein van de klant (bijv. bedrijf.nl) of de tenant-ID in. Zonder geeft Microsoft de klant '
                      "bij het goedkeuren 'invalid partner id'.")
    w = re.sub(r'^https?://(www\.)?', '', w).split('/')[0].split('@')[-1]
    return tenant_id(w)


@api('gdap.tenant')
def gdap_tenant(c: Ctx, b: dict) -> dict:
    """{q}: domein of tenant-ID -> tenant-ID (voor het formulier, zodat je ziet dat hij gevonden is)."""
    return {'tenantId': _klant_tenant(b.get('q'))}


def wacht_op_goedkeuring(p: Graph, rid: str, req_id: str | None = None, max_sec: int = 90) -> tuple[str, str]:
    """Wacht tot Microsoft de relatie na lockForApproval echt op 'approvalPending' heeft gezet. Geeft (status relatie,
    status van het klaarzet-verzoek). Een mislukt verzoek ('failed') stopt direct."""
    begin = time.time()
    status = rstatus = ''
    while True:
        try:
            status = p.get(f'{REL}/{rid}').get('status') or ''
        except ApiFout as e:
            log.info('GDAP-relatie %s lezen: %s', rid, str(e)[:200])
        if req_id:
            try:
                rstatus = p.get(f'{REL}/{rid}/requests/{req_id}').get('status') or ''
            except ApiFout:
                pass
        if status in ('approvalPending', 'active', 'activating') or rstatus == 'failed' or time.time() - begin > max_sec:
            if status != 'approvalPending':
                log.warning('GDAP-relatie %s na klaarzetten: status %s, verzoek %s', rid, status, rstatus)
            return status, rstatus
        time.sleep(3)


def _partner(c: Ctx) -> Graph:
    a = c.staat.auth
    return Graph(lambda: a.token(a.home_tenant, 'partner'))


def _relaties(c: Ctx, vers: bool = False) -> list[dict]:
    item = _CACHE.get('rels')
    if item and not vers and time.time() - item[0] < 300:
        return item[1]
    p = _partner(c)
    r = p.all_of('/tenantRelationships/delegatedAdminRelationships?$top=300', REL)
    _CACHE['rels'] = (time.time(), r)
    return r


def _plat(t: str) -> str:
    return re.sub(r'[^a-z0-9]', '', str(t or '').lower())


@api('gdap.ontbrekend')
def gdap_ontbrekend(c: Ctx, b: dict) -> dict:
    """Klanten die in Pax8 staan of alleen een verlopen relatie hebben, maar in de app geen (actieve) toegang hebben."""
    from . import h_pax8
    from .h_rmm import zelfde_naam
    if c.staat.klanten is None:   # klantenoverzicht nog niet geladen
        from .context import API
        lijst = API['customers'](c, {}).get('customers') or []
    else:
        lijst = c.staat.klanten
    app = [k for k in lijst if not k.get('own')]
    namen = [k['name'] for k in app]
    domeinen = {_plat(k.get('domain', '').split('.')[0]) for k in app if k.get('domain')}
    bekend = {k['id'] for k in app}
    uit = []
    # 1. relaties die verlopen of beëindigd zijn, zonder actieve of nieuwe relatie
    try:
        rels = _relaties(c, bool(b.get('fresh')))   # Vernieuwen in het klantenoverzicht: vers
    except ApiFout as e:
        rels = []
        log.info('GDAP-relaties lezen: %s', e)
    loopt = {(r.get('customer') or {}).get('tenantId') for r in rels if r.get('status') in ('active', 'created', 'approvalPending', 'activating')}
    verlopen: dict = {}
    for r in rels:
        tid = (r.get('customer') or {}).get('tenantId')
        if r.get('status') in ('expired', 'terminated') and tid and tid not in loopt:
            oud = verlopen.get(tid)
            if not oud or str(r.get('endDateTime') or '') > str(oud.get('endDateTime') or ''):
                verlopen[tid] = r
    for tid, r in verlopen.items():
        uit.append({'key': f't{tid}', 'name': (r.get('customer') or {}).get('displayName') or tid, 'tenantId': tid, 'source': 'verlopen',
                    'reason': f"GDAP-relatie {STATUS_NL.get(r.get('status'), r.get('status'))} op {str(r.get('endDateTime') or '')[:10]}; zonder nieuwe relatie geen toegang.",
                    'inApp': tid in bekend})
    # 2. klanten in Pax8 die niet in de app staan
    pax8_fout = ''
    if h_pax8._sleutels():
        try:
            ms = {a['companyId'] for a in h_pax8._alle_abonnementen()   # alleen klanten met een Microsoft-abonnement hebben GDAP nodig
                  if re.search(r'microsoft|365|exchange|teams|copilot|entra|intune|defender|visio|project|power ?bi|windows', a.get('product') or '', re.I)}
            for x in h_pax8._bedrijven():
                if ms and x['id'] not in ms:
                    continue
                site = _plat(re.sub(r'^https?://(www\.)?', '', x.get('website') or '').split('.')[0]) if x.get('website') else ''
                if any(zelfde_naam(x['name'], n) for n in namen) or (site and site in domeinen):
                    continue
                if any(zelfde_naam(x['name'], u['name']) for u in uit):
                    continue
                dom = re.sub(r'^https?://(www\.)?', '', x.get('website') or '').split('/')[0].strip().lower()
                uit.append({'key': f"p{x['id']}", 'name': x['name'], 'tenantId': None, 'domain': dom, 'source': 'pax8', 'pax8Id': x['id'],
                            'reason': 'Neemt Microsoft-licenties af via Pax8, maar er is geen GDAP-relatie met deze klant (dus geen toegang vanuit de app).', 'inApp': False})
        except ApiFout as e:
            pax8_fout = str(e)[:200]
    try:   # door de directie verborgen ('geen klant meer')
        verborgen = set(json.loads(GEDEELD.lees_raw('gdap-verborgen', 120) or '[]'))
    except (ValueError, ApiFout):
        verborgen = set()
    n_verborgen = sum(1 for x in uit if x['key'] in verborgen)
    uit = [x for x in uit if x['key'] not in verborgen]
    uit.sort(key=lambda x: (x['source'] != 'verlopen', x['name'].lower()))
    return {'missing': uit, 'hidden': n_verborgen, 'pax8': bool(h_pax8._sleutels()), 'pax8Error': pax8_fout, 'appCount': len(app), 'canCreate': is_directie(c.staat),
            'roles': sorted(ROLLEN.values())}


@api('gdap.nieuw')
def gdap_nieuw(c: Ctx, b: dict) -> dict:
    """{name, tenantId?, soort?}: nieuwe GDAP-relatie, klaar voor goedkeuring; geeft de goedkeuringslink voor de klant.
    soort 'definitief' (standaard): 730 dagen en daarna steeds 180 dagen automatisch verlengd. 'tijdelijk' (proefmeting,
    tijdelijke toegang): 90 dagen (3 maanden), niet verlengd. Beide met dezelfde rollen; na goedkeuring wijst de app de groep
    AdminAgents vanzelf toe (h_sessie.auto_toegang, wachter elke 10 minuten zolang er relaties op goedkeuring wachten)."""
    if not is_directie(c.staat):
        raise ApiFout('Een nieuwe GDAP-relatie aanmaken doet de directie.')
    naam = str(b.get('name') or '').strip()
    if len(naam) < 2:
        raise ApiFout('Geef de naam van de klant.')
    # v2.104.11: zonder tenant-ID kreeg de klant bij het goedkeuren 'invalid partner id' (Microsoft noemt hem optioneel, maar
    # in de praktijk werkt de link dan niet). Daarom verplicht: tenant-ID, of een domein van de klant waar de app hem bij opzoekt.
    b = {**b, 'tenantId': _klant_tenant(b.get('tenantId') or b.get('domain'))}
    p = _partner(c)
    tijdelijk = b.get('soort') == 'tijdelijk'
    kort = re.sub(r'[^A-Za-z0-9 ._-]', '', naam)[:(22 if tijdelijk else 28)].strip() or 'Klant'
    body = {'displayName': f"Justdata {'tijdelijk ' if tijdelijk else ''}{kort} {datetime.now().strftime('%Y%m%d%H%M')}"[:50],
            'duration': 'P90D' if tijdelijk else 'P730D', 'accessDetails': {'unifiedRoles': [{'roleDefinitionId': r} for r in ROLLEN]}}
    if not tijdelijk:
        body['autoExtendDuration'] = "P180D"
    if b.get('tenantId'):
        body['customer'] = {'tenantId': str(b['tenantId'])}
    try:
        rel = p.post(REL, body)
    except ApiFout as e:
        if 'autoextend' in str(e).lower():   # sommige tenants staan automatisch verlengen niet toe: zonder opnieuw
            body.pop('autoExtendDuration', None)
            rel = p.post(REL, body)
        else:
            raise
    rid = rel.get('id')
    if not rid:
        raise ApiFout('Microsoft gaf geen relatie terug.')
    # v2.104.6: teruglezen. Bij een collega stond een goedgekeurde tijdelijke relatie op 0 rollen: dan werkt niets en rollen kun je
    # aan een actieve relatie niet meer toevoegen. Daarom vóór het klaarzetten controleren en zo nodig aanvullen (kan alleen nu).
    gewenst = list(ROLLEN)
    n = 0
    for poging in range(3):
        try:
            terug = p.get(f'{REL}/{rid}')
        except ApiFout:
            time.sleep(2)
            continue
        heeft = {x.get('roleDefinitionId') for x in (terug.get('accessDetails') or {}).get('unifiedRoles') or []}
        n = len(heeft)
        if set(gewenst) <= heeft:
            break
        log.warning('Nieuwe GDAP-relatie %s heeft %d van %d rollen; aanvullen', rid, n, len(gewenst))
        try:
            p.req('PATCH', f'{REL}/{rid}', {'accessDetails': {'unifiedRoles': [{'roleDefinitionId': r} for r in gewenst]}},
                  headers={'If-Match': terug.get('@odata.etag', '*')})
        except ApiFout as e:
            log.warning('Rollen aanvullen op relatie %s: %s', rid, str(e)[:300])
        time.sleep(2)
    if n == 0:
        raise ApiFout('Microsoft heeft de nieuwe GDAP-relatie zonder rollen vastgelegd. Deze link NIET versturen; probeer het opnieuw '
                      '(in het logboek staat wat Microsoft teruggaf).')
    req = {}
    for poging in range(5):   # de relatie moet eerst 'created' zijn voordat hij klaargezet kan worden
        try:
            req = p.post(f'{REL}/{rid}/requests', {'action': 'lockForApproval'}) or {}
            break
        except ApiFout as e:
            if poging == 4:
                raise ApiFout(f'Relatie aangemaakt, maar niet klaargezet voor goedkeuring: {e}') from e
            time.sleep(2)
    # v2.104.10: klaarzetten gaat bij Microsoft op de achtergrond. Een link naar een relatie die nog 'created' is (of waarvan het
    # klaarzetten mislukte) geeft de klant 'invalid id'. Daarom pas een link geven als de relatie echt op goedkeuring wacht.
    status, rstatus = wacht_op_goedkeuring(p, rid, req.get('id'))
    if status != 'approvalPending':
        raise ApiFout(f"Microsoft heeft de relatie niet klaargezet voor goedkeuring (status relatie: {status or 'onbekend'}, "
                      f"klaarzetten: {rstatus or 'onbekend'}). Deze link zou 'invalid id' geven; probeer het over een paar minuten opnieuw.")
    _CACHE.clear()
    link = goedkeuringslink(rid)
    log.info('GDAP-goedkeuringslink klaar: relatie %s (%s), status %s, klaarzetten %s', rid, body['displayName'], status, rstatus)
    c.L(f"Nieuwe {'tijdelijke ' if tijdelijk else ''}GDAP-relatie voor {naam} aangemaakt ({n} rollen, "
        f"{'90 dagen, niet verlengd' if tijdelijk else '730 dagen, automatisch verlengd'}); goedkeuringslink klaar.")
    return {'id': rid, 'link': link, 'name': body['displayName'], 'soort': 'tijdelijk' if tijdelijk else 'definitief', 'days': 90 if tijdelijk else 730,
            'autoExtend': 'autoExtendDuration' in body, 'roles': n}


@api('gdap.verberg')
def gdap_verberg(c: Ctx, b: dict) -> dict:
    """{keys, undo?}: ontbrekende klanten verbergen ('geen klant meer'), gedeeld (directie)."""
    if not is_directie(c.staat):
        raise ApiFout('Dit doet de directie.')
    try:
        lijst = set(json.loads(GEDEELD.lees_raw('gdap-verborgen', 0) or '[]'))
    except ValueError:
        lijst = set()
    keys = {str(k) for k in b.get('keys') or []}
    lijst = (lijst - keys) if b.get('undo') else (lijst | keys)
    GEDEELD.schrijf_raw('gdap-verborgen', json.dumps(sorted(lijst)))
    return {'hidden': len(lijst)}



# ---------------------------------------------------------------- v2.104.6: toegang bij de open klant controleren en herstellen
def _rolnaam(rid: str) -> str:
    from .gdap import GLOBAL_ADMIN
    return 'Global Administrator' if rid == GLOBAL_ADMIN else ROLLEN.get(rid, rid)


def _check(c: Ctx) -> dict:
    from .gdap import GEWEIGERD, GLOBAL_ADMIN, HANGT_MIN, _minuten_oud, KOPPEL_ROLLEN as KOPPEL, GdapInfo, _beste_relatie, effectieve_rollen, relaties_van, toewijzingen
    tid = c.t.id
    p = _partner(c)
    info = GdapInfo(p)
    rels = relaties_van(p, tid)
    actief = [r for r in rels if r.get('status') == 'active']
    mijn = info.mijn_groepen()
    groep = info.admin_agents()
    eff = effectieve_rollen(p, actief, mijn).get(tid, set()) if actief else set()
    uit = []
    hangt = 0
    for r in rels:
        rollen = [x['roleDefinitionId'] for x in (r.get('accessDetails') or {}).get('unifiedRoles') or []]
        try:
            tw = toewijzingen(p, r['id']) if r.get('status') == 'active' else []
        except ApiFout:
            tw = []
        for a in tw:
            if a.get('status') in ('pending', 'created') and (a.get('accessContainer') or {}).get('accessContainerId') == groep:
                hangt = max(hangt, _minuten_oud(a))
        uit.append({'name': r.get('displayName') or '', 'status': STATUS_NL.get(r.get('status'), r.get('status')), 'active': r.get('status') == 'active',
                    'end': str(r.get('endDateTime') or '')[:10], 'roles': len(rollen), 'link': goedkeuringslink(r['id']) if r.get('status') == 'approvalPending' else '',
                    'assignments': [{'group': 'AdminAgents' if (a.get('accessContainer') or {}).get('accessContainerId') == groep else 'andere groep',
                                     'mine': (a.get('accessContainer') or {}).get('accessContainerId') in mijn, 'status': a.get('status'),
                                     'roles': len((a.get('accessDetails') or {}).get('unifiedRoles') or []), 'minutes': _minuten_oud(a)} for a in tw]})
    nodig = set()
    geweigerd = set()
    if actief:
        beste = _beste_relatie(actief)
        nodig = {x['roleDefinitionId'] for x in (beste.get('accessDetails') or {}).get('unifiedRoles') or []} - {GLOBAL_ADMIN}
        geweigerd = GEWEIGERD.get(beste['id'], set()) - eff
    mist = sorted(_rolnaam(x) for x in nodig - eff - geweigerd)
    consent = None
    try:
        from .koppeling import rechten_compleet
        consent = rechten_compleet(c.g)
    except Exception:  # noqa: BLE001
        consent = None
    problemen = []
    leeg = [r for r in actief if not (r.get('accessDetails') or {}).get('unifiedRoles')]
    if actief and len(leeg) == len(actief):
        problemen.append(f"De GDAP-relatie '{leeg[0].get('displayName')}' bevat 0 rollen (zo is hij goedgekeurd). Daardoor heb je bij deze klant "
                         'geen enkel recht. Rollen kun je aan een actieve relatie niet meer toevoegen: maak hieronder een nieuwe onboardinglink '
                         'en laat een Global Administrator van de klant die goedkeuren. De lege relatie kan de klant daarna beëindigen.')
    if not actief:
        problemen.append('Er is geen actieve GDAP-relatie met deze klant' + (' (er wacht er een op goedkeuring).' if any(r.get('status') == 'approvalPending' for r in rels) else '.'))
    if groep not in mijn:
        problemen.append('Je account zit niet in de groep AdminAgents in de Justdata-tenant: vraag een beheerder om je toe te voegen.')
    if mist and hangt >= HANGT_MIN:
        problemen.append(f'De toewijzing van de rollen aan AdminAgents staat al {hangt} minuten op "pending": Microsoft verwerkt hem niet. '
                         'Klik op Toegang herstellen: de app haalt de toewijzing weg en maakt hem opnieuw aan.')
    elif mist and hangt:
        problemen.append(f'{len(mist)} rollen worden nu door Microsoft toegewezen (sinds {hangt} min, meestal 1 tot 3 minuten). Even wachten en opnieuw controleren.')
    elif mist:
        problemen.append(f'{len(mist)} rollen uit de relatie zijn (nog) niet aan jouw groep toegewezen.')
    if actief and any(r.get('status') == 'approvalPending' for r in rels):
        problemen.append('Er staat daarnaast nog een relatie op goedkeuring. Die is niet nodig (er is al een actieve relatie): laat hem liggen, hij vervalt vanzelf. '
                         'Een link die al eens is goedgekeurd geeft bij opnieuw openen altijd een foutmelding.')
    if consent is False:
        problemen.append('De app-koppeling bij deze klant mist rechten.')
    if c.t.exo is None and c.t.exo_fout:
        problemen.append(f'Exchange Online: {c.t.exo_fout}')
    nieuw_nodig = not actief or len(leeg) == len(actief) or not (KOPPEL & nodig)
    return {'refused': sorted(_rolnaam(x) for x in geweigerd), 'tenant': c.t.naam, 'tenantId': tid, 'needNew': nieuw_nodig, 'relations': uit, 'effective': sorted(_rolnaam(x) for x in eff), 'missing': mist, 'inGroup': groep in mijn,
            'consent': consent, 'exo': c.t.exo is not None, 'exoError': c.t.exo_fout or '', 'problems': problemen, 'ok': not problemen}


@api('gdap.check')
def gdap_check(c: Ctx, b: dict) -> dict:
    return _check(c)


@api('gdap.herstel')
def gdap_herstel(c: Ctx, b: dict) -> dict:
    """Ontbrekende rollen aan AdminAgents toewijzen (alle rollen van de relatie behalve Global Administrator), tokens vernieuwen
    (nieuwe rollen staan pas in een nieuw token), app-koppeling aanvullen en Exchange opnieuw verbinden."""
    from .gdap import GdapInfo, GdapMelding, toegang_regelen
    t = c.t
    a = c.staat.auth
    # v2.104.9: voortgang zichtbaar in het venster (tenant.progress); dit kan enkele minuten duren
    v = c.staat.voortgang[t.id] = {'tekst': 'GDAP-relaties en toewijzingen nakijken...', 'begin': time.time()}

    def meld(x: str) -> None:
        v['tekst'] = x
    fout = ''
    nieuw = False
    try:
        try:
            nieuw = toegang_regelen(GdapInfo(_partner(c)), t.id, meld, max_sec=300)
        except GdapMelding as e:
            fout = str(e)
            log.warning('Toegang herstellen bij %s: %s', t.naam, fout)
        meld('Tokens vernieuwen (nieuwe rollen staan pas in een nieuw token)...')
        a.vergeet(t.id)
        try:
            meld('App-koppeling controleren en aanvullen...')
            t.rechten_nu(90)
        except Exception as e:  # noqa: BLE001
            log.info('Rechten aanvullen na GDAP-herstel: %s', str(e)[:200])
        meld('Exchange Online opnieuw verbinden...')
        with t.lock:
            t._exo_herstel_t, t._exo_herstel_n = 0, 0
        t.exo_herstellen(wacht=True)
        meld('Opnieuw controleren...')
        c.L(f"GDAP-toegang bij {t.naam} {'aangevuld' if nieuw else 'gecontroleerd'}; tokens vernieuwd.")
        r = _check(c)
    finally:
        if c.staat.voortgang.get(t.id) is v:
            c.staat.voortgang.pop(t.id, None)
    if fout:
        r['problems'].insert(0, fout)
        r['ok'] = False
    r['changed'] = nieuw
    return r


@api('gdap.opnieuw')
def gdap_opnieuw(c: Ctx, b: dict) -> dict:
    """v2.104.9: opnieuw beginnen bij de open klant als de relatie niet werkt (bijv. toewijzing blijft 'pending', klant ziet
    '0 rollen', link 'could not be accepted'). Beeindigt de actieve relaties die de app maakte (naam begint met 'Justdata';
    Lighthouse en andere blijven) en geeft EEN link om opnieuw goed te keuren. Staat er al een relatie op goedkeuring, dan die
    link (een partner kan een wachtende relatie niet intrekken; meerdere wachtende relaties kunnen elkaar in de weg zitten),
    alleen met {hergebruik: true}; sinds v2.104.10 standaard altijd een verse relatie. {soort: 'tijdelijk'|'definitief'} voor een nieuwe relatie."""
    if not is_directie(c.staat):
        raise ApiFout('Opnieuw beginnen met een GDAP-relatie doet de directie.')
    from .gdap import GEWEIGERD, relaties_van
    p = _partner(c)
    tid = c.t.id
    rels = relaties_van(p, tid)
    gestopt = []
    for r in rels:
        if r.get('status') == 'active' and str(r.get('displayName') or '').startswith('Justdata'):
            try:
                p.post(f"{REL}/{r['id']}/requests", {'action': 'terminate'})
                gestopt.append(r.get('displayName') or r['id'])
                GEWEIGERD.pop(r['id'], None)
            except ApiFout as e:
                log.warning('GDAP-relatie %s beeindigen: %s', r.get('displayName'), str(e)[:300])
                raise ApiFout(f"De relatie '{r.get('displayName')}' kon niet worden beeindigd: {e}") from e
    wacht = sorted([r for r in rels if r.get('status') == 'approvalPending'], key=lambda r: str(r.get('createdDateTime') or ''))
    # v2.104.10: standaard altijd een verse relatie. Een oude wachtende link gaf bij de klant 'invalid id'.
    if wacht and b.get('hergebruik'):
        r = wacht[-1]
        uit = {'link': goedkeuringslink(r['id']), 'name': r.get('displayName') or '', 'reused': True,
               'roles': len((r.get('accessDetails') or {}).get('unifiedRoles') or []), 'end': str(r.get('duration') or '')}
    else:
        try:
            n = gdap_nieuw(c, {'name': c.t.naam, 'tenantId': tid, 'soort': b.get('soort') or 'tijdelijk'})
        except ApiFout as e:
            if not gestopt:
                raise
            _CACHE.clear()
            log.warning('GDAP opnieuw bij %s: oude relatie(s) %s beeindigd, nieuwe mislukt: %s', tid, gestopt, str(e)[:300])
            raise ApiFout(f"Let op: de oude relatie ({', '.join(gestopt)}) is al beeindigd, maar de nieuwe relatie kon niet worden aangemaakt: {e} "
                          'Justdata heeft bij deze klant nu geen toegang via die relatie. Probeer het opnieuw, of maak de relatie aan via Ontbrekende klanten.') from e
        uit = {'link': n['link'], 'name': n['name'], 'reused': False, 'roles': n.get('roles'), 'end': f"{n.get('days')} dagen"}
    _CACHE.clear()
    c.L(f"GDAP bij {c.t.naam} opnieuw begonnen: {len(gestopt)} relatie(s) beeindigd, goedkeuringslink '{uit['name']}' klaar.")
    log.info('GDAP opnieuw bij %s: beeindigd %s, link voor %s (%s)', tid, gestopt, uit['name'], 'bestaand' if uit['reused'] else 'nieuw')
    return {**uit, 'terminated': gestopt, 'waiting': len(wacht)}
