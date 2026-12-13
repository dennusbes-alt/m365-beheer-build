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
    'ContractServiceBundleAdjustments': 'c', 'ContractRates': 'cq', 'ContractExclusionBillingCodes': 'cq',
    'ContractMilestones': 'cq', 'Services': 'cuq', 'ServiceBundles': 'cuq', 'ServiceBundleServices': 'cq', 'Products': 'cuq',
    'ConfigurationItems': 'cq', 'Opportunities': 'cuq', 'Projects': 'cuq', 'Tasks': 'cuq', 'Phases': 'cq', 'ProjectNotes': 'cq',
    'TaskNotes': 'cq', 'ServiceCalls': 'cudq', 'ServiceCallTickets': 'cq', 'ServiceCallTicketResources': 'cq', 'Resources': 'q',
    'Roles': 'q', 'ResourceRoles': 'q', 'ResourceServiceDeskRoles': 'q', 'ResourceRoleQueues': 'q', 'ResourceRoleDepartments': 'q',
    'BillingCodes': 'q', 'BillingItems': 'q',
    'Departments': 'q', 'ContractExclusionRoles': 'cq', 'ContractRoleCosts': 'cq', 'ContractBillingRules': 'cq', 'ContractBlocks': 'cq', 'ContractServiceUnits': 'q', 'ContractServiceBundleUnits': 'q',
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


def _herstel(res: list, toepassen: bool, keuze_namen: list[str] | None = None, l2_namen: list[str] | None = None) -> None:
    """Tariefinrichting in Autotask (besluit Justdata 01-12-2026), zie h_tarieven. Stappen:
    1. rol 'Level II Engineer' (EUR 127,50) aanmaken als die er niet is (voor wie van Level 1 naar Level 2 mag wisselen);
    2. wie mag wisselen (namen alleen via de aanroep) in de inrichting zetten ('l2Keuze');
    3. uurtarief van elke actieve rol: L2-groep 127,50, iedereen anders 75, Level I 75, Level II 127,50;
    4. L2-groep krijgt Level I erbij, 'mag wisselen' krijgt Level II erbij (servicedeskrol en per queue);
    5. ContractRates op alle actieve Time & Materials-contracten gelijk aan de roltarieven.
    toepassen=False: alleen het plan."""
    from . import h_autotask as A, h_tarieven as TF
    from .h_prijzen import TARIEF_VAST
    from .h_sdniveau import _CACHE as SDC, inrichting
    at = A._at()
    G = 'Autotask (tarieven' + (')' if toepassen else ', plan)')
    A._NIV.clear()

    def level2():
        nr = A.niveau_rollen(at)
        if nr.get('l2'):
            return f"bestaat: {nr['l2'].get('name')} ({nr['l2'].get('id')})"
        if not toepassen:
            return 'wordt aangemaakt: Level II Engineer (127,50)'
        l1 = nr.get('l1') or {}
        basis = (at.req('GET', f"Roles/{l1['id']}") or {}).get('item') or {} if l1.get('id') else {}
        body = {'name': 'Level II Engineer', 'hourlyRate': TARIEF_VAST['l2'], 'hourlyFactor': float(basis.get('hourlyFactor') or 1), 'isActive': True,
                'description': 'Level 2 support (EUR 127,50), voor wisselen van Level 1 naar Level 2. Justdata beheer.'[:200]}
        if basis.get('quoteItemDefaultTaxCategoryId') is not None:
            body['quoteItemDefaultTaxCategoryId'] = basis['quoteItemDefaultTaxCategoryId']
        r = at.req('POST', 'Roles', body)
        A._NIV.clear()
        return f"aangemaakt: Level II Engineer ({(r or {}).get('itemId')})"
    _stap(res, G, 'Rol Level II Engineer', level2)

    def keuze():
        if not keuze_namen:
            return 'geen namen opgegeven'
        gevonden = []
        for naam in keuze_namen:
            delen = [x for x in naam.split() if x]
            if not delen:
                continue
            r = at.query('Resources', [{'op': 'eq', 'field': 'isActive', 'value': True}, {'op': 'eq', 'field': 'firstName', 'value': delen[0]}], ['id', 'firstName', 'lastName'], 20)
            r = [x for x in r if all(d.lower() in f"{x.get('firstName')} {x.get('lastName')}".lower() for d in delen)]
            if len(r) != 1:
                raise ApiFout(f'{naam}: {len(r)} medewerkers gevonden')
            gevonden.append(r[0]['id'])
        if toepassen:
            import json
            from .h_backup import GEDEELD
            d = json.loads(GEDEELD.lees_raw('servicedesk-inrichting', 0) or '{}')
            d['l2Keuze'] = sorted(set(d.get('l2Keuze') or []) | set(gevonden))
            GEDEELD.schrijf_raw('servicedesk-inrichting', json.dumps(d))
            SDC.clear()
        return f'mag wisselen naar Level 2: {gevonden}'
    _stap(res, G, 'Wie mag wisselen naar Level 2', keuze)

    def l2groep():
        if not l2_namen:
            return 'geen namen opgegeven'
        ids, rol_ids = [], []
        alle_rollen = None
        for naam in l2_namen:
            delen = [x for x in naam.split() if x]
            r = at.query('Resources', [{'op': 'eq', 'field': 'isActive', 'value': True}, {'op': 'eq', 'field': 'firstName', 'value': delen[0]}], ['id', 'firstName', 'lastName'], 20)
            r = [x for x in r if all(d.lower() in f"{x.get('firstName')} {x.get('lastName')}".lower() for d in delen)]
            if len(r) == 1:
                ids.append(r[0]['id'])
                continue
            if r:
                raise ApiFout(f'{naam}: {len(r)} medewerkers gevonden')
            # geen eigen resource: een collega op een gedeelde resource, herkenbaar aan zijn rol (rolnaam = naam)
            if alle_rollen is None:
                alle_rollen = [x for x in at.query('Roles', [{'op': 'gte', 'field': 'id', 'value': 0}], ['id', 'name', 'isActive'], 500) if x.get('isActive')]
            rr = [x for x in alle_rollen if str(x.get('name') or '').strip().lower() == naam.strip().lower()]
            if len(rr) != 1:
                raise ApiFout(f'{naam}: geen medewerker en {len(rr)} rollen met die naam')
            rol_ids.append(rr[0]['id'])
        TF.EXTRA_L2['res'], TF.EXTRA_L2['rol'] = set(ids), set(rol_ids)
        TF._C.clear()
        if toepassen:
            import json
            from .h_backup import GEDEELD
            d = json.loads(GEDEELD.lees_raw('servicedesk-inrichting', 0) or '{}')
            if not d.get('l2'):
                d['l2'] = inrichting().get('l2') or []
            d['l2'] = sorted(set(d['l2']) | set(ids))
            d['l2Rollen'] = sorted(set(d.get('l2Rollen') or []) | set(rol_ids))
            for k in ('l1', 'l1Leads', 'l2Keuze'):
                d[k] = [x for x in d.get(k) or [] if x not in ids]
            GEDEELD.schrijf_raw('servicedesk-inrichting', json.dumps(d))
            SDC.clear()
            TF._C.clear()
        return f'Level 2-groep: medewerkers {ids}, rollen {rol_ids}'
    _stap(res, G, 'Level 2-groep (standaard Level 2)', l2groep)
    if toepassen:
        _stap(res, G, 'Back-up van alle oude tarieven', lambda: f'{TF.backup(at)} tarief/tarieven bewaard')

    def tarieven():
        regels = TF.rollen_rechtzetten(at, toepassen)
        INFO['tarieven'] = regels
        INFO['rollen-na'] = {x['name']: x['rate'] for x in TF.rol_tarieven(at, True).values()}
        return f'{len(regels)} rol(len) ' + ('gewijzigd' if toepassen else 'te wijzigen')
    _stap(res, G, 'Uurtarief per rol (L2-groep 127,50, overige 75)', tarieven)

    def extra_rollen():
        A._NIV.clear()
        nr = A.niveau_rollen(at)
        inr = inrichting()
        plan = [(rid, (nr.get('l1') or {}).get('id')) for rid in inr.get('l2') or []] + [(rid, (nr.get('l2') or {}).get('id')) for rid in inr.get('l2Keuze') or []]
        if toepassen and keuze_namen and not inr.get('l2Keuze'):
            raise ApiFout('l2Keuze nog leeg na opslaan')
        res_ids = sorted({r for r, _ in plan})
        sd = at.query('ResourceServiceDeskRoles', [{'op': 'in', 'field': 'resourceID', 'value': res_ids}], ['resourceID', 'roleID', 'isActive'], 1000) if res_ids else []
        gedaan = []
        for rid, rol in plan:
            if not rol:
                gedaan.append(f'{rid}: rol ontbreekt (eerst aanmaken)')
                continue
            if any(x.get('resourceID') == rid and x.get('roleID') == rol for x in sd):
                continue
            if toepassen:
                try:
                    at.req('POST', f'Resources/{rid}/ServiceDeskRoles', {'resourceID': rid, 'roleID': rol, 'isActive': True, 'isDefault': False})
                except ApiFout as e:
                    if e.status not in (404, 405):
                        raise
                    at.req('POST', 'ResourceServiceDeskRoles', {'resourceID': rid, 'roleID': rol, 'isActive': True, 'isDefault': False})
            gedaan.append(f'{rid}: servicedeskrol {rol}')
        A._ROLLEN.clear()
        INFO['extra-rollen'] = gedaan
        return f'{len(gedaan)} toevoeging(en)' + ('' if toepassen else ' (plan)')
    _stap(res, G, 'Wisselrollen (Level I bij L2, Level II bij wie mag wisselen)', extra_rollen)

    def contracten():
        regels = TF.alle_contracten_rechtzetten(at, toepassen)
        INFO['contracten'] = regels
        return f'{len(regels)} Time & Materials-contract(en) ' + ('bijgewerkt' if toepassen else 'bij te werken')
    _stap(res, G, 'Contracttarieven op alle Time & Materials-contracten', contracten)

    def gedekt():
        regels = TF.contracten_rechtzetten(at, toepassen)
        INFO['full-service-contract'] = regels[:300]
        return f'{len(regels)} ticket(s)/tijdregel(s) onder het Full Service-contract ' + ('gezet' if toepassen else 'te zetten')
    _stap(res, G, 'Full Service: open tickets en tijd onder het contract', gedekt)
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
            r = A._tijdregel(at, {'id': tid}, ik, 15, f'Zelftest Justdata beheer ({niveau}), wordt direct verwijderd', A._instellingen(), niveau=niveau,
                             controle=False)   # testregel wordt direct verwijderd: geen weekcontrole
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
        from .h_tarieven import weer_factureerbaar
        weer_factureerbaar(at, i)
        return 'niet-factureerbaar en terug gelukt'
    _stap(res, G, 'Facturatie: niet factureren (€ 0) en terug', nul)

    def goedkeuren():
        from .h_tarieven import tijd_goedkeuren
        if not gemaakt:
            raise ApiFout('geen testtijdregel')
        i = gemaakt[0]
        r = tijd_goedkeuren(at, [i], ik)
        if r['errors']:
            raise ApiFout('; '.join(r['errors']))
        e = (at.req('GET', f'TimeEntries/{i}') or {}).get('item') or {}
        if not e.get('billingApprovalDateTime') or e.get('billingApprovalResourceID') != ik['id']:
            raise ApiFout(f"goedkeuring niet zichtbaar: {e.get('billingApprovalDateTime')} / {e.get('billingApprovalResourceID')}")
        r = tijd_goedkeuren(at, [i], ik, intrekken=True)
        if r['errors']:
            raise ApiFout('intrekken: ' + '; '.join(r['errors']))
        e = (at.req('GET', f'TimeEntries/{i}') or {}).get('item') or {}
        if e.get('billingApprovalDateTime'):
            raise ApiFout('intrekken niet zichtbaar')
        return 'goedkeuring (Billing Approval) gezet en ingetrokken'
    _stap(res, G, 'Facturatie: goedkeuren in Autotask en intrekken', goedkeuren)

    def contract():
        import json as _j
        from .h_prijzen import _contract
        from .h_tarieven import contract_tarieven, rol_tarieven
        d = _j.loads(GEDEELD.lees_raw('zelftest', 0) or '{}')
        cid = d.get('contractId')
        if cid and not (at.req('GET', f'Contracts/{int(cid)}') or {}).get('item'):
            cid = None
        if not cid:
            from datetime import timezone
            cid = _contract(at, int(A._instellingen().get('internCompanyID') or 0), 'Zelftest Justdata beheer (Time & Materials, niet gebruiken)', 'tm',
                            datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0), 12, False, 0,
                            'Gebruikt door Justdata beheer om de contracttarieven te controleren. Niet gebruiken voor tickets.')
            d['contractId'] = cid
            GEDEELD.schrijf_raw('zelftest', _j.dumps(d))
        contract_tarieven(at, int(cid), True)
        rest = contract_tarieven(at, int(cid), False)
        if rest:
            raise ApiFout(f'na bijwerken nog {len(rest)} afwijkend: {rest[:3]}')
        return f'contract {cid}: {len(rol_tarieven(at))} roltarieven goed'
    _stap(res, G, 'Contracttarieven op een Time & Materials-contract', contract)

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


def draai(staat, schrijf: bool = False, herstel: str | None = None, keuze: list | None = None, l2: list | None = None) -> dict:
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
                _herstel(res, False, keuze, l2)
            if schrijf:
                if herstel in ('plan', 'ja'):
                    _herstel(res, herstel == 'ja', keuze, l2)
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


def start(staat, schrijf: bool = False, herstel: str | None = None, keuze: list | None = None, l2: list | None = None) -> None:
    threading.Thread(target=lambda: draai(staat, schrijf, herstel, keuze, l2), daemon=True, name='zelftest').start()


def stand() -> dict:
    return lokaal.lees(BESTAND, {}) or {}
