"""Bedrijven beheren (startscherm > Klanten, en het bedrijfsvenster vanuit een ticket): alle gegevens per bedrijf.

- Iedereen met een Justdata-login ziet alles: bedrijfsgegevens, contactpersonen, contracten (met diensten en pakketten), open tickets,
  de Datto RMM-site. Contactpersonen aanmaken/bewerken/(de)activeren mag iedereen (dat hoort bij het servicedeskwerk).
- Alleen de directie (rechten.DIRECTIE) bewerkt het bedrijf zelf en de contracten: gegevens, status, standaardcontract, einddatum,
  aantallen van diensten/pakketten (ContractServiceAdjustments, via h_licenties.contract_aanpassen), oude contracten opruimen
  (status Inactive; Autotask kan contracten niet verwijderen) en de site in Datto RMM aanmaken.
"""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
MELDING = 'Het bedrijf en de contracten bewerken kan alleen de directie; jij kunt ze wel inzien.'
BEDRIJF_VELDEN = ['companyName', 'phone', 'fax', 'webAddress', 'address1', 'address2', 'postalCode', 'city', 'state', 'companyNumber', 'taxID',
                  'additionalAddressInformation']
CONTACT_VELDEN = ['firstName', 'lastName', 'title', 'emailAddress', 'emailAddress2', 'phone', 'extension', 'mobilePhone', 'alternatePhone', 'roomNumber']
CONTRACT_VELDEN = ['contractName', 'description', 'startDate', 'endDate', 'contractNumber', 'purchaseOrderNumber', 'setupFee', 'estimatedRevenue', 'estimatedHours']


def _eis(c: Ctx) -> None:
    if not is_directie(c.staat):
        raise ApiFout(MELDING)


def _lab(at, ent: str, veld: str) -> dict:
    return {str(p['value']): p['label'] for p in at.picklists(ent).get(veld, [])}


def _dag(v) -> str:
    return str(v or '')[:10]


@api('bd.lijst')
def bd_lijst(c: Ctx, b: dict) -> dict:
    """Bedrijven zoeken (naam), standaard de actieve. status: 'actief' (standaard) | 'inactief' | 'alle'; type: companyType-waarde."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    q = str(b.get('q') or '').strip()
    st = b.get('status') or ('alle' if b.get('inactive') else 'actief')
    f = [{'op': 'eq', 'field': 'isActive', 'value': st == 'actief'}] if st in ('actief', 'inactief') else []
    if b.get('type') not in (None, ''):
        f.append({'op': 'eq', 'field': 'companyType', 'value': int(b['type'])})
    if q:
        f.append({'op': 'contains', 'field': 'companyName', 'value': q})
    if not f:
        f = [{'op': 'gte', 'field': 'id', 'value': 0}]
    r = at.query('Companies', f, ['id', 'companyName', 'companyType', 'phone', 'city', 'isActive', 'webAddress', 'lastActivityDate', 'createDate'], 3000 if not q else 300)
    typ = _lab(at, 'Companies', 'companyType')
    r.sort(key=lambda x: str(x.get('companyName') or '').lower())
    return {'companies': [{'id': x['id'], 'name': x.get('companyName') or '', 'type': typ.get(str(x.get('companyType')), ''), 'typeId': x.get('companyType'),
                           'phone': x.get('phone') or '', 'city': x.get('city') or '', 'active': bool(x.get('isActive', True)), 'web': x.get('webAddress') or '',
                           'last': _dag(x.get('lastActivityDate')), 'created': _dag(x.get('createDate'))} for x in r],
            'types': [{'value': p['value'], 'label': p['label']} for p in at.picklists('Companies').get('companyType', [])],
            'canEdit': is_directie(c.staat)}


@api('bd.bulk')
def bd_bulk(c: Ctx, b: dict) -> dict:
    """{ids, actie, typeId?, datto?, force?}: meerdere bedrijven tegelijk (alleen de directie).
    actie 'inactief' (alleen het bedrijf), 'actief' (weer actief), 'type' (bedrijfstype, bijv. Former Customer), 'opruimen'
    (contracten, contactpersonen en bedrijf op inactief, zoals bd.verwijderen; met open tickets overgeslagen tenzij force),
    'site' (site in Datto RMM aanmaken als die er nog niet is)."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis(c)
    at = A._at()
    ids = [int(x) for x in (b.get('ids') or [])][:500]
    actie = b.get('actie')
    if not ids:
        raise ApiFout('Kies minstens één bedrijf.')
    if actie == 'type' and b.get('typeId') in (None, ''):
        raise ApiFout('Kies het nieuwe bedrijfstype.')
    namen = {x['id']: x.get('companyName') or str(x['id']) for x in at.query('Companies', [{'op': 'in', 'field': 'id', 'value': ids}], ['id', 'companyName'], len(ids) + 10)}

    def een(i: int) -> dict:
        naam = namen.get(i, str(i))
        try:
            if actie in ('inactief', 'actief'):
                at.req('PATCH', 'Companies', {'id': i, 'isActive': actie == 'actief'})
                return {'id': i, 'name': naam, 'ok': True}
            if actie == 'type':
                at.req('PATCH', 'Companies', {'id': i, 'companyType': int(b['typeId'])})
                return {'id': i, 'name': naam, 'ok': True}
            if actie == 'opruimen':
                r = bd_verwijderen(c, {'id': i, 'datto': bool(b.get('datto')), 'force': bool(b.get('force'))})
                return {'id': i, 'name': naam, 'ok': True, 'text': ', '.join(r['done']), 'warn': '; '.join(r['errors'])}
            if actie == 'site':
                from .h_rmm import rmm_site_nieuw
                r = rmm_site_nieuw(c, {'name': naam, 'notes': 'Aangemaakt vanuit Justdata beheer (Bedrijven, bulk)'})
                return {'id': i, 'name': naam, 'ok': True, 'text': 'bestond al' if r.get('exists') else 'site aangemaakt'}
            raise ApiFout('Onbekende actie.')
        except ApiFout as e:
            return {'id': i, 'name': naam, 'ok': False, 'error': str(e)[:200]}
    with ThreadPoolExecutor(max_workers=4) as ex:
        res = list(ex.map(een, ids))
    ok = sum(1 for r in res if r['ok'])
    wat = {'inactief': 'op inactief gezet', 'actief': 'weer actief gemaakt', 'type': 'van type gewijzigd', 'opruimen': 'opgeruimd', 'site': 'site in Datto RMM'}.get(actie, actie)
    c.L(f"Bedrijven {wat}: {ok} van {len(res)}" + (f" (niet gelukt: {', '.join(r['name'] for r in res if not r['ok'])})" if ok < len(res) else '') + '.')
    return {'results': res, 'ok': ok, 'failed': len(res) - ok}


def _site(company_id: int, naam: str) -> dict | None:
    try:
        from . import h_rmm as R
        if R._sleutels() is None:
            return None
        for s in R._sites().values():
            cid = s.get('autotaskCompanyId', s.get('psaCompanyId'))
            if (cid not in (None, '') and int(cid) == int(company_id)) or str(s.get('name') or '').strip().lower() == naam.strip().lower():
                return {'uid': s.get('uid'), 'name': s.get('name'), 'url': s.get('portalUrl') or '', 'devices': (s.get('devicesStatus') or {}).get('numberOfDevices')}
    except Exception as e:  # noqa: BLE001
        log.info('Datto-site bij bedrijf: %s', e)
        return {'error': str(e)[:150]}
    return {}


@api('bd.detail')
def bd_detail(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    from .h_servicedesk import _tickets
    _zet_auth(c)
    at = A._at()
    cid = int(b['id'])
    with ThreadPoolExecutor(max_workers=5) as ex:
        fb = ex.submit(lambda: at.req('GET', f'Companies/{cid}').get('item') or {})
        fc = ex.submit(at.query, 'Contacts', [{'op': 'eq', 'field': 'companyID', 'value': cid}], None, 500)
        fk = ex.submit(at.query, 'Contracts', [{'op': 'eq', 'field': 'companyID', 'value': cid}], None, 300)
        ft = ex.submit(lambda: _tickets(at, [{'op': 'eq', 'field': 'companyID', 'value': cid}], 200))
        bd = fb.result()
        if not bd:
            raise ApiFout('Bedrijf niet gevonden.')
        fs = ex.submit(_site, cid, bd.get('companyName') or '')
        contacten, contracten = fc.result(), fk.result()
        try:
            tickets = ft.result()
        except ApiFout as e:
            log.info('Tickets bij bedrijf: %s', e)
            tickets = []
        site = fs.result()
    typ, ctyp, cst = _lab(at, 'Companies', 'companyType'), _lab(at, 'Contracts', 'contractType'), _lab(at, 'Contracts', 'status')
    vandaag = date.today().isoformat()
    k = []
    for x in contracten:
        st = cst.get(str(x.get('status')), '')
        eind = _dag(x.get('endDate'))
        actief = bool(re.fullmatch(r'\s*(active|actief)\s*', st, re.I)) or str(x.get('status')) == '1'
        k.append({'id': x['id'], 'name': x.get('contractName') or '', 'type': ctyp.get(str(x.get('contractType')), ''), 'status': st, 'active': actief,
                  'start': _dag(x.get('startDate')), 'end': eind, 'default': bool(x.get('isDefaultContract')),
                  'old': bool(actief and eind and eind < vandaag), 'number': x.get('contractNumber') or ''})
    k.sort(key=lambda x: (not x['active'], not x['default'], x['end'] or '9999'), reverse=False)
    return {'company': {'id': cid, 'active': bool(bd.get('isActive', True)), 'type': typ.get(str(bd.get('companyType')), ''), 'typeId': bd.get('companyType'), 'parentId': bd.get('parentCompanyID'),
                        **{v: bd.get(v) or '' for v in BEDRIJF_VELDEN}},
            'contacts': sorted([{'id': x['id'], 'name': f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip(), 'active': bool(int(x.get('isActive') or 0)),
                                 'primary': bool(x.get('primaryContact')), **{v: x.get(v) or '' for v in CONTACT_VELDEN}} for x in contacten],
                               key=lambda x: (not x['active'], not x['primary'], x['name'].lower())),
            'contracts': k, 'tickets': tickets[:100], 'site': site, 'types': [{'value': p['value'], 'label': p['label']} for p in at.picklists('Companies').get('companyType', [])],
            'canEdit': is_directie(c.staat)}


@api('bd.opslaan')
def bd_opslaan(c: Ctx, b: dict) -> dict:
    """{id, fields: {...}, active?}: bedrijfsgegevens (alleen de directie)."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis(c)
    at = A._at()
    cid = int(b['id'])
    oud = at.req('GET', f'Companies/{cid}').get('item') or {}
    body = {k: str(v).strip() for k, v in (b.get('fields') or {}).items() if k in BEDRIJF_VELDEN and str(v or '').strip() != str(oud.get(k) or '').strip()}
    if 'companyName' in body and len(body['companyName']) < 2:
        raise ApiFout('De bedrijfsnaam mag niet leeg zijn.')
    if b.get('typeId') not in (None, '') and str(b['typeId']) != str(oud.get('companyType')):
        body['companyType'] = int(b['typeId'])
    if 'active' in b and bool(b['active']) != bool(oud.get('isActive', True)):
        body['isActive'] = bool(b['active'])
    if not body:
        return {'changed': False}
    at.req('PATCH', 'Companies', {'id': cid, **body})
    c.L(f"Bedrijf {oud.get('companyName')}: bijgewerkt ({', '.join(body)}).")
    return {'changed': True}


@api('bd.contact.opslaan')
def bd_contact_opslaan(c: Ctx, b: dict) -> dict:
    """{companyId, id?, fields, active?}: contactpersoon wijzigen of aanmaken (iedereen)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    cid = int(b['companyId'])
    velden = {k: str(v).strip() for k, v in (b.get('fields') or {}).items() if k in CONTACT_VELDEN}
    if b.get('id'):
        oud = at.req('GET', f"Contacts/{int(b['id'])}").get('item') or {}
        body = {k: v for k, v in velden.items() if v != str(oud.get(k) or '').strip()}
        if 'active' in b and bool(b['active']) != bool(int(oud.get('isActive') or 0)):
            body['isActive'] = 1 if b['active'] else 0
        if not body:
            return {'changed': False}
        if body.get('firstName') == '' or body.get('lastName') == '':
            raise ApiFout('Voor- en achternaam mogen niet leeg zijn.')
        try:
            at.req('PATCH', f'Companies/{cid}/Contacts', {'id': int(b['id']), **body})
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            at.req('PATCH', 'Contacts', {'id': int(b['id']), **body})
        c.L(f"Contactpersoon {oud.get('firstName', '')} {oud.get('lastName', '')} bijgewerkt.")
        return {'changed': True, 'id': int(b['id'])}
    if not velden.get('firstName') or not velden.get('lastName'):
        raise ApiFout('Vul voor- en achternaam in.')
    body = {**{k: v for k, v in velden.items() if v}, 'companyID': cid, 'isActive': 1}
    try:
        r = at.req('POST', f'Companies/{cid}/Contacts', body)
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        r = at.req('POST', 'Contacts', body)
    c.L(f"Contactpersoon {velden['firstName']} {velden['lastName']} aangemaakt.")
    return {'changed': True, 'id': r.get('itemId') if isinstance(r, dict) else None}


@api('bd.contract')
def bd_contract(c: Ctx, b: dict) -> dict:
    """Contract met diensten en pakketten (en de aantallen per eenheid)."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    kid = int(b['id'])
    with ThreadPoolExecutor(max_workers=3) as ex:
        fk = ex.submit(lambda: at.req('GET', f'Contracts/{kid}').get('item') or {})
        fs = ex.submit(at.query, 'ContractServices', [{'op': 'eq', 'field': 'contractID', 'value': kid}], None, 500)
        fb = ex.submit(at.query, 'ContractServiceBundles', [{'op': 'eq', 'field': 'contractID', 'value': kid}], None, 500)
        k, ds, ps = fk.result(), fs.result(), fb.result()
    if not k:
        raise ApiFout('Contract niet gevonden.')
    from .h_management import _in
    with ThreadPoolExecutor(max_workers=3) as ex:
        fn = ex.submit(_in, at, 'Services', {x.get('serviceID') for x in ds} - {None}, ['id', 'name', 'unitPrice'])
        fp = ex.submit(_in, at, 'ServiceBundles', {x.get('serviceBundleID') for x in ps} - {None}, ['id', 'name', 'unitPrice'])
        fu = ex.submit(_eenheden, at, kid)
        namen = {x['id']: x for x in fn.result()}
        pnamen = {x['id']: x for x in fp.result()}
        eenheden = fu.result()
    ctyp, cst = _lab(at, 'Contracts', 'contractType'), _lab(at, 'Contracts', 'status')
    return {'contract': {'id': kid, 'companyId': k.get('companyID'), 'type': ctyp.get(str(k.get('contractType')), ''), 'statusId': k.get('status'),
                         'status': cst.get(str(k.get('status')), ''), 'default': bool(k.get('isDefaultContract')), **{v: k.get(v) if v in ('setupFee', 'estimatedRevenue', 'estimatedHours') else _dag(k.get(v)) if v.endswith('Date') else (k.get(v) or '') for v in CONTRACT_VELDEN}},
            'services': [{'id': x['id'], 'itemId': x.get('serviceID'), 'kind': 'service', 'name': (namen.get(x.get('serviceID')) or {}).get('name') or f"Dienst {x.get('serviceID')}",
                          'price': x.get('adjustedPrice') if x.get('adjustedPrice') is not None else x.get('unitPrice'), 'units': eenheden.get(('s', x.get('serviceID'))),
                          'text': x.get('invoiceDescription') or ''} for x in ds]
            + [{'id': x['id'], 'itemId': x.get('serviceBundleID'), 'kind': 'bundle', 'name': (pnamen.get(x.get('serviceBundleID')) or {}).get('name') or f"Pakket {x.get('serviceBundleID')}",
                'price': x.get('adjustedPrice') if x.get('adjustedPrice') is not None else x.get('unitPrice'), 'units': eenheden.get(('b', x.get('serviceBundleID'))),
                'text': x.get('invoiceDescription') or ''} for x in ps],
            'statuses': [{'value': p['value'], 'label': p['label']} for p in at.picklists('Contracts').get('status', [])],
            'canEdit': is_directie(c.staat)}


def _eenheden(at, kid: int) -> dict:
    """Huidig aantal eenheden per dienst/pakket (ContractServiceUnits / ContractServiceBundleUnits van vandaag). Lukt dat niet: leeg."""
    uit, vandaag = {}, date.today().isoformat()
    for ent, veld, s in (('ContractServiceUnits', 'serviceID', 's'), ('ContractServiceBundleUnits', 'serviceBundleID', 'b')):
        try:
            for u in at.query(ent, [{'op': 'eq', 'field': 'contractID', 'value': kid}], None, 2000):
                if _dag(u.get('startDate')) <= vandaag <= (_dag(u.get('endDate')) or '9999'):
                    sleutel = (s, u.get(veld))
                    uit[sleutel] = (uit.get(sleutel) or 0) + int(u.get('units') or 0)
        except ApiFout as e:
            log.info('%s: %s', ent, str(e)[:120])
    return uit


@api('bd.contract.opslaan')
def bd_contract_opslaan(c: Ctx, b: dict) -> dict:
    """{id, fields, status?, default?}: contract wijzigen (alleen de directie)."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis(c)
    at = A._at()
    kid = int(b['id'])
    oud = at.req('GET', f'Contracts/{kid}').get('item') or {}
    body = {}
    for k, v in (b.get('fields') or {}).items():
        if k not in CONTRACT_VELDEN:
            continue
        if k in ('setupFee', 'estimatedRevenue', 'estimatedHours'):
            v = float(v or 0)
            if float(oud.get(k) or 0) != v:
                body[k] = v
        elif k.endswith('Date'):
            if v and _dag(oud.get(k)) != str(v)[:10]:
                body[k] = f'{str(v)[:10]}T00:00:00Z'
        elif str(v or '').strip() != str(oud.get(k) or '').strip():
            body[k] = str(v or '').strip()
    if b.get('status') not in (None, '') and str(b['status']) != str(oud.get('status')):
        body['status'] = int(b['status'])
    if 'default' in b and bool(b['default']) != bool(oud.get('isDefaultContract')):
        body['isDefaultContract'] = bool(b['default'])
    if not body:
        return {'changed': False}
    at.req('PATCH', 'Contracts', {'id': kid, **body})
    c.L(f"Contract {oud.get('contractName')}: bijgewerkt ({', '.join(body)}).")
    return {'changed': True}


@api('bd.contract.aantal')
def bd_contract_aantal(c: Ctx, b: dict) -> dict:
    """{contractId, kind: service|bundle, itemId, delta}: aantal eenheden plussen/minnen vanaf vandaag (alleen de directie)."""
    from . import h_autotask as A
    from .h_licenties import contract_aanpassen
    _zet_auth(c)
    _eis(c)
    delta = int(b.get('delta') or 0)
    if not delta:
        raise ApiFout('Vul in hoeveel erbij of eraf.')
    wat = contract_aanpassen(A._at(), int(b['contractId']), 'bundle' if b.get('kind') == 'bundle' else 'service', int(b['itemId']), delta)
    c.L(f"Contract {b['contractId']}: {delta:+d} eenheden ({wat}).")
    return {'result': wat}


@api('bd.contracten.opruimen')
def bd_contracten_opruimen(c: Ctx, b: dict) -> dict:
    """{ids}: oude contracten op Inactive zetten (Autotask kan contracten niet verwijderen). Alleen de directie."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis(c)
    at = A._at()
    inactief = next((p['value'] for p in at.picklists('Contracts').get('status', []) if re.fullmatch(r'\s*(inactive|inactief)\s*', str(p.get('label') or ''), re.I)), 0)
    res = []
    for i in [int(x) for x in b.get('ids') or []]:
        try:
            at.req('PATCH', 'Contracts', {'id': i, 'status': inactief, 'isDefaultContract': False})
            res.append({'id': i, 'ok': True})
        except ApiFout as e:
            res.append({'id': i, 'ok': False, 'error': str(e)[:200]})
    ok = sum(1 for r in res if r['ok'])
    c.L(f'{ok} oud(e) contract(en) op inactief gezet.')
    return {'results': res, 'ok': ok, 'failed': len(res) - ok}


@api('bd.verwijderen')
def bd_verwijderen(c: Ctx, b: dict) -> dict:
    """{id, datto: bool}: bedrijf opruimen (alleen de directie). Autotask kan bedrijven niet verwijderen via de API: contracten en
    contactpersonen op inactief, het bedrijf op inactief (verdwijnt uit lijsten en zoeken). Met datto: ook de site in Datto RMM weg
    (de Datto-API kan geen sites verwijderen: de site wordt gemarkeerd als 'VERWIJDEREN - naam' en de portal opent)."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis(c)
    at = A._at()
    cid = int(b['id'])
    bd = at.req('GET', f'Companies/{cid}').get('item') or {}
    if not bd:
        raise ApiFout('Bedrijf niet gevonden.')
    naam = bd.get('companyName') or str(cid)
    gedaan, fouten = [], []
    open_t = []
    try:
        from .h_servicedesk import _tickets
        open_t = _tickets(at, [{'op': 'eq', 'field': 'companyID', 'value': cid}], 50)
    except ApiFout:
        pass
    if open_t and not b.get('force'):
        raise ApiFout(f'{naam} heeft nog {len(open_t)} open ticket(s). Rond die eerst af (of bevestig dat het toch moet).')
    inactief = next((p['value'] for p in at.picklists('Contracts').get('status', []) if re.fullmatch(r'\s*(inactive|inactief)\s*', str(p.get('label') or ''), re.I)), 0)
    k = at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': cid}], ['id', 'status'], 300)
    n_k = 0
    for x in k:
        if str(x.get('status')) != str(inactief):
            try:
                at.req('PATCH', 'Contracts', {'id': x['id'], 'status': inactief, 'isDefaultContract': False})
                n_k += 1
            except ApiFout as e:
                fouten.append(f"contract {x['id']}: {str(e)[:120]}")
    if n_k:
        gedaan.append(f'{n_k} contract(en) op inactief')
    n_c = 0
    for x in at.query('Contacts', [{'op': 'eq', 'field': 'companyID', 'value': cid}, {'op': 'eq', 'field': 'isActive', 'value': 1}], ['id'], 500):
        try:
            try:
                at.req('PATCH', f'Companies/{cid}/Contacts', {'id': x['id'], 'isActive': 0})
            except ApiFout as e:
                if e.status not in (404, 405):
                    raise
                at.req('PATCH', 'Contacts', {'id': x['id'], 'isActive': 0})
            n_c += 1
        except ApiFout as e:
            fouten.append(f"contactpersoon {x['id']}: {str(e)[:120]}")
    if n_c:
        gedaan.append(f'{n_c} contactperso(o)n(en) op inactief')
    try:
        at.req('PATCH', 'Companies', {'id': cid, 'isActive': False})
        gedaan.append('bedrijf op inactief')
    except ApiFout as e:
        fouten.append(f'bedrijf: {str(e)[:160]}')
    site = None
    if b.get('datto'):
        site = _site(cid, naam) or {}
        if site.get('uid'):
            from . import h_rmm as R
            # De Datto RMM API kan geen sites verwijderen: markeren (naam begint met VERWIJDEREN) en de portal openen
            try:
                if not str(site.get('name') or '').startswith('VERWIJDEREN'):
                    R._req('POST', f"/api/v2/site/{site['uid']}", json={'name': f"VERWIJDEREN - {site['name']}"[:100],
                                                                         'description': 'Opgeruimd in Justdata beheer: verwijder deze site in de Datto-portal.'})
                R._APP_CACHE.pop('sites', None)
                gedaan.append(f"site {site['name']} gemarkeerd als 'VERWIJDEREN' in Datto RMM (verwijderen kan alleen in de portal)")
                fouten.append('Verwijder de site nu in de Datto-portal (die opent vanzelf)' + (f" ({site.get('devices')} apparaten erin)" if site.get('devices') else '') + '.')
            except Exception as e:  # noqa: BLE001
                fouten.append(f"Datto RMM: site niet gemarkeerd ({str(e)[:140]}). Verwijder hem in de Datto-portal.")
        else:
            gedaan.append('geen site in Datto RMM gevonden')
    c.L(f"Bedrijf {naam} opgeruimd: {', '.join(gedaan)}" + (f"; niet gelukt: {'; '.join(fouten)}" if fouten else '') + '.')
    return {'done': gedaan, 'errors': fouten, 'siteUrl': (site or {}).get('url') or ''}


@api('bd.contact.zoek')
def bd_contact_zoek(c: Ctx, b: dict) -> dict:
    """{email, tid?}: Autotask-contactpersoon(en) bij een e-mailadres (Microsoft 365-gebruiker) met hun bedrijf en open tickets;
    plus het Autotask-bedrijf dat aan de tenant gekoppeld is (om de contactpersoon aan te maken als hij nog niet bestaat)."""
    from . import h_autotask as A
    from .h_servicedesk import _tickets
    from .h_management import _in
    _zet_auth(c)
    at = A._at()
    mail = str(b.get('email') or '').strip().lower()
    if not mail:
        raise ApiFout('Geen e-mailadres.')
    gevonden = at.query('Contacts', [{'op': 'eq', 'field': 'emailAddress', 'value': mail}], ['id', 'firstName', 'lastName', 'companyID', 'isActive', 'mobilePhone', 'phone', 'title'], 10)
    bd = {x['id']: x.get('companyName') or '' for x in _in(at, 'Companies', {x.get('companyID') for x in gevonden} - {None}, ['id', 'companyName'])}
    uit = []
    for x in gevonden:
        try:
            tk = _tickets(at, [{'op': 'eq', 'field': 'contactID', 'value': x['id']}], 30)
        except ApiFout:
            tk = []
        uit.append({'id': x['id'], 'name': f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip(), 'active': bool(int(x.get('isActive') or 0)),
                    'companyId': x.get('companyID'), 'company': bd.get(x.get('companyID'), ''), 'mobile': x.get('mobilePhone') or '', 'phone': x.get('phone') or '',
                    'title': x.get('title') or '', 'tickets': [{k: t.get(k) for k in ('id', 'number', 'title', 'status', 'overdue', 'created')} for t in tk]})
    kl = A._klanten().get(str(b.get('tid') or '')) if b.get('tid') else None
    return {'contacts': uit, 'company': {'id': kl['companyId'], 'name': kl.get('name') or ''} if kl and kl.get('companyId') is not None else None}
