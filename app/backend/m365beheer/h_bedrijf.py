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
from .clients import Draden as ThreadPoolExecutor
from datetime import date

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import is_directie, is_sales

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


def _bedrag(v, wat: str) -> float:
    """Getal uit het scherm (ook '12,50'); iets anders geeft een duidelijke melding."""
    try:
        return float(str(v if v not in (None, '') else 0).strip().replace(',', '.'))
    except ValueError:
        raise ApiFout(f'{wat}: vul een getal in, bijv. 12,50.') from None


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
    docs = None
    if is_sales(c.staat):   # contractdocumenten op orde per bedrijf (alleen sales en directie zien contractdocumenten)
        try:
            from .h_contractdocs import op_orde
            docs = op_orde()
        except Exception as e:  # noqa: BLE001
            log.info('Contractdocumenten in de bedrijvenlijst: %s', e)
    return {'companies': [{'id': x['id'], 'name': x.get('companyName') or '', 'type': typ.get(str(x.get('companyType')), ''), 'typeId': x.get('companyType'),
                           'phone': x.get('phone') or '', 'city': x.get('city') or '', 'active': bool(x.get('isActive', True)), 'web': x.get('webAddress') or '',
                           'last': _dag(x.get('lastActivityDate')), 'created': _dag(x.get('createDate')),
                           **({'docs': docs.get(x['id']) or {'state': 'nee', 'text': 'Geen contractdocumenten (NDA, verwerkersovereenkomst, SLA)'}} if docs is not None else {})} for x in r],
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
                r = rmm_site_nieuw(c, {'name': naam, 'notes': ''})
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
        ft = ex.submit(lambda: [x for x in _tickets(at, [{'op': 'eq', 'field': 'companyID', 'value': cid}], 200) if not x.get('delivery')])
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
            'canEdit': is_directie(c.staat), 'canSales': is_sales(c.staat), 'docs': _docs_stand(c, cid)}


def _docs_stand(c: Ctx, cid: int) -> dict | None:
    """v2.120.1: contractdocumenten (NDA, verwerkersovereenkomst, SLA, offerte) van dit bedrijf in het kort, voor sales en directie."""
    if not is_sales(c.staat):
        return None
    try:
        from .h_contractdocs import op_orde
        return op_orde([cid]).get(int(cid)) or {'state': 'nee', 'text': 'Nog geen contractdocumenten', 'signed': 0, 'waiting': 0}
    except Exception as e:  # noqa: BLE001 - alleen een samenvatting; het tabblad haalt de rest zelf op
        log.info('Contractdocumenten bij bedrijf %s: %s', cid, e)
        return None


_TK_VELDEN = ['id', 'ticketNumber', 'title', 'status', 'priority', 'createDate', 'completedDate', 'lastActivityDate', 'dueDateTime',
              'assignedResourceID', 'contactID', 'ticketType', 'queueID']
STAPPEN = [90, 365, 3 * 365, 0]   # stapsgewijs laden: 3 maanden, 1 jaar, 3 jaar, alles (0)


@api('bd.tickets')
def bd_tickets(c: Ctx, b: dict) -> dict:
    """{id, status: 'open' | 'klaar' | 'alle', dagen?, q?}: alle tickets van een bedrijf (ook afgerond en gesloten) met geboekte tijd
    (totaal en eigen uren). Open tickets altijd allemaal; afgeronde/alle stapsgewijs op aanmaakdatum (dagen 90, 365, 1095, 0 = alles,
    max. 500 per keer). Zoeken op ticketnummer (T2026...) of woord in de titel doorzoekt de hele periode."""
    from datetime import datetime, timedelta, timezone
    from . import h_autotask as A
    from .h_management import _in
    _zet_auth(c)
    at = A._at()
    cid = int(b['id'])
    status = b.get('status') or 'open'
    q = str(b.get('q') or '').strip()
    dagen = int(b.get('dagen') if b.get('dagen') is not None else 90)
    inst = A._instellingen()
    klaar = A._klaar(at, 'Tickets') | ({inst['statusKlaar']} if inst.get('statusKlaar') else set())
    pl = at.picklists('Tickets')
    klaar |= {p['value'] for p in pl.get('status', []) if re.search(r'invoic|factur|billing|bill\b|closed|gesloten|cancel|geannuleerd', str(p.get('label') or ''), re.I)}
    f = [{'op': 'eq', 'field': 'companyID', 'value': cid}]
    if status == 'open':
        f += [{'op': 'noteq', 'field': 'status', 'value': w} for w in klaar]
    elif status == 'klaar':
        f.append({'op': 'in', 'field': 'status', 'value': sorted(klaar, key=str)})
    if q:
        if re.fullmatch(r'T\d{8}\.\d+', q, re.I):
            f.append({'op': 'eq', 'field': 'ticketNumber', 'value': q.upper()})
        else:
            f.append({'op': 'contains', 'field': 'title', 'value': q})
    begrensd = status != 'open' and not q and dagen > 0
    if begrensd:
        vanaf = (datetime.now(timezone.utc) - timedelta(days=dagen)).strftime('%Y-%m-%dT00:00:00Z')
        f.append({'op': 'gte', 'field': 'createDate', 'value': vanaf})
    r = at.query('Tickets', f, _TK_VELDEN, 500, 500)
    ids = [t['id'] for t in r]
    # geboekte tijd per ticket (alle tijdregels, in blokken van 200)
    tijd: dict = {}
    eigen: dict = {}
    try:
        ik = A._ik(at)['id']
    except ApiFout:
        ik = None
    blokken = [ids[i:i + 200] for i in range(0, len(ids), 200)]
    haal = lambda bl: at.query('TimeEntries', [{'op': 'in', 'field': 'ticketID', 'value': bl}], ['id', 'ticketID', 'resourceID', 'hoursWorked'], 500, 5000)  # noqa: E731
    with ThreadPoolExecutor(max_workers=2) as ex:
        regels = [x for deel in ex.map(haal, blokken) for x in deel] if blokken else []
        fm = ex.submit(_in, at, 'Resources', {t.get('assignedResourceID') for t in r} | {x.get('resourceID') for x in regels}, ['id', 'firstName', 'lastName'])
        fc = ex.submit(_in, at, 'Contacts', {t.get('contactID') for t in r}, ['id', 'firstName', 'lastName'])
        mensen = {m['id']: f"{m.get('firstName') or ''} {m.get('lastName') or ''}".strip() for m in fm.result()}
        contacten = {m['id']: f"{m.get('firstName') or ''} {m.get('lastName') or ''}".strip() for m in fc.result()}
    wie: dict = {}
    for x in regels:
        u = float(x.get('hoursWorked') or 0)
        tijd[x['ticketID']] = tijd.get(x['ticketID'], 0) + u
        wie.setdefault(x['ticketID'], set()).add(mensen.get(x.get('resourceID'), ''))
        if ik is not None and x.get('resourceID') == ik:
            eigen[x['ticketID']] = eigen.get(x['ticketID'], 0) + u
    lab = lambda veld: {str(p['value']): p['label'] for p in pl.get(veld, [])}  # noqa: E731
    st, pr, ts, qu = lab('status'), lab('priority'), lab('ticketType'), lab('queueID')
    klaar_s = {str(w) for w in klaar}
    uit = []
    for t in r:
        uit.append({'id': t['id'], 'number': t.get('ticketNumber') or '', 'title': t.get('title') or '', 'status': st.get(str(t.get('status')), ''),
                    'done': str(t.get('status')) in klaar_s, 'priority': pr.get(str(t.get('priority')), ''), 'type': ts.get(str(t.get('ticketType')), ''),
                    'queue': qu.get(str(t.get('queueID')), ''), 'created': str(t.get('createDate') or ''), 'completed': str(t.get('completedDate') or ''),
                    'last': str(t.get('lastActivityDate') or ''), 'due': str(t.get('dueDateTime') or ''),
                    'assigned': mensen.get(t.get('assignedResourceID'), ''), 'assignedId': t.get('assignedResourceID'),
                    'contact': contacten.get(t.get('contactID'), ''), 'hours': round(tijd.get(t['id'], 0), 2), 'mine': round(eigen.get(t['id'], 0), 2),
                    'workers': sorted(w for w in wie.get(t['id'], set()) if w)})
    uit.sort(key=lambda x: x['created'], reverse=True)
    i = STAPPEN.index(dagen) if dagen in STAPPEN else 0
    return {'tickets': uit, 'dagen': dagen, 'volgende': STAPPEN[i + 1] if begrensd and i + 1 < len(STAPPEN) else None,
            'vol': len(r) >= 500, 'me': ik is not None, 'totalHours': round(sum(tijd.values()), 2), 'myHours': round(sum(eigen.values()), 2)}


@api('bd.opslaan')
def bd_opslaan(c: Ctx, b: dict) -> dict:
    """{id, fields: {...}, active?}: bedrijfsgegevens (alleen de directie)."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis(c)
    at = A._at()
    cid = int(b['id'])
    oud = at.req('GET', f'Companies/{cid}').get('item') or {}
    if not oud:
        raise ApiFout('Bedrijf niet gevonden in Autotask.')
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


@api('bd.contact.lees')
def bd_contact_lees(c: Ctx, b: dict) -> dict:
    """{id}: alle gegevens van één contactpersoon (om te bewerken vanuit een ticket)."""
    from . import h_autotask as A
    _zet_auth(c)
    x = A._at().req('GET', f"Contacts/{int(b['id'])}").get('item') or {}
    if not x:
        raise ApiFout('Contactpersoon niet gevonden in Autotask.')
    return {'id': x['id'], 'companyId': x.get('companyID'), 'name': f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip(),
            'active': bool(int(x.get('isActive') or 0)), 'primary': bool(x.get('primaryContact')), **{v: x.get(v) or '' for v in CONTACT_VELDEN}}


@api('bd.contact.opslaan')
def bd_contact_opslaan(c: Ctx, b: dict) -> dict:
    """{companyId, id?, fields, active?, primary?}: contactpersoon wijzigen of aanmaken (iedereen).
    primary=True maakt hem de primaire contactpersoon van het bedrijf (de vorige primaire wordt gewone contactpersoon).
    Daarna wordt het automatische document 'Contactpersonen' in IT Glue direct bijgewerkt."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    cid = int(b['companyId'])
    velden = {k: str(v).strip() for k, v in (b.get('fields') or {}).items() if k in CONTACT_VELDEN}
    primair = b.get('primary')

    def patch(contact_id: int, body: dict) -> None:
        try:
            at.req('PATCH', f'Companies/{cid}/Contacts', {'id': contact_id, **body})
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            at.req('PATCH', 'Contacts', {'id': contact_id, **body})

    def vorige_primair_weg(nieuw_id: int) -> None:   # Autotask kent één primaire contactpersoon per bedrijf
        try:
            for x in at.query('Contacts', [{'op': 'eq', 'field': 'companyID', 'value': cid}, {'op': 'eq', 'field': 'primaryContact', 'value': True}],
                              ['id', 'primaryContact'], 20):
                if int(x['id']) != int(nieuw_id):
                    patch(int(x['id']), {'primaryContact': False})
        except Exception as e:  # noqa: BLE001
            log.info('Vorige primaire contactpersoon bij %s: %s', cid, e)

    if b.get('id'):
        oud = at.req('GET', f"Contacts/{int(b['id'])}").get('item') or {}
        if not oud:
            raise ApiFout('Contactpersoon niet gevonden in Autotask.')
        body = {k: v for k, v in velden.items() if v != str(oud.get(k) or '').strip()}
        if 'active' in b and bool(b['active']) != bool(int(oud.get('isActive') or 0)):
            body['isActive'] = 1 if b['active'] else 0
        if primair is not None and bool(primair) != bool(oud.get('primaryContact')):
            body['primaryContact'] = bool(primair)
        if not body:
            return {'changed': False}
        if body.get('firstName') == '' or body.get('lastName') == '':
            raise ApiFout('Voor- en achternaam mogen niet leeg zijn.')
        if body.get('primaryContact') and not int(body.get('isActive', oud.get('isActive')) or 0):
            raise ApiFout('Een inactieve contactpersoon kan geen primaire contactpersoon zijn.')
        patch(int(b['id']), body)
        A.lijst_wissen(cid, ('c',))   # keuzelijst contactpersonen (ticket, nieuw ticket) direct met de nieuwe naam
        if body.get('primaryContact'):
            vorige_primair_weg(int(b['id']))
        naam = f"{oud.get('firstName', '')} {oud.get('lastName', '')}".strip()
        c.L(f"Contactpersoon {naam} bijgewerkt" + (' (nu primaire contactpersoon)' if body.get('primaryContact') else '') + '.')
        _doc_bijwerken(c, at, cid)
        return {'changed': True, 'id': int(b['id'])}
    if not velden.get('firstName') or not velden.get('lastName'):
        raise ApiFout('Vul voor- en achternaam in.')
    body = {**{k: v for k, v in velden.items() if v}, 'companyID': cid, 'isActive': 1}
    if primair:
        body['primaryContact'] = True
    try:
        r = at.req('POST', f'Companies/{cid}/Contacts', body)
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        r = at.req('POST', 'Contacts', body)
    nid = r.get('itemId') if isinstance(r, dict) else None
    A.lijst_wissen(cid, ('c',))
    if primair and nid:
        vorige_primair_weg(int(nid))
    c.L(f"Contactpersoon {velden['firstName']} {velden['lastName']} aangemaakt" + (' als primaire contactpersoon' if primair else '') + '.')
    _doc_bijwerken(c, at, cid)
    return {'changed': True, 'id': nid}


def _doc_bijwerken(c: Ctx, at, cid: int) -> None:
    """Contactpersonen gewijzigd: het document 'Contactpersonen' in IT Glue bijwerken (achtergrond; haalt de lijst vers op)."""
    try:
        from .h_docitglue import na_wijziging
        naam = str((at.req('GET', f'Companies/{cid}').get('item') or {}).get('companyName') or '')
        na_wijziging(c, naam, 'contacten')
    except Exception as e:  # noqa: BLE001
        log.info('Documentatie na contactwijziging (%s): %s', cid, e)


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


def _eenheden(at, kid: int, streng: bool = False) -> dict:
    """Huidig aantal eenheden per dienst/pakket (ContractServiceUnits / ContractServiceBundleUnits van vandaag). Lukt dat niet: leeg,
    of met streng een fout: wie daarna aantallen aanpast mag 'niet te lezen' nooit voor 0 aanzien (dan kwam alles er dubbel op)."""
    uit, vandaag = {}, date.today().isoformat()
    for ent, veld, s in (('ContractServiceUnits', 'serviceID', 's'), ('ContractServiceBundleUnits', 'serviceBundleID', 'b')):
        try:
            for u in at.query(ent, [{'op': 'eq', 'field': 'contractID', 'value': kid}], None, 2000):
                if _dag(u.get('startDate')) <= vandaag <= (_dag(u.get('endDate')) or '9999'):
                    sleutel = (s, u.get(veld))
                    uit[sleutel] = (uit.get(sleutel) or 0) + int(u.get('units') or 0)
        except ApiFout as e:
            log.info('%s: %s', ent, str(e)[:120])
            if streng:
                raise ApiFout(f'De aantallen op het contract zijn nu niet te lezen in Autotask; probeer het opnieuw. ({str(e)[:120]})', e.status) from e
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
    if not oud:
        raise ApiFout('Contract niet gevonden in Autotask.')
    body = {}
    for k, v in (b.get('fields') or {}).items():
        if k not in CONTRACT_VELDEN:
            continue
        if k in ('setupFee', 'estimatedRevenue', 'estimatedHours'):
            v = _bedrag(v, {'setupFee': 'Setupkosten', 'estimatedRevenue': 'Verwachte omzet'}.get(k, 'Verwachte uren'))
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
    fouten: list = []
    if 'isDefaultContract' in body:
        from . import h_tarieven
        h_tarieven._SC.clear()
        if body['isDefaultContract']:
            from .h_contracten import enig_standaard
            enig_standaard(at, int(oud['companyID']), kid, fouten)
    c.L(f"Contract {oud.get('contractName')}: bijgewerkt ({', '.join(body)}).")
    return {'changed': True, 'errors': fouten}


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


def _contract_inactief(at):
    """Statuswaarde 'Inactive' van contracten (picklist), anders 0."""
    return next((p['value'] for p in at.picklists('Contracts').get('status', []) if re.fullmatch(r'\s*(inactive|inactief)\s*', str(p.get('label') or ''), re.I)), 0)


def _open_werk(at, cid: int) -> dict:
    """Open tickets en actieve contracten van een bedrijf: dezelfde controle als bij opruimen (bd.verwijderen). None = niet te lezen."""
    from .h_servicedesk import _tickets
    try:
        t = len(_tickets(at, [{'op': 'eq', 'field': 'companyID', 'value': cid}], 50))
    except ApiFout:
        t = None
    try:
        inactief = _contract_inactief(at)
        k = sum(1 for x in at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': cid}], ['id', 'status'], 300) if str(x.get('status')) != str(inactief))
    except ApiFout:
        k = None
    return {'tickets': t, 'contracts': k}


@api('bd.inactief.controle')
def bd_inactief_controle(c: Ctx, b: dict) -> dict:
    """{ids}: per bedrijf het aantal open tickets en actieve contracten, voor de bevestiging bij 'op inactief' (audit B12).
    Alleen lezen; het bedrijf op inactief zetten blijft gewoon mogelijk."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    ids = [int(i) for i in (b.get('ids') or []) if str(i).isdigit()][:50]
    with ThreadPoolExecutor(max_workers=2) as ex:
        return {'items': list(ex.map(lambda i: {'id': i, **_open_werk(at, i)}, ids))}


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
    except ApiFout as e:
        if not b.get('force'):   # niet na te kijken is niet hetzelfde als geen open tickets
            raise ApiFout(f'De open tickets van {naam} zijn nu niet na te kijken; er is niets gewijzigd. Probeer het opnieuw. ({str(e)[:120]})', e.status) from e
    if open_t and not b.get('force'):
        raise ApiFout(f'{naam} heeft nog {len(open_t)} open ticket(s). Rond die eerst af (of bevestig dat het toch moet).')
    inactief = _contract_inactief(at)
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
                                                                         'description': 'Opgeruimd: verwijder deze site in de Datto-portal.'})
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


# ---------------------------------------------------------------- diensten en pakketten op een bestaand contract (v2.72)
_CAT: dict = {}


@api('bd.contract.catalogus')
def bd_contract_catalogus(c: Ctx, b: dict) -> dict:
    """Actieve diensten (Services) en pakketten (Service Bundles) om op een contract te zetten (10 min onthouden)."""
    import time as _t
    from . import h_autotask as A
    _zet_auth(c)
    if _CAT.get('at') and _t.time() - _CAT['at'] < 600 and not b.get('fresh'):
        return _CAT['r']
    at = A._at()
    abo = {}
    try:   # eigen abonnementen (Intune-beheer, Secudoc, ...) staan altijd in de lijst: ontbrekende dienst wordt aangemaakt
        from .h_abonnementen import dienst_voor, lijst as abo_lijst
        abo = {dienst_voor(at, x['key']): x for x in abo_lijst()}
    except ApiFout as e:
        log.info('Abonnementen in catalogus: %s', e)
    with ThreadPoolExecutor(max_workers=2) as ex:
        fs = ex.submit(at.query, 'Services', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name', 'unitPrice', 'unitCost', 'description'], 2000, 2000)
        fb = ex.submit(at.query, 'ServiceBundles', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name', 'unitPrice', 'description'], 500, 500)
        diensten, bundels = fs.result(), fb.result()
    try:
        from .h_kaseya import is_pakketonderdeel
    except ImportError:  # pragma: no cover
        is_pakketonderdeel = lambda n: False  # noqa: E731
    r = {'items': sorted([{'kind': 'service', 'id': x['id'], 'name': x.get('name') or '', 'price': x.get('unitPrice'), 'cost': x.get('unitCost'),
                           'part': bool(is_pakketonderdeel(x.get('name'))), 'abo': x['id'] in abo} for x in diensten]
                         + [{'kind': 'bundle', 'id': x['id'], 'name': x.get('name') or '', 'price': x.get('unitPrice')} for x in bundels],
                         key=lambda x: (x['kind'] != 'bundle', not x.get('abo'), x['name'].lower())), 'canEdit': is_directie(c.staat)}
    _CAT.update(at=_t.time(), r=r)
    return r


@api('bd.contract.toevoegen')
def bd_contract_toevoegen(c: Ctx, b: dict) -> dict:
    """{contractId, items: [{kind: service|bundle, itemId, qty, price?}]}: diensten en pakketten op een bestaand contract
    (of het aantal erbij als ze er al op staan). Alleen de directie."""
    from . import h_autotask as A
    from .h_licenties import contract_aanpassen
    _zet_auth(c)
    _eis(c)
    at = A._at()
    cid = int(b['contractId'])
    res = []
    for x in (b.get('items') or [])[:50]:
        naam = str(x.get('name') or x.get('itemId'))
        try:
            qty = 1 if x.get('qty') is None else int(_bedrag(x['qty'], 'Aantal'))   # leeggemaakt (0) is niet stilletjes 1
            if qty < 1:
                raise ApiFout('Aantal moet minstens 1 zijn.')
            prijs = None if x.get('price') in (None, '') else _bedrag(x['price'], 'Prijs')
            uit = contract_aanpassen(at, cid, 'bundle' if x.get('kind') == 'bundle' else 'service', int(x['itemId']), qty, prijs)
            res.append({'name': naam, 'ok': True, 'text': f'{qty}x {uit}'})
        except (ApiFout, ValueError, KeyError) as e:
            res.append({'name': naam, 'ok': False, 'error': str(e)[:200]})
    ok = sum(1 for r in res if r['ok'])
    c.L(f'Contract {cid}: {ok} van {len(res)} dienst(en)/pakket(ten) toegevoegd of aangevuld.')
    return {'results': res, 'ok': ok, 'failed': len(res) - ok}


# ---------------------------------------------------------------- contract kopieren / verlengen (v2.80)
# Verlopen of aflopend contract overzetten naar een nieuw contract: eigenschappen, diensten, pakketten (met aantal en prijs), uitsluitingen,
# tarieven per rol, facturatieregels en de rest van wat bij het contract hoort. Het oude contract blijft ongewijzigd staan (op verzoek inactief).
KOPIE_VELDEN = ['companyID', 'contractName', 'contractType', 'contractCategory', 'contractPeriodType', 'description', 'billingPreference', 'billToCompanyID', 'billToCompanyContactID',
                'contactID', 'contactName', 'setupFee', 'setupFeeBillingCodeID', 'serviceLevelAgreementID', 'purchaseOrderNumber', 'timeReportingRequiresStartAndStopTimes', 'isCompliant',
                'organizationalLevelAssociationID', 'estimatedCost', 'estimatedHours', 'estimatedRevenue', 'overageBillingRate', 'contractExclusionSetID', 'userDefinedFields']
# entiteit -> (child-url, label, velden die overgaan)
KOPIE_KIND = {
    'ContractExclusionBillingCodes': ('ExclusionBillingCodes', 'Uitgesloten werktypen (bijv. after hours / emergency)', ['billingCodeID']),
    'ContractExclusionRoles': ('ExclusionRoles', 'Uitgesloten rollen', ['roleID']),
    'ContractRates': ('Rates', 'Tarieven per rol', ['roleID', 'contractHourlyRate']),
    'ContractRoleCosts': ('RoleCosts', 'Kosten per rol', ['resourceID', 'roleID', 'rate']),
    'ContractBlockHourFactors': ('BlockHourFactors', 'Uurfactoren (blokuren)', ['roleID', 'blockHourMultiplier']),
    'ContractBillingRules': ('BillingRules', 'Facturatieregels', ['createChargesAsBillable', 'determineUnits', 'dailyProratedCost', 'dailyProratedPrice', 'executionMethod', 'includeItemsInChargeDescription',
                                                                  'invoiceDescription', 'isActive', 'isDailyProrationEnabled', 'maximumUnits', 'minimumUnits', 'productID']),
}


def _laatste_eenheden(at, kid: int) -> dict:
    """Aantal per dienst/pakket: wat nu geldt, of (verlopen contract) wat er in de laatste periode op stond."""
    nu = _eenheden(at, kid, True)   # niet te lezen = melding: anders stelde de kopie overal 1 voor
    laatst: dict = {}
    for ent, veld, s in (('ContractServiceUnits', 'serviceID', 's'), ('ContractServiceBundleUnits', 'serviceBundleID', 'b')):
        try:
            for u in at.query(ent, [{'op': 'eq', 'field': 'contractID', 'value': kid}], None, 5000, 5000):
                laatst.setdefault((s, u.get(veld)), []).append((_dag(u.get('startDate')), int(u.get('units') or 0)))
        except ApiFout as e:
            log.info('%s: %s', ent, str(e)[:120])
    uit = {}
    for k, l in laatst.items():
        d = max(x[0] for x in l)
        uit[k] = sum(x[1] for x in l if x[0] == d)
    return {**uit, **nu}


def _kopie_stand(at, kid: int, fouten: list | None = None) -> dict:
    r = {}

    def haal(ent):
        try:
            return ent, at.query(ent, [{'op': 'eq', 'field': 'contractID', 'value': kid}], None, 1000, 2000)
        except ApiFout as e:
            log.info('Contractkopie %s: %s', ent, str(e)[:120])
            if fouten is not None:
                fouten.append((ent, str(e)[:120]))
            return ent, []
    with ThreadPoolExecutor(max_workers=3) as ex:
        for ent, l in ex.map(haal, list(KOPIE_KIND) + ['ContractMilestones', 'ContractBlocks']):
            r[ent] = l
    return r


def _volgende(dag: str, maanden: int) -> str:
    """Zelfde dag, N maanden later, min een dag (einddatum van een looptijd)."""
    import calendar
    d = date.fromisoformat(dag)
    m = d.month - 1 + maanden
    j, m = d.year + m // 12, m % 12 + 1
    return date.fromordinal(date(j, m, min(d.day, calendar.monthrange(j, m)[1])).toordinal() - 1).isoformat()


@api('bd.contract.kopie.info')
def bd_contract_kopie_info(c: Ctx, b: dict) -> dict:
    """{id}: wat er overgaat naar het nieuwe contract, met voorstel voor naam, begin, einde, aantallen en standaardcontract."""
    from . import h_autotask as A
    _zet_auth(c)
    at = A._at()
    kid = int(b['id'])
    d = bd_contract(c, {'id': kid})
    eenh = _laatste_eenheden(at, kid)
    kind = _kopie_stand(at, kid)
    k = d['contract']
    vandaag = date.today()
    begin, eind = k.get('startDate') or vandaag.isoformat(), k.get('endDate') or ''
    maanden = 12
    if eind:
        x, y = date.fromisoformat(begin), date.fromordinal(date.fromisoformat(eind).toordinal() + 1)
        maanden = max(1, min(120, (y.year - x.year) * 12 + y.month - x.month))
    start = date.fromordinal(date.fromisoformat(eind).toordinal() + 1) if eind else vandaag
    ander = [x for x in at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': k['companyId']}, {'op': 'eq', 'field': 'isDefaultContract', 'value': True}],
                                 ['id', 'contractName', 'status'], 20) if x['id'] != kid]
    return {'contract': k, 'services': [{**s, 'units': eenh.get(('b' if s['kind'] == 'bundle' else 's', s['itemId']), s.get('units'))} for s in d['services']],
            'others': [{'key': e, 'label': KOPIE_KIND[e][1], 'count': len(kind[e])} for e in KOPIE_KIND if kind[e]],
            'milestones': [{'id': m['id'], 'title': m.get('title') or '', 'amount': float(m.get('amount') or 0), 'due': _dag(m.get('dateDue'))} for m in kind['ContractMilestones']],
            'blocks': sorted([{'id': x['id'], 'hours': float(x.get('hours') or 0), 'rate': float(x.get('hourlyRate') or 0), 'start': _dag(x.get('startDate') or x.get('dateBegin')),
                               'end': _dag(x.get('endDate') or x.get('dateEnd'))} for x in kind['ContractBlocks']], key=lambda x: x['start'], reverse=True)[:1],
            'months': maanden, 'start': start.isoformat(), 'end': _volgende(start.isoformat(), maanden), 'expired': bool(eind and eind < vandaag.isoformat()),
            'otherDefault': ander[0].get('contractName') if ander else '', 'canEdit': is_directie(c.staat)}


@api('bd.contract.kopie')
def bd_contract_kopie(c: Ctx, b: dict) -> dict:
    """{id, name, start, end, default, setup: bool, closeOld: bool, items: [{kind, itemId, qty, price, text}], others: [entiteit], milestones: [{title, amount}], blocks: [{hours, rate}]}"""
    from . import h_autotask as A
    from .h_contracten import _actief, _post_kind, enig_standaard
    _zet_auth(c)
    _eis(c)
    at = A._at()
    kid = int(b['id'])
    oud = (at.req('GET', f'Contracts/{kid}') or {}).get('item') or {}
    if not oud:
        raise ApiFout('Contract niet gevonden.')
    for x in b.get('items') or []:   # eerst alles nakijken, dan pas het contract maken
        if x.get('price') not in (None, ''):
            _bedrag(x['price'], f"Prijs van {x.get('name') or x.get('itemId')}")
    naam, start, eind = str(b.get('name') or '').strip(), str(b.get('start') or '')[:10], str(b.get('end') or '')[:10]
    if len(naam) < 2 or not start or not eind or eind <= start:
        raise ApiFout('Vul de naam, de begindatum en een latere einddatum in.')
    if at.query('Contracts', [{'op': 'eq', 'field': 'companyID', 'value': oud['companyID']}, {'op': 'eq', 'field': 'contractName', 'value': naam},
                              {'op': 'eq', 'field': 'startDate', 'value': f'{start}T00:00:00Z'}], ['id'], 1):
        raise ApiFout('Er bestaat al een contract met deze naam en begindatum bij deze klant.')
    typ = _lab(at, 'Contracts', 'contractType').get(str(oud.get('contractType')), '')
    recurring = bool(re.search(r'recurring|terugkerend', typ, re.I))
    body = {k: oud.get(k) for k in KOPIE_VELDEN if oud.get(k) not in (None, [], '')}
    body.update(contractName=naam[:100], startDate=f'{start}T00:00:00Z', endDate=f'{eind}T00:00:00Z', status=_actief(at), isDefaultContract=bool(b.get('default')))
    body.setdefault('timeReportingRequiresStartAndStopTimes', 0)
    if recurring:   # Recurring Service kent deze velden niet
        for v_ in ('estimatedCost', 'estimatedHours', 'estimatedRevenue'):
            body.pop(v_, None)
        body['setupFee'] = float(oud.get('setupFee') or 0) if b.get('setup') else 0
    else:
        for v_ in ('estimatedCost', 'estimatedHours', 'estimatedRevenue'):
            body.setdefault(v_, 0)
        body.pop('contractPeriodType', None)
        if not b.get('setup'):
            body.pop('setupFee', None)
            body.pop('setupFeeBillingCodeID', None)
    minder: list = []
    optioneel = ['userDefinedFields', 'contractExclusionSetID', 'organizationalLevelAssociationID', 'billToCompanyContactID', 'billToCompanyID', 'contactID', 'contactName',
                 'serviceLevelAgreementID', 'setupFeeBillingCodeID', 'contractCategory', 'overageBillingRate', 'isCompliant', 'billingPreference']
    nid = None
    for _ in range(len(optioneel) + 1):
        try:
            nid = (at.req('POST', 'Contracts', body) or {}).get('itemId')
            break
        except ApiFout as e:   # een optionele eigenschap die Autotask hier niet (meer) accepteert (bijv. inactieve contactpersoon): zonder, en melden
            f = next((x for x in optioneel if x in body and re.search(rf'\b{x}\b', str(e), re.I)), None)
            if not f:
                raise
            body.pop(f)
            minder.append(f)
    if not nid:
        raise ApiFout('Autotask gaf geen contractnummer terug.')
    nid = int(nid)
    fouten = [f'eigenschap {x} niet overgenomen' for x in minder]
    gedaan = []
    for x in b.get('items') or []:
        qty = int(x.get('qty') or 0)
        if qty < 1:
            continue
        bundel = x.get('kind') == 'bundle'
        ent, veld, kind, aanp = (('ContractServiceBundles', 'serviceBundleID', 'ServiceBundles', 'ContractServiceBundleAdjustments') if bundel
                                 else ('ContractServices', 'serviceID', 'Services', 'ContractServiceAdjustments'))
        prijs = _bedrag(x['price'], f"Prijs van {x.get('name') or x['itemId']}") if x.get('price') not in (None, '') else None
        regel = {'contractID': nid, veld: int(x['itemId']), 'adjustedPrice': prijs, 'invoiceDescription': str(x.get('text') or '')[:1000] or None}
        try:
            _post_kind(at, 'Contracts', nid, kind, ent, {k: w for k, w in regel.items() if w is not None})
            at.req('POST', aanp, {'contractID': nid, veld: int(x['itemId']), 'effectiveDate': f'{start}T00:00:00Z', 'unitChange': qty,
                                  **({'adjustedUnitPrice': prijs} if prijs is not None else {})})
            gedaan.append(f"{qty}x {x.get('name') or x['itemId']}")
        except ApiFout as e:
            fouten.append(f"{x.get('name') or x['itemId']}: {str(e)[:160]}")
    niet_gelezen: list = []
    stand = _kopie_stand(at, kid, niet_gelezen)
    fouten += [f'{KOPIE_KIND[e][1]}: niet overgenomen, niet te lezen ({f})' for e, f in niet_gelezen if e in (b.get('others') or []) and e in KOPIE_KIND]
    for ent in b.get('others') or []:
        if ent not in KOPIE_KIND:
            continue
        child, label, velden = KOPIE_KIND[ent]
        goed = 0
        for r in stand.get(ent) or []:
            try:
                _post_kind(at, 'Contracts', nid, child, ent, {'contractID': nid, **{k: r.get(k) for k in velden if r.get(k) is not None}})
                goed += 1
            except ApiFout as e:
                if not re.search(r'already|duplicate|bestaat', str(e), re.I):
                    fouten.append(f'{label}: {str(e)[:120]}')
        if goed:
            gedaan.append(f'{goed}x {label.lower()}')
    for m in b.get('milestones') or []:
        bron = next((x for x in stand['ContractMilestones'] if x['id'] == m.get('id')), {})
        st = at.picklists('ContractMilestones').get('status', [])
        rij = {'contractID': nid, 'title': str(m.get('title') or 'Mijlpaal')[:100], 'amount': float(m.get('amount') or 0), 'dateDue': f'{start}T00:00:00Z', 'isInitialPayment': bool(bron.get('isInitialPayment')),
               'billingCodeID': bron.get('billingCodeID'), 'status': next((p['value'] for p in st if not re.search(r'billed|gefactureerd', str(p.get('label') or ''), re.I)), st[0]['value'] if st else 1)}
        try:
            _post_kind(at, 'Contracts', nid, 'Milestones', 'ContractMilestones', {k: w for k, w in rij.items() if w is not None})
            gedaan.append(f"mijlpaal {rij['title']}")
        except ApiFout as e:
            fouten.append(f"mijlpaal {rij['title']}: {str(e)[:120]}")
    for x in b.get('blocks') or []:
        bron = next((y for y in stand['ContractBlocks'] if y['id'] == x.get('id')), {})
        rij = {'contractID': nid, 'hours': float(x.get('hours') or 0), 'hourlyRate': float(x.get('rate') or 0), 'startDate': f'{start}T00:00:00Z', 'endDate': f'{eind}T00:00:00Z',
               'datePurchased': f'{start}T00:00:00Z', 'status': bron.get('status', 1), 'isPaid': False}
        try:
            _post_kind(at, 'Contracts', nid, 'Blocks', 'ContractBlocks', rij)
            gedaan.append(f"blok van {rij['hours']:g} uur")
        except ApiFout as e:
            fouten.append(f'urenblok: {str(e)[:120]}')
    af = enig_standaard(at, int(oud['companyID']), nid, fouten) if b.get('default') else []
    if b.get('closeOld'):
        inactief = next((p['value'] for p in at.picklists('Contracts').get('status', []) if re.fullmatch(r'\s*(inactive|inactief)\s*', str(p.get('label') or ''), re.I)), 0)
        try:
            at.req('PATCH', 'Contracts', {'id': kid, 'status': inactief, 'isDefaultContract': False})
        except ApiFout as e:
            fouten.append(f'oude contract op inactief: {str(e)[:120]}')
    c.L(f"Contract '{oud.get('contractName')}' overgezet naar '{naam}' ({start} t/m {eind}): {', '.join(gedaan) or 'alleen de eigenschappen'}"
        + (f"; standaardcontract (was: {', '.join(af)})" if af else '; standaardcontract' if b.get('default') else '') + '.')
    return {'id': nid, 'name': naam, 'done': gedaan, 'errors': fouten, 'wasDefault': af}


# ---------------------------------------------------------------- contract op maat (v2.122.6)
@api('bd.contract.opmaat')
def bd_contract_opmaat(c: Ctx, b: dict) -> dict:
    """Recurring Service-contract met eigen regels en prijzen (historische klanten met oude tarieven, of maatwerk). Alleen de directie.
    b: {companyId, companyName, name, start (JJJJ-MM-DD), months, default, setup, description,
        lines: [{kind: service|bundle, itemId? | newService: {name, price, cost}, qty, price}]}.
    Elke regel gaat met zijn eigen prijs per eenheid (adjustedPrice) en aantal op het contract (contract_aanpassen, dus ook naar Exact)."""
    from datetime import datetime as _dt
    from . import h_autotask as A
    from .h_contracten import enig_standaard
    from .h_licenties import _nieuwe_dienst, contract_aanpassen
    from .h_prijzen import _contract
    from .h_wijzigingen import los, ticket_context
    _zet_auth(c)
    _eis(c)
    at = A._at()
    company = int(b['companyId'])
    klant = str(b.get('companyName') or '')
    naam = str(b.get('name') or '').strip() or f'Contract op maat - {klant}'.strip(' -')
    try:
        start = _dt.fromisoformat(str(b.get('start') or date.today().isoformat())[:10])
    except ValueError as e:
        raise ApiFout('Ongeldige startdatum.') from e
    maanden = max(1, min(120, int(b.get('months') or 12)))
    regels = [x for x in b.get('lines') or [] if int(x.get('qty') or 0) > 0 and (x.get('itemId') or (x.get('newService') or {}).get('name'))]
    if not regels:
        raise ApiFout('Voeg minstens één dienst of pakket met een aantal toe.')
    setup = _bedrag(b.get('setup'), 'Eenmalig / setup')
    for x in regels:   # eerst alles nakijken, dan pas het contract maken
        if x.get('price') not in (None, ''):
            x['price'] = _bedrag(x['price'], f"Prijs van {x.get('name') or 'een regel'}")
    standaard = bool(b.get('default'))
    cid = _contract(at, company, naam, 'full', start, maanden, False, setup,
                    str(b.get('description') or 'Contract op maat (eigen afspraken en tarieven).'))
    uit, fouten, maand = [], [], 0.0   # maand: alleen wat echt op het contract staat (dat bedrag gaat naar Exact)
    with ticket_context(source='contract-opmaat', by=str(A._ik(at).get('name') or '')):
        for x in regels:
            soort = 'bundle' if x.get('kind') == 'bundle' else 'service'
            try:
                if x.get('newService'):
                    ns = x['newService']
                    item = _nieuwe_dienst(at, str(ns['name']).strip()[:150], _bedrag(ns.get('price') or x.get('price'), 'Prijs'), _bedrag(ns.get('cost'), 'Inkoop'))
                    soort = 'service'
                else:
                    item = int(x['itemId'])
                prijs = x.get('price')
                contract_aanpassen(at, cid, soort, item, int(x['qty']), None if prijs in (None, '') else float(prijs))
                if prijs in (None, ''):   # leeg = de standaardprijs van de dienst
                    try:
                        prijs = (at.req('GET', f"{'ServiceBundles' if soort == 'bundle' else 'Services'}/{item}").get('item') or {}).get('unitPrice')
                    except ApiFout:
                        prijs = None
                maand += float(prijs or 0) * int(x['qty'])
                uit.append(f"{int(x['qty'])}x {x.get('name') or (x.get('newService') or {}).get('name') or item}"
                           + (f" à € {float(prijs):.2f}" if prijs not in (None, '') else ''))
            except (ApiFout, ValueError, KeyError) as e:
                fouten.append(f"{x.get('name') or 'regel'}: {str(e)[:160]}")
    if standaard:
        enig_standaard(at, company, cid, fouten)
    los(at, company, klant, 'contract', f"Nieuw contract op maat: {naam}; € {maand:.2f} per maand" + (f", setup € {setup:.2f}" if setup else '')
        + f". Regels: {'; '.join(uit)}", 0, contract=naam, source='contract')
    c.L(f"Contract op maat voor {klant}: {naam} ({len(uit)} regel(s), € {maand:.2f} per maand)" + (f"; niet gelukt: {'; '.join(fouten)}" if fouten else '') + '.')
    return {'contract': {'id': cid, 'name': naam}, 'lines': uit, 'errors': fouten, 'monthly': round(maand, 2)}


@api('bd.contract.opties')
def bd_contract_opties(c: Ctx, b: dict) -> dict:
    """Keuzes voor een contract op maat: alle actieve diensten en pakketten (service bundles) met hun standaardprijs."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis(c)
    at = A._at()
    srv = at.query('Services', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name', 'unitPrice', 'unitCost'], 2000, 2000)
    bun = at.query('ServiceBundles', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name', 'unitPrice'], 500)
    return {'services': sorted([{'id': x['id'], 'name': x.get('name') or '', 'price': x.get('unitPrice'), 'kind': 'service'} for x in srv], key=lambda x: x['name'].lower()),
            'bundles': sorted([{'id': x['id'], 'name': x.get('name') or '', 'price': x.get('unitPrice'), 'kind': 'bundle'} for x in bun], key=lambda x: x['name'].lower())}
