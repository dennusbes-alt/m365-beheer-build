"""Verborgen zelftest met de echte koppelingen (v2.78). Niet in de interface: alleen te starten via de lokale sleutel van de lopende
app (server '/api/_zelftest', X-Instantie uit M365Beheer-instantie.json in het eigen gebruikersprofiel). Uitkomst in zelftest.json
(lokale app-map) en het app-logboek ('Zelftest: ...').

1. Leescontrole (verandert niets): van elk Autotask-onderdeel dat de app gebruikt wat de API mag (aanmaken/wijzigen/verwijderen/
   opvragen) en of de velden die de app wijzigt niet alleen-lezen zijn; rollen Level 1/2; Datto RMM, Datto Backup, Datto EDR, IT Glue,
   Pax8 (verbinding + een kleine opvraging).
2. Schrijftest (alleen met schrijf=True): op één vast intern testticket ('Zelftest Justdata beheer', bedrijf intern, afgerond, zonder
   behandelaar, dus nergens in de lijsten of meldingen): tweede behandelaar erbij/eraf, tijdregel als Level 2 en Level 1 (rol en
   tarief controleren), niet-factureerbaar zetten en terug, checklist-item, notitie. Testtijd wordt weer verwijderd.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import traceback
from datetime import datetime

from . import lokaal
from .clients import ApiFout
from .h_backup import GEDEELD

log = logging.getLogger('m365beheer')
BESTAND = 'zelftest.json'
_BEZIG = {'b': False}
TITEL = 'Zelftest Justdata beheer (niet verwijderen, wordt door de app gebruikt)'

# entiteit -> wat de app ermee doet: c = aanmaken, u = wijzigen, d = verwijderen, q = opvragen
ENTITEITEN = {
    'Tickets': 'cuq', 'TicketNotes': 'cq', 'TicketSecondaryResources': 'cdq', 'TimeEntries': 'cudq', 'TicketCharges': 'cudq',
    'TicketChecklistItems': 'cudq', 'TicketChangeRequestApprovals': 'cq', 'Contacts': 'cuq', 'Companies': 'cuq', 'CompanyToDos': 'cuq',
    'CompanyNotes': 'cuq', 'Contracts': 'cuq', 'ContractServices': 'cuq', 'ContractServiceBundles': 'cuq', 'ContractServiceAdjustments': 'c',
    'ContractServiceBundleAdjustments': 'c', 'ContractRates': 'cq', 'ContractExclusionBillingCodes': 'cq', 'ContractBlocks': 'q',
    'ContractMilestones': 'cq', 'Services': 'cuq', 'ServiceBundles': 'cuq', 'ServiceBundleServices': 'cq', 'Products': 'cuq',
    'ConfigurationItems': 'cq', 'Opportunities': 'cuq', 'Projects': 'cuq', 'Tasks': 'cuq', 'Phases': 'cq', 'ProjectNotes': 'cq',
    'TaskNotes': 'cq', 'ServiceCalls': 'cudq', 'ServiceCallTickets': 'cq', 'ServiceCallTicketResources': 'cq', 'Resources': 'q',
    'Roles': 'q', 'ResourceRoles': 'q', 'ResourceServiceDeskRoles': 'q', 'ResourceRoleQueues': 'q', 'ResourceRoleDepartments': 'q',
    'BillingCodes': 'q', 'BillingItems': 'q',
}
# velden die de app wijzigt (mogen niet alleen-lezen zijn)
VELDEN = {
    'TimeEntries': ['isNonBillable', 'roleID', 'summaryNotes', 'hoursWorked', 'startDateTime', 'endDateTime'],   # hoursToBill is alleen-lezen (de app wijzigt het niet)
    'Tickets': ['assignedResourceID', 'assignedResourceRoleID', 'status', 'priority', 'queueID', 'ticketType', 'contactID', 'title',
                'description', 'companyID', 'contractID', 'resolution', 'serviceLevelAgreementID'],
    'TicketCharges': ['isBillableToCompany', 'unitQuantity', 'unitPrice'],
    'TicketSecondaryResources': ['resourceID', 'roleID'],
    'TicketChecklistItems': ['isCompleted', 'itemName'],
    'CompanyToDos': ['completedDate', 'activityDescription'],
    'Opportunities': ['status', 'closedDate', 'probability', 'amount', 'description'],
    'Tasks': ['status', 'assignedResourceID', 'estimatedHours', 'endDateTime'],
    'ContractServices': ['invoiceDescription'],   # adjustedPrice staat niet in de veldenlijst maar is volgens Autotask het schrijfbare prijsveld
    'Services': ['unitCost', 'unitPrice', 'isActive'],
}


def _stap(res: list, groep: str, naam: str, fn) -> object:
    t0 = time.time()
    try:
        uit = fn()
        res.append({'groep': groep, 'naam': naam, 'ok': True, 'detail': str(uit if uit is not None else '')[:300], 'ms': int((time.time() - t0) * 1000)})
        return uit
    except Exception as e:  # noqa: BLE001
        res.append({'groep': groep, 'naam': naam, 'ok': False, 'detail': f'{type(e).__name__}: {str(e)[:400]}', 'ms': int((time.time() - t0) * 1000)})
        if not isinstance(e, ApiFout):
            log.info('Zelftest %s/%s: %s', groep, naam, traceback.format_exc()[-800:])
        return None


INFO: dict = {}
DIAG_VELDEN = ('ContractServices', 'ContractServiceBundles', 'ContractServiceAdjustments', 'ContractServiceBundleAdjustments', 'TimeEntries', 'TicketSecondaryResources')


def _diagnose(at) -> None:
    """Volledige rol- en veldnamen voor het nalopen (niet in de stappen, apart in 'info')."""
    try:
        INFO['rollen'] = [{'id': r.get('id'), 'name': r.get('name'), 'rate': r.get('hourlyRate'), 'active': r.get('isActive')}
                          for r in at.query('Roles', [{'op': 'gte', 'field': 'id', 'value': 0}], ['id', 'name', 'hourlyRate', 'isActive'], 300)]
    except ApiFout as e:
        INFO['rollen'] = str(e)
    for ent in ('Roles', 'ResourceServiceDeskRoles', 'ResourceRoles', 'ResourceRoleQueues'):
        try:
            INFO[f'mag {ent}'] = {k: v for k, v in ((at.req('GET', f'{ent}/entityInformation') or {}).get('info') or {}).items() if k.startswith('can')}
        except ApiFout as e:
            INFO[f'mag {ent}'] = str(e)
    for ent in DIAG_VELDEN:
        try:
            INFO[f'velden {ent}'] = [f"{f['name']}{' (ro)' if f.get('isReadOnly') else ''}{' (verplicht)' if f.get('isRequired') else ''}"
                                     for f in (at.req('GET', f'{ent}/entityInformation/fields') or {}).get('fields') or []]
        except ApiFout as e:
            INFO[f'velden {ent}'] = str(e)


def _autotask_lees(res: list) -> None:
    from . import h_autotask as A
    at = A._at()
    _diagnose(at)
    for ent, nodig in ENTITEITEN.items():
        def kijk(ent=ent, nodig=nodig):
            info = (at.req('GET', f'{ent}/entityInformation') or {}).get('info') or {}
            mist = [w for k, w in (('c', 'aanmaken'), ('u', 'wijzigen'), ('d', 'verwijderen'), ('q', 'opvragen'))
                    if k in nodig and not info.get({'c': 'canCreate', 'u': 'canUpdate', 'd': 'canDelete', 'q': 'canQuery'}[k])]
            if mist:
                raise ApiFout(f"API mag niet: {', '.join(mist)} (info: {json.dumps({k: v for k, v in info.items() if k.startswith('can')})})")
            if ent in VELDEN:
                velden = {f['name'].lower(): f for f in (at.req('GET', f'{ent}/entityInformation/fields') or {}).get('fields') or []}
                fout = []
                for v in VELDEN[ent]:
                    f = velden.get(v.lower())
                    if not f:
                        fout.append(f'{v} bestaat niet')
                    elif f.get('isReadOnly'):
                        fout.append(f'{v} is alleen-lezen')
                if fout:
                    raise ApiFout('; '.join(fout))
            return 'ok'
        _stap(res, 'Autotask (lezen)', ent, kijk)
    _stap(res, 'Autotask (lezen)', 'Rollen Level 1 / Level 2', lambda: {k: (v or {}).get('name') for k, v in A.niveau_rollen(at).items()} if all(A.niveau_rollen(at).get(k) for k in ('l1', 'l2'))
          else (_ for _ in ()).throw(ApiFout(f'niet gevonden: {A.niveau_rollen(at)}')))
    _stap(res, 'Autotask (lezen)', 'Ik (medewerker en niveau)', lambda: {**{k: v for k, v in A._ik(at).items() if k in ('id', 'name', 'role')}, 'l2': A.mijn_niveau(at, A._ik(at))['l2']})
    _stap(res, 'Autotask (lezen)', 'Eindstatussen', lambda: A.eindstatussen(at))


def _zelftest_ticket(at) -> int:
    from . import h_autotask as A
    try:
        d = json.loads(GEDEELD.lees_raw('zelftest', 0) or '{}')
    except ValueError:
        d = {}
    if d.get('ticketId'):
        t = (at.req('GET', f"Tickets/{int(d['ticketId'])}") or {}).get('item')
        if t:
            return int(t['id'])
    inst = A._instellingen()
    pl = at.picklists('Tickets')
    prio = next((p['value'] for p in pl.get('priority', []) if str(p.get('label') or '').lower() in ('low', 'laag')), None) or (pl.get('priority') or [{}])[0].get('value')
    body = {'companyID': int(inst.get('internCompanyID') or 0), 'title': TITEL, 'status': A.eindstatussen(at, inst)['complete'], 'priority': prio,
            'description': 'Dit ticket gebruikt Justdata beheer om te controleren of alles in Autotask werkt. Afgerond en zonder behandelaar; niet verwijderen.'}
    try:
        r = at.req('POST', 'Tickets', body)
    except ApiFout as e:
        from .h_sdniveau import inrichting
        q = inrichting().get('l2Queue') or inrichting().get('l1Queue')
        log.info('Zelftest-ticket zonder queue geweigerd (%s), met queue %s', str(e)[:120], q)
        r = at.req('POST', 'Tickets', {**body, 'queueID': q})
    tid = int(r.get('itemId') or (r.get('item') or {}).get('id'))
    GEDEELD.schrijf_raw('zelftest', json.dumps({'ticketId': tid}))
    return tid


def _herstel(res: list, toepassen: bool) -> None:
    """Tariefinrichting in Autotask (besluit Justdata 01-12-2026: tarief op de persoonsrol):
    - persoonsrol van iedereen in de L1-groep van de inrichting: uurtarief EUR 75; in de L2-groep: EUR 127,50 (L2 gaat voor);
      persoonsrol = de rol uit de inrichting ('resource:rol'), anders de standaard-servicedeskrol van die resource;
    - 'Level I Engineer' (de Level 1-rol): EUR 75; Level 2-medewerkers krijgen die rol erbij (servicedeskrol, en per queue) zodat ze
      tegen het Level 1-tarief kunnen boeken;
    - rollen van mensen in geen van beide groepen blijven ongemoeid (lijst in de uitkomst).
    toepassen=False: alleen het plan (niets wijzigen)."""
    from . import h_autotask as A
    from .h_prijzen import TARIEF_VAST
    from .h_sdniveau import inrichting
    at = A._at()
    G = 'Autotask (tarieven' + (')' if toepassen else ', plan)')
    A._NIV.clear()
    l1rol = (A.niveau_rollen(at).get('l1') or {}).get('id')
    inr = inrichting()

    def leden(*groepen):
        uit = []
        for g in groepen:
            for x in inr.get(g) or []:
                d = str(x).split(':')
                if d[0].isdigit():
                    uit.append((int(d[0]), int(d[1]) if len(d) > 1 and d[1].isdigit() else None))
        return uit
    l1, l2 = leden('l1', 'l1Leads'), leden('l2')
    alle_res = sorted({r for r, _ in l1 + l2})
    sd = at.query('ResourceServiceDeskRoles', [{'op': 'in', 'field': 'resourceID', 'value': alle_res}], ['id', 'resourceID', 'roleID', 'isDefault', 'isActive'], 1000) if alle_res else []
    rollen = {r['id']: r for r in at.query('Roles', [{'op': 'gte', 'field': 'id', 'value': 0}], ['id', 'name', 'hourlyRate', 'isActive'], 500)}

    def persoonsrol(rid, rol):
        if rol:
            return rol
        eigen = [x for x in sd if x.get('resourceID') == rid and x.get('isActive', True) and x.get('roleID') != l1rol]
        std = [x for x in eigen if x.get('isDefault')]
        return (std or eigen or [{}])[0].get('roleID') if len(eigen) == 1 or std else None
    doel: dict = {}
    onzeker = []
    for niv, lijst in (('l1', l1), ('l2', l2)):
        for rid, rol in lijst:
            p = persoonsrol(rid, rol)
            if not p:
                onzeker.append(f'resource {rid}: geen eenduidige persoonsrol')
                continue
            if doel.get(p) != 'l2':
                doel[p] = niv
    if l1rol:
        doel[l1rol] = 'l1'

    def tarieven():
        regels = []
        for rol, niv in sorted(doel.items(), key=lambda x: str((rollen.get(x[0]) or {}).get('name'))):
            r = rollen.get(rol) or {}
            nu, wordt = float(r.get('hourlyRate') or 0), TARIEF_VAST[niv]
            if abs(nu - wordt) <= 0.004:
                regels.append(f"{r.get('name') or rol}: al {wordt}")
                continue
            if toepassen:
                at.req('PATCH', 'Roles', {'id': rol, 'hourlyRate': wordt})
                na = float(((at.req('GET', f'Roles/{rol}') or {}).get('item') or {}).get('hourlyRate') or 0)
                if abs(na - wordt) > 0.004:
                    raise ApiFout(f"{r.get('name')}: tarief bleef {na}")
            regels.append(f"{r.get('name') or rol} ({niv.upper()}): {nu} -> {wordt}")
        INFO['tarieven'] = regels + onzeker
        INFO['ongemoeid'] = sorted({str(r.get('name')) for k, r in rollen.items() if r.get('isActive') and k not in doel})
        return f'{len(regels)} rol(len) nagelopen' + (f'; {len(onzeker)} onzeker' if onzeker else '')
    _stap(res, G, 'Uurtarief per rol (L1 75, L2 127,50)', tarieven)

    def l1_bij_l2():
        if not l1rol:
            raise ApiFout('geen Level 1-rol gevonden')
        queues = [q for q in (inr.get('l1Queue'), inr.get('l2Queue'), inr.get('monQueue')) if q]
        try:
            rq = at.query('ResourceRoleQueues', [{'op': 'in', 'field': 'resourceID', 'value': sorted({r for r, _ in l2})}], ['id', 'resourceID', 'roleID', 'queueID', 'isActive'], 1000)
        except ApiFout:
            rq = []
        gedaan = []
        for rid in sorted({r for r, _ in l2}):
            if not any(x.get('resourceID') == rid and x.get('roleID') == l1rol for x in sd):
                if toepassen:
                    try:
                        at.req('POST', f'Resources/{rid}/ServiceDeskRoles', {'resourceID': rid, 'roleID': l1rol, 'isActive': True, 'isDefault': False})
                    except ApiFout as e:
                        if e.status not in (404, 405):
                            raise
                        at.req('POST', 'ResourceServiceDeskRoles', {'resourceID': rid, 'roleID': l1rol, 'isActive': True, 'isDefault': False})
                gedaan.append(f'{rid}: servicedeskrol Level 1')
            for q in queues:
                if not any(x.get('resourceID') == rid and x.get('roleID') == l1rol and str(x.get('queueID')) == str(q) for x in rq):
                    if toepassen:
                        try:
                            at.req('POST', f'Resources/{rid}/RoleQueues', {'resourceID': rid, 'roleID': l1rol, 'queueID': int(q), 'isActive': True})
                        except ApiFout as e:
                            if e.status not in (404, 405):
                                raise
                            at.req('POST', 'ResourceRoleQueues', {'resourceID': rid, 'roleID': l1rol, 'queueID': int(q), 'isActive': True})
                    gedaan.append(f'{rid}: Level 1 op queue {q}')
        A._ROLLEN.clear()
        INFO['l1-bij-l2'] = gedaan
        return f'{len(gedaan)} toevoeging(en)' + ('' if toepassen else ' (plan)')
    _stap(res, G, 'Level 1-rol bij Level 2-medewerkers (ook per queue)', l1_bij_l2)
    A._NIV.clear()


def _autotask_schrijf(res: list) -> None:
    from . import h_autotask as A, h_tweede as T
    at = A._at()
    ik = A._ik(at)
    G = 'Autotask (schrijven)'
    tid = _stap(res, G, 'Testticket', lambda: _zelftest_ticket(at))
    if not tid:
        return
    nr = A.niveau_rollen(at)
    l1, l2 = (nr.get('l1') or {}).get('id'), (nr.get('l2') or {}).get('id')

    def tweede():
        T.toevoegen(at, tid, ik['id'])
        lijst = T.lijst(at, tid)
        mij = [x for x in lijst if x['resourceId'] == ik['id']]
        if not mij:
            raise ApiFout(f'na toevoegen niet in de lijst: {lijst}')
        for x in mij:
            T.weghalen(at, tid, x['id'])
        rest = [x for x in T.lijst(at, tid) if x['resourceId'] == ik['id']]
        if rest:
            raise ApiFout('weghalen niet gelukt')
        return f"erbij en eraf gelukt (rol {mij[0].get('role') or mij[0].get('roleId')})"
    _stap(res, G, 'Tweede behandelaar erbij en eraf', tweede)

    gemaakt: list = []

    def tijd(niveau, verwacht):
        def doe():
            r = A._tijdregel(at, {'id': tid}, ik, 15, f'Zelftest Justdata beheer ({niveau}), wordt direct verwijderd', A._instellingen(), niveau=niveau)
            if not r.get('id'):
                raise ApiFout(f'geen id terug: {r}')
            gemaakt.append(r['id'])
            e = (at.req('GET', f"TimeEntries/{r['id']}") or {}).get('item') or {}
            if verwacht and e.get('roleID') != verwacht:
                raise ApiFout(f"rol {e.get('roleID')} in plaats van {verwacht} ({niveau})")
            return f"tijdregel {r['id']} met rol {e.get('roleID')}"
        return doe
    eind = A.eindstatussen(at)['complete']
    open_ = next((p['value'] for p in at.picklists('Tickets').get('status', []) if str(p.get('label') or '').strip().lower() in ('in progress', 'in behandeling')), None)
    if open_ is not None:
        _stap(res, G, 'Testticket even open (voor tijd)', lambda: at.req('PATCH', 'Tickets', {'id': tid, 'status': open_}) and 'ok')
    info = A.mijn_niveau(at, ik)
    _stap(res, G, 'Tijd boeken (standaard: eigen rol)', tijd(None, ik['role']))
    if info['l2']:
        _stap(res, G, 'Tijd boeken als Level 1 (gekozen)', tijd('l1', l1))

    def nul():
        if not gemaakt:
            raise ApiFout('geen testtijdregel')
        i = gemaakt[0]
        at.req('PATCH', 'TimeEntries', {'id': i, 'isNonBillable': True})
        e = (at.req('GET', f'TimeEntries/{i}') or {}).get('item') or {}
        if not e.get('isNonBillable'):
            raise ApiFout(f'isNonBillable bleef {e.get("isNonBillable")}')
        at.req('PATCH', 'TimeEntries', {'id': i, 'isNonBillable': False})
        e = (at.req('GET', f'TimeEntries/{i}') or {}).get('item') or {}
        if e.get('isNonBillable'):
            raise ApiFout('terugzetten niet gelukt')
        return 'niet-factureerbaar en terug gelukt'
    _stap(res, G, 'Facturatie: niet factureren (€ 0) en terug', nul)

    def opruimen():
        weg = []
        for i in gemaakt:
            at.req('DELETE', f'TimeEntries/{i}')
            weg.append(i)
        return f'{len(weg)} testtijdregel(s) verwijderd'
    _stap(res, G, 'Testtijd opruimen', opruimen)
    if open_ is not None:
        _stap(res, G, 'Testticket weer afgerond', lambda: at.req('PATCH', 'Tickets', {'id': tid, 'status': eind}) and 'ok')

    def checklist():
        try:
            r = at.req('POST', f'Tickets/{tid}/ChecklistItems', {'ticketID': tid, 'itemName': 'Zelftest', 'isCompleted': False})
            pad = f'Tickets/{tid}/ChecklistItems'
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            r = at.req('POST', 'TicketChecklistItems', {'ticketID': tid, 'itemName': 'Zelftest', 'isCompleted': False})
            pad = 'TicketChecklistItems'
        i = r.get('itemId')
        at.req('PATCH', pad, {'id': i, 'isCompleted': True})
        try:
            at.req('DELETE', f'{pad}/{i}')
        except ApiFout:
            at.req('DELETE', f'Tickets/{tid}/ChecklistItems/{i}')
        return f'aanmaken, afvinken, verwijderen ({pad})'
    _stap(res, G, 'Checklist-item', checklist)

    _stap(res, G, 'Notitie', lambda: A._notitie(at, tid, 'Zelftest', f'Zelftest {datetime.now():%d-%m-%Y %H:%M}', A._instellingen()))
    _stap(res, G, 'Ticket wijzigen (omschrijving)', lambda: at.req('PATCH', 'Tickets', {'id': tid, 'description': f'Zelftest Justdata beheer, laatst {datetime.now():%d-%m-%Y %H:%M}. Niet verwijderen.'}) and 'ok')


def _anderen(res: list) -> None:
    from . import h_backup, h_edr, h_itglue, h_pax8, h_rmm
    G = 'Koppelingen (lezen)'

    def of_overslaan(fn):
        def doe():
            try:
                return fn()
            except ApiFout as e:
                if 'koppel' in str(e).lower() or 'niet ingesteld' in str(e).lower():
                    return f'overgeslagen: {e}'
                raise
        return doe
    _stap(res, G, 'Datto RMM', of_overslaan(lambda: f"sites: {len((h_rmm._req('GET', '/api/v2/account/sites', None, params={'max': 1}) or {}).get('sites') or [])} (1 opgevraagd)"))
    _stap(res, G, 'Datto Backup (BCDR)', of_overslaan(lambda: 'verbinding ok' if h_backup._datto_get('/bcdr/device', {'_page': 1, '_perPage': 1}) is not None else 'leeg'))
    _stap(res, G, 'Datto EDR', of_overslaan(lambda: f"versie {h_edr._req('GET', '/api/Version')}"[:120]))
    _stap(res, G, 'IT Glue', of_overslaan(lambda: 'verbinding ok' if h_itglue._req('GET', '/organizations', params={'page[size]': 1}) is not None else 'leeg'))
    _stap(res, G, 'Pax8', of_overslaan(lambda: 'verbinding ok' if h_pax8._req('GET', '/companies', params={'page': 0, 'size': 1}) is not None else 'leeg'))


def draai(staat, schrijf: bool = False, herstel: str | None = None) -> dict:
    from .h_backup import _AUTH
    from .rechten import is_justdata
    if not is_justdata(staat):
        return {'ok': False, 'fout': 'Niet ingelogd met een Justdata-account.'}
    if _BEZIG['b']:
        return {'ok': False, 'fout': 'Zelftest loopt al.'}
    _BEZIG['b'] = True
    _AUTH['auth'] = staat.auth
    res: list = []
    t0 = time.time()
    try:
        from .clients import achtergrond
        with achtergrond():
            _stap(res, 'Autotask (lezen)', 'Verbinding', lambda: 'ok' if __import__('m365beheer.h_autotask', fromlist=['_at'])._at() else '')
            _autotask_lees(res)
            if herstel == 'plan' and not schrijf:
                _herstel(res, False)
            if schrijf:
                if herstel in ('plan', 'ja'):
                    _herstel(res, herstel == 'ja')
                _autotask_schrijf(res)
            _anderen(res)
    finally:
        _BEZIG['b'] = False
    uit = {'info': dict(INFO), 'herstel': herstel, 'at': datetime.now().isoformat(timespec='seconds'), 'schrijf': schrijf, 'sec': round(time.time() - t0, 1), 'ok': all(r['ok'] for r in res),
           'fout': [r for r in res if not r['ok']], 'stappen': res}
    try:
        from . import __version__
        uit['versie'] = __version__
    except Exception:  # noqa: BLE001
        pass
    lokaal.schrijf(BESTAND, uit)
    log.info('Zelftest (%s): %d stappen, %d fout, %.0f s', 'met schrijftest' if schrijf else 'alleen lezen', len(res), len(uit['fout']), uit['sec'])
    for r in uit['fout']:
        log.info('Zelftest FOUT %s / %s: %s', r['groep'], r['naam'], r['detail'])
    return uit


def start(staat, schrijf: bool = False, herstel: str | None = None) -> None:
    threading.Thread(target=lambda: draai(staat, schrijf, herstel), daemon=True, name='zelftest').start()


def stand() -> dict:
    return lokaal.lees(BESTAND, {}) or {}
