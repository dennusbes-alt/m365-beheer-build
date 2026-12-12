"""Universal Print (v2.89): printers, printershares (met wie mag printen), afdruktaken, connectors en instellingen.

Graph v1.0 /print. Gedelegeerde rechten: Printer.ReadWrite.All, PrinterShare.ReadWrite.All, PrintJob.ReadWriteBasic.All,
PrintConnector.ReadWrite.All, PrintSettings.ReadWrite.All. GDAP-rol bij de klant: Printer Administrator (staat sinds v2.89 in
de rollen van een nieuwe relatie; bestaande relaties hebben hem niet). De klant heeft een Universal Print-licentie nodig
(zit in Microsoft 365 Business Premium, E3, E5). Een printer registreren gebeurt op de printer of met de Universal Print-connector
(niet via de API); daarna deelt de app hem en regelt wie erop mag printen.
NIET getest met een echte tenant.
"""
from __future__ import annotations

import logging

from .clients import ApiFout, Graph, parallel
from .context import Ctx, VERS, api

log = logging.getLogger('m365beheer')
G = 'https://graph.microsoft.com/v1.0'
ROL = 'Printer Administrator'
UP_HOST = 'https://graph.microsoft.com'
KLANTLOGIN = 'KLANTLOGIN: '
# v2.146.2: Universal Print werkt niet via GDAP (Microsoft eist een Universal Print-licentie op het account van de beheerder, en een
# Justdata-account kan geen licentie van de klant krijgen; foutmelding 'The token does not have one or more required security scopes').
# Daarom: één keer per sessie inloggen met een beheeraccount van de klant (Printer Administrator of Global Administrator, met een
# licentie met Universal Print). Alleen in het geheugen (zelfde mechanisme als SharePoint-mappen, auth.login_klant).


def _pg(c: Ctx):
    """Graph-client voor Universal Print: met het klantaccount als daarmee is ingelogd, anders de gewone (GDAP)."""
    a = c.staat.auth
    if c.t.id != a.home_tenant and a.token_klant(c.t.id, UP_HOST):
        return Graph(lambda: a.token_klant(c.t.id, UP_HOST) or a.token(c.t.id, 'graph'))
    return c.g
STAND = {'idle': 'Klaar', 'processing': 'Bezig met afdrukken', 'stopped': 'Gestopt', 'unknown': 'Onbekend'}
JOB = {'pending': 'Wacht', 'processing': 'Bezig', 'paused': 'Gepauzeerd', 'stopped': 'Gestopt', 'completed': 'Klaar', 'canceled': 'Geannuleerd',
       'aborted': 'Afgebroken', 'unknownFutureValue': 'Onbekend'}


def _up(c: Ctx, fn):
    """Bij 401/403: rechten aanvullen en één keer opnieuw; daarna een melding die zegt wat er ontbreekt."""
    try:
        return fn()
    except ApiFout as e:
        if e.status not in (401, 403):
            raise
        if c.t.id != c.staat.auth.home_tenant and c.t.rechten_nu() == 'aangevuld':
            c.staat.auth.vergeet(c.t.id)
            try:
                return fn()
            except ApiFout as e2:
                e = e2
                if e.status not in (401, 403):
                    raise
        tekst = str(e)
        log.info('Universal Print %s: %s', e.status, tekst[:300])
        if c.t.id == c.staat.auth.home_tenant:   # eigen Justdata-tenant: geen GDAP; ontbreekt de toestemming voor de app?
            from .h_appinrichting import ontbrekende_scopes
            try:
                mist = [r for r in ontbrekende_scopes(c) if r.startswith('Print')]
            except Exception:  # noqa: BLE001
                mist = []
            if mist:
                raise ApiFout('TOESTEMMING: In de Justdata-tenant heeft de app nog geen toestemming voor Universal Print (' + ', '.join(mist) +
                              "). Klik op 'Toestemming bijwerken' en log in als Global Administrator; daarna werkt het direct.", e.status) from None
            raise ApiFout('Universal Print weigert de toegang in de Justdata-tenant. Controleer of je account Global Administrator of Printer Administrator is '
                          f'en of er een licentie met Universal Print is. Melding van Microsoft: {tekst[:200]}', e.status) from None
        wie = c.staat.auth.klant_account(c.t.id)
        if not wie:
            raise ApiFout(KLANTLOGIN + 'Microsoft laat Universal Print niet beheren met je Justdata-account (GDAP): het account moet zelf een licentie '
                          'met Universal Print hebben, en dat kan alleen bij een account van de klant. Log één keer in met een beheeraccount van de '
                          f'klant (rol Printer Administrator of Global Administrator, met Business Premium, E3 of E5). Melding van Microsoft: {tekst[:160]}',
                          e.status) from None
        if 'licen' in tekst.lower() or 'not enabled' in tekst.lower():
            raise ApiFout('Universal Print is bij deze klant niet actief. Nodig: een licentie met Universal Print (Microsoft 365 Business Premium, '
                          f'E3 of E5), ook op het klantaccount {wie}. Melding van Microsoft: {tekst[:200]}', e.status) from None
        raise ApiFout(f'Universal Print weigert ook het klantaccount {wie}. Controleer dat dit account de rol Printer Administrator (of Global '
                      'Administrator) heeft en zelf een licentie met Universal Print (Business Premium, E3 of E5). '
                      f'Melding van Microsoft: {tekst[:200]}', e.status) from None


def _printer(p: dict, aandelen: dict) -> dict:
    st = p.get('status') or {}
    loc = p.get('location') or {}
    plek = ', '.join(x for x in [loc.get('building'), loc.get('floor') and f"verdieping {loc.get('floor')}", loc.get('roomName') or loc.get('roomDescription'), loc.get('city')] if x)
    return {'id': p['id'], 'name': p.get('displayName') or '', 'manufacturer': p.get('manufacturer') or '', 'model': p.get('model') or '',
            'state': st.get('state') or 'unknown', 'stateNl': STAND.get(st.get('state') or 'unknown', st.get('state') or ''), 'details': st.get('details') or [],
            'description': st.get('description') or '', 'location': plek, 'locationRaw': loc, 'registered': p.get('registeredDateTime') or '',
            'shared': bool(p.get('isShared')), 'shares': aandelen.get(p['id'], []), 'physical': p.get('hasPhysicalDevice', True)}


@api('print.overzicht')
def print_overzicht(c: Ctx, b: dict) -> dict:
    # 30 s in het geheugen (zoals de rest van de app); Vernieuwen en na elke wijziging: vers
    return c.t.cache('print.overzicht', lambda: _print_overzicht(c, b), VERS, bool(b.get('fresh')))


def _print_overzicht(c: Ctx, b: dict) -> dict:
    """Printers, shares, connectors, instellingen en of de licentie er is."""
    g = _pg(c)

    def ophalen():
        r = parallel({
            'printers': lambda: g.all('/print/printers?$top=500'),
            'shares': lambda: g.all('/print/shares?$top=500&$expand=printer($select=id,displayName)'),
            'connectors': lambda: g.all('/print/connectors?$top=200'),
            'print': lambda: g.get('/print'),
            'skus': lambda: g.all('/subscribedSkus?$select=skuPartNumber,servicePlans,prepaidUnits,consumedUnits'),
        })
        if isinstance(r['printers'], Exception):
            raise r['printers']
        return r
    r = _up(c, ophalen)
    aandelen: dict = {}
    shares = []
    for s in (r['shares'] if isinstance(r['shares'], list) else []):
        pid = (s.get('printer') or {}).get('id') or ''
        x = {'id': s['id'], 'name': s.get('displayName') or '', 'printerId': pid, 'printer': (s.get('printer') or {}).get('displayName') or '',
             'allowAll': bool(s.get('allowAllUsers')), 'created': s.get('createdDateTime') or ''}
        shares.append(x)
        aandelen.setdefault(pid, []).append({'id': x['id'], 'name': x['name'], 'allowAll': x['allowAll']})
    printers = sorted((_printer(p, aandelen) for p in r['printers']), key=lambda x: x['name'].lower())
    cons = [{'id': x['id'], 'name': x.get('displayName') or '', 'version': x.get('appVersion') or '', 'host': x.get('fullyQualifiedDomainName') or '',
             'os': x.get('operatingSystem') or '', 'registered': x.get('registeredDateTime') or ''} for x in (r['connectors'] if isinstance(r['connectors'], list) else [])]
    lic = None
    if isinstance(r['skus'], list):
        lic = any(any('UNIVERSAL_PRINT' in str(sp.get('servicePlanName') or '').upper() for sp in (s.get('servicePlans') or [])) for s in r['skus'])
    inst = (r['print'] or {}).get('settings') if isinstance(r['print'], dict) else None
    return {'printers': printers, 'shares': sorted(shares, key=lambda x: x['name'].lower()), 'connectors': cons, 'license': lic,
            'account': c.staat.auth.klant_account(c.t.id) if c.t.id != c.staat.auth.home_tenant else '',
            'settings': {'conversion': bool((inst or {}).get('documentConversionEnabled'))} if inst is not None else None,
            'portal': 'https://portal.azure.com/#view/Universal_Print/MainMenuBlade/~/Overview'}


@api('print.jobs')
def print_jobs(c: Ctx, b: dict) -> dict:
    """{printerId}: de laatste afdruktaken van een printer."""
    pid = str(b.get('printerId') or '')
    l = _up(c, lambda: _pg(c).all(f'/print/printers/{pid}/jobs?$top=100'))
    uit = []
    for j in l:
        st = j.get('status') or {}
        door = j.get('createdBy') or {}
        uit.append({'id': j['id'], 'created': j.get('createdDateTime') or '', 'state': st.get('state') or '', 'stateNl': JOB.get(st.get('state') or '', st.get('state') or ''),
                    'description': st.get('description') or '', 'by': door.get('displayName') or door.get('userPrincipalName') or '',
                    'name': ((j.get('documents') or [{}])[0] or {}).get('displayName') or ''})
    uit.sort(key=lambda x: x['created'], reverse=True)
    return {'jobs': uit}


@api('print.job.cancel')
def print_job_cancel(c: Ctx, b: dict) -> dict:
    pid, jid = str(b.get('printerId') or ''), str(b.get('jobId') or '')
    _up(c, lambda: _pg(c).post(f'/print/printers/{pid}/jobs/{jid}/cancel', {}))
    c.L(f'Afdruktaak geannuleerd op printer {b.get("printer") or pid}.')
    return {}


@api('print.printer.save')
def print_printer_save(c: Ctx, b: dict) -> dict:
    """{id, name?, location?: {building, floor, roomName, city}}: naam en locatie van een printer."""
    pid = str(b.get('id') or '')
    body: dict = {}
    if b.get('name'):
        body['displayName'] = str(b['name']).strip()[:200]
    if isinstance(b.get('location'), dict):
        l = b['location']
        body['location'] = {k: (str(l.get(k) or '').strip() or None) for k in ('building', 'floor', 'roomName', 'city')}
    if not body:
        raise ApiFout('Niets om op te slaan.')
    _up(c, lambda: _pg(c).patch(f'/print/printers/{pid}', body))
    c.L(f"Printer {body.get('displayName') or pid} bijgewerkt.")
    return {}


@api('print.printer.delete')
def print_printer_delete(c: Ctx, b: dict) -> dict:
    pid = str(b.get('id') or '')
    _up(c, lambda: _pg(c).delete(f'/print/printers/{pid}'))
    c.L(f"Printer {b.get('name') or pid} uit Universal Print verwijderd (registratie ongedaan).")
    return {}


@api('print.share.save')
def print_share_save(c: Ctx, b: dict) -> dict:
    """{id?, printerId, name, allowAll}: printer delen (nieuw) of de share wijzigen."""
    naam = str(b.get('name') or '').strip()
    if not naam:
        raise ApiFout('Geef de share een naam (zo zien gebruikers de printer).')
    sid = str(b.get('id') or '')
    if sid:
        _up(c, lambda: _pg(c).patch(f'/print/shares/{sid}', {'displayName': naam, 'allowAllUsers': bool(b.get('allowAll'))}))
        c.L(f"Printershare '{naam}' gewijzigd.")
        return {'id': sid}
    pid = str(b.get('printerId') or '')
    r = _up(c, lambda: _pg(c).post('/print/shares', {'displayName': naam, 'allowAllUsers': bool(b.get('allowAll')), 'printer@odata.bind': f'{G}/print/printers/{pid}'}))
    c.L(f"Printer gedeeld als '{naam}'" + (' (iedereen mag printen).' if b.get('allowAll') else '.'))
    return {'id': (r or {}).get('id')}


@api('print.share.delete')
def print_share_delete(c: Ctx, b: dict) -> dict:
    sid = str(b.get('id') or '')
    _up(c, lambda: _pg(c).delete(f'/print/shares/{sid}'))
    c.L(f"Printershare '{b.get('name') or sid}' verwijderd (gebruikers zien de printer niet meer).")
    return {}


@api('print.share.access')
def print_share_access(c: Ctx, b: dict) -> dict:
    """{id}: wie mag op deze share printen (gebruikers en groepen)."""
    sid = str(b.get('id') or '')
    r = _up(c, lambda: parallel({'u': lambda: _pg(c).all(f'/print/shares/{sid}/allowedUsers?$select=id,displayName,userPrincipalName'),
                                 'g': lambda: _pg(c).all(f'/print/shares/{sid}/allowedGroups?$select=id,displayName')}))
    for k in ('u', 'g'):
        if isinstance(r[k], Exception):
            raise r[k]
    return {'users': [{'id': x['id'], 'name': x.get('displayName') or '', 'upn': x.get('userPrincipalName') or ''} for x in r['u']],
            'groups': [{'id': x['id'], 'name': x.get('displayName') or ''} for x in r['g']]}


@api('print.share.access.add')
def print_share_access_add(c: Ctx, b: dict) -> dict:
    """{id, users: [ids], groups: [ids]}"""
    sid = str(b.get('id') or '')
    n = 0
    for uid in b.get('users') or []:
        _up(c, lambda uid=uid: _pg(c).post(f'/print/shares/{sid}/allowedUsers/$ref', {'@odata.id': f'{G}/users/{uid}'}))
        n += 1
    for gid in b.get('groups') or []:
        _up(c, lambda gid=gid: _pg(c).post(f'/print/shares/{sid}/allowedGroups/$ref', {'@odata.id': f'{G}/groups/{gid}'}))
        n += 1
    c.L(f"Printershare '{b.get('name') or sid}': {n} gebruiker(s)/groep(en) mogen nu printen.")
    return {'n': n}


@api('print.share.access.remove')
def print_share_access_remove(c: Ctx, b: dict) -> dict:
    """{id, userId? | groupId?}"""
    sid = str(b.get('id') or '')
    if b.get('userId'):
        _up(c, lambda: _pg(c).delete(f"/print/shares/{sid}/allowedUsers/{b['userId']}/$ref"))
    elif b.get('groupId'):
        _up(c, lambda: _pg(c).delete(f"/print/shares/{sid}/allowedGroups/{b['groupId']}/$ref"))
    c.L(f"Printershare '{b.get('name') or sid}': toegang van {b.get('who') or 'een gebruiker'} ingetrokken.")
    return {}


@api('print.connector.delete')
def print_connector_delete(c: Ctx, b: dict) -> dict:
    cid = str(b.get('id') or '')
    _up(c, lambda: _pg(c).delete(f'/print/connectors/{cid}'))
    c.L(f"Universal Print-connector {b.get('name') or cid} verwijderd.")
    return {}


@api('print.settings.save')
def print_settings_save(c: Ctx, b: dict) -> dict:
    """{conversion}: documentconversie (nodig voor printers die geen PDF/XPS begrijpen)."""
    aan = bool(b.get('conversion'))
    _up(c, lambda: _pg(c).patch('/print', {'settings': {'documentConversionEnabled': aan}}))
    c.L(f"Universal Print: documentconversie {'aan' if aan else 'uit'}.")
    return {}


@api('print.klantlogin')
def print_klantlogin(c: Ctx, b: dict) -> dict:
    """Inloggen (browser) met een beheeraccount van de klant, voor Universal Print. Alleen in het geheugen, deze sessie."""
    wie = c.staat.auth.login_klant(c.t.id, UP_HOST)
    c.t.weg('print.overzicht')
    c.L(f'Voor Universal Print ingelogd met het klantaccount {wie} (alleen deze sessie).')
    return {'account': wie}


@api('print.klantlogout')
def print_klantlogout(c: Ctx, b: dict) -> dict:
    c.staat.auth.afmelden_klant(c.t.id)
    c.t.weg('print.overzicht')
    c.L('Klantaccount voor Universal Print afgemeld.')
    return {}
