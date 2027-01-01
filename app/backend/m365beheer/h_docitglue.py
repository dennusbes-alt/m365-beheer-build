"""IT Glue-tools in Documentatie (v2.112).

- Klantdossier (`doc.dossier`): wat er in IT Glue staat (configuraties, contactpersonen, locaties, domeinen, wachtwoorden (alleen het aantal),
  documenten en flexible assets per type), de basisdocumentatie die er hoort te zijn (`BASIS`), verouderde en dubbele documenten,
  en de vergelijking met de app: Datto RMM-apparaten die niet in IT Glue staan en configuraties in IT Glue die niet (meer) in Datto staan
  (te archiveren: `doc.config.archiveer`), Autotask-contactpersonen die niet in IT Glue staan. Score = dekking + actualiteit.
- Automatische documenten (`doc.auto`): 'Microsoft 365-omgeving', 'Werkplekken en servers', 'Back-up en herstel' en 'Contactpersonen'
  opgebouwd uit wat de app weet (Graph, Datto RMM, back-upoverzicht, Autotask), zonder AI en dus letterlijk. Bijwerken = hetzelfde asset
  (GEDEELD 'doc-auto' {orgId: {soort: assetId}}). `doc.auto.alle` werkt ze voor alle klanten die ze al hebben bij (achtergrondklus).
- Verloopt binnenkort (`doc.verloopt`): IT Glue expirations (domeinen, SSL-certificaten, garantie, datumvelden) met het Autotask-bedrijf,
  zodat er direct een ticket van te maken is.
- Vraag de documentatie (`doc.vraag`): beste documenten van de klant (en interne kennis) zoeken, volledige tekst naar de AI, antwoord
  alleen uit die documenten met bronnen. Wachtwoorden gaan nooit mee.
NIET getest met een echte IT Glue: meta total-count, /expirations-velden (worden gelogd), PATCH archived op configuraties.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import date, datetime

from .clients import ApiFout, achtergrond_fn
from .context import API, Ctx, api
from . import common as C
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
_CACHE: dict = {}
_lock = threading.Lock()
_GELOGD: set = set()

# (sleutel, label, herkenning op titel/soort, automatisch te maken, sjabloonsoort voor 'Nieuw document')
BASIS = [
    ('m365', 'Microsoft 365-omgeving', r'microsoft 365|m365|office 365|o365|tenant|azure|entra|exchange online', 'm365', 'Configuratie'),
    ('werkplekken', 'Werkplekken en servers', r'werkplek|server|apparat|inventari|hardware|laptop|computers?\b', 'werkplekken', 'Configuratie'),
    ('backup', 'Back-up en herstel', r'back-?up|herstel|dr[ -]?plan|disaster|recovery|continu', 'backup', 'Configuratie'),
    ('contacten', 'Contactpersonen en escalatie', r'contactperso|escalat|sleutelgebruiker|key.?user', 'contacten', 'Overig'),
    ('netwerk', 'Netwerk (internet, firewall, wifi)', r'netwerk|network|firewall|vlan|wifi|wi-fi|switch|internet|isp\b|router', 'netwerk', 'Netwerkdocumentatie'),
    ('toegang', 'Beheeraccounts en toegang', r'beheer.?account|admin|toegang|access|break.?glass|noodaccount|gdap', 'toegang', 'Configuratie'),
    ('procedures', 'Afspraken en procedures', r'procedure|afspra|werkwijze|onboarding|offboarding|in dienst|uit dienst|sla\b', 'procedures', 'Handleiding'),
    ('servicedesk', 'Servicedesk (tickets en bekende oplossingen)', r'servicedesk|service ?desk|ticketoverzicht', 'servicedesk', 'Handleiding'),
]
AUTO = {'m365': 'Microsoft 365-omgeving', 'werkplekken': 'Werkplekken en servers', 'backup': 'Back-up en herstel', 'contacten': 'Contactpersonen',
        'netwerk': 'Netwerk', 'toegang': 'Beheeraccounts en toegang', 'procedures': 'Afspraken en procedures', 'servicedesk': 'Servicedesk'}
OUD_DAGEN = 365
_WERKPLEK = re.compile(r'workstation|laptop|desktop|server|werkplek|computer|notebook|pc\b', re.I)


def _org(naam: str) -> dict:
    from . import h_itglue as IG
    if IG._sleutel() is None:
        raise ApiFout('IT Glue is nog niet gekoppeld (app-beheerder: Instellingen > IT Glue).')
    return IG.eis_organisatie(naam or '')


def _velden_loggen(soort: str, a: dict) -> None:
    if soort not in _GELOGD:
        _GELOGD.add(soort)
        log.info('IT Glue-%s: velden %s', soort, sorted(a)[:60])


def _aantal(pad: str, params: dict | None = None) -> int | None:
    """Aantal via meta total-count (één kleine aanvraag)."""
    from . import h_itglue as IG
    try:
        j = IG._req('GET', pad, params={**(params or {}), 'page[size]': 1})
    except ApiFout as e:
        log.info('IT Glue-aantal %s: %s', pad, e)
        return None
    m = j.get('meta') or {}
    n = m.get('total-count', m.get('total_count'))
    return int(n) if isinstance(n, (int, float)) or str(n).isdigit() else len(j.get('data') or [])


def _types() -> list[dict]:
    from . import h_itglue as IG
    item = _CACHE.get('types')
    if item and time.time() - item[0] < 3600:
        return item[1]
    uit = [{'id': t['id'], 'name': (t.get('attributes') or {}).get('name') or ''} for t in IG._alle('/flexible_asset_types')
           if (t.get('attributes') or {}).get('enabled', True) is not False]
    _CACHE['types'] = (time.time(), uit)
    return uit


def _sleutel(naam: str) -> str:
    return re.sub(r'[^a-z0-9]', '', (naam or '').lower().split('.')[0])


def _dagen(datum: str) -> int | None:
    try:
        return (date.today() - date.fromisoformat(str(datum)[:10])).days
    except ValueError:
        return None


def _bedrijf(naam: str) -> dict | None:
    from .h_importexport import bedrijf_op_naam
    k = ('bedrijf', naam.lower())
    item = _CACHE.get(k)
    if item and time.time() - item[0] < 3600:
        return item[1]
    try:
        b = bedrijf_op_naam(naam)
    except Exception as e:  # noqa: BLE001
        log.info('Autotask-bedrijf bij %s: %s', naam, e)
        b = None
    _CACHE[k] = (time.time(), b)
    return b


# ---------------------------------------------------------------- IT Glue lezen (los te vervangen in de testmodus)
def ophalen_org(org_id) -> dict:
    """Wat er bij één organisatie in IT Glue staat."""
    from . import h_itglue as IG
    from .clients import Draden
    basis = f'/organizations/{org_id}/relationships'
    tellers = {'contacts': f'{basis}/contacts', 'locations': f'{basis}/locations', 'domains': f'{basis}/domains', 'passwords': f'{basis}/passwords'}
    types = _types()

    def config():
        lijst = IG._alle(f'{basis}/configurations', {'filter[archived]': 'false'}, 3000)
        if lijst:
            _velden_loggen('configuratie', lijst[0].get('attributes') or {})
        return [{'id': x['id'], 'name': (x.get('attributes') or {}).get('name') or '', 'type': (x.get('attributes') or {}).get('configuration-type-name') or '',
                 'status': (x.get('attributes') or {}).get('configuration-status-name') or '', 'updated': ((x.get('attributes') or {}).get('updated-at') or '')[:10],
                 'url': (x.get('attributes') or {}).get('resource-url') or '', 'os': (x.get('attributes') or {}).get('operating-system-notes') or ''} for x in lijst]

    def contacten():
        lijst = IG._alle(f'{basis}/contacts', None, 2000)
        uit = []
        for x in lijst:
            a = x.get('attributes') or {}
            mails = [m.get('value') for m in a.get('contact-emails') or [] if isinstance(m, dict)]
            uit.append({'name': a.get('name') or f"{a.get('first-name') or ''} {a.get('last-name') or ''}".strip(), 'email': (mails[0] if mails else '') or ''})
        return uit

    with Draden(max_workers=4) as ex:
        f_conf, f_cont = ex.submit(config), ex.submit(contacten)
        f_tel = {k: ex.submit(_aantal, p) for k, p in tellers.items()}
        f_typ = {t['name']: ex.submit(_aantal, '/flexible_assets', {'filter[flexible_asset_type_id]': t['id'], 'filter[organization_id]': org_id}) for t in types}
        uit = {'configurations': f_conf.result(), 'contactList': f_cont.result(), 'counts': {k: f.result() for k, f in f_tel.items()},
               'assetTypes': {n: f.result() for n, f in f_typ.items() if f.result()}}
    return uit


def ophalen_verloop() -> list[dict]:
    from . import h_itglue as IG
    lijst = IG._alle('/expirations', None, 20000)
    if lijst:
        _velden_loggen('verloop', lijst[0].get('attributes') or {})
    uit = []
    for x in lijst:
        a = x.get('attributes') or {}
        uit.append({'id': x['id'], 'name': a.get('resource-name') or a.get('name') or '', 'kind': a.get('resource-type-name') or '',
                    'date': str(a.get('expiration-date') or '')[:10], 'org': a.get('organization-name') or '', 'orgId': a.get('organization-id'),
                    'url': a.get('resource-url') or ''})
    return uit


# ---------------------------------------------------------------- Klantdossier
@api('doc.dossier')
def doc_dossier(c: Ctx, b: dict) -> dict:
    from . import h_itglue as IG
    _zet_auth(c)
    o = _org(str(b.get('org') or ''))
    k = ('dossier', o['id'])
    item = _CACHE.get(k)
    if item and time.time() - item[0] < 600 and not b.get('fresh'):
        return item[1]
    ig = ophalen_org(o['id'])
    docs = [d for d in IG._INDEX.get('docs') or [] if str(d.get('orgId')) == str(o['id']) or d.get('org') == o['name']]   # op id: ook bij andere schrijfwijze
    teksten = [f"{d['title']} {d.get('soort') or ''} {d['type']}".lower() for d in docs] + [t.lower() for t in ig['assetTypes']]
    bed = _bedrijf(o['name'])

    # vergelijken met de app
    rmm, rmm_fout = [], ''
    try:
        rmm = API['rmm.siteapparaten'](c, {'companyId': bed['id'] if bed else None, 'companyName': o['name']}).get('devices') or []
    except Exception as e:  # noqa: BLE001
        rmm_fout = str(e)[:150]
    conf = ig['configurations']
    conf_n = {_sleutel(x['name']) for x in conf}
    rmm_n = {_sleutel(x['name']) for x in rmm}
    ontbreekt = [{'name': x['name'], 'type': x.get('type') or '', 'os': x.get('os') or '', 'lastSeen': x.get('lastSeen') or ''} for x in rmm if _sleutel(x['name']) not in conf_n]
    weg = [x for x in conf if rmm and _WERKPLEK.search(f"{x['type']} {x['os']}") and _sleutel(x['name']) not in rmm_n
           and not re.search(r'inactive|inactief|retired|afgevoerd', x['status'], re.I)]
    at_contacten, at_fout = [], ''
    if bed:
        try:
            at_contacten = API['at.contacten'](c, {'companyId': bed['id'], 'companyName': bed['name']}).get('contacts') or []
        except Exception as e:  # noqa: BLE001
            at_fout = str(e)[:150]
    ig_mail = {str(x['email']).lower() for x in ig['contactList'] if x['email']}
    ig_naam = {x['name'].lower() for x in ig['contactList']}
    contact_mist = [x for x in at_contacten if (x.get('email') or '').lower() not in ig_mail and x['name'].lower() not in ig_naam]

    auto = (GEDEELD.lees_json('doc-auto', 300)).get(str(o['id'])) or {}
    from . import h_itgluemap as MAP
    try:
        struct = {'supported': True, **MAP.structuur(o['id'], False)}
    except MAP.MapNiet as e:
        struct = {'supported': False, 'error': str(e), 'folders': [], 'complete': False}
    except Exception as e:  # noqa: BLE001
        struct = {'supported': False, 'error': str(e)[:200], 'folders': [], 'complete': False}
    in_map = {f['key']: (f.get('count') or 0) for f in struct['folders'] if f.get('id')}
    basis = []
    for sl, label, rx, kan_auto, sjabloon in BASIS:
        treffers = [d for d in docs if re.search(rx, f"{d['title']} {d.get('soort') or ''}", re.I)]
        aanwezig = bool(treffers) or any(re.search(rx, t, re.I) for t in teksten) or (sl == 'werkplekken' and len(conf) > 0) \
            or (sl == 'contacten' and (ig['counts'].get('contacts') or 0) > 0) or sl in auto or in_map.get(sl, 0) > 0
        basis.append({'key': sl, 'label': label, 'present': aanwezig, 'auto': kan_auto, 'template': sjabloon, 'autoDoc': bool(auto.get(sl)),
                      'docs': [{'id': d['id'], 'title': d['title']} for d in treffers[:3]]})
    oud = [d for d in docs if (_dagen(d.get('updated') or '') or 0) > OUD_DAGEN]
    groep: dict = {}
    for d in docs:
        groep.setdefault(re.sub(r'[^a-z0-9]', '', d['title'].lower()), []).append(d)
    dubbel = [[{'id': d['id'], 'title': d['title'], 'updated': d.get('updated') or '', 'type': d['type']} for d in sorted(g, key=lambda x: x.get('updated') or '', reverse=True)]
              for g in groep.values() if len(g) > 1]
    dekking = sum(1 for x in basis if x['present']) / len(basis)
    actueel = 1 - (len(oud) / len(docs) if docs else 0)
    score = round(100 * (0.7 * dekking + 0.3 * actueel - min(0.15, 0.02 * (len(ontbreekt) + len(weg)))))
    uit = {'org': o['name'], 'orgId': o['id'], 'company': bed, 'score': max(0, score), 'at': datetime.now().strftime('%H:%M'),
           'counts': {**ig['counts'], 'configurations': len(conf), 'documents': len(docs), 'flexibleAssets': sum(ig['assetTypes'].values())},
           'assetTypes': sorted(({'name': n, 'count': v} for n, v in ig['assetTypes'].items()), key=lambda x: -x['count']),
           'basis': basis, 'stale': [{'id': d['id'], 'title': d['title'], 'updated': d.get('updated') or '', 'type': d['type']} for d in
                                    sorted(oud, key=lambda d: d.get('updated') or '')][:100],
           'duplicates': dubbel[:50], 'rmm': {'count': len(rmm), 'missing': ontbreekt[:200], 'error': rmm_fout},
           'orphans': weg[:200], 'contacts': {'autotask': len(at_contacten), 'missing': contact_mist[:200], 'error': at_fout},
           'autoDocs': sorted(auto), 'structure': struct}
    _CACHE[k] = (time.time(), uit)
    _score_bewaren(uit, str(b.get('org') or ''))
    return uit


@api('doc.config.archiveer')
def doc_config_archiveer(c: Ctx, b: dict) -> dict:
    """Configuraties die niet meer in Datto RMM staan archiveren in IT Glue (omkeerbaar in IT Glue)."""
    from . import h_itglue as IG
    _zet_auth(c)
    ids = [str(x) for x in b.get('ids') or []][:200]
    if not ids:
        raise ApiFout('Kies de configuraties.')
    ok, fouten = 0, []
    for i in ids:
        try:
            IG._req('PATCH', f'/configurations/{i}', body={'data': {'type': 'configurations', 'attributes': {'archived': True}}})
            ok += 1
        except ApiFout as e:
            fouten.append(f'{i}: {e}')
    with _lock:
        for k in [k for k in _CACHE if isinstance(k, tuple) and k[0] == 'dossier']:
            _CACHE.pop(k, None)
    c.L(f'{ok} configuratie(s) gearchiveerd in IT Glue' + (f'; {len(fouten)} niet gelukt' if fouten else '') + '.')
    return {'ok': ok, 'errors': fouten[:20]}


# ---------------------------------------------------------------- Automatische documenten uit de app
def m365_feiten(c: Ctx, company_id, naam: str) -> dict:
    """Microsoft 365-feiten van de klant (testmodus vervangt dit). v2.116.20: volledig (gebruikers, gasten, groepen en Teams, gedeelde
    postvakken, SharePoint, beheerrollen, voorwaardelijke toegang met inhoud, aanmeldmethoden, Secure Score, Intune, Exchange), elk
    onderdeel los: wat niet lukt (rechten, licentie) staat als 'onbekend' in het document."""
    from .context import Ctx as _Ctx
    from .clients import parallel
    from .h_automatisering import _klant_openen
    from .h_omgevingen import tenant_van
    k = tenant_van(c.staat, company_id, naam)
    if not k:
        raise ApiFout(f'{naam} staat niet in Microsoft 365 beheer (geen GDAP-relatie of niet gekoppeld).')
    if k.get('access') is False:
        raise ApiFout(f"Geen toegang tot Microsoft 365 van {k.get('name')} (GDAP).")
    t = _klant_openen(c.staat, k['id'], k.get('name') or naam)
    cx = _Ctx(c.staat, 'doc.auto', t.id)

    def probeer(fn, std):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001
            log.info('Automatisch document M365 (%s): %s', naam, str(e)[:120])
            return std

    def gebruikers():
        sel = 'id,displayName,userPrincipalName,mail,accountEnabled,assignedLicenses,jobTitle,department,createdDateTime,userType,onPremisesSyncEnabled'
        try:
            return cx.g.all(f'/users?$select={sel},signInActivity&$top=999')
        except Exception:  # noqa: BLE001  (aanmeldgegevens vragen Entra ID P1)
            return cx.g.all(f'/users?$select={sel}&$top=999')

    def rollen():
        uit = []
        for r in cx.g.all('/directoryRoles?$select=id,displayName,roleTemplateId'):
            leden = probeer(lambda r=r: cx.g.all(f"/directoryRoles/{r['id']}/members?$select=displayName,userPrincipalName"), [])
            if leden:
                uit.append({'role': r.get('displayName') or '', 'members': [m.get('userPrincipalName') or m.get('displayName') or '' for m in leden]})
        return sorted(uit, key=lambda x: (x['role'] != 'Global Administrator', x['role']))

    def exchange():
        if not cx.exo_ok:
            return None
        x = cx.x
        r = parallel({'regels': lambda: x.run('Get-TransportRule'), 'in': lambda: x.run('Get-InboundConnector'), 'uit': lambda: x.run('Get-OutboundConnector'),
                      'dkim': lambda: x.run('Get-DkimSigningConfig'), 'fwd': lambda: x.run('Get-HostedOutboundSpamFilterPolicy')})
        lijst = lambda v: v if isinstance(v, list) else []  # noqa: E731
        return {'rules': [{'name': y.get('Name'), 'state': y.get('State'), 'priority': y.get('Priority')} for y in lijst(r['regels'])],
                'inbound': [{'name': y.get('Name'), 'enabled': y.get('Enabled'), 'type': y.get('ConnectorType')} for y in lijst(r['in'])],
                'outbound': [{'name': y.get('Name'), 'enabled': y.get('Enabled'), 'hosts': ', '.join(map(str, y.get('SmartHosts') or []))} for y in lijst(r['uit'])],
                'dkim': [{'domain': y.get('Domain'), 'enabled': y.get('Enabled')} for y in lijst(r['dkim']) if y.get('Domain')],
                'forwarding': next((str(y.get('AutoForwardingMode') or '') for y in lijst(r['fwd']) if y.get('IsDefault')), '')}

    g = cx.g
    stukken = parallel({
        'org': lambda: probeer(lambda: (g.all('/organization?$select=displayName,id,createdDateTime,countryLetterCode,city,technicalNotificationMails,'
                                               'onPremisesSyncEnabled,onPremisesLastSyncDateTime,preferredLanguage') or [{}])[0], {}),
        'doms': lambda: probeer(lambda: g.all('/domains?$select=id,isDefault,isVerified,authenticationType,supportedServices'), []),
        'skus': lambda: probeer(lambda: g.all('/subscribedSkus?$select=skuId,skuPartNumber,consumedUnits,prepaidUnits,capabilityStatus'), []),
        'sd': lambda: probeer(lambda: g.get('/policies/identitySecurityDefaultsEnforcementPolicy').get('isEnabled'), None),
        'ca': lambda: probeer(lambda: g.all('/identity/conditionalAccess/policies'), None),
        'users': lambda: probeer(gebruikers, None),
        'groups': lambda: probeer(lambda: g.all('/groups?$select=id,displayName,mail,groupTypes,mailEnabled,securityEnabled,resourceProvisioningOptions,'
                                                'visibility,createdDateTime,description&$top=999'), None),
        'roles': lambda: probeer(rollen, None),
        'auth': lambda: probeer(lambda: g.get('/policies/authenticationMethodsPolicy').get('authenticationMethodConfigurations') or [], None),
        'score': lambda: probeer(lambda: (g.get('/security/secureScores?$top=1').get('value') or [{}])[0], {}),
        'devices': lambda: probeer(lambda: g.all('/deviceManagement/managedDevices?$select=deviceName,operatingSystem,osVersion,userPrincipalName,'
                                                 'complianceState,lastSyncDateTime,model,manufacturer,serialNumber,isEncrypted,managedDeviceOwnerType'), None),
        'profielen': lambda: probeer(lambda: [p.get('displayName') for p in g.all('/deviceManagement/deviceConfigurations?$select=displayName')]
                                     + [p.get('name') for p in probeer(lambda: g.all('https://graph.microsoft.com/beta/deviceManagement/configurationPolicies?$select=name'), [])], None),
        'naleving': lambda: probeer(lambda: [p.get('displayName') for p in g.all('/deviceManagement/deviceCompliancePolicies?$select=displayName')], None),
        'apps': lambda: probeer(lambda: [p.get('displayName') for p in g.all("/deviceAppManagement/mobileApps?$select=displayName,isAssigned&$filter=isAssigned eq true")], None),
        'shared': lambda: probeer(lambda: C.gedeeld_lijst(cx), None),
        'sites': lambda: probeer(lambda: API['sp.sites'](cx, {}).get('sites'), None),
        'exo': lambda: probeer(exchange, None),
    })
    org = stukken['org'] or {}
    skus = stukken['skus'] or []
    sku_naam = {s.get('skuId'): s.get('skuPartNumber') for s in skus}
    alle = stukken['users']
    leden = None if alle is None else [u for u in alle if u.get('userType') != 'Guest']
    gasten = None if alle is None else [u for u in alle if u.get('userType') == 'Guest']
    ca = stukken['ca']
    ga = next((len(r['members']) for r in stukken['roles'] or [] if r['role'] in ('Global Administrator', 'Globale beheerder')), None)
    return {'tenant': org.get('displayName') or k.get('name') or naam, 'tenantId': k['id'], 'created': str(org.get('createdDateTime') or '')[:10],
            'country': org.get('countryLetterCode') or '', 'city': org.get('city') or '', 'language': org.get('preferredLanguage') or '',
            'techMails': org.get('technicalNotificationMails') or [], 'sync': org.get('onPremisesSyncEnabled'),
            'lastSync': str(org.get('onPremisesLastSyncDateTime') or '')[:16].replace('T', ' '),
            'gdap': {'roles': k.get('roles') or [], 'end': k.get('end') or ''},
            'domains': [{'name': d['id'], 'default': d.get('isDefault'), 'verified': d.get('isVerified'), 'auth': d.get('authenticationType'),
                         'services': d.get('supportedServices') or []} for d in stukken['doms'] or []],
            'licenses': [{'sku': s.get('skuPartNumber'), 'used': s.get('consumedUnits'), 'total': (s.get('prepaidUnits') or {}).get('enabled'),
                          'status': s.get('capabilityStatus')} for s in skus if (s.get('prepaidUnits') or {}).get('enabled')],
            'securityDefaults': stukken['sd'], 'ca': None if ca is None else [_ca_vorm(p) for p in ca],
            'globalAdmins': ga if ga is not None else probeer(lambda: len(g.all("/directoryRoles(roleTemplateId='62e90394-69f5-4237-9190-012177145e10')/members?$select=id")), None),
            'users': None if leden is None else sum(1 for u in leden if u.get('accountEnabled')),
            'userList': None if leden is None else [_gebruiker_vorm(u, sku_naam) for u in leden],
            'guests': None if gasten is None else [{'name': u.get('displayName') or '', 'mail': u.get('mail') or u.get('userPrincipalName') or '',
                                                    'created': str(u.get('createdDateTime') or '')[:10], 'enabled': u.get('accountEnabled'),
                                                    'lastSignIn': str(((u.get('signInActivity') or {}).get('lastSignInDateTime')) or '')[:10]} for u in gasten],
            'groups': None if stukken['groups'] is None else [_groep_vorm(x) for x in stukken['groups']],
            'roles': stukken['roles'], 'authMethods': None if stukken['auth'] is None else [{'name': m.get('id'), 'state': m.get('state')} for m in stukken['auth']],
            'secureScore': {'current': (stukken['score'] or {}).get('currentScore'), 'max': (stukken['score'] or {}).get('maxScore')},
            'intune': None if stukken['devices'] is None else len(stukken['devices']),
            'deviceList': None if stukken['devices'] is None else [{'name': d.get('deviceName') or '', 'os': f"{d.get('operatingSystem') or ''} {d.get('osVersion') or ''}".strip(),
                                                                   'user': d.get('userPrincipalName') or '', 'compliance': d.get('complianceState') or '',
                                                                   'sync': str(d.get('lastSyncDateTime') or '')[:10], 'model': f"{d.get('manufacturer') or ''} {d.get('model') or ''}".strip(),
                                                                   'serial': d.get('serialNumber') or '', 'encrypted': d.get('isEncrypted'),
                                                                   'owner': d.get('managedDeviceOwnerType') or ''} for d in stukken['devices']],
            'profiles': stukken['profielen'], 'compliancePolicies': stukken['naleving'], 'apps': stukken['apps'],
            'shared': stukken['shared'], 'sites': None if stukken['sites'] is None else [_site_vorm(s) for s in stukken['sites']],
            'exchange': stukken['exo']}


def _gebruiker_vorm(u: dict, sku_naam: dict) -> dict:
    from .skus import sku_info
    lic = [sku_info(str(sku_naam.get(x.get('skuId')) or ''), 1)['name'] for x in u.get('assignedLicenses') or [] if sku_naam.get(x.get('skuId'))]
    return {'name': u.get('displayName') or '', 'upn': u.get('userPrincipalName') or '', 'title': u.get('jobTitle') or '', 'department': u.get('department') or '',
            'enabled': bool(u.get('accountEnabled')), 'licenses': lic, 'created': str(u.get('createdDateTime') or '')[:10],
            'lastSignIn': str(((u.get('signInActivity') or {}).get('lastSignInDateTime')) or '')[:10], 'synced': bool(u.get('onPremisesSyncEnabled'))}


def _groep_vorm(x: dict) -> dict:
    soort = ('Team' if 'Team' in (x.get('resourceProvisioningOptions') or []) else 'Microsoft 365-groep' if 'Unified' in (x.get('groupTypes') or [])
             else 'Distributielijst' if x.get('mailEnabled') and not x.get('securityEnabled') else 'E-mailbeveiligingsgroep' if x.get('mailEnabled')
             else 'Dynamische groep' if 'DynamicMembership' in (x.get('groupTypes') or []) else 'Beveiligingsgroep')
    return {'name': x.get('displayName') or '', 'mail': x.get('mail') or '', 'kind': soort, 'visibility': x.get('visibility') or '',
            'created': str(x.get('createdDateTime') or '')[:10], 'description': str(x.get('description') or '')[:160]}


def _site_vorm(s: dict) -> dict:
    return {'title': s.get('Title') or s.get('title') or '', 'url': s.get('Url') or s.get('url') or '', 'template': s.get('Template') or s.get('template') or '',
            'storageMb': s.get('StorageUsage') or s.get('storageUsage') or s.get('storageMB'), 'owner': s.get('OwnerEmail') or s.get('Owner') or s.get('owner') or '',
            'sharing': s.get('SharingCapability') if s.get('SharingCapability') is not None else s.get('sharing'),
            'modified': str(s.get('LastContentModifiedDate') or s.get('modified') or '')[:10]}


def _ca_vorm(p: dict) -> dict:
    """Voorwaardelijke toegang in gewone taal: voor wie, welke apps, wat er gebeurt."""
    cond = p.get('conditions') or {}
    us, apps = cond.get('users') or {}, cond.get('applications') or {}
    wie = ('alle gebruikers' if 'All' in (us.get('includeUsers') or []) else
           ', '.join(filter(None, [f"{len(us.get('includeUsers') or [])} gebruiker(s)" if us.get('includeUsers') else '',
                                   f"{len(us.get('includeGroups') or [])} groep(en)" if us.get('includeGroups') else '',
                                   f"{len(us.get('includeRoles') or [])} beheerrol(len)" if us.get('includeRoles') else ''])) or 'niemand')
    uit = sum(len(us.get(k) or []) for k in ('excludeUsers', 'excludeGroups', 'excludeRoles'))
    wat = ('alle apps' if 'All' in (apps.get('includeApplications') or []) else 'Office 365' if 'Office365' in (apps.get('includeApplications') or [])
           else 'beheerportals' if 'MicrosoftAdminPortals' in (apps.get('includeApplications') or []) else
           f"{len(apps.get('includeApplications') or [])} app(s)" if apps.get('includeApplications') else 'gebruikersacties')
    gc = p.get('grantControls') or {}
    eisen = {'mfa': 'MFA', 'compliantDevice': 'apparaat voldoet (Intune)', 'domainJoinedDevice': 'hybride apparaat', 'block': 'blokkeren',
             'approvedApplication': 'goedgekeurde app', 'compliantApplication': 'app-beveiliging', 'passwordChange': 'wachtwoord wijzigen'}
    actie = ' / '.join(eisen.get(x, x) for x in gc.get('builtInControls') or []) or ('authenticatiesterkte' if gc.get('authenticationStrength') else '')
    extra = []
    if cond.get('locations'):
        extra.append('locaties')
    if (cond.get('platforms') or {}).get('includePlatforms'):
        extra.append('platforms: ' + ', '.join((cond['platforms'].get('includePlatforms') or [])))
    if cond.get('clientAppTypes') and cond['clientAppTypes'] != ['all']:
        extra.append('clients: ' + ', '.join(cond['clientAppTypes']))
    return {'name': p.get('displayName'), 'state': p.get('state'), 'who': wie + (f' (uitgezonderd: {uit})' if uit else ''), 'apps': wat,
            'action': actie or '-', 'operator': gc.get('operator') or '', 'conditions': '; '.join(extra)}


_STAAT = {'enabled': 'aan', 'disabled': 'uit', 'enabledForReportingButNotEnforced': 'alleen rapporteren'}


def _tekst_m365(f: dict) -> str:
    r = ["# Tenant", f"- Naam: {f['tenant']}", f"- Tenant-ID: {f['tenantId']}"]
    if f.get('created'):
        r.append(f"- Aangemaakt: {f['created']}")
    if f.get('users') is not None:
        r.append(f"- Actieve gebruikers: {f['users']}")
    r += ['', '# Domeinen'] + [f"- {d['name']}{' (standaard)' if d['default'] else ''}{'' if d['verified'] else ' (niet geverifieerd)'}"
                               + (' - federatief' if str(d.get('auth') or '').lower() == 'federated' else '') for d in f['domains']]
    r += ['', '# Licenties'] + [f"- {x['sku']}: {x['used']} van {x['total']} in gebruik" for x in sorted(f['licenses'], key=lambda x: str(x['sku']))]
    r += ['', '# Beveiliging']
    if f.get('globalAdmins') is not None:
        r.append(f"- Global Administrators: {f['globalAdmins']}")
    if f.get('securityDefaults') is not None:
        r.append(f"- Security Defaults: {'aan' if f['securityDefaults'] else 'uit'}")
    if f.get('ca') is not None:
        r.append(f"- Voorwaardelijke toegang: {len(f['ca'])} beleidsregel(s)")
        r += [f"- {p['name']}: {_STAAT.get(p['state'], p['state'])}" for p in f['ca']]
    if f.get('intune') is not None:
        r.append(f"- Apparaten in Intune: {f['intune']}")
    return '\n'.join(r)


def _tekst_werkplekken(devs: list[dict]) -> str:
    srv = [d for d in devs if re.search(r'server', f"{d.get('type')} {d.get('os')}", re.I)]
    wp = [d for d in devs if d not in srv]
    regel = lambda d: (f"- {d['name']}: {d.get('os') or 'onbekend besturingssysteem'}" + (f", gebruiker {d['user']}" if d.get('user') else '')  # noqa: E731
                       + (f", IP {d['ip']}" if d.get('ip') else '') + (f", laatst gezien {d['lastSeen']}" if d.get('lastSeen') else '')
                       + (f", {d['description']}" if d.get('description') else ''))
    r = ['# Samenvatting', f'- Servers: {len(srv)}', f'- Werkplekken en overige apparaten: {len(wp)}',
         f"- Online op het moment van bijwerken: {sum(1 for d in devs if d.get('online'))}"]
    if srv:
        r += ['', '# Servers'] + [regel(d) for d in sorted(srv, key=lambda d: d['name'].lower())]
    if wp:
        r += ['', '# Werkplekken'] + [regel(d) for d in sorted(wp, key=lambda d: d['name'].lower())]
    return '\n'.join(r)


_BK = {'ok': 'in orde', 'warn': 'aandacht', 'err': 'mislukt', 'unknown': 'onbekend', 'paused': 'gepauzeerd'}


def _tekst_backup(items: list[dict]) -> str:
    per: dict = {}
    for it in items:
        per.setdefault(it.get('source') or 'Back-up', []).append(it)
    r = ['# Samenvatting', f'- Onderdelen met back-up: {len(items)}', f"- In orde: {sum(1 for x in items if x.get('status') == 'ok')}",
         f"- Aandacht of mislukt: {sum(1 for x in items if x.get('status') in ('warn', 'err'))}"]
    for bron, lijst in sorted(per.items()):
        r += ['', f'# {bron}'] + [f"- {x.get('name') or 'onbekend'}: {_BK.get(x.get('status'), x.get('status') or '')}"
                                  + (f", laatste back-up {str(x['last'])[:16].replace('T', ' ')}" if x.get('last') else '') + (f" ({x['message']})" if x.get('message') else '')
                                  for x in sorted(lijst, key=lambda x: str(x.get('name') or '').lower())]
    r += ['', '# Herstel', '- Herstel aanvragen via de servicedesk; de back-upstatus wordt dagelijks gecontroleerd.']
    return '\n'.join(r)


def _tekst_contacten(lijst: list[dict]) -> str:
    r = ['# Contactpersonen'] + [f"- {x['name']}" + (f" ({x['title']})" if x.get('title') else '') + (f", {x['email']}" if x.get('email') else '')
                                 + (f", {x['phone']}" if x.get('phone') else '') for x in lijst]
    return '\n'.join(r)


def _opbouwen(c: Ctx, o: dict, soort: str) -> str:
    """HTML van het automatische document (v2.116.3: kopblok, tegels, tabellen; h_dochtml)."""
    from . import h_dochtml as DH
    bed = _bedrijf(o['name'])
    if soort == 'm365':
        return DH.m365(_m365_vast(c, bed['id'] if bed else None, o['name']), o['name'])
    if soort == 'werkplekken':
        devs = API['rmm.siteapparaten'](c, {'companyId': bed['id'] if bed else None, 'companyName': o['name']}).get('devices') or []
        if not devs:
            raise ApiFout('Geen apparaten gevonden in Datto RMM voor deze klant.')
        return DH.werkplekken(devs, o['name'])
    if soort == 'backup':
        from .h_rmm import zelfde_naam
        einde = time.monotonic() + 60
        while True:   # het overzicht kan nog bezig zijn met ophalen: even wachten in plaats van een fout
            r = API['bk.overzicht'](c, {})
            k = next((x for x in r.get('customers') or [] if zelfde_naam(o['name'], x['name'])), None)
            if k or not r.get('busy') or time.monotonic() > einde:
                break
            time.sleep(1)
        if not k:
            raise ApiFout('Geen back-up gevonden voor deze klant in het back-upoverzicht' + (' (wordt nog opgehaald, probeer het zo opnieuw)' if r.get('busy') else '') + '.')
        return DH.backup(k['items'], o['name'])
    if soort == 'contacten':
        if not bed:
            raise ApiFout('Geen Autotask-bedrijf met deze naam gevonden.')
        d = _detail(c, bed['id'])
        lijst = [x for x in d.get('contacts') or [] if x.get('active')]
        if not lijst:
            raise ApiFout('Geen actieve contactpersonen in Autotask.')
        return DH.contacten(lijst, o['name'], d.get('company'))
    if soort == 'netwerk':
        # v2.127.1: elke bron los (een bron die faalt of ontbreekt houdt de rest niet tegen) en UniFi erbij als de klant dat heeft
        from .h_unifi import voor_documentatie

        def los(naam, fn, standaard):
            try:
                return fn()
            except Exception as e:  # noqa: BLE001
                log.info('Netwerkdocumentatie %s: %s niet beschikbaar: %s', o['name'], naam, e)
                return standaard
        devs = los('Datto RMM', lambda: API['rmm.siteapparaten'](c, {'companyId': bed['id'] if bed else None, 'companyName': o['name']}).get('devices') or [], [])
        doms = los('domeinen', lambda: _domeinen(c, bed, o['name']), [])
        configs = los('IT Glue-configuraties', lambda: _org_gegevens(o['id']).get('configurations') or [], [])
        unifi = voor_documentatie(c, bed['id'] if bed else None, o['name'])
        from .h_pfsense import voor_documentatie as pf_doc
        pfs = pf_doc(bed['id'] if bed else None, o['name'])
        if not devs and not doms and not configs and not unifi:   # alleen een pfSense is geen reden voor een nieuw document
            raise ApiFout('Geen netwerkgegevens (geen UniFi, Datto-apparaten, domeinen of configuraties).')
        return DH.netwerk(o['name'], devs, los('DNS', lambda: _dns_info(doms), []), configs, unifi, pfs)
    if soort == 'toegang':
        try:
            f = _m365_vast(c, bed['id'] if bed else None, o['name'])
        except ApiFout as e:
            log.info('Toegang %s: Microsoft 365 niet: %s', o['name'], e)
            f = None
        ww = (_org_gegevens(o['id']).get('counts') or {}).get('passwords')
        if f is None and ww is None:
            raise ApiFout('Geen toegangsgegevens (geen Microsoft 365 en geen IT Glue-wachtwoorden).')
        return DH.toegang(o['name'], f, ww)
    if soort == 'procedures':
        if not bed:
            raise ApiFout('Geen Autotask-bedrijf met deze naam gevonden.')
        from .h_afvinklijst import NIEUW, UIT
        k = _detail(c, bed['id']).get('contracts') or []
        for x in k:
            if x.get('active'):
                try:
                    x['services'] = API['bd.contract'](c, {'id': x['id']}).get('services') or []
                except Exception as e:  # noqa: BLE001
                    log.info('Contract %s: %s', x['id'], e)
        try:   # wat er in de contractdocumenten (SLA, verwerkersovereenkomst, NDA) is afgesproken
            from .h_contractdocs import afspraken
            af = afspraken(int(bed['id']))
        except Exception as e:  # noqa: BLE001 - documentatie gaat ook zonder
            log.info('Afspraken %s: contractdocumenten niet gelezen: %s', o['name'], e)
            af = None
        return DH.procedures(o['name'], k, [t for _, t in NIEUW], [t for _, t in UIT], af)
    if soort == 'servicedesk':
        if not bed:
            raise ApiFout('Geen Autotask-bedrijf met deze naam gevonden.')
        from . import h_itglue as IG
        tickets = API['bd.tickets'](c, {'id': bed['id'], 'status': 'alle', 'dagen': 365}).get('tickets') or []
        kennis = [x for x in IG._INDEX.get('docs') or [] if str(x.get('orgId')) == str(o['id'])
                  and re.search(r'werkinstructie|procedure|kennis|how.?to|handleiding|kb\b|faq|runbook|document', str(x.get('type') or ''), re.I)
                  and not str(x.get('title') or '').startswith(tuple(AUTO.values()))]
        if not tickets and not kennis:
            raise ApiFout('Geen tickets of werkinstructies voor deze klant.')
        return DH.servicedesk(o['name'], tickets, kennis)
    raise ApiFout('Onbekende soort.')


def _detail(c: Ctx, cid) -> dict:
    k = ('detail', cid)
    item = _CACHE.get(k)
    if item and time.time() - item[0] < 300:
        return item[1]
    d = API['bd.detail'](c, {'id': cid})
    _CACHE[k] = (time.time(), d)
    return d


def _org_gegevens(org_id) -> dict:
    k = ('orgdata', org_id)
    item = _CACHE.get(k)
    if item and time.time() - item[0] < 600:
        return item[1]
    try:
        d = ophalen_org(org_id)
    except Exception as e:  # noqa: BLE001
        log.info('IT Glue-organisatie %s: %s', org_id, e)
        d = {}
    _CACHE[k] = (time.time(), d)
    return d


def _m365_vast(c: Ctx, cid, naam: str) -> dict:
    """m365_feiten 10 min onthouden (Microsoft 365-omgeving en Beheeraccounts gebruiken dezelfde feiten)."""
    k = ('m365', naam.lower())
    item = _CACHE.get(k)
    if item and time.time() - item[0] < 600:
        return item[1]
    f = m365_feiten(c, cid, naam)
    _CACHE[k] = (time.time(), f)
    return f


_ALGEMEEN = re.compile(r'^(gmail|googlemail|hotmail|outlook|live|msn|icloud|me|yahoo|ziggo|kpnmail|kpnplanet|planet|home|xs4all|hetnet|chello|casema|onsbrabantnet)\.', re.I)


def _domeinen(c: Ctx, bed: dict | None, naam: str) -> list[str]:
    """Domeinen van de klant: Microsoft 365 (als bekend), anders e-maildomeinen van de contactpersonen en de website."""
    uit: list[str] = []
    try:
        f = _CACHE.get(('m365', naam.lower()))
        if f:
            uit = [d['name'] for d in f[1].get('domains') or [] if d.get('verified') and not str(d['name']).endswith('.onmicrosoft.com')]
    except Exception:  # noqa: BLE001
        uit = []
    if not uit and bed:
        try:
            d = _detail(c, bed['id'])
            for x in d.get('contacts') or []:
                m = str(x.get('emailAddress') or '').split('@')[-1].lower().strip()
                if '.' in m and not _ALGEMEEN.match(m) and m not in uit:
                    uit.append(m)
            w = re.sub(r'^https?://|^www\.|/.*$', '', str((d.get('company') or {}).get('webAddress') or '').strip().lower())
            if '.' in w and w not in uit:
                uit.append(w)
        except Exception as e:  # noqa: BLE001
            log.info('Domeinen %s: %s', naam, e)
    return uit[:10]


def _dns_info(doms: list[str]) -> list[dict]:
    from .clients import parallel
    from .h_domeinen import _dns

    def een(d):
        r = parallel({'ns': lambda: _dns(d, 'NS'), 'mx': lambda: _dns(d, 'MX'), 'txt': lambda: _dns(d, 'TXT'),
                      'dmarc': lambda: _dns(f'_dmarc.{d}', 'TXT'), 'ad': lambda: _dns(f'autodiscover.{d}', 'CNAME')})
        if any(r.get(k) == ['?'] or isinstance(r.get(k), Exception) for k in r):
            raise ApiFout('DNS kon niet worden opgevraagd.')   # anders staat er 'geen SPF' of 'geen DMARC' in IT Glue terwijl we het niet weten
        lijst = lambda k: r[k] if isinstance(r.get(k), list) else []  # noqa: E731
        return {'domain': d, 'ns': lijst('ns'), 'mx': lijst('mx'), 'spf': next((x for x in lijst('txt') if x.lower().startswith('v=spf1')), ''),
                'dmarc': next((x for x in lijst('dmarc') if x.lower().startswith('v=dmarc1')), ''), 'autodiscover': ', '.join(lijst('ad'))}
    return [een(d) for d in doms]


def _auto_zet(org_id, soort: str, doc_id):
    """Onthouden welk IT Glue-document bij dit onderdeel hoort; geeft het vorige id terug."""
    from .h_afwijkingen import muteer

    def doe(d):
        e = d.setdefault(str(org_id), {})
        oud, e[soort] = e.get(soort), doc_id
        return oud
    return muteer('doc-auto', doe)


def maak_auto(c: Ctx, o: dict, soort: str) -> dict:
    from . import h_itglue as IG
    from .h_documentatie import _doc_type
    inhoud = _opbouwen(c, o, soort)
    nu = datetime.now().strftime('%d-%m-%Y %H:%M')
    titel = f"{AUTO[soort]} - {o['name']}"
    # v2.116: als document in de vaste map van de klant (1. Microsoft 365-omgeving, ...); kent IT Glue geen mappen, dan zoals vroeger
    from . import h_itgluemap as MAP
    try:
        r = MAP.bewaar(o['id'], soort, f'auto:{soort}', titel, inhoud)
        with _lock:
            oud = _auto_zet(o['id'], soort, f"d{r['id']}")
        if oud and oud != f"d{r['id']}":
            MAP.archiveer_asset(oud)
        return {'kind': soort, 'title': titel, 'id': f"d{r['id']}", 'url': r['url'], 'folder': r['folder']}
    except MAP.MapNiet:
        pass
    traits = {'titel': titel[:250], 'soort': f'Automatisch: {AUTO[soort]}', 'inhoud': inhoud, 'gekoppeld-aan': '', 'bijgewerkt': nu}
    with _lock:
        d = GEDEELD.lees_json('doc-auto', 0)
    bestaand = (d.get(str(o['id'])) or {}).get(soort)
    if bestaand and str(bestaand).startswith('d'):
        bestaand = None
    url, aid = '', bestaand
    if bestaand:
        try:
            r = IG._req('PATCH', f'/flexible_assets/{bestaand}', body={'data': {'type': 'flexible-assets', 'attributes': {'traits': traits}}})
            url = ((r.get('data') or {}).get('attributes') or {}).get('resource-url') or ''
        except ApiFout as e:
            if getattr(e, 'status', 0) == 404 or 'not found' in str(e).lower():
                bestaand = None   # weggehaald in IT Glue: opnieuw aanmaken
            else:
                raise
    if not bestaand:
        r = IG._req('POST', '/flexible_assets', body={'data': {'type': 'flexible-assets', 'attributes': {
            'organization-id': o['id'], 'flexible-asset-type-id': _doc_type(), 'traits': traits}}})
        aid = (r.get('data') or {}).get('id')
        url = ((r.get('data') or {}).get('attributes') or {}).get('resource-url') or ''
        with _lock:
            _auto_zet(o['id'], soort, aid)
    return {'kind': soort, 'title': titel, 'id': aid, 'url': url}


@api('doc.auto')
def doc_auto(c: Ctx, b: dict) -> dict:
    from . import h_itglue as IG
    _zet_auth(c)
    o = _org(str(b.get('org') or ''))
    soorten = [s for s in b.get('kinds') or list(AUTO) if s in AUTO]
    gedaan, fouten = [], []
    for s in soorten:
        try:
            gedaan.append(maak_auto(c, o, s))
        except Exception as e:  # noqa: BLE001
            fouten.append({'kind': s, 'title': AUTO[s], 'error': str(e)[:200]})
    if gedaan:
        c.L(f"IT Glue bij {o['name']}: {', '.join(x['title'].split(' - ')[0] for x in gedaan)} automatisch bijgewerkt.")
        with IG._lock:
            IG._INDEX['t'] = time.time() - IG.INDEX_VERS - 1 if IG._INDEX['t'] else 0
        IG.index_achtergrond()
    _CACHE.pop(('dossier', o['id']), None)
    return {'done': gedaan, 'errors': fouten}


_JOB: dict = {'bezig': False, 'klaar': 0, 'totaal': 0, 'fouten': [], 'eind': ''}


def actieve_orgs() -> list[dict]:
    """Alle actieve IT Glue-organisaties (de klanten die Autotask doorsynchroniseert)."""
    from . import h_itglue as IG
    return [o for o in IG.orgs_snel() if o.get('name')   # ook als de kennisindex nog geladen wordt
            and not re.search(r'inactie?f|inactive', str(o.get('status') or ''), re.I)]


# Geen gegevens in de app voor dit onderdeel = overslaan (geen fout): klant zonder GDAP, zonder Datto-site, zonder back-up of contactpersonen
_GEEN_DATA = re.compile(r'^(geen |.* staat niet in microsoft 365|onbekende soort)', re.I)


@api('doc.auto.alle')
def doc_auto_alle(c: Ctx, b: dict) -> dict:
    """Automatische documenten (Microsoft 365, werkplekken, back-up, contactpersonen) op de achtergrond bijwerken.
    alle=True (ook dagelijks automatisch): bij elke actieve klant elk onderdeel waarvoor de app gegevens heeft; anders alleen wat er al is."""
    _zet_auth(c)
    if _JOB['bezig']:
        return dict(_JOB)
    d = GEDEELD.lees_json('doc-auto', 0)
    if b.get('alle'):
        werk = [(o, list(AUTO)) for o in actieve_orgs()]
    else:
        orgs = {str(o['id']): o for o in actieve_orgs()}
        werk = [(orgs[k], list(v)) for k, v in d.items() if k in orgs and v]
    _JOB.update(bezig=True, klaar=0, totaal=len(werk), fouten=[], eind='', gemaakt=0, overgeslagen=0)

    def run():
        try:
            for o, soorten in werk:
                for s in soorten:
                    try:
                        maak_auto(c, o, s)
                        _JOB['gemaakt'] += 1
                    except ApiFout as e:
                        if _GEEN_DATA.search(str(e)):
                            _JOB['overgeslagen'] += 1
                        else:
                            _JOB['fouten'].append(f"{o['name']} - {AUTO.get(s, s)}: {str(e)[:120]}")
                    except Exception as e:  # noqa: BLE001
                        _JOB['fouten'].append(f"{o['name']} - {AUTO.get(s, s)}: {str(e)[:120]}")
                _JOB['klaar'] += 1
        finally:
            _JOB.update(bezig=False, eind=datetime.now().strftime('%H:%M'), fouten=_JOB['fouten'][:100])
            log.info('Automatische documenten: %d klanten, %d documenten bijgewerkt, %d overgeslagen (geen gegevens), %d fouten',
                     _JOB['klaar'], _JOB['gemaakt'], _JOB['overgeslagen'], len(_JOB['fouten']))
    threading.Thread(target=achtergrond_fn(run), daemon=True, name='doc-auto').start()
    c.L(f"Automatische documenten bijwerken gestart voor {len(werk)} klant(en){' (alle klanten)' if b.get('alle') else ''}.")
    return dict(_JOB)


def _org_van(klant: str) -> dict | None:
    """Organisatie bij een klantnaam, ook bij een andere schrijfwijze, maar alleen als er precies een past."""
    from . import h_itglue as IG
    from .h_rmm import zelfde_naam
    o = IG._organisatie(klant)
    if o or IG._kandidaten(klant):
        return o
    l = [x for x in actieve_orgs() if zelfde_naam(klant, x['name'])]
    return l[0] if len(l) == 1 else None


def na_wijziging(c: Ctx, klant: str, soort: str) -> None:
    """Na een wijziging in de app (bijv. contactpersoon of primaire contactpersoon) het automatische document van die klant
    direct op de achtergrond bijwerken (vervangt de inhoud van hetzelfde document). Fouten alleen in het logboek."""
    if soort not in AUTO or not klant:
        return

    def run():
        from . import h_itglue as IG
        try:
            if IG._sleutel() is None:
                return
            o = _org_van(klant)
            if not o:
                log.info('Documentatie bijwerken na wijziging: geen IT Glue-organisatie voor %s', klant)
                return
            time.sleep(3)   # Autotask even de tijd geven
            maak_auto(c, o, soort)
            log.info('IT Glue: %s van %s bijgewerkt na een wijziging in de app', AUTO[soort], o['name'])
        except Exception as e:  # noqa: BLE001
            log.info('Documentatie bijwerken na wijziging (%s, %s): %s', klant, soort, e)
    threading.Thread(target=achtergrond_fn(run), daemon=True, name='doc-na-wijziging').start()


def bijwerken_als_bestaat(c: Ctx, klant: str, soort: str, klaar=None) -> None:
    """v2.129.0: het automatische document bijwerken, maar alleen als de klant het in IT Glue al heeft (nooit aanmaken). klaar(gelukt)."""
    def run():
        from . import h_itglue as IG
        ok = False
        try:
            if IG._sleutel() is None:
                return
            o = _org_van(klant)
            if not o or not (GEDEELD.lees_json('doc-auto', 0).get(str(o['id'])) or {}).get(soort):
                log.info('%s van %s niet bijgewerkt: de klant heeft dit document niet in IT Glue', AUTO.get(soort, soort), klant)
                return
            maak_auto(c, o, soort)
            ok = True
            log.info('IT Glue: %s van %s bijgewerkt na een wijziging in het netwerk', AUTO[soort], o['name'])
        except Exception as e:  # noqa: BLE001
            log.info('Documentatie bijwerken (%s, %s): %s', klant, soort, e)
        finally:
            if klaar:
                try:
                    klaar(ok)
                except Exception as e:  # noqa: BLE001
                    log.info('Documentatie bijwerken, afronden: %s', e)
    threading.Thread(target=achtergrond_fn(run), daemon=True, name='doc-als-bestaat').start()


_SCORE_JOB = {'bezig': False, 'klaar': 0, 'totaal': 0, 'fouten': [], 'eind': ''}


def _score_bewaren(uit: dict, gevraagd: str = '') -> None:
    """Uitkomst van een klantdossier gedeeld onthouden (overzicht per klant in de klantenlijst, ook voor collega's)."""
    try:
        with _lock:
            d = GEDEELD.lees_json('doc-scores', 0)
            e = {'score': uit['score'], 'have': sum(1 for x in uit['basis'] if x['present']), 'total': len(uit['basis']),
                             'missing': [x['label'] for x in uit['basis'] if not x['present']], 'stale': len(uit['stale']),
                             'at': datetime.now().strftime('%Y-%m-%d %H:%M')}
            for n in {uit['org'], gevraagd} - {''}:   # naam in de lijst kan net anders zijn dan de IT Glue-organisatie
                d[n] = e
            GEDEELD.schrijf_raw('doc-scores', d)
    except Exception as e:  # noqa: BLE001
        log.info('Dossierscore bewaren (%s): %s', uit.get('org'), e)


@api('doc.oporde')
def doc_oporde(c: Ctx, b: dict) -> dict:
    """Per klant hoe de documentatie op orde is: de score van het laatst berekende klantdossier (gedeeld)."""
    from . import h_itgluemap as MAP
    MAP.auto_alle(c)   # eens per dag de vaste mappen bij elke klant (achtergrond)
    return {'orgs': GEDEELD.lees_json('doc-scores', 300), 'job': dict(_SCORE_JOB), 'folders': {k: MAP._JOB.get(k) for k in ('bezig', 'klaar', 'totaal', 'eind')}}


@api('doc.oporde.alle')
def doc_oporde_alle(c: Ctx, b: dict) -> dict:
    """Klantdossier van alle klanten doorrekenen (achtergrond, 3 tegelijk), zodat de lijst bij elke klant de score toont."""
    from . import h_itglue as IG
    from .clients import Draden
    _zet_auth(c)
    if _SCORE_JOB['bezig']:
        return dict(_SCORE_JOB)
    namen = [str(x) for x in b.get('orgs') or []] or sorted({d['org'] for d in IG._INDEX.get('docs') or [] if d.get('org')})   # = de klantenlijst in Documentatie
    _SCORE_JOB.update(bezig=True, klaar=0, totaal=len(namen), fouten=[], eind='')

    def een(naam):
        try:
            API['doc.dossier'](c, {'org': naam, 'fresh': True})
        except Exception as e:  # noqa: BLE001
            _SCORE_JOB['fouten'].append(f'{naam}: {str(e)[:120]}')
        _SCORE_JOB['klaar'] += 1

    def run():
        try:
            with Draden(max_workers=3) as ex:
                list(ex.map(een, namen))
        finally:
            _SCORE_JOB.update(bezig=False, eind=datetime.now().strftime('%H:%M'))
            log.info('Klantdossiers: %d klanten doorgerekend, %d fouten', _SCORE_JOB['klaar'], len(_SCORE_JOB['fouten']))
    threading.Thread(target=achtergrond_fn(run), daemon=True, name='doc-scores').start()
    c.L(f'Klantdossiers doorrekenen gestart voor {len(namen)} klant(en).')
    return dict(_SCORE_JOB)


@api('doc.auto.status')
def doc_auto_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    d = GEDEELD.lees_json('doc-auto', 300)
    return {**_JOB, 'orgs': len([k for k, v in d.items() if v])}


# ---------------------------------------------------------------- Verloopt binnenkort
@api('doc.verloopt')
def doc_verloopt(c: Ctx, b: dict) -> dict:
    from . import h_itglue as IG
    _zet_auth(c)
    if IG._sleutel() is None:
        return {'configured': False, 'items': []}
    item = _CACHE.get('verloop')
    if not item or time.time() - item[0] > 1800 or b.get('fresh'):
        item = (time.time(), ophalen_verloop())
        _CACHE['verloop'] = item
    dagen = int(b.get('days') or 90)
    org = str(b.get('org') or '')
    from .h_rmm import zelfde_naam
    uit = []
    for x in item[1]:
        if org and x['org'] != org and not zelfde_naam(org, x['org'] or ''):
            continue
        nog = -(_dagen(x['date']) or 0) if x['date'] else None
        if nog is None or nog > dagen or nog < -60:
            continue
        uit.append({**x, 'left': nog})
    uit.sort(key=lambda x: x['left'])
    bedrijven = {}
    for n in {x['org'] for x in uit[:300]}:
        bed = _bedrijf(n)
        if bed:
            bedrijven[n] = bed
    for x in uit:
        x['company'] = bedrijven.get(x['org'])
    return {'configured': True, 'items': uit[:500], 'at': datetime.fromtimestamp(item[0]).strftime('%H:%M'),
            'expired': sum(1 for x in uit if x['left'] < 0), 'soon': sum(1 for x in uit if 0 <= x['left'] <= 30)}


# ---------------------------------------------------------------- Vraag de documentatie
VRAAG_SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['gevonden', 'antwoord', 'bronnen'], 'properties': {
    'gevonden': {'type': 'boolean', 'description': 'Staat het antwoord (deels) in de documenten?'},
    'antwoord': {'type': 'string', 'description': 'Antwoord in het Nederlands, kort en concreet, alleen uit de documenten. Stappen als lijst met -.'},
    'bronnen': {'type': 'array', 'items': {'type': 'integer'}, 'description': 'Nummers van de gebruikte documenten.'}}}


def _rangschik(q: str, docs: list[dict], n: int = 6) -> list[tuple[float, dict]]:
    from . import h_itglue as IG
    ws = set(IG.woorden(q))
    if not ws:
        return []
    df = IG._INDEX.get('df') or {}
    tot = max(1, len(IG._INDEX.get('docs') or []))
    import math
    uit = []
    for d in docs:
        w = d.get('w') or set(IG.woorden(f"{d['title']} {d['text']}"))
        wt = d.get('wt') or set(IG.woorden(d['title']))
        s = sum(math.log(1 + tot / (1 + df.get(x, 0))) * (2.5 if x in wt else 1) for x in ws if x in w)
        if s > 0:
            uit.append((s, d))
    uit.sort(key=lambda x: -x[0])
    return uit[:n]


@api('doc.vraag')
def doc_vraag(c: Ctx, b: dict) -> dict:
    from . import h_advies as AD
    from . import h_docweergave as DW
    from . import h_itglue as IG
    from .h_documentatie import _document_inhoud
    _zet_auth(c)
    q = str(b.get('q') or '').strip()
    if len(q) < 4:
        raise ApiFout('Stel een vraag.')
    if IG._sleutel() is None:
        raise ApiFout('IT Glue is nog niet gekoppeld.')
    if not IG.index_achtergrond():   # nog geen kennis in het geheugen (net gestart): dat is iets anders dan 'niets gevonden'
        return {'answer': '', 'found': False, 'sources': [], 'ai': False, 'loading': True}
    org = str(b.get('org') or '')
    intern = lambda n: not n or re.search(r'justdata', n, re.I)  # noqa: E731 - interne kennis telt altijd mee
    docs = [d for d in IG._INDEX.get('docs') or [] if not org or d['org'] == org or intern(d['org'])]
    top = _rangschik(q, docs)
    bronnen = []
    for i, (s, d) in enumerate(top, 1):
        tekst = d['text']
        if str(d['id']).startswith('d'):
            try:
                tekst = DW.tekst(_document_inhoud(d)) or tekst
            except Exception:  # noqa: BLE001
                pass
        tekst = re.sub(r'(?i)(wachtwoord|password|passwd|pwd)\s*[:=]\s*\S+', r'\1: [weggelaten]', tekst)
        bronnen.append({'n': i, 'id': d['id'], 'title': d['title'], 'org': d['org'], 'type': d['type'], 'url': d['url'], 'updated': d.get('updated') or '',
                        'text': tekst[:9000], 'snippet': re.sub(r'\s+', ' ', tekst)[:220]})
    vorm = lambda x: {k: x[k] for k in ('n', 'id', 'title', 'org', 'type', 'url', 'updated', 'snippet')}  # noqa: E731
    if not bronnen:
        return {'answer': '', 'found': False, 'sources': [], 'ai': False}
    if not AD.beschikbaar():
        return {'answer': '', 'found': True, 'sources': [vorm(x) for x in bronnen], 'ai': False}
    prompt = (f"Vraag van een servicedeskmedewerker{f' over klant {org}' if org else ''}:\n{AD.schoon(q, 500)}\n\nDocumenten uit IT Glue:\n"
              + '\n\n'.join(f"[{x['n']}] {x['title']} ({x['org'] or 'intern'}, bijgewerkt {x['updated']})\n{AD.schoon(x['text'], 9000)}" for x in bronnen)
              + '\n\nBeantwoord de vraag ALLEEN met wat in deze documenten staat en noem de nummers van de gebruikte documenten. '
                'Staat het er niet in, zeg dat dan (gevonden = false) en verzin niets. Noem nooit wachtwoorden. '
                'Zeg erbij als een document ouder dan een jaar is en de informatie dus mogelijk niet meer klopt.')
    a = AD._vraag(prompt, VRAAG_SCHEMA, 'low', 3000)
    gebruikt = [x for x in bronnen if x['n'] in (a.get('bronnen') or [])] or bronnen[:3]
    c.L(f"Vraag aan de documentatie{f' van {org}' if org else ''}: {q[:80]}")
    return {'answer': a.get('antwoord') or '', 'found': bool(a.get('gevonden')), 'sources': [vorm(x) for x in gebruikt],
            'other': [vorm(x) for x in bronnen if x not in gebruikt], 'ai': True}
