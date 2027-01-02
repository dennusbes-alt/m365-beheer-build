"""Testgegevens voor de interface (start met --mock). Maakt geen verbinding met Microsoft."""
from __future__ import annotations

import functools
import time
import uuid
from types import SimpleNamespace

from .context import API, Ctx
from .h_sessie import AGENDA_ROLLEN

KLANTEN = [
    {'id': 'home-0000', 'name': 'Justdata BV', 'domain': 'justdata.nl', 'roles': [], 'end': '', 'days': None, 'missing': [], 'own': True},
    {'id': 't-1111', 'name': 'Bakkerij De Korenaar', 'domain': 'korenaar.test', 'roles': ['Exchange Administrator', 'Intune Administrator', 'License Administrator', 'User Administrator', 'Authentication Administrator'], 'end': '2027-05-01', 'days': 157, 'missing': [], 'own': False},
    {'id': 't-2222', 'name': 'Incassobureau Noord', 'domain': 'incasso-noord.nl', 'roles': ['Global Administrator'], 'end': '2026-12-10', 'days': 15, 'missing': [], 'own': False},
    {'id': 't-3333', 'name': 'Tandartspraktijk Smit', 'domain': 'smit-tandarts.nl', 'roles': ['User Administrator', 'Global Reader'], 'end': '2027-09-30', 'days': 309, 'missing': ['Licenties', 'Exchange', 'Apparaten', 'MFA'], 'own': False},
    {'id': 't-4444', 'name': 'Advocatenkantoor De Wit', 'domain': 'dewit-advocaten.nl', 'roles': [], 'end': '', 'days': None, 'missing': [], 'own': False,
     'access': False, 'fixable': False, 'pending': {'status': 'approvalPending', 'text': 'wacht op goedkeuring door de klant', 'name': 'Justdata 2026',
                                                     'link': 'https://admin.microsoft.com/AdminPortal/Home#/partners/invitation/granularAdminRelationships/abc-123'}},
    {'id': 't-6666', 'name': 'Installatiebedrijf Bos', 'domain': 'bos-installatie.nl', 'roles': ['Exchange Administrator', 'License Administrator', 'User Administrator'], 'end': '2027-06-01', 'days': 188, 'missing': [], 'own': False},
    {'id': 't-5555', 'name': 'Adviesbureau Meijer', 'domain': 'meijer-advies.nl', 'roles': [], 'end': '', 'days': None, 'missing': [], 'own': False, 'access': False, 'fixable': True},
]
SKUS = [
    {'id': 'sku-bp', 'part': 'SPB', 'name': 'Microsoft 365 Business Premium', 'desc': 'Business Standard plus beveiliging en apparaatbeheer (Intune, Defender).', 'kind': 'betaald', 'total': 25, 'used': 22, 'free': 3, 'status': 'Enabled', 'mailbox': True},
    {'id': 'sku-bs', 'part': 'O365_BUSINESS_PREMIUM', 'name': 'Microsoft 365 Business Standard', 'desc': "Mail, Teams, OneDrive en Office-programma's (Word, Excel) op de pc.", 'kind': 'betaald', 'total': 4, 'used': 5, 'free': -1, 'status': 'Warning', 'warning': 1, 'mailbox': True},
    {'id': 'sku-ex', 'part': 'EXCHANGESTANDARD', 'name': 'Exchange Online (Plan 1)', 'desc': 'Alleen een mailbox van 50 GB.', 'kind': 'betaald', 'total': 2, 'used': 3, 'free': -1, 'status': 'Enabled', 'mailbox': True},
    {'id': 'sku-cpc', 'part': 'CPC_E_8C_32GB_512GB', 'name': 'Windows 365 Enterprise 8 vCPU (Cloud PC)', 'desc': 'Cloud PC, zonder postvak.', 'kind': 'betaald', 'total': 2, 'used': 1, 'free': 1, 'status': 'Enabled', 'mailbox': False},
    {'id': 'sku-pa', 'part': 'FLOW_FREE', 'name': 'Power Automate (gratis)', 'desc': 'Gratis versie voor automatische werkstromen.', 'kind': 'gratis', 'total': 10000, 'used': 4, 'free': 9996, 'status': 'Enabled', 'mailbox': False},
]
NAMEN = ['Anna de Vries', 'Bram Jansen', 'Chantal Bakker', 'Daan Visser', 'Eva Smit', 'Finn Meijer', 'Gijs de Boer', 'Hanna Mulder',
         'Ilse de Groot', 'Jesse Bos', 'Kim Vos', 'Lars Peters', 'Mila Hendriks', 'Noah van Dijk', 'Olivia Dekker', 'Pim Brouwer']


def _users(dom: str) -> list[dict]:
    l = []
    for i, n in enumerate(NAMEN):
        v, *r = n.split(' ')
        upn = f"{v.lower()}.{r[-1].lower()}@{dom}"
        naam = f"{v} | Bakkerij De Korenaar" if dom.startswith('korenaar') else n   # v2.143: voorbeeld van een weergavenaam-standaard
        l.append({'id': f'u{i}', 'name': naam, 'upn': upn, 'on': i != 5, 'lic': ['sku-bp'] if i % 4 else ['sku-bs'], 'title': 'Medewerker',
                  'dept': 'Kantoor', 'guest': False, 'given': v, 'sur': ' '.join(r), 'sync': i == 7})
    l.append({'id': 'g1', 'name': 'Extern Adviseur', 'upn': 'adviseur_extern.nl#EXT#@x.onmicrosoft.com', 'on': True, 'lic': [], 'title': '', 'dept': '', 'guest': True})
    return l


STAAT = {'tenant': None}


def _dom() -> str:
    k = next((k for k in KLANTEN if k['id'] == STAAT['tenant']), KLANTEN[1])
    return k['domain']


def _info(tid: str) -> dict:
    k = next(k for k in KLANTEN if k['id'] == tid)
    return {'tenantId': tid, 'tenant': k['name'], 'account': 'beheerder@voorbeeld.nl', 'exo': tid != 't-3333',
            'exoError': '' if tid != 't-3333' else 'Geen toegang (rol Exchange Administrator ontbreekt).',
            'domains': [{'id': k['domain'], 'def': True, 'initial': False}, {'id': k['domain'].split('.')[0] + '.onmicrosoft.com', 'def': False, 'initial': True}],
            'defaultDomain': k['domain'], 'roles': [{'key': a, 'label': b} for a, b in AGENDA_ROLLEN]}


def m(naam: str):
    def deco(fn):
        API[naam] = fn
        return fn
    return deco


def ok(tekst: str):
    def fn(c: Ctx, b: dict) -> dict:
        time.sleep(0.4)
        c.L(tekst)
        return {}
    return fn


@m('auth.status')
def _s(c, b):
    return {'loggedIn': bool(c.staat.beheerder), 'user': c.staat.beheerder, 'tenant': STAAT['tenant']}


@m('auth.login')
def _l(c, b):
    time.sleep(1.2)
    c.staat.beheerder = {'name': 'Beheerder Test', 'upn': 'beheerder@voorbeeld.nl', 'tid': 'home-0000'}
    # Testlogin telt als Justdata-login (anders verbergt de app back-up, e-mailbeveiliging en Autotask)
    from .rechten import PARTNER_TENANT
    c.staat.auth.account = {'username': 'beheerder@voorbeeld.nl'}
    c.staat.auth.home_tenant = PARTNER_TENANT
    return {'user': c.staat.beheerder, 'exo': True}


@m('auth.logout')
def _lo(c, b):
    c.staat.auth.account = None
    c.staat.auth.home_tenant = ''
    c.staat.beheerder = {}
    STAAT['tenant'] = None
    return {}


@m('customers')
def _k(c, b):
    time.sleep(0.6)
    return {'customers': KLANTEN, 'home': 'home-0000'}


VOORTGANG: dict = {}


@m('tenant.progress')
def _tp(c, b):
    v = VOORTGANG.get(b.get('id'))
    return {'text': v[0], 'seconds': int(time.time() - v[1])} if v else {}


@m('tenant.select')
def _t(c, b):
    if b['id'] == 't-4444':
        from .gdap import GdapMelding, goedkeuringslink
        time.sleep(1)
        raise GdapMelding("De nieuwe GDAP-relatie 'Justdata 2026' wacht op goedkeuring door de klant. Stuur de klant de goedkeuringslink; "
                          'zodra de klant heeft goedgekeurd regelt de app de rest automatisch.', goedkeuringslink('abc-123'), 'approvalPending')
    if b['id'] == 't-5555':
        begin = time.time()
        for tekst, sec in [('GDAP-relaties van de klant controleren...', 2), ("GDAP-toewijzing aanmaken op relatie 'Justdata' (AdminAgents, 12 rollen)...", 2),
                           ('Wachten tot Microsoft de GDAP-toewijzing activeert (0 s, meestal 1 tot 3 minuten)...', 4), ('App koppelen via Partner Center...', 2)]:
            VOORTGANG[b['id']] = (tekst, begin)
            time.sleep(sec)
        VOORTGANG.pop(b['id'], None)
    time.sleep(0.8)
    STAAT['tenant'] = b['id']
    from .mock_exchange import NepKlant
    c.staat.tenants[b['id']] = NepKlant(b['id'], next(k['name'] for k in KLANTEN if k['id'] == b['id']))   # v2.170: echte code op een strenge nep-klant
    return _info(b['id'])


@m('info')
def _i(c, b):
    return _info(c.tid)


@m('activity')
def _a(c, b):
    return {'items': list(reversed(c.staat.activiteit.regels))}


API['skus'] = lambda c, b: {'skus': SKUS}
API['users'] = lambda c, b: (time.sleep(0.3), {'users': _users(_dom())})[1]
API['shared.list'] = lambda c, b: {'shared': [{'name': 'Info', 'mail': 'info@' + _dom()}, {'name': 'Facturen', 'mail': 'facturen@' + _dom()},
                                               {'name': 'Planning', 'mail': 'planning@' + _dom()}, {'name': 'Sollicitaties', 'mail': 'hr@' + _dom()}]}


_HERNOEMD: dict = {}


@m('group.rename')
def _group_rename(c, b):
    _HERNOEMD[b['id']] = b['newName']
    c.L(f"{b.get('name')} heet nu {b['newName']}.")
    return {'name': b['newName']}


@m('user.get')
def _ug(c, b):
    u = next(x for x in _users(_dom()) if x['id'] == b['id'])
    v, *r = u['name'].split(' ')
    return {**u, 'given': v, 'sur': ' '.join(r), 'mail': u['upn'], 'office': 'Utrecht', 'mobile': '+31 6 12345678', 'loc': 'NL',
            'aliases': [{'addr': u['upn'], 'primary': True}, {'addr': v.lower() + '@' + _dom(), 'primary': False}],
            'licenses': [{'sku': s, 'direct': True} for s in u['lic']] + [{'sku': 'sku-pa', 'direct': False}]}


GROEPEN = [
    {'id': 'gr1', 'name': 'Alle medewerkers', 'mail': 'iedereen@x', 'type': 'M365', 'sync': False, 'edit': True},
    {'id': 'gr2', 'name': 'Intune - Laptops', 'mail': '', 'type': 'Beveiliging', 'sync': False, 'edit': True},
    {'id': 'gr3', 'name': 'Verkoop', 'mail': 'verkoop@x', 'type': 'Distributielijst', 'sync': False, 'edit': True},
    {'id': 'gr4', 'name': 'Alle gebruikers (dynamisch)', 'mail': '', 'type': 'Dynamisch', 'sync': False, 'edit': False},
    {'id': 'gr5', 'name': 'Directie', 'mail': 'directie@x', 'type': 'Mail-beveiliging', 'sync': True, 'edit': False},
]
API['user.groups'] = lambda c, b: {'groups': GROEPEN[:2] + GROEPEN[3:4], 'all': GROEPEN}
API['groups.list'] = lambda c, b: {'groups': GROEPEN + [{'id': s['mail'], 'name': s['name'], 'mail': s['mail'], 'type': 'Gedeeld postvak', 'sync': False, 'edit': True} for s in API['shared.list'](c, b)['shared']]}
API['groups.list'] = (lambda f: lambda c, b: {'groups': [{**g, 'name': _HERNOEMD.get(g['id'], g['name'])} for g in f(c, b)['groups']]})(API['groups.list'])
API['group.members'] = lambda c, b: (time.sleep(0.3), {'members': [{'id': 'u1', 'key': 'bram.jansen@' + _dom(), 'name': 'Bram Jansen', 'info': 'Gebruiker', 'full': True, 'send': True},
                                                                   {'id': 'u2', 'key': 'chantal.bakker@' + _dom(), 'name': 'Chantal Bakker', 'info': 'Gebruiker', 'full': True, 'send': False}]})[1]
API['user.mfa'] = lambda c, b: {'methods': [{'id': 'm1', 'type': 'microsoftAuthenticatorAuthenticationMethod', 'name': 'Microsoft Authenticator-app (iPhone 15)', 'supported': True},
                                            {'id': 'm2', 'type': 'phoneAuthenticationMethod', 'name': 'Telefoon (sms/bellen): +31 6 12345678', 'supported': True},
                                            {'id': 'm3', 'type': 'externalAuthenticationMethod', 'name': 'Externe MFA-dienst', 'supported': False}]}
API['user.sharedscan'] = lambda c, b: (time.sleep(0.5), {'results': [{'mail': x, 'full': x.startswith('info'), 'send': x.startswith('info')} for x in (b.get('mailboxes') or [s['mail'] for s in API['shared.list'](c, b)['shared']])]})[1]
def _mock_user_create(c, b):
    time.sleep(1.5)
    c.L(f"Gebruiker {b['alias']}@{b['domain']} aangemaakt.")
    mail = any(x.get('mailbox') for x in SKUS if x['id'] in (b.get('skus') or []))
    problemen = [] if mail or not b.get('shared') else [f'Gedeeld postvak {sm}: overgeslagen, de gekozen licentie bevat geen Exchange-postvak' for sm in b['shared']]
    from .h_inlog import nieuw_m365
    gedaan = ['account', *(['licentie'] if b.get('skus') else []), *(['groepen'] if b.get('groups') else []), *(['postvakken'] if b.get('shared') and not problemen else [])]
    return {'upn': f"{b['alias']}@{b['domain']}", 'id': 'nieuw', 'problems': problemen, 'inlog': nieuw_m365(c, f"{b['alias']}@{b['domain']}", b, len(b.get('skus') or [])),
            'gedaan': gedaan, 'licFout': not b.get('skus')}


def _mock_offboard(c, b):
    """Testmodus (batch 4, M11): met 'uit groepen' blijft er een dynamische groep over, zodat het scherm de probleemlijst laat zien."""
    from . import common as _HC
    time.sleep(1.2)
    sync = _nep_sync(b.get('id'))   # account uit de Active Directory van de klant: blokkeren en hernoemen weigert Microsoft
    problemen = [f'{wat}: {_HC.uitleg_ad(ApiFout(_AD_FOUT, 400))}' for aan, wat in ((b.get('block'), 'Aanmelden blokkeren'), (b.get('rename'), 'Naam wijzigen')) if aan and sync]
    gedaan, sleutels = [], []
    if b.get('block') and not sync:
        c.L('Aanmelden geblokkeerd.')
        gedaan.append('aanmelden geblokkeerd'), sleutels.append('blokkeren')
    if b.get('shared'):
        c.L('Postvak is nu een gedeeld postvak.')
        gedaan.append('postvak omgezet naar gedeeld postvak'), sleutels.append('postvak')
    if b.get('groups'):
        problemen.append('Groep Alle medewerkers: niet te wijzigen vanuit de app (bijv. dynamisch of uit de lokale AD), nog lid')
    c.L('KLAAR: medewerker is uit dienst gemeld.' + (f' Let op: {len(problemen)} punt(en) niet gelukt.' if problemen else ''))
    return {'problems': problemen, 'done': gedaan, 'gedaan': sleutels, 'afgemeld': bool(b.get('block') or b.get('revoke'))}


_AD_FOUT = 'Unable to update the specified properties for on-premises mastered Directory Sync objects or objects currently undergoing migration.'


def _nep_sync(uid) -> bool:
    return any(u['id'] == uid and u.get('sync') for u in _users(_dom()))


def _ad_streng(naam, tekst):
    """Testmodus: een account uit de Active Directory van de klant weigert Microsoft, net als in het echt."""
    def fn(c, b):
        if _nep_sync(b.get('id')):
            raise ApiFout(_AD_FOUT, 400)
        return ok(tekst)(c, b)
    API[naam] = fn


API['user.create'] = _mock_user_create
API['offboard'] = _mock_offboard
API['cal.get'] = lambda c, b: {'rights': [{'name': 'Standaard', 'key': 'Standaard', 'rights': 'AvailabilityOnly', 'special': True},
                                          {'name': 'Anoniem', 'key': 'Anoniem', 'rights': 'None', 'special': True},
                                          {'name': 'Bram Jansen', 'key': 'bram.jansen@' + _dom(), 'rights': 'Editor (Delegate)', 'special': False}]}
API['inactive'] = lambda c, b: (time.sleep(0.8), {
    'licensed': [{'id': 'u5', 'name': 'Finn Meijer', 'upn': 'finn.meijer@' + _dom(), 'on': False, 'last': '2026-06-02', 'created': '2023-01-10', 'days': 176, 'never': False, 'lic': ['sku-bp'], 'guest': False, 'reason': '', 'pending': False}],
    'members': [{'id': 'x1', 'name': 'Test Account', 'upn': 'test@' + _dom(), 'on': True, 'last': '', 'created': '2025-02-01', 'days': 297, 'never': True, 'lic': [], 'guest': False, 'reason': '', 'pending': False},
                {'id': 'x2', 'name': 'Scanner', 'upn': 'scan@' + _dom(), 'on': True, 'last': '2025-11-01', 'created': '2021-02-01', 'days': 389, 'never': False, 'lic': [], 'guest': False, 'reason': 'Gedeeld postvak of ruimte/apparaat', 'pending': False}],
    'guests': [{'id': 'g1', 'name': 'Extern Adviseur', 'upn': 'adviseur_extern.nl#EXT#', 'on': True, 'last': '', 'created': '2025-08-01', 'days': 116, 'never': True, 'lic': [], 'guest': True, 'reason': '', 'pending': True}],
    'mbCheck': True, 'roleCheck': True, 'total': 17, 'days': b.get('days', 90)})[1]
DEVS = [{'id': f'd{i}', 'name': n, 'owner': 'company', 'os': os_, 'osv': v, 'comp': cp, 'upn': 'anna.devries@x', 'user': 'Anna de Vries',
         'sync': '2026-11-24T09:12:00Z', 'serial': f'SN{i}4X9', 'model': mo, 'man': ma, 'aad': f'aad-{i}'}
        for i, (n, os_, v, cp, mo, ma) in enumerate([('LT-ANNA', 'Windows', '10.0.26100', 'compliant', 'Latitude 7450', 'Dell'),
                                                    ('LT-BRAM', 'Windows', '10.0.22631', 'noncompliant', 'EliteBook 840', 'HP'),
                                                    ('iPhone van Eva', 'iOS', '18.1', 'compliant', 'iPhone 15', 'Apple'),
                                                    ('MB-DAAN', 'macOS', '15.1', 'ingraceperiod', 'MacBook Air', 'Apple')])]
API['dev.list'] = lambda c, b: (time.sleep(0.4), {'devices': DEVS})[1]
API['dev.get'] = lambda c, b: {**next(d for d in DEVS if d['id'] == b['id']), 'mgmt': 'mdm', 'last': '2026-11-24T09:12:00Z', 'enrolled': '2025-03-01T10:00:00Z',
                               'enc': True, 'free': 120e9, 'total': 512e9, 'mac': 'AA:BB:CC:DD:EE:FF', 'imei': '', 'phone': '', 'enrollType': 'windowsAzureADJoin',
                               'reg': 'registered', 'category': '', 'patch': '', 'jail': 'Unknown', 'entra': {'id': 'e1', 'name': 'LT-ANNA', 'trust': 'AzureAd', 'enabled': True, 'last': ''},
                               'autopilot': {'id': 'ap1', 'tag': 'Kantoor', 'profile': 'assignedInSync', 'state': 'enrolled', 'contact': '2026-11-20T08:00:00Z'} if b['id'] == 'd0' else None}
API['dev.bitlocker'] = lambda c, b: {'keys': [{'id': '6f1c2a9b-1234-4cde-9abc-0123456789ab', 'created': '2025-03-01T10:05:00Z', 'vol': 'operatingSystemVolume'}]}
API['dev.bitlockerkey'] = lambda c, b: (c.L('BitLocker-herstelsleutel opgevraagd (dit wordt vastgelegd in de auditlog van Entra).'), {'key': '123456-234567-345678-456789-567890-678901-789012-890123'})[1]
API['dev.groups'] = lambda c, b: {'groups': [{'id': 'gr2', 'name': 'Intune - Laptops', 'dynamic': False, 'sec': True}], 'all': [g for g in GROEPEN if g['type'] == 'Beveiliging']}

PREFS = {'fav': ['t-2222'], 'recent': ['t-1111']}
API['prefs.get'] = lambda c, b: PREFS
API['prefs.fav'] = lambda c, b: PREFS.update(fav=[i for i in PREFS['fav'] if i != b['id']] + ([b['id']] if b.get('on') else [])) or PREFS
API['prefs.recent'] = lambda c, b: PREFS.update(recent=[b['id']] + [i for i in PREFS['recent'] if i != b['id']]) or PREFS

API['user.password'] = lambda c, b: {'password': b.get('password') or 'Testww-2026!xK'}
for n, t in {'user.update': 'Gegevens opgeslagen.', 'user.block': 'Aanmelden gewijzigd.', 'user.revoke': 'Alle sessies afgemeld.',
             'user.alias': 'Alias bijgewerkt.', 'user.mfareset': 'MFA-methoden verwijderd.', 'user.license': 'Licenties bijgewerkt.',
             'user.group': 'Groepslidmaatschap bijgewerkt.', 'user.sharedset': 'Rechten bijgewerkt.', 'cal.set': 'Agendarechten ingesteld.',
             'cal.remove': 'Rechten verwijderd.', 'group.add': 'Toegevoegd.', 'group.remove': 'Verwijderd.', 'group.delete': 'Verwijderd.',
             'group.create': 'Aangemaakt.', 'inactive.delete': '1 verwijderd, 0 mislukt.', 'dev.group': 'Groep bijgewerkt.',
             'dev.sync': 'Synchronisatie gestart.', 'dev.delete': 'Apparaat verwijderd.', 'ap.tag': 'Group tag aangepast.',
             'ap.delete': 'Autopilot-registratie verwijderd.', 'ap.sync': 'Autopilot-synchronisatie gestart.',
             'dev.apreset': 'Autopilot Reset gestart.', 'dev.deletemany': 'Apparaten verwijderd.', 'dev.restartmany': 'Herstart gestuurd.'}.items():
    API[n] = ok(t)
_ad_streng('user.update', 'Gegevens opgeslagen.')
_ad_streng('user.block', 'Aanmelden gewijzigd.')
API['user.mfareset'] = lambda c, b: (ok('MFA-methoden verwijderd.')(c, b), {'failed': 0, 'skipped': [] if b.get('ids') else ['Externe MFA-dienst']})[1]

AP = [{'id': f'ap{i}', 'serial': s, 'tag': t, 'man': m, 'model': mo, 'profile': p, 'state': st, 'contact': f'2026-11-2{i}T08:00:00Z',
       'upn': u, 'name': n, 'intune': f'd{i}' if st == 'enrolled' else '', 'order': ''}
      for i, (s, t, m, mo, p, st, u, n) in enumerate([
          ('SN04X9', 'Kantoor', 'Dell', 'Latitude 7450', 'assignedInSync', 'enrolled', 'anna.devries@x', 'LT-ANNA'),
          ('SN14X9', 'Kantoor', 'HP', 'EliteBook 840', 'assignedInSync', 'enrolled', '', 'LT-BRAM'),
          ('5CG3021ABC', '', 'HP', 'ProBook 450', 'notAssigned', 'notContacted', '', ''),
          ('7XKQ2Z3', 'Thuiswerk', 'Dell', 'Latitude 5440', 'pending', 'notContacted', '', '')])]


def _mock_ap_delete(c, b):
    """Net als Microsoft: een registratie gaat pas weg als het apparaat ook uit Intune is."""
    vast = [a for a in AP if a['id'] in (b.get('ids') or []) and a['intune'] and not b.get('intune')]
    if vast:
        raise ApiFout(f'{vast[0]["serial"]}: staat nog in Intune. Vink "ook uit Intune verwijderen" aan, of verwijder het apparaat eerst bij Apparaten.', 400)
    return ok('Autopilot-registratie verwijderd.')(c, b)


API['ap.delete'] = _mock_ap_delete
API['ap.list'] = lambda c, b: (time.sleep(0.4), {'items': AP, 'lastSync': '2026-11-25T07:30:00Z', 'syncStatus': 'completed', 'lastManualSync': ''})[1]

# Update-melding testen: start met M365_MOCK_UPDATE=1
if __import__('os').environ.get('M365_MOCK_UPDATE'):
    API['update.status'] = lambda c, b: {'current': '2.1.0', 'latest': '2.2.0', 'available': True, 'required': False, 'canInstall': True,
                                         'date': '2026-12-01', 'notes': ['Snellere klantwissel', 'Nieuwe rapportage licenties']}
    API['update.install'] = lambda c, b: (time.sleep(1.5), {'restarting': True})[1]

# Toegang (GDAP) in testmodus: Tandartspraktijk Smit regelbaar, plus een extra niet-regelbare klant
for _k in KLANTEN:
    _k.setdefault('access', _k['id'] != 't-3333')
    _k.setdefault('fixable', _k['id'] == 't-3333')
KLANTEN.append({'id': 't-4446', 'name': 'Autobedrijf Test', 'domain': 'autotest.nl', 'roles': [], 'end': '2027-02-01', 'days': 68,
                'missing': [], 'own': False, 'access': False, 'fixable': False})
_KLUS = {'bezig': False, 'totaal': 0, 'klaar': 0, 'ok': [], 'fouten': [], 'start': 0}


def _gdap_alles(c, b):
    _KLUS.update(bezig=True, totaal=1, klaar=0, ok=[], fouten=[], start=time.time())
    return dict(_KLUS)


def _gdap_status(c, b):
    if _KLUS['bezig'] and time.time() - _KLUS['start'] > 5:
        _KLUS.update(bezig=False, klaar=1, ok=['Tandartspraktijk Smit'])
        next(k for k in KLANTEN if k['id'] == 't-3333')['access'] = True
    return {**_KLUS, 'customers': None if _KLUS['bezig'] else KLANTEN}


API['gdap.alles'] = _gdap_alles
API['gdap.status'] = _gdap_status


# ---------- Domeinen en message trace (v2.6) ----------
DOMS = [{'id': 'korenaar.test', 'default': True, 'initial': False, 'verified': True, 'auth': 'Managed', 'services': ['Email', 'Intune'],
         'pwdays': None, 'exoType': 'Authoritative', 'exoDefault': True, 'matchSub': False},
        {'id': 'bakkerij-korenaar.test', 'default': False, 'initial': False, 'verified': False, 'auth': 'Managed', 'services': [],
         'pwdays': None, 'exoType': '', 'exoDefault': False, 'matchSub': False},
        {'id': 'korenaar.onmicrosoft.com', 'default': False, 'initial': True, 'verified': True, 'auth': 'Managed', 'services': ['Email'],
         'pwdays': None, 'exoType': 'Authoritative', 'exoDefault': False, 'matchSub': False}]
API['dom.list'] = lambda c, b: (time.sleep(0.3), {'domains': DOMS, 'exo': True, 'portaal': 'https://admin.microsoft.com/?delegatedOrg=korenaar.onmicrosoft.com#/Domains'})[1]
API['dom.get'] = lambda c, b: (time.sleep(0.6), {
    'id': b['id'], 'references': 12,
    'verification': [{'type': 'TXT', 'name': b['id'], 'value': 'MS=ms48213377', 'ttl': 3600}],
    'dns': [{'type': 'MX', 'name': b['id'], 'value': 'korenaar-nl.mail.protection.outlook.com', 'service': 'E-mail', 'extra': 'Prioriteit 0',
             'found': ['korenaar-nl.mail.protection.outlook.com'], 'status': 'ok'},
            {'type': 'TXT', 'name': b['id'], 'value': 'v=spf1 include:spf.protection.outlook.com -all', 'service': 'E-mail (SPF)',
             'found': ['v=spf1 include:spf.protection.outlook.com -all'], 'status': 'ok'},
            {'type': 'CNAME', 'name': 'autodiscover.' + b['id'], 'value': 'autodiscover.outlook.com', 'service': 'E-mail', 'found': [], 'status': 'ontbreekt'},
            {'type': 'TXT', 'name': '_dmarc.' + b['id'], 'value': 'v=DMARC1; p=quarantine', 'service': 'DMARC (aanbevolen)',
             'found': ['v=DMARC1; p=none'], 'status': 'ok'},
            {'type': 'CNAME', 'name': 'selector1._domainkey.' + b['id'], 'value': 'zie Bedreigingsbeheer > DKIM', 'service': 'DKIM', 'vrij': True,
             'found': [], 'status': 'ontbreekt'}]})[1]
for n, t in {'dom.add': 'Domein toegevoegd.', 'dom.verify': 'Domein geverifieerd.', 'dom.default': 'Standaarddomein ingesteld.',
             'dom.exotype': 'Exchange-domeintype opgeslagen.', 'dom.delete': 'Domein verwijderd.'}.items():
    API[n] = ok(t)


def _dom_weiger(c, b):
    """Zo doet Microsoft het nu echt: de app heeft geen recht om domeinen te wijzigen (alleen Domain.Read.All)."""
    from .h_domeinen import FOUT_ROL
    raise ApiFout(FOUT_ROL, 403)


for n in ('dom.add', 'dom.verify', 'dom.default', 'dom.delete'):
    API[n] = _dom_weiger


def _trace(c, b):
    time.sleep(0.8)
    from datetime import datetime, timedelta
    nu = datetime(2026, 11, 25, 12, 0)
    msgs = [{'received': (nu - timedelta(hours=i * 7)).strftime('%Y-%m-%dT%H:%M:%SZ'), 'sender': f'afzender{i % 7}@extern.nl',
             'recipient': 'anna.devries@korenaar.test', 'subject': f'Offerte {1000 + i}', 'status': ['Delivered', 'FilteredAsSpam', 'Failed'][i % 3],
             'size': 20000 + i, 'traceId': f't{i}', 'messageId': f'<m{i}@extern.nl>', 'fromIp': '203.0.113.5', 'toIp': ''} for i in range(700)]
    return {'messages': msgs, 'start': b.get('start'), 'end': b.get('end'), 'blocks': 9, 'truncated': False}


API['trace.search'] = _trace
API['quar.list'] = lambda c, b: {'messages': [{'id': f'q{i}', 'received': f'2026-11-2{i}T10:00:00Z', 'sender': f'factuur@leverancier{i}.nl', 'recipients': ['anna@voorbeeld.nl'],
    'subject': f'Factuur {2000 + i}', 'type': ['HighConfPhish', 'Spam', 'Malware'][i % 3], 'typeNl': ['Phishing (hoge zekerheid)', 'Spam', 'Malware'][i % 3],
    'status': 'NotReleased', 'expires': '2026-12-20T10:00:00Z', 'messageId': f'<m{i}@extern.nl>', 'policy': 'Default', 'direction': 'Inbound', 'size': 1, 'released': []}
    for i in range(1, 6)], 'truncated': False}
API['quar.preview'] = lambda c, b: {'subject': 'Factuur', 'sender': 'factuur@leverancier1.nl', 'body': '<p>Beste Anna, zie de factuur in de bijlage.</p>', 'html': True, 'attachments': ['factuur.pdf']}
API['quar.release'] = lambda c, b: {'ok': len(b.get('ids') or []), 'failed': 0, 'errors': []}
API['quar.delete'] = lambda c, b: {'ok': len(b.get('ids') or []), 'failed': 0, 'errors': []}


# ---------- Administratie (v2.7) ----------
_ADM = {'bezig': False, 'totaal': 0, 'klaar': 0, 'begin': '', 'eind': '', 'klanten': []}


def _adm_klant(k, i):
    import random
    rnd = random.Random(i)
    gebruik = ['actief'] * 6 + ['inactief', 'ongebruikt', 'uit', 'nieuw']
    def sku(sid, part, naam, n, betaald=True):
        users = [{'name': f'Medewerker {j}', 'upn': f'm{j}@{k["domain"] or "klant.nl"}', 'use': rnd.choice(gebruik),
                  'last': '2026-11-2%dT08:00:00+00:00' % (j % 5), 'days': rnd.randint(0, 200), 'guest': False} for j in range(n)]
        tel = {u: sum(1 for x in users if x['use'] == u) for u in ('actief', 'nieuw', 'inactief', 'ongebruikt', 'uit', 'onbekend')}
        gekocht = n + rnd.randint(0, 3) if betaald else 10000
        vrij = max(0, gekocht - n) if betaald else 0
        return {'sku': sid, 'part': part, 'name': naam, 'paid': betaald, 'bought': gekocht, 'assigned': n, 'free': vrij, 'short': 0,
                'suspended': 0, 'warning': 0, 'status': 'Enabled', **tel, 'saving': (vrij + tel['uit'] + tel['ongebruikt']) if betaald else 0,
                'renew': '2026-12-%02dT00:00:00+00:00' % (5 + i * 4), 'trial': False, 'subs': 1, 'users': users}
    skus = [sku('bp', 'SPB', 'Microsoft 365 Business Premium', 6 + i * 3), sku('bb', 'O365_BUSINESS_ESSENTIALS', 'Microsoft 365 Business Basic', 2 + i),
            sku('fl', 'FLOW_FREE', 'Power Automate (gratis)', 3, False)]
    b = [s for s in skus if s['paid']]
    return {'id': k['id'], 'name': k['name'], 'own': bool(k.get('own')), 'ok': True, 'signins': i != 2, 'skus': skus,
            'bought': sum(s['bought'] for s in b), 'assigned': sum(s['assigned'] for s in b), 'free': sum(s['free'] for s in b), 'short': 0,
            'disabled': sum(s['uit'] for s in b), 'unused': sum(s['ongebruikt'] for s in b), 'inactive': sum(s['inactief'] for s in b),
            'saving': sum(s['saving'] for s in b), 'warnings': 0, 'trials': 0, 'renew': b[0]['renew'], 'at': '2026-11-25 21:00'}


def _adm_start(c, b):
    doel = [k for k in KLANTEN if k.get('access') is not False]
    _ADM.update(bezig=False, totaal=len(doel), klaar=len(doel), begin='2026-11-25 21:00', eind='2026-11-25 21:01',
                klanten=[_adm_klant(k, i) for i, k in enumerate(doel)] + [{'id': f't-9{j}', 'name': n, 'ok': False, 'errorKind': ek, 'error': t}
                         for j, (n, ek, t) in enumerate([('Advocatenkantoor De Wit', 'koppeling', 'De app is bij deze klant nog niet gekoppeld. Klik op Koppeling regelen; de app doet het zelf.'),
                                                         ('Installatiebedrijf Bos', 'koppeling', 'De app is bij deze klant nog niet gekoppeld. Klik op Koppeling regelen; de app doet het zelf.'),
                                                         ('Stichting Zorgpunt', 'mfa', 'Deze klant vraagt om extra verificatie (MFA) voor je account. Open de klant om je aan te melden.')])])
    return _ADM


API['adm.start'] = _adm_start
API['adm.status'] = lambda c, b: _ADM


# ---------- Migratie (v2.8) ----------
MIG_EPS = [{'id': 'IMAP-oudehoster', 'type': 'imap', 'typeText': 'IMAP', 'server': 'imap.oudehoster.nl', 'port': '993', 'security': 'Ssl', 'max': '20', 'account': ''}]
MIG_BATCHES = [
    {'id': 'Verkoop-week-48', 'status': 'Syncing', 'type': 'imap', 'typeText': 'IMAP', 'total': 4, 'active': 2, 'synced': 1, 'finalized': 0, 'failed': 1,
     'stopped': 0, 'pending': 0, 'created': '2026-11-24T09:00:00Z', 'started': '2026-11-24T09:01:00Z', 'lastSync': '2026-11-25T08:30:00Z',
     'completeAfter': '', 'endpoint': 'IMAP-oudehoster', 'domain': '', 'notify': 'beheerder@voorbeeld.nl', 'message': ''},
    {'id': 'Google-directie', 'status': 'Synced', 'type': 'gmail', 'typeText': 'Google Workspace', 'total': 2, 'active': 0, 'synced': 2, 'finalized': 0,
     'failed': 0, 'stopped': 0, 'pending': 0, 'created': '2026-11-20T10:00:00Z', 'started': '2026-11-20T10:00:00Z', 'lastSync': '2026-11-25T06:00:00Z',
     'completeAfter': '', 'endpoint': 'Google', 'domain': 'korenaar.mail.onmicrosoft.com', 'notify': '', 'message': ''}]
API['mig.endpoints'] = lambda c, b: {'endpoints': MIG_EPS}
API['mig.batches'] = lambda c, b: (time.sleep(0.4), {'batches': MIG_BATCHES})[1]
API['mig.domains'] = lambda c, b: {'domains': ['korenaar.mail.onmicrosoft.com', 'korenaar.onmicrosoft.com', 'korenaar.test']}
API['mig.users'] = lambda c, b: (time.sleep(0.5), {'users': [
    {'mail': 'anna@korenaar.test', 'status': 'Synced', 'detail': '', 'synced': 18234, 'skipped': 2, 'total': 18240, 'size': '2.1 GB', 'percent': 100, 'lastSync': '2026-11-25T08:30:00Z', 'error': ''},
    {'mail': 'bram@korenaar.test', 'status': 'Syncing', 'detail': 'Kopiëren van berichten', 'synced': 5210, 'skipped': 0, 'total': 9000, 'size': '640 MB', 'percent': 58, 'lastSync': '', 'error': ''},
    {'mail': 'eva@korenaar.test', 'status': 'Failed', 'detail': '', 'synced': 0, 'skipped': 0, 'total': 0, 'size': '', 'percent': 0, 'lastSync': '',
     'error': 'Error: The connection to the server imap.oudehoster.nl could not be completed. Aanmelden mislukt: verkeerd wachtwoord.'}]})[1]
API['mig.check'] = lambda c, b: {'rows': [{'mail': r['mail'].strip().lower(), 'ok': not r['mail'].startswith('x'), 'type': 'UserMailbox',
                                           'reason': '' if not r['mail'].startswith('x') else 'Geen postvak met dit adres in Microsoft 365 (eerst aanmaken en licentie geven)'} for r in b.get('rows') or []]}
API['mig.endpoint.test'] = lambda c, b: (time.sleep(0.8), c.L('Verbinding gelukt.'), {'ok': True, 'message': '', 'server': ''})[2]
API['mig.endpoint.new'] = lambda c, b: (c.L(f"Verbinding {b.get('name')} aangemaakt."), {'endpoint': {'id': b.get('name')}})[1]
for n, t in {'mig.endpoint.remove': 'Verbinding verwijderd.', 'mig.batch.new': 'Migratie aangemaakt en gestart.', 'mig.batch.action': 'Gelukt.',
             'mig.batch.set': 'Migratie bijgewerkt.'}.items():
    API[n] = ok(t)


# ---------- Servicestatus (v2.9) ----------
def _h_issue(i, soort, dienst, status, opgelost=False):
    return {'id': ('EX' if 'Exchange' in dienst else 'TM') + f'9{i}1234',
            'title': ['Some users may be unable to send email from Outlook on the web', 'Users may experience delays when joining Teams meetings',
                      'Admins may not see updated license counts'][i % 3],
            'service': dienst, 'feature': ['E-Mail and calendar access', 'Teams Components', 'Portal'][i % 3], 'group': '', 'kind': soort,
            'kindText': 'Storing' if soort == 'incident' else 'Melding', 'kindHint': '',
            'status': {'code': status, 'text': {'serviceDegradation': 'Verminderde werking', 'investigating': 'Wordt onderzocht',
                                                'serviceRestored': 'Hersteld'}[status], 'kind': 'g' if opgelost else 'o'},
            'resolved': opgelost, 'impact': 'Users may be unable to send email from Outlook on the web.', 'start': '2026-11-25T07:12:00Z',
            'end': '2026-11-24T15:00:00Z' if opgelost else '', 'updated': '2026-11-25T10:40:00Z',
            'latest': [{'label': 'Wat merken gebruikers', 'text': 'Users may be unable to send email from Outlook on the web.'},
                       {'label': 'Huidige stand', 'text': 'We have identified a recent change and are reverting it to remediate impact.'},
                       {'label': 'Volgende update', 'text': 'dinsdag 25 november 2026 om 14:00'}], 'latestRaw': ''}


API['health.overview'] = lambda c, b: (time.sleep(0.5), {
    'services': [{'name': 'Exchange Online (e-mail en agenda)', 'status': {'code': 'serviceDegradation', 'text': 'Verminderde werking', 'kind': 'o'}, 'incidents': 1, 'advisories': 0},
                 {'name': 'Teams', 'status': {'code': 'investigating', 'text': 'Wordt onderzocht', 'kind': 'o'}, 'incidents': 0, 'advisories': 1}]
    + [{'name': n, 'status': {'code': 'serviceOperational', 'text': 'Werkt normaal', 'kind': 'g'}, 'incidents': 0, 'advisories': 0}
       for n in ['SharePoint', 'OneDrive', 'Microsoft Entra ID (aanmelden)', 'Intune (apparaatbeheer)', 'Office-apps (Word, Excel, Outlook)']],
    'active': [_h_issue(0, 'incident', 'Exchange Online (e-mail en agenda)', 'serviceDegradation'), _h_issue(1, 'advisory', 'Teams', 'investigating')],
    'recent': [_h_issue(2, 'advisory', 'Microsoft 365 (algemeen)', 'serviceRestored', True)], 'issuesError': '', 'at': '11:05'})[1]
API['health.issue'] = lambda c, b: {**_h_issue(0, 'incident', 'Exchange Online (e-mail en agenda)', 'serviceDegradation'),
                                    'posts': [{'at': '2026-11-25T10:40:00Z', 'type': 'regular', 'parts': _h_issue(0, 'incident', 'x', 'investigating')['latest'], 'raw': ''},
                                              {'at': '2026-11-25T07:30:00Z', 'type': 'regular', 'parts': [{'label': 'Huidige stand', 'text': 'We are investigating a potential issue.'}], 'raw': ''}]}
API['health.messages'] = lambda c, b: {'messages': [
    {'id': 'MC123456', 'title': 'Retirement of Exchange Web Services in Exchange Online', 'category': 'planForChange', 'categoryText': 'Wijziging gepland', 'categoryKind': 'o',
     'services': ['Exchange Online (e-mail en agenda)'], 'major': True, 'actionBy': '2026-10-01T00:00:00Z', 'start': '', 'end': '', 'updated': '2026-11-20T09:00:00Z',
     'text': 'We are retiring Exchange Web Services (EWS)...', 'tags': []},
    {'id': 'MC654321', 'title': 'Microsoft Teams: New meeting recap experience', 'category': 'stayInformed', 'categoryText': 'Ter info', 'categoryKind': 'mu',
     'services': ['Teams'], 'major': False, 'actionBy': '', 'start': '', 'end': '', 'updated': '2026-11-18T09:00:00Z', 'text': 'Coming soon...', 'tags': []}]}


# ---------- Huisstijl (v2.10) ----------
BRAND = {'exists': True, 'org': 'Bakkerij De Korenaar', 'backgroundColor': '#1B7EA9', 'signInPageText': 'Hulp nodig? Bel Justdata.',
         'usernameHintText': 'naam@korenaar.test', 'customPrivacyAndCookiesText': '', 'customPrivacyAndCookiesUrl': '', 'customTermsOfUseText': '',
         'customTermsOfUseUrl': '', 'customCannotAccessYourAccountText': '', 'customCannotAccessYourAccountUrl': '', 'customForgotMyPasswordText': '',
         'customResetItNowText': '', 'customAccountResetCredentialsUrl': '',
         'visibility': {k: False for k in ['hideCannotAccessYourAccount', 'hideForgotMyPassword', 'hideResetItNow', 'hideKeepMeSignedIn',
                                           'hideAccountResetCredentials', 'hideTermsOfUse', 'hidePrivacyAndCookies']},
         'layout': 'default', 'header': False, 'footer': True, 'images': {k: '' for k in ['bannerLogo', 'squareLogo', 'squareLogoDark', 'backgroundImage', 'favicon']}}
API['brand.get'] = lambda c, b: (time.sleep(0.4), BRAND)[1]
for n, t in {'brand.save': 'Huisstijl van de aanmeldpagina opgeslagen.', 'brand.image': 'Afbeelding geplaatst.', 'brand.reset': 'Huisstijl verwijderd.'}.items():
    API[n] = ok(t)


API['shared.member.set'] = ok('Rechten bijgewerkt.')

API['cal.get'] = lambda c, b: {'rights': [
    {'name': 'Standaard', 'key': 'Standaard', 'rights': 'AvailabilityOnly', 'role': 'AvailabilityOnly', 'delegate': False, 'priv': False, 'flags': [], 'special': True},
    {'name': 'Anna de Vries', 'key': 'anna.devries@' + _dom(), 'rights': 'Editor', 'role': 'Editor', 'delegate': True, 'priv': True, 'flags': ['Delegate', 'CanViewPrivateItems'], 'special': False},
    {'name': 'Bram Jansen', 'key': 'bram.jansen@' + _dom(), 'rights': 'Reviewer', 'role': 'Reviewer', 'delegate': False, 'priv': False, 'flags': [], 'special': False}]}


# ---------- Automatisering (v2.11) ----------
def _auto_start(c, b):
    import threading
    import uuid as _uuid
    from . import h_automatisering as H
    d = b.get('process') or {}
    rid = _uuid.uuid4().hex[:12]
    items = []
    for k in b.get('customers') or []:
        for i, r in enumerate(b.get('rows') or [{}]):
            items.append({'klant': k['id'], 'klantnaam': k.get('name'), 'regel': i + 1, 'invoer': r, 'status': 'wachten', 'rapport': [], 'log': [],
                          'stappen': [{'id': s.get('id'), 'naam': H.BLOKKEN.get(s['block'], {}).get('name', s['block']), 'status': 'wachten', 'melding': ''}
                                      for s in d.get('steps') or []]})
    run = {'id': rid, 'naam': d.get('name'), 'bezig': True, 'items': items, 'start': '2026-11-26 12:00'}
    H._RUNS[rid] = run

    def loop():
        for it in items:
            it['status'] = 'bezig'
            vars_ = {**{k.lower(): v for k, v in it['invoer'].items()}, 'klant': it['klantnaam'], 'klantdomein': 'korenaar.test'}
            for n, (s, st) in enumerate(zip(d.get('steps') or [], it['stappen']), 1):
                if not H.voorwaarde_ok(s.get('when'), vars_):
                    st['status'], st['melding'] = 'overgeslagen', 'Voorwaarde niet van toepassing'
                    continue
                st['status'] = 'bezig'
                time.sleep(0.35)
                p = {k: H.invullen(v, vars_) for k, v in (s.get('params') or {}).items()}
                if s['block'] == 'gebruiker.aanmaken':
                    upn = (H.FILTERS['alias'](str(p.get('alias') or 'test')) + '@korenaar.test')
                    vars_[f'stap{n}'] = {'upn': upn, 'wachtwoord': 'Voorbeeld#2026', 'naam': p.get('voornaam', '') + ' ' + p.get('achternaam', '')}
                    st['melding'] = f'Gebruiker {upn} aangemaakt.'
                elif s['block'].startswith('controle.'):
                    it['rapport'].append({'Controle': H.BLOKKEN[s['block']]['name'], 'Resultaat': 'Voorbeeldregel uit de testmodus'})
                    st['melding'] = 'Controle uitgevoerd.'
                elif s['block'] == 'rapport.regel':
                    it['rapport'].append({'Melding': p.get('tekst')})
                    st['melding'] = p.get('tekst')
                else:
                    st['melding'] = 'Gelukt (testmodus).'
                st['status'] = 'ok'
            it['status'] = 'ok'
        run['bezig'] = False
    threading.Thread(target=loop, daemon=True).start()
    return H._run_status(rid)


API['auto.start'] = _auto_start


# ---------- Compliance (v2.12) en automatisch antwoord ----------
# De echte verwerking uit h_compliance draait op een nep-Graph/Exchange, zodat die logica ook getest wordt.
from . import h_compliance as _HC

_AR = {}
_EXO_STAND = {('Get-HostedOutboundSpamFilterPolicy', 'Default'): {'AutoForwardingMode': 'Automatic'},
              ('Get-OrganizationConfig', ''): {'MailTipsExternalRecipientsTipsEnabled': True, 'OAuth2ClientProfileEnabled': True, 'AuditDisabled': False},
              ('Get-HostedContentFilterPolicy', 'Default'): {'SpamZapEnabled': True, 'PhishZapEnabled': True, 'HighConfidenceSpamAction': 'MoveToJmf',
                                                             'HighConfidencePhishAction': 'Quarantine', 'PhishSpamAction': 'MoveToJmf', 'BulkThreshold': 7},
              ('Get-MalwareFilterPolicy', 'Default'): {'EnableFileFilter': False},
              ('Get-OwaMailboxPolicy', 'OwaMailboxPolicy-Default'): {'AdditionalStorageProvidersAvailable': True},
              ('Get-AntiPhishPolicy', 'Office365 AntiPhish Default'): {'PhishThresholdLevel': 1, 'EnableMailboxIntelligence': True, 'EnableSpoofIntelligence': True}}
_FWD = [{'PrimarySmtpAddress': 'daan.visser@', 'DisplayName': 'Daan Visser', 'ForwardingSmtpAddress': 'smtp:daan.visser@gmail.com', 'DeliverToMailboxAndForward': True},
        {'PrimarySmtpAddress': 'facturen@', 'DisplayName': 'Facturen', 'ForwardingSmtpAddress': 'smtp:administratie@boekhouder-voorbeeld.nl', 'DeliverToMailboxAndForward': False},
        {'PrimarySmtpAddress': 'eva.smit@', 'DisplayName': 'Eva Smit', 'ForwardingAddress': 'Anna de Vries', 'DeliverToMailboxAndForward': True}]


class _NepExo:
    def run(self, cmdlet, **p):
        dom = _dom()
        if cmdlet == 'Get-Mailbox' and p.get('Filter'):
            return [{**f, 'PrimarySmtpAddress': f['PrimarySmtpAddress'] + dom} for f in _FWD]
        if cmdlet == 'Get-Mailbox':
            return [{'ExternalDirectoryObjectId': 'u15'}]
        if cmdlet.startswith('Get-'):
            v = _EXO_STAND.get((cmdlet, p.get('Identity', '')))
            return [dict(v)] if v is not None else []
        return []


_ROLLEN = [('r1', 'Global Administrator', '62e90394-69f5-4237-9190-012177145e10', ['u0', 'u7']), ('r2', 'Exchange Administrator', 'x', ['u1']),
           ('r3', 'User Administrator', 'y', ['u3'])]
_REG = {'u0': ['microsoftAuthenticatorPush', 'softwareOneTimePasscode'], 'u1': ['microsoftAuthenticatorPush'], 'u2': ['mobilePhone'], 'u3': [],
        'u4': ['microsoftAuthenticatorPush', 'fido2'], 'u6': ['windowsHelloForBusiness', 'microsoftAuthenticatorPush'], 'u7': ['mobilePhone'],
        'u8': ['microsoftAuthenticatorPush'], 'u9': [], 'u10': ['microsoftAuthenticatorPush'], 'u11': ['email'], 'u12': ['microsoftAuthenticatorPush'],
        'u13': ['microsoftAuthenticatorPush'], 'u14': ['softwareOneTimePasscode']}


def _apparaten_nep():
    namen = [('LT-KANTOOR-01', 'Windows', '10.0.26100.7171', True), ('LT-KANTOOR-02', 'Windows', '10.0.26200.7171', True), ('LT-KANTOOR-03', 'Windows', '10.0.26200.6899', True),
             ('PC-RECEPTIE', 'Windows', '10.0.22631.5909', False), ('LT-DIRECTIE', 'Windows', '10.0.26200.7171', True), ('PC-MAGAZIJN', 'Windows', '10.0.19045.6456', False),
             ('iPhone van Anna', 'iOS', '26.1', True), ('iPhone van Bram', 'iOS', '18.7.2', True), ('MacBook Eva', 'macOS', '26.1', True), ('Galaxy Kim', 'Android', '15', True)]
    nu = time.time()
    uit = []
    for i, (n, os_, v, enc) in enumerate(namen):
        uit.append({'id': f'md{i}', 'deviceName': n, 'operatingSystem': os_, 'osVersion': v, 'complianceState': 'noncompliant' if i in (3, 5) else 'compliant',
                    'isEncrypted': enc, 'userPrincipalName': NAMEN[i].split()[0].lower() + '@' + _dom(), 'userDisplayName': NAMEN[i],
                    'lastSyncDateTime': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(nu - (45 if i == 5 else i % 3) * 86400)),
                    'azureADDeviceId': f'aad-{i}', 'manufacturer': 'Lenovo' if os_ == 'Windows' else 'Apple', 'model': 'ThinkPad T14' if os_ == 'Windows' else '',
                    'managedDeviceOwnerType': 'company'})
    return uit


class _NepGraph:
    def get(self, pad):
        if pad.startswith('/security/secureScores'):
            reeks = []
            for d in range(30):
                reeks.append({'createdDateTime': time.strftime('%Y-%m-%dT00:00:00Z', time.gmtime(time.time() - d * 86400)),
                              'currentScore': 41.5 - d * 0.25 if d < 20 else 36.5, 'maxScore': 82,
                              'averageComparativeScores': [{'basis': 'AllTenants', 'averageScore': 38.2}, {'basis': 'TotalSeats', 'averageScore': 43.0}],
                              'controlScores': [{'controlName': k, 'score': sc} for k, _, sc, *_ in _PROF]})
            return {'value': reeks}
        if pad.startswith('/directoryRoles?'):
            return {'value': [{'id': r[0], 'displayName': r[1], 'roleTemplateId': r[2]} for r in _ROLLEN]}
        if pad.startswith('/policies/identitySecurityDefaultsEnforcementPolicy'):
            return {'isEnabled': False}
        if pad.startswith('/policies/authorizationPolicy'):
            return {'allowInvitesFrom': 'adminsGuestInvitersAndAllMembers', 'defaultUserRolePermissions': {'allowedToCreateApps': True,
                    'permissionGrantPoliciesAssigned': ['ManagePermissionGrantsForSelf.microsoft-user-default-legacy', 'ManagePermissionGrantsForOwnedResource.microsoft-dynamically-managed-permissions-for-team']}}
        return {}

    def all(self, pad):
        if pad.startswith('/security/secureScoreControlProfiles'):
            return [{'id': k, 'title': t, 'maxScore': mx, 'controlCategory': cat, 'service': srv, 'userImpact': imp, 'implementationCost': kost, 'rank': i + 1,
                     'remediation': '<p>Go to the admin center and change the setting as described.</p><ul><li>Step one</li><li>Step two</li></ul>',
                     'remediationImpact': 'Users may notice a change.', 'actionUrl': 'https://security.microsoft.com/securescore',
                     'controlStateUpdates': [{'state': 'Ignored'}] if k == 'aad_sign_in_risk_policy' else []}
                    for i, (k, t, sc, mx, cat, srv, imp, kost) in enumerate(_PROF)]
        if pad.startswith('/deviceManagement/managedDevices'):
            return _apparaten_nep()
        if pad.startswith('/devices'):
            return [{'id': 'e-extra', 'deviceId': 'aad-99', 'displayName': 'PC-OUD-BOEKHOUDING', 'operatingSystem': 'Windows', 'operatingSystemVersion': '10.0.19044.5011',
                     'approximateLastSignInDateTime': '2026-07-01T10:00:00Z', 'trustType': 'AzureAd', 'accountEnabled': True}, {'deviceId': 'aad-0', 'id': 'e0'}]
        if pad.startswith('/informationProtection/bitlocker'):
            return [{'deviceId': f'aad-{i}'} for i in (0, 1, 4)]
        if pad.startswith('/users?'):
            l = [{'id': u['id'], 'displayName': u['name'], 'userPrincipalName': u['upn'], 'accountEnabled': u['on'], 'userType': 'Guest' if u['guest'] else 'Member',
                  'assignedLicenses': [{'skuId': 'x'}] if u['lic'] else [], 'createdDateTime': '2024-02-01T10:00:00Z',
                  'externalUserState': 'Accepted' if u['guest'] else None,
                  'signInActivity': {'lastSignInDateTime': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - (140 if u['guest'] else int(u['id'][1:] or 0)) * 86400))}}
                 for u in _users(_dom())]
            l.append({'id': 'g2', 'displayName': 'Leverancier Test', 'userPrincipalName': 'lev_test.nl#EXT#@x.onmicrosoft.com', 'accountEnabled': True, 'userType': 'Guest',
                      'assignedLicenses': [], 'createdDateTime': '2026-11-20T10:00:00Z', 'externalUserState': 'PendingAcceptance'})
            return l
        if pad.startswith('/reports/authenticationMethods'):
            return [{'id': k, 'methodsRegistered': v} for k, v in _REG.items()]
        if pad.startswith('/identity/conditionalAccess'):
            return [{'displayName': 'MFA voor beheerders', 'state': 'enabled', 'conditions': {'users': {'includeRoles': ['62e90394-69f5-4237-9190-012177145e10']},
                     'applications': {'includeApplications': ['All']}}, 'grantControls': {'builtInControls': ['mfa']}},
                    {'displayName': 'MFA voor iedereen (test)', 'state': 'enabledForReportingButNotEnforced', 'conditions': {'users': {'includeUsers': ['All'], 'excludeUsers': ['u3']},
                     'applications': {'includeApplications': ['All']}}, 'grantControls': {'builtInControls': ['mfa']}}]
        if pad.startswith('/directoryRoles/'):
            rid = pad.split('/')[2]
            r = next(x for x in _ROLLEN if x[0] == rid)
            return [{'id': u, 'displayName': NAMEN[int(u[1:])], '@odata.type': '#microsoft.graph.user'} for u in r[3]]
        return []


# controlName, titel, huidige score, max, categorie, dienst, gebruikersimpact, kosten
_PROF = [
    ('AdminMFAV2', 'Ensure multifactor authentication is enabled for all users in administrative roles', 10, 10, 'Identity', 'AzureAD', 'Low', 'Low'),
    ('MFARegistrationV2', 'Ensure multifactor authentication is enabled for all users', 4, 9, 'Identity', 'AzureAD', 'Moderate', 'Moderate'),
    ('BlockLegacyAuthentication', 'Enable Conditional Access policies to block legacy authentication', 0, 8, 'Identity', 'AzureAD', 'Moderate', 'Moderate'),
    ('mdo_autoforwardingmode', 'Set action to take on outbound spam: block automatic forwarding', 0, 8, 'Apps', 'MDO', 'Moderate', 'Low'),
    ('IntegratedApps', 'Do not allow users to grant consent to unreliable applications', 0, 4, 'Apps', 'AzureAD', 'Moderate', 'Low'),
    ('mdo_commonattachmentsfilter', 'Ensure the common attachment types filter is enabled', 0, 5, 'Apps', 'MDO', 'Low', 'Low'),
    ('exo_storageproviderrestricted', 'Ensure additional storage providers are restricted in Outlook on the web', 0, 3, 'Data', 'EXO', 'Moderate', 'Low'),
    ('mdo_highconfidencespamaction', 'Move messages detected as high confidence spam to quarantine', 0, 3, 'Apps', 'MDO', 'Low', 'Low'),
    ('mdo_phishspamaction', 'Quarantine messages detected as phishing', 0, 3, 'Apps', 'MDO', 'Low', 'Low'),
    ('mdo_phisthresholdlevel', 'Set the phishing email level threshold at 2 or higher', 0, 3, 'Apps', 'MDO', 'Low', 'Low'),
    ('mdo_bulkthreshold', 'Set the email bulk complaint level (BCL) threshold to be 6 or lower', 0, 2, 'Apps', 'MDO', 'Moderate', 'Low'),
    ('PWAgePolicyNew', 'Set the password expiration policy to never expire', 0, 8, 'Identity', 'AzureAD', 'Low', 'Low'),
    ('aad_sign_in_risk_policy', 'Ensure that sign-in risk policy is configured', 0, 7, 'Identity', 'AzureAD', 'Moderate', 'Moderate'),
    ('mdo_zapspam', 'Ensure that Zero-hour auto purge for spam is enabled', 3, 3, 'Apps', 'MDO', 'Low', 'Low'),
    ('exo_mailboxaudit', 'Ensure mailbox auditing for all users is enabled', 5, 5, 'Apps', 'EXO', 'Low', 'Low'),
    ('aad_admin_consent_workflow', 'Turn on admin consent workflow', 0, 1.5, 'Apps', 'AzureAD', 'Low', 'Low'),
]


def _nep_ctx(c):
    ns = SimpleNamespace(g=_NepGraph(), x=_NepExo(), exo_ok=STAAT['tenant'] != 't-3333', L=c.L,
                         t=SimpleNamespace(id=STAAT['tenant'] or 't', domeinen=[{'id': _dom()}, {'id': _dom().split('.')[0] + '.onmicrosoft.com'}]))
    return ns


def _ss_apply(c, b):
    k = str(b.get('id')).lower()
    time.sleep(0.6)
    if k == 'mdo_autoforwardingmode':
        _EXO_STAND[('Get-HostedOutboundSpamFilterPolicy', 'Default')]['AutoForwardingMode'] = 'Off'
    elif k == 'mdo_commonattachmentsfilter':
        _EXO_STAND[('Get-MalwareFilterPolicy', 'Default')]['EnableFileFilter'] = True
    elif k == 'exo_storageproviderrestricted':
        _EXO_STAND[('Get-OwaMailboxPolicy', 'OwaMailboxPolicy-Default')]['AdditionalStorageProvidersAvailable'] = False
    elif k == 'mdo_highconfidencespamaction':
        _EXO_STAND[('Get-HostedContentFilterPolicy', 'Default')]['HighConfidenceSpamAction'] = 'Quarantine'
    c.L(f"Secure Score-actie toegepast ({b.get('id')}): {_HC.OPLOSSINGEN[k]['wat']} Microsoft werkt de score binnen 24-48 uur bij.")
    return {}


API['ss.list'] = lambda c, b: (time.sleep(0.5), _HC._secure(_nep_ctx(c)))[1]
API['ss.apply'] = _ss_apply
API['cd.devices'] = lambda c, b: (time.sleep(0.5), _HC._apparaten(_nep_ctx(c)))[1]
API['cu.users'] = lambda c, b: (time.sleep(0.6), _HC._gebruikers(_nep_ctx(c)))[1]


def _cu_fwd_off(c, b):
    _FWD[:] = [f for f in _FWD if not b['mailbox'].startswith(f['PrimarySmtpAddress'])]
    c.L(f"Doorsturen uitgezet voor {b['mailbox']}.")
    return {}


API['cu.forward.off'] = _cu_fwd_off


def _ar_get(c, b):
    return dict(_AR.get(b['mailbox'], {'state': 'Disabled', 'start': '', 'end': '', 'internal': '', 'external': '', 'audience': 'All'}))


def _ar_set(c, b):
    if b.get('state') == 'Disabled':
        oud = _AR.get(b['mailbox'], {})
        _AR[b['mailbox']] = {**_ar_get(c, b), **{k: v for k, v in oud.items()}, 'state': 'Disabled'}
        c.L(f"Automatisch antwoord staat uit voor {b['mailbox']}.")
    else:
        _AR[b['mailbox']] = {'state': b['state'], 'start': b.get('start') or '', 'end': b.get('end') or '', 'internal': b.get('internal') or '',
                             'external': b.get('external') or '', 'audience': b.get('audience') or 'All'}
        c.L(f"Automatisch antwoord {'gepland' if b['state'] == 'Scheduled' else 'staat aan'} voor {b['mailbox']}.")
    return {}


def _ar_overzicht(c, b):
    time.sleep(0.6)
    namen = {u['upn']: u['name'] for u in _users(_dom())}
    namen.update({s['mail']: s['name'] for s in API['shared.list'](c, b)['shared']})
    l = [{'mailbox': k, 'name': namen.get(k, k), 'shared': not k.split('@')[0].count('.'), **v} for k, v in _AR.items() if v['state'] != 'Disabled']
    return {'active': sorted(l, key=lambda r: r['name']), 'checked': len(namen)}


_AR['bram.jansen@korenaar.test'] = {'state': 'Scheduled', 'start': '2026-12-21T08:00:00', 'end': '2027-01-04T17:00:00',
                                  'internal': 'Ik ben met kerstvakantie tot en met 4 januari.\nVoor dringende zaken: Anna de Vries.', 'external': '', 'audience': 'Known'}
API['ar.get'] = _ar_get
API['ar.set'] = _ar_set
API['ar.overzicht'] = _ar_overzicht


# ---------- Team- en eigen processen (v2.12.1): nep-SharePoint-lijst, de echte Opslag-logica draait erop ----------
import json as _json
from . import h_automatisering as _HA

_IK = {'id': 'ik', 'displayName': 'Beheerder Test'}
_COLLEGA = {'id': 'collega', 'displayName': 'Collega Test'}
_SP_ITEMS = {
    '1': {'by': _COLLEGA, 'def': {'name': 'Nieuwe medewerker kantoor', 'description': 'Account, Business Premium, groep Kantoor en postvak Info.', 'scope': 'team',
                                  'inputs': [{'key': 'voornaam', 'label': 'Voornaam'}], 'steps': [{'id': 'a1', 'block': 'rapport.regel', 'params': {'tekst': 'Welkom {{voornaam}}'}}]}},
    '2': {'by': _COLLEGA, 'def': {'name': 'Eigen test van collega', 'description': 'Hoort niet zichtbaar te zijn.', 'scope': 'eigen', 'inputs': [], 'steps': []}},
    '3': {'by': _IK, 'def': {'name': 'Mijn proefproces', 'description': 'Nog aan het testen.', 'scope': 'eigen', 'inputs': [],
                             'steps': [{'id': 'b1', 'block': 'rapport.regel', 'params': {'tekst': 'Test'}}]}},
}


class _NepSP:
    def get(self, pad):
        if pad.startswith('/me'):
            return _IK
        if pad.startswith('/sites/root'):
            return {'id': 'site'}
        if '/lists?' in pad:
            return {'value': [{'id': 'lijst'}]}
        did = pad.split('/items/')[1].split('?')[0]
        it = _SP_ITEMS[did]
        return {'id': did, 'createdBy': {'user': it['by']}, 'fields': {'Definitie': _json.dumps(it['def'])}}

    def all(self, pad):
        return [{'id': k, 'createdBy': {'user': v['by']}, 'lastModifiedBy': {'user': v.get('mod', v['by'])}, 'lastModifiedDateTime': '2026-11-26T10:00:00Z',
                 'fields': {'Title': v['def']['name'], 'Definitie': _json.dumps(v['def'])}} for k, v in _SP_ITEMS.items()]

    def post(self, pad, body):
        did = str(max(int(k) for k in _SP_ITEMS) + 1)
        _SP_ITEMS[did] = {'by': _IK, 'def': _json.loads(body['fields']['Definitie'])}
        return {'id': did}

    def patch(self, pad, body):
        did = pad.split('/items/')[1].split('/')[0]
        _SP_ITEMS[did]['def'] = _json.loads(body['Definitie'])
        _SP_ITEMS[did]['mod'] = _IK
        return {}

    def delete(self, pad):
        _SP_ITEMS.pop(pad.split('/items/')[1], None)
        return {}


_HA.OPSLAG._g = lambda c: _NepSP()


# ---------- DNS bij Microsoft (v2.12.1) ----------
_dom_get_oud = API['dom.get']


def _dom_get_ms(c, b):
    d = _dom_get_oud(c, b)
    if b['id'] == 'korenaar.test':
        d.update(nameservers=['ns1.bdm.microsoftonline.com', 'ns2.bdm.microsoftonline.com', 'ns3.bdm.microsoftonline.com', 'ns4.bdm.microsoftonline.com'],
                 msDns=True, links={'klant': 'https://admin.microsoft.com/Partner/BeginClientSession.aspx?CTID=t-1111&CSDEST=o365admincenter',
                                    'dns': 'https://admin.microsoft.com/?delegatedOrg=korenaar.onmicrosoft.com#/Domains/Details/korenaar.test'},
                 zone=[{'type': 'A', 'name': 'korenaar.test', 'value': '203.0.113.10', 'ttl': 3600},
                       {'type': 'MX', 'name': 'korenaar.test', 'value': '0 korenaar-nl.mail.protection.outlook.com', 'ttl': 3600},
                       {'type': 'TXT', 'name': 'korenaar.test', 'value': 'v=spf1 include:spf.protection.outlook.com -all', 'ttl': 3600},
                       {'type': 'CNAME', 'name': 'www.korenaar.test', 'value': 'korenaar.voorbeeldhosting.nl', 'ttl': 3600},
                       {'type': 'CNAME', 'name': 'autodiscover.korenaar.test', 'value': 'autodiscover.outlook.com', 'ttl': 3600},
                       {'type': 'CNAME', 'name': 'enterpriseregistration.korenaar.test', 'value': 'enterpriseregistration.windows.net', 'ttl': 3600},
                       {'type': 'SRV', 'name': '_sip._tls.korenaar.test', 'value': '100 1 443 sipdir.online.lync.com', 'ttl': 3600}])
    else:
        d.update(nameservers=['ns1.voorbeeld-dns.nl', 'ns2.voorbeeld-dns.nl'], msDns=False)
    return d


API['dom.get'] = _dom_get_ms


# ---------- Copilot-readiness en NEN 7510 (v2.13) ----------
from . import h_readiness as _HR


def _rd_ctx(c):
    ns = _nep_ctx(c)
    ns.t.cache = lambda k, fn, ttl=0, vers=False: fn()
    ns.t.weg = lambda *k: None
    return ns


def _rd_feiten(c):
    n = _rd_ctx(c)
    return {'users': _HC._gebruikers(n), 'devices': _HC._apparaten(n),
            'sp': {'SharingCapability': 2, 'DefaultSharingLinkType': 2, 'DefaultLinkPermission': 2, 'OneDriveSharingCapability': 1},
            'groups': [{'displayName': 'Kantoor', 'visibility': 'Public'}, {'displayName': 'Directie', 'visibility': 'Private'}, {'displayName': 'Projecten', 'visibility': 'Public'}],
            'skus': [{'part': 'SPB', 'name': 'Microsoft 365 Business Premium', 'total': 14, 'used': 13},
                     {'part': 'Microsoft_365_Copilot', 'name': 'Microsoft 365 Copilot', 'total': 2, 'used': 1}],
            'labels': None, 'cpol': [{'id': 'p1', 'displayName': 'Windows - basis'}],
            'exo': {'audit': {'UnifiedAuditLogIngestionEnabled': False}, 'org': {'AuditDisabled': False}, 'ext': [{'Enabled': False}],
                    'out': _EXO_STAND[('Get-HostedOutboundSpamFilterPolicy', 'Default')], 'mal': _EXO_STAND[('Get-MalwareFilterPolicy', 'Default')],
                    'dkim': [{'Domain': _dom(), 'Enabled': True}], 'dom': [{'DomainName': _dom()}, {'DomainName': _dom().split('.')[0] + '.onmicrosoft.com'}]},
            'mail': {_dom(): {'spf': ['v=spf1 include:spf.protection.outlook.com -all'], 'dmarc': ['v=DMARC1; p=none']}},
            'auth': {}, '_fout': {'labels': 'Forbidden (testmodus)'}}


_HR._feiten = _rd_feiten
API['rd.copilot'] = lambda c, b: (time.sleep(0.6), _HR._rapport(_rd_ctx(c), 'copilot'))[1]
API['rd.nen'] = lambda c, b: (time.sleep(0.6), _HR._rapport(_rd_ctx(c), 'nen'))[1]


def _rd_apply(c, b):
    k = b.get('key')
    time.sleep(0.5)
    if k == 'autoforward':
        _EXO_STAND[('Get-HostedOutboundSpamFilterPolicy', 'Default')]['AutoForwardingMode'] = 'Off'
    elif k == 'attachments':
        _EXO_STAND[('Get-MalwareFilterPolicy', 'Default')]['EnableFileFilter'] = True
    c.L(f"Toegepast: {_HR.FIXES[k]['what']}")
    return {}


API['rd.apply'] = _rd_apply
API['cd.cleanup'] = lambda c, b: (time.sleep(0.6), [c.L(f"{d.get('name')}: {'uitgeschakeld in Entra ID' if b['action'] == 'disable' else 'verwijderd'} (testmodus).") for d in b.get('items') or []],
                                  {'results': [f"{d.get('name')}: gelukt (testmodus)" for d in b.get('items') or []], 'failed': 0})[2]


# ---------- Archief en retentie (v2.13) ----------
from . import h_retentie as _HRT

_RT_TAGS = [
    {'Name': 'Default 2 year move to archive', 'Type': 'All', 'AgeLimitForRetention': '730.00:00:00', 'RetentionAction': 'MoveToArchive', 'RetentionEnabled': True, 'SystemTag': False},
    {'Name': 'Recoverable Items 14 days move to archive', 'Type': 'RecoverableItems', 'AgeLimitForRetention': '14.00:00:00', 'RetentionAction': 'MoveToArchive', 'RetentionEnabled': True},
    {'Name': 'Personal 1 year move to archive', 'Type': 'Personal', 'AgeLimitForRetention': '365.00:00:00', 'RetentionAction': 'MoveToArchive', 'RetentionEnabled': True},
    {'Name': 'Deleted Items', 'Type': 'DeletedItems', 'AgeLimitForRetention': '30.00:00:00', 'RetentionAction': 'DeleteAndAllowRecovery', 'RetentionEnabled': True},
    {'Name': 'Never Delete', 'Type': 'Personal', 'AgeLimitForRetention': None, 'RetentionAction': 'DeleteAndAllowRecovery', 'RetentionEnabled': False},
]
_RT_POL = [{'Name': 'Default MRM Policy', 'IsDefault': True, 'RetentionPolicyTagLinks': [t['Name'] for t in _RT_TAGS if t['Name'] != 'Deleted Items']},
           {'Name': 'Zorg 7 jaar', 'IsDefault': False, 'RetentionPolicyTagLinks': ['Default 2 year move to archive', 'Deleted Items']}]
_RT_MB = {}


class _NepRetExo:
    def _vul(self):
        dom = _dom()
        for i, u in enumerate(_users(dom)):
            if not u['guest']:
                _RT_MB[u['upn']] = {'DisplayName': u['name'], 'PrimarySmtpAddress': u['upn'], 'RecipientTypeDetails': 'UserMailbox',
                                    'RetentionPolicy': 'Zorg 7 jaar' if i % 5 == 0 else 'Default MRM Policy',
                                    'ArchiveGuid': '11111111-0000-0000-0000-%012d' % i if i % 3 == 0 else _HRT.LEGE_GUID,
                                    'AutoExpandingArchiveEnabled': i == 0, 'RetentionHoldEnabled': i == 4, 'ArchiveQuota': '100 GB (107,374,182,400 bytes)',
                                    'ProhibitSendReceiveQuota': '50 GB (53,687,091,200 bytes)'}
        for sh in [{'name': 'Info', 'mail': 'info@' + dom}, {'name': 'Facturen', 'mail': 'facturen@' + dom}]:
            _RT_MB[sh['mail']] = {'DisplayName': sh['name'], 'PrimarySmtpAddress': sh['mail'], 'RecipientTypeDetails': 'SharedMailbox',
                                  'RetentionPolicy': 'Default MRM Policy', 'ArchiveGuid': _HRT.LEGE_GUID}

    def run(self, cmdlet, **p):
        if not _RT_MB:
            self._vul()
        if cmdlet == 'Get-Mailbox':
            return [_RT_MB[p['Identity']]] if p.get('Identity') else list(_RT_MB.values())
        if cmdlet == 'Get-MailboxStatistics':
            return [{'TotalItemSize': '3.1 GB (3,328,599,654 bytes)' if p.get('Archive') else '12.48 GB (13,400,000,000 bytes)',
                     'ItemCount': 9120 if p.get('Archive') else 48211}]
        if cmdlet == 'Get-RetentionPolicy':
            return _RT_POL
        if cmdlet == 'Get-RetentionPolicyTag':
            return _RT_TAGS
        if cmdlet == 'Get-OrganizationConfig':
            return [{'AutoExpandingArchiveEnabled': False}]
        mb = _RT_MB.get(p.get('Identity'))
        if cmdlet == 'Enable-Mailbox' and p.get('Archive'):
            mb['ArchiveGuid'] = '22222222-0000-0000-0000-000000000000'
        elif cmdlet == 'Enable-Mailbox' and p.get('AutoExpandingArchive'):
            mb['AutoExpandingArchiveEnabled'] = True
        elif cmdlet == 'Disable-Mailbox':
            mb['ArchiveGuid'] = _HRT.LEGE_GUID
        elif cmdlet == 'Set-Mailbox':
            mb.update({k: v for k, v in p.items() if k in ('RetentionPolicy', 'RetentionHoldEnabled')})
        elif cmdlet == 'New-RetentionPolicy':
            _RT_POL.append({'Name': p['Name'], 'IsDefault': False, 'RetentionPolicyTagLinks': p.get('RetentionPolicyTagLinks') or []})
        elif cmdlet == 'Set-RetentionPolicy':
            pol = next(x for x in _RT_POL if x['Name'] == p['Identity'])
            if 'IsDefault' in p:
                for x in _RT_POL:
                    x['IsDefault'] = x is pol
            if 'RetentionPolicyTagLinks' in p:
                pol['RetentionPolicyTagLinks'] = p['RetentionPolicyTagLinks']
            if p.get('Name'):
                pol['Name'] = p['Name']
        elif cmdlet == 'Remove-RetentionPolicy':
            _RT_POL[:] = [x for x in _RT_POL if x['Name'] != p['Identity']]
        elif cmdlet == 'New-RetentionPolicyTag':
            _RT_TAGS.append({'Name': p['Name'], 'Type': p['Type'], 'AgeLimitForRetention': p['AgeLimitForRetention'], 'RetentionAction': p['RetentionAction'],
                             'RetentionEnabled': p['RetentionEnabled'], 'Comment': p.get('Comment')})
        elif cmdlet == 'Set-RetentionPolicyTag':
            t = next(x for x in _RT_TAGS if x['Name'] == p['Identity'])
            t.update({k: v for k, v in p.items() if k in ('AgeLimitForRetention', 'RetentionAction', 'RetentionEnabled', 'Comment')})
            if p.get('Name'):
                t['Name'] = p['Name']
        elif cmdlet == 'Remove-RetentionPolicyTag':
            _RT_TAGS[:] = [x for x in _RT_TAGS if x['Name'] != p['Identity']]
        return []

    def een(self, cmdlet, **p):
        r = self.run(cmdlet, **p)
        return r[0] if r else None


def _rt_ctx(c):
    ns = _rd_ctx(c)
    ns.x = _NepRetExo()
    return ns


def _rt_wrap(f):
    return lambda c, b: (time.sleep(0.3), f(_rt_ctx(c), b))[1]


for _n in ('ret.list', 'ret.mailbox', 'ret.mailbox.set', 'ret.policy.save', 'ret.policy.delete', 'ret.tag.save', 'ret.tag.delete'):
    API[_n] = _rt_wrap(getattr(_HRT, _n.replace('.', '_')))


# ---------- Doorsturen per postvak (v2.13) ----------
_FWD_MB = {}
API['fwd.get'] = lambda c, b: {**{'on': False, 'to': '', 'keep': True, 'external': False}, **_FWD_MB.get(b['mailbox'], {}),
                               'mode': _EXO_STAND[('Get-HostedOutboundSpamFilterPolicy', 'Default')]['AutoForwardingMode'], 'domains': [_dom()]}


def _fwd_set(c, b):
    if b.get('on'):
        _FWD_MB[b['mailbox']] = {'on': True, 'to': b['to'], 'keep': b.get('keep', True), 'external': not b['to'].endswith(_dom())}
        c.L(f"Doorsturen aangezet voor {b['mailbox']} naar {b['to']}.")
    else:
        _FWD_MB.pop(b['mailbox'], None)
        c.L(f"Doorsturen uitgezet voor {b['mailbox']}.")
    return {}


API['fwd.set'] = _fwd_set


# ---------- Back-up (v2.14) ----------
_BK_KEYS = {'datto': True, 'unitrends': False}
_BK_CHECKS = [{'id': '1', 'customer': 'Advocatenkantoor De Wit', 'result': 'OK', 'note': '', 'ticket': '', 'at': '2026-11-25T08:10:00Z', 'by': 'Collega Test'}]


def _bk_overzicht(c, b):
    from datetime import datetime, timedelta, timezone
    nu = datetime.now(timezone.utc)
    iso = lambda h: (nu - timedelta(hours=h)).isoformat()  # noqa: E731
    rij = lambda bron, klant, naam, soort, st, h, msg='': {'source': bron, 'customer': klant, 'name': naam, 'kind': soort, 'status': st,  # noqa: E731
                                                           'lastOk': iso(h) if h is not None else '', 'last': iso(min(h or 1, 2)), 'message': msg}
    items = [
        rij('Datto BCDR', 'Bakkerij De Korenaar', 'SIRIS-KORENAAR (appliance)', 'Appliance', 'ok', 0.2),
        rij('Datto BCDR', 'Bakkerij De Korenaar', 'SRV-DC01', 'Agent', 'ok', 3),
        rij('Datto BCDR', 'Bakkerij De Korenaar', 'SRV-APP01', 'Agent', 'err', 80, 'VSS writer failed: SqlServerWriter.'),
        rij('Datto SaaS Protection', 'Bakkerij De Korenaar', 'Microsoft 365 - Exchange', 'SaaS', 'ok', None),
        {**rij('Datto SaaS Protection', 'Bakkerij De Korenaar', 'Microsoft 365 - OneDrive', 'SaaS', 'warn', None,
               '14 van 15 volledig, 1 nog zonder back-up. Datto: Insufficient History.'),
         'restore': 'saas', 'seats': {'total': 15, 'perfect': 14, 'withBackup': 14}, 'dattoStatus': 'Insufficient History', 'lastPartial': iso(20)},
        rij('Datto Endpoint Backup', 'Advocatenkantoor De Wit', 'LT-DEWIT-01', 'Endpoint', 'ok', 5),
        rij('Datto Endpoint Backup', 'Advocatenkantoor De Wit', 'LT-DEWIT-02', 'Endpoint', 'warn', 40, 'Laatste geslaagde back-up 40 uur geleden.'),
        rij('Datto SaaS Protection', 'Advocatenkantoor De Wit', 'Microsoft 365 - Exchange', 'SaaS', 'ok', None),
        rij('Unitrends', 'Installatiebedrijf Bos', 'UEB-BOS (appliance)', 'Appliance', 'ok', None),
        rij('Unitrends', 'Installatiebedrijf Bos', 'FILESRV', 'Windows', 'ok', 9),
        rij('UniView Endpoint Backup', 'Bakkerij De Korenaar', 'SRV-DC02', 'Server', 'ok', 5),
        rij('Datto BCDR', 'Justdata', 'Backup2 (appliance)', 'Appliance', 'ok', 0.1),
        rij('Datto BCDR', 'Nog geen klant gekozen', 'aio', 'Agent', 'ok', 1),
        rij('Datto SaaS Protection', 'Stichting Zorgpunt', 'Microsoft 365 - SharePoint', 'SaaS', 'ok', None),
        rij('Datto Endpoint Backup', 'Stichting Zorgpunt', 'PC-RECEPTIE', 'Endpoint', 'paused', None, 'Back-up staat op pauze.'),
    ] + [rij('Datto Endpoint Backup', 'Justdata', n, 'Endpoint', st, h) for n, st, h in (
        ('KOR-LT-01', 'ok', 4), ('KOR-LT-02', 'ok', 6), ('WIT-PC-03', 'ok', 2), ('BOS-WS-01', 'err', 90), ('ZORG-LT-07', 'ok', 8),
        ('MEIJER-PC-01', 'warn', 30), ('NOORD-LT-02', 'ok', 3))]
    from . import h_backup as _hb
    toew = _hb.toewijzingen()
    for it in items:
        if it['source'] == 'Datto SaaS Protection':
            it['saasId'] = 'saas-' + it['customer'].split()[-1].lower()
        it['key'] = _hb.item_sleutel(it)
        if it['kind'] != 'Appliance':
            it['week'] = _hb._week([(nu - timedelta(hours=1 + 24 * k), 'ok' if it['status'] == 'ok' else it['status']) for k in range(1 if 'BCDR' in it['source'] else 6)], nu)
        if toew.get(it['key']):
            it.update(origin=it['customer'], customer=toew[it['key']])
    volgorde = {'err': 0, 'warn': 1, 'unknown': 2, 'paused': 3, 'ok': 4}
    kl = {}
    for it in items:
        k = kl.setdefault(it['customer'], {'name': it['customer'], 'sources': set(), 'counts': {'ok': 0, 'warn': 0, 'err': 0, 'unknown': 0, 'paused': 0}, 'items': []})
        k['sources'].add(it['source']); k['counts'][it['status']] += 1; k['items'].append(it)
    uit = []
    for k in kl.values():
        k['items'].sort(key=lambda x: volgorde[x['status']])
        k['status'] = 'err' if k['counts']['err'] else 'warn' if k['counts']['warn'] else 'ok'
        k['sources'] = sorted(k['sources'])
        uit.append(k)
    uit.sort(key=lambda k: (volgorde[k['status']], k['name']))
    time.sleep(0.6)
    return {'customers': uit, 'errors': {}, 'sources': ['Datto BCDR', 'Datto Endpoint Backup', 'Datto SaaS Protection', 'Unitrends', 'UniView Endpoint Backup'], 'at': '12:00', 'configured': True,
            'busy': False, 'progress': {'Datto BCDR': {'status': 'klaar', 'count': 3, 'sec': 17}, 'Datto Endpoint Backup': {'status': 'klaar', 'count': 4, 'sec': 1}, 'Datto SaaS Protection': {'status': 'klaar', 'count': 4, 'sec': 29},
                                          'Unitrends': {'status': 'klaar', 'count': 2, 'sec': 1}, 'UniView Endpoint Backup': {'status': 'klaar', 'count': 1, 'sec': 1}}}


def _bk_afvinken(c, b):
    for k in b['customers']:
        _BK_CHECKS.append({'id': str(len(_BK_CHECKS) + 1), 'customer': k, 'result': b['result'], 'note': b.get('note', ''), 'ticket': b.get('ticket', ''),
                           'at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'by': 'Beheerder Test'})
    c.L(f"Back-upcontrole afgevinkt voor {len(b['customers'])} klant(en): {b['result']}.")
    return {'storage': 'sharepoint'}


API['bk.keys.status'] = lambda c, b: {'sources': [{'key': k, 'name': n, 'fields': [{'key': 'a', 'label': 'Sleutel'}, {'key': 'b', 'label': 'Geheim'}],
                                                    'help': 'Testmodus.', 'set': _BK_KEYS[k]} for k, n in (('datto', 'Datto'), ('unitrends', 'Unitrends (UniView)'))]}
API['bk.keys.set'] = lambda c, b: (_BK_KEYS.__setitem__(b['source'], True), c.L('Sleutels opgeslagen (testmodus).'), {})[2]
API['bk.keys.delete'] = lambda c, b: (_BK_KEYS.__setitem__(b['source'], False), {})[1]
API['bk.overzicht'] = _bk_overzicht
from . import h_backup as _HBK
API['bk.controles'] = lambda c, b: {'checks': list(_BK_CHECKS), 'storage': 'sharepoint'}
API['bk.afvinken'] = _bk_afvinken


# SaaS Protection per onderdeel: nep-Datto voor /saas/{id}/seats, de echte verwerking (bk.saas.seats) draait erop
def _bk_seats(pad, params=None):
    import re as _re
    if not _re.search(r'/seats$', pad):
        return []
    from datetime import datetime, timedelta, timezone
    nu = datetime.now(timezone.utc)
    t = params.get('seatType')
    data = {
        'User': [('Anna de Vries', 'anna@korenaar.test', 'Active', 'Success', 3), ('Bram Jansen', 'bram@korenaar.test', 'Active', 'Failed', 50),
                 ('Chantal Smit', 'chantal@korenaar.test', 'Paused', '', None), ('Dirk Bakker', 'dirk@korenaar.test', 'Active', 'Partial', 30)],
        'SharedMailbox': [('Info', 'info@korenaar.test', 'Active', 'Success', 2)],
        'Site': [('Intranet', 'https://korenaar.sharepoint.com/sites/intranet', 'Active', 'Success', 5)],
        'Team': [('Directie', 'directie@korenaar.test', 'Active', 'Success', 4), ('Productie', 'productie@korenaar.test', 'Unprotected', '', None)],
    }.get(t, [])
    return [{'name': n, 'mainId': m, 'seatState': s, 'backupStatus': b or None, 'remoteId': f'r{i}', 'seatType': t,
             'lastBackupDate': (nu - timedelta(hours=h)).isoformat() if h is not None else None} for i, (n, m, s, b, h) in enumerate(data)]


_HBK._datto_alle = _bk_seats


# ---------- Autotask (v2.15): echte werkregistratie in het geheugen, Autotask zelf nagebootst ----------
from . import h_autotask as _HAT
from .clients import ApiFout

_AT_KLANTEN = {'t-1111': {'companyId': 101, 'name': 'Bakkerij De Korenaar B.V.'}, 't-6666': {'companyId': 102, 'name': 'Installatiebedrijf Bos'}}
_AT_INST = dict(_HAT.STANDAARD_INSTELLINGEN, statusKlaar=5, status=1, priority=2, queueID=29682833)
_HAT._sleutel = lambda: ('api@voorbeeld.nl', 'x', 'y')
_HAT._klanten = lambda: _AT_KLANTEN
_HAT._instellingen = lambda: _AT_INST
_AT_TICKETS = [{'id': 9001, 'number': 'T20261126.0042', 'title': 'Nieuwe medewerker verkoop', 'status': 'Nieuw', 'mine': True, 'assignedResourceroleID': 1},
               {'id': 9002, 'number': 'T20261125.0013', 'title': 'Licenties controleren', 'status': 'In behandeling', 'mine': False, 'assignedResourceroleID': 1}]


def _at_boek(c, b):
    tid = str(b.get('tid') or c.tid)
    s = _HAT._SESSIES.get(tid)
    if not s or not s['items']:
        return {'booked': 0}
    items = [i for i in s['items'] if not i['skip']]
    if b.get('wissel') and s['mode'] not in ('ticket', 'auto', 'skip'):
        return {'booked': 0, 'wacht': len(items), 'klant': s.get('klant') or ''}
    if s['mode'] not in ('ticket', 'auto') or not items:
        raise ApiFout('Kies eerst een ticket of "automatisch nieuw ticket" in de ticketbalk.')
    time.sleep(0.6)
    if not s['ticket']:
        s['ticket'] = {'id': 9100, 'number': 'T20261126.0077', 'title': _HAT._titel(items, s['klant'])}
        ct = s.get('contact')
        c.L(f"(testmodus) Nieuw ticket met contactpersoon {ct['name']} (ID {ct['id']})." if ct else '(testmodus) Nieuw ticket zonder contactpersoon.')
    m = _HAT._afgerond(sum(float(i['minuten']) for i in items))
    nr = s['ticket']['number']
    _HAT._GEBOEKT.insert(0, {'at': time.strftime('%d-%m %H:%M'), 'klant': s['klant'], 'ticket': nr, 'titel': s['ticket']['title'], 'minuten': m, 'acties': len(items),
                             'wie': 'handmatig' if not b.get('wissel') else 'bij wisselen van klant'})
    s['items'] = []
    if s['mode'] == 'auto':
        s['ticket'] = None
    c.L(f"{len(items)} actie(s) geboekt op Autotask-ticket {nr} ({m} min).")
    return {'booked': len(items), 'minutes': m, 'ticket': nr}


def _at_boek_sluit(c, b):
    tid = str(b.get('tid') or c.tid)
    s = _HAT._SESSIES.get(tid) or {}
    t = s.get('ticket') or {'number': 'T20261126.0077'}
    r = _at_boek(c, b) if s.get('items') else {'booked': 0}
    if b.get('sluit') in ('complete', 'invoice') and s:
        s.update(ticket=None, vorig=None, licentie=False)
        if s.get('mode') == 'ticket':
            s['mode'] = None
        c.L(f"(testmodus) Ticket {t.get('number')} afgerond: {'Ready to Invoice' if b['sluit'] == 'invoice' else 'Complete'}. Oplossing: {b.get('resolution', '')}")
        r['closed'] = b['sluit']
    return r


API['at.boek'] = _at_boek_sluit


def _sd_afsluiten(c, b):
    items = b.get('items') or []
    for x in items:
        if x.get('end') not in ('complete', 'invoice') or not 0 <= int(x.get('minutes') or 0) <= 960:   # oplossing leeg = uit het ticket, 0 min = geen tijd
            raise ApiFout('Kies bij elk ticket Afgerond of Klaar voor facturatie.')
    time.sleep(0.8)
    res = [{'id': x['id'], 'number': f"T20261127.{int(x['id']):04d}", 'ok': True, 'end': x['end']} for x in items]
    c.L(f"(testmodus) {len(res)} ticket(s) afgerond: " + ', '.join(f"{r['number']} {'Ready to Invoice' if r['end'] == 'invoice' else 'Complete'}" for r in res))
    return {'results': res, 'ok': len(res), 'failed': 0}


API['sd.afsluiten'] = _sd_afsluiten
API['sd.zoek'] = lambda c, b: (time.sleep(0.4), {
    'tickets': [t for t in [{'id': 9001, 'number': 'T20261126.0042', 'title': 'Nieuwe medewerker verkoop', 'status': 'New', 'company': 'Bakkerij De Korenaar B.V.', 'url': ''},
                            {'id': 9002, 'number': 'T20261125.0013', 'title': 'Licenties controleren', 'status': 'In Progress', 'company': 'Advocatenkantoor De Wit', 'url': ''}]
                if str(b.get('q') or '').lower() in (t['number'] + ' ' + t['title']).lower()],
    'companies': [x for x in [{'id': 101, 'name': 'Bakkerij De Korenaar B.V.'}, {'id': 103, 'name': 'Installatiebedrijf Bos'}] if str(b.get('q') or '').lower() in x['name'].lower()]})[1]


def _zk_zoek(c, b):
    from .h_zoeken import _bestellingen, _plat, _woorden
    time.sleep(0.5)
    q = str(b.get('q') or '')
    al = [(9001, 'Printer storing begane grond', 'New', 'Bakkerij De Korenaar B.V.', 0), (9002, 'Printer vervangen', 'Complete', 'Bakkerij De Korenaar B.V.', 6),
          (9003, 'Nieuwe medewerker verkoop', 'In Progress', 'Bakkerij De Korenaar B.V.', 2), (9004, 'Scannen naar mail via printer', 'Waiting Customer', 'Installatiebedrijf Bos', 1),
          (9005, 'Licenties controleren', 'In Progress', 'Advocatenkantoor De Wit', 3)]
    tk = [{'id': i, 'number': f'T20261126.{i - 9000:04d}', 'title': t, 'status': s, 'open': s != 'Complete', 'company': k, 'contact': 'Medewerker Receptie', 'assigned': 'Collega Test',
           'ts': time.strftime('%Y-%m-%dT09:15:00Z', time.gmtime(time.time() - d * 86400)), 'inText': False} for i, t, s, k, d in al]
    w = [_plat(x) for x in _woorden(q)]
    return {'q': q, 'failed': ['tickets'] if 'storingtest' in q else [], 'companies': [], 'contacts': [], 'projects': [], 'orders': _bestellingen(q),
            'tickets': [t for t in tk if all(x in _plat(f"{t['number']} {t['title']} {t['company']} {t['contact']}") for x in w) and (t['open'] or not b.get('open'))]}


API['zk.zoek'] = _zk_zoek
API['at.opties'] = lambda c, b: {'status': [{'value': 1, 'label': 'Nieuw'}, {'value': 5, 'label': 'Afgehandeld'}], 'priority': [{'value': 2, 'label': 'Normaal'}],
                                  'queueID': [{'value': 29682833, 'label': 'Servicedesk'}], 'issueType': [{'value': 7, 'label': 'Microsoft 365'}],
                                  'subIssueType': [{'value': 70, 'label': 'Gebruikersbeheer', 'parent': 7}], 'source': [{'value': 4, 'label': 'Intern'}],
                                  'ticketCategory': [{'value': 3, 'label': 'Standaard'}], 'noteType': [{'value': 1, 'label': 'Taakdetail'}],
                                  'publish': [{'value': 1, 'label': 'Alle Autotask-gebruikers'}, {'value': 2, 'label': 'Alleen intern'}],
                                  'billingCodes': [{'value': 29682801, 'label': 'Remote support'}]}
API['at.bedrijven'] = lambda c, b: {'companies': [{'id': 101, 'name': 'Bakkerij De Korenaar B.V.', 'web': 'korenaar.test'}, {'id': 102, 'name': 'Advocatenkantoor De Wit', 'web': 'dewit.nl'}]}
API['at.tickets'] = lambda c, b: (time.sleep(0.4), {'tickets': [t for t in _AT_TICKETS if not b.get('q') or b['q'].upper() in t['number'] or b['q'].lower() in t['title'].lower()]})[1]
API['at.klant.set'] = lambda c, b: (_AT_KLANTEN.__setitem__(str(b.get('tid') or c.tid), {'companyId': b['companyId'], 'name': b.get('name')}) if b.get('companyId') is not None
                                    else _AT_KLANTEN.pop(str(b.get('tid') or c.tid), None), {})[1]
API['at.keys.set'] = lambda c, b: (c.L('Autotask gekoppeld (testmodus).'), {})[1]
API['at.settings.save'] = lambda c, b: (_AT_INST.update(b.get('settings') or {}), c.L('Autotask-instellingen opgeslagen (testmodus).'), {})[2]
_HAT._ik = lambda at: {'id': 30, 'name': 'Beheerder Test', 'role': 1, 'mail': 'beheerder@voorbeeld.nl'}


class _NepAutotask:
    """Alleen contactpersonen (v2.22) en PATCH op tickets; de echte code van h_autotask draait erop."""
    contacten = [{'id': 501, 'companyID': 101, 'firstName': 'Sanne', 'lastName': 'Voorbeeld', 'emailAddress': 'sanne@korenaar.test', 'phone': '0201234567', 'isActive': 1},
                 {'id': 502, 'companyID': 101, 'firstName': 'Pieter', 'lastName': 'Test', 'emailAddress': 'pieter@korenaar.test', 'title': 'Office manager', 'isActive': 1},
                 {'id': 503, 'companyID': 101, 'firstName': 'Oud', 'lastName': 'Contact', 'emailAddress': 'oud@korenaar.test', 'isActive': 0}]

    projecten: list = []
    taken: list = []
    notities: list = []
    _STATUS = [{'value': 1, 'label': 'New'}, {'value': 2, 'label': 'In Progress'}, {'value': 5, 'label': 'Complete'}, {'value': 12, 'label': 'Ready to Invoice'}]

    def picklists(self, entiteit):
        if entiteit == 'TicketNotes':   # zoals Autotask: zichtbaarheid van notities
            return {'publish': [{'value': '1', 'label': 'All Autotask Users'}, {'value': '2', 'label': 'Internal Only'}, {'value': '4', 'label': 'Internal & Co-managed'}]}
        return {'status': [dict(s, default=False, parent=None) for s in self._STATUS]} if entiteit in ('Projects', 'Tasks') else {}

    def query(self, entiteit, filters, velden=None, max_=500, limiet=2000):
        if entiteit in ('TicketNotes', 'TaskNotes'):
            return [n for n in self.notities if all(str(n.get(f['field'])) == str(f['value']) for f in filters)]
        bron = {'Contacts': self.contacten, 'Projects': self.projecten, 'Tasks': self.taken}.get(entiteit)
        if bron is None:
            return []
        time.sleep(0.3)
        uit = bron
        for f in filters:
            w = f['value']
            if f['op'] == 'noteq':
                uit = [x for x in uit if str(x.get(f['field'], '')).lower() != str(w).lower()]
            elif f['op'] == 'in':
                uit = [x for x in uit if x.get(f['field']) in w]
            else:
                uit = [x for x in uit if str(x.get(f['field'], '')).lower() == str(w).lower()]
        return uit

    def req(self, methode, pad, body=None):
        time.sleep(0.3)
        if methode == 'POST' and pad.endswith('/Notes'):
            self.notities.append({**body, 'id': 7000 + len(self.notities)})
            return {'itemId': self.notities[-1]['id']}
        if methode == 'POST' and pad.endswith('Contacts'):
            nid = 500 + len(self.contacten) + 1
            self.contacten.append({**body, 'id': nid})
            return {'itemId': nid}
        soort, _, nr = pad.partition('/')   # v2.135: gegevens voor de VPN-mail en de procedure op het ticket
        if methode == 'GET' and nr.isdigit():
            if soort == 'Contacts':
                return {'item': next((x for x in self.contacten if x['id'] == int(nr)), None)}
            if soort == 'Tickets':
                return {'item': {'id': int(nr), 'ticketNumber': f'T20261127.{int(nr):04d}', 'companyID': 101, 'contactID': 502, 'status': 2}}
            if soort == 'Companies':
                return {'item': {'id': int(nr), 'companyName': 'Bakkerij De Korenaar B.V.' if nr == '101' else 'Installatiebedrijf Bos'}}
        return {}


_NEP_AT = _NepAutotask()
_HAT._at = lambda: _NEP_AT

_AT_MW = {}
API['at.medewerkers'] = lambda c, b: {'resources': [{'id': 30, 'name': 'Beheerder Test', 'email': 'beheerder@voorbeeld.nl'}, {'id': 31, 'name': 'Servicedesk Medewerker', 'email': 'servicedesk@voorbeeld.nl'},
                                                    {'id': 32, 'name': 'Collega Test', 'email': ''}], 'mapping': _AT_MW}
API['at.medewerker.set'] = lambda c, b: ((_AT_MW.__setitem__(b['email'].lower(), {'id': b['resourceId'], 'name': b.get('name')}) if b.get('resourceId') is not None
                                          else _AT_MW.pop(b['email'].lower(), None)), {'mapping': _AT_MW})[1]


# ---------- App-beheer: in testmodus is de testbeheerder app-beheerder ----------
from . import rechten as _RCH
_RCH.BEHEERDERS.add(__import__('hashlib').sha256(b'beheerder@voorbeeld.nl').hexdigest())
_RCH.DIRECTIE.add(__import__('hashlib').sha256(b'beheerder@voorbeeld.nl').hexdigest())
_RCH.FACTURATIE.add(__import__('hashlib').sha256(b'beheerder@voorbeeld.nl').hexdigest())
_RCH.SALES_INZIEN.add(__import__('hashlib').sha256(b'beheerder@voorbeeld.nl').hexdigest())
_RCH.SALES_INVOEREN.add(__import__('hashlib').sha256(b'beheerder@voorbeeld.nl').hexdigest())
API['app.rol'] = lambda c, b: {'admin': True, 'justdata': True, 'directie': True, 'billing': True, 'sales': True, 'pax8Inkoop': True}
API['bk.keys.status'] = (lambda f: lambda c, b: {**f(c, b), 'admin': True})(API['bk.keys.status'])


# ---------- E-mailbeveiliging (DMARC, v2.16): echte beoordeling op nagebootste EasyDMARC-gegevens ----------
from . import h_dmarc as _HDM


_DM_RIJEN = [('Mailchimp (mcsv.net)', 64, 'fail', 'fail', '198.2.128.10', 'bounce.mcsv.net', 'US'), ('onbekend (Rusland)', 35, 'fail', 'pass', '185.0.2.44', '', 'RU')]


def _dm_req(methode, pad, body=None, params=None, sl=None):
    b = body or {}
    if (methode, pad) not in (('POST', '/v1/domains/overview'), ('POST', '/v1/dmarc/rua/reports')):
        raise ApiFout(f'EasyDMARC 404: (testmodus) {methode} {pad}', 404)
    if not b.get('organizationId') or not b.get('workspaceId'):
        raise ApiFout('EasyDMARC 400: workspaceId is required in query or body for migrated organizations', 400)
    n, size = int(b.get('page') or 1), int(b.get('pageSize') or 1000)
    if pad.endswith('/overview'):
        if not all(re.fullmatch(r'\d{2}/\d{2}/\d{4}', str(b.get(k) or '')) for k in ('startDate', 'endDate')):
            raise ApiFout('EasyDMARC 422: startDate must be a valid date', 422)
        rijen = _DM_DOMEINEN[b['workspaceId']]
    else:
        if not b.get('domainNames') or b.get('reportType') not in ('compliant', 'non-compliant') or not 0 < size <= 10000 or set(b.get('dateRange') or {}) != {'from', 'to'}:
            raise ApiFout('EasyDMARC 422: ongeldige aanvraag', 422)
        rijen = [{'ptrGroup': w, 'count': a, 'spf': s, 'dkim': k, 'sourceIpStr': ip, 'envelopeFrom': v, 'countryCode': cc} for w, a, s, k, ip, v, cc in _DM_RIJEN]
    deel = rijen[(n - 1) * size:n * size]
    return {'data': deel, 'meta': {'total': len(rijen), 'page': n, 'limit': size, 'hasPreviousPage': n > 1, 'hasNextPage': n * size < len(rijen)}}


_HDM._req = _dm_req
_DM_DOMEINEN: dict = {}


def _dm_camel(x):
    if isinstance(x, dict):
        return {re.sub(r'_([a-z])', lambda m: m.group(1).upper(), k): _dm_camel(v) for k, v in x.items()}
    return x


def _dm_nep():
    ruw = {
        'Bakkerij De Korenaar': [{'domain': 'korenaar.test', 'policy': 'quarantine', 'spf': 'valid', 'dkim': 'valid', 'dmarc': 'valid', 'volume': 4210, 'spf_pass_rate': 97.2,
                                  'dkim_pass_rate': 95.1, 'dmarc_compliance': {'overall_compliance': 96.4}, 'type': 'sending', 'domain_verified': True},
                                 {'domain': 'bakkerij-korenaar.test', 'policy': 'none', 'spf': 'warning', 'dkim': 'no-record', 'dmarc': 'valid', 'volume': 310, 'spf_pass_rate': 70,
                                  'dkim_pass_rate': 0, 'dmarc_compliance': {'overall_compliance': 68.2}, 'type': 'sending', 'domain_verified': True},
                                 {'domain': 'nieuws.korenaar.test', 'policy': 'missing', 'spf': 'valid', 'dkim': 'valid', 'dmarc': 'no-record', 'volume': 120, 'spf_pass_rate': 100,
                                  'dkim_pass_rate': 100, 'dmarc_compliance': {'overall_compliance': 100.0}, 'type': 'sending', 'domain_verified': True}],
        'Advocatenkantoor De Wit': [{'domain': 'dewit-advocaten.nl', 'policy': 'reject', 'spf': 'valid', 'dkim': 'valid', 'dmarc': 'valid', 'volume': 12880,
                                     'spf_pass_rate': 99.6, 'dkim_pass_rate': 99.8, 'dmarc_compliance': {'overall_compliance': 99.7}, 'type': 'sending', 'domain_verified': True}],
        'Stichting Zorgpunt': [{'domain': 'zorgpunt.nl', 'policy': 'missing', 'spf': 'valid', 'dkim': 'warning', 'dmarc': 'no-record', 'volume': 0, 'type': 'sending', 'domain_verified': True}],
    }
    orgs = []
    for i, (naam, doms) in enumerate(ruw.items()):
        for x in doms:
            ov = (x.get('dmarc_compliance') or {}).get('overall_compliance')
            if ov is not None and x.get('volume'):
                g = round(x['volume'] * ov / 100)
                x['dmarc_compliance'].update(compliant={'value': g, 'percentage': ov}, none_compliant={'value': x['volume'] - g, 'percentage': round(100 - ov, 1)})
        _DM_DOMEINEN[i + 1] = [_dm_camel(x) for x in doms]
        orgs.append(_HDM._org_domeinen({'id': i + 1, 'org': 900, 'ws': i + 1, 'name': naam}, 30))
    return orgs


def _dm_overzicht(c, b):
    time.sleep(0.5)
    orgs = sorted(_dm_nep(), key=lambda o: ({'err': 0, 'warn': 1, 'ok': 2}[o['status']], o['name']))
    _HDM._JOB.update(orgs=orgs, dagen=int(b.get('days') or 30), eind=time.time())
    return {'configured': True, 'admin': True, 'busy': False, 'done': len(orgs), 'total': len(orgs), 'days': int(b.get('days') or 30), 'error': '', 'orgs': orgs, 'at': time.strftime('%H:%M')}


API['dm.overzicht'] = _dm_overzicht
_HDM.bekend = lambda: ('klaar', {d['domain'] for o in _dm_nep() for d in o['domains']})   # INKY > DMARC & DNS laat deze klanten weg
API['dm.keys.set'] = lambda c, b: (c.L('EasyDMARC gekoppeld (testmodus).'), {})[1]

# ---------- Autotask projecttaken (v2.18)
_AT_TAKEN = [
    {'id': 701, 'soort': 'taak', 'number': 'P20261101.0003', 'title': 'Mailboxen migreren', 'project': 'Migratie naar Microsoft 365', 'projectNumber': 'P20261101.0003',
     'status': 'In Progress', 'assignedResourceroleID': 1, 'mine': True},
    {'id': 702, 'soort': 'taak', 'number': 'P20261101.0003', 'title': 'Intune-inschrijving laptops', 'project': 'Migratie naar Microsoft 365', 'projectNumber': 'P20261101.0003',
     'status': 'New', 'assignedResourceroleID': 1, 'mine': False},
    {'id': 690, 'soort': 'taak', 'number': 'P20260912.0001', 'title': 'MFA uitrollen', 'project': 'Beveiliging op orde', 'projectNumber': 'P20260912.0001',
     'status': 'In Progress', 'assignedResourceroleID': 1, 'mine': True}]
# Projecten en taken in de nep-Autotask: de echte h_autotask.at.taken draait erop (v2.22.1: eerst project, dan taak)
_NEP_AT.projecten = [
    {'id': 61, 'companyID': 101, 'projectName': 'Migratie naar Microsoft 365', 'projectNumber': 'P20261101.0003', 'status': 1, 'createDateTime': '2026-11-01T08:00:00Z'},
    {'id': 60, 'companyID': 101, 'projectName': 'Beveiliging op orde', 'projectNumber': 'P20260912.0001', 'status': 2, 'createDateTime': '2026-09-12T08:00:00Z'},
    {'id': 59, 'companyID': 101, 'projectName': 'Nieuwe kantoorlocatie', 'projectNumber': 'P20260801.0002', 'status': 1, 'createDateTime': '2026-08-01T08:00:00Z'},
    {'id': 58, 'companyID': 101, 'projectName': 'Oud project', 'projectNumber': 'P20250101.0001', 'status': 5, 'createDateTime': '2025-01-01T08:00:00Z'}]
_NEP_AT.taken = [
    {'id': 701, 'projectID': 61, 'title': 'Mailboxen migreren', 'status': 1, 'assignedResourceID': 30, 'assignedResourceRoleID': 1, 'createDateTime': '2026-11-02T08:00:00Z'},
    {'id': 702, 'projectID': 61, 'title': 'Intune-inschrijving laptops', 'status': 1, 'assignedResourceID': 31, 'assignedResourceRoleID': 1, 'createDateTime': '2026-11-03T08:00:00Z'},
    {'id': 703, 'projectID': 61, 'title': 'Gebruikers informeren', 'status': 5, 'assignedResourceID': 30, 'assignedResourceRoleID': 1, 'createDateTime': '2026-11-01T09:00:00Z'},
    {'id': 690, 'projectID': 60, 'title': 'MFA uitrollen', 'status': 2, 'assignedResourceID': 30, 'assignedResourceRoleID': 1, 'createDateTime': '2026-09-13T08:00:00Z'},
    {'id': 691, 'projectID': 60, 'title': 'Voorwaardelijke toegang inrichten', 'status': 1, 'assignedResourceID': 31, 'assignedResourceRoleID': 1, 'createDateTime': '2026-09-14T08:00:00Z'}]

# ---------- Intune-beheer (v2.18)
_IN_PROF = [
    {'id': 'p1', 'kind': 'dc', 'type': 'Sjabloon', 'template': 'Apparaatbeperkingen', 'odata': '', 'name': 'Windows - Basisbeveiliging', 'desc': 'Standaard voor alle laptops',
     'platform': 'Windows', 'modified': '2026-10-02T09:00:00Z', 'assignments': [{'kind': 'all_devices', 'groupId': None, 'name': 'Alle apparaten', 'intent': None}]},
    {'id': 'p2', 'kind': 'sc', 'type': 'Settings catalog', 'template': '42 instellingen', 'odata': '', 'name': 'Windows - OneDrive Known Folder Move', 'desc': '',
     'platform': 'Windows', 'modified': '2026-09-12T09:00:00Z', 'assignments': [{'kind': 'group', 'groupId': 'gr2', 'name': 'Intune - Laptops', 'intent': None}]},
    {'id': 'p3', 'kind': 'cp', 'type': 'Nalevingsbeleid', 'template': 'Naleving', 'odata': '', 'name': 'Android - Naleving', 'desc': '', 'platform': 'Android Enterprise',
     'modified': '2026-08-01T09:00:00Z', 'assignments': []}]
_IN_APPS = [
    {'id': 'a1', 'name': 'Microsoft 365 Apps voor Windows', 'publisher': 'Microsoft', 'type': 'Microsoft 365 Apps', 'odata': 'officeSuiteApp', 'platform': 'Windows',
     'created': '2025-03-01T09:00:00Z', 'state': 'published', 'assignments': [{'kind': 'all_devices', 'groupId': None, 'name': 'Alle apparaten', 'intent': 'required'}]},
    {'id': 'a2', 'name': 'Bedrijfsportal', 'publisher': 'Microsoft Corporation', 'type': 'Microsoft Store-app', 'odata': 'winGetApp', 'platform': 'Windows',
     'created': '2025-03-01T09:00:00Z', 'state': 'published', 'assignments': [{'kind': 'all_users', 'groupId': None, 'name': 'Alle gebruikers', 'intent': 'available'}]}]
_IN_ENROLL = {'restrictions': [
    {'id': 'r1', 'odata': '#microsoft.graph.deviceEnrollmentPlatformRestrictionsConfiguration', 'name': 'Standaard', 'priority': 0, 'default': True, 'assignments': [],
     'platform': p, 'field': f, 'blocked': b, 'personalBlocked': pb, 'min': '', 'max': ''}
    for p, f, b, pb in (('windows', 'windowsRestriction', False, True), ('android', 'androidRestriction', True, False),
                        ('androidForWork', 'androidForWorkRestriction', False, False), ('ios', 'iosRestriction', False, True), ('mac', 'macOSRestriction', True, False))],
    'limits': [{'id': 'l1', 'odata': '', 'name': 'Standaard', 'priority': 0, 'default': True, 'assignments': [], 'limit': 5}],
    'whfb': {'id': 'w1', 'state': 'enabled', 'pinMinimumLength': 6, 'pinMaximumLength': 127, 'pinUppercaseCharactersUsage': 'allowed', 'pinLowercaseCharactersUsage': 'allowed',
             'pinSpecialCharactersUsage': 'allowed', 'securityDeviceRequired': True, 'unlockWithBiometricsEnabled': True, 'enhancedBiometricsState': 'notConfigured',
             'pinExpirationInDays': 0, 'pinPreviousBlockCount': 0, 'remotePassportEnabled': False, 'securityKeyForSignIn': 'notConfigured'},
    'esp': [{'id': 'e1', 'name': 'Standaard', 'priority': 0, 'default': True, 'assignments': [], 'showInstallationProgress': True, 'installProgressTimeoutInMinutes': 60,
             'customErrorMessage': 'Neem contact op met de servicedesk.', 'blockDeviceSetupRetryByUser': False, 'allowDeviceResetOnInstallFailure': True}],
    'mdm': {'id': '0000000a-0000-0000-c000-000000000000', 'appliesTo': 'all', 'groups': []},
    'gplay': {'bound': True, 'status': 'boundAndValidated', 'owner': 'beheer@voorbeeld.nl', 'sync': '2026-11-20T08:00:00Z', 'fullyManaged': True},
    'androidProfiles': [{'id': 'ap1', 'name': 'Volledig beheerd', 'mode': 'corporateOwnedFullyManaged', 'devices': 4, 'token': True, 'expires': '2027-01-20T08:00:00Z', 'created': ''}],
    'errors': {}}
API['in.profiles'] = lambda c, b: (time.sleep(0.3), {'profiles': _IN_PROF, 'partial': []})[1]
API['in.profile.status'] = lambda c, b: {'overview': {'success': 12, 'error': 1, 'conflict': 0, 'pending': 2, 'na': 0} if b['kind'] in ('dc', 'cp') else None}
API['in.apps'] = lambda c, b: (time.sleep(0.3), {'apps': _IN_APPS})[1]
API['in.app.status'] = lambda c, b: {'summary': {'installed': 14, 'failed': 1, 'pending': 0, 'notInstalled': 2, 'na': 0}}
API['in.store.search'] = lambda c, b: {'results': [{'id': '9WZDNCRFJ3PZ', 'name': 'Bedrijfsportal', 'publisher': 'Microsoft Corporation'}, {'id': 'XP8LFCZM790F6B', 'name': '7-Zip', 'publisher': 'Igor Pavlov'}]}
API['in.enroll'] = lambda c, b: (time.sleep(0.3), _IN_ENROLL)[1]
for _k in ('in.profile.assign', 'in.profile.delete', 'in.app.assign', 'in.app.delete', 'in.app.add', 'in.whfb.set', 'in.esp.set', 'in.restrict.set', 'in.limit.set',
           'in.mdm.set', 'in.android.create', 'in.android.token', 'in.android.delete'):
    API[_k] = (lambda k: lambda c, b: (c.L(f'{k} uitgevoerd (testmodus).'), {})[1])(_k)
# Standaardinrichting (v2.137): de echte code op een nagebootste Intune-omgeving
from . import h_klantstandaard as _KS, mock_intune as _MI  # noqa: E402
_STD: dict = {}
_KS_DOE = _KS._uitvoeren
_STD_UPD = {'ok': False}


def _std_ctx(c):
    g = _STD.setdefault(c.tid, _MI.NepIntune())
    return SimpleNamespace(g=g, L=c.L, tid=c.tid, naam=c.naam, t=SimpleNamespace(id=str(uuid.uuid5(uuid.NAMESPACE_DNS, c.tid or 'test')), naam='Testklant', cache=lambda k, fn, ttl=0, vers=False: fn(), weg=lambda *a: None, rechten_nu=lambda: ''),
                           staat=c.staat)


def _std_updates_zet(c, f):
    _STD_UPD['ok'] = True
    return 'Via Intune ingesteld voor 6 computers.'


_KS._updates = lambda c, f: [_KS._punt('Updates zijn geregeld voor elke computer', 'ok' if _STD_UPD['ok'] else 'mist', 'Via Intune' if _STD_UPD['ok'] else '6 computers zonder patchbeheer')]
_KS._updates_zet = _std_updates_zet
_KS._uitvoeren = lambda c, k, b: (time.sleep(0.6), _KS_DOE(_std_ctx(c), k, b))[1]
API['std.stand'] = lambda c, b: (time.sleep(0.5), _KS.std_stand(_std_ctx(c), b))[1]
API['std.zet'] = lambda c, b: _KS.std_zet(_std_ctx(c), b)
_STD_KOPIE: dict = {}
_KS.V._opslaan, _KS.V._laden = _STD_KOPIE.__setitem__, _STD_KOPIE.get
API['std.vervangen'] = lambda c, b: _KS.V.std_vervangen(_std_ctx(c), b)
API['std.terug'] = lambda c, b: _KS.V.std_terug(_std_ctx(c), b)
# Standaardinrichting Mac (v2.165): zelfde nagebootste Intune, met een paar Macs en een bestaand profiel dat afwijkt
from . import h_macapple as _MA, h_macstandaard as _MS  # noqa: E402
_MS_DOE = _MS._uitvoeren


def _mac_ctx(c):
    x = _std_ctx(c)
    if not x.g.macs:
        x.g.macs = [{'id': 'mac1', 'deviceName': 'MacBook-Pro-Anouk', 'serialNumber': 'C02TEST00001', 'userDisplayName': 'Anouk de Vries', 'osVersion': '26.1', 'isEncrypted': True, 'complianceState': 'compliant', 'managedDeviceOwnerType': 'company'},
                    {'id': 'mac2', 'deviceName': 'iMac-Receptie', 'serialNumber': 'C02TEST00002', 'userDisplayName': 'Receptie', 'osVersion': '14.7.2', 'isEncrypted': False, 'complianceState': 'noncompliant', 'managedDeviceOwnerType': 'personal'},
                    {'id': 'mac3', 'deviceName': 'MacBook-Air-Bram', 'serialNumber': 'C02TEST00003', 'userDisplayName': 'Bram Jansen', 'osVersion': '15.6', 'isEncrypted': True, 'complianceState': 'unknown', 'managedDeviceOwnerType': 'personal'}]
        slot = _MS._slot({})[1]
        slot['groupSettingCollectionValue'][0]['children'][0]['simpleSettingValue']['value'] = 3600
        x.g.d['sc']['macoud'] = {'id': 'macoud', 'name': 'Mac schermbeveiliging', 'platforms': 'macOS', 'technologies': 'mdm', 'settings': [{'settingInstance': slot}],
                                 'assignments': [{'target': {'@odata.type': '#microsoft.graph.allDevicesAssignmentTarget'}}]}
    return x


_MA._opslaan = lambda naam, data: 'C:\\Users\\test\\Downloads\\' + naam
_MS._adres = lambda uid: f'https://pinotage.rmm.datto.com/download-agent/mac/{uid}'
_MS._rmm_macs = lambda uids: [{'name': 'MacBook-Pro-Anouk', 'av': 'Datto AV', 'avStatus': 'RunningAndUpToDate'}, {'name': 'iMac-Receptie', 'av': '', 'avStatus': 'NotDetected'}]
_MS._uitvoeren = lambda c, k, b: (time.sleep(0.4), _MS_DOE(_mac_ctx(c), k, b))[1]
for _k, _fn in {'mstd.stand': _MS.mstd_stand, 'mstd.zet': _MS.mstd_zet, 'mstd.serie': _MS.mstd_serie, 'mstd.zakelijk': _MS.mstd_zakelijk, 'mstd.cert.csr': _MA.cert_csr, 'mstd.cert.zet': _MA.cert_zet,
                'mstd.ade.start': _MA.ade_start, 'mstd.ade.token': _MA.ade_token, 'mstd.ade.sync': _MA.ade_sync}.items():
    API[_k] = (lambda fn: lambda c, b: (time.sleep(0.4), fn(_mac_ctx(c), b))[1])(_fn)
from . import h_printbeheer as _HPB0  # noqa: E402
_HPB_ECHT = {k: getattr(_HPB0, k) for k in ('_groep_leden', '_lid', '_bestaande_ids', '_groep_op_naam', '_groep_weg')}
# Kioskcomputers (v2.167): zelfde nagebootste Intune, met het Windows 10-sjabloon dat op Windows 11 niet werkt. Computers melden zich na elkaar.
from . import h_kiosk as _KI  # noqa: E402
_KI_DOE = _KI._uitvoeren


def _kiosk_ctx(c):
    x = _std_ctx(c)
    if 'kioud' not in x.g.d['dc']:
        G = '#microsoft.graph.'
        for i, d in enumerate(x.g.dev):
            d.setdefault('osVersion', '10.0.19045.5011' if i == 4 else '10.0.26100.7171')
            d.setdefault('skuFamily', 'Enterprise')
            d['lastSyncDateTime'] = datetime.now(timezone.utc).isoformat()
        x.g.d['groepen']['gkiosk'] = {'id': 'gkiosk', 'displayName': 'OBS Kiosk Devices', 'lid': [{'id': f'obj-e{i}', 'displayName': f'LT-{i:02}', '@odata.type': G + 'device'} for i in (0, 1, 2)]}
        w = lambda n, p, **k: {'@odata.type': G + 'windowsKioskWin32App', 'name': n, 'classicAppPath': p, 'startLayoutTileSize': 'medium', **k}   # noqa: E731
        x.g.d['dc']['kioud'] = {'id': 'kioud', '@odata.type': G + 'windowsKioskConfiguration', 'displayName': 'Kiosk theorieborden', 'assignments': [{'target': {'@odata.type': G + 'groupAssignmentTarget', 'groupId': 'gkiosk'}}],
                                'kioskProfiles': [{'profileName': 'Theorie', 'appConfiguration': {'@odata.type': G + 'windowsKioskMultipleApps', 'allowAccessToDownloadsFolder': True, 'showTaskBar': True, 'apps': [
                                    w('Word', 'C:\\Program Files\\Microsoft Office\\root\\Office16\\WINWORD.EXE'), w('OneDrive', 'C:\\Program Files\\Microsoft OneDrive\\OneDrive.exe'),
                                    w('Task Manager', 'C:\\Windows\\System32\\Taskmgr.exe'), w('Verkenner', 'C:\\Windows\\explorer.exe'), w('Paint', 'C:\\Windows\\System32\\mspaint.exe'), w('Kladblok', 'C:\\Windows\\System32\\notepad.exe'),
                                    w('Microsoft Edge', 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe', autoLaunch=True), w('Foxit PDF Reader', 'C:\\Program Files (x86)\\Foxit Software\\Foxit PDF Reader\\FoxitPDFReader.exe'),
                                    w('Lesplanner', 'C:\\Program Files\\Lesplanner\\Lesplanner.exe'), w('Schermtoetsenbord', 'C:\\Windows\\System32\\osk.exe')]},
                                    'userAccountsConfiguration': [{'@odata.type': G + 'windowsKioskAzureADUser', 'userPrincipalName': _users(_dom())[0]['upn']}]}]}
    return x


@functools.lru_cache(None)
def _kiosk_sleutel(i):
    from cryptography.hazmat.primitives.asymmetric import rsa
    return base64.b64encode(rsa.generate_private_key(65537, 2048).public_key().public_numbers().n.to_bytes(256, 'big')).decode()


def _kiosk_aan(spec, d, n):
    a = spec['auto'].get(d['id'])
    return {'k': _kiosk_sleutel(d['id'])} | ({'af': _KI.A.afdruk(a['blob']), 'ai': int(n == 0), 'ab': ['slot=15'] if n == 1 else []} if a else {})


def _kiosk_melden(g):
    """Doet na wat de computers terugmelden: de eerste werkt, de tweede mist een programma, bij de derde is het account beheerder, de rest heeft nog niets gemeld."""
    for i, s in g.d['scr'].items():
        spec = _KI.lees_spec(base64.b64decode(s.get('scriptContent') or '').decode('utf-8', 'ignore'))
        if not spec:
            continue
        leden = [x['id'] for x in g.d['groepen'].get(spec['groupId'], {}).get('lid') or []]
        rij = [d for d in g.dev if 'obj-' + d['azureADDeviceId'] in leden]
        s['deviceRunStates'] = [{'id': f"{i}:{d['id']}", 'runState': 'success', 'lastStateUpdateDateTime': datetime.now(timezone.utc).isoformat(), 'managedDevice': {'id': d['id'], 'deviceName': d['deviceName']},
                                 'resultMessage': _KI.UIT + json.dumps({'v': _KI.maak_xml(spec)[1], 'n': spec['ronde'], 'c': 'ok', 'z': 0, 'e': '', 'mis': [len(spec['apps']) - 1] if n == 1 else [], 'lnk': [], 'id': [],
                                                                        'adm': [0] if n == 2 else [], 'ses': [0] if n == 0 else [], 'wie': [0], **_kiosk_aan(spec, d, n), **({'bg': spec['beeld']['af'], 'bz': int(n == 0)} if spec['beeld'] and n != 1 else {}),
                                                                        'sa': [f"0,{int(n == 0)},{int(n < 2)},{len(spec['mappen']) if n == 0 else 0}"] if n < 2 else [], 'sb': [], 'sc': '50076' if n == 1 else '', 'se': '', 'ic': []})} for n, d in enumerate(rij[:3])]


def _kiosk(fn):
    def doe(c, b):
        time.sleep(0.3)
        x = _kiosk_ctx(c)
        if (b.get('spec') or {}).get('users'):
            b = {**b, 'spec': {**b['spec'], 'users': [{**u, 'id': u['id'] if len(str(u.get('id'))) == 36 else str(uuid.uuid5(uuid.NAMESPACE_DNS, u['upn']))} for u in b['spec']['users']]}}
        if fn is _KI.kiosk_stand:
            _kiosk_melden(x.g)
        return fn(x, b)
    return doe


from . import h_sharepoint as _SPH  # noqa: E402
_KI_SITES = _SPH.sp_sites
_SPH.sp_sites = lambda c, b: {'sites': [{'url': u, 'title': u.rsplit('/', 1)[-1], 'groupId': i} for i, u in _MI.sites(c.g).items()]} if isinstance(getattr(c, 'g', None), _MI.NepIntune) else _KI_SITES(c, b)
_KI._opslaan = lambda naam, data: 'C:\\Users\\test\\Downloads\\' + naam
_KI._uitvoeren = lambda c, *a: (time.sleep(0.4), _KI_DOE(_kiosk_ctx(c), *a))[1]
for _k, _fn in {'stand': _KI.kiosk_stand, 'keuzes': _KI.kiosk_keuzes, 'overnemen': _KI.kiosk_overnemen, 'lijst': _KI.kiosk_lijst, 'voorbeeld': _KI.kiosk_voorbeeld, 'zet': _KI.kiosk_zet, 'controle': _KI.kiosk_controle,
                'herstart': _KI.kiosk_herstart, 'weg': _KI.kiosk_weg, 'aanmelden': _KI.kiosk_aanmelden, 'achtergrond': _KI.kiosk_achtergrond, 'proef': _KI.kiosk_proef,
                'sites': _KI.kiosk_sites, 'bibliotheken': _KI.kiosk_bibliotheken, 'mappen': _KI.kiosk_mappen}.items():
    API['kiosk.' + _k] = _kiosk(_fn)
# Bureaubladachtergrond (v2.172): er staat al een achtergrond via een gewoon Intune-profiel; computers melden zich stap voor stap.
from . import h_achtergrond as _AC  # noqa: E402


def _ach(fn):
    def doe(c, b):
        time.sleep(0.3)
        x, G = _kiosk_ctx(c), '#microsoft.graph.'
        if 'oudbeeld' not in x.g.d['dc'] and not getattr(x.g, 'achtergrond', False):
            x.g.achtergrond = True
            x.g.d['dc']['oudbeeld'] = {'id': 'oudbeeld', '@odata.type': G + 'windows10CustomConfiguration', 'displayName': 'Achtergrond bedrijf (oud)', 'assignments': [{'target': {'@odata.type': G + 'allDevicesAssignmentTarget'}}],
                                       'omaSettings': [{'displayName': 'Achtergrond', 'omaUri': './Vendor/MSFT/Personalization/DesktopImageUrl', 'value': 'https://www.voorbeeld.nl/achtergrond.jpg'}]}
        if fn is _AC.ach_stand:
            for s in x.g.d['scr'].values():
                if _AC.NAAM.fullmatch(str(s.get('displayName'))):
                    s['deviceRunStates'] = [{'runState': 'fail' if n == 2 else 'success', 'resultMessage': 'De afbeelding kwam beschadigd aan.' if n == 2 else _AC.KLAAR if n < 2 else 'Deel 1 ontvangen, de rest volgt.',
                                             'managedDevice': {'id': d['id'], 'deviceName': d['deviceName']}} for n, d in enumerate(x.g.dev[:4])]
        return fn(x, b)
    return doe


for _k, _fn in {'stand': _AC.ach_stand, 'beeld': _AC.ach_beeld, 'zet': _AC.ach_zet, 'weg': _AC.ach_weg, 'sync': _AC.ach_sync, 'oud.uit': _AC.ach_oud_uit}.items():
    API['ach.' + _k] = _ach(_fn)
# Android-tablets (v2.170): een set van de klant zelf waarbij wifi niet werkt, met twee tablets.
from . import h_tablets as _TB  # noqa: E402
_TB_DOE = _TB._uitvoeren


def _tablet_ctx(c):
    x = _std_ctx(c)
    _STD_G[0] = x.g
    x.g._token = lambda: 'test'
    if 'tabel' not in x.g.d['dc']:
        G = '#microsoft.graph.'
        doel = {'@odata.type': G + 'groupAssignmentTarget', 'groupId': 'gtab'}
        x.g.d['groepen']['gtab'] = {'id': 'gtab', 'displayName': 'Tablets magazijn', 'membershipRule': '(device.enrollmentProfileName -eq "Magazijn")'}
        x.g.d['aprof']['tabins'] = {'id': 'tabins', 'displayName': 'Magazijn', 'enrollmentMode': 'corporateOwnedDedicatedDevice', 'enrolledDeviceCount': 2, 'tokenValue': '40218857713320945566',
                                    'tokenExpirationDateTime': '2028-03-01T09:00:00Z', 'qrCodeImage': {'type': 'image/png', 'value': _MI.QR}}
        for k, naam, pak in (('tmhs', 'Managed Home Screen', _TB.MHS), ('tedge', 'Microsoft Edge', 'com.microsoft.emmx'), ('tscan', 'Voorraadscanner', 'nl.voorbeeld.scanner')):
            x.g.d['apps'][k] = {'id': k, '@odata.type': G + 'androidManagedStoreApp', 'displayName': naam, 'packageId': pak, 'publisher': 'Maker', 'assignments': [{'intent': 'required', 'target': doel}]}
        x.g.d['dc']['tabel'] = {'id': 'tabel', '@odata.type': _TB.SOORT, 'displayName': 'Kiosk tablets magazijn', 'kioskModeUseManagedHomeScreenApp': 'multiAppMode', 'enrollmentProfile': 'dedicatedDevice',
                                'kioskModeWiFiConfigurationEnabled': True, 'wifiBlockEditConfigurations': True, 'kioskModeMediaVolumeConfigurationEnabled': True, 'kioskModeScreenOrientation': 'landscape',
                                'kioskModeApps': [{'name': 'Microsoft Edge', 'appId': 'com.microsoft.emmx'}, {'name': 'Voorraadscanner', 'appId': 'nl.voorbeeld.scanner'}], 'assignments': [{'target': doel}]}
        nu = datetime.now(timezone.utc).isoformat()
        x.g.dev += [{'id': f'tab{i}', 'deviceName': f'TAB-{i:02}', 'azureADDeviceId': f'etab{i}', 'operatingSystem': 'AndroidEnterprise', 'osVersion': '15', 'manufacturer': 'samsung', 'model': 'SM-X210',
                     'serialNumber': f'R9TX{i}0ABC', 'lastSyncDateTime': nu, 'enrollmentProfileName': 'Magazijn', 'managedDeviceOwnerType': 'company'} for i in (1, 2)]
    return x


_TB._opslaan = _KI._opslaan
_TB_WINKEL = [('com.fullykiosk.emm', 'Fully Kiosk Browser & App Lockdown', 'Fully Factory'), ('com.whatsapp.w4b', 'WhatsApp Business', 'WhatsApp LLC'), ('com.whatsapp', 'WhatsApp Messenger', 'WhatsApp LLC'),
              ('com.adobe.reader', 'Adobe Acrobat Reader', 'Adobe'), ('nl.voorbeeld.zorg', 'Voorbeeld Zorg', 'Voorbeeld B.V.'), ('com.microsoft.office.outlook', 'Microsoft Outlook', 'Microsoft Corporation')]
_TB.PL.zoek = lambda q: (time.sleep(0.5), [{'pkg': p, 'name': n, 'maker': m, 'icon': ''} for p, n, m in _TB_WINKEL if q.lower() in f'{n} {p}'.lower()])[1]   # nooit echt naar Google in de testmodus
_TB.PL.app_info = lambda p: next(({'name': n, 'maker': m, 'icon': ''} for k, n, m in _TB_WINKEL if k == p), None)


def _tablet_plaats(s, m, url, data=None, **k):   # uploaden van een achtergrond: blijft in het geheugen
    import types
    taal = url.split('/localizations/')[1].split('/')[0]
    nr = len(_TB_BEELD) + 1
    _TB_BEELD[f'https://aadcdn.voorbeeld.test/tablet{nr}'] = data
    _STD_G[0].talen[taal].update(cdnList=['aadcdn.voorbeeld.test/'], backgroundImageRelativeUrl=f'tablet{nr}')
    return types.SimpleNamespace(status_code=204)


_TB_BEELD: dict = {}
_STD_G: list = [None]
_TB.h_tablets_beeld._verstuur = _tablet_plaats
_TB.h_tablets_beeld._org = lambda c: 'org'
_TB.h_tablets_beeld.HS._haal = (lambda echt: lambda url, *a: (_TB_BEELD[url], 'image/jpeg', url) if url in _TB_BEELD else echt(url, *a))(_TB.h_tablets_beeld.HS._haal)
_TB._uitvoeren = lambda c, *a: (time.sleep(0.4), _TB_DOE(_tablet_ctx(c), *a))[1]
for _k, _fn in {'stand': _TB.tablet_stand, 'alles': _TB.tablet_alles, 'app': _TB.tablet_app, 'zoek': _TB.tablet_zoek, 'app.erbij': _TB.tablet_app_erbij, 'sync': _TB.tablet_sync, 'zet': _TB.tablet_zet, 'herstel': _TB.tablet_herstel, 'weg': _TB.tablet_weg, 'qr': _TB.tablet_qr, 'pdf': _TB.tablet_pdf, 'beeld': _TB.h_tablets_beeld.tablet_beeld, 'beeld.zet': _TB.h_tablets_beeld.tablet_beeld_zet}.items():
    API['tablet.' + _k] = (lambda fn: lambda c, b: (time.sleep(0.3), fn(_tablet_ctx(c), b))[1])(_fn)
# Bewerkprinter (v2.169): zelfde nagebootste Intune, met een paar ARM-laptops. Na het aanvinken melden de laptops zich na elkaar.
from . import h_bewerkprinter as _BW  # noqa: E402
_BW_DOE = _BW._klaarzetten
_BW._put = lambda s, url, data, kop, slaap=None: (time.sleep(0.15), 201)[1]
_BW.keur_zip = lambda data: '11.1.1.28366'


def _bw_ctx(c):
    x = _std_ctx(c)
    if not x.g.mensen:
        for i, u in enumerate(_users(_dom())[:14]):
            uid = str(uuid.uuid5(uuid.NAMESPACE_DNS, u['upn']))
            x.g.mensen.append({'id': uid, 'displayName': u['name'], 'userPrincipalName': u['upn'], 'userType': 'Member', 'assignedLicenses': [{}]})
            if i < 6:   # alleen de laptops, niet de tablets
                x.g.dev[i].update(userId=uid, cpu=['arM64', 'arM64', 'x64', 'arM64', 'x64', 'arM64'][i])
        x.g.dev[5]['usersLoggedOn'] = [{'userId': x.g.mensen[i]['id'], 'lastLogOnDateTime': d} for i, d in ((5, '2026-12-01T09:00:00Z'), (7, '2026-12-28T09:00:00Z'))]
    return x


def _bw(fn):
    def doe(c, b):
        time.sleep(0.4)
        x = _bw_ctx(c)
        if fn is _BW.bw_stand:   # eerste laptop klaar, tweede mislukt op het formaat, de rest wacht nog
            leden = [m['id'] for g in x.g.d['groepen'].values() if g['displayName'] == _BW.JA for m in g.get('lid') or []]
            rij = [d for d in x.g.dev if d.get('userId') in leden and not d.get('usersLoggedOn') and d.get('cpu') == 'arM64']
            x.g.rapport = [(d['id'], [1, 2][n], [0, 75][n]) for n, d in enumerate(rij[:2])]
        return fn(x, b)
    return doe


_BW._klaarzetten = lambda c, *a: _BW_DOE(SimpleNamespace(**vars(_bw_ctx(c)), _stap=getattr(c, '_stap', None)), *a)
for _k, _fn in {'stand': _BW.bw_stand, 'gebruikers': _BW.bw_gebruikers, 'formaat': _BW.bw_formaat, 'weg': _BW.bw_weg}.items():
    API['prt.bw.' + _k] = _bw(_fn)
API['std.sleutels'] = lambda c, b: _KS.std_sleutels(_std_ctx(c), b)
API['std.scherm'] = lambda c, b: (time.sleep(0.4), _KS.std_scherm(_std_ctx(c), b))[1]
_OD_MOCK: dict = {}   # OneDrive aanmaken (v2.164.3): eerst inloggen met het klantaccount, daarna in de wachtrij, na 8 seconden klaar


def _mock_onedrive(c, b):
    from .h_spmappen import KlantLoginNodig
    time.sleep(0.6)
    at = _OD_MOCK.get(b['id'])
    if at and time.time() - at > 8:
        return {'exists': True, 'url': 'https://voorbeeld-my.sharepoint.com/personal/medewerker', 'usedGb': 0, 'usedMb': 1, 'totalGb': 1024.0, 'deletedGb': 0, 'state': 'normal', 'modified': '', 'created': ''}
    if not b.get('provision') or at:
        return {'exists': False, **({'queued': True} if at else {})}
    if not _OD_LOGIN.get(c.t.id):
        raise KlantLoginNodig('Microsoft laat OneDrive alleen aanmaken via zijn eigen SharePoint-beheertool. Log daar een keer in voor deze klant (Gebruikers beheren > gebruiker > OneDrive); dat geldt tot je de app sluit.', 403)
    if _OD_LOGIN[c.t.id] == 'eigen':   # je Justdata-account geweigerd: ander account kiezen
        raise KlantLoginNodig('Microsoft weigert dit voor test@justdata.nl. Kies een ander account: een globale beheerder of SharePoint-beheerder van de klant.', 403)
    _OD_MOCK[b['id']] = time.time()
    return {'exists': False, 'queued': True}


API['user.onedrive'] = _mock_onedrive
_OD_LOGIN: dict = {}
API['user.onedrivelogin'] = lambda c, b: (time.sleep(1), _OD_LOGIN.update({c.t.id: 'klant' if b.get('other') else 'eigen'}), {'account': 'test'})[2]
_od_bulk = API['users.bulkonedrive']


def _mock_odbulk(c, b):
    if not _OD_LOGIN.get(c.t.id):
        _mock_onedrive(c, {'id': 'login', 'provision': True})
    from . import klussen
    return klussen.start(c, 'OneDrive aanmaken', list(b['ids']), lambda sub, i: (time.sleep(0.3), {'status': 'Wordt aangemaakt'})[1], lambda i: f'Gebruiker {i}')


API['users.bulkonedrive'] = _mock_odbulk
_KS.D.sites = lambda tid, naam: [{'uid': '11111111-2222-4333-8444-555555555555', 'name': 'Testklant'}, {'uid': '11111111-2222-4333-8444-666666666666', 'name': 'Testklant filiaal'}]
_KS.D.adres = lambda uid: f'https://pinotage.rmm.datto.com/download-agent/windows/{uid}'
API['std.namen'] = lambda c, b: (time.sleep(0.4), _KS.D.std_namen(_std_ctx(c), b))[1]


def _std_hernoem(c, b):
    g = _std_ctx(c).g
    for x in b['items']:
        g.post(f"{_KS.D.BETA}/deviceManagement/managedDevices/{x['id']}/setDeviceName", {'deviceName': x['new']})
    return _KS.klussen.start(c, 'Computers een andere naam geven', b['items'], lambda sub, x: {'tekst': f"Heet na de volgende herstart {x['new']}."}, lambda x: x['new'])


API['std.hernoem'] = _std_hernoem
from . import h_klantteams as _KT, h_spmappen as _KTS  # noqa: E402
_KT._sites = lambda c: _MI.sites(c.g)
_kts_req = _KTS._req


def _kt_req(c, site, methode, pad, **k):
    if not isinstance(c.g, _MI.NepIntune):
        return _kts_req(c, site, methode, pad, **k)
    if not _SPM_KLANT['acc'] and not _SPM_APP['active']:
        raise _HSPM.KlantLoginNodig('Microsoft laat je Justdata-account niet in de inhoud van SharePoint-sites.', 403)
    time.sleep(0.3)
    return _MI.sp_req(c, site, methode, pad, **k)


_KTS._req = _kt_req
_KT_DOE = _KT._uitvoeren
_KT._uitvoeren = lambda c, k: (time.sleep(1), _KT_DOE(_std_ctx(c), k))[1]
API['std.teams.stand'] = lambda c, b: (time.sleep(0.4), _KT.std_teams_stand(_std_ctx(c), b))[1]
API['std.teams.libs'] = lambda c, b: (time.sleep(0.3), _KT.std_teams_libs(_std_ctx(c), b))[1]
API['std.teams.zet'] = lambda c, b: _KT.std_teams_zet(_std_ctx(c), b)
API['in.android.qr'] = lambda c, b: {'name': 'Volledig beheerd', 'token': 'ABCDEFGH', 'expires': '2027-01-20T08:00:00Z', 'qr': ''}

# ---------- Back-upcontrole als sessie (v2.19)
_BK_SES: dict = {}


def _bk_ses_uit():
    if not _BK_SES:
        return None
    m = int((time.time() - _BK_SES['t']) // 60)
    return {'ticket': 'T20261127.0007', 'titel': 'Back-upcontrole', 'sinds': time.strftime('%H:%M', time.localtime(_BK_SES['t'])), 'minuten': m,
            'afgerond': max(15, -(-max(m, 1) // 15) * 15), 'items': _BK_SES['items']}


API['at.bk.status'] = lambda c, b: {'configured': True, 'session': _bk_ses_uit()}
API['at.bk.start'] = lambda c, b: (_BK_SES.update(t=time.time(), items=[]), {'session': _bk_ses_uit()})[1]
API['at.bk.stop'] = lambda c, b: (_BK_SES.clear(), c.L('Back-upcontrole afgerond (testmodus).'), {'booked': 1})[2]
_bk_afv_oud = API['bk.afvinken']


def _bk_afv_ses(c, b):
    r = _bk_afv_oud(c, b)
    if _BK_SES:
        _BK_SES['items'] += [{'klant': k, 'uitkomst': b['result'], 'opmerking': b.get('note', ''), 'om': time.strftime('%H:%M')} for k in b['customers']]
    return r


API['bk.afvinken'] = _bk_afv_ses

# ---------- SharePoint-mapmachtigingen (v2.19)
_SPM_PERMS = {None: [{'id': 3, 'name': 'Data - Eigenaars', 'kind': 'SharePoint-groep', 'email': '', 'roles': ['Volledig beheer'], 'spGroup': True},
                     {'id': 4, 'name': 'Data - Leden', 'kind': 'SharePoint-groep', 'email': '', 'roles': ['Bewerken'], 'spGroup': True}],
              11: [{'id': 3, 'name': 'Data - Eigenaars', 'kind': 'SharePoint-groep', 'email': '', 'roles': ['Volledig beheer'], 'spGroup': True},
                   {'id': 21, 'name': 'Jan de Vries', 'kind': 'Gebruiker', 'email': 'jan@voorbeeld.nl', 'roles': ['Bewerken'], 'spGroup': False}]}
_SPM_LEVELS = [{'key': 'read', 'name': 'Lezen', 'help': 'Bestanden openen en downloaden, niets wijzigen.'},
               {'key': 'edit', 'name': 'Bewerken', 'help': 'Bestanden en mappen toevoegen, wijzigen en verwijderen.'},
               {'key': 'contribute', 'name': 'Bijdragen', 'help': ''}, {'key': 'full', 'name': 'Volledig beheer', 'help': 'Alles, ook machtigingen van anderen wijzigen.'}]
API['spm.sites'] = lambda c, b: {'sites': [{'url': 'https://voorbeeld.sharepoint.com/sites/Data', 'title': 'Data'}, {'url': 'https://voorbeeld.sharepoint.com', 'title': 'Communicatiesite'}]}
API['spm.libs'] = lambda c, b: {'libs': [{'id': 'lib1', 'title': 'Documenten', 'count': 5210, 'unique': False, 'path': '/sites/Data/Shared Documents'}]}
API['spm.folders'] = lambda c, b: {'folders': [] if b['path'].count('/') > 4 else [
    {'name': 'Directie', 'path': b['path'] + '/Directie', 'count': 120, 'itemId': 11, 'unique': True},
    {'name': 'Financieel', 'path': b['path'] + '/Financieel', 'count': 860, 'itemId': 12, 'unique': True},
    {'name': 'Projecten', 'path': b['path'] + '/Projecten', 'count': 3100, 'itemId': 13, 'unique': False}]}
API['spm.perms'] = lambda c, b: {'unique': b.get('itemId') in (11, 12), 'perms': _SPM_PERMS.get(b.get('itemId'), _SPM_PERMS[None]), 'levels': _SPM_LEVELS}
API['spm.groupusers'] = lambda c, b: {'users': [{'name': 'Medewerker Magazijn', 'email': ''}, {'name': 'Klaas Bakker', 'email': ''}]}
for _k in ('spm.grant', 'spm.revoke', 'spm.inherit'):
    API[_k] = (lambda k: lambda c, b: (c.L(f'{k} uitgevoerd (testmodus).'), {})[1])(_k)
API['spm.zoals'] = lambda c, b: (c.L('Maptoegang gekopieerd (testmodus).'), {'folders': ['/Directie', '/Financieel'], 'checked': 2, 'errors': []})[1]


# ---------------------------------------------------------------- Voorwaardelijke toegang (echte omzetting uit h_ca)
from . import h_ca as _hca  # noqa: E402

_CA_ROLLEN = [{'id': '62e90394-69f5-4237-9190-012177145e10', 'name': 'Global Administrator'}, {'id': 'fe930be7-5e62-47db-91af-98c3a49a38b1', 'name': 'User Administrator'},
              {'id': '194ae4cb-b126-40b2-bd5b-6091b380977d', 'name': 'Security Administrator'}, {'id': '29232cdf-9323-42fd-ade2-1d097af3e4de', 'name': 'Exchange Administrator'}]
_CA_LOC = [{'@odata.type': '#microsoft.graph.ipNamedLocation', 'id': 'loc-kantoor', 'displayName': 'Kantoor', 'isTrusted': True,
            'ipRanges': [{'cidrAddress': '203.0.113.10/32'}], 'modifiedDateTime': '2026-10-01T09:00:00Z'},
           {'@odata.type': '#microsoft.graph.countryNamedLocation', 'id': 'loc-landen', 'displayName': 'Toegestane landen', 'countriesAndRegions': ['NL', 'BE', 'DE'],
            'includeUnknownCountriesAndRegions': False, 'countryLookupMethod': 'clientIpAddress'}]
_CA_POL = [dict(_hca._naar_graph({'name': 'MFA voor alle gebruikers', 'state': 'enabled', 'users': {'include': 'all', 'excludeServiceProvider': True}, 'apps': {'include': 'all'},
                                   'grant': {'controls': ['mfa']}}), id='pol-1', modifiedDateTime='2026-11-01T10:00:00Z'),
           dict(_hca._naar_graph({'name': 'Blokkeren buiten toegestane landen', 'state': 'enabledForReportingButNotEnforced', 'users': {'include': 'all', 'excludeServiceProvider': True},
                                   'apps': {'include': 'all'}, 'locations': {'include': ['All'], 'exclude': ['loc-landen']}, 'grant': {'block': True}}), id='pol-2')]


@m('ca.list')
def _m_ca_list(c, b):
    time.sleep(0.3)
    namen = {r['id']: r['name'] for r in _CA_ROLLEN}
    namen.update({x['id']: x['displayName'] for x in _CA_LOC})
    namen.update({'All': 'Alle', 'AllTrusted': 'Alle vertrouwde locaties'})
    return {'policies': [dict(_hca._model(p), modified=p.get('modifiedDateTime', ''), summary=_hca._samenvatting(p, namen)) for p in _CA_POL],
            'locations': [_hca._lijst(x) for x in _CA_LOC], 'roles': _CA_ROLLEN, 'names': namen,
            'strengths': [{'id': '00000000-0000-0000-0000-000000000002', 'name': 'Meervoudige verificatie', 'builtIn': True},
                          {'id': '00000000-0000-0000-0000-000000000004', 'name': 'Phishingbestendige MFA', 'builtIn': True}],
            'portal': 'https://entra.microsoft.com/'}


@m('ca.apps')
def _m_ca_apps(c, b):
    return {'apps': [{'id': '00000003-0000-0ff1-ce00-000000000000', 'name': 'Office 365 SharePoint Online'}, {'id': '00000002-0000-0ff1-ce00-000000000000', 'name': 'Office 365 Exchange Online'}]}


@m('ca.save')
def _m_ca_save(c, b):
    p = b.get('policy') or {}
    if _hca.VERVALLEN in ((p.get('grant') or {}).get('controls') or []) and not (p.get('grant') or {}).get('block'):   # net als Microsoft
        raise ApiFout("De eis 'Goedgekeurde client-app' is door Microsoft gestopt. Kies een andere eis.", 400)
    oud = next((x for x in _CA_POL if x['id'] == p.get('id')), None)
    body = _hca._naar_graph(p, oud)
    if oud:
        oud.clear()
        oud.update(body, id=p['id'])
    else:
        _CA_POL.append(dict(body, id=f'pol-{len(_CA_POL) + 1}'))
    c.L(f"Beleid '{body['displayName']}' opgeslagen.")
    return {}


@m('ca.state')
def _m_ca_state(c, b):
    for x in _CA_POL:
        if x['id'] == b.get('id'):
            x['state'] = b['state']
    return {}


@m('ca.delete')
def _m_ca_delete(c, b):
    _CA_POL[:] = [x for x in _CA_POL if x['id'] != b.get('id')]
    return {}


@m('ca.loc.save')
def _m_ca_loc_save(c, b):
    if b.get('type') == 'ip':
        rng = [_hca._cidr(x) for x in b.get('ranges') or []]
        if not rng:
            raise ApiFout('Vul minstens één IP-adres in.')
        x = {'@odata.type': '#microsoft.graph.ipNamedLocation', 'displayName': b['name'], 'isTrusted': bool(b.get('trusted')), 'ipRanges': rng}
    else:
        x = {'@odata.type': '#microsoft.graph.countryNamedLocation', 'displayName': b['name'], 'countriesAndRegions': b.get('countries') or [],
             'includeUnknownCountriesAndRegions': bool(b.get('unknown')), 'countryLookupMethod': b.get('method') or 'clientIpAddress'}
    oud = next((l for l in _CA_LOC if l['id'] == b.get('id')), None)
    if oud:
        oud.update(x)
    else:
        _CA_LOC.append(dict(x, id=f'loc-{len(_CA_LOC) + 1}'))
    return {}


@m('ca.loc.delete')
def _m_ca_loc_delete(c, b):
    _CA_LOC[:] = [x for x in _CA_LOC if x['id'] != b.get('id')]
    return {}

# ---------- Management (v2.23): servicedeskcijfers nagebootst, de rest komt uit de bestaande (nep)overzichten ----------
from . import h_management as _HMG


def _mg_at(dagen):
    import random
    from datetime import datetime, timedelta
    rnd = random.Random(dagen)
    nu = datetime.now()
    klanten = ['Bakkerij De Korenaar', 'Advocatenkantoor De Wit', 'Installatiebedrijf Bos', 'Stichting Zorgpunt', 'Adviesbureau Meijer', 'Incassobureau Noord',
               'Intern (Justdata)']
    rijen = []
    for i, n in enumerate(klanten):
        c = rnd.randint(4, 40) // (1 + i // 3)
        rijen.append({'id': 100 + i, 'name': n, 'created': c, 'completed': max(0, c - rnd.randint(-3, 6)), 'open': rnd.randint(0, 9),
                      'hours': round(c * rnd.uniform(0.6, 1.8), 1), 'billable': 0.0, 'internal': n.startswith('Intern')})
    for r in rijen:
        r['billable'] = 0.0 if r['internal'] else round(r['hours'] * rnd.uniform(0.6, 0.95), 1)
    rijen.sort(key=lambda r: -r['hours'])
    weken = []
    for w in range(min(13, dagen // 7 + 1), -1, -1):
        d = nu - timedelta(weeks=w)
        j, wk, _ = d.isocalendar()
        weken.append({'week': f'{j}-W{wk:02d}', 'label': f'wk {wk}', 'created': rnd.randint(12, 30), 'completed': rnd.randint(10, 31), 'hours': round(rnd.uniform(20, 45), 1)})
    uren = round(sum(r['hours'] for r in rijen), 1)
    fact = round(sum(r['billable'] for r in rijen), 1)
    mw = [{'name': 'Beheerder Test', 'hours': round(uren * .45, 1), 'billable': round(fact * .5, 1), 'completed': 41},
          {'name': 'Servicedesk Medewerker', 'hours': round(uren * .35, 1), 'billable': round(fact * .35, 1), 'completed': 52},
          {'name': 'Collega Test', 'hours': round(uren * .20, 1), 'billable': round(fact * .15, 1), 'completed': 17}]
    for m in mw:
        m['billablePct'] = round(m['billable'] * 100 / m['hours']) if m['hours'] else None
    created, completed = sum(r['created'] for r in rijen), sum(r['completed'] for r in rijen)
    leeftijd = {'0-7 dagen': 14, '8-30 dagen': 9, '31-90 dagen': 5, 'Ouder dan 90 dagen': 2}
    return {'days': dagen, 'at': nu.strftime('%d-%m-%Y %H:%M'),
            'kpi': {'created': created, 'completed': completed, 'open': sum(leeftijd.values()), 'openOld': 7, 'openVeryOld': 2, 'leadMedian': 1.4, 'leadAvg': 3.8,
                    'within1': 46, 'hours': uren, 'billable': fact, 'billablePct': round(fact * 100 / uren), 'customers': len(rijen) - 1},
            'weeks': weken, 'customers': rijen, 'employees': mw, 'openAge': leeftijd,
            'priorities': [{'label': 'Low', 'count': 17}, {'label': 'Medium', 'count': 9}, {'label': 'High', 'count': 3}, {'label': 'Critical', 'count': 1}],
            'queues': [{'label': 'Servicedesk', 'count': int(created * .7)}, {'label': 'Projecten', 'count': int(created * .2)}, {'label': 'Monitoring', 'count': int(created * .1)}]}


_HMG.at_statistiek = lambda dagen: (time.sleep(1.0), _mg_at(dagen))[1]


# ---------- Klantrapportage (v2.24): nagebootste Autotask-gegevens van één bedrijf; de echte berekening draait erop ----------
from . import h_klantrapport as _HKR


def _kr_ophalen(company, van, tot):
    import random
    from datetime import datetime, timedelta, timezone
    rnd = random.Random(int(company))
    nu = datetime.now(timezone.utc)
    start = van.astimezone(timezone.utc)
    onderwerpen = ['Wachtwoord vergeten', 'Printer werkt niet', 'Nieuwe medewerker aanmaken', 'Outlook start niet op', 'Teams-vergadering geeft geen geluid',
                   'Laptop traag', 'Toegang tot gedeelde map', 'Licentie toevoegen', 'Telefoon koppelen aan e-mail', 'Back-up controle', 'VPN maakt geen verbinding',
                   'Medewerker uit dienst', 'Phishingmail ontvangen', 'Nieuwe laptop klaarzetten', 'Excel-bestand beschadigd']
    mensen = {30: 'Beheerder Test', 31: 'Servicedesk Medewerker', 32: 'Collega Test'}
    contacten = {501: 'Medewerker Receptie', 502: 'Pieter Test', 504: 'Fatima Jansen', 505: 'Kees de Vries'}
    tickets, tijd, tid, eid = [], [], 9000, 1
    dag = start
    while dag < nu:
        for _ in range(rnd.choice([0, 0, 1, 1, 1, 2, 3]) if dag.weekday() < 5 else rnd.choice([0, 0, 0, 1])):
            gemaakt = dag + timedelta(hours=rnd.uniform(7.5, 17))
            if gemaakt > nu:
                continue
            duur = rnd.choice([0.3, 0.8, 1.5, 3, 5, 20, 30, 50, 90, 200])
            klaar = gemaakt + timedelta(hours=duur * rnd.uniform(0.7, 1.3))
            tid += 1
            t = {'id': tid, 'ticketNumber': f'T{gemaakt:%Y%m%d}.{tid % 1000:04d}', 'title': rnd.choice(onderwerpen), 'priority': rnd.choice([3, 3, 3, 2, 1]),
                 'queueID': 8, 'issueType': rnd.choice([1, 1, 2, 3, 4, 5]), 'source': rnd.choice([1, 1, 2, 3, 4]), 'createDate': gemaakt.isoformat(),
                 'firstResponseDateTime': (gemaakt + timedelta(minutes=rnd.uniform(4, 90))).isoformat(), 'assignedResourceID': rnd.choice([30, 31, 31, 32]),
                 'contactID': rnd.choice([501, 501, 502, 504, 505, None]), 'status': 5 if klaar < nu else 1,
                 'completedDate': klaar.isoformat() if klaar < nu else None, 'lastActivityDate': min(klaar, nu).isoformat()}
            tickets.append(t)
            for _ in range(rnd.choice([1, 1, 2])):
                eid += 1
                tijd.append({'id': eid, 'ticketID': tid, 'resourceID': t['assignedResourceID'], 'hoursWorked': rnd.choice([0.25, 0.25, 0.5, 0.75, 1, 1.5, 2]),
                             'isNonBillable': False, 'dateWorked': (gemaakt + timedelta(minutes=30)).isoformat()})
        if dag.weekday() == 2 and rnd.random() < 0.5:
            eid += 1
            tijd.append({'id': eid, 'taskID': 701 + rnd.randint(0, 1), 'resourceID': 30, 'hoursWorked': rnd.choice([2, 3, 4]), 'isNonBillable': False,
                         'dateWorked': (dag + timedelta(hours=10)).isoformat()})
        dag += timedelta(days=1)
    return {'name': 'Bakkerij De Korenaar B.V.' if int(company) == 101 else f'Testbedrijf {company}', 'tickets': tickets, 'time': tijd,
            'projects': {801: 'Migratie naar SharePoint', 802: 'Nieuwe werkplekken'}, 'tasks': {701: 801, 702: 802}, 'resources': mensen,
            'contacts': contacten, 'done': [5],
            'labels': {'priority': {'1': 'Hoog', '2': 'Gemiddeld', '3': 'Laag'}, 'queueID': {'8': 'Servicedesk'},
                       'issueType': {'1': 'Accounts en wachtwoorden', '2': 'E-mail en Outlook', '3': 'Hardware en printers', '4': 'Microsoft Teams', '5': 'Bestellingen en wensen'},
                       'source': {'1': 'E-mail', '2': 'Telefoon', '3': 'Klantportaal', '4': 'Monitoring (automatisch)'}, 'status': {'1': 'Nieuw', '5': 'Afgerond'}}}


_HKR.ophalen = lambda company, van, tot: (time.sleep(0.8), _kr_ophalen(company, van, tot))[1]


# ---------- v2.25: klantaccount voor SharePoint en onboarding per map (nagebootst) ----------
from . import h_spmappen as _HSPM
_SPM_KLANT = {'acc': ''}
_spm_libs_oud = API['spm.libs']


_SPM_APP = {'app': False, 'consented': False, 'active': False}


def _spm_app_st():
    return dict(_SPM_APP, allowed=True, appId='11111111-2222-3333-4444-555555555555' if _SPM_APP['app'] else '', end='17:30' if _SPM_APP['active'] else '',
                consentUrl='https://login.microsoftonline.com/test/adminconsent?client_id=test&redirect_uri=https://office.com' if _SPM_APP['app'] else '')


def _spm_app_status(c, b):
    if b.get('fresh') and _SPM_APP['app']:
        _SPM_APP['consented'] = True   # testmodus: de klant heeft inmiddels toestemming gegeven
    return _spm_app_st()


API['spm.app.status'] = _spm_app_status
API['spm.app.inrichten'] = lambda c, b: (time.sleep(1), _SPM_APP.update(app=True), c.L("App 'Justdata mapmachtigingen' aangemaakt (testmodus)."), _spm_app_st())[3]
API['spm.app.start'] = lambda c, b: (time.sleep(1), _SPM_APP.update(active=True), _spm_app_st())[2]
API['spm.app.stop'] = lambda c, b: (_SPM_APP.update(active=False), _spm_app_st())[1]
API['spm.app.weg'] = lambda c, b: (_SPM_APP.update(app=False, consented=False, active=False), _spm_app_st())[1]


def _spm_libs(c, b):
    if not _SPM_KLANT['acc'] and not _SPM_APP['active']:
        raise _HSPM.KlantLoginNodig('Microsoft laat je Justdata-account (GDAP) niet in de inhoud van SharePoint-sites, ook niet als sitebeheerder. '
                                    'Regel eenmalig toegang via de Justdata-app (een globale beheerder van de klant geeft één keer toestemming), '
                                    'of log in met een beheeraccount van de klant zelf (alleen deze sessie).', 403)
    return _spm_libs_oud(c, b)


API['spm.libs'] = _spm_libs
API['spm.klantstatus'] = lambda c, b: {'account': _SPM_KLANT['acc']}
API['spm.klantlogin'] = lambda c, b: (time.sleep(1), _SPM_KLANT.update(acc='beheer@korenaar.onmicrosoft.com'),
                                      c.L('Voor SharePoint ingelogd met het klantaccount beheer@korenaar.onmicrosoft.com (testmodus).'), {'account': _SPM_KLANT['acc']})[3]
API['spm.klantlogout'] = lambda c, b: (_SPM_KLANT.update(acc=''), {})[1]


def _spm_g(i, n, r='Bewerken', d=False):
    return {'id': i, 'name': n, 'kind': 'SharePoint-groep', 'role': r, 'spGroup': True, 'entraId': '', 'm365': False, 'default': d, 'email': ''}


def _spm_kaart(c, b):
    time.sleep(1.2)
    std = [_spm_g(3, 'Data-eigenaars', 'Volledig beheer', True)]
    mappen = [('1. Algemeen', [_spm_g(310, '310 Algemeen')]), ('2. Sales', [_spm_g(320, '320 Sales'), _spm_g(321, '321 Sales lezen', 'Lezen')]),
              ('3. Finance', [_spm_g(330, '330 Finance')]), ('3. Finance/Salarisadministratie', [_spm_g(331, '331 Salaris')]), ('4. HR', [_spm_g(340, '340 HR')]),
              ('5. Directie', [_spm_g(350, '350 Directie')]),
              ('6. Operations', [_spm_g(360, '360 Operations'), {'id': 77, 'name': 'Operations-team', 'kind': 'Beveiligingsgroep', 'role': 'Bewerken', 'spGroup': False,
                                                              'entraId': '0b6f1f7e-1111-2222-3333-444455556666', 'm365': False, 'default': False, 'email': ''}]),
              ('7. Juridisch', [{'id': 90, 'name': 'Jurist Extern', 'kind': 'Gebruiker', 'role': 'Bewerken', 'spGroup': False, 'entraId': '', 'm365': False,
                                 'default': False, 'email': 'jurist@extern.nl'}])]
    f = [{'lib': 'Documenten', 'listId': 'lib1', 'itemId': None, 'path': '/sites/Data/Shared Documents', 'name': 'Documenten', 'rel': '', 'depth': 0, 'unique': False,
          'access': std + [_spm_g(4, 'Data-leden', 'Bewerken', True)]}]
    for i, (rel, acc) in enumerate(mappen):
        f.append({'lib': 'Documenten', 'listId': 'lib1', 'itemId': 100 + i, 'path': '/sites/Data/Shared Documents/' + rel, 'name': rel.split('/')[-1], 'rel': rel,
                  'depth': rel.count('/') + 1, 'unique': True, 'access': acc + std})
    leden = {310: ['piet@korenaar.test', 'klaas@korenaar.test'], 320: ['piet@korenaar.test'], 330: ['klaas@korenaar.test'], 350: []}
    groepen = {x['id']: x['name'] for d in f for x in d['access'] if x['spGroup']}
    return {'folders': f, 'groups': [{'id': k, 'name': v, 'members': leden.get(k, []), 'default': k in (3, 4)} for k, v in groepen.items()], 'truncated': False}


def _spm_onboard(c, b):
    time.sleep(1)
    namen = [g['name'] for g in b.get('spGroups') or []] + [g['name'] for g in b.get('entraGroups') or []] + ['map ' + d['label'] for d in b.get('direct') or []]
    c.L(f"{b['upn']} heeft maptoegang gekregen via: {', '.join(namen)} (testmodus).")
    return {'done': namen, 'errors': []}


API['spm.toegangskaart'] = _spm_kaart
API['spm.onboard'] = _spm_onboard


# ---------- v2.26: Servicedesk en IT Glue (nagebootst; zoeken en indeling draaien echt) ----------
from . import h_itglue as _HIG
from . import h_servicedesk as _HSD
_IG = {'key': 'test'}
_HIG._sleutel = lambda: _IG['key'] or None


def _ig_index():
    time.sleep(0.6)
    d = lambda i, t, org, txt, typ='Werkinstructie (M365 beheer)': {'id': str(i), 'title': t, 'org': org, 'orgId': '1', 'type': typ,  # noqa: E731
                                                                    'url': f'https://voorbeeld.eu.itglue.com/1/assets/{i}', 'text': txt, 'updated': '2026-10-02'}
    return {'docs': [
        d(1, 'Outlook start niet op: profiel herstellen', 'Bakkerij De Korenaar', 'Outlook blijft hangen bij laden profiel. Oplossing: Outlook /safe, daarna nieuw profiel via Configuratiescherm > E-mail. OST-bestand verwijderen.'),
        d(2, 'Printer werkt niet na Windows-update', 'Justdata', 'Printer offline of afdrukken blijft in wachtrij. Spooler herstarten, driver opnieuw installeren via Intune (Win32-app).', 'Procedure'),
        d(3, 'Nieuwe medewerker: Teams en gedeelde mappen', 'Bakkerij De Korenaar', 'Nieuwe gebruiker aanmaken, licentie Business Premium, toevoegen aan Teams Algemeen en de SharePoint-groepen per map.'),
        d(4, 'VPN maakt geen verbinding (OpenVPN)', 'Advocatenkantoor De Wit', 'OpenVPN Connect blijft op Verbinden staan. VPN-bestand (.ovpn) opnieuw importeren, OpenVPN Connect opnieuw installeren.', 'Kennisbank'),
        d(5, 'Wachtwoord vergeten: zelf herstellen (SSPR)', 'Justdata', 'Gebruiker kan wachtwoord zelf herstellen via aka.ms/sspr. Anders wachtwoord opnieuw instellen in Microsoft 365 beheer.'),
        d(6, 'Phishingmail ontvangen: wat te doen', 'Justdata', 'Phishingmail melden, afzender blokkeren in Bedreigingsbeheer, sessies afmelden en wachtwoord resetten als er is geklikt.', 'Procedure'),
    ], 'orgs': [{'id': '1', 'name': 'Bakkerij De Korenaar B.V.'}, {'id': '2', 'name': 'Advocatenkantoor De Wit'}, {'id': '3', 'name': 'Justdata'}]}


_HIG.ophalen_index = _ig_index
_HIG.vastleggen = lambda klant, titel, probleem, oplossing, ticket='', trefwoorden='': (time.sleep(0.8), _HIG.vergeet(),
                                                                                         {'id': '99', 'url': 'https://voorbeeld.eu.itglue.com/1/assets/99', 'org': klant or 'Justdata'})[2]
API['ig.keys.set'] = lambda c, b: (_IG.update(key=b.get('key') or 'test'), _HIG.vergeet(), c.L('IT Glue gekoppeld (testmodus).'), {})[3]
API['ig.keys.delete'] = lambda c, b: (_IG.update(key=''), _HIG.vergeet(), {})[2]
_SD_INST = {'tweedeLijn': []}


def _sd_tickets(at, filters, max_=500):
    time.sleep(0.5)
    t = lambda i, titel, bedrijf, wie, wid, age, desc='', prio='Medium', st='In Progress': {  # noqa: E731
        'id': i, 'number': f'T20261127.{i:04d}', 'title': titel, 'description': desc, 'company': bedrijf, 'companyId': 101, 'status': st, 'priority': prio,
        'assigned': wie, 'assignedId': wid, 'age': age, 'created': '20-11-2026', 'due': '28-11-2026', 'overdue': age > 6, 'url': ''}
    alle = [t(1, 'Outlook start niet op bij receptie', 'Bakkerij De Korenaar', 'Beheerder Test', 30, 1, 'Outlook blijft hangen op profiel laden'),
            t(2, 'Nieuwe medewerker per 1 december', 'Bakkerij De Korenaar', 'Beheerder Test', 30, 3, 'Graag account, Teams en mappen voor Sanne'),
            t(3, 'Offerte nieuwe firewall', 'Installatiebedrijf Bos', 'Beheerder Test', 30, 9, prio='Low'),
            t(4, 'Printer op de werkplaats drukt niet meer af', 'Installatiebedrijf Bos', 'Tweede Lijn A', 31, 2, 'Sinds de update van gisteren'),
            t(5, 'VPN werkt niet thuis', 'Advocatenkantoor De Wit', 'Tweede Lijn B', 32, 1, 'OpenVPN Connect geeft fout'),
            t(6, 'Migratie fileserver naar SharePoint', 'Stichting Zorgpunt', 'Tweede Lijn A', 31, 20),
            t(7, 'Wachtwoord vergeten', 'Adviesbureau Meijer', '', None, 0)]
    f = filters[0]
    if f['op'] == 'eq':
        return [x for x in alle if x['assignedId'] == f['value']]
    if f['op'] == 'in':
        return [x for x in alle if x['assignedId'] in f['value']]
    return [x for x in alle if x['assignedId'] is None]


_HSD._tickets = _sd_tickets
_HAT._instellingen = (lambda f: lambda: {**f(), **_SD_INST})(_HAT._instellingen)
API['sd.tweedelijn.set'] = lambda c, b: (_SD_INST.update(tweedeLijn=[int(x) for x in b.get('ids') or []]), _HSD._CACHE.clear(), c.L('Tweede lijn ingesteld (testmodus).'), {})[3]
API['sd.resources'] = lambda c, b: {'resources': [{'id': 30, 'name': 'Beheerder Test', 'email': 'beheerder@voorbeeld.nl'}, {'id': 31, 'name': 'Tweede Lijn A', 'email': ''},
                                                  {'id': 32, 'name': 'Tweede Lijn B', 'email': ''}, {'id': 33, 'name': 'Eerste Lijn C', 'email': ''}], 'mapping': {}}


def _sd_ticket(c, b):
    time.sleep(0.8)
    if b.get('companyId') in (None, '') or not str(b.get('title') or '').strip():
        raise ApiFout('Kies de klant en vul het onderwerp in.')
    c.L(f"Ticket T20261127.0042 aangemaakt bij {b.get('companyName') or 'de klant'}: {b['title']} (15 minuten geboekt, testmodus).")
    return {'ticket': {'id': 42, 'number': 'T20261127.0042', 'title': b['title'], 'url': ''}, 'booked': True}


API['sd.ticket'] = _sd_ticket
API['sd.bedrijven'] = lambda c, b: {'companies': [x for x in [{'id': 101, 'name': 'Bakkerij De Korenaar B.V.'}, {'id': 103, 'name': 'Installatiebedrijf Bos'},
                                                              {'id': 102, 'name': 'Advocatenkantoor De Wit'}] if str(b.get('q') or '').lower() in x['name'].lower()]}


# Contractdocumenten (v2.94): in testmodus naar TEMP en geen Verkenner openen
from . import h_contractdocs as _HCD
import tempfile as _tmpf
from pathlib import Path
_HCD.OPENEN = False
_HCD.BASIS = Path(_tmpf.gettempdir()) / 'jdmock'

# ---------- v2.28: advies (Microsoft Learn + AI) en ticketacties (nagebootst) ----------
from . import h_advies as _HADV
_ADV = {'key': ''}
_HADV._sleutel = lambda: _ADV['key'] or None
_HADV.beschikbaar = lambda: bool(_ADV['key'])
_HADV.beschikbaar_snel = lambda: (bool(_ADV['key']), False)
API['adv.keys.set'] = lambda c, b: (_ADV.update(key='sk-ant-test'), c.L('AI-advies gekoppeld (testmodus).'), {})[2]
API['adv.keys.delete'] = lambda c, b: (_ADV.update(key=''), {})[1]
_HADV.learn = lambda onderwerp, n=4, extra='': [
    {'title': 'Outlook reageert niet of loopt vast', 'url': 'https://learn.microsoft.com/nl-nl/troubleshoot/outlook/performance/outlook-not-responding-error-or-outlook-freezes',
     'description': 'Beschrijft een probleem waardoor Outlook vastloopt. Geeft een oplossing.', 'products': ['Outlook']},
    {'title': 'Verbindingsproblemen met Outlook in Microsoft 365 oplossen', 'url': 'https://learn.microsoft.com/nl-nl/troubleshoot/exchange/outlook-issues/outlook-connection-issues',
     'description': 'Stappen om problemen met Outlook op te sporen en op te lossen.', 'products': ['Outlook']}][:n] if onderwerp else []


def _adv_vraag(prompt, schema, effort='medium', max_tokens=8000, systeem=None):
    time.sleep(1.2)
    if 'vervolg' in schema.get('properties', {}):   # Mark (v2.100): antwoord met functies uit de meegegeven lijst
        fn = {r.split(' | ')[1]: int(r.split(' | ')[0]) for r in prompt.split('\n') if r[:1].isdigit() and r.count(' | ') == 3}
        vraag = prompt.rsplit('Vraag van de medewerker:\n', 1)[-1].lower()
        if 'wachtwoord' in vraag:
            kies = [('Wachtwoord resetten', 'Kies de gebruiker en klik op Wachtwoord.')]
            return {'antwoord': 'Wachtwoord vergeten? Gebeurt de besten. Dat regel je in Microsoft 365 beheer bij de klant, in een halve minuut.',
                    'stappen': ['Kies de klant (Ctrl+K).', 'Open Gebruikers en kies de medewerker.', 'Klik op Wachtwoord en kies of het bij de volgende aanmelding gewijzigd moet worden.'],
                    'functies': [{'nr': fn[l], 'waarom': w} for l, w in kies if l in fn], 'vervolg': ['Hoe zet ik MFA opnieuw?', 'Kan ik alle sessies afmelden?']}
        kies = [('Nieuwe medewerker aanmaken', 'Account, licentie en groepen in een keer.')]
        return {'antwoord': 'Goeie vraag! Een nieuwe medewerker maak je aan bij de klant in Microsoft 365 beheer. Ik loop het even met je door.',
                'stappen': ['Kies de klant (Ctrl+K).', 'Ga naar Gebruikers > Nieuwe medewerker.', 'Vul naam en e-mailadres in, kies de licentie en eventueel een collega als voorbeeld.'],
                'functies': [{'nr': fn[l], 'waarom': w} for l, w in kies if l in fn], 'vervolg': ['Hoe vraag ik een licentie aan?', 'Wat doet de afvinklijst?']}
    if 'tickets' in schema.get('properties', {}):
        ids = [int(r.split(' | ')[0]) for r in prompt.split('\n') if r[:1].isdigit() and ' | ' in r]
        return {'tickets': [{'id': i, 'eersteLijn': i in (5, 7), 'reden': 'Standaardvraag, bekende oplossing.' if i in (5, 7) else 'Vraagt specialistische kennis.',
                             'minuten': 30} for i in ids]}
    if 'oordeel' in schema.get('properties', {}):   # schrijfhulp (v2.103.3): nalezen met nagebootste fouten
        t = prompt.split('<<<\n', 1)[-1].split('\n>>>', 1)[0]
        nep = {'gebelt': 'gebeld', 'wachtwoort': 'wachtwoord', 'opnieuw opgestart': 'opnieuw opgestart', 'onstaan': 'ontstaan', 'gemaild naar': 'gemaild naar'}
        fouten = [{'fout': f, 'goed': g} for f, g in nep.items() if f in t and f != g]
        kort = len(t.split()) < 8
        goed = t
        for f in fouten:
            goed = goed.replace(f['fout'], f['goed'])
        return {'oordeel': 'onduidelijk' if kort else ('kan beter' if fouten else 'goed'),
                'inhoud': 'Het is niet duidelijk wat het probleem was en wat het resultaat is. Schrijf erbij wat je hebt gedaan en of het nu werkt.' if kort
                else 'Duidelijk: probleem, wat je deed en het resultaat staan erin.',
                'fouten': fouten, 'tips': ['Begin met het probleem, dan wat je deed, dan het resultaat.'] if kort else [],
                'tekst': goed[:1].upper() + goed[1:]}
    if 'tekst' in schema.get('properties', {}):
        return {'opmerking': '', 'tekst': 'Outlook-profiel van de gebruiker opnieuw aangemaakt en het OST-bestand verwijderd. Outlook start weer normaal en de mailbox is volledig gesynchroniseerd.'}
    # functies van de app uit de prompt (nr | wat | waar), zoals de echte AI ze krijgt
    fn = {r.split(' | ')[1]: int(r.split(' | ')[0]) for r in prompt.split('\n') if r[:1].isdigit() and r.count(' | ') == 2}
    app = [{'nr': fn[l], 'waarom': w} for l, w in (('Licentie toewijzen of weghalen', 'Controleer of de gebruiker een licentie met Exchange heeft.'),
           ('Alle sessies afmelden', 'Meld overal af, zodat Outlook opnieuw aanmeldt.'),
           ('Wie heeft toegang tot dit postvak?', 'Te veel gekoppelde postvakken maken Outlook traag.')) if l in fn]
    return {'soort': 'storing', 'inDeApp': app,
            'oorzaken': [{'oorzaak': 'Beschadigd Outlook-profiel of OST-bestand', 'controleren': 'Start Outlook in veilige modus (outlook.exe /safe) en daarna webmail. Werkt webmail wel en Outlook niet, dan zit het op de computer.',
                          'oplossen': ['Sluit Outlook.', 'Configuratiescherm > E-mail > Profielen weergeven > Toevoegen: maak een nieuw profiel.', 'Zet het nieuwe profiel als standaard en start Outlook.']},
                         {'oorzaak': 'Een invoegtoepassing laat Outlook vastlopen', 'controleren': 'Start Outlook wel in veilige modus? Dan is het vrijwel zeker een invoegtoepassing.',
                          'oplossen': ['Bestand > Opties > Invoegtoepassingen > Ga naar.', 'Zet alles uit, start opnieuw en zet ze een voor een weer aan.']},
                         {'oorzaak': 'Licentie of aanmelding klopt niet', 'controleren': 'Justdata beheer > Gebruikers > de gebruiker > Licenties: staat er een licentie met Exchange Online op?',
                          'oplossen': ['Wijs de juiste licentie toe.', 'Laat de gebruiker afmelden en opnieuw aanmelden in Outlook.']}],
            'samenvatting': 'Outlook blijft hangen bij het laden van het profiel, waarschijnlijk door een beschadigd profiel of OST-bestand.',
            'eersteLijn': True, 'waarom': 'Standaardprobleem met een bekende oplossing; er gaat geen data verloren.',
            'vragenAanKlant': ['Sinds wanneer gebeurt dit?', 'Werkt webmail (outlook.office.com) wel?'],
            'stappen': ['Vraag de gebruiker Outlook af te sluiten.', 'Start Outlook in veilige modus: Windows-toets + R, typ outlook.exe /safe en druk op Enter.',
                        'Start Outlook dat wel? Zet dan de invoegtoepassingen uit via Bestand > Opties > Invoegtoepassingen.',
                        'Start het niet? Maak een nieuw profiel: Configuratiescherm > E-mail > Profielen weergeven > Toevoegen.',
                        'Stel het nieuwe profiel in als standaard en start Outlook opnieuw (zie IT Glue: Outlook start niet op: profiel herstellen).'],
            'controle': 'Outlook start binnen een minuut en nieuwe mail komt binnen.', 'escalerenAls': 'Ook webmail werkt niet, of het nieuwe profiel helpt niet.',
            'tijdInschatting': 30, 'uitleg': 'Outlook bewaart een kopie van de mailbox op de computer (het OST-bestand). Raakt dat beschadigd, dan blijft Outlook hangen; een nieuw profiel bouwt die kopie opnieuw op vanuit Microsoft 365, er gaat geen mail verloren.'}


_HADV._vraag = _adv_vraag
_HADV.ADVIES_BESTAND = 'advies-cache-testmodus.json'   # nooit de echte advies-cache gebruiken
_SD_STATUS = [{'value': 1, 'label': 'New', 'done': False}, {'value': 8, 'label': 'In Progress', 'done': False},
              {'value': 7, 'label': 'Waiting Customer', 'done': False}, {'value': 5, 'label': 'Complete', 'done': True},
              {'value': 12, 'label': 'Ready to Invoice', 'done': True}]   # v2.159: Ready to Invoice telt ook als afgerond (audit T1)
API['sd.statussen'] = lambda c, b: {'statuses': _SD_STATUS, 'priorities': [{'value': 4, 'label': 'Critical'}, {'value': 1, 'label': 'High'}, {'value': 2, 'label': 'Medium'}, {'value': 3, 'label': 'Low'}], 'end': {'complete': 5, 'invoice': 12}}
API['sd.tijd'] = lambda c, b: (time.sleep(0.8), c.L(f"Ticket {b['id']}: {b['minutes']} minuten geboekt (testmodus)."), {'done': [f"{b['minutes']} minuten geboekt"]})[2]
API['sd.notitie'] = lambda c, b: (time.sleep(0.5), c.L('Notitie toegevoegd (testmodus).'), {})[2]
API['sd.status'] = lambda c, b: (time.sleep(0.5), c.L('Status gewijzigd (testmodus).'), {})[2]


# ---------- v2.33: servicedesk L1/L2, changes, monitoring en facturatie (nagebootst; facturatie rekent echt) ----------
from . import h_sdniveau as _HSDN
from . import h_facturatie as _HFA
_RAW: dict = {'servicedesk-inrichting': _json.dumps({'l1Queue': 29682833, 'l2Queue': 29682834, 'monQueue': 29682835, 'l1': [33, 34, 35], 'l1Leads': [30], 'l2': [31, 32],
                                                     'approvers': [30], 'tariefL1': 75, 'tariefL2': 115, 'doelL1': 85, 'triageMin': 15, 'escalatieMax': 15})}
_HBK.GEDEELD.lees_raw = lambda titel, ttl=600: (lambda w: w if w is None or isinstance(w, str) else __import__('json').dumps(w, ensure_ascii=False))(_RAW.get(titel))
_HBK.GEDEELD.schrijf_raw = lambda titel, waarde: (_RAW.pop(titel, None) if waarde is None else _RAW.__setitem__(titel, waarde if isinstance(waarde, str) else __import__('json').dumps(waarde, ensure_ascii=False)))   # net als echt: altijd tekst
# v2.160: schrijven met versiecontrole (eTag) nagebootst: elke schrijfactie verhoogt de versie; schrijf_als met een oude versie = Botsing
_VER: dict = {}
_schrijf_zonder_versie = _HBK.GEDEELD.schrijf_raw


def _schrijf_raw_versie(titel, waarde):
    _VER[titel] = _VER.get(titel, 0) + 1
    _schrijf_zonder_versie(titel, waarde)


def _lees_vers_tag(titel):
    return _HBK.GEDEELD.lees_raw(titel, 0), f"v{_VER.get(titel, 0)}"


def _schrijf_als(titel, waarde, tag):
    if tag and tag != f"v{_VER.get(titel, 0)}":
        raise _HBK.Botsing('Een collega wijzigde dit net; opnieuw lezen.', 412)
    _schrijf_raw_versie(titel, waarde)


_HBK.GEDEELD.schrijf_raw = _schrijf_raw_versie
_HBK.GEDEELD.lees_vers_tag = _lees_vers_tag
_HBK.GEDEELD.schrijf_als = _schrijf_als
_SD_MENSEN = {30: 'Beheerder Test', 31: 'Tweede Lijn A', 32: 'Tweede Lijn B', 33: 'Servicedesk C', 34: 'Servicedesk D', 35: 'Stagiair E'}


def _sdq(queue, max_=300):
    from datetime import datetime, timedelta, timezone
    nu = datetime.now(timezone.utc)
    t = lambda i, titel, bedrijf, wid, uur, st='New', prio='Medium', q=29682833, due=24: {  # noqa: E731
        'id': i, 'number': f'T20261128.{i:04d}', 'title': titel, 'description': 'Melding via e-mail van de klant.', 'company': bedrijf, 'companyId': 101,
        'status': st, 'statusId': 1 if st == 'New' else 8, 'priority': prio, 'priorityId': 2, 'assigned': _SD_MENSEN.get(wid, ''), 'assignedId': wid,
        'unassigned': wid is None, 'isNew': st == 'New', 'escalated': st == 'Escalated', 'hours': uur, 'age': int(uur // 24), 'queueId': q,
        'queue': 'Servicedesk (L1)' if q == 29682833 else 'Escalatie (L2)', 'created': (nu - timedelta(hours=uur)).astimezone().strftime('%d-%m-%Y'),
        'due': '', 'overdue': uur > due, 'url': ''}
    l1 = [t(101, 'Wachtwoord vergeten, kan niet inloggen', 'Bakkerij De Korenaar', None, 0.2, prio='High'),
          t(102, 'Outlook vraagt steeds om wachtwoord', 'Advocatenkantoor De Wit', None, 0.6),
          t(103, 'Printer op de tweede verdieping offline', 'Installatiebedrijf Bos', 33, 3, st='In Progress'),
          t(104, 'Nieuwe medewerker per 1 december: Sanne', 'Bakkerij De Korenaar', 34, 26, st='In Progress', prio='Low'),
          t(105, 'Datto: back-up mislukt op SRV-APP01', 'Bakkerij De Korenaar', None, 1.5, prio='High'),
          t(106, 'Teams-vergadering geen geluid', 'Stichting Zorgpunt', 30, 5, st='In Progress'),
          t(107, 'Nieuwe medewerker: Lotte Verhoeven per maandag', 'Installatiebedrijf Bos', 30, 2, st='In Progress'),
          t(108, 'Medewerker uit dienst: Tom Willems', 'Installatiebedrijf Bos', 30, 2.5, st='In Progress')]
    l2 = [t(201, 'Intune: laptops schrijven niet in', 'Stichting Zorgpunt', 31, 30, st='In Progress', q=29682834),
          t(202, 'Firewall: VPN-tunnel valt weg', 'Advocatenkantoor De Wit', None, 4, q=29682834, prio='High'),
          t(203, 'Migratie fileserver naar SharePoint', 'Installatiebedrijf Bos', 32, 120, st='In Progress', q=29682834, due=72),
          t(204, 'Exchange: mail naar externe domeinen vertraagd', 'Bakkerij De Korenaar', None, 1.2, st='Escalated', q=29682834)]
    mon = [t(301, 'Datto RMM: schijf C: bijna vol op DEWIT-WS04', 'Advocatenkantoor De Wit', None, 0.4, q=29682835),
           t(302, 'Datto RMM: Windows-updates mislukt op BOS-LT07', 'Installatiebedrijf Bos', None, 2, q=29682835, prio='Low'),
           t(303, 'Datto RMM: apparaat offline > 24 uur (KOR-PC02)', 'Bakkerij De Korenaar', None, 26, q=29682835, prio='Low')]
    return l2 if int(queue) == 29682834 else mon if int(queue) == 29682835 else l1


_HSDN._queue_tickets = _sdq


# v2.161: Mijn tickets in de testmodus: tickets op jouw naam in alle zes bakken (te laat, binnen 24 uur, nog oppakken, mee bezig,
# stil, geparkeerd), zodat de tellerstrook, het uitklapmenu en de filters te testen zijn. De nep-Autotask kent de echte opvraging niet.
def _mijn_test(at, ik):
    from datetime import datetime, timedelta, timezone
    nu = datetime.now(timezone.utc)
    iso = lambda uur: (nu + timedelta(hours=uur)).strftime('%Y-%m-%dT%H:%M:%SZ')  # noqa: E731
    t = lambda i, titel, bedrijf, st='In Progress', prio='Medium', due=72, act=-2, oud=48, **x: {  # noqa: E731
        'id': i, 'number': f'T20261129.{i:04d}', 'title': titel, 'description': 'Melding via e-mail van de klant.', 'company': bedrijf, 'companyId': 101,
        'status': st, 'priority': prio, 'assigned': 'Beheerder Test', 'assignedId': 30, 'isNew': st == 'New', 'overdue': due < 0, 'dueAt': iso(due),
        'lastActivity': iso(act), 'createdAt': iso(-oud), 'age': oud // 24, 'hours': oud, 'type': 'Incident', 'contact': 'Medewerker Receptie', 'url': '', **x}
    return [t(401, 'Server start niet meer na stroomstoring', 'Bakkerij De Korenaar', prio='High', due=-5),
            t(402, 'Mailbox vol: archief aanzetten', 'Advocatenkantoor De Wit', due=-30, act=-40),
            t(403, 'Laptop nieuwe medewerker klaarzetten', 'Installatiebedrijf Bos', due=6),
            t(404, 'Gedeelde agenda niet zichtbaar', 'Stichting Zorgpunt', st='New', due=60, act=-1, oud=3),
            t(405, 'Scanner mailt niet meer naar Outlook', 'Bakkerij De Korenaar', st='New', prio='Low', due=90, oud=5),
            t(406, 'Teams-licentie toevoegen voor stagiair', 'Adviesbureau Meijer', st='New', due=100, oud=8, type='Service Request'),
            t(407, 'Wifi valt weg in vergaderruimte', 'Installatiebedrijf Bos', due=80, act=-6),
            t(408, 'Back-up NAS controleren', 'Advocatenkantoor De Wit', due=200, act=-30, oud=200, prio='Low'),
            t(409, 'Oude printer vervangen', 'Stichting Zorgpunt', due=400, act=-24 * 8, oud=24 * 12),
            t(410, 'Wacht op levering nieuwe switch', 'Bakkerij De Korenaar', due=-2, waiting='leverancier', overdue=False)]


_HSD._mijn = _mijn_test
_HSDN._leden = lambda welke: ([{'id': 30, 'name': 'Beheerder Test', 'lead': True}, {'id': 33, 'name': 'Servicedesk C', 'lead': False},
                               {'id': 34, 'name': 'Servicedesk D', 'lead': False}, {'id': 35, 'name': 'Stagiair E', 'lead': False}] if welke == 'l1'
                              else [{'id': 31, 'name': 'Tweede Lijn A', 'lead': False}, {'id': 32, 'name': 'Tweede Lijn B', 'lead': False}])


def _sd_wijzig(wat):
    def f(c, b):
        time.sleep(0.5)
        n = len(b.get('ids') or [b.get('id')])
        c.L(f'(testmodus) {wat}: {n} ticket(s).')
        return {'results': [{'id': i, 'ok': True} for i in (b.get('ids') or [b.get('id')])], 'ok': n, 'failed': 0}
    return f


API['sd.triage'] = _sd_wijzig('Triage')
API['sd.snel'] = lambda c, b: {'me': {'id': 30, 'name': 'Beheerder Test'}, 'l1Queue': 29682833, 'l2Queue': 29682834, 'l1': _HSDN._leden('l1'), 'l2': _HSDN._leden('l2'),
                               'inProgress': 8, 'escalated': 9}
API['sd.escaleren'] = lambda c, b: (_sd_wijzig('Geëscaleerd naar L2')(c, b) if len(str(b.get('reason') or '').strip()) >= 10
                                    else (_ for _ in ()).throw(ApiFout('Schrijf kort waarom het naar L2 moet en wat je al hebt geprobeerd.')))
API['sd.terugnaarl1'] = _sd_wijzig('Terug naar L1')
API['sd.melding'] = lambda c, b: {'tickets': [{'id': 101, 'number': 'T20261128.0101', 'title': 'Wachtwoord vergeten, kan niet inloggen', 'company': 'Bakkerij De Korenaar', 'created': '', 'isNew': True, 'unassigned': True, 'hours': 0.4, 'contact': 'Medewerker Receptie'},
                                              {'id': 102, 'number': 'T20261128.0102', 'title': 'Outlook vraagt steeds om wachtwoord', 'company': 'Advocatenkantoor De Wit', 'created': '', 'isNew': False, 'unassigned': True, 'hours': 3.2},
                                              {'id': 105, 'number': 'T20261128.0105', 'title': 'Datto: back-up mislukt op SRV-APP01', 'company': 'Bakkerij De Korenaar', 'created': '', 'isNew': True, 'unassigned': True, 'hours': 26}]
                                  + ([{'id': 900 + int(time.time() // 120) % 50, 'number': f'T20261128.{900 + int(time.time() // 120) % 50:04d}', 'title': 'Nieuwe melding (testmodus)',
                                       'company': 'Stichting Zorgpunt', 'created': ''}] if int(time.time() // 120) % 2 else []),
                                  'mine': [], 'lead': True}
API['sd.inrichting'] = lambda c, b: {'settings': _HSDN.inrichting(), 'queues': [{'value': 29682833, 'label': 'Servicedesk (L1)'}, {'value': 29682834, 'label': 'Escalatie (L2)'},
                                                                                {'value': 29682835, 'label': 'Monitoring'}],
                                     'resources': [{'id': k, 'name': v, 'email': ''} for k, v in _SD_MENSEN.items()]}
_CHANGES = [{'id': 301, 'number': 'T20261127.0301', 'title': 'Firmware-update firewall kantoor', 'company': 'Advocatenkantoor De Wit', 'description': 'Update naar 7.4.5, buiten kantoortijd.',
             'info': ['Impact: VPN 15 minuten weg', 'Terugval: vorige firmware staat klaar'], 'status': 'New', 'priority': 'Medium', 'approval': 'Assigned', 'created': '27-11-2026',
             'assigned': 'Tweede Lijn B', 'url': '', 'votes': [{'name': 'Beheerder Test', 'vote': None, 'note': ''}], 'myVote': None, 'iAmApprover': True},
            {'id': 302, 'number': 'T20261127.0302', 'title': 'Nieuwe CA-regel: MFA voor alle gebruikers', 'company': 'Bakkerij De Korenaar', 'description': 'Eerst in alleen-rapporteren, na een week aan.',
             'info': ['Impact: gebruikers moeten MFA registreren'], 'status': 'New', 'priority': 'High', 'approval': 'Requested', 'created': '27-11-2026', 'assigned': 'Tweede Lijn A',
             'url': '', 'votes': [], 'myVote': None, 'iAmApprover': False},
            {'id': 303, 'number': 'T20261126.0303', 'title': 'Exchange: oude transportregel verwijderen', 'company': 'Stichting Zorgpunt', 'description': '', 'info': [],
             'status': 'In Progress', 'priority': 'Low', 'approval': 'Partially Approved', 'created': '26-11-2026', 'assigned': 'Tweede Lijn A', 'url': '',
             'votes': [{'name': 'Tweede Lijn A', 'vote': True, 'note': 'Akkoord'}], 'myVote': None, 'iAmApprover': False}]
API['sd.changes'] = lambda c, b: {'tickets': [t for t in _CHANGES if t['myVote'] is None] + [t for t in _CHANGES if t['myVote'] is not None]}


def _changes_stem(c, b):
    ja = b.get('decision') == 'approve'
    if not ja and len(str(b.get('note') or '').strip()) < 5:
        raise ApiFout('Schrijf bij afkeuren kort waarom.')
    for t in _CHANGES:
        if t['id'] in b.get('ids', []):
            t['myVote'] = ja
            t['votes'] = [v for v in t['votes'] if v['name'] != 'Beheerder Test'] + [{'name': 'Beheerder Test', 'vote': ja, 'note': b.get('note') or ''}]
    c.L(f"(testmodus) {len(b.get('ids', []))} change(s) {'goedgekeurd' if ja else 'afgekeurd'}.")
    return {'results': [{'id': i, 'ok': True} for i in b.get('ids', [])], 'ok': len(b.get('ids', [])), 'failed': 0}


API['sd.changes.stem'] = _changes_stem


def _sd_kpi(c, b):
    time.sleep(0.7)
    dagen = int(b.get('days') or 30)
    f = dagen / 30
    weken = [{'week': f'2026-W{w}', 'created': c_, 'resolved': r, 'l1': l, 'l1Pct': round(l * 100 / r, 1)} for w, c_, r, l in
             ((44, 61, 58, 41), (45, 70, 66, 49), (46, 64, 67, 52), (47, 72, 69, 57), (48, 58, 55, 47))]
    return {'days': dagen, 'at': time.strftime('%H:%M'), 'ingericht': True, 'goals': {'l1': 85, 'escalation': 15, 'triageMin': 15},
            'kpi': {'created': int(296 * f), 'resolved': int(281 * f), 'open': 47, 'openL1': 31, 'openL2': 16, 'unassigned': 6, 'overdue': 4,
                    'l1Pct': 76.4, 'l1Resolved': int(204 * f), 'l2Resolved': int(63 * f), 'otherResolved': int(14 * f), 'escalated': int(58 * f), 'escalationPct': 19.6,
                    'medianHoursL1': 3.2, 'medianHoursL2': 26.5, 'medianHours': 5.1, 'firstResponseMedianH': 0.4, 'firstResponseAvgH': 1.1, 'slaPct': 91.3},
            'hours': {'l1': round(212 * f, 1), 'l2': round(318 * f, 1), 'overig': round(22 * f, 1)},
            'billable': {'l1': round(64 * f, 1), 'l2': round(141 * f, 1), 'overig': 0},
            'revenue': {'l1': round(4800 * f, 2), 'l2': round(16215 * f, 2), 'overig': 0},
            'employees': [{'id': 30, 'name': 'Beheerder Test', 'level': 'l1', 'resolved': 41, 'open': 4, 'hours': 52.5, 'medianHours': 2.1},
                          {'id': 33, 'name': 'Servicedesk C', 'level': 'l1', 'resolved': 78, 'open': 9, 'hours': 71.0, 'medianHours': 3.0},
                          {'id': 34, 'name': 'Servicedesk D', 'level': 'l1', 'resolved': 66, 'open': 11, 'hours': 64.3, 'medianHours': 3.8},
                          {'id': 35, 'name': 'Stagiair E', 'level': 'l1', 'resolved': 19, 'open': 7, 'hours': 24.2, 'medianHours': 6.4},
                          {'id': 31, 'name': 'Tweede Lijn A', 'level': 'l2', 'resolved': 34, 'open': 9, 'hours': 161.0, 'medianHours': 22.0},
                          {'id': 32, 'name': 'Tweede Lijn B', 'level': 'l2', 'resolved': 29, 'open': 7, 'hours': 157.0, 'medianHours': 31.5}],
            'trend': weken,
            'oldest': [{'id': 203, 'number': 'T20261028.0203', 'title': 'Migratie fileserver naar SharePoint', 'company': 'Installatiebedrijf Bos', 'days': 31, 'level': 'l2', 'assigned': 'Tweede Lijn B', 'url': ''},
                       {'id': 104, 'number': 'T20261112.0104', 'title': 'Nieuwe medewerker per 1 december', 'company': 'Bakkerij De Korenaar', 'days': 16, 'level': 'l1', 'assigned': 'Servicedesk D', 'url': ''}],
            'signals': [{'level': 'warn', 'text': 'L1 handelt 76,4% af; doel is 85%.'}, {'level': 'warn', 'text': '19,6% van de tickets gaat naar L2 (maximaal 15%).'},
                        {'level': 'warn', 'text': '6 open ticket(s) zonder behandelaar.'}, {'level': 'err', 'text': '4 open ticket(s) over de deadline.'}]}


API['sd.kpi'] = _sd_kpi


def _fa_ophalen(*_a):
    tijd = []
    n = 5000
    regels = [(101, 701, 33, 1.0, 'Outlook-profiel opnieuw aangemaakt', None), (101, 701, 31, 0.5, 'Exchange-regel gecontroleerd', None),
              (101, 702, 31, 3.0, 'Intune-inschrijving laptops verkoop', None), (102, 703, 34, 0.25, 'Wachtwoord opnieuw ingesteld', None),
              (102, 704, 32, 4.0, 'Firewall-configuratie VPN aangepast', None), (102, 704, 32, 2.0, 'VPN-tunnel getest met klant', None),
              (103, 705, 33, 0.75, 'Printer opnieuw geïnstalleerd', None), (101, 706, 33, 2.0, 'Werk binnen contract (telt niet)', 9001),
              (103, 708, 32, 1.5, 'Netwerkswitch vervangen (bleef liggen uit een eerdere maand)', None)]
    for i, (comp, tk, res, uur, tekst, con) in enumerate(regels):
        tijd.append({'id': n + i, 'ticketID': tk, 'taskID': None, 'resourceID': res, 'roleID': 1 if res in (31, 32) else 2,
                     'dateWorked': f'2026-11-{10 + i:02d}T00:00:00Z' if tk != 708 else '2026-09-22T00:00:00Z',
                     'hoursWorked': uur, 'hoursToBill': uur, 'summaryNotes': tekst, 'contractID': con})
    tickets = {701: {'id': 701, 'ticketNumber': 'T20261110.0701', 'title': 'Outlook en Exchange problemen', 'companyID': 101},
               702: {'id': 702, 'ticketNumber': 'T20261112.0702', 'title': 'Laptops verkoop inschrijven', 'companyID': 101},
               703: {'id': 703, 'ticketNumber': 'T20261113.0703', 'title': 'Wachtwoord vergeten', 'companyID': 102},
               704: {'id': 704, 'ticketNumber': 'T20261114.0704', 'title': 'VPN valt weg', 'companyID': 102},
               705: {'id': 705, 'ticketNumber': 'T20261116.0705', 'title': 'Printer offline', 'companyID': 103},
               706: {'id': 706, 'ticketNumber': 'T20261117.0706', 'title': 'Regulier beheer', 'companyID': 101},
               707: {'id': 707, 'ticketNumber': 'T20261120.0707', 'title': 'Licentie Business Premium toegevoegd (2x)', 'companyID': 103},
               708: {'id': 708, 'ticketNumber': 'T20260922.0708', 'title': 'Switch in de werkplaats defect', 'companyID': 103, 'status': 5, 'completedDate': '2026-09-23T10:00:00Z'},
               720: {'id': 720, 'ticketNumber': 'T20261103.0720', 'title': 'Nieuwe firewall plaatsen (vaste prijs)', 'companyID': 102, 'status': 5,
                     'contractID': 9020, 'completedDate': '2026-11-19T15:00:00Z'},
               721: {'id': 721, 'ticketNumber': 'T20261125.0721', 'title': 'Wifi kantoor uitbreiden (vaste prijs)', 'companyID': 101, 'status': 8, 'contractID': 9021}}
    for t in tickets.values():   # afgerond, behalve de VPN-storing (loopt nog: 'ticket nog open')
        t.setdefault('status', 8 if t['id'] == 704 else 5)
    projecten = {7301: {'id': 7301, 'projectName': 'Migratie fileserver naar SharePoint', 'companyID': 101, 'contractID': 9022, 'status': 5, 'completedDateTime': '2026-11-27T16:00:00Z'},
                 7302: {'id': 7302, 'projectName': 'Nieuwe werkplekken kantoor', 'companyID': 103, 'contractID': 9023, 'status': 2}}
    vaste = {9020: {'id': 9020, 'contractName': 'Offerte 2026-041 - Advocatenkantoor De Wit', 'companyID': 102},
             9021: {'id': 9021, 'contractName': 'Vaste prijs - Wifi kantoor uitbreiden', 'companyID': 101},
             9022: {'id': 9022, 'contractName': 'Offerte 2026-038 - Migratie fileserver', 'companyID': 101},
             9023: {'id': 9023, 'contractName': 'Offerte 2026-044 - Werkplekken', 'companyID': 103}}
    mijl = [{'id': 9420 + i, 'contractID': c, 'title': vaste[c]['contractName'], 'amount': a, 'dateDue': '2026-11-01T00:00:00Z', 'status': 1, 'contract': vaste[c],
             'ticketId': tk, 'projectId': pid} for i, (c, a, tk, pid) in enumerate([(9020, 1450.0, 720, None), (9021, 890.0, 721, None), (9022, 3200.0, None, 7301), (9023, 2400.0, None, 7302)])]
    pcharges = [{'id': 9601, 'projectID': 7301, 'name': 'Synology NAS (back-up tijdens migratie)', 'productID': 803, 'unitQuantity': 1, 'unitPrice': 649.0, 'datePurchased': '2026-11-05T10:00:00Z'}]
    return {'tijd': tijd, 'rti': [707], 'contracten': {9001: {'id': 9001, 'contractType': 7, 'contractName': 'Full service'},
                                                       **{c: {'id': c, 'contractType': 3, 'contractName': v['contractName']} for c, v in vaste.items()}}, 'tm': {1}, 'tickets': tickets,
            'mijlpalen': mijl, 'pcharges': pcharges, 'klaarT': {'5'}, 'klaarP': {'5'},
            'taken': {}, 'projecten': projecten, 'bedrijven': {101: 'Bakkerij De Korenaar B.V.', 102: 'Advocatenkantoor De Wit', 103: 'Installatiebedrijf Bos'},
            'mensen': _SD_MENSEN, 'rollen': {1: {'id': 1, 'name': 'Engineer', 'hourlyRate': 115}, 2: {'id': 2, 'name': 'Servicedesk', 'hourlyRate': 75}},
            'link': lambda tid: '', 'eind': {'complete': 5, 'invoice': 12}, 'alGeboekt': 12.5, 'geboektBekend': True}


_HFA.ophalen = _fa_ophalen


# ---------- v2.34: timesheet (nagebootst, tijdregels in het geheugen) ----------
def _ts_start():
    from datetime import datetime, timedelta
    vandaag = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    uit = []
    for dag, blokken in ((0, [(8, 30, 60, 'ticket', 101, 'Wachtwoord vergeten, kan niet inloggen', 'T20261128.0101', 'Bakkerij De Korenaar', 'Wachtwoord gereset en MFA opnieuw geregistreerd'),
                              (10, 0, 45, 'algemeen', 9, 'Overleg', '', '', 'Teamoverleg servicedesk'),
                              (11, 0, 90, 'taak', 701, 'Mailboxen migreren', 'Migratie naar Microsoft 365', 'Bakkerij De Korenaar', 'Batch 2 gestart')]),
                         (-1, [(9, 0, 120, 'ticket', 103, 'Printer op de tweede verdieping offline', 'T20261128.0103', 'Installatiebedrijf Bos', 'Driver opnieuw uitgerold')])):
        for h, m, duur, soort, ref, titel, nr, bedr, tekst in blokken:
            s = vandaag + timedelta(days=dag, hours=h, minutes=m)
            uit.append({'id': 8000 + len(uit), 'kind': soort, 'start': s.astimezone().isoformat(), 'end': (s + timedelta(minutes=duur)).astimezone().isoformat(),
                        'hours': duur / 60, 'notes': tekst, 'locked': False, 'refId': ref, 'title': titel, 'ref': nr, 'company': bedr, 'url': ''})
    return uit


_TS: list = _ts_start()


def _ts_periode(c, b):
    from datetime import datetime
    van, tot = datetime.fromisoformat(b['from'].replace('Z', '+00:00')), datetime.fromisoformat(b['to'].replace('Z', '+00:00'))
    time.sleep(0.3)
    from . import h_tijdgoedkeuring as _TG
    lijst = sorted([e for e in _TS if van <= datetime.fromisoformat(e['start']) < tot], key=lambda e: e['start'])
    for e in lijst:   # testmodus: ingediende/goedgekeurde week = op slot (zoals in het echt)
        e['lockReason'] = _TG.slot(30, e['start'])
        e['locked'] = bool(e['lockReason'])
    return {'entries': lijst, 'me': 'Beheerder Test'}


def _ts_nieuw(c, b):
    from datetime import datetime
    s, t = datetime.fromisoformat(b['start'].replace('Z', '+00:00')), datetime.fromisoformat(b['end'].replace('Z', '+00:00'))
    if t <= s:
        raise ApiFout('De eindtijd moet na de begintijd liggen.')
    if b['kind'] != 'algemeen' and len(str(b.get('notes') or '').strip()) < 3:
        raise ApiFout('Schrijf kort wat je hebt gedaan (Autotask vraagt een omschrijving bij ticket- en projecttijd).')
    bron = next((x for x in _TS_BRON['tickets'] + _TS_BRON['tasks'] + _TS_BRON['codes'] if x['kind'] == b['kind'] and x['id'] == b['refId']), {})
    _TS.append({'id': 8000 + len(_TS) + int(time.time()) % 1000, 'kind': b['kind'], 'start': s.astimezone().isoformat(), 'end': t.astimezone().isoformat(),
                'hours': (t - s).total_seconds() / 3600, 'notes': b.get('notes') or '', 'locked': False, 'refId': b['refId'], 'title': bron.get('title', ''),
                'ref': bron.get('ref', ''), 'company': bron.get('company', ''), 'url': ''})
    from . import h_tijdgoedkeuring as _TG
    _TG.eis_open(30, b['start'])
    c.L(f"(testmodus) Tijd geboekt: {(t - s).total_seconds() / 3600:.2f} uur" + ('; ticket afgerond' if b.get('close') else '') + '.')
    afgerond = b.get('close') if b['kind'] == 'ticket' and b.get('close') in ('complete', 'invoice') else ''
    if b['kind'] in ('ticket', 'taak') and (b.get('klok') or afgerond):   # zoals de echte ts.nieuw (audit B3): de timer begint opnieuw
        from .h_ticketlog import klok_reset
        klok_reset(b['kind'], b['refId'])
    return {'id': _TS[-1]['id'], 'closed': afgerond}


def _ts_wijzig(c, b):
    from datetime import datetime
    for e in _TS:
        if e['id'] == int(b['id']):
            if b.get('start'):
                s, t = datetime.fromisoformat(b['start'].replace('Z', '+00:00')), datetime.fromisoformat(b['end'].replace('Z', '+00:00'))
                e.update(start=s.astimezone().isoformat(), end=t.astimezone().isoformat(), hours=(t - s).total_seconds() / 3600)
            if 'notes' in b:
                e['notes'] = b['notes']
    return {}


_TS_BRON = {'tickets': [{'kind': 'ticket', 'id': 101, 'ref': 'T20261128.0101', 'title': 'Wachtwoord vergeten, kan niet inloggen', 'company': 'Bakkerij De Korenaar', 'mine': True, 'url': ''},
                        {'kind': 'ticket', 'id': 106, 'ref': 'T20261128.0106', 'title': 'Teams-vergadering geen geluid', 'company': 'Stichting Zorgpunt', 'mine': True, 'url': ''},
                        {'kind': 'ticket', 'id': 103, 'ref': 'T20261128.0103', 'title': 'Printer op de tweede verdieping offline', 'company': 'Installatiebedrijf Bos', 'mine': False, 'url': ''}],
            'tasks': [{'kind': 'taak', 'id': 701, 'title': 'Mailboxen migreren', 'ref': 'Migratie naar Microsoft 365', 'company': 'Bakkerij De Korenaar'},
                      {'kind': 'taak', 'id': 690, 'title': 'MFA uitrollen', 'ref': 'Beveiliging op orde', 'company': 'Bakkerij De Korenaar'}],
            'codes': [{'kind': 'algemeen', 'id': 9, 'title': 'Overleg', 'ref': '', 'company': ''}, {'kind': 'algemeen', 'id': 10, 'title': 'Opleiding', 'ref': '', 'company': ''},
                      {'kind': 'algemeen', 'id': 11, 'title': 'Administratie', 'ref': '', 'company': ''}]}
API['ts.periode'] = _ts_periode
API['ts.bronnen'] = lambda c, b: (time.sleep(0.4), _TS_BRON)[1]
API['ts.projecten'] = lambda c, b: ({'tasks': [{'kind': 'taak', 'id': 702, 'title': 'Intune-inschrijving laptops', 'ref': b.get('projectName', ''), 'company': b.get('company', '')},
                                               {'kind': 'taak', 'id': 703, 'title': 'Gebruikers informeren', 'ref': b.get('projectName', ''), 'company': b.get('company', '')}]}
                                    if b.get('projectId') else {'projects': [p for p in [{'id': 61, 'name': 'Migratie naar Microsoft 365', 'number': 'P20261101.0003', 'company': 'Bakkerij De Korenaar'},
                                                                                         {'id': 59, 'name': 'Nieuwe kantoorlocatie', 'number': 'P20260801.0002', 'company': 'Bakkerij De Korenaar'}]
                                                                             if str(b.get('q') or '').lower() in p['name'].lower()]})
API['ts.nieuw'] = _ts_nieuw
API['ts.wijzig'] = _ts_wijzig
API['ts.verwijder'] = lambda c, b: (_TS.__setitem__(slice(None), [e for e in _TS if e['id'] != int(b['id'])]), {})[1]


# ---------- v2.35: sales en projecten (nagebootst, in het geheugen) ----------
_SA = [{'id': 401, 'title': 'Nieuwe inrichting Microsoft 365 + IMAP-migratie', 'company': 'Installatiebedrijf Bos', 'companyId': 103, 'contact': 'Jan Bos', 'contactId': None,
        'owner': 'Verkoper Test', 'amount': 6850.0, 'cost': 0, 'monthly': 0, 'probability': 70, 'close': '2026-12-15', 'closed': '', 'stage': 2, 'stageLabel': 'Offerte verstuurd',
        'status': 'Active', 'final': False, 'description': '12 gebruikers, mailboxen van de oude provider overzetten, Intune voor 10 laptops.', 'created': '2026-11-20', 'project': None},
       {'id': 402, 'title': 'Back-up en monitoring (SaaS Protection)', 'company': 'Advocatenkantoor De Wit', 'companyId': 102, 'contact': '', 'contactId': None, 'owner': 'Verkoper Test',
        'amount': 2400.0, 'cost': 0, 'monthly': 200, 'probability': 40, 'close': '2027-01-10', 'closed': '', 'stage': 1, 'stageLabel': 'Kennismaking', 'status': 'Active', 'final': False,
        'description': '', 'created': '2026-11-22', 'project': None},
       {'id': 403, 'title': 'Migratie fileserver naar SharePoint', 'company': 'Bakkerij De Korenaar B.V.', 'companyId': 101, 'contact': 'Medewerker Receptie', 'contactId': 501,
        'owner': 'Verkoper Test', 'amount': 4200.0, 'cost': 0, 'monthly': 0, 'probability': 100, 'close': '2026-11-25', 'closed': '2026-11-26', 'stage': 3, 'stageLabel': 'Akkoord',
        'status': 'Closed', 'final': True, 'description': 'Mappen per afdeling, rechten via groepen, oude schijf daarna alleen-lezen.', 'created': '2026-11-01', 'project': None}]


def _sa_ov(c, b):
    time.sleep(0.4)
    o = [x for x in _SA if not x['final']]
    return {'opportunities': sorted(_SA, key=lambda x: (x['final'], x['close'])), 'canEdit': True, 'at': time.strftime('%H:%M'),
            'totals': {'open': len(o), 'pipeline': sum(x['amount'] for x in o), 'weighted': sum(x['amount'] * x['probability'] / 100 for x in o),
                       'won': sum(1 for x in _SA if x['final']), 'wonAmount': sum(x['amount'] for x in _SA if x['final']), 'noProject': sum(1 for x in _SA if x['final'] and not x['project'])}}


_SA_NIEUW: dict = {}   # v2.141: net aangemaakte prospects {id: naam}; sa.klant.activeren haalt ze eruit


def _sa_opslaan(c, b):
    if b.get('id'):
        for x in _SA:
            if x['id'] == b['id']:
                x.update(title=b['title'], amount=b.get('amount', x['amount']), probability=b.get('probability', x['probability']), description=b.get('description', ''))
    else:
        _naam = next((x.get('companyName') for x in _V.get('Companies', []) if str(x.get('id')) == str(b['companyId'])), None) or _SA_NIEUW.get(int(b['companyId'])) or 'Stichting Zorgpunt'
        _SA.append({'id': 410 + len(_SA), 'title': b['title'], 'company': _naam, 'companyId': b['companyId'], 'contact': '', 'contactId': b.get('contactId'),
                    'owner': 'Beheerder Test', 'amount': b.get('onetime', 0) + b.get('monthly', 0) * b.get('months', 0), 'cost': b.get('cost', 0), 'monthly': b.get('monthly', 0),
                    'probability': b.get('probability', 50), 'close': b.get('close') or '2026-12-31', 'closed': '', 'stage': b.get('stage'), 'stageLabel': 'Kennismaking',
                    'status': 'Active', 'final': False, 'description': b.get('description', ''), 'created': '2026-11-28', 'project': None, 'prospect': int(b['companyId']) in _SA_NIEUW})
    c.L('(testmodus) Saleskans opgeslagen.')
    return {'id': b.get('id') or _SA[-1]['id']}


API['sa.opties'] = lambda c, b: {'stages': [{'value': 1, 'label': 'Kennismaking'}, {'value': 2, 'label': 'Offerte verstuurd'}, {'value': 3, 'label': 'Akkoord'}],
                                 'ratings': [], 'sources': [], 'categories': [], 'canEdit': True}
API['sa.overzicht'] = _sa_ov
API['sa.opslaan'] = _sa_opslaan
API['sa.definitief'] = lambda c, b: ([x.update(final=True, status='Closed', closed='2026-11-28', probability=100) for x in _SA if x['id'] == b['id']], c.L('(testmodus) Kans definitief.'), {})[2]
API['pr.templates'] = lambda c, b: {'templates': [{'id': 900, 'name': 'Template: Nieuwe inrichting M365', 'description': ''}, {'id': 901, 'name': 'Template: Migratie naar SharePoint', 'description': ''}],
                                    'people': [{'id': k, 'name': v} for k, v in _SD_MENSEN.items()]}

_PR = {61: {'id': 61, 'name': 'Migratie naar Microsoft 365', 'number': 'P20261101.0003', 'company': 'Bakkerij De Korenaar B.V.', 'companyId': 101, 'statusId': 1, 'start': '2026-11-01',
            'end': '2026-12-20', 'leadId': 31, 'description': 'Alle mailboxen van de oude provider naar Exchange Online, daarna Intune.', 'url': ''},
       60: {'id': 60, 'name': 'Beveiliging op orde', 'number': 'P20260912.0001', 'company': 'Bakkerij De Korenaar B.V.', 'companyId': 101, 'statusId': 2, 'start': '2026-09-12',
            'end': '2026-11-15', 'leadId': 30, 'description': '', 'url': ''}}
for _i, _n, _k in ((81, 'Migratie naar Microsoft 365', 'Voorbeeld BV'), (82, 'Netwerk vernieuwen', 'Testklant Zorg'), (83, 'Werkplekken 2027', 'Bakkerij De Test'),
                   (84, 'Telefonie', 'Voorbeeld BV')):   # projecten uit Capaciteit
    _PR[_i] = {**_PR[61], 'id': _i, 'name': _n, 'company': _k, 'number': f'P20261201.{_i:04d}', 'description': ''}
_PR_TAKEN = [{'id': 701, 'p': 61, 'title': 'Mailboxen migreren', 'phaseId': 1, 'statusId': 2, 'assignedId': 30, 'estimated': 8, 'worked': 5.5, 'end': '2026-12-05'},
             {'id': 702, 'p': 61, 'title': 'Intune-inschrijving laptops', 'phaseId': 2, 'statusId': 1, 'assignedId': 31, 'estimated': 6, 'worked': 0, 'end': '2026-12-15'},
             {'id': 703, 'p': 61, 'title': 'Gebruikers informeren', 'phaseId': 1, 'statusId': 5, 'assignedId': 30, 'estimated': 1, 'worked': 1, 'end': '2026-11-10'},
             {'id': 704, 'p': 61, 'title': 'DNS omzetten (MX, autodiscover)', 'phaseId': 1, 'statusId': 1, 'assignedId': None, 'estimated': 1, 'worked': 0, 'end': '2026-12-06'},
             {'id': 690, 'p': 60, 'title': 'MFA uitrollen', 'phaseId': None, 'statusId': 2, 'assignedId': 30, 'estimated': 4, 'worked': 3, 'end': '2026-11-10'},
             {'id': 691, 'p': 60, 'title': 'Voorwaardelijke toegang inrichten', 'phaseId': None, 'statusId': 1, 'assignedId': 31, 'estimated': 3, 'worked': 0, 'end': '2026-11-14'}]
_TST = {1: 'New', 2: 'In Progress', 5: 'Complete'}


def _pr_ov(c, b):
    time.sleep(0.4)
    uit = []
    for p in _PR.values():
        t = [x for x in _PR_TAKEN if x['p'] == p['id']]
        uit.append({'id': p['id'], 'name': p['name'], 'number': p['number'], 'company': p['company'], 'status': {1: 'New', 2: 'Active'}.get(p['statusId'], ''), 'statusId': p['statusId'],
                    'type': 'Client', 'start': p['start'], 'end': p['end'], 'late': p['end'] < time.strftime('%Y-%m-%d') and any(x['statusId'] != 5 for x in t),
                    'lead': _SD_MENSEN.get(p['leadId'], ''), 'leadId': p['leadId'], 'tasks': len(t), 'done': sum(1 for x in t if x['statusId'] == 5),
                    'estimated': sum(x['estimated'] for x in t), 'members': sorted({x['assignedId'] for x in t if x['assignedId'] and x['statusId'] != 5}), 'opportunityId': None})
    return {'projects': uit, 'mine': [p['id'] for p in uit if 30 in p['members'] or p['leadId'] == 30], 'me': 30, 'at': time.strftime('%H:%M')}


def _pr_project(c, b):
    time.sleep(0.3)
    p = _PR.get(int(b['id'])) or {**_PR[61], 'id': int(b['id']), 'name': f"Project {b['id']}"}   # projecten uit andere schermen (Facturatie, Capaciteit)
    t = [x for x in _PR_TAKEN if x['p'] == p['id']]
    return {'project': p, 'phases': [f for f in _PR_FASEN if f['p'] == p['id']],
            'tasks': [{'id': x['id'], 'title': x['title'], 'description': '', 'status': _TST[x['statusId']], 'statusId': x['statusId'], 'done': x['statusId'] == 5, 'phaseId': x['phaseId'],
                       'assigned': _SD_MENSEN.get(x['assignedId'], ''), 'assignedId': x['assignedId'], 'estimated': x['estimated'], 'worked': x['worked'], 'start': '', 'end': x['end'],
                       'late': x['end'] < time.strftime('%Y-%m-%d') and x['statusId'] != 5} for x in t],
            'notes': [{'id': 1, 'title': 'Kick-off', 'text': 'Afspraken met de klant: migratie in het weekend.', 'at': '2026-11-02 10:00'}],
            'people': [{'id': k, 'name': v} for k, v in _SD_MENSEN.items()], 'taskStatuses': [{'value': k, 'label': v} for k, v in _TST.items()],
            'projectStatuses': [{'value': 1, 'label': 'New'}, {'value': 2, 'label': 'Active'}, {'value': 5, 'label': 'Complete'}]}


def _pr_taak(c, b):
    for x in _PR_TAKEN:
        if x['id'] in [int(i) for i in (b.get('ids') or [b.get('id')])]:
            if b.get('status') not in (None, ''):
                x['statusId'] = int(b['status'])
            if 'assignedId' in b:
                x['assignedId'] = int(b['assignedId']) if b['assignedId'] else None
    return {}


_PR_FASEN = [{'id': 1, 'p': 61, 'title': 'Fase 1: E-mail', 'end': '2026-12-06'}, {'id': 2, 'p': 61, 'title': 'Fase 2: Apparaten', 'end': '2026-12-20'}]


def _pr_nieuw(c, b):
    nid = max(_PR) + 1
    _PR[nid] = {'id': nid, 'name': b['name'], 'number': f'P20261129.{nid:04d}', 'company': 'Justdata (intern)' if int(b['companyId']) == 0 else 'Bakkerij De Korenaar B.V.',
                'companyId': int(b['companyId']), 'statusId': 1, 'start': b.get('start') or '2026-11-29', 'end': b.get('end') or '2026-12-31', 'leadId': b.get('leadId') or 30,
                'description': b.get('description', ''), 'url': ''}
    c.L(f"(testmodus) Project '{b['name']}' aangemaakt.")
    return {'id': nid, 'phases': 0, 'tasks': 0, 'errors': []}


def _pr_afsluiten(c, b):
    for i in b.get('ids') or []:
        _PR.pop(int(i), None)
    return {'ok': len(b.get('ids') or []), 'errors': []}


def _pr_fase_nieuw(c, b):
    _PR_FASEN.append({'id': 100 + len(_PR_FASEN), 'p': int(b['projectId']), 'title': b['title'], 'end': b.get('end') or ''})
    return {'id': 100 + len(_PR_FASEN)}


def _pr_taak_weg(c, b):
    ids = [int(i) for i in (b.get('ids') or [b.get('id')])]
    _PR_TAKEN[:] = [x for x in _PR_TAKEN if x['id'] not in ids]
    return {'deleted': len(ids), 'hidden': 0}


def _pr_fase_weg(c, b):
    fid = int(b['id'])
    n = len([x for x in _PR_TAKEN if x['phaseId'] == fid])
    _PR_TAKEN[:] = [x for x in _PR_TAKEN if x['phaseId'] != fid]
    _PR_FASEN[:] = [f for f in _PR_FASEN if f['id'] != fid]
    return {'phase': 'weg', 'tasks': n, 'hidden': 0}


def _pr_vankans(c, b):
    time.sleep(1)
    nid = max(_PR) + 1
    kans = next(x for x in _SA if x['id'] == b['opportunityId'])
    _PR[nid] = {'id': nid, 'name': b['name'], 'number': f'P20261128.{nid:04d}', 'company': kans['company'], 'companyId': kans['companyId'], 'statusId': 1, 'start': b['start'],
                'end': b['end'], 'leadId': b.get('leadId'), 'description': b.get('description', ''), 'url': ''}
    n = 0
    if b.get('templateId'):
        for i, titel in enumerate(['Inventarisatie', 'Tenant inrichten', 'Mailboxen migreren', 'Overdracht en documentatie']):
            _PR_TAKEN.append({'id': 7000 + nid * 10 + i, 'p': nid, 'title': titel, 'phaseId': None, 'statusId': 1, 'assignedId': None, 'estimated': 2, 'worked': 0, 'end': b['end']})
            n += 1
    kans['project'] = {'id': nid, 'name': b['name'], 'number': _PR[nid]['number']}
    c.L(f"(testmodus) Project '{b['name']}' aangemaakt met {n} taken.")
    return {'id': nid, 'phases': 0, 'tasks': n, 'errors': []}


API['pr.overzicht'] = _pr_ov
API['pr.project'] = _pr_project
API['pr.taak'] = _pr_taak
API['pr.taak.nieuw'] = lambda c, b: (_PR_TAKEN.append({'id': 7900 + len(_PR_TAKEN), 'p': int(b['projectId']), 'title': b['title'], 'phaseId': b.get('phaseId') and int(b['phaseId']),
                                                       'statusId': 1, 'assignedId': b.get('assignedId') and int(b['assignedId']), 'estimated': float(b.get('estimated') or 0), 'worked': 0,
                                                       'end': b.get('end') or ''}), {})[1]
API['pr.status'] = lambda c, b: (_PR[int(b['id'])].update({k: v for k, v in (('statusId', b.get('status')), ('leadId', b.get('leadId'))) if v}), {})[1]
API['pr.notitie'] = lambda c, b: (c.L('(testmodus) Projectnotitie toegevoegd.'), {})[1]
API['pr.vankans'] = _pr_vankans
API['pr.nieuw'] = _pr_nieuw
API['pr.afsluiten'] = _pr_afsluiten
API['pr.fase.nieuw'] = _pr_fase_nieuw
API['pr.taak.weg'] = _pr_taak_weg
API['pr.fase.weg'] = _pr_fase_weg
API['app.rol'] = lambda c, b: {'admin': True, 'justdata': True, 'directie': True, 'billing': True, 'sales': True, 'salesEdit': True, 'pax8Inkoop': True}


# ---------- v2.35.2: notities, bijlagen en nieuwe klant bij saleskansen (nagebootst) ----------
_SA_NOTES: dict = {401: [{'id': 1, 'title': 'Gesprek met Jan', 'text': 'Wil per 1 januari over. Offerte incl. 10 laptops.', 'by': 'Verkoper Test', 'at': '2026-11-21 10:15'}]}
_SA_FILES: dict = {401: [{'id': 1, 'name': 'Offerte JDQ10023.pdf', 'title': 'Offerte', 'at': '2026-11-21 10:20'}]}


def _sa_notitie(c, b):
    lijst = _SA_NOTES.setdefault(int(b['id']), [])
    if b.get('remove'):
        lijst[:] = [n for n in lijst if n['id'] != b['noteId']]
    elif b.get('noteId'):
        for n in lijst:
            if n['id'] == b['noteId']:
                n.update(title=b['title'], text=b['text'])
    else:
        lijst.insert(0, {'id': len(lijst) + 10, 'title': b.get('title') or 'Notitie', 'text': b['text'], 'by': 'Beheerder Test', 'at': time.strftime('%Y-%m-%d %H:%M')})
    return {}


def _sa_bijlage(c, b):
    lijst = _SA_FILES.setdefault(int(b['id']), [])
    if b.get('open'):
        c.L('(testmodus) Bijlage zou nu in Downloads worden geopend.')
        return {'path': ''}
    if b.get('remove'):
        lijst[:] = [x for x in lijst if x['id'] != b['fileId']]
    else:
        lijst.insert(0, {'id': len(lijst) + 10, 'name': b['name'], 'title': b['name'], 'at': time.strftime('%Y-%m-%d %H:%M')})
    return {}


API['sa.notities'] = lambda c, b: {'notes': list(_SA_NOTES.get(int(b['id']), [])), 'files': list(_SA_FILES.get(int(b['id']), []))}
API['sa.notitie'] = _sa_notitie
API['sa.bijlage'] = _sa_bijlage
API['sa.bedrijf.nieuw'] = lambda c, b: (time.sleep(0.6), c.L(f"(testmodus) Klant {b['name']} aangemaakt (Customer) met primaire contactpersoon."),
                                        _SA_NIEUW.update({150: b['name']}) if b.get('prospect') else None,
                                        {'company': {'id': 150, 'name': b['name']}, 'contact': {'id': 650, 'name': f"{b['firstName']} {b['lastName']}"}})[3]
API['sa.klant.activeren'] = lambda c, b: (_SA_NIEUW.pop(int(b['companyId']), None), [x.update(prospect=False) for x in _SA if x['companyId'] == b['companyId']], {'company': b.get('company') or ''})[2]
API['sa.overzicht'] = (lambda f: lambda c, b: {**f(c, b), 'canStatus': True, 'canProject': True})(API['sa.overzicht'])


def _sa_ov_stand(c, b):
    """v2.120: kansen die een offerteaanvraag aanmaakte (nep-Autotask) ook in de lijst, en de stand per kans zoals de echte sa.overzicht."""
    from . import h_offerteaanvraag as _OA
    from .h_sales import _met_stand
    for o in _OA._stand():
        if o.get('opportunityId') and not any(x['id'] == int(o['opportunityId']) for x in _SA):
            _SA.append({'id': int(o['opportunityId']), 'title': f"{o['nr']} {o.get('title') or ''}", 'company': o.get('company') or '', 'companyId': o.get('companyId'),
                        'contact': o.get('contactName') or '', 'contactId': o.get('contactId'), 'owner': 'Beheerder Test', 'amount': 0.0, 'cost': 0, 'monthly': 0,
                        'probability': 50, 'close': '2027-01-05', 'closed': '', 'stage': 1, 'stageLabel': 'Kennismaking', 'status': 'Active', 'final': False,
                        'description': f"Offerteaanvraag {o['nr']}", 'created': '2026-12-06', 'project': None})
    return _met_stand({**_sa_ov(c, b), 'canStatus': True, 'canProject': True})


API['sa.overzicht'] = _sa_ov_stand
from . import h_offerteaanvraag as _HOA2  # noqa: E402
_HOA2._kans_maken = lambda at, o, ik: 900 + int(str(o['nr'])[-3:])   # nep-Autotask kent geen Opportunities POST: vast kansnummer per aanvraag
_HOA2._sales_mensen = lambda: [{'id': 30, 'name': 'Beheerder Test', 'mail': 'beheerder@voorbeeld.nl', 'seller': True}, {'id': 31, 'name': 'Verkoper Twee', 'mail': 'verkoper2@voorbeeld.nl', 'seller': False}]   # v2.141.1
from . import h_sales as _HSA2  # noqa: E402


def _mock_definitief(at, kid):
    """v2.120.1: kans gewonnen in de testlijst (nep-Autotask kent geen kansstatussen)."""
    for x in _SA:
        if x['id'] == int(kid):
            x.update(final=True, status='Closed', probability=100, closed=datetime.now().strftime('%Y-%m-%d'))


_HSA2.maak_definitief = _mock_definitief


# ---------- v2.36: snel ticket in de timesheet en Datto RMM (nagebootst) ----------
def _ts_ticket(c, b):
    from datetime import datetime
    if len(str(b.get('title') or '').strip()) < 3 or b.get('companyId') in (None, ''):
        raise ApiFout('Kies de klant en vul het onderwerp in.')
    s, t = datetime.fromisoformat(b['start'].replace('Z', '+00:00')), datetime.fromisoformat(b['end'].replace('Z', '+00:00'))
    nr = f'T{time.strftime("%Y%m%d")}.{len(_TS) + 900:04d}'
    _TS.append({'id': 8500 + len(_TS), 'kind': 'ticket', 'start': s.astimezone().isoformat(), 'end': t.astimezone().isoformat(), 'hours': (t - s).total_seconds() / 3600,
                'notes': b['notes'], 'locked': False, 'refId': 950, 'title': b['title'], 'ref': nr, 'company': 'Klant', 'url': ''})
    gesloten = (b.get('endStatus') == 'invoice' and 'invoice' or 'complete') if b.get('done') else ''
    c.L(f"(testmodus) Ticket {nr} achteraf aangemaakt" + (f' en afgerond ({gesloten})' if gesloten else '') + '.')
    return {'ticket': {'id': 950, 'number': nr}, 'closed': gesloten}


_RMM = {'configured': False}
API['ts.ticket'] = _ts_ticket
API['rmm.status'] = lambda c, b: {'configured': _RMM['configured'], 'url': 'https://merlot-api.centrastage.net' if _RMM['configured'] else '', 'admin': True}
API['rmm.keys.set'] = lambda c, b: (_RMM.update(configured=True), c.L('(testmodus) Datto RMM gekoppeld.'), {'configured': True})[2]
API['rmm.keys.delete'] = lambda c, b: (_RMM.update(configured=False), {'configured': False})[1]
API['rmm.site.nieuw'] = lambda c, b: (time.sleep(0.6), c.L(f"(testmodus) Site {b['name']} aangemaakt in Datto RMM."),
                                      {'exists': False, 'site': {'uid': 'abc-123', 'name': b['name'], 'url': ''}})[2]


def _sa_status(c, b):
    for x in list(_SA):
        if x['id'] in b.get('ids', []):
            if b['action'] == 'final':
                x.update(final=True, status='Closed', closed=time.strftime('%Y-%m-%d'), probability=100)
            elif b['action'] == 'delete':
                _SA.remove(x)
            else:
                _SA.remove(x)
    c.L(f"(testmodus) {len(b.get('ids', []))} kans(en): {b['action']}.")
    return {'ok': len(b.get('ids', []))}


API['sa.status'] = _sa_status


# ---------- v2.37: langlopende tickets en per-klantverdeling (nagebootst) ----------
_LANG: set = set()


def _met_lang(f):
    def g(*a, **k):
        r = f(*a, **k)
        for t in r:
            t['longRunning'] = t['id'] in _LANG
            if t['longRunning']:
                t['overdue'] = False
        return r
    return g


_HSD._tickets = _met_lang(_HSD._tickets)
_HSDN._queue_tickets = _met_lang(_HSDN._queue_tickets)


def _sd_lang(c, b):
    for i in b.get('ids') or []:
        (_LANG.add if b.get('on', True) else _LANG.discard)(int(i))
    _HSD._CACHE.clear()
    _HSDN._CACHE.clear()
    c.L(f"(testmodus) {len(b.get('ids') or [])} ticket(s) {'langlopend' if b.get('on', True) else 'weer normaal'}.")
    return {'ok': len(b.get('ids') or [])}


API['sd.langlopend'] = _sd_lang


def _kpi_extra(f):
    def g(c, b):
        r = f(c, b)
        tops = {30: ('Bakkerij De Korenaar', 61), 33: ('Installatiebedrijf Bos', 34), 34: ('Bakkerij De Korenaar', 40), 35: ('Stichting Zorgpunt', 72),
                31: ('Stichting Zorgpunt', 45), 32: ('Advocatenkantoor De Wit', 38)}
        for m in r['employees']:
            n, p = tops.get(m['id'], ('', 0))
            m['topCompany'] = {'name': n, 'pct': p, 'count': round((m['resolved'] + m['open']) * p / 100)} if n else None
        r['kpi']['longRunning'] = len(_LANG) or 3
        return r
    return g


API['sd.kpi'] = _kpi_extra(API['sd.kpi'])


# ---------- v2.38: voorraad, producten op tickets, contracten (nep-Autotask uitgebreid; de echte code draait erop) ----------
_V = {
    'Products': [
        {'id': 801, 'name': 'EliteBook 840 G11 (16 GB, 512 GB)', 'manufacturerName': 'HP', 'manufacturerProductName': '9G0K3ET', 'sku': 'HP-840G11', 'unitCost': 1049.0, 'unitPrice': 1299.0, 'isActive': True},
        {'id': 802, 'name': 'USB-C Dock G5', 'manufacturerName': 'HP', 'manufacturerProductName': '5TW10AA', 'sku': 'HP-DOCK-G5', 'unitCost': 159.0, 'unitPrice': 219.0, 'isActive': True},
        {'id': 803, 'name': 'Monitor 24 inch P24 G5', 'manufacturerName': 'HP', 'manufacturerProductName': '64X66AA', 'sku': '', 'unitCost': 139.0, 'unitPrice': 189.0, 'isActive': True},
        {'id': 804, 'name': 'MX Keys Business toetsenbord', 'manufacturerName': 'Logitech', 'manufacturerProductName': '920-010245', 'sku': '', 'unitCost': 79.0, 'unitPrice': 115.0, 'isActive': True},
        {'id': 805, 'name': 'Chromebook-scherm (reparatie)', 'manufacturerName': 'Lenovo', 'manufacturerProductName': '', 'sku': '', 'unitCost': 64.0, 'unitPrice': 95.0, 'isActive': True}],
    'TicketCharges': [{'id': 9101, 'ticketID': 702, 'name': 'HP EliteBook 840 G11 (16 GB, 512 GB)', 'productID': 801, 'unitQuantity': 2, 'unitPrice': 1299.0,
                       'datePurchased': '2026-11-12T10:00:00Z', 'isBillableToCompany': True, 'isBilled': False}],
    'Contracts': [], 'ContractMilestones': [], 'ContractServices': [], 'ContractExclusionBillingCodes': [],
    'BillingCodes': [{'id': 29682801, 'name': 'Remote support', 'useType': 1, 'isActive': True}, {'id': 29682810, 'name': 'After Hours Support', 'useType': 1, 'isActive': True},
                     {'id': 29682811, 'name': 'Emergency (spoed)', 'useType': 1, 'isActive': True}, {'id': 29682820, 'name': 'Hardware', 'useType': 2, 'isActive': True},
                     {'id': 29682830, 'name': 'Milestone', 'useType': 4, 'isActive': True}],
    'Services': [{'id': 601, 'name': 'Full Service per werkplek', 'unitPrice': 49.5, 'isActive': True}, {'id': 602, 'name': 'Microsoft 365 beheer', 'unitPrice': 12.0, 'isActive': True}, {'id': 611, 'name': 'Microsoft Business Premium (jaarcommitment)', 'unitPrice': 21.65, 'unitCost': 17.0, 'isActive': True}, {'id': 612, 'name': 'Microsoft Business Premium (maandelijks opzegbaar)', 'unitPrice': 24.75, 'unitCost': 20.0, 'isActive': True}, {'id': 613, 'name': 'Exchange Online Plan 1 (maandelijks opzegbaar)', 'unitPrice': 4.5, 'unitCost': 3.5, 'isActive': True}],
    'Tickets': [{'id': i, 'ticketNumber': f'T20261127.{i:04d}', 'title': t, 'companyID': 101} for i, t in
                [(1, 'Outlook start niet op bij receptie'), (2, 'Nieuwe medewerker per 1 december'), (3, 'Offerte nieuwe firewall'), (4, 'Printer op de werkplaats drukt niet meer af'),
                 (5, 'VPN werkt niet thuis'), (6, 'Migratie fileserver naar SharePoint'), (7, 'Wachtwoord vergeten')]],
    'Companies': [{'id': 101, 'companyName': 'Bakkerij De Korenaar B.V.'}, {'id': 102, 'companyName': 'Advocatenkantoor De Wit'}, {'id': 103, 'companyName': 'Installatiebedrijf Bos'}],
}
_V_PL = {
    'TicketCharges': {'chargeType': [{'value': 1, 'label': 'Operational'}, {'value': 2, 'label': 'Capitalized'}], 'costType': [{'value': 1, 'label': 'Billable'}, {'value': 2, 'label': 'Internal'}]},
    'Contracts': {'contractType': [{'value': 1, 'label': 'Time and Materials'}, {'value': 3, 'label': 'Fixed Price'}, {'value': 4, 'label': 'Block Hours'}, {'value': 7, 'label': 'Recurring Service'}],
                  'status': [{'value': 0, 'label': 'Inactive'}, {'value': 1, 'label': 'Active'}], 'contractPeriodType': [{'value': 'm', 'label': 'Monthly'}, {'value': 'y', 'label': 'Yearly'}]},
    'ContractMilestones': {'status': [{'value': 1, 'label': 'Ready to Bill'}, {'value': 2, 'label': 'Billed'}]},
    'BillingCodes': {'useType': [{'value': 1, 'label': 'Work Type'}, {'value': 2, 'label': 'Material Cost Code'}, {'value': 3, 'label': 'General/Regular Internal Time'}, {'value': 4, 'label': 'Milestone'}]},
    'Tickets': {'status': [{'value': 1, 'label': 'New'}, {'value': 8, 'label': 'In Progress'}, {'value': 5, 'label': 'Complete'}, {'value': 12, 'label': 'Ready to Invoice'}], 'priority': [{'value': 3, 'label': 'Low'}]},
}
_V_ID = [9500]
_oud_pl, _oud_q, _oud_req = _NEP_AT.picklists, _NEP_AT.query, _NEP_AT.req


def _v_pl(entiteit):
    if entiteit in _V_PL:
        return {k: [dict(p, default=False, parent=None) for p in v] for k, v in _V_PL[entiteit].items()}
    return _oud_pl(entiteit)


def _v_q(entiteit, filters, velden=None, max_=500, limiet=2000):
    if entiteit not in _V:
        return _oud_q(entiteit, filters, velden, max_, limiet)
    uit = list(_V[entiteit])
    for f in filters:
        if f.get('op') == 'or':   # of-groep: minstens één deelfilter past
            ok = set()
            for g in f.get('items') or []:
                ok |= {id(x) for x in _v_q(entiteit, [g], None, 10**6)}
            uit = [x for x in uit if id(x) in ok]
            continue
        w, veld = f.get('value'), f['field']
        if f['op'] == 'eq':
            uit = [x for x in uit if x.get(veld) == w or str(x.get(veld)).lower() == str(w).lower()]
        elif f['op'] == 'in':
            uit = [x for x in uit if x.get(veld) in w]
        elif f['op'] == 'exist':
            uit = [x for x in uit if x.get(veld) is not None]
        elif f['op'] == 'notExist':
            uit = [x for x in uit if x.get(veld) in (None, '')]
        elif f['op'] == 'noteq':
            uit = [x for x in uit if x.get(veld) != w and str(x.get(veld)).lower() != str(w).lower()]
        elif f['op'] == 'gte':
            uit = [x for x in uit if str(x.get(veld) or '') >= str(w)]
        elif f['op'] in ('contains', 'beginsWith'):
            uit = [x for x in uit if str(w).lower() in str(x.get(veld) or '').lower()]
    return uit[:max_]


_KIND = {'Charges': 'TicketCharges', 'Milestones': 'ContractMilestones', 'Services': 'ContractServices', 'ExclusionBillingCodes': 'ContractExclusionBillingCodes'}


def _v_req(methode, pad, body=None):
    import re as _re
    delen = pad.strip('/').split('/')
    if methode == 'POST':
        ent = _KIND.get(delen[-1], delen[-1] if delen[-1] in _V else '__oud') if len(delen) == 3 else delen[0]
    elif methode in ('DELETE', 'PATCH') and len(delen) >= 3:
        ent = _KIND.get(delen[2], delen[0])
    else:
        ent = delen[0]
    if ent not in _V:
        return _oud_req(methode, pad, body)
    time.sleep(0.15)
    if methode == 'POST':
        _V_ID[0] += 1
        nid = _V_ID[0]
        rij = {**body, 'id': nid}
        if ent == 'Tickets':
            rij['ticketNumber'] = f'T20261128.{nid:04d}'
        if ent == 'TicketCharges':
            rij.setdefault('isBilled', False)
        _V[ent].append(rij)
        return {'itemId': nid}
    if methode == 'PATCH':
        if ent == 'Services' and 'periodType' in body:   # zoals de echte Autotask: de periode staat vast na het aanmaken
            raise ApiFout('The field periodType is read only after creation.', 500)
        x = next((r for r in _V[ent] if r['id'] == body['id']), None)
        if x:
            x.update(body)
        return {'itemId': body['id']}
    if methode == 'GET' and len(delen) == 2 and _re.fullmatch(r'\d+', delen[1]):
        return {'item': next((r for r in _V[ent] if r['id'] == int(delen[1])), None)}
    if methode == 'DELETE':
        cid = int(delen[-1])
        _V[ent] = [r for r in _V[ent] if r['id'] != cid]
        return {}
    return {}


_NEP_AT.picklists, _NEP_AT.query, _NEP_AT.req = _v_pl, _v_q, _v_req

# v2.116.11: Autotask Inventory en inkooporders nagebootst (de echte code van h_inventaris draait erop)
_V['InventoryLocations'] = [{'id': 1, 'locationName': 'Magazijn', 'isActive': True, 'isDefault': True}]
_V['InventoryItems'] = [{'id': 7001, 'productID': 801, 'inventoryLocationID': 1, 'quantityOnHand': 3, 'quantityMinimum': 0, 'quantityMaximum': 0},
                        {'id': 7002, 'productID': 802, 'inventoryLocationID': 1, 'quantityOnHand': 5, 'quantityMinimum': 0, 'quantityMaximum': 0},
                        {'id': 7003, 'productID': 804, 'inventoryLocationID': 1, 'quantityOnHand': 2, 'quantityMinimum': 0, 'quantityMaximum': 0},
                        {'id': 7004, 'productID': 805, 'inventoryLocationID': 1, 'quantityOnHand': 0, 'quantityMinimum': 0, 'quantityMaximum': 0}]
for _k in ('InventoryStockedItemsAdd', 'InventoryStockedItemsRemove', 'PurchaseOrders', 'PurchaseOrderItems', 'PurchaseOrderItemReceiving'):
    _V[_k] = []
_V['Companies'] += [{'id': 120, 'companyName': 'Groothandel IT Voorbeeld', 'companyType': 3, 'isActive': True},
                    {'id': 121, 'companyName': 'Distributeur Test', 'companyType': 3, 'isActive': True}]
for _x in _V['Companies']:
    _x.setdefault('companyType', 1)
    _x.setdefault('isActive', True)
_V_PL['Companies'] = {'companyType': [{'value': 1, 'label': 'Customer'}, {'value': 3, 'label': 'Vendor'}]}
_V_PL['PurchaseOrders'] = {'status': [{'value': 1, 'label': 'New'}, {'value': 2, 'label': 'Submitted'}, {'value': 3, 'label': 'Received Full'}],
                           'shippingType': [{'value': 1, 'label': 'Ground'}]}
_v_req_oud = _v_req


def _v_req_inv(methode, pad, body=None):
    delen = pad.strip('/').split('/')
    if methode == 'GET' and delen[-1] == 'fields':
        return {'fields': []}
    if methode == 'POST' and delen[0] == 'PurchaseOrders' and len(delen) == 3 and delen[2] == 'Items':
        _V_ID[0] += 1
        _V['PurchaseOrderItems'].append({**body, 'id': _V_ID[0]})
        return {'itemId': _V_ID[0]}
    if methode == 'POST' and delen[0] == 'PurchaseOrderItems' and len(delen) == 3 and delen[2] == 'Receiving':
        it = next(x for x in _V['PurchaseOrderItems'] if x['id'] == int(delen[1]))
        inv = next((x for x in _V['InventoryItems'] if x['productID'] == it['productID'] and x['inventoryLocationID'] == it['inventoryLocationID']), None)
        inv['quantityOnHand'] += int(body['quantityNowReceiving'])
        return _v_req_oud('POST', 'PurchaseOrderItemReceiving', body)
    if methode == 'POST' and delen[0] in ('InventoryStockedItemsAdd', 'InventoryStockedItemsRemove'):
        inv = next(x for x in _V['InventoryItems'] if x['id'] == body['inventoryItemID'])
        inv['quantityOnHand'] += int(body['quantity']) * (1 if delen[0].endswith('Add') else -1)
    if methode == 'POST' and delen[0] == 'InventoryItems':
        body = {'quantityOnHand': 0, **body}
    if methode == 'POST' and delen[0] == 'PurchaseOrders' and len(delen) == 1:
        if int(body.get('status') or 0) != 1:   # zoals echte Autotask
            raise ApiFout('PurchaseOrder needs to be created with a status of New on record 0', 500)
        r = _v_req_oud(methode, pad, body)
        _V['PurchaseOrders'][-1]['purchaseOrderNumber'] = f"PO-{r['itemId']}"
        return r
    if methode == 'GET' and delen == ['Companies', '0']:
        return {'item': {'id': 0, 'companyName': 'Justdata', 'address1': 'Voorbeeldstraat 1', 'city': 'Voorbeeld', 'postalCode': '1234 AB'}}
    return _v_req_oud(methode, pad, body)


_NEP_AT.req = _v_req_inv

from datetime import datetime as _dt, timedelta as _td  # noqa: E402

# Voorraad en bestellijst om mee te beginnen (gedeelde opslag van de testmodus)
_HBK.GEDEELD.schrijf_raw('voorraad', __import__('json').dumps({
    'stock': {'801': 3, '802': 5, '803': 0, '804': 2, '805': 0},
    'orders': [{'id': 'o1', 'at': '2026-11-27T14:10', 'by': 'Servicedesk Medewerker', 'brand': 'Lenovo', 'name': 'Chromebook-scherm (reparatie)', 'qty': 1,
                'note': 'Scherm gebarsten, leerling-Chromebook', 'productId': 805, 'ticketId': 4, 'ticketNumber': 'T20261127.0004',
                'ticketTitle': 'Printer op de werkplaats drukt niet meer af', 'company': 'Installatiebedrijf Bos', 'status': 'open'},
               {'id': 'o2', 'at': '2026-11-28T09:02', 'by': 'Tweede Lijn A', 'brand': '', 'name': 'USB-C naar HDMI-adapter', 'qty': 2, 'note': '',
                'productId': None, 'ticketId': None, 'status': 'open'},
               {'id': 'o3', 'at': '2026-12-01T10:15', 'by': 'Servicedesk Medewerker', 'brand': 'HP', 'name': 'USB-C Dock G5', 'qty': 3, 'note': '', 'productId': 802,
                'ticketId': None, 'status': 'besteld', 'orderedAt': '2026-12-01T11:00', 'orderedBy': 'Sales Medewerker', 'supplier': 'Voorbeeld Distributie',
                'supplierRef': 'SO-448812', 'delivery': {'carrier': 'PostNL', 'code': '3SABCD1234567', 'url': 'https://jouw.postnl.nl/track-and-trace/3SABCD1234567',
                                                         'status': 'onderweg', 'date': (_dt.now() + _td(days=1)).strftime('%Y-%m-%d'), 'window': '10:00-12:30',
                                                         'important': 'Handtekening nodig bij bezorging.', 'products': [], 'at': '2026-12-02T08:00'},
                'stage': 'verzonden', 'codes': ['3SABCD1234567'], 'orderRefs': ['SO-448812']},
               {'id': 'o4', 'at': '2026-12-02T13:40', 'by': 'Sales Medewerker', 'brand': 'Logitech', 'name': 'MX Keys toetsenbord', 'qty': 2, 'note': 'Uit orderbevestiging OB-5531',
                'productId': None, 'ticketId': None, 'status': 'besteld', 'orderedAt': '2026-12-02T13:40', 'orderedBy': 'Automatisch (pakbonnenpostvak)',
                'supplier': 'Voorbeeld Webshop', 'supplierRef': 'WS-20931', 'orderRefs': ['WS-20931'], 'stage': 'bezorgd', 'stageAt': '2026-12-05T11:02',
                'codes': ['JVGL0698765432'], 'delivery': {'carrier': 'DHL', 'code': 'JVGL0698765432', 'url': '', 'status': 'bezorgd', 'date': '2026-12-05',
                                                          'window': '', 'important': '', 'products': [], 'at': '2026-12-05T11:02'}},
               {'id': 'o5', 'at': '2026-12-04T08:20', 'by': 'Sales Medewerker', 'brand': 'Samsung', 'name': '27 inch monitor', 'qty': 1, 'note': 'Uit orderbevestiging',
                'productId': None, 'ticketId': None, 'status': 'besteld', 'orderedAt': '2026-12-04T08:20', 'orderedBy': 'Automatisch (pakbonnenpostvak)',
                'supplier': 'Voorbeeld Webshop', 'supplierRef': 'WS-21007', 'orderRefs': ['WS-21007'], 'stage': 'bevestigd'},
               # v2.116.19: deellevering: 1 van de 2 verzonden met PostNL (levering L-1001), de andere komt later (verwachte datum)
               {'id': 'o6', 'at': '2026-12-03T10:05', 'by': 'Automatisch (pakbonnenpostvak)', 'brand': 'Ubiquiti', 'name': 'Switch 24 poorten PoE', 'qty': 1,
                'note': 'Uit pakbon L-1001', 'productId': None, 'ticketId': None, 'status': 'besteld', 'orderedAt': '2026-12-03T10:05',
                'orderedBy': 'Automatisch (pakbonnenpostvak)', 'supplier': 'Voorbeeld Distributie', 'supplierRef': 'V-2001', 'orderRefs': ['V-2001'],
                'shipRef': 'L-1001', 'docRefs': ['L-1001'], 'kenmerk': 'VOORRAAD', 'stage': 'verzonden', 'codes': ['3SABCD1234567'],
                'delivery': {'carrier': 'PostNL', 'code': '3SABCD1234567', 'url': '', 'status': 'onderweg', 'date': '2026-12-07', 'window': '09:30-12:00',
                             'important': '', 'products': [], 'at': '2026-12-06T08:10'}},
               {'id': 'o7', 'at': '2026-12-03T10:05', 'by': 'Automatisch (pakbonnenpostvak)', 'brand': 'Ubiquiti', 'name': 'Switch 24 poorten PoE', 'qty': 1,
                'note': 'Nog te leveren uit pakbon L-1001', 'productId': None, 'ticketId': None, 'status': 'besteld', 'orderedAt': '2026-12-03T10:05',
                'orderedBy': 'Automatisch (pakbonnenpostvak)', 'supplier': 'Voorbeeld Distributie', 'supplierRef': 'V-2001', 'orderRefs': ['V-2001'],
                'docRefs': ['L-1001'], 'kenmerk': 'VOORRAAD', 'stage': 'bevestigd', 'partOf': 'o6', 'expected': '2026-12-10'}]}))

# Pakbonnen en verzendberichten (v2.116.15): een te controleren factuur, een verzendbericht en een verwerkte pakbon
_HBK.GEDEELD.schrijf_raw('pakbonnen', __import__('json').dumps({'seen': [], 'docs': [
    {'id': 'pb1', 'source': 'mail', 'from': 'facturen@voorbeeld-distributie.nl', 'fromName': 'Voorbeeld Distributie', 'subject': 'Factuur 2026-10233', 'received': '2026-12-05T09:12:00',
     'attachmentId': None, 'file': 'factuur-2026-10233.pdf', 'kind': 'factuur', 'supplier': 'Voorbeeld Distributie B.V.', 'number': '2026-10233', 'orderRef': 'SO-449120',
     'date': '2026-12-05', 'note': '', 'status': 'controle', 'supplierId': None, 'supplierMatch': '',
     'supplierReason': "leverancier 'Voorbeeld Distributie B.V.' niet gevonden in Autotask: kies of maak hem aan",
     'confidence': {'level': 'laag', 'anchor': ['order'], 'why': 'Twijfel: aantal slecht leesbaar op regel 2 en de leverancier staat niet in Autotask.'},
     'lines': [{'i': 0, 'brand': '', 'name': 'USB-C naar HDMI-adapter 4K', 'model': '', 'sku': 'ADP-UCHD4K', 'qty': 2, 'cost': 14.5, 'sure': True, 'doubt': '',
                'productId': None, 'productName': '', 'orderId': 'o2', 'orderText': '2x USB-C naar HDMI-adapter (open)', 'action': 'order', 'reasons': []},
               {'i': 1, 'brand': 'Logitech', 'name': 'MX Master 3S muis', 'model': '910-006559', 'sku': '', 'qty': 4, 'cost': 72.0, 'sure': False, 'doubt': 'aantal slecht leesbaar (4 of 1?)',
                'productId': None, 'productName': '', 'orderId': None, 'orderText': '', 'action': 'nieuw', 'price': 90.0,
                'reasons': ['aantal slecht leesbaar (4 of 1?)', 'nieuw product: controleer de gegevens en vul de verkoopprijs in']}]},
    {'id': 'pb2', 'source': 'mail', 'from': 'noreply@dhlparcel.nl', 'fromName': 'DHL eCommerce', 'subject': 'Je pakket komt eraan', 'received': '2026-12-05T14:40:00',
     'kind': 'zending', 'status': 'controle', 'lines': [], 'supplier': 'Voorbeeld Webshop', 'orderRef': '', 'orderIds': ['o3'], 'confirmable': True,
     'confidence': {'level': 'midden', 'anchor': ['ticket'], 'why': 'Voorstel: het ticketnummer in de mail hoort bij deze bestelling. Klopt het, bevestig dan.'},
     'delivery': {'carrier': 'DHL', 'code': 'JVGL0123456789', 'url': 'https://my.dhlparcel.nl/home/tracktrace/JVGL0123456789', 'status': 'afhaalpunt',
                  'date': (_dt.now() + _td(days=2)).strftime('%Y-%m-%d'), 'window': '', 'important': 'Ophalen bij het DHL-punt vóór vrijdag; legitimatie meenemen.',
                  'products': ['Docking station'], 'at': '2026-12-05T14:40'}},
    {'id': 'pb3', 'source': 'upload', 'from': '', 'fromName': 'Servicedesk Medewerker', 'subject': 'pakbon.pdf', 'received': '2026-12-01T10:15:00',
     'kind': 'pakbon', 'supplier': 'Voorbeeld Distributie', 'supplierMatch': 'Voorbeeld Distributie', 'number': 'PB-77120', 'orderRef': 'SO-448812', 'status': 'verwerkt',
     'processedAt': '2026-12-01T10:15', 'processedBy': 'Automatisch (pakbonnenpostvak)', 'created': [], 'linked': [],
     'lines': [{'i': 0, 'brand': 'HP', 'name': 'USB-C Dock G5', 'model': '5TW10AA', 'sku': 'HP-DOCK-G5', 'qty': 3, 'cost': 159.0, 'sure': True, 'doubt': '',
                'productId': 802, 'orderId': 'o3', 'action': 'order', 'reasons': []}]}]}))
_HBK.GEDEELD.schrijf_raw('mail-instellingen', __import__('json').dumps({'pakbonBox': 'pakbonnen@voorbeeld.nl'}))


def _mock_pakbon_meer():
    """v2.118.1: pakbon met meerdere producten (verwerkt, levering nog binnen te melden) en een te controleren pakbon waarbij één
    regel over twee bestellingen gaat en het document meer regels noemt dan uitgelezen."""
    import json as _j
    vr = _j.loads(_HBK.GEDEELD.lees_raw('voorraad', 0))
    basis = {'by': 'Servicedesk Medewerker', 'status': 'besteld', 'orderedAt': '2026-12-04T09:00', 'orderedBy': 'Sales Medewerker', 'supplier': 'Voorbeeld Distributie',
             'supplierRef': 'SO-450100', 'orderRefs': ['SO-450100'], 'at': '2026-12-04T09:00', 'note': ''}
    vr['orders'] += [
        {**basis, 'id': 'o21', 'brand': 'HP', 'name': 'USB-C Dock G5', 'qty': 2, 'productId': 802, 'docs': ['pb4'], 'stage': 'verzonden', 'shipRef': 'L-2201',
         'delivery': {'carrier': 'PostNL', 'code': '3SXYZ7654321', 'url': '', 'status': 'bezorgd', 'date': '2026-12-06', 'window': '', 'important': '', 'products': [], 'at': '2026-12-06T10:00'}},
        {**basis, 'id': 'o22', 'brand': 'Logitech', 'name': 'MX Keys toetsenbord', 'qty': 3, 'productId': None, 'docs': ['pb4'], 'stage': 'verzonden', 'shipRef': 'L-2201',
         'delivery': {'carrier': 'PostNL', 'code': '3SXYZ7654321', 'url': '', 'status': 'bezorgd', 'date': '2026-12-06', 'window': '', 'important': '', 'products': [], 'at': '2026-12-06T10:00'}},
        {**basis, 'id': 'o23', 'brand': 'HP', 'name': 'USB-C Dock G5', 'qty': 1, 'productId': 802, 'supplierRef': 'SO-450200', 'orderRefs': ['SO-450200'], 'ticketNumber': 'T20261127.0003', 'ticketId': 3},
        {**basis, 'id': 'o24', 'brand': 'HP', 'name': 'USB-C Dock G5', 'qty': 1, 'productId': 802, 'supplierRef': 'SO-450200', 'orderRefs': ['SO-450200'], 'ticketNumber': 'T20261127.0004', 'ticketId': 4}]
    _HBK.GEDEELD.schrijf_raw('voorraad', _j.dumps(vr))
    pb = _j.loads(_HBK.GEDEELD.lees_raw('pakbonnen', 0))
    pb['docs'] += [
        {'id': 'pb4', 'source': 'mail', 'from': 'pakbon@voorbeeld-distributie.nl', 'fromName': 'Voorbeeld Distributie', 'subject': 'Pakbon L-2201', 'received': '2026-12-05T16:00:00',
         'kind': 'pakbon', 'supplier': 'Voorbeeld Distributie', 'supplierMatch': 'Voorbeeld Distributie', 'number': 'L-2201', 'orderRef': 'SO-450100', 'status': 'verwerkt',
         'processedAt': '2026-12-05T16:00', 'processedBy': 'Automatisch (pakbonnenpostvak)', 'created': [], 'linked': [], 'orderIds': ['o21', 'o22'],
         'lines': [{'i': 0, 'brand': 'HP', 'name': 'USB-C Dock G5', 'qty': 2, 'sku': 'HP-DOCK-G5', 'orderId': 'o21', 'action': 'order', 'reasons': []},
                   {'i': 1, 'brand': 'Logitech', 'name': 'MX Keys toetsenbord', 'qty': 3, 'orderId': 'o22', 'action': 'order', 'reasons': []}],
         'confidence': {'level': 'hoog', 'anchor': ['order'], 'why': 'Zeker: ordernummer van de leverancier en de producten kloppen.'}},
        {'id': 'pb6', 'source': 'mail', 'from': 'noreply@voorbeeld-groothandel.nl', 'fromName': 'Andere Groothandel', 'subject': 'Uw bestelling is verzonden', 'received': '2026-12-06T11:10:00',
         'kind': 'zending', 'status': 'verwerkt', 'lines': [], 'supplier': 'Andere Groothandel', 'orderRef': '', 'orderIds': ['o23'], 'statusUpdate': True, 'statusOnly': True,
         'processedAt': '2026-12-06T11:10', 'processedBy': 'Automatisch', 'created': [], 'linked': [],
         'confidence': {'level': 'midden', 'anchor': ['po1'], 'why': 'Geen nummer in de mail; dit is de enige open inkooporder bij deze leverancier. Alleen de leverstatus is bijgewerkt.'},
         'delivery': {'carrier': 'PostNL', 'code': '3SABCD1234567', 'url': '', 'status': 'onderweg', 'date': (_dt.now() + _td(days=1)).strftime('%Y-%m-%d'), 'window': '',
                      'important': '', 'products': [], 'at': '2026-12-06T11:10'}},
        {'id': 'pb7', 'source': 'mail', 'box': 'pakbonnen@voorbeeld.nl', 'messageId': 'mock-fout-1', 'from': 'orders@voorbeeld-webshop.nl', 'fromName': 'Voorbeeld Webshop',
         'subject': 'Orderbevestiging 88120', 'received': '2026-12-06T12:00:00', 'kind': 'anders', 'status': 'fout', 'lines': [],
         'error': 'het uitlezen gaf geen antwoord binnen de tijd (de mail blijft staan en kan opnieuw)'},
        {'id': 'pb5', 'source': 'mail', 'from': 'pakbon@voorbeeld-distributie.nl', 'fromName': 'Voorbeeld Distributie', 'subject': 'Pakbon L-2290', 'received': '2026-12-06T09:30:00',
         'kind': 'pakbon', 'supplier': 'Voorbeeld Distributie', 'number': 'L-2290', 'orderRef': 'SO-450200', 'shipRef': 'L-2290', 'refs': ['SO-450200', 'L-2290'],
         'status': 'controle', 'expectedLines': 3, 'expectedQty': 0, 'droppedLines': 0,
         'lines': [{'i': 0, 'brand': 'HP', 'name': 'USB-C Dock G5', 'model': '5TW10AA', 'sku': 'HP-DOCK-G5', 'qty': 2, 'cost': 159.0, 'sure': True, 'doubt': ''},
                   {'i': 1, 'brand': 'HP', 'name': 'USB-C naar HDMI-adapter 4K', 'model': '', 'sku': 'ADP-UCHD4K', 'qty': 2, 'cost': 14.5, 'sure': True, 'doubt': ''}]}]
    _HBK.GEDEELD.schrijf_raw('pakbonnen', _j.dumps(pb))


_mock_pakbon_meer()


def _fa_met_kosten(f):
    def g(*a):
        r = f(*a)
        r['charges'] = [x for x in _V['TicketCharges'] if x.get('isBillableToCompany') and not x.get('isBilled') and x.get('ticketID') in r['tickets']]
        con = {c['id']: c for c in _V['Contracts']}
        tk = {t.get('contractID'): t for t in _V.get('Tickets', []) if t.get('contractID')}
        for t in tk.values():
            r['tickets'].setdefault(t['id'], t)
        pj = {p.get('contractID'): p for p in _V.get('Projects', []) if p.get('contractID')}
        for pr in pj.values():
            r['projecten'].setdefault(pr['id'], pr)
        r['mijlpalen'] = (r.get('mijlpalen') or []) + [{**m, 'contract': con.get(m.get('contractID')) or {}, 'ticketId': (tk.get(m.get('contractID')) or {}).get('id'),
                                                       'projectId': (pj.get(m.get('contractID')) or {}).get('id')}
                                                      for m in _V['ContractMilestones'] if m.get('status') != 2]
        return r
    return g


_HFA.ophalen = _fa_met_kosten(_HFA.ophalen)
API['app.rol'] = lambda c, b: {'admin': True, 'justdata': True, 'directie': True, 'billing': True, 'sales': True, 'salesEdit': True, 'pax8Inkoop': True}

_sdm_oud = API['sd.melding']
API['sd.melding'] = lambda c, b: {**_sdm_oud(c, b), **_HSDN._bestellingen(c)}



# ---------- v2.39: service calls (nep-Autotask + nep-agenda) en Datto RMM-apparaten ----------
_V.update({
    'ServiceCalls': [], 'ServiceCallTickets': [], 'ServiceCallTicketResources': [],
    'Resources': [{'id': 30, 'firstName': 'Beheerder', 'lastName': 'Test', 'email': 'beheerder@voorbeeld.nl', 'isActive': True},
                  {'id': 31, 'firstName': 'Tweede', 'lastName': 'Lijn A', 'email': 'tweede.a@voorbeeld.nl', 'isActive': True},
                  {'id': 36, 'firstName': 'Servicedesk', 'lastName': 'Medewerker', 'email': 'servicedesk@voorbeeld.nl', 'isActive': True}],
    'ResourceServiceDeskRoles': [{'resourceID': 30, 'roleID': 1, 'isActive': True}, {'resourceID': 31, 'roleID': 1, 'isActive': True},
                                 {'resourceID': 36, 'roleID': 11, 'isActive': True}, {'resourceID': 36, 'roleID': 12, 'isActive': True}],
    'Roles': [{'id': 1, 'name': 'Engineer'}, {'id': 11, 'name': 'Collega A'}, {'id': 12, 'name': 'Collega B'}],
})
_V_PL['Tickets']['status'].append({'value': 14, 'label': 'Planned'})
_KIND['Tickets'] = 'ServiceCallTickets'
_KIND['Resources'] = 'ServiceCallTicketResources'

from . import h_servicecall as _HSC  # noqa: E402
_RAW['agenda-app'] = __import__('json').dumps({'secret': 'test', 'end': '2028-11-28T00:00:00+00:00'})
_AGENDA: list = []


def _nep_graph(methode, pad, body=None):
    time.sleep(0.2)
    if methode == 'POST':
        _AGENDA.append({'id': f'ev{len(_AGENDA) + 1}', 'pad': pad, **(body or {})})
        return {'id': _AGENDA[-1]['id']}
    return {}


_HSC._graph = _nep_graph

# Datto RMM: nep-apparaten (de echte zoek- en sessiecode draait erop)
from . import h_rmm as _HRMM  # noqa: E402
_HRMM._sleutels = lambda: {'url': 'https://pinotage-api.centrastage.net', 'key': 'x', 'secret': 'y'}
_NEP_DEV = [
    {'uid': 'd-1', 'hostname': 'KOR-LT-001', 'description': 'Laptop Anna - verkoop', 'lastLoggedInUser': 'KORENAAR\\anna.devries', 'siteName': 'Bakkerij De Korenaar B.V.', 'siteUid': 's-1', 'online': True,
     'operatingSystem': 'Windows 11 Pro 24H2', 'intIpAddress': '192.168.1.21', 'extIpAddress': '203.0.113.10', 'lastSeen': 1795870000000,
     'deviceType': {'category': 'Laptop'}, 'antivirus': {'antivirusProduct': 'Datto EDR', 'antivirusStatus': 'RunningAndUpToDate'}, 'patchManagement': {'patchStatus': 'FullyPatched'},
     'portalUrl': 'https://pinotage.centrastage.net/csm/search?qs=uid%3Ad-1'},
    {'uid': 'd-2', 'hostname': 'KOR-PC-RECEPTIE', 'description': 'Balie begane grond', 'lastLoggedInUser': 'KORENAAR\\receptie', 'siteName': 'Bakkerij De Korenaar B.V.', 'siteUid': 's-1', 'online': True,
     'operatingSystem': 'Windows 11 Pro 23H2', 'intIpAddress': '192.168.1.30', 'deviceType': {'category': 'Desktop'}, 'patchManagement': {'patchStatus': 'ApprovedPending'}},
    {'uid': 'd-3', 'hostname': 'BOS-LT-007', 'lastLoggedInUser': 'BOS\\jan.bos', 'siteName': 'Installatiebedrijf Bos', 'siteUid': 's-2', 'online': False,
     'operatingSystem': 'Windows 10 Pro 22H2', 'lastSeen': 1795600000000, 'deviceType': {'category': 'Laptop'}},
    {'uid': 'd-4', 'hostname': 'DEWIT-SRV01', 'lastLoggedInUser': 'DEWIT\\administrator', 'siteName': 'Advocatenkantoor De Wit', 'siteUid': 's-3', 'online': True,
     'operatingSystem': 'Windows Server 2022', 'deviceType': {'category': 'Server'}, 'rebootRequired': True}]


def _nep_rmm(methode, pad, sl=None, **kw):
    time.sleep(0.2)
    if pad == '/api/v2/account/devices':
        return {'devices': _NEP_DEV, 'pageDetails': {}}
    if pad == '/api/v2/account/sites':
        return {'sites': [{'uid': 's-1', 'name': 'Bakkerij De Korenaar B.V.', 'autotaskCompanyId': 101, 'autotaskCompanyName': 'Bakkerij De Korenaar B.V.'},
                          {'uid': 's-2', 'name': 'Installatiebedrijf Bos'}, {'uid': 's-3', 'name': 'Advocatenkantoor De Wit'}], 'pageDetails': {}}
    if methode == 'PUT' and '/site/' in pad:   # verplaatsen naar een andere site
        d = next((x for x in _NEP_DEV if x['uid'] == pad.split('/')[4]), None)
        if not d or pad.rsplit('/', 1)[1] not in ('s-1', 's-2', 's-3', 's-4', 's-weg'):
            raise ApiFout('Datto RMM 404: (testmodus) computer of site niet gevonden', 404)
        d.update(siteUid=pad.rsplit('/', 1)[1], siteName=_HRMM.OPRUIM_SITE if pad.endswith('s-weg') else d['siteName'])
        return {}
    if methode == 'PUT' and pad == '/api/v2/site':
        return {'uid': 's-weg', 'name': (kw.get('json') or {}).get('name'), 'portalUrl': 'https://pinotage.centrastage.net/csm/site/s-weg'}
    if methode == 'PUT' and pad.endswith('/quickjob'):   # zo streng als Datto: bekende computer, een component en geen lege variabelen
        jc = ((kw.get('json') or {}).get('jobComponent') or {})
        if not any(x['uid'] == pad.split('/')[4] for x in _NEP_DEV) or not jc.get('componentUid'):
            raise ApiFout('Datto RMM 404: (testmodus) computer of component niet gevonden', 404)
        if any(not v.get('name') or v.get('value') in (None, '') for v in jc.get('variables') or []):
            raise ApiFout('Datto RMM 400: (testmodus) lege variabele', 400)
        return {'job': {'uid': f'nep-{time.time_ns()}'}}
    if pad.startswith('/api/v2/job/'):
        if '/results/' in pad:
            return [] if pad.endswith(('/stdout', '/stderr')) else {'jobDeploymentStatus': 'success', 'componentResults': [{'componentStatus': 'success'}]}
        return {'job': {'uid': pad.split('/')[4], 'status': 'completed'}}
    if pad.startswith('/api/v2/device/'):
        d = next((d for d in _NEP_DEV if d['uid'] == pad.rsplit('/', 1)[1]), None)
        if not d:
            raise ApiFout('Datto RMM 404: (testmodus) niet gevonden', 404)
        return d
    return {}


# v2.164.2: apparaten die lang niet gezien zijn (opruimen in bulk)
for _i in range(70):
    _NEP_DEV.append({'uid': f'oud-{_i}', 'hostname': f'OUD-{"SRV" if _i % 20 == 0 else "LT"}-{_i:03d}', 'lastLoggedInUser': f'oud.medewerker{_i}', 'online': False,
                     'siteName': ('Bakkerij De Korenaar B.V.', 'Installatiebedrijf Bos', 'Advocatenkantoor De Wit')[_i % 3], 'siteUid': ('s-1', 's-2', 's-3')[_i % 3],
                     'operatingSystem': 'Windows Server 2016' if _i % 20 == 0 else 'Windows 10 Pro 21H2', 'deviceType': {'category': 'Server' if _i % 20 == 0 else 'Laptop'},
                     **({'creationDate': int((time.time() - 400 * 86400) * 1000)} if _i == 7 else {'lastSeen': int((time.time() - (20 + _i * 6) * 86400) * 1000)})})
_HRMM._req = _nep_rmm
_oud_v_req = _NEP_AT.req


def _v_req_haak(methode, pad, body=None):
    r = _oud_v_req(methode, pad, body)
    if methode == 'PATCH' and pad == 'Tickets' and isinstance(body, dict) and body.get('status') is not None:
        for haak in _HAT.NA_STATUS:
            haak(_NEP_AT, body['id'], body['status'], body)
    return r


_NEP_AT.req = _v_req_haak
API['rmm.status'] = lambda c, b: {'configured': True, 'url': 'https://pinotage-api.centrastage.net', 'admin': True}



def _nep_open_url(c, b):   # testmodus: geen echte browser openen, wel dezelfde controle van het adres als in het echt
    from .h_authenticatie import url_toegestaan
    if not url_toegestaan(c, str(b.get('url') or '')):
        raise ApiFout('Deze link mag de app niet openen.')
    c.L(f"(testmodus) zou openen: {b.get('url')}")
    return {}


API['open.url'] = _nep_open_url

# v2.39.2: intern bedrijf (Autotask-id 0) met een apparaat, om meekijken op eigen pc's te testen
_V['Companies'].append({'id': 0, 'companyName': 'Justdata'})
_NEP_DEV.append({'uid': 'd-5', 'hostname': 'LAPTOP-BEHEER', 'lastLoggedInUser': 'AzureAD\\Beheerder', 'siteName': 'Justdata', 'siteUid': 's-4', 'online': True,
                 'operatingSystem': 'Windows 11 Enterprise', 'deviceType': {'category': 'Laptop'}, 'webRemoteUrl': 'https://pinotage.centrastage.net/csm/remote/d-5'})
_oud_nep_rmm = _HRMM._req


def _nep_rmm2(methode, pad, sl=None, **kw):
    r = _oud_nep_rmm(methode, pad, sl, **kw)
    if pad == '/api/v2/account/sites':
        r = {**r, 'sites': r['sites'] + [{'uid': 's-4', 'name': 'Justdata', 'autotaskCompanyId': 0, 'autotaskCompanyName': 'Justdata'}]}
    return r


_HRMM._req = _nep_rmm2

# v2.42: tickettypes in de nep-Autotask
_V_PL['Tickets']['ticketType'] = [{'value': 1, 'label': 'Service Request'}, {'value': 2, 'label': 'Incident'}, {'value': 3, 'label': 'Problem'}, {'value': 4, 'label': 'Change Request'}]

# Meldingencentrum (testmodus): voorbeeldmeldingen om het springen naar het juiste onderdeel te testen
API['meld.lijst'] = lambda c, b: {'items': [
    {'id': 'sc-1', 'kind': 'servicecall', 'title': 'Service call begint over 12 min', 'text': 'Printer werkplaats', 'at': '10:30', 'ticketId': 4, 'go': 'mijn', 'urgent': True},
    {'id': 'todo-1', 'kind': 'todo', 'title': 'To-do voor jou van Collega Test', 'text': 'Terugbellen: Jan (06 12345678)', 'at': '', 'go': 'todo', 'urgent': True},
    {'id': 'rc-1', 'kind': 'reactie', 'title': 'Reactie van de klant op T20261127.0002', 'text': 'Nieuwe medewerker per 1 december: account graag ook in Teams', 'at': '09:12', 'ticketId': 2, 'go': 'mijn'},
    {'id': 'lic-open-1', 'kind': 'licentie', 'title': 'Licentie aangevraagd: oppakken?', 'text': '+1 Microsoft 365 Business Premium voor Bakkerij De Korenaar', 'at': '08:50', 'go': 'licenties', 'urgent': True},
    {'id': 'vr-binnen-1', 'kind': 'voorraad', 'title': 'Je bestelling is binnen', 'text': '1x HP Monitor 24 inch', 'at': '08:10', 'go': 'voorraad'}]}
# ---------- v2.49: ticketvenster en ticketregistratie (nep-Autotask uitgebreid; de echte h_ticket/h_ticketlog draaien erop) ----------
for _t in _V['Tickets']:
    _t.update({'description': f"Beschrijving van de melding: {_t['title']}.\nGraag vandaag nog bekijken.", 'status': 8, 'priority': 3, 'ticketType': 2,
               'assignedResourceID': 30, 'contactID': 501, 'createDate': '2026-11-27T08:30:00Z', 'queueID': None})
_V['Resources'] = [{'id': 30, 'firstName': 'Beheerder', 'lastName': 'Test', 'email': 'beheerder@voorbeeld.nl', 'isActive': True},
                   {'id': 31, 'firstName': 'Collega', 'lastName': 'Test', 'email': 'collega@voorbeeld.nl', 'isActive': True}]
_V['TicketNotes'] = [{'id': 7001, 'ticketID': 2, 'title': 'Reactie klant', 'description': 'Graag ook een account in Teams.', 'createDateTime': '2026-11-28T09:12:00Z', 'createdByContactID': 501},
                     {'id': 7002, 'ticketID': 2, 'title': 'Werkzaamheden Beheerder Test', 'description': 'Gebeld met Sanne, gegevens doorgekregen.', 'createDateTime': '2026-11-28T09:30:00Z', 'creatorResourceID': 30}]
_V['TimeEntries'] = [{'id': 8001, 'ticketID': 2, 'resourceID': 30, 'startDateTime': '2026-11-28T09:15:00Z', 'endDateTime': '2026-11-28T09:30:00Z', 'hoursWorked': 0.25,
                      'summaryNotes': 'Ticket aangemaakt en de vraag vastgelegd.'}]
_V['Contacts'] = _NEP_AT.contacten
# v2.161: to-do's in de testmodus (voor mij open en afgehandeld, door mij gemaakt), met verzonnen namen
def _todos_test():
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz
    nu = _dt.now(_tz.utc)
    iso = lambda uur: (nu + _td(hours=uur)).strftime('%Y-%m-%dT%H:%M:%SZ')  # noqa: E731
    t = lambda i, tekst, voor, door, bedrijf, start, klaar=None, contact=None, ticket=None, soort=1: {  # noqa: E731
        'id': i, 'activityDescription': tekst, 'actionType': soort, 'assignedToResourceID': voor, 'creatorResourceID': door, 'companyID': bedrijf,
        'contactID': contact, 'ticketID': ticket, 'startDateTime': iso(start), 'endDateTime': iso(start + 0.5), 'createDateTime': iso(min(start, 0) - 2),
        'completedDate': iso(klaar) if klaar is not None else None}
    return [t(9101, 'Terugbellen: Sanne Voorbeeld (020 123 4567)\nVraag over de offerte voor de nieuwe laptops.\n\nAangemaakt door Collega Test.', 30, 31, 101, -26, contact=501),
            t(9102, 'Vraag: Pieter Test\nWil weten of de back-up van vannacht gelukt is.\n\nAangemaakt door Collega Test.', 30, 31, 102, -3, soort=2),
            t(9103, 'Terugbellen: Medewerker Receptie (06 1234 5678)\nPrinter op de werkplaats.\n\nAangemaakt door Collega Test.', 30, 31, 103, 20, ticket=4),
            t(9104, 'Vraag\nLicentie-overzicht doorsturen naar de directie.\n\nAangemaakt door Collega Test.', 30, 31, 0, -60, klaar=-30, soort=2),
            t(9105, 'Terugbellen: Lotte Voorbeeld (06 8765 4321)\nWachtwoord resetten na vakantie.\n\nAangemaakt door Collega Test.', 30, 31, 101, -100, klaar=-90),
            t(9106, 'Terugbellen: Directie Voorbeeld\nGraag vandaag nog bellen over het contract.\n\nAangemaakt door Beheerder Test.', 31, 30, 102, -5),
            t(9107, 'Vraag\nKan jij de nieuwe switch inmeten?\n\nAangemaakt door Beheerder Test.', 31, 30, 103, 30, soort=2),
            t(9108, 'Terugbellen: Pieter Test\nVPN thuis werkt niet.\n\nAangemaakt door Beheerder Test.', 31, 30, 102, -50, klaar=-20)]


_V['CompanyToDos'] = _todos_test()
_V_PL['Tickets'].update({'ticketType': [{'value': 1, 'label': 'Service Request'}, {'value': 2, 'label': 'Incident'}, {'value': 4, 'label': 'Change Request'}],
                         'priority': [{'value': 1, 'label': 'High'}, {'value': 2, 'label': 'Medium'}, {'value': 3, 'label': 'Low'}],
                         'queueID': [{'value': 29682833, 'label': 'Level I Support'}, {'value': 29682834, 'label': 'Level II Support'}]})
_V_PL['CompanyToDos'] = {'actionType': [{'value': 1, 'label': 'Phone Call'}, {'value': 2, 'label': 'General'}]}
from datetime import datetime, timezone  # noqa: E402
_oud_v_req2 = _NEP_AT.req


def _v_req_kind(methode, pad, body=None):
    """Child-URL's Tickets/{id}/Notes en Companies/{id}/ToDos."""
    delen = pad.strip('/').split('/')
    if len(delen) >= 3 and delen[2] in ('Notes', 'ToDos'):
        ent = 'TicketNotes' if delen[2] == 'Notes' else 'CompanyToDos'
        veld = 'ticketID' if ent == 'TicketNotes' else 'companyID'
        if methode == 'POST':
            _V_ID[0] += 1
            _V[ent].append({**body, veld: int(delen[1]), 'id': _V_ID[0], 'createDateTime': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'creatorResourceID': 30})
            return {'itemId': _V_ID[0]}
        if methode == 'PATCH':
            x = next((r for r in _V[ent] if r['id'] == body['id']), None)
            if x:
                x.update(body)
            return {'itemId': body['id']}
        if methode == 'GET' and len(delen) == 4:
            return {'item': next((r for r in _V[ent] if r['id'] == int(delen[3])), None)}
        if methode == 'DELETE' and len(delen) == 4:
            raise ApiFout('Autotask: delete not allowed for TicketNotes (testmodus)', 405)
    return _oud_v_req2(methode, pad, body)


_NEP_AT.req = _v_req_kind
# Echte ticketacties op de nep-Autotask, zodat de ticketregistratie (h_ticketlog) echt getest wordt
from . import h_servicedesk as _HSD2  # noqa: E402
API['sd.ticket'], API['sd.tijd'], API['sd.notitie'], API['sd.status'] = _HSD2.sd_ticket, _HSD2.sd_tijd, _HSD2.sd_notitie, _HSD2.sd_status
from . import h_ticketlog as _HTL  # noqa: E402
_HTL.BESTAND = 'ticketlog-testmodus.json'   # nooit de echte registratie van de app gebruiken
_HTL.KLOK_BESTAND = 'klokken-testmodus.json'   # ook de timers niet
# v2.50: pakket als Service Bundle, Time & Materials met tarieven (nep-Autotask)
for _e in ('ServiceBundles', 'ServiceBundleServices', 'ContractServiceBundles', 'ContractServiceBundleAdjustments', 'ContractServiceAdjustments', 'ContractRates'):
    _V.setdefault(_e, [])
_V['Roles'] = [{'id': 1, 'name': 'Level I Support', 'hourlyRate': 85, 'isActive': True}, {'id': 2, 'name': 'Level II Support', 'hourlyRate': 110, 'isActive': True}]
_KIND.update({'ServiceBundles': 'ContractServiceBundles', 'Rates': 'ContractRates'})



# ---------- v2.58: Datto EDR (nagebootst) ----------
from . import h_edr as _HEDR  # noqa: E402
_HEDR._sleutels = lambda: {'url': 'https://voorbeeld.infocyte.com', 'token': 'x' * 30}
_EDR_ALERTS = [
    {'id': 'a1', 'name': 'Ransomware-gedrag: veel bestanden versleuteld', 'severity': 'critical', 'hostname': 'KOR-LT-001', 'organizationName': 'Bakkerij De Korenaar',
     'path': 'C:\\Users\\anna\\AppData\\Local\\Temp\\upd.exe', 'processName': 'upd.exe', 'username': 'anna.devries', 'threatScore': 10, 'createdOn': '2026-11-29T08:12:00Z', 'archived': False, 'type': 'Ransomware'},
    {'id': 'a2', 'name': 'Verdacht PowerShell-script (encoded command)', 'severity': 'high', 'hostname': 'DEWIT-SRV01', 'organizationName': 'Advocatenkantoor De Wit',
     'processName': 'powershell.exe -enc JABzAD0A...', 'username': 'administrator', 'threatScore': 8, 'createdOn': '2026-11-29T07:40:00Z', 'archived': False, 'type': 'Process'},
    {'id': 'a3', 'name': 'Onbekend programma met slechte reputatie', 'severity': 'medium', 'hostname': 'BOS-LT-007', 'organizationName': 'Installatiebedrijf Bos',
     'path': 'C:\\Program Files\\FreeTool\\tool.exe', 'threatScore': 5, 'createdOn': '2026-11-28T15:02:00Z', 'archived': False, 'type': 'File'},
    {'id': 'a4', 'name': 'Autostart-item toegevoegd', 'severity': 'low', 'hostname': 'KOR-PC-RECEPTIE', 'organizationName': 'Bakkerij De Korenaar',
     'path': 'HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run\\Helper', 'threatScore': 2, 'createdOn': '2026-11-27T10:20:00Z', 'archived': False, 'type': 'Autostart'},
    {'id': 'a5', 'name': 'Oude melding: adware verwijderd', 'severity': 'low', 'hostname': 'BOS-LT-007', 'organizationName': 'Installatiebedrijf Bos',
     'threatScore': 2, 'createdOn': '2026-11-20T10:20:00Z', 'archived': True, 'type': 'File'}]
_EDR_AGENTS = [{'id': 'g1', 'hostname': 'KOR-LT-001', 'ipstring': '10.0.0.21', 'active': True, 'heartbeat': '2026-11-29T09:00:00Z', 'isolated': False, 'targetGroupId': 't1', 'locationId': 'l1', 'osVersion': 'Windows 11 Pro'},
               {'id': 'g2', 'hostname': 'DEWIT-SRV01', 'ipstring': '10.1.0.5', 'active': True, 'heartbeat': '2026-11-29T09:01:00Z', 'isolated': False, 'targetGroupId': 't2', 'locationId': 'l2', 'osVersion': 'Windows Server 2022'},
               {'id': 'g3', 'hostname': 'BOS-LT-007', 'ipstring': '10.2.0.40', 'active': False, 'heartbeat': '2026-11-27T17:30:00Z', 'isolated': False, 'targetGroupId': 't3', 'locationId': 'l3', 'osVersion': 'Windows 10 Pro'},
               {'id': 'g4', 'hostname': 'KOR-PC-RECEPTIE', 'ipstring': '10.0.0.30', 'active': True, 'heartbeat': '2026-11-29T08:55:00Z', 'isolated': False, 'targetGroupId': 't1', 'locationId': 'l1', 'osVersion': 'Windows 11 Pro'}]
_EDR_EXT = [{'id': 'e1', 'name': 'Host Isolation [Win/Linux]', 'type': 'response', 'description': 'Isoleert het apparaat van het netwerk (alleen nog verbinding met Datto EDR).'},
            {'id': 'e2', 'name': 'Host Isolation Restore [Win/Linux]', 'type': 'response', 'description': 'Heft de netwerkisolatie op.'},
            {'id': 'e3', 'name': 'Kill Process', 'type': 'response', 'description': 'Beeindigt een proces.', 'args': {'processName': ''}},
            {'id': 'e4', 'name': 'Delete File', 'type': 'response', 'description': 'Verwijdert een bestand.', 'args': {'path': ''}},
            {'id': 'e5', 'name': 'Collect Evidence', 'type': 'collection', 'description': 'Verzamelt gegevens.'}]


def _nep_edr(methode, pad, sl=None, params=None, body=None, **_kw):
    import json as _j
    flt = _j.loads((params or {}).get('filter') or '{}')
    w = flt.get('where') or {}
    if pad == '/explorer/swagger.json':
        return {'paths': {'/Alerts': {}, '/Alerts/{id}': {}, '/Agents': {}, '/extensions': {}, '/targets/scan': {}}}
    if pad == '/api/Version':
        return {'version': '3.x (testmodus)'}
    if pad == '/api/Alerts' and methode == 'GET':
        uit = [a for a in _EDR_ALERTS if 'archived' not in w or a['archived'] == w['archived']]
        return uit[int(flt.get('skip') or 0):][:int(flt.get('limit') or 1000)]
    if pad.startswith('/api/Alerts/'):
        aid = pad.split('/')[3]
        a = next((x for x in _EDR_ALERTS if x['id'] == aid), None)
        if methode == 'PATCH' and a:
            a['archived'] = bool((body or {}).get('archived'))
            return a
        return a or {}
    if pad == '/api/Agents':
        return _EDR_AGENTS
    if pad == '/api/Locations':
        return [{'id': 'l1', 'name': 'Bakkerij De Korenaar'}, {'id': 'l2', 'name': 'Advocatenkantoor De Wit'}, {'id': 'l3', 'name': 'Installatiebedrijf Bos'}]
    if pad == '/api/extensions':
        return _EDR_EXT
    if pad == '/api/Addresses':
        return [{'targetId': 't1', 'hostname': 'x'}]
    if pad == '/api/targets/scan':
        ext = ((body or {}).get('options') or {}).get('extensions') or [{}]
        g = next((x for x in _EDR_AGENTS if x['hostname'].lower() == str((body or {}).get('target')).lower()), None)
        if g and ext[0].get('id') in ('e1', 'e2'):
            g['isolated'] = ext[0]['id'] == 'e1'
        return {'scanTaskId': 'taak-1'}
    if pad.startswith('/api/usertasks/'):
        return {'status': 'Completed', 'endedOn': '2026-11-29T09:05:00Z'}
    raise ApiFout(f'(testmodus) Datto EDR kent {methode} {pad} niet', 404)


_HEDR._req = _nep_edr
_EDR_AGENTS.append({'id': 'g5', 'hostname': 'KOR-LT-002', 'ipstring': '10.0.0.22', 'active': True, 'heartbeat': '2026-11-29T09:02:00Z', 'isolated': False,
                    'targetGroupId': 't1', 'locationId': 'l1', 'osVersion': 'Windows 11 Pro'})
# v2.93.6: licenties (EDR/AV) en policies met exclusions (nagebootst, in de vorm die de app uit swagger afleidt)
for _g, _l in zip(_EDR_AGENTS, (['EDR', 'AV'], ['EDR', 'AV'], ['EDR'], [], ['EDR', 'AV'])):
    _g['licenses'] = list(_l)
_EDR_POL = [
    {'id': 'p1', 'name': 'Datto AV - standaard', 'type': 'datto-av', 'enabled': True, 'organizationId': 'o1', 'locationIds': ['l1', 'l2'],
     'settings': {'realTimeProtection': True, 'scanArchives': False, 'quarantine': True, 'scheduledScan': 'weekly',
                  'exclusions': [{'type': 'folder', 'path': 'C:\\Program Files\\Exact\\', 'comment': 'Exact Online sync'}, {'type': 'process', 'path': 'C:\\Program Files\\Backup\\agent.exe'}]}},
    {'id': 'p2', 'name': 'Datto EDR - detectie', 'type': 'edr', 'enabled': True, 'organizationId': 'o1', 'locationIds': ['l1', 'l2', 'l3'],
     'settings': {'scanInterval': 24, 'collectForensics': True}},
    {'id': 'p3', 'name': 'Ransomware Detection', 'type': 'ransomware', 'enabled': True, 'organizationId': 'o1', 'locationIds': ['l1'], 'settings': {'rollback': True, 'exclusions': []}},
    {'id': 'p4', 'name': 'Datto AV - Bos (test)', 'type': 'datto-av', 'enabled': False, 'organizationId': 'o1', 'locationIds': ['l3'], 'settings': {'realTimeProtection': True, 'exclusions': []}}]
_nep_edr_oud = _nep_edr


def _nep_edr2(methode, pad, sl=None, params=None, body=None, **_kw):
    if pad == '/explorer/swagger.json':
        lic = {'parameters': [{'in': 'body', 'name': 'data', 'schema': {'$ref': '#/definitions/LicenseChange'}}]}
        return {'basePath': '/api', 'definitions': {'LicenseChange': {'properties': {'agentIds': {'type': 'array'}, 'licenseTypes': {'type': 'array', 'items': {'enum': ['EDR', 'AV']}}}}},
                'paths': {'/Alerts': {'get': {}}, '/Agents': {'get': {}}, '/extensions': {'get': {}}, '/targets/scan': {'post': {}}, '/Organizations': {'get': {}},
                          '/Agents/assignLicense': {'post': lic}, '/Agents/unassignLicense': {'post': lic}, '/Policies': {'get': {}}, '/Policies/{id}': {'get': {}, 'patch': {}}}}
    if pad in ('/api/Agents/assignLicense', '/api/Agents/unassignLicense'):
        for g in _EDR_AGENTS:
            if g['id'] in (body or {}).get('agentIds', []):
                for t in (body or {}).get('licenseTypes', []):
                    if pad.endswith('/assignLicense') and t not in g['licenses']:
                        g['licenses'].append(t)
                    if pad.endswith('/unassignLicense') and t in g['licenses']:
                        g['licenses'].remove(t)
        return {'count': len((body or {}).get('agentIds', []))}
    if pad == '/api/Organizations':
        return [{'id': 'o1', 'name': 'Justdata (RMM)'}]
    if pad == '/api/Locations':
        return [{'id': 'l1', 'name': 'Bakkerij De Korenaar', 'organizationId': 'o1'}, {'id': 'l2', 'name': 'Advocatenkantoor De Wit', 'organizationId': 'o1'},
                {'id': 'l3', 'name': 'Installatiebedrijf Bos', 'organizationId': 'o1'}]
    if pad == '/api/Policies':
        return [dict(p) for p in _EDR_POL]
    if pad.startswith('/api/Policies/'):
        p = next((x for x in _EDR_POL if x['id'] == pad.split('/')[3]), None)
        if not p:
            raise ApiFout('(testmodus) policy niet gevonden', 404)
        if methode == 'PATCH':
            p.update(body or {})
        return __import__('copy').deepcopy(p)
    return _nep_edr_oud(methode, pad, sl, params, body)


_HEDR._req = _nep_edr2

# v2.155: meldingen in de echte vorm (type 'epp', details in data/responseData, agents zonder targetGroupId maar met locationId),
# respons-acties die even lopen (usertasks: eerst Running, dan Completed met uitvoer) en quarantaine (nagebootst).
_TMP_ASP = 'C:\\Windows\\Microsoft.NET\\Framework64\\v4.0.30319\\Temporary ASP.NET Files\\rdweb\\3f1c2a9b\\8d2e41c0\\'
for _i in range(6):
    _EDR_ALERTS.append({'id': f'b{_i}', 'name': f'app_web_logon.aspx.{"cdcab7d2"[_i:] + "a1b2"[:_i]}.dll', 'severity': 'high', 'hostname': 'VB-RDS01',
                        'organizationName': 'Default RMM Org', 'type': 'epp', 'sourceName': 'Datto AV', 'sourceType': 'epp', 'signal': 'file',
                        'createdOn': f'2026-12-12T07:{11 + _i:02d}:00Z', 'eventTime': f'2026-12-12T07:{10 + _i:02d}:30Z', 'archived': False, 'agentId': 'g6',
                        'data': {'threatName': 'TR/Dropper.Gen', 'filePath': _TMP_ASP + f'app_web_logon.aspx.{_i}.dll', 'processName': 'w3wp.exe',
                                 'sha256': f'{_i}' * 64, 'action': 'quarantined'},
                        'responseData': {'action': 'Quarantine', 'status': 'Success'}, 'avRatio': '23/71', 'signed': False, 'mitreTactic': 'persistence', 'mitreId': 'T1505.003'})
_EDR_ALERTS.append({'id': 's1', 'name': 'Onderdrukte melding (test)', 'severity': 'Suppressed', 'hostname': 'VB-DC01', 'organizationName': 'Default RMM Org',
                    'type': 'epp', 'sourceName': 'Datto AV', 'createdOn': '2026-12-12T06:00:00Z', 'archived': False, 'agentId': 'g7',
                    'data': {'filePath': 'C:\\Program Files\\Voorbeeld\\tool.exe'}, 'responseData': {}})
_EDR_ALERTS.append({'id': 'c1', 'name': 'TR/W32.Agent', 'severity': 'high', 'hostname': 'VB-DC01', 'organizationName': 'Default RMM Org', 'type': 'epp',
                    'sourceName': 'Datto AV TR/W32.Agent', 'sourceType': 'epp', 'createdOn': '2026-12-12T08:11:00Z', 'archived': False, 'agentId': 'g7',
                    'data': {'threatName': 'TR/W32.Agent', 'filePath': 'C:\\Users\\Public\\Downloads\\setup_x64.exe', 'user': 'VOORBEELD\\beheer', 'sha1': 'ab' * 20},
                    'responseData': {}, 'avRatio': '41/71', 'signed': False})
_EDR_AGENTS.extend([
    {'id': 'g6', 'hostname': 'VB-RDS01', 'ipstring': '10.3.0.10', 'active': True, 'heartbeat': '2026-12-12T08:20:00Z', 'isolated': False, 'locationId': 'l2',
     'os': 'Windows Server 2019', 'licenses': ['EDR', 'AV']},
    {'id': 'g7', 'hostname': 'VB-DC01', 'ipstring': '10.3.0.2', 'active': True, 'heartbeat': '2026-12-12T08:21:00Z', 'isolated': False, 'locationId': 'l2',
     'os': 'Windows Server 2022', 'licenses': ['EDR', 'AV']}])
_EDR_EXT.append({'id': 'e6', 'name': 'Evidence Collector', 'type': 'response', 'description': 'Verzamelt forensische gegevens van het apparaat.'})
# zoals in de echte omgeving: sommige extensies staan er dubbel in (oude en nieuwe versie)
_EDR_EXT += [{'id': 'e7', 'name': 'Delete File', 'type': 'response', 'description': 'Deletes a file by path', 'args': {'path': ''}, 'updatedOn': '2025-01-01T00:00:00Z'},
             {'id': 'e8', 'name': 'Evidence Collector', 'type': 'response', 'description': 'Collects raw event logs.', 'updatedOn': '2024-01-01T00:00:00Z'},
             {'id': 'e10', 'name': 'Force System Reboot', 'type': 'response', 'description': 'Forces system reboot after delay'}]
_EDR_TAKEN: dict = {}
_EDR_Q = [{'id': f'q{_i}', 'agentId': 'g6', 'hostname': 'VB-RDS01', 'path': _TMP_ASP + f'app_web_logon.aspx.{_i}.dll', 'threatName': 'TR/Dropper.Gen',
           'quarantinedOn': f'2026-12-12T07:{11 + _i:02d}:05Z', 'status': 'quarantined', 'sha256': f'{_i}' * 64} for _i in range(6)]


_EDR_OPGESLOTEN: set = set()   # zelf in quarantaine gezet (h_edrq): (agent, pad)


def _edr_eigen_actie(naam, host, pad):
    """Doet na wat het Lua-script op het apparaat doet en meldt."""
    k = (host, pad.lower())
    if 'Unquarantine' in naam:
        goed, t = (k in _EDR_OPGESLOTEN), f'teruggezet: {pad}'
        _EDR_OPGESLOTEN.discard(k)
        t = t if goed else f'het bestand is niet teruggezet: {pad} (geen melding van de agent)'
    else:
        goed = 'bestaat-niet' not in pad.lower()
        t = f'in quarantaine: {pad}' if goed else f'bestand niet gevonden: {pad}'
        if goed:
            _EDR_OPGESLOTEN.add(k)
    return '\n'.join(['JUSTDATA-SHA: ' + 'c4' * 32, f"JUSTDATA-RESULTAAT: {'OK' if goed else 'MISLUKT'} {t}"])


_EDR_RESP: dict = {}
_EDR_COMM: dict = {}


def _nep_edr3(methode, pad, sl=None, params=None, body=None, **_kw):
    import json as _j
    import datetime as _d
    flt = _j.loads((params or {}).get('filter') or '{}')
    w = flt.get('where') or {}
    nu = _d.datetime.now(_d.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    if pad == '/explorer/swagger.json':   # zoals echt: bestaat, maar antwoordt niet
        raise ApiFout('Datto EDR is niet bereikbaar ((testmodus) Read timed out).')
    if pad == '/explorer/openapi.json':
        lic = {'post': {'requestBody': {'content': {'application/json': {'schema': {'$ref': '#/components/schemas/LicenseChange'}}}}}}
        return {'openapi': '3.0.0', 'servers': [{'url': '/api'}],
                'components': {'schemas': {'LicenseChange': {'properties': {'agentIds': {'type': 'array'}, 'licenseTypes': {'type': 'array', 'items': {'enum': ['EDR', 'AV']}}}}}},
                'paths': {'/Agents/assignLicense': lic, '/Agents/unassignLicense': lic, '/Policies': {'get': {}}, '/Policies/{id}': {'get': {}, 'patch': {}},
                          **{p: {} for p in ('/api/Alerts', '/api/Alerts/archive', '/api/Alerts/unarchive', '/api/Agents', '/api/Agents/toggleIsolation',
                                           '/api/ExtensionResponses/execute', '/api/ExtensionResponseDetails', '/api/QuarantinedFiles',
                                           '/api/QuarantinedFiles/createRestoreFileJobs', '/api/QuarantinedFiles/createDeleteFileJobs',
                                             )}}}
    if pad == '/api/Agents/toggleIsolation':
        for g in _EDR_AGENTS:
            if g['id'] in ((body or {}).get('ids') or []):
                g['_wil'] = bool((body or {}).get('isolated'))
                g['_n'] = 0
        return {}
    if pad == '/api/Agents':   # isolatie gaat pas in bij de 'check-in' (tweede keer ophalen)
        for g in _EDR_AGENTS:
            if '_wil' in g:
                g['_n'] += 1
                if g['_n'] >= 2:
                    g['isolated'] = g.pop('_wil')
        return [{k: v for k, v in g.items() if not k.startswith('_')} for g in _EDR_AGENTS]
    if pad == '/api/extensions' and methode == 'GET':   # zoals echt: de lijst geeft geen argumenten en geen script mee, wel verwijderde
        return [{k: v for k, v in e.items() if k != 'args'} for e in _EDR_EXT] + [{'id': 'eweg', 'name': 'Oude actie', 'type': 'response', 'active': True, 'deleted': True}]
    if pad in ('/api/Agents/assignLicense', '/api/Agents/unassignLicense') and (not (body or {}).get('agentIds') or not set((body or {}).get('licenseTypes') or [None]) <= {'EDR', 'AV'}):
        raise ApiFout('Datto EDR 422: (testmodus) agentIds en licenseTypes (EDR, AV) zijn verplicht', 422)
    if pad == '/api/extensions' and methode == 'POST':   # eigen acties (h_edrq): toevoegen of bijwerken
        x = next((e for e in _EDR_EXT if e['id'] == (body or {}).get('id')), None)
        if not x:
            x = {'id': f'eigen{len(_EDR_EXT)}'}
            _EDR_EXT.append(x)
        x.update({k: v for k, v in (body or {}).items() if k in ('name', 'type', 'description', 'active')})
        return x
    if pad == '/api/ExtensionResponses/execute':
        rid = f'resp-{len(_EDR_RESP) + 1}'
        _EDR_RESP[rid] = {'id': rid, 'n': 0, 'extensionId': (body or {}).get('extensionId'), 'hostId': (body or {}).get('hostId') or (body or {}).get('agentId'),
                          'alertId': (body or {}).get('alertId'), 'args': (body or {}).get('args'), 'createdOn': nu}
        return {'id': rid, 'status': 'Queued'}
    if pad.startswith('/api/ExtensionResponses/') or pad.startswith('/api/ExtensionResponseQueues/'):
        r = _EDR_RESP.get(pad.split('/')[3])
        if not r:
            raise ApiFout('(testmodus) onbekend', 404)
        r['n'] += 1
        uit = {'id': r['id'], 'extensionId': r['extensionId'], 'hostId': r['hostId'], 'alertId': r['alertId'], 'createdOn': r['createdOn']}
        if r['n'] < 3:
            return {**uit, 'status': 'Queued' if r['n'] == 1 else 'Running'}
        out = ('Evidence collected: 412 processen, 88 netwerkverbindingen, 3 eventlogs. Upload: https://voorbeeld.infocyte.com/recovery/evidence.zip'
               if r['extensionId'] == 'e6' else 'Klaar.')
        naam = next((e['name'] for e in _EDR_EXT if e['id'] == r['extensionId']), '')
        if naam.startswith('Justdata '):
            out = r.setdefault('_uit', '') or _edr_eigen_actie(naam, r['hostId'], (r.get('args') or {}).get('path') or '')
            r['_uit'] = out
        return {**uit, 'status': 'Completed', 'success': True, 'endedOn': nu, 'outputString': out}
    if pad == '/api/ExtensionResponseDetails':   # ook een in de console gestarte actie (door een collega)
        uit = [{'id': 'console-1', 'extensionName': 'Kill Process', 'email': 'collega@voorbeeld.nl', 'hostId': 'g7', 'hostname': 'VB-DC01', 'alertId': 'c1',
                'status': 'Completed', 'success': True, 'createdOn': '2026-12-12T08:20:00Z', 'endedOn': '2026-12-12T08:21:00Z', 'outputString': 'Proces setup_x64.exe (PID 4120) beeindigd.'}]
        return [x for x in uit if all(x.get(k) == v for k, v in w.items() if k in ('hostId', 'alertId', 'extensionId'))]
    if pad == '/api/ExtensionResponseQueueDetails':
        return []
    if pad == '/api/QuarantinedFiles' and methode == 'GET':
        uit = [{**q, 'status': {'quarantined': 'Quarantined', 'restored': 'Restored', 'deleted': 'Deleted'}[q['status']], 'alertId': f"b{q['id'][1:]}", 'threat': q['threatName']}
               for q in _EDR_Q]
        return [x for x in uit if not w.get('agentId') or x['agentId'] == w['agentId']]
    if pad in ('/api/QuarantinedFiles/createRestoreFileJobs', '/api/QuarantinedFiles/createDeleteFileJobs'):
        wh = _j.loads((params or {}).get('where') or '{}').get('id')
        ids = wh.get('inq') if isinstance(wh, dict) else [wh]
        for q in _EDR_Q:
            if q['id'] in ids:
                q['status'] = 'restored' if 'Restore' in pad else 'deleted'
        return {}
    if pad in ('/api/Alerts/archive', '/api/Alerts/unarchive'):
        wh = _j.loads((params or {}).get('where') or '{}').get('id')
        for x in _EDR_ALERTS:
            if x['id'] == wh or (isinstance(wh, dict) and x['id'] in wh.get('inq', [])):
                x['archived'] = pad.endswith('/archive')
        return {}
    if pad.startswith('/api/Alerts/') and pad.endswith('/comments'):
        aid = pad.split('/')[3]
        if methode == 'POST':
            _EDR_COMM.setdefault(aid, []).append({'id': str(len(_EDR_COMM)), 'value': (body or {}).get('value'), 'createdOn': nu})
            return _EDR_COMM[aid][-1]
        return ([{'id': 'k0', 'value': 'Gebruiker gebeld, onderzoekt de downloadmap.', 'createdOn': '2026-12-12T08:30:00Z', 'author': {'email': 'collega@voorbeeld.nl'}}]
                if aid == 'c1' else []) + _EDR_COMM.get(aid, [])
    return _nep_edr2(methode, pad, sl, params, body)


# v2.166.0: opruimen. Agents die niet meer in RMM staan of lang stil zijn (OUD-LT-xxx staan wel in de nep-RMM)
def _nep_dagen(n):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - n * 86400 - 60))


for _g in _EDR_AGENTS:
    _g['heartbeat'] = _nep_dagen(0 if _g['active'] else 2)
for _i in range(60):
    _los = _i % 4 == 0          # niet meer in RMM
    _srv = _i % 20 == 5
    _EDR_AGENTS.append({'id': f'go{_i}', 'hostname': (f'WEG-{"SRV" if _srv else "LT"}-{_i:03d}' if _los or _srv else f'OUD-LT-{_i:03d}'), 'ipstring': f'10.9.0.{_i + 10}',
                        'active': _i == 0, 'heartbeat': _nep_dagen((0, 5, 12)[_i // 4 % 3] if _los and _i < 24 else 20 + _i * 6), 'isolated': False,
                        'locationId': ('l1', 'l3', 'l2')[_i % 3], 'os': 'Windows Server 2016' if _srv else 'Windows 10 Pro', 'licenses': ['EDR', 'AV'],
                        'data': {'rmmUid': f'verdwenen-{_i}' if _los or _srv else f'oud-{_i}'}})
_EDR_AGENTS.append({'id': 'gdub', 'hostname': 'KOR-LT-001', 'ipstring': '10.0.0.99', 'active': False, 'heartbeat': _nep_dagen(140), 'isolated': False, 'locationId': 'l1',
                    'os': 'Windows 10 Pro', 'licenses': ['EDR'], 'data': {'rmmUid': 'oude-registratie'}})
_EDR_AGENTS.append({'id': 'gels', 'hostname': 'BOS-LT-007', 'ipstring': '10.1.0.77', 'active': False, 'heartbeat': _nep_dagen(45), 'isolated': False, 'locationId': 'l2',
                    'os': 'Windows 11 Pro', 'licenses': ['EDR'], 'data': {'rmmUid': 'bestaat-niet-meer'}})
_EDR_AGENTS.append({'id': 'gstuk', 'hostname': 'KOR-PC-RECEPTIE', 'ipstring': '10.0.0.98', 'active': False, 'heartbeat': _nep_dagen(120), 'isolated': False, 'locationId': 'l1',
                    'os': 'Windows 11 Pro', 'licenses': ['EDR'], 'data': {}})
_EDR_AGENTS.append({'id': 'gfout', 'hostname': 'FOUT-LT-01', 'ipstring': '10.0.0.97', 'active': False, 'heartbeat': _nep_dagen(200), 'isolated': False, 'locationId': 'l1',
                    'os': 'Windows 11 Pro', 'licenses': ['EDR'], 'data': {'rmmUid': 'weg-weg'}})
_EDR_AGENTS[0]['data'] = {'rmmUid': next(d['uid'] for d in _NEP_DEV if d['hostname'] == 'KOR-LT-001')}


def _nep_edr4(methode, pad, sl=None, params=None, body=None, **_kw):
    deel = pad.split('/')   # ['', 'api', 'Agents', id, 'uninstall'?]
    if len(deel) >= 4 and deel[2] == 'Agents' and (methode == 'DELETE' or deel[-1] == 'uninstall'):
        time.sleep(0.05)
        g = next((x for x in _EDR_AGENTS if x['id'] == deel[3]), None)
        if not g:
            raise ApiFout('(testmodus) niet gevonden', 404)
        if g['id'] == 'gfout':
            raise ApiFout('Datto EDR 500: (testmodus) nagebootste fout', 500)
        if methode == 'DELETE':
            _EDR_AGENTS.remove(g)
            return {'count': 1}
        g['markedForUninstall'] = True
        return {}
    return _nep_edr3(methode, pad, sl, params, body, **_kw)


_HEDR._req = _nep_edr4



# ---------- v2.59: Pax8 en ontbrekende klanten (nagebootst) ----------
from . import h_pax8 as _HP8, h_gdapnieuw as _HGN  # noqa: E402
_HP8._sleutels = lambda: {'id': 'x', 'secret': 'y'}
_P8_PROD = [{'id': 'p-bp', 'name': 'Microsoft 365 Business Premium', 'vendorName': 'Microsoft', 'vendorSku': 'CFQ7TTC0LCHC'},
            {'id': 'p-bs', 'name': 'Microsoft 365 Business Standard', 'vendorName': 'Microsoft', 'vendorSku': 'CFQ7TTC0LDPB'},
            {'id': 'p-ex1', 'name': 'Exchange Online (Plan 1)', 'vendorName': 'Microsoft', 'vendorSku': 'CFQ7TTC0LH16'}]
_P8_PRIJS = {'p-bp': (17.6, 22.0, 21.12, 26.4), 'p-bs': (10.4, 13.0, 12.48, 15.6), 'p-ex1': (3.2, 4.0, 3.84, 4.8)}
_P8_BEDR = [{'id': 'c1', 'name': 'Bakkerij De Korenaar B.V.', 'website': 'korenaar.test'}, {'id': 'c2', 'name': 'Advocatenkantoor De Wit', 'website': ''},
            {'id': 'c3', 'name': 'Tandartspraktijk Glimlach', 'website': 'glimlach.nl'}, {'id': 'c4', 'name': 'Sportvereniging De Rakkers', 'website': ''}]
_P8_ABO = {'c1': [{'id': 's1', 'productId': 'p-bp', 'productName': 'Microsoft 365 Business Premium', 'quantity': 12, 'billingTerm': 'Monthly',
                   'commitmentTerm': {'term': '1-Year', 'endDate': '2027-03-01'}, 'price': 22.0, 'partnerCost': 17.6, 'status': 'Active'},
                  {'id': 's2', 'productId': 'p-ex1', 'productName': 'Exchange Online (Plan 1)', 'quantity': 3, 'billingTerm': 'Monthly',
                   'commitmentTerm': {'term': 'Monthly'}, 'price': 4.8, 'partnerCost': 3.84, 'status': 'Active'}]}


def _nep_pax8(methode, pad, params=None, body=None, sl=None):
    pg = lambda l: {'content': l, 'page': {'size': 200, 'totalElements': len(l), 'totalPages': 1, 'number': 0}}  # noqa: E731
    if pad == '/companies':
        return pg(_P8_BEDR)
    if pad == '/products':
        q = str((params or {}).get('search') or '').lower()
        return pg([x for x in _P8_PROD if not q or q in x['name'].lower()])
    if pad.startswith('/products/') and pad.endswith('/pricing'):
        pid = pad.split('/')[2]
        j_b, j_s, m_b, m_s = _P8_PRIJS.get(pid, (1, 2, 1.2, 2.4))
        return {'content': [{'billingTerm': 'Monthly', 'commitmentTerm': '1-Year', 'commitmentTermInMonths': 12, 'rates': [{'partnerBuyRate': j_b, 'suggestedRetailPrice': j_s, 'startQuantityRange': 0}]},
                            {'billingTerm': 'Monthly', 'commitmentTerm': 'Monthly', 'commitmentTermInMonths': 1, 'rates': [{'partnerBuyRate': m_b, 'suggestedRetailPrice': m_s, 'startQuantityRange': 0}]},
                            {'billingTerm': 'Annual', 'commitmentTerm': '1-Year', 'commitmentTermInMonths': 12, 'rates': [{'partnerBuyRate': round(j_b * 12 * 0.95, 2), 'suggestedRetailPrice': round(j_s * 12 * 0.95, 2), 'startQuantityRange': 0}]}]}
    if pad == '/subscriptions':
        cid = (params or {}).get('companyId')
        return pg(_P8_ABO.get(cid, []) if cid else [dict(x, companyId=k) for k, v in _P8_ABO.items() for x in v])
    raise ApiFout(f'(testmodus) Pax8 kent {pad} niet', 404)


_HP8._req = _nep_pax8

# v2.122: Pax8-inkoop (bestellen, wijzigen, opzeggen) nagebootst
_P8_PROD += [{'id': 'p-e3', 'name': 'Microsoft 365 E3', 'vendorName': 'Microsoft', 'vendorSku': 'CFQ7TTC0LFLZ', 'requiresCommitment': True},
             {'id': 'p-inky', 'name': 'Inky Phish Fence', 'vendorName': 'INKY', 'vendorSku': 'INKY-PF'},
             {'id': 'p-acr', 'name': 'Acronis Cyber Protect Cloud - per workstation', 'vendorName': 'Acronis', 'vendorSku': 'ACR-WS'},
             {'id': 'p-teams', 'name': 'Microsoft Teams Essentials', 'vendorName': 'Microsoft', 'vendorSku': 'CFQ7TTC0RM8K', 'requiresCommitment': True}]
_P8_BEDR[3]['status'] = 'Inactive'
_P8_ORDERS: list = [{'id': 'o-1', 'companyId': 'c1', 'createdDate': '2026-11-20', 'orderedByUserEmail': 'directie@voorbeeld.nl',
                     'lineItems': [{'productId': 'p-bp', 'quantity': 2, 'billingTerm': 'Monthly', 'provisioningDetails': [
                         {'key': 'partnerLocationMpnId', 'values': ['1234567']}, {'key': 'companyRegistrationNumber', 'values': ['12345678']},
                         {'key': 'gdapOptIn', 'values': ['No, I will manage GDAP myself']}]}]},
                    {'id': 'o-2', 'companyId': 'c2', 'createdDate': '2026-12-01T03:12:00', 'orderedBy': 'systemadmin', 'lineItems': [{'productId': 'p-bp', 'quantity': 5, 'billingTerm': 'Annual'}]},
                    {'id': 'o-3', 'companyId': 'c3', 'createdDate': '2025-03-04', 'orderedBy': 'systemadmin', 'lineItems': [{'productId': 'p-bp', 'quantity': 1, 'billingTerm': 'Monthly'}]}]


def _nep_pax8_inkoop(methode, pad, params=None, body=None, sl=None):
    import copy as _copy
    pg = lambda l: {'content': l, 'page': {'size': 200, 'totalElements': len(l), 'totalPages': 1, 'number': 0}}  # noqa: E731
    delen = pad.strip('/').split('/')
    if methode == 'GET' and pad == '/products':
        q = str((params or {}).get('search') or '').lower()
        return pg([x for x in _P8_PROD if not q or q in x['name'].lower()])
    if methode == 'GET' and len(delen) == 2 and delen[0] == 'products':
        return next((x for x in _P8_PROD if x['id'] == delen[1]), {})
    if pad.endswith('/dependencies'):
        return {'commitmentDependencies': [{'id': 'cm-1y', 'term': '1-Year', 'autoRenew': True, 'allowForQuantityIncrease': True, 'allowForQuantityDecrease': False,
                                            'allowForEarlyCancellation': False, 'cancellationFeeApplied': True},
                                           {'id': 'cm-m', 'term': 'Monthly', 'autoRenew': True, 'allowForQuantityIncrease': True, 'allowForQuantityDecrease': True,
                                            'allowForEarlyCancellation': True, 'cancellationFeeApplied': False}], 'productDependencies': []}
    if pad.endswith('/provision-details'):
        if delen[1] in ('p-inky', 'p-acr'):
            return {'content': []}
        return {'content': [
            {'key': 'msCustExists', 'label': 'Does the customer have a Microsoft account?', 'valueType': 'Single-Value',
             'possibleValues': ['No, the customer does not have a Microsoft account', 'Yes, the customer has and can log into their Microsoft account']},
            {'key': 'msTenantId', 'label': 'Microsoft Customer Tenant ID', 'valueType': 'Input', 'description': 'Alleen bij een bestaande tenant'},
            {'key': 'msDomain', 'label': 'Desired .onmicrosoft.com Customer Domain Prefix', 'valueType': 'Input', 'description': 'Alleen bij een nieuwe tenant'},
            {'key': 'mca2020FirstName', 'label': 'MCA acceptance: first name', 'valueType': 'Input'},
            {'key': 'mca2020LastName', 'label': 'MCA acceptance: last name', 'valueType': 'Input'},
            {'key': 'mca2020Email', 'label': 'MCA acceptance: email', 'valueType': 'Input'},
            {'key': 'mca2020EffectiveDate', 'label': 'Date of Acceptance', 'valueType': 'Input', 'description': 'YYYY-MM-DD'},
            {'key': 'gdapOptIn', 'label': 'Pax8 Granular Delegated Admin Relationship (GDAP)', 'valueType': 'Single-Value',
             'description': 'Find out more about GDAP role types <a href="https://learn.microsoft.com/en-us/azure/active-directory/roles/permissions-reference" target="_blank"><u>here</u></a>. Due to the establishment of GDAP and limitations with the Microsoft Graph API, we will no longer be able to create users and assign licenses via API.',
             'possibleValues': ['Yes, Pax8 should request GDAP', 'No, I will manage GDAP myself']},
            {'key': 'partnerLocationMpnId', 'label': 'Location Microsoft Partner Network ID (Location MPN ID)', 'valueType': 'Input',
             'description': 'You can locate your Location MPN ID by clicking here: <a target="_blank" href= https://partner.microsoft.com/dashboard/v2/account-settings/organization/identity> https://partner.microsoft.com/dashboard/v2/account-settings/organization/identity </a> This PLA ID (formerly MPN ID) must be associated with a reseller tenant that matches the CSP region for the customer.'},
            {'key': 'companyRegistrationNumber', 'label': 'Company Registration Number', 'valueType': 'Input',
             'description': 'Please Note: If you do not know your Company Registration Number, it can be found by navigating to the links below: <br> For companies in Europe use this <a target="_blank" href=https://e-justice.europa.eu/searchBris.do>link</a> <br> For companies in Thailand use this <a target="_blank" href=https://datawarehouse.dbd.go.th/searchJuristicInfo>link</a>'}]}
    if pad == '/orders' and methode == 'POST':
        for r in body.get('lineItems') or []:
            if r['productId'] in ('p-e3', 'p-teams') and not r.get('commitmentTermId'):
                raise ApiFout('Pax8 422: {"type":"x","message":"Invalid order","status":422,"details":[{"message":"commitmentTermId is required for this product"}]}', 422)
            pd = {x['key']: x['values'][0] for x in r.get('provisioningDetails') or []}
            if r['productId'].startswith('p-') and r['productId'] not in ('p-inky', 'p-acr') and not (pd.get('msTenantId') or pd.get('msDomain')):
                raise ApiFout('Pax8 422: {"type":"x","message":"Invalid order","status":422,"details":[{"message":"msTenantId or msDomain is required"}]}', 422)
        if str((params or {}).get('isMock')) == 'true':
            return {}
        o = {'id': f'o-{len(_P8_ORDERS) + 1}', 'createdDate': time.strftime('%Y-%m-%d'), **_copy.deepcopy(body)}
        _P8_ORDERS.insert(0, o)
        for r in body['lineItems']:
            p = next((x for x in _P8_PROD if x['id'] == r['productId']), {})
            _P8_ABO.setdefault(body['companyId'], []).append({'id': f"s{sum(len(v) for v in _P8_ABO.values()) + 1}", 'productId': r['productId'], 'productName': p.get('name', ''),
                                                             'quantity': r['quantity'], 'billingTerm': r['billingTerm'], 'startDate': time.strftime('%Y-%m-%d'),
                                                             'commitmentTerm': {'term': '1-Year' if r.get('commitmentTermId') == 'cm-1y' else 'Monthly', 'endDate': '2027-12-07'},
                                                             'price': 10.0, 'partnerCost': 8.0, 'status': 'Active'})
        return o
    if pad == '/orders':
        return pg(_P8_ORDERS)
    if pad == '/companies' and methode == 'POST':
        n = {'id': f'c{len(_P8_BEDR) + 1}', 'name': body['name'], 'website': body.get('website'), 'externalId': body.get('externalId'), 'status': 'Active', 'address': body['address']}
        _P8_BEDR.append(n)
        return n
    if delen[0] == 'subscriptions' and len(delen) >= 2:
        sub = next((x for v in _P8_ABO.values() for x in v if x['id'] == delen[1]), None)
        if not sub:
            raise ApiFout('Pax8 404: niet gevonden', 404)
        cid = next(k for k, v in _P8_ABO.items() if sub in v)
        if len(delen) == 3:
            return {'content': [dict(sub, updatedDate='2026-12-01'), dict(sub, quantity=max(1, sub['quantity'] - 2), updatedDate='2026-06-01')]}
        if methode == 'PUT':
            if sub.get('commitmentTerm', {}).get('term') == '1-Year' and body['quantity'] < sub['quantity']:
                raise ApiFout('Pax8 422: {"message":"Invalid subscription update","details":[{"message":"Quantity decrease is not allowed outside the cancellation window"}]}', 422)
            sub['quantity'] = body['quantity']
            return dict(sub, companyId=cid)
        if methode == 'DELETE':
            sub['status'] = 'PendingCancel' if (params or {}).get('cancelDate') else 'Cancelled'
            sub['endDate'] = str((params or {}).get('cancelDate') or time.strftime('%Y-%m-%d'))
            return {}
        return dict(sub, companyId=cid)
    return _nep_pax8(methode, pad, params, body, sl)


_HP8._req = _nep_pax8_inkoop
from . import h_pax8inkoop as _HPI  # noqa: E402
_HPI.is_pax8_inkoop = lambda staat: True
from . import rechten as _RCHPX
_RCHPX.is_pax8_inkoop = lambda staat: True   # ook voor ticketvenster en bestellen vanuit een offerte
_HGN._relaties = lambda c, vers=False: [{'id': 'r-oud', 'status': 'expired', 'endDateTime': '2026-10-01T00:00:00Z', 'customer': {'tenantId': 't-oud', 'displayName': 'Fysiotherapie Beweeg'}}]
API['gdap.nieuw'] = lambda c, b: (c.L(f"(testmodus) Nieuwe GDAP-relatie voor {b.get('name')}"), {'id': 'rel-nieuw', 'name': f"Justdata {b.get('name')} 202611292100",
                                  'link': 'https://admin.microsoft.com/AdminPortal/Home#/partners/invitation/granularAdminRelationships/rel-nieuw',
                                  'soort': b.get('soort') or 'definitief', 'days': 90 if b.get('soort') == 'tijdelijk' else 730, 'autoExtend': b.get('soort') != 'tijdelijk', 'roles': 24})[1]


def _px_term(sid, term, sell):
    kort = {'month': 'maand-maand', 'year': 'maand-jaar', 'yearUpfront': 'jaar-jaar'}[term]
    return {'term': term, 'label': kort, 'short': kort, 'serviceId': sid, 'serviceName': '', 'sell': sell, 'buy': round(sell * 0.85, 2)}


API['px.keuze'] = lambda c, b: {'configured': True, 'products': [   # testgegevens: Pax8-licenties per termijn
    {'productId': 'px-bp', 'name': 'Microsoft 365 Business Premium', 'terms': [_px_term(9001, 'month', 25.98), _px_term(9002, 'year', 21.65), _px_term(9003, 'yearUpfront', 20.57)]},
    {'productId': 'px-bb', 'name': 'Microsoft 365 Business Basic', 'terms': [_px_term(9011, 'month', 6.84), _px_term(9012, 'year', 5.70)]},
    {'productId': 'px-ex', 'name': 'Exchange Online (Plan 1)', 'terms': [_px_term(9021, 'month', 4.50), _px_term(9022, 'year', 3.75), _px_term(9023, 'yearUpfront', 3.56)]}]}


# v2.64: lokaal account justdata (testmodus): de eerste gekozen computer heeft nog geen account
_JD_JOBS: dict = {}


def _mock_justdata(c, b):
    if len(str(b.get('password') or '')) < 12:
        raise ApiFout('Het wachtwoord moet minimaal 12 tekens zijn.')
    jobs = []
    for i, x in enumerate((b.get('items') or [])[:100]):
        uid = f"mockjd-{len(_JD_JOBS) + 1}"
        _JD_JOBS[uid] = {'t': time.time(), 'missing': i == 0 and not b.get('create'), 'create': bool(b.get('create')), 'name': x.get('name')}
        jobs.append({'uid': uid, 'name': x.get('name'), 'component': x.get('name'), 'device': x['uid'], 'deviceName': x.get('name')})
    c.L(f"(testmodus) Lokaal account justdata: {'aanmaken' if b.get('create') else 'wachtwoord resetten'} op {len(jobs)} computer(s).")
    return {'jobs': jobs, 'errors': []}


_oud_omg_job = API.get('omg.job')


def _mock_omg_job(c, b):
    eigen = [j for j in (b.get('jobs') or []) if str(j.get('uid', '')).startswith('mockjd-')]
    rest = [j for j in (b.get('jobs') or []) if j not in eigen]
    uit = (_oud_omg_job(c, {**b, 'jobs': rest})['jobs'] if rest and _oud_omg_job else [])
    for j in eigen:
        x = _JD_JOBS.get(j['uid']) or {}
        klaar = time.time() - x.get('t', 0) > 4
        out = ''
        if klaar:
            out = (f"ACCOUNT ONTBREEKT: het lokale account justdata bestaat niet op {x.get('name')}.\nKLAAR" if x.get('missing')
                   else f"Lokaal account justdata aangemaakt op {x.get('name')} en lid gemaakt van Administrators. Het wachtwoord verloopt niet.\nKLAAR" if x.get('create')
                   else f"Wachtwoord van het lokale account justdata opnieuw ingesteld op {x.get('name')}. Het account staat aan, is lid van Administrators en het wachtwoord verloopt niet meer.\nKLAAR")
        uit.append({'uid': j['uid'], 'status': 'completed' if klaar else 'active', 'ok': True if klaar else None, 'output': out, 'done': klaar,
                    **({'missing': True} if klaar and x.get('missing') else {})})
    return {'jobs': uit}


API['rmm.justdata'] = _mock_justdata
API['omg.job'] = _mock_omg_job


# ---------- v2.65: INKY (nagebootste API; de echte h_inky-logica draait erop) ----------
from . import h_inky as _HIK  # noqa: E402
from .mock_inky import NepInky as _NepInky  # noqa: E402
import random as _rnd  # noqa: E402
import re  # noqa: E402
_HIK._sleutels = lambda: {'region': 'eu', 'key': 'inky_ext_testmodus0000000000000000'}
_HIK._S = _NepInky()


# ---------- v2.65: IT Glue-documenten lezen (secties, afvinklijst) en nieuw document ----------
_IG_SECTIES = str([{'document_id': 77, 'sort': 0, 'id': 1, 'resource_type': 'Document::Heading', 'resource': {'content': 'Client portal requests instellen', 'level': 2}},
                   {'document_id': 77, 'sort': 1, 'id': 2, 'resource_type': 'Document::Text', 'resource': {'content': '<p>Hallo collega,</p><p>Zo stel je het in:</p><ul><li>Ga naar <b>Admin &gt; Features</b></li><li>Zet <i>Client Portal</i> aan</li></ul><script>alert(1)</script>'}},
                   {'document_id': 77, 'sort': 2, 'id': 3, 'resource_type': 'Document::Step', 'resource': {'content': '<p>Kies het formulier en sla op.</p>'}},
                   {'document_id': 77, 'sort': 3, 'id': 4, 'resource_type': 'Document::Gallery', 'resource': {}}])
_IG_ASSETS = {
    '201': {'name': 'Nieuwe medewerker: test455', 'traits': {'titel': 'Nieuwe medewerker: test455', 'medewerker': 'test455', 'soort': 'Nieuwe medewerker', 'ticket': 'T20261128.0023',
                                                          'status': '2/12 gedaan', 'afvinklijst': '<ul><li>&#9745; Account aangemaakt in Microsoft 365</li><li>&#9745; Licentie(s) toegewezen</li><li>&#9744; Groepen en Teams toegevoegd</li><li>&#9744; MFA ingesteld en getest</li></ul>'}},
}
_ig_index_oud = _ig_index


def _ig_index2():
    r = _ig_index_oud()
    r['docs'] += [{'id': 'd77', 'title': 'Autotask instellen client portal requests', 'org': 'Justdata', 'orgId': '3', 'type': 'Document', 'url': 'https://voorbeeld.eu.itglue.com/3/docs/77',
                   'text': _HIG.__dict__.get('_x', '') or 'Client portal requests instellen Hallo collega', 'updated': '2025-09-18'},
                  {'id': '201', 'title': 'Nieuwe medewerker: test455', 'org': 'Justdata', 'orgId': '3', 'type': 'Afvinklijst medewerker (Justdata beheer)',
                   'url': 'https://voorbeeld.eu.itglue.com/3/assets/201', 'text': 'Account aangemaakt Licentie(s) toegewezen', 'updated': '2026-11-28'}]
    for k, a in _IG_ASSETS.items():
        if k.startswith('n'):
            r['docs'].append({'id': k, 'title': a['name'], 'org': a['org'], 'orgId': '1', 'type': 'Documentatie (Justdata beheer)', 'url': '', 'text': a['traits']['inhoud'], 'updated': '2026-11-30'})
    return r


def _nep_ig_req(methode, pad, params=None, body=None, sleutel=None):
    if methode == 'GET' and pad.startswith('/flexible_assets/'):
        a = _IG_ASSETS.get(pad.split('/')[2])
        if not a:
            raise ApiFout('niet gevonden', 404)
        return {'data': {'id': pad.split('/')[2], 'attributes': {'name': a['name'], 'traits': a['traits']}}}
    if methode == 'GET' and '/relationships/documents/' in pad:
        return {'data': {'id': '77', 'attributes': {'name': 'Autotask instellen client portal requests', 'content': _IG_SECTIES}}}
    if pad == '/flexible_asset_types' and methode == 'GET':
        return {'data': [{'id': 'ft9', 'attributes': {'name': 'Documentatie (Justdata beheer)'}}]}
    if pad == '/flexible_assets' and methode == 'POST':
        at = body['data']['attributes']
        k = f'n{len(_IG_ASSETS) + 1}'
        org = next((o['name'] for o in _ig_index_oud()['orgs'] if o['id'] == at['organization-id']), '')
        _IG_ASSETS[k] = {'name': at['traits']['titel'], 'org': org, 'traits': at['traits']}
        return {'data': {'id': k, 'attributes': {'resource-url': f'https://voorbeeld.eu.itglue.com/1/assets/{k}'}}}
    if methode == 'PATCH' and pad.startswith('/flexible_assets/'):
        a = _IG_ASSETS.get(pad.split('/')[2])
        if a:
            a['traits'].update(body['data']['attributes']['traits'])
        return {'data': {'id': pad.split('/')[2]}}
    raise ApiFout(f'(testmodus) IT Glue kent {methode} {pad} niet', 404)


_HIG.ophalen_index = _ig_index2
_HIG._req = _nep_ig_req
_HIG._alle = lambda pad, params=None, max_=20000: (_nep_ig_req('GET', pad).get('data') or [])



# ---------- v2.66: Bedrijven in bulk (nagebootst) ----------
_BD_TYPES = [{'value': 1, 'label': 'Customer'}, {'value': 2, 'label': 'Lead'}, {'value': 3, 'label': 'Prospect'}, {'value': 9, 'label': 'Former Customer'}]
_BD = [{'id': 101, 'name': 'Bakkerij De Korenaar B.V.', 'typeId': 1, 'city': 'Lelystad', 'phone': '0320 123456', 'active': True, 'last': '2026-11-28', 'created': '2021-03-01'},
       {'id': 102, 'name': 'Advocatenkantoor De Wit', 'typeId': 1, 'city': 'Almere', 'phone': '036 1234567', 'active': True, 'last': '2026-11-20', 'created': '2022-05-12'},
       {'id': 103, 'name': 'Installatiebedrijf Bos', 'typeId': 1, 'city': 'Dronten', 'phone': '0321 112233', 'active': True, 'last': '2026-10-02', 'created': '2020-01-15'},
       {'id': 104, 'name': 'Tandartspraktijk Glimlach', 'typeId': 3, 'city': 'Lelystad', 'phone': '', 'active': True, 'last': '2026-06-01', 'created': '2026-05-30'},
       {'id': 105, 'name': 'Oud Bedrijf B.V.', 'typeId': 9, 'city': 'Zwolle', 'phone': '', 'active': False, 'last': '2024-02-01', 'created': '2018-01-01'}]


def _bd_lijst(c, b):
    st, ty, q = b.get('status') or 'actief', b.get('type'), str(b.get('q') or '').lower()
    r = [x for x in _BD if (st == 'alle' or x['active'] == (st == 'actief')) and (ty in (None, '') or str(x['typeId']) == str(ty)) and q in x['name'].lower()]
    lab = {t['value']: t['label'] for t in _BD_TYPES}
    from .h_contractdocs import op_orde
    docs = op_orde()   # v2.120.1: echte berekening op de (nep)contractdocumenten
    return {'companies': [{**x, 'type': lab.get(x['typeId'], ''), 'web': '', 'docs': docs.get(x['id']) or {'state': 'nee', 'text': 'Geen contractdocumenten (NDA, verwerkersovereenkomst, SLA)'}}
                          for x in r], 'types': _BD_TYPES, 'canEdit': True}


def _bd_bulk(c, b):
    res = []
    for i in b['ids']:
        x = next(y for y in _BD if y['id'] == i)
        if b['actie'] in ('inactief', 'actief'):
            x['active'] = b['actie'] == 'actief'
        elif b['actie'] == 'type':
            x['typeId'] = int(b['typeId'])
        elif b['actie'] == 'opruimen':
            x['active'] = False
        res.append({'id': i, 'name': x['name'], 'ok': True})
    c.L(f"(testmodus) Bedrijven {b['actie']}: {len(res)}")
    return {'results': res, 'ok': len(res), 'failed': 0}


API['bd.lijst'] = _bd_lijst
API['bd.bulk'] = _bd_bulk
# audit B12: open tickets en actieve contracten bij 'op inactief' (testmodus: vaste aantallen)
API['bd.inactief.controle'] = lambda c, b: (time.sleep(0.3), {'items': [{'id': int(i), 'tickets': 2 if int(i) == 101 else 0,
                                                                       'contracts': 1 if int(i) in (101, 102) else 0} for i in b.get('ids') or []]})[1]


def _bd_detail(c, b):
    x = next((y for y in _BD if y['id'] == int(b['id'])), _BD[0])
    return {'company': {'id': x['id'], 'active': x['active'], 'type': 'Customer', 'typeId': x['typeId'], 'companyName': x['name'], 'city': x['city'], 'phone': x['phone'],
                        'webAddress': '', 'address1': 'Voorbeeldstraat 1', 'postalCode': '8200 AA'},
            'contacts': [{'id': 501, 'name': 'Medewerker Receptie', 'firstName': 'Sanne', 'lastName': 'Voorbeeld', 'active': True, 'primary': True, 'emailAddress': 'sanne@voorbeeld.nl', 'title': 'Directeur', 'mobilePhone': '0612345678', 'phone': ''},
                         {'id': 502, 'name': 'Pieter Test', 'firstName': 'Pieter', 'lastName': 'Test', 'active': True, 'primary': False, 'emailAddress': 'pieter@voorbeeld.nl', 'title': 'Office manager', 'mobilePhone': '', 'phone': '0320123456'},
                         {'id': 503, 'name': 'Anna Oud', 'firstName': 'Anna', 'lastName': 'Oud', 'active': False, 'primary': False, 'emailAddress': '', 'title': '', 'mobilePhone': '', 'phone': ''}],
            'contracts': [{'id': 1, 'name': 'Full Service - ' + x['name'], 'type': 'Recurring Service', 'status': 'Active', 'active': True, 'start': '2025-01-01', 'end': '2026-12-31', 'default': True, 'old': False, 'number': 'C-1'},
                          {'id': 2, 'name': 'Time & Materials', 'type': 'Time & Materials', 'status': 'Active', 'active': True, 'start': '2023-01-01', 'end': '2024-12-31', 'default': False, 'old': True, 'number': ''},
                          {'id': 3, 'name': 'Blokuren 2022', 'type': 'Block Hours', 'status': 'Inactive', 'active': False, 'start': '2022-01-01', 'end': '2022-12-31', 'default': False, 'old': False, 'number': ''}],
            'tickets': [t for t in _bd_tk(x['id']) if not t['done']], 'site': {}, 'types': _BD_TYPES, 'canEdit': True, 'canSales': True, 'docs': _HBD2._docs_stand(c, x['id'])}


def _bd_tk(cid):
    import random as _r
    g = _r.Random(cid)
    st = [('New', False), ('In Progress', False), ('Waiting Customer', False), ('Complete', True), ('Complete', True), ('Ready to Invoice', True)]
    wie = ['Beheerder Test', 'Servicedesk Medewerker', 'Collega Test', '']
    uit = []
    for i in range(140):
        s, klaar = st[g.randrange(len(st))] if i > 3 else st[i % 3]
        dag = __import__('datetime').date(2026, 11, 29) - __import__('datetime').timedelta(days=i * 5 + g.randrange(4))
        uren = 0 if g.random() < 0.25 else round(g.choice([0.25, 0.5, 0.75, 1, 1.5, 2, 3]), 2)
        mine = uren if g.random() < 0.4 else 0
        uit.append({'id': 7000 + cid * 1000 + i, 'number': f"T{dag.strftime('%Y%m%d')}.{g.randrange(1, 99):04d}", 'title': g.choice(['Outlook start niet', 'Nieuwe medewerker', 'Printer offline', 'Wachtwoord vergeten', 'Teams-telefonie', 'Laptop traag', 'Licentie aanvragen', 'VPN werkt niet']),
                    'status': s, 'done': klaar, 'priority': g.choice(['Low', 'Medium', 'High']), 'type': g.choice(['Incident', 'Service Request']), 'queue': 'Level I Support',
                    'created': dag.isoformat() + 'T09:00:00', 'completed': (dag.isoformat() + 'T15:00:00') if klaar else '', 'last': dag.isoformat() + 'T15:00:00', 'due': '',
                    'assigned': g.choice(wie), 'assignedId': 30, 'contact': g.choice(['Medewerker Receptie', 'Pieter Test', '']), 'hours': uren, 'mine': mine,
                    'workers': ['Beheerder Test'] if mine else (['Collega Test'] if uren else []), 'overdue': False})
    return uit


def _bd_tickets(c, b):
    time.sleep(0.4)
    alle = _bd_tk(int(b['id']))
    st, q, dagen = b.get('status') or 'open', str(b.get('q') or '').lower(), int(b.get('dagen') if b.get('dagen') is not None else 90)
    r = [t for t in alle if (st == 'alle' or t['done'] == (st == 'klaar')) and (not q or q in (t['number'] + ' ' + t['title']).lower())]
    begrensd = st != 'open' and not q and dagen > 0
    if begrensd:
        grens = (__import__('datetime').date(2026, 11, 30) - __import__('datetime').timedelta(days=dagen)).isoformat()
        r = [t for t in r if t['created'] >= grens]
    stappen = [90, 365, 1095, 0]
    i = stappen.index(dagen) if dagen in stappen else 0
    return {'tickets': r, 'dagen': dagen, 'volgende': stappen[i + 1] if begrensd and i + 1 < len(stappen) else None, 'vol': False, 'me': True,
            'totalHours': round(sum(t['hours'] for t in r), 2), 'myHours': round(sum(t['mine'] for t in r), 2)}


from . import h_bedrijf as _HBD2  # noqa: E402
API['bd.detail'] = _bd_detail
API['bd.contract'] = lambda c, b: {'contract': {'id': b['id'], 'contractName': 'Full Service - Bakkerij De Korenaar B.V.', 'type': 'Recurring Service', 'status': 'Active', 'statusId': 1,
                                                 'default': True, 'startDate': '2026-01-01', 'endDate': '2026-12-31', 'contractNumber': '', 'purchaseOrderNumber': '', 'setupFee': 0,
                                                 'estimatedRevenue': 0, 'estimatedHours': 0, 'description': ''},
                                    'statuses': [{'value': 1, 'label': 'Active'}, {'value': 0, 'label': 'Inactive'}], 'canEdit': True,
                                    'services': [{'kind': 'bundle', 'id': 1, 'itemId': 11, 'name': 'Extra Veilig', 'price': 39.5, 'units': 12, 'text': ''}]}
API['bd.contract.catalogus'] = lambda c, b: {'canEdit': True, 'items': [{'kind': 'bundle', 'id': 11, 'name': 'Basis', 'price': 24.5}, {'kind': 'bundle', 'id': 12, 'name': 'Extra Veilig', 'price': 39.5},
    {'kind': 'bundle', 'id': 13, 'name': 'Extra Veilig++', 'price': 54.5}, {'kind': 'service', 'id': 21, 'name': 'Microsoft 365 Business Premium (maand-jaar)', 'price': 22.1},
    {'kind': 'service', 'id': 22, 'name': 'Exchange Online (Plan 1) (maand-jaar)', 'price': 4.2}, {'kind': 'service', 'id': 23, 'name': 'EasyDMARC - extra domein', 'price': 6.0},
    {'kind': 'service', 'id': 24, 'name': 'Basis pakket - per gebruiker', 'price': 24.5, 'part': True}]}
API['bd.contract.toevoegen'] = lambda c, b: (c.L(f"(testmodus) {len(b.get('items') or [])} op contract"), {'results': [{'name': x.get('name'), 'ok': True, 'text': f"{x.get('qty')}x toegevoegd aan het contract"} for x in b.get('items') or []], 'ok': len(b.get('items') or []), 'failed': 0})[1]
API['bd.tickets'] = _bd_tickets


# ---------- v2.67: AD-gebruikers van de domeincontroller (nagebootst; de echte uitvoer-verwerking draait erop) ----------
from . import h_omgevingen as _HOMG  # noqa: E402
_AD_START: dict = {}


def _mock_adusers(c, b):
    cid = str(b.get('companyId') or '')
    if b.get('fresh') or cid not in _AD_START:
        _AD_START[cid] = time.time()
    if time.time() - _AD_START[cid] < 5:
        return {'available': True, 'busy': True, 'dc': 'KOR-DC01', 'since': int(time.time() - _AD_START[cid])}
    uitvoer = '\n'.join(['ADU|s.voorbeeld|Sanne Voorbeeld|s.voorbeeld@korenaar.test|Korenaar/Gebruikers|2026-11-29|Office manager',
                         'ADU|p.test|Pieter Test|p.test@korenaar.test|Korenaar/Gebruikers|2026-11-28|Bakker',
                         'ADU|j.jansen|Jan Jansen|j.jansen@korenaar.test|Korenaar/Gebruikers/Winkel|2026-11-27|Verkoop',
                         'ADU|a.devries|Anna de Vries|a.devries@korenaar.test|Korenaar/Gebruikers/Winkel|2026-11-20|Verkoop', 'AANTAL 4', 'KLAAR'])
    return {'available': True, 'users': _HOMG._ad_regels(uitvoer), 'dc': 'KOR-DC01', 'at': time.strftime('%H:%M')}


API['omg.adusers'] = _mock_adusers
API['omg.lijst'] = lambda c, b: {'server': ['101'], 'install': [], 'adComponent': True,
                                 'detail': {'101': {'domain': 'korenaar.local', 'template': '', 'dc': 'KOR-DC01', 'sync': False, 'auto': True, 'reason': 'server met DC in de naam',
                                                    'install': [], 'installLabel': 'Computerinstallatie'}}}

# ---------- v2.69: Level 1 / Level 2 (testmodus: de testbeheerder heeft de rol Level 2 en ook Level 1) ----------
API['at.niveau'] = lambda c, b: {'l2': True, 'canL1': True, 'l1': 'Level I Support', 'l2Name': 'Level II Support', 'rateL1': 85, 'rateL2': 110}



# ---------- v2.70: SaaS-seats (gearchiveerd, niet beschermd met licentie), seat-acties, restore (nagebootst) ----------
_SEAT_EXTRA = {'User': [('Erik Oud', 'erik@korenaar.test', 'Archived'), ('Fleur Nieuw', 'fleur@korenaar.test', 'Unprotected'), ('Gast Account', 'gast@korenaar.test', 'Unprotected')]}
_bk_seats_oud = _bk_seats


def _bk_seats2(pad, params=None):
    r = _bk_seats_oud(pad, params)
    if pad.endswith('/seats'):
        for i, (n, m, s) in enumerate(_SEAT_EXTRA.get((params or {}).get('seatType'), [])):
            r.append({'name': n, 'mainId': m, 'seatState': s, 'remoteId': f'x{i}', 'seatType': params.get('seatType')})
    return r


_HBK._datto_alle = _bk_seats2
_HBK._gelicentieerd = lambda c, sid, seats: ({'fleur@korenaar.test', 'anna@korenaar.test', 'bram@korenaar.test'}, 'tenant-korenaar')


def _mock_seat_actie(c, b):
    nieuw = {'activeren': 'Active', 'stoppen': 'Unprotected', 'archiveren': 'Unprotected', 'pauzeren': 'Paused'}[b['actie']]   # Unlicense = niet beschermd
    for lijst in _SEAT_EXTRA.values():
        for i, x in enumerate(lijst):
            if f'x{i}' in b['ids']:
                lijst[i] = (x[0], x[1], nieuw)
    _HBK._SEATS.clear()
    c.L(f"(testmodus) {len(b['ids'])} seat(s): {b['actie']}")
    return {'ok': len(b['ids']), 'failed': 0, 'error': ''}


API['bk.saas.seat'] = _mock_seat_actie
API['bk.restore.start'] = lambda c, b: (c.L(f"(testmodus) Restore gestart: {(b.get('item') or {}).get('name')}"),
                                        {'ticket': {'id': b.get('ticketId') or 1, 'number': b.get('ticketNumber') or 'T20261130.0099', 'title': (b.get('new') or {}).get('title') or 'Restore',
                                                    'company': (b.get('item') or {}).get('customer') or ''}, 'url': 'https://portal.dattobackup.com/'})[1]
API['sd.tarieven'] = lambda c, b: {'rates': [{'level': 'l1', 'label': 'Level 1 support', 'app': 75.0, 'role': 'Level I Support', 'autotask': 75.0 if b.get('zetten') else 85.0, 'same': bool(b.get('zetten'))},
                                              {'level': 'l2', 'label': 'Level 2 support', 'app': 127.5, 'role': 'Level II Support', 'autotask': 127.5, 'same': True}], 'done': []}
API['at.niveau'] = lambda c, b: {'l2': True, 'canL1': True, 'l1': 'Level I Support', 'l2Name': 'Level II Support', 'rateL1': 75.0, 'rateL2': 127.5}


# ---------- v2.72: ticketvenster in testmodus (timer, snelle acties) ----------
def _sd_detail(c, b):
    from .h_ticketlog import stand
    tid = int(b['id'])
    alle = {t['id']: t for q in (29682833, 29682834) for t in _sdq(q)}
    t = alle.get(tid) or alle[101]
    return {'ticket': {**t, 'id': tid, 'priorityId': 2, 'type': 'Incident', 'kind': 'incident', 'contactId': 501, 'contact': {'name': 'Medewerker Receptie', 'email': 'sanne@voorbeeld.nl', 'phone': '', 'mobile': '0612345678'},
                       'assignedRoleId': None, 'resolution': '', 'waiting': '', 'longRunning': False, 'checklist': tid in _HAV.heeft_lijst([tid]), 'license': None, 'hours': 0.5,
                       'orders': __import__('m365beheer.h_voorraad', fromlist=['x']).voor_tickets().get(tid),
                       'offers': __import__('m365beheer.h_offerteaanvraag', fromlist=['x']).voor_tickets().get(tid)},
            'notes': [], 'times': [], 'session': stand(tid), 'me': {'id': 30, 'name': 'Beheerder Test'}, 'directie': True, 'pax8': True,
            'statuses': [{'value': 1, 'label': 'New'}, {'value': 8, 'label': 'In Progress'}, {'value': 9, 'label': 'Escalated'}, {'value': 5, 'label': 'Complete', 'done': True},
                         {'value': 12, 'label': 'Ready to Invoice', 'done': True}],
            'priorities': [{'value': 2, 'label': 'Medium'}], 'queues': [{'value': 29682833, 'label': 'Servicedesk (L1)'}, {'value': 29682834, 'label': 'Escalatie (L2)'}],
            'resources': [{'key': str(k), 'id': k, 'roleId': None, 'name': v, 'shared': False} for k, v in _SD_MENSEN.items()]}


API['sd.ticket.detail'] = _sd_detail


# ---------- v2.74: declaraties in testmodus (geen echte SharePoint, e-mail of server) ----------
from . import h_declaratie as _HDC, h_mail as _HML, h_todo as _HTD
_HDC.onbekende_adressen = lambda adressen: [a for a in adressen if 'onbekend' in a]
_HDC.deel_met_administratie = lambda *a, **k: ''
_RAW['declaratie-instellingen'] = _json.dumps({'administratie': ['administratie@voorbeeld.nl']})
_HDC._graph = lambda: (None, 'site')
_HDC._upload = lambda g, site, pad, data: {'id': f'item-{len(data)}', 'webUrl': 'https://voorbeeld.invalid/' + pad, 'parentReference': {'driveId': 'drive-test'}}
_HML.verstuur = lambda van, aan, onderwerp, inhoud, cc=None, antwoord='', bijlagen=None: _LOG_MAIL.append({'van': van, 'aan': aan, 'onderwerp': onderwerp, 'bijlagen': len(bijlagen or [])})
_LOG_MAIL: list = []
_HTD._post = lambda body, ondertekend=True: {'ok': True, 'dklaar': {}}
_HTD._geheim = lambda maken=False: 'a' * 64
API['dc.testmails'] = lambda c, b: {'mails': _LOG_MAIL[-10:]}
_HDC.deel_met_administratie = lambda g=None, site='', adressen=None: ''


# ---------- Tweede behandelaars (v2.77): in het geheugen ----------
_TWEEDE: dict = {}
_TW_NAAM = {30: 'Beheerder Test', 31: 'Servicedesk Medewerker', 32: 'Collega Test'}


def _tw_lijst(tid):
    return [{'id': i, 'resourceId': r, 'roleId': 22, 'name': _TW_NAAM.get(r, f'Medewerker {r}'), 'role': 'Level 2 Support'} for i, r in _TWEEDE.get(int(tid), [])]


def _tw_add(c, b):
    rid = int(str(b.get('resourceId') or 30).split(':')[0])
    ids = [int(i) for i in (b.get('ids') or [b.get('id')]) if i]
    uit = []
    for t in ids:
        l = _TWEEDE.setdefault(t, [])
        al = any(r == rid for _, r in l)
        if not al:
            l.append((len(l) + 1000 + t, rid))
        uit.append({'id': t, 'ok': True, 'already': al})
    c.L(f'Tweede behandelaar toegevoegd aan {len(ids)} ticket(s) (testmodus).')
    return {'results': uit, 'ok': len(uit), 'failed': 0, 'items': _tw_lijst(ids[0]) if len(ids) == 1 else None}


API['sd.tweede'] = lambda c, b: {'items': _tw_lijst(b['id']), 'me': 30}
API['sd.tweede.add'] = _tw_add
API['sd.tweede.weg'] = lambda c, b: (_TWEEDE.__setitem__(int(b['id']), [x for x in _TWEEDE.get(int(b['id']), []) if x[0] != int(b['itemId'])]), {'items': _tw_lijst(b['id'])})[1]


# ---------- Facturatie corrigeren (v2.77.3): 'niet factureren' laat de regel in de testgegevens ook verdwijnen ----------
_fa_oph0 = _HFA.ophalen


def _fa_nul_filter(van, tot):
    r = _fa_oph0(van, tot)
    weg = {str(v['id']) for v in _HFA._stand()['nul']}
    r['tijd'] = [x for x in r['tijd'] if str(x['id']) not in weg]
    r['charges'] = [x for x in r.get('charges') or [] if f"p{x['id']}" not in weg]
    r['pcharges'] = [x for x in r.get('pcharges') or [] if f"q{x['id']}" not in weg]
    return r


_HFA.ophalen = _fa_nul_filter


# ---------- v2.80: templates, licenties van de klant, Microsoft 365-controle, contractkopie (testmodus) ----------
from . import h_projecttemplates as _HPT  # noqa: E402
_TPL: list = [{'id': 60, 'name': 'Beveiliging op orde', 'description': 'Eigen template (testmodus)'}]


def _tpl_lijst(c, b):
    std = [next((t for t in _TPL if t['name'] == n), {'id': f'std:{k}', 'name': n, 'std': True, 'description': ''}) for k, n in _HPT.NAMEN.items()]
    return {'templates': std + [t for t in _TPL if t not in std], 'canEdit': True,
            'standard': [{'key': k, 'name': n, 'phases': len(_HPT.inhoud(k)), 'tasks': sum(len(f['tasks']) for f in _HPT.inhoud(k)),
                          'hours': sum(t['hours'] for f in _HPT.inhoud(k) for t in f['tasks']), 'about': _HPT.OVER.get(k, ''),
                          'group': _HPT.groep(k)} for k, n in _HPT.NAMEN.items()]}


API['pr.template.lijst'] = _tpl_lijst
API['pr.templates'] = lambda c, b: {**_tpl_lijst(c, b), 'people': [{'id': k, 'name': v} for k, v in _SD_MENSEN.items()], 'fixedContract': b.get('opportunityId') == 401,
                                    'fixed': {'linked': {'id': 1, 'name': 'Vaste prijs - Migratie', 'amount': 2500} if b.get('opportunityId') == 401 else None,
                                              'others': [{'id': 2, 'name': 'Vaste prijs - Firewall', 'amount': 900}]}}


def _tpl_maak(c, naam, niveau=None):
    r = _pr_nieuw(c, {'name': naam, 'companyId': 0, 'start': '2026-12-01', 'end': '2027-01-15'})
    fasen = _HPT.inhoud(niveau) if niveau else []
    for i, f in enumerate(fasen):
        fid = 1000 + r['id'] * 20 + i
        _PR_FASEN.append({'id': fid, 'p': r['id'], 'title': f['title'], 'end': '2026-12-20'})
        for t in f['tasks']:
            _PR_TAKEN.append({'id': 50000 + len(_PR_TAKEN), 'p': r['id'], 'title': t['title'], 'phaseId': fid, 'statusId': 1, 'assignedId': None, 'estimated': t['hours'], 'worked': 0, 'end': '2026-12-20'})
    _TPL.append({'id': r['id'], 'name': naam, 'description': ''})
    return {'id': r['id'], 'name': naam, 'phases': len(fasen), 'tasks': sum(len(f['tasks']) for f in fasen), 'errors': []}


def _tpl_std(c, b):
    l = [_tpl_maak(c, _HPT.NAMEN[k], k) for k in (b.get('keys') or _HPT.VOLGORDE) if not any(t['name'] == _HPT.NAMEN[k] for t in _TPL)]
    return {'results': l, 'created': len(l), 'errors': []}


API['pr.template.standaard'] = _tpl_std
API['pr.template.nieuw'] = lambda c, b: _tpl_maak(c, b['name'], str(b.get('van'))[4:] if str(b.get('van')).startswith('std:') else None)
_BP = {'product': 'Microsoft 365 Business Premium', 'productId': 'bp', 'termLabel': '', 'total': 10, 'used': 9, 'free': 1, 'source': 'pax8'}
API['lic.klant'] = lambda c, b: {'licenses': [
    {**_BP, 'key': 'a', 'term': 'year', 'short': 'maand-jaar', 'qty': 8, 'end': '2027-03-12', 'serviceId': 611, 'pending': 0},
    {**_BP, 'key': 'b', 'term': 'month', 'short': 'maand-maand', 'qty': 2, 'end': '', 'serviceId': 612, 'pending': 1},
    {'key': 'ms', 'source': 'microsoft', 'product': 'Exchange Online (Plan 1)', 'productId': '', 'term': '', 'short': '', 'termLabel': '', 'qty': 3, 'end': '2027-01-01', 'serviceId': None,
     'total': 3, 'used': 3, 'free': 0, 'pending': 0}], 'messages': [], 'at': time.strftime('%H:%M'), 'microsoft': True, 'pax8': True}


def _m365_mock(c, b):
    if 'Installatiebedrijf' in str(b.get('company')):
        return {'tid': 't-6666', 'name': 'Installatiebedrijf Bos', 'access': True, 'user': None, 'device': None, 'reason': ''}
    if 'Wit' in str(b.get('company')):
        return {'tid': None, 'reason': f"{b['company']} staat niet in Microsoft 365 beheer (geen GDAP-relatie), of is nog niet gekoppeld."}
    weg = 'pieter' in str(b.get('email'))
    return {'tid': b.get('tid') or {101: 't-1111', 102: 't-6666', 103: 't-6666'}.get(b.get('companyId')) or 't-1111', 'name': 'Bakkerij De Korenaar', 'access': True,
            'user': None if not b.get('email') else not weg, 'device': True, 'reason': f"{b['email']} bestaat niet (meer) in Microsoft 365 van Bakkerij De Korenaar." if weg else ''}


API['omg.m365'] = _m365_mock
API['bd.contract.kopie.info'] = lambda c, b: {
    'contract': {'id': 1, 'companyId': 101, 'type': 'Recurring Service', 'default': True, 'contractName': 'Full Service - Bakkerij De Korenaar', 'startDate': '2025-12-01', 'endDate': '2026-11-30', 'setupFee': 500},
    'services': [{'id': 1, 'itemId': 62, 'kind': 'bundle', 'name': 'Extra Veilig', 'price': 55.5, 'units': 12, 'text': ''},
                 {'id': 2, 'itemId': 611, 'kind': 'service', 'name': 'Microsoft 365 Business Premium (maand-jaar)', 'price': 21.65, 'units': 12, 'text': 'Licentie'},
                 {'id': 3, 'itemId': 612, 'kind': 'service', 'name': 'EasyDMARC - extra domein', 'price': 19.5, 'units': 0, 'text': ''}],
    'others': [{'key': 'ContractExclusionBillingCodes', 'label': 'Uitgesloten werktypen (bijv. after hours / emergency)', 'count': 2}], 'milestones': [], 'blocks': [], 'months': 12,
    'start': '2026-12-01', 'end': '2027-11-30', 'expired': True, 'otherDefault': '', 'canEdit': True}
API['bd.contract.kopie'] = lambda c, b: {'id': 9, 'name': b['name'], 'done': [f"{x['qty']}x {x['name']}" for x in b['items']], 'errors': [],
                                         'wasDefault': ['Full Service - Bakkerij De Korenaar'] if b['default'] else []}



# v2.85 (testmodus): samenvoegen en problems. Eén testproblem (401) met twee incidenten; alles in het geheugen.
_PB = {'problems': {401: {'id': 401, 'number': 'T20261128.0401', 'title': 'Printers vallen uit na Windows-update', 'company': 'Installatiebedrijf Bos', 'companyId': 101,
                          'status': 'In Progress', 'priority': 'High', 'assigned': 'Tweede Lijn A', 'assignedId': 31, 'hours': 30, 'age': 1, 'kind': 'problem', 'url': ''}},
       'links': {103: 401, 4: 401}, 'dicht': set()}
_SDQ_OUD = _HSDN._queue_tickets


def _sdq_pb(queue, max_=300):
    uit = []
    for t in _SDQ_OUD(queue, max_):
        if t['id'] in _PB['dicht']:
            continue
        uit.append({**t, 'problemId': _PB['links'].get(t['id']), 'kind': t.get('kind') or 'incident'})
    return uit


def _pb_lijst():
    return [{**p, 'incidentsOpen': sum(1 for i, q in _PB['links'].items() if q == p['id'] and i not in _PB['dicht'])} for p in _PB['problems'].values() if p['id'] not in _PB['dicht']]


_HSDN._queue_tickets = _sdq_pb
_HSDN._problemen = _pb_lijst
_SD_DETAIL_OUD = API['sd.ticket.detail']


def _sd_detail_pb(c, b):
    tid = int(b['id'])
    if tid in _PB['problems']:
        p = _PB['problems'][tid]
        d = _SD_DETAIL_OUD(c, {'id': 101})
        open_ = sum(1 for i, q in _PB['links'].items() if q == tid and i not in _PB['dicht'])
        d['ticket'] = {**d['ticket'], **p, 'type': 'Problem', 'kind': 'problem', 'incidents': {'total': sum(1 for q in _PB['links'].values() if q == tid), 'open': open_}}
        return d
    d = _SD_DETAIL_OUD(c, b)
    q = _PB['links'].get(tid)
    if q:
        p = _PB['problems'][q]
        d['ticket']['problem'] = {'id': q, 'number': p['number'], 'title': p['title']}
    return d


API['sd.ticket.detail'] = _sd_detail_pb


def _pb_kandidaten(c, b):
    tid = int(b.get('id') or 0)
    alle = [t for q in (29682833, 29682834) for t in _sdq_pb(q)]
    if b.get('ids'):
        return {'fixed': {}}
    rest = [t for t in alle if t['id'] != tid]
    if rest:
        rest[0] = {**rest[0], 'kind': 'change', 'contact': 'Kübra Voorbeeld', 'title': 'Robot leveren en installeren'}
    return {'tickets': rest, 'fixed': {rest[0]['id']: 'Vaste prijs - Robot'} if rest else {}, 'problems': _pb_lijst(), 'self': {}}


def _pb_merge(c, b):
    time.sleep(0.6)
    ids = [int(i) for i in b.get('ids') or []]
    _PB['dicht'].update(ids)
    c.L(f"(testmodus) {len(ids)} ticket(s) samengevoegd in {b['targetId']}.")
    return {'target': {'id': int(b['targetId']), 'number': f"T20261128.{int(b['targetId']):04d}"},
            'merged': [{'id': i, 'number': f'T20261128.{i:04d}', 'title': '', 'notes': 1, 'times': 1, 'timesKept': 0, 'files': 0, 'filesKept': 0} for i in ids]}


def _pb_nieuw(c, b):
    time.sleep(0.6)
    ids = [int(i) for i in b.get('ids') or []]
    al = [i for i in ids if i in _PB['links']]
    if al and not b.get('move'):
        raise ApiFout(f"T20261128.{al[0]:04d} hoort al bij een problem. Een incident hoort bij hooguit één problem; kies 'verplaatsen' om het aan het nieuwe problem te hangen.", 409)
    pid = 400 + len(_PB['problems']) + 1
    _PB['problems'][pid] = {'id': pid, 'number': f'T20261128.{pid:04d}', 'title': b.get('title') or 'Problem', 'company': 'Bakkerij De Korenaar', 'companyId': 101,
                            'status': 'New', 'priority': 'Medium', 'assigned': '', 'assignedId': None, 'hours': 0.1, 'age': 0, 'kind': 'problem', 'url': ''}
    for i in ids:
        _PB['links'][i] = pid
    return {'problem': {'id': pid, 'number': _PB['problems'][pid]['number'], 'title': b.get('title')}, 'linked': [f'T20261128.{i:04d}' for i in ids]}


def _pb_koppel(c, b):
    time.sleep(0.4)
    pid = int(b['problemId'])
    ids = [int(i) for i in b.get('ids') or []]
    al = [i for i in ids if _PB['links'].get(i) not in (None, pid)]
    if al and not b.get('move'):
        raise ApiFout(f"T20261128.{al[0]:04d} hoort al bij een ander problem. Kies 'verplaatsen' om het hierheen te verhuizen.", 409)
    for i in ids:
        _PB['links'][i] = pid
    return {'linked': [f'T20261128.{i:04d}' for i in ids], 'problem': {'id': pid, 'number': _PB['problems'][pid]['number']}}


def _pb_incidenten(c, b):
    pid = int(b['id'])
    alle = {t['id']: t for q in (29682833, 29682834) for t in _SDQ_OUD(q)}
    return {'incidents': [{'id': i, 'number': f'T20261128.{i:04d}', 'title': (alle.get(i) or {}).get('title', 'Incident'), 'company': (alle.get(i) or {}).get('company', ''),
                           'status': 'Complete' if i in _PB['dicht'] else 'In Progress', 'done': i in _PB['dicht'], 'created': '2026-11-28'} for i, q in _PB['links'].items() if q == pid]}


def _pb_afronden(c, b):
    pid = int(b['id'])
    klaar = [i for i, q in _PB['links'].items() if q == pid and i not in _PB['dicht']] if b.get('incidents') else []
    _PB['dicht'].update(klaar + [pid])
    return {'closed': [f'T20261128.{i:04d}' for i in klaar]}


API['sd.merge.kandidaten'] = _pb_kandidaten
API['sd.merge'] = _pb_merge
API['sd.problem.lijst'] = lambda c, b: {'problems': _pb_lijst()}
API['sd.problem.nieuw'] = _pb_nieuw
API['sd.problem.koppel'] = _pb_koppel
API['sd.problem.los'] = lambda c, b: ([_PB['links'].pop(int(i), None) for i in b.get('ids') or []], {'unlinked': b.get('ids') or []})[1]
API['sd.problem.incidenten'] = _pb_incidenten
API['sd.problem.afronden'] = _pb_afronden


# ---------- v2.89: voorwaardelijke toegang (extra voorbeeld zoals bij klanten), Universal Print ----------
_CA_POL.append(dict(_hca._naar_graph({'name': 'Block Legacy Authentication', 'state': 'enabled', 'users': {'include': 'all', 'excludeUsers': ['u0'], 'excludeServiceProvider': True},
                                      'apps': {'include': 'all'}, 'clientAppTypes': ['exchangeActiveSync', 'other'], 'grant': {'block': True}}), id='pol-3', modifiedDateTime='2025-10-01T13:29:00Z'))
_CA_POL.append(dict(_hca._naar_graph({'name': 'Compliant apparaat voor beheerders op Windows en macOS', 'state': 'disabled', 'users': {'include': 'select', 'includeRoles': ['62e90394-69f5-4237-9190-012177145e10']},
                                      'apps': {'include': 'admin'}, 'platforms': {'include': ['windows', 'macOS'], 'exclude': []}, 'signInRisk': ['medium', 'high'],
                                      'grant': {'controls': ['mfa', 'compliantDevice'], 'operator': 'AND'}, 'session': {'frequency': 8, 'frequencyType': 'hours'}}), id='pol-4'))

_UP = {
    'printers': [
        {'id': 'pr1', 'name': 'HP LaserJet Receptie', 'manufacturer': 'HP', 'model': 'LaserJet Pro M404', 'state': 'idle', 'stateNl': 'Klaar', 'details': [], 'description': '',
         'location': 'Hoofdgebouw, verdieping 0, Receptie', 'locationRaw': {'building': 'Hoofdgebouw', 'floor': '0', 'roomName': 'Receptie'}, 'registered': '2026-03-02T09:00:00Z', 'shared': True, 'physical': True},
        {'id': 'pr2', 'name': 'Canon Kantoor 1e', 'manufacturer': 'Canon', 'model': 'imageRUNNER C3226', 'state': 'stopped', 'stateNl': 'Gestopt', 'details': ['mediaEmpty', 'tonerLow'],
         'description': 'Papier op', 'location': 'Hoofdgebouw, verdieping 1', 'locationRaw': {'building': 'Hoofdgebouw', 'floor': '1'}, 'registered': '2026-05-12T09:00:00Z', 'shared': False, 'physical': True},
        {'id': 'pr3', 'name': 'Magazijn Zebra', 'manufacturer': 'Zebra', 'model': 'ZD420', 'state': 'processing', 'stateNl': 'Bezig met afdrukken', 'details': [], 'description': '',
         'location': '', 'locationRaw': {}, 'registered': '2026-09-20T09:00:00Z', 'shared': True, 'physical': True}],
    'shares': [{'id': 'sh1', 'name': 'Receptie', 'printerId': 'pr1', 'printer': 'HP LaserJet Receptie', 'allowAll': True, 'created': '2026-03-02T10:00:00Z'},
               {'id': 'sh3', 'name': 'Magazijn labels', 'printerId': 'pr3', 'printer': 'Magazijn Zebra', 'allowAll': False, 'created': '2026-09-20T10:00:00Z'}],
    'connectors': [{'id': 'cn1', 'name': 'SRV-PRINT01', 'version': '1.92.8962.37287', 'host': 'srv-print01.klant.local', 'os': 'Windows Server 2022', 'registered': '2026-03-01T09:00:00Z'}],
    'toegang': {'sh3': {'users': [{'id': 'u2', 'name': 'Medewerker Magazijn', 'upn': 'piet@voorbeeld.nl'}], 'groups': [{'id': 'grp1', 'name': 'Magazijn'}]}},
    'conv': True,
}


def _up_overzicht(c, b):
    time.sleep(0.3)
    per = {}
    for s in _UP['shares']:
        per.setdefault(s['printerId'], []).append({'id': s['id'], 'name': s['name'], 'allowAll': s['allowAll']})
    printers = [dict(p, shares=per.get(p['id'], []), shared=bool(per.get(p['id']))) for p in _UP['printers']]
    return {'printers': printers, 'shares': _UP['shares'], 'connectors': _UP['connectors'], 'license': True, 'settings': {'conversion': _UP['conv']}, 'portal': 'https://portal.azure.com/'}


def _up_share_save(c, b):
    if b.get('id'):
        s = next(x for x in _UP['shares'] if x['id'] == b['id'])
        s.update(name=b['name'], allowAll=bool(b.get('allowAll')))
    else:
        p = next(x for x in _UP['printers'] if x['id'] == b['printerId'])
        _UP['shares'].append({'id': f"sh{len(_UP['shares']) + 10}", 'name': b['name'], 'printerId': p['id'], 'printer': p['name'], 'allowAll': bool(b.get('allowAll')), 'created': ''})
    c.L(f"Printershare '{b['name']}' opgeslagen (testmodus).")
    return {}


def _up_toegang_add(c, b):
    t = _UP['toegang'].setdefault(b['id'], {'users': [], 'groups': []})
    for u in b.get('users') or []:
        t['users'].append({'id': u, 'name': f'Gebruiker {u}', 'upn': ''})
    for g in b.get('groups') or []:
        t['groups'].append({'id': g, 'name': f'Groep {g}'})
    return {'n': len(b.get('users') or []) + len(b.get('groups') or [])}


def _up_toegang_weg(c, b):
    t = _UP['toegang'].get(b['id']) or {'users': [], 'groups': []}
    t['users'] = [x for x in t['users'] if x['id'] != b.get('userId')]
    t['groups'] = [x for x in t['groups'] if x['id'] != b.get('groupId')]
    return {}


API['print.overzicht'] = _up_overzicht
API['print.jobs'] = lambda c, b: {'jobs': [] if b.get('printerId') == 'pr1' else [
    {'id': 'j1', 'created': '2026-12-02T09:12:00Z', 'state': 'stopped', 'stateNl': 'Gestopt', 'description': 'Papier op', 'by': 'Anna de Vries', 'name': 'Offerte Bos.pdf'},
    {'id': 'j2', 'created': '2026-12-02T08:40:00Z', 'state': 'completed', 'stateNl': 'Klaar', 'description': '', 'by': 'Medewerker Magazijn', 'name': 'Pakbon 4411'}]}
API['print.job.cancel'] = ok('Afdruktaak geannuleerd (testmodus).')
API['print.printer.save'] = lambda c, b: ([p.update(name=b.get('name') or p['name']) for p in _UP['printers'] if p['id'] == b['id']], c.L('Printer bijgewerkt (testmodus).'), {})[2]
API['print.printer.delete'] = lambda c, b: (_UP['printers'].__setitem__(slice(None), [p for p in _UP['printers'] if p['id'] != b['id']]), {})[1]
API['print.share.save'] = _up_share_save
API['print.share.delete'] = lambda c, b: (_UP['shares'].__setitem__(slice(None), [s for s in _UP['shares'] if s['id'] != b['id']]), {})[1]
API['print.share.access'] = lambda c, b: _UP['toegang'].get(b['id']) or {'users': [], 'groups': []}
API['print.share.access.add'] = _up_toegang_add
API['print.share.access.remove'] = _up_toegang_weg
API['print.connector.delete'] = ok('Connector verwijderd (testmodus).')
API['print.settings.save'] = lambda c, b: (_UP.__setitem__('conv', bool(b.get('conversion'))), {})[1]


# ---------- v2.89: app-registraties en Enterprise-apps ----------
_APPS = {
    'registrations': [
        {'id': 'ar1', 'appId': '1b2c3d4e-0000-4000-8000-000000000001', 'name': 'Boekhouding koppeling', 'created': '2025-03-01T10:00:00Z', 'audience': 'AzureADMyOrg', 'audienceNl': 'Alleen deze organisatie',
         'secrets': 1, 'certs': 0, 'nextDays': 12, 'permissions': 3, 'spId': 'sp1', 'redirects': 1, 'lastSignIn': '2026-12-01T08:00:00Z', 'notes': 'Exact Online sync'},
        {'id': 'ar2', 'appId': '1b2c3d4e-0000-4000-8000-000000000002', 'name': 'Scanner naar SharePoint', 'created': '2024-01-15T10:00:00Z', 'audience': 'AzureADMyOrg', 'audienceNl': 'Alleen deze organisatie',
         'secrets': 2, 'certs': 0, 'nextDays': -40, 'permissions': 2, 'spId': 'sp2', 'redirects': 0, 'lastSignIn': '2026-06-01T08:00:00Z', 'notes': ''},
        {'id': 'ar3', 'appId': '1b2c3d4e-0000-4000-8000-000000000003', 'name': 'Klantportaal', 'created': '2026-10-01T10:00:00Z', 'audience': 'AzureADMultipleOrgs', 'audienceNl': 'Elke organisatie (multi-tenant)',
         'secrets': 0, 'certs': 1, 'nextDays': 300, 'permissions': 1, 'spId': '', 'redirects': 2, 'lastSignIn': '', 'notes': ''}],
    'enterprise': [
        {'id': 'sp1', 'appId': '1b2c3d4e-0000-4000-8000-000000000001', 'name': 'Boekhouding koppeling', 'enabled': True, 'assignmentRequired': False, 'visible': False, 'enterprise': True, 'kind': 'eigen',
         'publisher': '', 'verified': False, 'sso': '', 'homepage': '', 'logo': '', 'lastSignIn': '2026-12-01T08:00:00Z', 'delegated': [], 'delegatedAll': False, 'delegatedUsers': 0,
         'application': ['Files.ReadWrite.All (Microsoft Graph)', 'User.Read.All (Microsoft Graph)'], 'risk': ['Files.ReadWrite.All']},
        {'id': 'sp5', 'appId': '1b2c3d4e-0000-4000-8000-000000000005', 'name': 'Zoom', 'enabled': True, 'assignmentRequired': True, 'visible': True, 'enterprise': True, 'kind': 'extern',
         'publisher': 'Zoom Video Communications', 'verified': True, 'sso': 'SAML', 'homepage': 'https://zoom.us', 'logo': '', 'lastSignIn': '2026-11-30T08:00:00Z', 'delegated': ['openid', 'profile', 'User.Read'],
         'delegatedAll': True, 'delegatedUsers': 0, 'application': [], 'risk': []},
        {'id': 'sp6', 'appId': '1b2c3d4e-0000-4000-8000-000000000006', 'name': 'Mail Signature Tool', 'enabled': True, 'assignmentRequired': False, 'visible': True, 'enterprise': True, 'kind': 'extern',
         'publisher': 'Onbekende uitgever', 'verified': False, 'sso': '', 'homepage': '', 'logo': '', 'lastSignIn': '2025-02-01T08:00:00Z', 'delegated': ['Mail.ReadWrite', 'User.Read'],
         'delegatedAll': False, 'delegatedUsers': 3, 'application': ['Mail.ReadWrite (Office 365 Exchange Online)'], 'risk': ['Mail.ReadWrite']},
        {'id': 'sp7', 'appId': '00000003-0000-0ff1-ce00-000000000000', 'name': 'Office 365 SharePoint Online', 'enabled': True, 'assignmentRequired': False, 'visible': True, 'enterprise': False,
         'kind': 'microsoft', 'publisher': 'Microsoft Services', 'verified': True, 'sso': '', 'homepage': '', 'logo': '', 'lastSignIn': '', 'delegated': [], 'delegatedAll': False, 'delegatedUsers': 0, 'application': [], 'risk': []}],
    'tenantId': 't-1111', 'activity': True, 'portal': 'https://entra.microsoft.com/',
}
API['apps.list'] = lambda c, b: (time.sleep(0.3), _APPS)[1]
API['apps.reg.detail'] = lambda c, b: {
    'id': b['id'], 'appId': '1b2c3d4e-0000-4000-8000-000000000001', 'name': next((a['name'] for a in _APPS['registrations'] if a['id'] == b['id']), 'App'), 'created': '2025-03-01T10:00:00Z',
    'notes': 'Exact Online sync', 'audience': 'AzureADMyOrg', 'tenantId': 't-1111', 'spId': 'sp1', 'web': ['https://boekhouding.voorbeeld.nl/auth'], 'spa': [], 'public': [], 'logoutUrl': '', 'homepage': '',
    'idToken': False, 'accessToken': False, 'publicFlows': False, 'identifierUris': [],
    'secrets': [{'keyId': 'k1', 'name': 'Exact koppeling', 'start': '2025-12-01T00:00:00Z', 'end': '2026-12-14T00:00:00Z', 'days': 12, 'hint': 'Ab~', 'type': 'secret', 'thumb': ''}], 'certs': [],
    'permissions': [{'resourceAppId': '00000003-0000-0000-c000-000000000000', 'resource': 'Microsoft Graph', 'id': 'p1', 'type': 'Toepassing', 'raw': 'Role', 'value': 'Files.ReadWrite.All',
                     'name': 'Read and write files in all site collections', 'desc': '', 'admin': True, 'consented': True, 'risk': True},
                    {'resourceAppId': '00000003-0000-0000-c000-000000000000', 'resource': 'Microsoft Graph', 'id': 'p2', 'type': 'Gedelegeerd', 'raw': 'Scope', 'value': 'User.Read',
                     'name': 'Sign in and read user profile', 'desc': '', 'admin': False, 'consented': True, 'risk': False},
                    {'resourceAppId': '00000003-0000-0000-c000-000000000000', 'resource': 'Microsoft Graph', 'id': 'p3', 'type': 'Toepassing', 'raw': 'Role', 'value': 'User.Read.All',
                     'name': 'Read all users full profiles', 'desc': '', 'admin': True, 'consented': False, 'risk': False}],
    'appRoles': [{'id': 'r1', 'name': 'Lezer', 'value': 'Lezer', 'desc': 'Mag lezen', 'enabled': True, 'members': ['User']}],
    'owners': [{'id': 'u1', 'name': 'Jan de Vries', 'upn': 'jan@voorbeeld.nl'}],
    'consentUrl': 'https://login.microsoftonline.com/t-1111/adminconsent?client_id=1b2c3d4e-0000-4000-8000-000000000001', 'portal': 'https://entra.microsoft.com/'}
API['apps.sp.detail'] = lambda c, b: {
    'id': b['id'], 'appId': '1b2c3d4e-0000-4000-8000-000000000006', 'name': next((a['name'] for a in _APPS['enterprise'] if a['id'] == b['id']), 'App'), 'enabled': True, 'assignmentRequired': False,
    'visible': True, 'notes': '', 'homepage': '', 'loginUrl': '', 'logo': '', 'own': b['id'] == 'sp1', 'publisher': 'Onbekende uitgever', 'sso': '', 'type': 'Application',
    'appRoles': [{'id': '00000000-0000-0000-0000-000000000000', 'name': 'Standaardtoegang'}],
    'assignments': [{'id': 'as1', 'principalId': 'grp1', 'name': 'Marketing', 'type': 'Groep', 'role': 'Standaardtoegang', 'created': '2025-02-01T08:00:00Z'}],
    'delegated': [{'grantId': 'g1', 'scope': 'Mail.ReadWrite', 'name': 'Read and write access to user mail', 'resource': 'Microsoft Graph', 'risk': True, 'who': 'Medewerker Magazijn'},
                  {'grantId': 'g1', 'scope': 'User.Read', 'name': 'Sign in and read user profile', 'resource': 'Microsoft Graph', 'risk': False, 'who': 'Medewerker Magazijn'}],
    'application': [{'id': 'ra1', 'value': 'Mail.ReadWrite', 'name': 'Read and write mail in all mailboxes', 'desc': '', 'resource': 'Office 365 Exchange Online', 'risk': True, 'created': ''}],
    'owners': [], 'consentUrl': 'https://login.microsoftonline.com/', 'portal': 'https://entra.microsoft.com/'}
API['apps.apis'] = lambda c, b: {'apis': [{'appId': '00000003-0000-0000-c000-000000000000', 'name': 'Microsoft Graph',
    'scopes': [{'id': 's1', 'value': 'Mail.Send', 'name': 'Send mail as a user', 'desc': '', 'admin': False}, {'id': 's2', 'value': 'User.Read', 'name': 'Sign in and read user profile', 'desc': '', 'admin': False}],
    'roles': [{'id': 'r9', 'value': 'Mail.Send', 'name': 'Send mail as any user', 'desc': ''}, {'id': 'r8', 'value': 'User.Read.All', 'name': 'Read all users', 'desc': ''}]},
    {'appId': '00000002-0000-0ff1-ce00-000000000000', 'name': 'Office 365 Exchange Online', 'scopes': [], 'roles': [{'id': 'r7', 'value': 'full_access_as_app', 'name': 'Use Exchange Web Services with full access to all mailboxes', 'desc': ''}]}]}
API['apps.deleted'] = lambda c, b: {'apps': [{'id': 'del1', 'appId': '9', 'name': 'Oude testapp', 'deleted': '2026-11-20T10:00:00Z'}]}
API['apps.gallery'] = lambda c, b: {'apps': [{'id': 'tpl1', 'name': 'Zoom', 'publisher': 'Zoom', 'categories': [], 'sso': ['SAML'], 'logo': '', 'homepage': ''},
                                             {'id': 'tpl2', 'name': 'Zoho One', 'publisher': 'Zoho', 'categories': [], 'sso': ['SAML'], 'logo': '', 'homepage': ''}] if len(b.get('q') or '') > 1 else []}
API['apps.reg.secret.add'] = lambda c, b: {'secret': 'Ab~TESTGEHEIM-alleen-in-testmodus', 'keyId': 'k9', 'end': '2027-06-01T00:00:00Z'}
API['apps.consent.grant'] = lambda c, b: {'granted': ['User.Read (Microsoft Graph)'], 'failed': ['User.Read.All (Microsoft Graph, toepassing): alleen een globale beheerder mag dit geven'],
                                          'consentUrl': 'https://login.microsoftonline.com/t-1111/adminconsent?client_id=x'}
API['apps.reg.create'] = lambda c, b: {'id': 'ar1', 'appId': 'x', 'spId': ''}
API['apps.sp.bulk'] = lambda c, b: {'ok': len(b.get('ids') or []), 'failed': []}
API['apps.reg.bulk'] = lambda c, b: {'ok': len(b.get('ids') or []), 'failed': []}
API['apps.sp.assign'] = lambda c, b: {'n': 1, 'failed': []}
API['apps.gallery.add'] = lambda c, b: {'spId': 'sp5', 'appId': ''}
API['apps.sp.add'] = lambda c, b: {'spId': 'sp5'}
API['apps.deleted.action'] = lambda c, b: {'n': len(b.get('ids') or [])}
for _k in ('apps.reg.save', 'apps.reg.secret.remove', 'apps.reg.cert.add', 'apps.reg.cert.remove', 'apps.reg.owner', 'apps.reg.role', 'apps.reg.perm', 'apps.consent.revoke', 'apps.sp.save', 'apps.sp.unassign'):
    API[_k] = ok(f'{_k} uitgevoerd (testmodus).')


# ---------- v2.89: configuratieprofielen bewerken (echte omzetting uit h_profielbewerken met nagebootste Graph) ----------
from . import h_profielbewerken as _PE  # noqa: E402

_IN_PROF.append({'id': 'p4', 'kind': 'gp', 'type': 'Beheersjabloon (ADMX)', 'template': 'Beheersjabloon', 'odata': '', 'name': 'Windows - Edge en OneDrive (ADMX)', 'desc': '',
                 'platform': 'Windows', 'modified': '2026-07-01T09:00:00Z', 'assignments': []})
_PE_SC = [
    {'settingInstance': {'@odata.type': '#microsoft.graph.deviceManagementConfigurationChoiceSettingInstance', 'settingDefinitionId': 'cam',
                         'choiceSettingValue': {'value': 'cam_1', 'children': []}},
     'settingDefinitions': [{'id': 'cam', 'displayName': 'Allow Camera', 'description': 'Allows or disallows the camera on the device.',
                             'options': [{'itemId': 'cam_0', 'displayName': 'Not allowed'}, {'itemId': 'cam_1', 'displayName': 'Allowed'}]}]},
    {'settingInstance': {'@odata.type': '#microsoft.graph.deviceManagementConfigurationChoiceSettingInstance', 'settingDefinitionId': 'kfm',
                         'choiceSettingValue': {'value': 'kfm_1', 'children': [{'@odata.type': '#microsoft.graph.deviceManagementConfigurationSimpleSettingInstance', 'settingDefinitionId': 'kfm_tenant',
                                                                                 'simpleSettingValue': {'@odata.type': '#microsoft.graph.deviceManagementConfigurationStringSettingValue', 'value': '1111-2222'}}]}},
     'settingDefinitions': [{'id': 'kfm', 'displayName': 'Silently move Windows known folders to OneDrive', 'options': [{'itemId': 'kfm_0', 'displayName': 'Disabled'}, {'itemId': 'kfm_1', 'displayName': 'Enabled'}]},
                            {'id': 'kfm_tenant', 'displayName': 'Tenant ID'}]},
    {'settingInstance': {'@odata.type': '#microsoft.graph.deviceManagementConfigurationSimpleSettingInstance', 'settingDefinitionId': 'inact',
                         'simpleSettingValue': {'@odata.type': '#microsoft.graph.deviceManagementConfigurationIntegerSettingValue', 'value': 15}},
     'settingDefinitions': [{'id': 'inact', 'displayName': 'Max Inactivity Time Device Lock', 'description': 'Minutes of inactivity before the screen locks.'}]},
]


class _PEG:
    def get(self, p):
        if 'deviceConfigurations' in p or 'deviceCompliancePolicies' in p:
            return {'@odata.type': '#microsoft.graph.windows10GeneralConfiguration', 'id': 'p1', 'displayName': 'Windows - Basisbeveiliging', 'description': 'Standaard voor alle laptops',
                    'cameraBlocked': False, 'passwordRequired': True, 'passwordMinimumLength': 8, 'passwordExpirationDays': None, 'screenCaptureBlocked': False,
                    'edgeHomepageUrls': ['https://intranet.voorbeeld.nl'], 'defenderScanType': 'quick', 'defenderScheduledScanTime': '02:00:00', 'omaSettings': []}
        if 'groupPolicyConfigurations' in p:
            return {'displayName': 'Windows - Edge en OneDrive (ADMX)', 'description': ''}
        return {'name': 'Windows - OneDrive Known Folder Move', 'description': '', 'platforms': 'windows10', 'technologies': 'mdm', 'roleScopeTagIds': ['0']}

    def all(self, p):
        if 'definitionValues' in p:
            return [{'id': 'dv1', 'enabled': True, 'definition': {'displayName': 'Configure the new tab page URL', 'classType': 'machine', 'categoryPath': '\\Microsoft Edge\\Startup'},
                     'presentationValues': [{'value': 'https://intranet.voorbeeld.nl', 'presentation': {'label': 'New tab page URL:'}}]},
                    {'id': 'dv2', 'enabled': False, 'definition': {'displayName': 'Prevent users from syncing personal OneDrive accounts', 'classType': 'machine', 'categoryPath': '\\OneDrive'}, 'presentationValues': []}]
        if 'groupPolicyDefinitions' in p:
            return [{'id': 'gpd1', 'displayName': 'Turn off Windows Copilot', 'categoryPath': '\\Windows Components\\Windows Copilot', 'classType': 'user'}]
        if 'configurationSettings' in p:
            return [{'@odata.type': '#microsoft.graph.deviceManagementConfigurationChoiceSettingDefinition', 'id': 'bt', 'displayName': 'Allow Bluetooth', 'description': 'Bluetooth aan of uit',
                     'options': [{'itemId': 'bt_0', 'displayName': 'Disallow'}, {'itemId': 'bt_2', 'displayName': 'Allow'}], 'defaultOptionId': 'bt_2'},
                    {'@odata.type': '#microsoft.graph.deviceManagementConfigurationSimpleSettingDefinition', 'id': 'scrsvr', 'displayName': 'Screen saver timeout',
                     'valueDefinition': {'@odata.type': '#microsoft.graph.deviceManagementConfigurationIntegerSettingValueDefinition'}, 'defaultValue': {'value': 900}}]
        return [dict(x) for x in _PE_SC]

    def patch(self, p, body):
        return {}

    def post(self, p, body):
        return {}

    def req(self, m, p, body):
        return {}


def _pe_ctx(c):
    return SimpleNamespace(g=_PEG(), L=c.L, t=SimpleNamespace(id='t', rechten_nu=lambda: ''), staat=SimpleNamespace(auth=SimpleNamespace(home_tenant='t', vergeet=lambda x: None)))


API['in.profile.detail'] = lambda c, b: _PE.in_profile_detail(_pe_ctx(c), b)
API['in.profile.save'] = lambda c, b: (time.sleep(0.5), _PE.in_profile_save(_pe_ctx(c), b))[1]
API['in.setting.search'] = lambda c, b: _PE.in_setting_search(_pe_ctx(c), b)
API['in.setting.instance'] = lambda c, b: _PE.in_setting_instance(_pe_ctx(c), b)


# ---------- v2.89: cross-tenant migratie en Google Drive (nagebootst) ----------
from . import h_crosstenant as _CT  # noqa: E402
_CTS = {'app': False, 'doelToestemming': False, 'bronToestemming': False, 'bronRelatie': False, 'doelRelatie': False, 'eindpunt': False}


def _ct_status(c, b):
    s = b.get('source') or {}
    gdap = bool(s.get('id'))
    st = dict(_CTS)
    if not gdap:
        st['bronToestemming'] = st['bronRelatie'] = None
    return {'source': {'id': s.get('id') or 'bron-1', 'name': s.get('name') or s.get('domain'), 'access': gdap, 'domain': (s.get('domain') or 'bron').split('.')[0] + '.onmicrosoft.com'},
            'target': {'id': 't-1111', 'name': 'Justdata BV', 'domain': 'justdatabv.onmicrosoft.com', 'delivery': 'justdatabv.mail.onmicrosoft.com'},
            'appId': '9f8e7d6c-0000-4000-8000-00000000c7c7' if st['app'] else '', 'steps': st, 'endpoint': 'Justdata CTM bron' if st['eindpunt'] else '', 'scopeGroup': 'Justdata migratie naar Justdata BV',
            'license': {'target': False, 'source': None}, 'errors': {}, 'consentUrl': 'https://login.microsoftonline.com/bron-1/adminconsent?client_id=9f8e7d6c',
            'script': _CT._script('9f8e7d6c-0000-4000-8000-00000000c7c7', 't-1111', 'Justdata migratie naar Justdata BV')}


def _ct_prepare(c, b):
    time.sleep(0.6)
    stap = b.get('step')
    if stap == 'app':
        _CTS.update(app=True, doelToestemming=True)
        return {'done': ['migratie-app aangemaakt', 'toestemming in de doeltenant']}
    if stap == 'bron':
        _CTS.update(bronToestemming=True, bronRelatie=True)
        return {'done': ['toestemming in de brontenant', 'groep aangemaakt', 'organisatierelatie in de bron aangemaakt']}
    _CTS.update(doelRelatie=True, eindpunt=True)
    return {'done': ['organisatierelatie in het doel aangemaakt', "migratie-eindpunt 'Justdata CTM bron' aangemaakt"]}


API['ct.status'] = _ct_status
API['ct.prepare'] = _ct_prepare
API['ct.mailboxes'] = lambda c, b: {'mailboxes': [
    {'name': 'Anna de Vries', 'alias': 'anna', 'mail': 'anna@oudbedrijf.nl', 'upn': 'anna@oudbedrijf.nl', 'guid': '11111111-1111-4111-8111-111111111111', 'archive': '22222222-2222-4222-8222-222222222222', 'legacyDN': '/o=ExchangeLabs/cn=anna', 'x500': [], 'type': 'UserMailbox', 'inScope': True},
    {'name': 'Info', 'alias': 'info', 'mail': 'info@oudbedrijf.nl', 'upn': 'info@oudbedrijf.nl', 'guid': '33333333-3333-4333-8333-333333333333', 'archive': '', 'legacyDN': '/o=ExchangeLabs/cn=info', 'x500': [], 'type': 'SharedMailbox', 'inScope': False},
    {'name': 'Medewerker Magazijn', 'alias': 'piet', 'mail': 'piet@oudbedrijf.nl', 'upn': 'piet@oudbedrijf.nl', 'guid': '44444444-4444-4444-8444-444444444444', 'archive': '', 'legacyDN': '/o=ExchangeLabs/cn=piet', 'x500': [], 'type': 'UserMailbox', 'inScope': True}],
    'target': {'piet@justdata.nl': {'type': 'UserMailbox', 'guid': 'x'}}, 'domains': ['justdata.nl', 'justdatabv.onmicrosoft.com']}
API['ct.users'] = lambda c, b: {'results': [{'mail': r['mail'], 'target': r['target'], 'ok': not r['target'].startswith('piet'), 'text': 'e-mailgebruiker aangemaakt, GUID en x500-adressen gezet'
                                             if not r['target'].startswith('piet') else 'Heeft in het doel al een postvak. Haal de Exchange-licentie weg en verwijder het postvak, of kies een ander adres.'} for r in b.get('rows') or []]}
API['ct.batch'] = lambda c, b: {'name': b.get('name')}

_DRV = {'key': None, 'app': False, 'consent': False, 'job': None}
API['drive.status'] = lambda c, b: {'app': _DRV['app'], 'appId': 'abc' if _DRV['app'] else '', 'consented': ['Files.ReadWrite.All', 'Sites.ReadWrite.All', 'User.Read.All'] if _DRV['consent'] else [],
                                    'missing': [] if _DRV['consent'] else ['Files.ReadWrite.All', 'Sites.ReadWrite.All', 'User.Read.All'], 'consentUrl': 'https://login.microsoftonline.com/x/adminconsent',
                                    'key': _DRV['key'], 'job': _DRV['job']}
API['drive.key'] = lambda c, b: (_DRV.__setitem__('key', {'email': 'migratie@project.iam.gserviceaccount.com', 'clientId': '1234', 'admin': b.get('admin')}), {'ok': True})[1]
API['drive.app'] = lambda c, b: (_DRV.update(app=not b.get('remove'), consent=_DRV['app'] and not b.get('remove')), {'appId': 'abc', 'needsConsent': not _DRV['consent'], 'consentUrl': 'https://login.microsoftonline.com/x'})[1]
API['drive.sources'] = lambda c, b: {'users': [{'mail': 'anna@oudbedrijf.nl', 'name': 'Anna de Vries', 'suspended': False, 'target': 'anna.devries@justdata.nl'},
                                               {'mail': 'jan@oudbedrijf.nl', 'name': 'Jan Smit', 'suspended': False, 'target': ''}],
                                     'drives': [{'id': 'drv1', 'name': 'Projecten'}], 'message': '', 'm365': ['anna.devries@justdata.nl', 'bram.jansen@justdata.nl']}
API['drive.sites'] = lambda c, b: {'sites': [{'id': 'site1', 'name': 'Data', 'url': ''}]}
API['drive.libraries'] = lambda c, b: {'libraries': [{'id': 'lib1', 'name': 'Documenten'}]}


def _drv_start(c, b):
    items = [dict(x, state='bezig' if i == 0 else 'wacht', files=1240 if i == 0 else 0, done=830 if i == 0 else 0, skipped=12 if i == 0 else 0, failed=2 if i == 0 else 0, bytes=3_400_000_000 if i == 0 else 0)
             for i, x in enumerate(b.get('items') or [])]
    _DRV['job'] = {'state': 'bezig', 'started': '02-12 14:10', 'ended': '', 'current': items[0]['label'] if items else '', 'message': '', 'items': items,
                   'errors': [{'source': items[0]['label'], 'file': 'Formulieren/Klanttevredenheid', 'error': 'kan niet mee (form)'}] if items else [],
                   'totals': {'files': 1240, 'done': 830, 'skipped': 12, 'failed': 2, 'bytes': 3_400_000_000}}
    return {'job': _DRV['job']}


API['drive.start'] = _drv_start
API['drive.job'] = lambda c, b: {'job': _DRV['job']}
API['drive.stop'] = lambda c, b: (_DRV['job'] and _DRV['job'].update(state='gestopt'), {})[1]


# ---------- v2.90: gedeelde migratie-app, OneDrive/SharePoint tenant naar tenant, PST-import (nagebootst) ----------
_MA = {'app': False, 'consent': False}
_ALLE_R = ['Files.ReadWrite.All', 'Sites.ReadWrite.All', 'User.Read.All', 'Mail.ReadWrite', 'Calendars.ReadWrite', 'Contacts.ReadWrite']


def _ma_status():
    return {'app': _MA['app'], 'appId': 'mig-app' if _MA['app'] else '', 'consented': _ALLE_R if _MA['consent'] else [], 'missing': [] if _MA['consent'] else _ALLE_R,
            'consentUrl': 'https://login.microsoftonline.com/t/adminconsent?client_id=mig-app'}


def _ma(c, b):
    if b.get('remove'):
        _MA.update(app=False, consent=False)
    elif b.get('create'):
        _MA['consent'] = _MA['app']   # tweede keer: toestemming 'gegeven'
        _MA['app'] = True
    return _ma_status()


API['mig.app'] = _ma
_FKB = {'app': False}
API['fk.status'] = lambda c, b: {'source': {'id': 'bron', 'name': (b.get('source') or {}).get('name') or 'Bron'}, 'target': {'id': 't', 'name': 'Justdata BV'}, 'doel': _ma_status(),
                                 'bron': {'app': _FKB['app'], 'appId': 'lees', 'consented': ['Files.Read.All', 'Sites.Read.All', 'User.Read.All'] if _FKB['app'] else [],
                                          'missing': [] if _FKB['app'] else ['Files.Read.All', 'Sites.Read.All', 'User.Read.All'], 'error': '', 'consentUrl': 'https://login.microsoftonline.com/bron/adminconsent'},
                                 'job': _FKJ.get('job')}
_FKJ: dict = {}
API['fk.app'] = lambda c, b: (_FKB.__setitem__('app', not b.get('remove')) if b.get('bron') else _ma(c, {'create': not b.get('remove'), 'remove': b.get('remove')}), {'appId': 'x'})[1]
API['fk.sources'] = lambda c, b: {'users': [{'id': 'bu1', 'name': 'Anna de Vries', 'upn': 'anna@oudbedrijf.nl', 'enabled': True}, {'id': 'bu2', 'name': 'Jan Smit', 'upn': 'jan@oudbedrijf.nl', 'enabled': True}],
                                  'targetUsers': [{'id': 'du1', 'name': 'Anna de Vries', 'upn': 'anna.devries@justdata.nl'}, {'id': 'du2', 'name': 'Bram Jansen', 'upn': 'bram.jansen@justdata.nl'}],
                                  'sites': [{'id': 'bs1', 'name': 'Projecten', 'url': ''}, {'id': 'bs2', 'name': 'Directie', 'url': ''}], 'targetSites': [{'id': 'ds1', 'name': 'Projecten', 'url': ''}, {'id': 'ds2', 'name': 'Data', 'url': ''}],
                                  'userMap': {'bu1': 'du1'}, 'siteMap': {'bs1': 'ds1'}}
API['fk.libraries'] = lambda c, b: {'libraries': [{'id': f"{b.get('siteId')}-docs", 'name': 'Documenten'}, {'id': f"{b.get('siteId')}-arch", 'name': 'Archief'}]}


def _fk_start(c, b):
    items = [dict(x, state='bezig' if i == 0 else 'wacht', files=420 if i == 0 else 0, done=310 if i == 0 else 0, skipped=95 if i == 0 else 0, failed=1 if i == 0 else 0, bytes=2_100_000_000 if i == 0 else 0)
             for i, x in enumerate(b.get('items') or [])]
    _FKJ['job'] = {'state': 'bezig', 'started': '02-12 14:30', 'ended': '', 'current': items[0]['label'] if items else '', 'round': 1, 'repeat': b.get('repeat') or 0, 'next': '', 'items': items,
                   'errors': [{'source': items[0]['label'], 'file': 'Projecten/oud/bestand.pst', 'error': 'Bron 403: bestand geblokkeerd'}] if items else [],
                   'totals': {'files': 420, 'done': 310, 'skipped': 95, 'failed': 1, 'bytes': 2_100_000_000}}
    return {'job': _FKJ['job']}


API['fk.start'] = _fk_start
API['fk.job'] = lambda c, b: {'job': _FKJ.get('job')}
API['fk.stop'] = lambda c, b: (_FKJ.get('job') and _FKJ['job'].update(state='gestopt'), {})[1]

_PKJ: dict = {}
_PKR = ['User.Read.All', 'Mail.Read', 'Calendars.Read', 'Contacts.Read']
API['pk.status'] = lambda c, b: {'source': {'id': 'bron', 'name': (b.get('source') or {}).get('name') or 'Bron'}, 'target': {'id': 't', 'name': 'Justdata BV'},
                                 'doel': {**_ma_status(), 'missing': []}, 'job': _PKJ.get('job'),
                                 'bron': {'app': _FKB['app'], 'appId': 'lees', 'consented': _PKR if _FKB['app'] else [], 'missing': [] if _FKB['app'] else _PKR, 'error': '',
                                          'consentUrl': 'https://login.microsoftonline.com/bron/adminconsent'}}
API['pk.sources'] = lambda c, b: {'users': [{'id': 'bu1', 'name': 'Anna de Vries', 'upn': 'anna@oudbedrijf.nl', 'enabled': True}, {'id': 'bu2', 'name': 'Jan Smit', 'upn': 'jan@oudbedrijf.nl', 'enabled': True}],
                                  'targetUsers': [{'id': 'du1', 'name': 'Anna de Vries', 'upn': 'anna.devries@justdata.nl', 'mail': 'anna.devries@justdata.nl'}, {'id': 'du2', 'name': 'Bram Jansen', 'upn': 'bram.jansen@justdata.nl', 'mail': ''}],
                                  'userMap': {'bu1': 'du1'}}
API['pk.count'] = lambda c, b: {'folders': [{'path': 'Postvak IN', 'count': 4210}, {'path': 'Postvak IN/Klanten', 'count': 312}, {'path': 'Verzonden items', 'count': 1980}, {'path': 'Archief', 'count': 640}], 'total': 7142}


def _pk_start(c, b):
    items = [dict(x, state='bezig' if i == 0 else 'wacht', folder='Postvak IN/Klanten' if i == 0 else '', total=7142 if i == 0 else 0, done=5120 if i == 0 else 0, skipped=0, failed=2 if i == 0 else 0,
                  bytes=1_300_000_000 if i == 0 else 0) for i, x in enumerate(b.get('items') or [])]
    _PKJ['job'] = {'state': 'bezig', 'started': '02-12 14:30', 'ended': '', 'current': f'{len(items)} postvak(ken)', 'round': 1, 'repeat': b.get('repeat') or 0, 'next': '', 'items': items,
                   'options': b.get('options') or {}, 'errors': [{'source': items[0]['label'], 'folder': 'Postvak IN', 'item': 'Factuur 2024', 'error': 'Bijlage groter dan 150 MB'}] if items else [],
                   'totals': {'total': 7142, 'done': 5120, 'skipped': 0, 'failed': 2, 'bytes': 1_300_000_000}}
    return {'job': _PKJ['job']}


API['pk.start'] = _pk_start
API['pk.job'] = lambda c, b: {'job': _PKJ.get('job')}
API['pk.stop'] = lambda c, b: (_PKJ.get('job') and _PKJ['job'].update(state='gestopt'), {})[1]

_PSTJ: dict = {}
_PST_MAPPEN = [
    {'path': 'Postvak IN', 'name': 'Postvak IN', 'depth': 0, 'kind': 'mail', 'count': 4210, 'target': 'inbox', 'skip': False, 'reason': '', 'parentPath': ''},
    {'path': 'Postvak IN/Klanten', 'name': 'Klanten', 'depth': 1, 'kind': 'mail', 'count': 830, 'target': '', 'skip': False, 'reason': '', 'parentPath': 'Postvak IN'},
    {'path': 'Postvak IN/Klanten/Bos', 'name': 'Bos', 'depth': 2, 'kind': 'mail', 'count': 112, 'target': '', 'skip': False, 'reason': '', 'parentPath': 'Postvak IN/Klanten'},
    {'path': 'Verzonden items', 'name': 'Verzonden items', 'depth': 0, 'kind': 'mail', 'count': 1980, 'target': 'sentitems', 'skip': False, 'reason': '', 'parentPath': ''},
    {'path': 'Verwijderde items', 'name': 'Verwijderde items', 'depth': 0, 'kind': 'mail', 'count': 310, 'target': 'deleteditems', 'skip': False, 'reason': '', 'parentPath': ''},
    {'path': 'Ongewenste e-mail', 'name': 'Ongewenste e-mail', 'depth': 0, 'kind': 'mail', 'count': 55, 'target': 'junkemail', 'skip': False, 'reason': '', 'parentPath': ''},
    {'path': 'Projecten 2023', 'name': 'Projecten 2023', 'depth': 0, 'kind': 'mail', 'count': 240, 'target': '', 'skip': False, 'reason': '', 'parentPath': ''},
    {'path': 'Agenda', 'name': 'Agenda', 'depth': 0, 'kind': 'agenda', 'count': 640, 'target': 'calendar', 'skip': False, 'reason': '', 'parentPath': ''},
    {'path': 'Contactpersonen', 'name': 'Contactpersonen', 'depth': 0, 'kind': 'contacten', 'count': 188, 'target': 'contacts', 'skip': False, 'reason': '', 'parentPath': ''},
    {'path': 'Taken', 'name': 'Taken', 'depth': 0, 'kind': 'taken', 'count': 12, 'target': '', 'skip': True, 'reason': 'wordt niet geïmporteerd: taken', 'parentPath': ''},
]
API['pst.kies'] = lambda c, b: {'files': [{'path': 'C:\\Export\\anna.devries.pst', 'name': 'anna.devries.pst', 'size': 3_400_000_000}, {'path': 'C:\\Export\\archief-2019.pst', 'name': 'archief-2019.pst', 'size': 900_000_000}]}
API['pst.scan'] = lambda c, b: (time.sleep(0.5), {'path': b['path'], 'name': b['path'].split('\\')[-1], 'size': 3_400_000_000, 'folders': _PST_MAPPEN, 'owner': 'anna@oudbedrijf.nl',
                                                   'user': 'anna.devries@justdata.nl' if 'anna' in b['path'] else '', 'total': 8565,
                                                   'users': ['anna.devries@justdata.nl', 'bram.jansen@justdata.nl']})[1]


def _pst_start(c, b):
    items = [{'path': x['path'], 'user': x['user'], 'label': f"{x['path'].split(chr(92))[-1]} -> {x['user']}", 'state': 'bezig' if i == 0 else 'wacht', 'folder': 'Postvak IN/Klanten' if i == 0 else '',
              'total': 8565, 'done': 3120 if i == 0 else 0, 'skipped': 0, 'failed': 2 if i == 0 else 0, 'bytes': 900_000_000 if i == 0 else 0, 'recurring': 14 if i == 0 else 0}
             for i, x in enumerate(b.get('items') or [])]
    _PSTJ['job'] = {'state': 'bezig', 'started': '02-12 14:40', 'ended': '', 'current': items[0]['label'] if items else '', 'items': items,
                    'errors': [{'source': items[0]['label'], 'folder': 'Postvak IN', 'item': 'Factuur 2019-114', 'error': 'Bericht maken: 400 bijlage beschadigd'}] if items else [],
                    'totals': {'total': 8565 * len(items), 'done': 3120, 'skipped': 0, 'failed': 2, 'bytes': 900_000_000}}
    return {'job': _PSTJ['job']}


API['pst.start'] = _pst_start
API['pst.job'] = lambda c, b: {'job': _PSTJ.get('job')}
API['pst.stop'] = lambda c, b: (_PSTJ.get('job') and _PSTJ['job'].update(state='gestopt'), {})[1]


# ---------------------------------------------------------------- v2.91: tijdgoedkeuring, telefonie (IPOne), wijzigingen per maand
def _tg_installeer():
    import json as _j
    from datetime import datetime as _dt, timedelta as _td
    from . import h_tijdgoedkeuring as _TG
    mensen = {30: {'id': 30, 'name': 'Beheerder Test', 'email': 'beheerder@voorbeeld.nl'}, 31: {'id': 31, 'name': 'Eerste Lijn A', 'email': 'a@voorbeeld.nl'},
              32: {'id': 32, 'name': 'Tweede Lijn B', 'email': 'b@voorbeeld.nl'}, 33: {'id': 33, 'name': 'Directeur C', 'email': 'c@voorbeeld.nl'}}
    _TG._namen = lambda at: mensen
    _TG.geboekt = lambda at, ids: set()

    def regels(at, rid, week):
        van, tot = _TG.week_grenzen(week)
        if rid == 30:
            return [e for e in _TS if van <= _dt.fromisoformat(e['start']) < tot]
        uit = []
        for d in range(5):
            s = van + _td(days=d, hours=8 + rid % 2)
            uit.append({'id': rid * 100000 + int(week[6:]) * 10 + d, 'kind': 'ticket', 'roleId': None, 'start': s.isoformat(), 'end': (s + _td(hours=7)).isoformat(), 'hours': 7.0,
                        'notes': 'Tickets afgehandeld in de servicedesk', 'locked': False, 'refId': 101, 'title': 'Wachtwoord vergeten, kan niet inloggen',
                        'ref': 'T20261128.0101', 'company': 'Bakkerij De Korenaar', 'url': ''})
        return uit
    _TG._week_regels = lambda at, rid, week, rol=None: regels(at, rid, week)

    def ruw(at, rids, van, streng=False):   # alle tijdregels per week (zoals de echte TimeEntries-opvraging)
        uit, d = [], van.astimezone()
        while d < _dt.now().astimezone() + _td(days=7):
            for rid in rids:
                for e in regels(at, rid, _TG.week_van(d)):
                    if _dt.fromisoformat(e['start']) <= _dt.now().astimezone():
                        uit.append({'id': e['id'], 'resourceID': rid, 'roleID': None, 'startDateTime': e['start'], 'hoursWorked': e['hours'],
                                    'isNonBillable': rid != 32})
            d += _td(days=7)
        return uit
    _TG._ruw = ruw
    _HBK.GEDEELD.schrijf_raw('tijd-goedkeurders', _j.dumps({'default': 30, 'rules': {'30': 33}, 'free': [33], 'since': _TG.week_van(_dt.now() - _td(weeks=2))}))
    vorige = _TG.week_van(_dt.now() - _td(weeks=1))
    twee = _TG.week_van(_dt.now() - _td(weeks=2))
    _ids = lambda rid, wk: [rid * 100000 + int(wk[6:]) * 10 + d for d in range(5)]  # noqa: E731
    _HBK.GEDEELD.schrijf_raw('tijd-goedkeuring', _j.dumps({'weeks': {
        f'31@{vorige}': {'status': 'ingediend', 'name': 'Eerste Lijn A', 'submittedAt': (_dt.now() - _td(days=2)).strftime('%Y-%m-%d %H:%M'), 'hours': 35.0, 'ids': _ids(31, vorige)},
        f'31@{twee}': {'status': 'goedgekeurd', 'name': 'Eerste Lijn A', 'approvedBy': 'Beheerder Test', 'approvedAt': (_dt.now() - _td(days=6)).strftime('%Y-%m-%d %H:%M'),
                       'hours': 35.0, 'ids': _ids(31, twee)[:4]},
        f'32@{twee}': {'status': 'afgekeurd', 'name': 'Tweede Lijn B', 'reason': 'Vrijdag mist een omschrijving', 'rejectedBy': 'Beheerder Test',
                       'rejectedAt': (_dt.now() - _td(days=5)).strftime('%Y-%m-%d %H:%M')}}}))
    # telefonie: een paar telefonieaanvragen en wijzigingen voor het maandoverzicht
    nu = _dt.now()
    _HBK.GEDEELD.schrijf_raw('ipone-klanten', _j.dumps({'customers': {'Bakkerij De Korenaar': {'BUNDLE_3078': 4, 'BUNDLE_3837': 3}, 'Installatiebedrijf Bos': {'BUNDLE_3894': 12, 'BUNDLE_3897': 3}}, 'at': _dt.now().strftime('%d-%m-%Y')}))
    _HBK.GEDEELD.schrijf_raw('licentie-aanvragen', _j.dumps([
        {'id': 'tel0000001', 'at': nu.strftime('%Y-%m-%d %H:%M'), 'by': 'Eerste Lijn A', 'byMail': 'a@voorbeeld.nl', 'byId': 31, 'companyId': 501, 'company': 'Bakkerij De Korenaar',
         'product': 'Vaste telefonie GO! Contact gebruiker uitgebreid - PAYGO', 'qty': 1, 'note': 'Nieuwe medewerker per maandag', 'ticketId': 101, 'ticketNumber': 'T20261128.0101',
         'status': 'open', 'soort': 'telefonie', 'iponeKey': 'BUNDLE_3078', 'forWho': 'Jan de Vries, toestel 214'},
        {'id': 'tel0000002', 'at': nu.strftime('%Y-%m-%d %H:%M'), 'by': 'Eerste Lijn A', 'byMail': 'a@voorbeeld.nl', 'byId': 31, 'companyId': 501, 'company': 'Bakkerij De Korenaar',
         'product': 'Mobiel all-in 1 GB 2024 (VZKPN)*', 'qty': 1, 'note': '', 'ticketId': 106, 'ticketNumber': 'T20261128.0106', 'status': 'afgerond', 'soort': 'telefonie',
         'iponeKey': 'BUNDLE_3837', 'forWho': '06-12345678', 'doneBy': 'Beheerder Test', 'doneAt': nu.strftime('%Y-%m-%d %H:%M'), 'doneTs': nu.timestamp(),
         'result': "Contract 'Full Service - Bakkerij De Korenaar' (vanaf vandaag): +1 IPOne - Mobiel all-in 1 GB 2024 (VZKPN)* (toegevoegd aan het contract, prijs 0)."},
        {'id': 'lic0000003', 'at': nu.strftime('%Y-%m-%d %H:%M'), 'by': 'Eerste Lijn A', 'byMail': 'a@voorbeeld.nl', 'byId': 31, 'companyId': 502, 'company': 'Installatiebedrijf Bos',
         'product': 'Microsoft 365 Business Premium', 'qty': -1, 'note': 'Uit dienst', 'ticketId': 103, 'ticketNumber': 'T20261128.0103', 'status': 'afgerond',
         'doneBy': 'Beheerder Test', 'doneAt': nu.strftime('%Y-%m-%d %H:%M'), 'doneTs': nu.timestamp(), 'result': 'Contract aangepast: -1.'}]))


API['lic.opties'] = (lambda f: lambda c, b: (lambda r: {**r, 'ipone': ({'key': 'BUNDLE_3078', 'name': 'Vaste telefonie GO! Contact gebruiker uitgebreid - PAYGO', 'cost': 6.75, 'price': 10.0,
                                                                         'serviceId': None, 'onContract': []} if str(b.get('requestId') or '').startswith('tel') else r.get('ipone'))})(f(c, b)))(API['lic.opties'])
_tg_installeer()


_FS_KLAAR: dict = {}


def _fs_nieuw(c, b):   # testmodus: klanten met een Recurring Service-contract
    rijen = [{'id': 501, 'name': 'Bakkerij De Korenaar', 'contracts': [{'id': 9001, 'name': 'Onderhoud Bakkerij De Korenaar', 'default': True}]},
             {'id': 502, 'name': 'Installatiebedrijf Bos', 'contracts': [{'id': 9002, 'name': 'Full Service - Installatiebedrijf Bos', 'default': True}]},
             ]   # Stichting Zorgpunt heeft alleen een niet-standaard Recurring Service-contract: valt erbuiten
    for r in rijen:
        r.update(done=r['id'] in _FS_KLAAR, newContract=_FS_KLAAR.get(r['id'], ''))
    if not b.get('apply'):
        return {'customers': rijen}
    klaar = []
    for r in rijen:
        if r['id'] in {int(i) for i in b.get('companyIds') or []} and not r['done']:
            naam = f"Full Service - {r['name']}" + (' (vanaf vandaag)' if any(k['name'] == f"Full Service - {r['name']}" for k in r['contracts']) else '')
            _FS_KLAAR[r['id']] = naam
            klaar.append({'id': r['id'], 'name': r['name'], 'contractId': 9100 + r['id'], 'contract': naam})
    c.L(f'(testmodus) Nieuw Full Service-contract voor {len(klaar)} klant(en).')
    return {'created': klaar, 'errors': []}


API['bd.fullservice.nieuw'] = _fs_nieuw


# ---------------------------------------------------------------- v2.92: licentievergelijking Pax8 / Microsoft / Autotask (testgegevens)
from . import h_licentievergelijk as _HLV  # noqa: E402
from . import h_pax8 as _HP8  # noqa: E402


def _lv_ophalen():
    _HP8._koppeling = lambda vers=False: {'services': {'7001': {'productId': 'bp', 'productName': 'Microsoft 365 Business Premium', 'term': 'year'},
                                                       '7002': {'productId': 'bp', 'productName': 'Microsoft 365 Business Premium', 'term': 'month'},
                                                       '7003': {'productId': 'bb', 'productName': 'Microsoft 365 Business Basic', 'term': 'year'}},
                                          'companies': {}, 'settings': {}}
    return {'pax8': True, 'p8Companies': [{'id': 'p8-1', 'name': 'Bakkerij De Korenaar', 'externalId': '101'}, {'id': 'p8-2', 'name': 'Incassobureau Noord', 'externalId': ''},
                                          {'id': 'p8-3', 'name': 'Onbekende Klant BV', 'externalId': ''}],
            'p8Subs': [{'companyId': 'p8-1', 'productId': 'bp', 'product': 'Microsoft 365 Business Premium', 'qty': 8, 'term': 'year'},
                       {'companyId': 'p8-1', 'productId': 'bp', 'product': 'Microsoft 365 Business Premium', 'qty': 1, 'term': 'month'},
                       {'companyId': 'p8-1', 'productId': 'bb', 'product': 'Microsoft 365 Business Basic', 'qty': 2, 'term': 'year'},
                       {'companyId': 'p8-2', 'productId': 'bp', 'product': 'Microsoft 365 Business Premium (NCE COM ANN)', 'qty': 12, 'term': 'year'},
                       {'companyId': 'p8-2', 'productId': 'ex1', 'product': 'Exchange Online (Plan 1) [New Commerce Experience]', 'qty': 2, 'term': 'month'},
                       {'companyId': 'p8-2', 'productId': 'bb', 'product': 'Microsoft 365 Business Basic', 'qty': 3, 'term': 'year'},
                       {'companyId': 'p8-3', 'productId': 'bb', 'product': 'Microsoft 365 Business Basic', 'qty': 1, 'term': 'year'}],
            'services': {7001: {'productId': 'bp', 'productName': 'Microsoft 365 Business Premium', 'term': 'year'},
                         7002: {'productId': 'bp', 'productName': 'Microsoft 365 Business Premium', 'term': 'month'},
                         7003: {'productId': 'bb', 'productName': 'Microsoft 365 Business Basic', 'term': 'year'}},
            # v2.117.1: diensten in Autotask met een andere naam (niet aan Pax8 gekoppeld): op naam herkend, of 'alleen in Autotask'
            'looseServices': {7010: 'M365 Business Premium (jaarcommitment)', 7011: 'Exchange Plan 1 - per gebruiker (maand-maand)', 7012: 'Visio Plan 2 (maand-jaar)'},
            'units': [{'contractID': 801, 'serviceID': 7001, 'units': 7, 'companyId': 101, 'contract': 'Full Service - Bakkerij De Korenaar'},
                      {'contractID': 811, 'serviceID': 7010, 'units': 12, 'companyId': 102, 'contract': 'Diensten - Incassobureau Noord'},
                      {'contractID': 811, 'serviceID': 7011, 'units': 1, 'companyId': 102, 'contract': 'Diensten - Incassobureau Noord'},
                      {'contractID': 811, 'serviceID': 7012, 'units': 1, 'companyId': 102, 'contract': 'Diensten - Incassobureau Noord'},
                      {'contractID': 801, 'serviceID': 7003, 'units': 2, 'companyId': 101, 'contract': 'Full Service - Bakkerij De Korenaar'},
                      ],
            'atCompanies': {101: 'Bakkerij De Korenaar B.V.', 102: 'Incassobureau Noord', 103: 'Tandartspraktijk Smit'},
            'prices': {'bp': {'year': {'buy': 18.6, 'sell': 22.6}, 'month': {'buy': 22.3, 'sell': 27.1}}, 'bb': {'year': {'buy': 5.0, 'sell': 6.2}}},
            'contracts': {101: [{'id': 801, 'name': 'Full Service - Bakkerij De Korenaar', 'default': True, 'kind': 'full'}],
                          102: [{'id': 810, 'name': 'Time & Materials - Incassobureau Noord', 'default': True, 'kind': 'tm'}]}}


_HLV._ophalen = _lv_ophalen
_HLV._doelcontract = lambda at, company, klant, keuze, regels: (regels.append(f"(testmodus) contractkeuze {keuze}"), 800 + company % 100)[1]
import m365beheer.h_licenties as _HLC  # noqa: E402
_HLC.contract_aanpassen = lambda at, cid, soort, item, qty, prijs_vast=None: 'aantal aangepast (testmodus)'


# ---------- v2.95: contractcontrole en Kaseya-factuur (nagebootst; de echte berekening draait erop) ----------
import m365beheer.h_kaseya as _HKS  # noqa: E402
import m365beheer.h_kaseyacontrole as _HKC  # noqa: E402
_RAW.setdefault('kaseya-los', _json.dumps({'rmm': {'cost': 1.83, 'price': 6.5, 'serviceId': 9001, 'invoiceItem': '@endpoint'},
                                          'edr': {'cost': 2.1, 'price': 5.0, 'serviceId': 9002}}))


def _kc_rij(soort, item, cat, qty, totaal='', org='', freq='MONTHLY'):
    return {'Data Type': soort, 'Product Item': item, 'Category': cat, 'Billed Quantity': str(qty) if soort == 'Invoice' else '',
            'License Usage': str(qty) if soort == 'Usage' else '', 'Total (Pre-Tax)': str(totaal), 'Billing Frequency': freq if soort == 'Invoice' else '',
            'Organization (Client) Name': org, 'Invoice Number': 'TEST-001', 'Date': '04-NOV-2026', 'Service Period Start Date': '01-NOV-2026',
            'Service Period End Date': '30-NOV-2026', 'Commitment Renewal Date': ''}


_KC_SAM = _HKS.factuur_samenvatting([
    _kc_rij('Invoice', 'Kaseya 365 User', 'Kaseya 365 User', 30, 79.2),
    _kc_rij('Invoice', 'Kaseya 365 Endpoint Express', 'Kaseya 365 Endpoint', 25, 41.5),
    _kc_rij('Invoice', 'Kaseya SIEM', 'Security', 10, 19.36),
    _kc_rij('Invoice', 'vPenTest MSP Platform', 'Security', 1, 313.93),
    _kc_rij('Invoice', 'MSP Success Pro', 'MSP Enablement', 1, 1300),
    _kc_rij('Usage', 'Kaseya 365 User SaaS Protection License', 'Kaseya 365 User', 13, org='Bakkerij De Korenaar'),
    _kc_rij('Usage', 'Kaseya 365 User SaaS Protection License', 'Kaseya 365 User', 6, org='Advocatenkantoor De Wit'),
    _kc_rij('Usage', 'Kaseya 365 User SaaS Protection License', 'Kaseya 365 User', 4, org='Installatiebedrijf Bos'),
    _kc_rij('Usage', 'Kaseya 365 User SaaS Protection License', 'Kaseya 365 User', 3, org='Oud Klantje (testmodus)'),
    _kc_rij('Usage', 'Kaseya SIEM', 'Security', 8, org='Installatiebedrijf Bos'),
])
_KC_SAM.update(file='testfactuur.xls', readAt='03-12-2026 09:00')
_kc_echt = _HKS.factuur
_HKS.factuur = lambda: _kc_echt() or _KC_SAM


def _kc_ophalen():
    def r(cid, kid, naam, soort, item, iid, units, prijs, kind='full'):
        return {'companyId': cid, 'contractId': kid, 'contract': naam, 'contractKind': kind, 'kind': soort, 'itemId': iid, 'name': item, 'units': units, 'price': prijs}
    return {'lines': [r(101, 801, 'Full Service - Bakkerij De Korenaar', 'bundle', 'Extra Veilig', 501, 10, 32.5),
                      r(101, 801, 'Full Service - Bakkerij De Korenaar', 'service', 'Microsoft 365 Business Premium (maand-jaar)', 7001, 10, 22.6),
                      r(102, 810, 'Diensten - Advocatenkantoor De Wit', 'service', 'Datto RMM - losse agent', 9001, 5, 6.5),
                      r(103, 812, 'Full Service - Installatiebedrijf Bos', 'bundle', 'Basis', 500, 4, 19.0)],
            'companies': {101: 'Bakkerij De Korenaar B.V.', 102: 'Advocatenkantoor De Wit', 103: 'Installatiebedrijf Bos', 104: 'Tandartspraktijk Smit', 0: 'Justdata'},
            'rmm': {'sites': [{'name': 'Bakkerij De Korenaar', 'companyId': 101, 'devices': 12}, {'name': 'Advocatenkantoor De Wit', 'companyId': None, 'devices': 7},
                              {'name': 'Installatiebedrijf Bos', 'companyId': 103, 'devices': 4}, {'name': 'Tandartspraktijk Smit', 'companyId': 104, 'devices': 3}]},
            'edr': {}, 'pax8': {'customers': [{'name': 'Bakkerij De Korenaar', 'companyId': 101, 'mailboxes': 11}]}}


_HKC._ophalen = _kc_ophalen


# ---------- v2.96: consolevenster en Windows-logboeken (de logboek-acties van verkenner.ps1 draaien echt, op deze pc) ----------
import os as _os  # noqa: E402
import subprocess as _sp  # noqa: E402
from . import h_verkenner as _HVK  # noqa: E402
API['con.start'] = lambda c, b: {'id': 'testconsole'}
API['con.stroom'] = lambda c, b: (time.sleep(1.5), {'lines': [], 'last': int(b.get('na') or 0), 'state': 'open',
                                                     'info': {'host': 'TEST-PC01', 'user': 'SYSTEM', 'os': 'Windows 11 Pro (testmodus)'}})[1]
API['con.sluit'] = lambda c, b: {}
_EVT_PS = r"""$t = Get-Content -LiteralPath $env:JD_VK -Raw -Encoding UTF8
$i = $t.IndexOf('$acties = {'); $j = $t.IndexOf('$pool = [RunspaceFactory]')
$blok = $t.Substring($i + 10, $j - $i - 10).Trim()
$sb = [ScriptBlock]::Create($blok.Substring(1, $blok.Length - 2))
[Console]::OutputEncoding = [Text.Encoding]::UTF8
& $sb $env:JD_O"""


def _evt_doe(v, o, sec):
    from pathlib import Path
    env = dict(_os.environ, JD_VK=str(Path(__file__).with_name('console') / 'verkenner.ps1'), JD_O=_json.dumps(o))
    u = _sp.run(['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', _EVT_PS], env=env, capture_output=True,
                timeout=sec, creationflags=0x08000000)
    r = _json.loads(u.stdout.decode('utf-8', 'replace').strip() or '{}')
    if not r.get('ok'):
        from .clients import ApiFout
        raise ApiFout(r.get('fout') or u.stderr.decode('utf-8', 'replace')[:300] or 'Mislukt (testmodus).')
    return r


_CON_S = {'opdrachten': [], 'uid': 'd-1'}   # blijft bestaan, zodat taakbeheer met de vorige meting kan rekenen
_CON_V: dict = {'stand': 'open'}
_HVK._v = lambda c, b: (_CON_S, _CON_V)
_HVK._doe = _evt_doe
_HVK._verslag = lambda v, t: None


# ---------- v2.171: schijfruimte en netwerkscan (verzonnen schijf en netwerk; de verwerking in h_hulpmiddelen en h_netwerk is echt) ----------
_RUIMTE = {'t0': 0.0, 'stop': False}


_NEP = ('schijven', 'ruimte', 'ruim', 'ruimtestand', 'ruimtestop', 'netten', 'netscan', 'netping', 'netwek', 'netcode', 'sessies', 'taken', 'taakeind', 'taakprio', 'sessiedoe', 'opstart', 'opstartzet', 'alsstart', 'alslees', 'alsstop', 'pfx', 'certs')
_TAAK = {'t0': time.time() - 20, 'weg': set(), 'prio': {}, 'als': {}, 'ses': [{'z': 2, 'aan': True, 'u': 'VOORBEELD\\a.jansen', 'sid': 'S-1-5-21-1000-2000-3000-1104', 'st': 'Console'}, {'z': 3, 'aan': False, 'u': 'VOORBEELD\\p.devries', 'sid': 'S-1-5-21-1000-2000-3000-1107', 'st': ''}],
         'op': [{'id': 'a', 'u': '', 'n': 'SecurityHealth', 'c': r'C:\Windows\System32\SecurityHealthSystray.exe', 'aan': True}, {'id': 'b', 'u': 'VOORBEELD\\a.jansen', 'n': 'OneDrive', 'c': r'"C:\Program Files\Microsoft OneDrive\OneDrive.exe" /background', 'aan': True},
                {'id': 'c', 'u': 'VOORBEELD\\a.jansen', 'n': 'Oude scannerhulp', 'c': r'C:\Program Files (x86)\Scanner\hulp.exe -tray', 'aan': True}, {'id': 'd', 'u': '', 'n': 'Muziekspeler', 'c': r'C:\Program Files\Muziek\speler.exe --min', 'aan': False}],
         'cert': [{'t': 'AA11', 'n': 'A. Jansen', 'u': 'Voorbeeld Issuing CA', 'van': '2025-02-01', 'tot': '2027-06-30', 'v': ''}, {'t': 'BB22', 'n': 'Oud portaal', 'u': 'Voorbeeld Portaal CA', 'van': '2023-01-01', 'tot': '2025-01-01', 'v': ''}]}


def _taak_doe(v, o):
    import math
    import random
    a, T, mb, ms = o['a'], _TAAK, 2 ** 20, int(time.time() * 1000)
    if a == 'sessies':
        return {'l': T['ses']}
    if a == 'taken':
        jan, sy = 'VOORBEELD\\a.jansen', 'NT AUTHORITY\\SYSTEM'
        rij = [(4, 0, 'System', '', '', sy, 0, 3, 0.4, ''), (812, 700, 'lsass.exe', 'Local Security Authority Process', 'Microsoft Corporation', sy, 0, 28, 0.1, r'C:\Windows\System32\lsass.exe'), (1420, 700, 'svchost.exe', 'Hostproces voor Windows-services', 'Microsoft Corporation', sy, 0, 210, 1.1, r'C:\Windows\System32\svchost.exe'),
               (1444, 700, 'svchost.exe', 'Hostproces voor Windows-services', 'Microsoft Corporation', sy, 0, 64, 0.3, r'C:\Windows\System32\svchost.exe'), (5120, 4800, 'explorer.exe', 'Windows Verkenner', 'Microsoft Corporation', jan, 2, 168, 0.8, r'C:\Windows\explorer.exe'),
               (6200, 5120, 'OUTLOOK.EXE', 'Microsoft Outlook', 'Microsoft Corporation', jan, 2, 612, 31, r'C:\Program Files\Microsoft Office\root\Office16\OUTLOOK.EXE'), (7001, 5120, 'chrome.exe', 'Google Chrome', 'Google LLC', jan, 2, 420, 4.2, r'C:\Program Files\Google\Chrome\Application\chrome.exe'),
               (7002, 7001, 'chrome.exe', 'Google Chrome', 'Google LLC', jan, 2, 880, 6.5, r'C:\Program Files\Google\Chrome\Application\chrome.exe'), (7003, 7001, 'chrome.exe', 'Google Chrome', 'Google LLC', jan, 2, 1290, 2.1, r'C:\Program Files\Google\Chrome\Application\chrome.exe'),
               (8100, 5120, 'hulp.exe', 'Oude scannerhulp', 'Scanner BV', jan, 2, 35, 12, r'C:\Program Files (x86)\Scanner\hulp.exe')]
        sec, los = time.time() - T['t0'], [r for r in rij if r[0] not in T['weg']]
        cpu = min(99, round(sum(r[8] for r in los) + 6 * math.sin(sec / 4) + 6))
        return {'l': [{'i': i, 'o': ou, 'n': n, 'd': d, 'b': b, 'u': u, 'z': z, 'm': m * mb, 'c': int(sec * 1000 * 8 * c / 100), 't': 12, 'h': 400, 'io': int(sec * 30000 * c), 's': 1700000000000 + i, 'p': p, 'k': f'"{p}" --type=voorbeeld' if p else '', 'pr': T['prio'].get(i, 8)} for i, ou, n, d, b, u, z, m, c, p in los],
                'nu': ms, 'zelf': 1, 'pc': {'mt': 16384 * mb, 'mv': (5100 + random.randint(0, 200)) * mb, 'ct': 19000 * mb, 'cv': 7000 * mb, 'aan': 1900000, 'kern': 8, 'cpu': cpu, 'schijf': [{'n': '0 C:', 'a': random.randint(2, 40), 'l': 2400000, 's': 900000, 'w': 0}],
                                       'net': [{'n': 'Ethernet', 'o': random.randint(20000, 900000), 'v': 42000, 'b': 10 ** 9}], 'naam': 'Intel Core i5'}}
    if a == 'taakeind':
        if o['p'] in (4, 812, 1420, 1444):
            raise ApiFout('Dit onderdeel hoort bij Windows en is beschermd. Stoppen zou de computer laten vastlopen.')
        T['weg'] |= {o['p']} | ({7002, 7003} if o['p'] == 7001 and o.get('boom') else set())
        return {'n': 1, 'naam': 'programma', 'f': []}
    if a == 'taakprio':
        T['prio'][o['p']] = {'High': 13, 'AboveNormal': 10, 'Normal': 8, 'BelowNormal': 6, 'Idle': 4}[o['naam']]
        return {'pr': T['prio'][o['p']]}
    if a == 'sessiedoe':
        s = next(x for x in T['ses'] if x['z'] == o['p'])
        if o['naam'] == 'afmelden':
            T['ses'].remove(s)
        s['aan'] = s['aan'] and o['naam'] != 'verbreek'
        return {'u': s['u']}
    if a == 'opstart':
        return {'l': T['op']}
    if a == 'opstartzet':
        x = next(x for x in T['op'] if x['id'] == o['p'])
        x['aan'] = o['aan']
        return {'x': x}
    if a == 'alsstart':
        i = f"{len(T['als']) + 1:032x}"
        T['als'][i] = (time.time(), o)
        return {'id': i}
    if a == 'alsstop':
        T['als'].pop(o['p'], None)
        return {}
    if a == 'alslees':
        if o['p'] not in T['als']:
            raise ApiFout('Deze opdracht loopt niet meer.')
        time.sleep(0.5)
        t0, w = T['als'][o['p']]
        t = w['x'].strip().lower()
        uit = 'voorbeeld\\a.jansen\n' if t == 'whoami' else ''.join(f'regel {i}\n' for i in range(1, min(15, int((time.time() - t0) * 2)) + 1)) if 'sleep' in t or 'ping' in t else '' if t.startswith('cd') else f"(voorbeeld) uitvoer van: {w['x']}\n"
        klaar = ('sleep' not in t and 'ping' not in t) or time.time() - t0 > 8
        return {'x': uit[o['van']:], 'van': len(uit), 'klaar': klaar, 'code': 0, 'cwd': w['x'].strip()[3:].strip() if t.startswith('cd ') else w['cwd'] or r'C:\Users\a.jansen'}
    if a == 'pfx':
        time.sleep(1.5)
        T['cert'].append({'t': 'CC33', 'n': 'Nieuw certificaat', 'u': 'Voorbeeld CA', 'van': '2026-12-01', 'tot': '2028-12-01', 'v': ''})
        return {'l': ['CC33'], 'wortel': []}
    return {'l': T['cert']}


def _hulp_doe(v, o, sec):
    gb, nu = 2 ** 30, int(time.time())
    if o['a'] in _NEP[_NEP.index('sessies'):]:
        return _taak_doe(v, o)
    if o['a'] == 'schijven':
        return {'l': [{'p': 'C:', 'n': 'Windows', 'g': 237 * gb, 'v': 9 * gb, 'f': 'NTFS'}, {'p': 'D:', 'n': 'Data', 'g': 931 * gb, 'v': 512 * gb, 'f': 'NTFS'}]}
    if o['a'] in ('ruimtestand', 'ruimtestop'):
        _RUIMTE['stop'] = _RUIMTE['stop'] or o['a'] == 'ruimtestop'
        x = min(1.0, (time.time() - _RUIMTE['t0']) / 5)
        return {'fase': 'meten', 'n': int(412000 * x), 'm': int(96000 * x), 'g': int(214 * gb * x)}
    if o['a'] == 'ruim':
        _RUIMTE.update(t0=time.time(), stop=False)
        time.sleep(2)
        return {'l': [{'p': p, 'er': p in o['leeg'], 'g': 7 * gb} for p in o['l']], 'n': 1840 * len(o['l']), 'm': 60, 'g': 7 * gb * len(o['l']), 'niet': 3 if o['leeg'] else 0, 'f': ['setup.log: het bestand wordt door een ander programma gebruikt'] if o['leeg'] else [], 'stop': False}
    if o['a'] == 'ruimte':
        _RUIMTE.update(t0=time.time(), stop=False)
        while time.time() - _RUIMTE['t0'] < 5 and not _RUIMTE['stop']:
            time.sleep(0.2)
        boom = [(0, -1, 'C:', 214, 412000, 96000, 31), (1, 0, 'Users', 121, 210000, 41000, 31), (2, 1, 'a.jansen', 84, 90000, 20000, 31), (3, 2, 'AppData', 52, 70000, 15000, 0), (4, 3, 'Local', 49, 60000, 12000, 0),
                (5, 4, 'Microsoft', 41, 9000, 800, 0), (6, 5, 'Outlook', 38, 6, 1, 0), (7, 4, 'Temp', 7, 31000, 900, 0), (8, 2, 'Downloads', 24, 640, 12, 0), (9, 1, 'p.devries', 36, 88000, 19000, 0), (10, 0, 'Windows', 47, 160000, 42000, 0),
                (11, 10, 'WinSxS', 13, 90000, 30000, 0), (12, 10, 'SoftwareDistribution', 9, 1200, 300, 0), (13, 12, 'Download', 8, 1100, 290, 0), (14, 0, 'Program Files', 21, 30000, 9000, 0), (15, 0, '$Recycle.Bin', 6, 800, 40, 0)]
        gr = [(38.2, r'C:\Users\a.jansen\AppData\Local\Microsoft\Outlook\a.jansen@voorbeeld.nl.ost'), (12.7, r'C:\hiberfil.sys'), (11.4, r'C:\Users\a.jansen\Downloads\opname-vergadering.mp4'), (8.0, r'C:\pagefile.sys'), (4.1, r'C:\Users\p.devries\Videos\uitleg.mkv')]
        return {'l': '\n'.join(f'{i}\t{u}\t{n}\t{g * gb}\t{c}\t{d}\t{w * gb}\t{nu - i * 86400}' for i, u, n, g, c, d, w in boom), 'b': '\n'.join(f'{int(g * gb)}\t{nu - 86400 * 9}\t{p}' for g, p in gr),
                'wolk': 'C:\\Users\\a.jansen\\OneDrive - Voorbeeld', 'n': 412000, 'm': 96000, 'g': 214 * gb, 'totaal': 237 * gb, 'vrij': 9 * gb, 'dicht': 12, 'over': 0, 'half': _RUIMTE['stop'], 'sec': 5}
    if o['a'] == 'netten':
        return {'l': [{'ip': '192.168.10.24', 'mask': '255.255.255.0', 'gw': '192.168.10.1', 'n': 'Ethernet', 'd': 'Intel Ethernet'}, {'ip': '10.8.0.6', 'mask': '255.255.255.0', 'gw': '', 'n': 'OpenVPN', 'd': 'TAP'}]}
    if o['a'] == 'netping':
        time.sleep(1)
        return {'l': [-1, -1, -1, -1] if o['ip'].endswith('.40') else [1, 2, 1, 1]}
    if o['a'] in ('netwek', 'netcode'):
        return {'n': 1}
    time.sleep(3)
    w = lambda n: {'win': n, 'windom': 'VOORBEELD', 'winver': '10.0.26100'}  # noqa: E731
    return {'gw': ['192.168.10.1'], 'dns': ['192.168.10.10'], 'l': [{'ip': f'192.168.10.{i}', 'ms': ms, 'ping': ms >= 0, 'mac': mac, 'naam': 'PC-BALIE' if i == 24 else '', 'dns': dns, 'p': p, 'i': inf, 'zelf': i == 24} for i, ms, mac, dns, p, inf in
                  [(1, 1, '14:49:BC:10:20:30', '', [22, 53, 80, 443], {'titel': 'Vigor 2865', 'srv': 'DWS', 'cert': 'Vigor Router'}), (2, 1, '78:45:58:10:20:31', '', [22], {'snmp': 'SW-SERVERRUIMTE', 'descr': 'USW-24-PoE, 7.1.26 switch'}), (5, 1, '00:11:32:AA:01:02', '', [22, 80, 443, 445, 5000, 5001], {'win': 'NAS01', 'windom': 'WORKGROUP', 'titel': 'NAS01 - Synology DiskStation', 'cert': 'synology'}),
                   (10, 0, '00:15:5D:0A:0B:0C', 'DC01.voorbeeld.test', [53, 445, 3389], {**w('DC01'), 'winver': '10.0.20348'}), (24, 0, '18:66:DA:11:22:33', 'PC-BALIE.voorbeeld.test', [445], w('PC-BALIE')), (25, 1, '30:05:05:11:22:34', '', [445, 3389], w('KOR-PC-RECEPTIE')),
                   (31, 3, '00:80:77:44:55:66', '', [80, 443, 631, 9100], {'mdns': 'BRN008077445566.local', 'titel': 'Brother MFC-L8690CDW series', 'descr': 'Brother NC-8900h, Firmware Ver.W', 'dienst': 'Brother MFC-L8690CDW series', 'dsoort': 'ipp'}), (40, -1, '80:5E:C0:01:02:03', '', [80, 443], {'titel': 'Yealink T54W Phone', 'srv': 'yealink embed httpd'}), (41, 2, '7C:2F:80:01:02:04', '', [80], {'titel': 'Login'}),
                   (52, 4, '08:ED:ED:01:02:05', '', [80, 554], {'titel': 'WEB SERVICE'}), (60, 6, '48:A6:B8:01:02:06', '', [], {'upnp': '192.168.10.60 - Sonos Beam', 'upmodel': 'Sonos, Inc. Sonos Beam'}), (112, 48, 'DA:31:9F:00:11:22', '', [], {}), (113, 51, '9A:31:9F:00:11:23', '', [62078], {'mdns': 'iPhone-van-receptie.local'}), (140, 2, '00:23:C1:01:02:07', '', [], {})]]}


_echt_doe = _HVK._doe
_HVK._doe = lambda v, o, sec: _hulp_doe(v, o, sec) if o.get('a') in _NEP else _echt_doe(v, o, sec)
API['con.netweb'] = lambda c, b: (time.sleep(1), {'url': f"https://{b['ip']}/", 'https': b['port'] in (443, 5001, 8443)})[1]   # testmodus: er gaat geen venster open
API['con.netopen'] = lambda c, b: (time.sleep(1), {'gestart': b['port'] == 3389, 'adres': '127.0.0.1:50222', 'opdracht': f"ssh -p 50222 {b.get('user')}@127.0.0.1"})[1]
API['con.ruimte.stand'] = lambda c, b: _hulp_doe({}, {'a': 'ruimtestop' if b.get('stop') else 'ruimtestand'}, 30)


# ---------- v2.97: Kaseya SIEM en SaaS Alerts (nagebootst) ----------
from datetime import datetime as _sdt, timedelta as _std, timezone as _stz  # noqa: E402
from . import h_siem as _HS  # noqa: E402
_HS._koppeling = lambda: {'ksiem': {'apiKey': 'k' * 30, 'portal': 'https://manage.kaseyasiem.com', 'rcKey': 'r' * 30, 'rcRegion': 'eu', 'p': 'ksiem'},
                          'saas': {'apiKey': 's' * 30, 'portal': 'https://manage.saasalerts.com', 'p': 'saas'}}


def _st(uren):
    return (_sdt.now(_stz.utc) - _std(hours=uren)).strftime('%Y-%m-%dT%H:%M:%S.000Z')


def _sev(i, p, soort, oms, ernst, uren, klant, kid, user='', ip='', land='', stad='', extra=''):
    return {'eventId': f'{p}-{i}', 'type': 'UserLoggedIn' if soort.startswith('login') else 'AppRoleAssignments', 'jointType': soort, 'jointDesc': oms,
            'jointDescAdditional': extra, 'alertStatus': ernst, 'time': _st(uren), 'user': {'id': f'u-{user}', 'name': user}, 'ip': ip or None,
            'location': {'country': land, 'city': stad} if land else None, 'customer': {'id': kid, 'name': klant}, 'product': {'id': 'p1', 'name': 'Microsoft 365'}}


_SIEM_EV = {
    'ksiem': [
        _sev(1, 'ksiem', 'login.success.outside.own.location', 'Login outside approved location', 'critical', 2, 'Bakkerij De Korenaar', 'k1', 'anna.devries@bakkerij.test', '83.44.12.9', 'Spain', 'Malaga'),
        _sev(2, 'ksiem', 'login.success.outside.own.location', 'Login outside approved location', 'critical', 26, 'Bakkerij De Korenaar', 'k1', 'anna.devries@bakkerij.test', '83.44.12.9', 'Spain', 'Malaga'),
        _sev(3, 'ksiem', 'inbox.rule.forward', 'Inbox rule created that forwards mail externally', 'critical', 5, 'Incassobureau Noord', 'k2', 'pieter@incasso-noord.nl', '185.220.101.4', 'Russia', 'Moscow',
             'Rule "." forwards to external address'),
        _sev(4, 'ksiem', 'login.failure.3', 'Multiple failed logins', 'medium', 9, 'Incassobureau Noord', 'k2', 'info@incasso-noord.nl', '45.9.20.11', 'Netherlands', 'Amsterdam'),
        _sev(5, 'ksiem', 'oauth.granted.permission', 'User granted OAuth permission to an application', 'medium', 30, 'Bakkerij De Korenaar', 'k1', 'jan@bakkerij.test'),
    ],
    'saas': [
        _sev(1, 'saas', 'file.sharing.external', 'File shared externally', 'medium', 3, 'Tandartspraktijk Smit', 's1', 'balie@smit-tandarts.nl', extra='Patientenlijst.xlsx gedeeld met gmail.com'),
        _sev(2, 'saas', 'multiple.login.diff.ip', 'Logins from different IP addresses', 'critical', 7, 'Tandartspraktijk Smit', 's1', 'dr.smit@smit-tandarts.nl', '102.89.3.1', 'Nigeria', 'Lagos'),
        _sev(3, 'saas', 'new.device', 'New device detected', 'medium', 50, 'Tandartspraktijk Smit', 's1', 'assistent@smit-tandarts.nl', '77.162.4.20', 'Netherlands', 'Utrecht'),
    ]}
# v2.99: meer testmeldingen (ook 'low') verspreid over de periode, voor de analyse en het filter op ernst
_SIEM_EXTRA = [('login.failure.3', 'Multiple failed logins', 'medium'), ('new.device', 'New device detected', 'low'),
               ('login.success', 'Successful login from new IP', 'low'), ('file.sharing.external', 'File shared externally', 'medium'),
               ('login.success.outside.own.location', 'Login outside approved location', 'critical'), ('mfa.disabled', 'MFA disabled for user', 'critical')]
_SIEM_WIE = [('Bakkerij De Korenaar', 'k1', 'anna.devries@bakkerij.test', 'Netherlands', 'Utrecht'), ('Incassobureau Noord', 'k2', 'info@incasso-noord.nl', 'Belgium', 'Gent'),
             ('Bakkerij De Korenaar', 'k1', 'jan@bakkerij.test', 'Germany', 'Berlin'), ('Incassobureau Noord', 'k2', 'pieter@incasso-noord.nl', 'Netherlands', 'Amsterdam')]
for _i in range(36):
    _s, _o, _e = _SIEM_EXTRA[(_i * 5) % len(_SIEM_EXTRA)]
    _k, _kid, _u, _l, _c = _SIEM_WIE[_i % len(_SIEM_WIE)]
    _SIEM_EV['ksiem' if _i % 3 else 'saas'].append(_sev(100 + _i, 'ksiem' if _i % 3 else 'saas', _s, _o, _e, 3 + _i * 17 % 640, _k if _i % 3 else 'Tandartspraktijk Smit',
                                                        _kid if _i % 3 else 's1', _u if _i % 3 else 'balie@smit-tandarts.nl', f'81.{_i}.4.{_i * 3 % 250}', _l, _c))
_SIEM_KL = {'ksiem': [{'id': 'k1', 'name': 'Bakkerij De Korenaar', 'domains': ['bakkerij.test']}, {'id': 'k2', 'name': 'Incassobureau Noord', 'domains': ['incasso-noord.nl']}],
            'saas': [{'id': 's1', 'name': 'Tandartspraktijk Smit', 'domains': ['smit-tandarts.nl']}, {'id': 's2', 'name': 'Fietsenmaker Onbekend', 'domains': []}]}
_SIEM_INC = [
    {'id': 901, 'title': 'Suspicious inbox forwarding rule - pieter@incasso-noord.nl', 'status': 'open', 'createdAt': _st(4), 'accountName': 'Incassobureau Noord',
     'description': 'De SOC zag dat pieter@incasso-noord.nl na een aanmelding vanuit Rusland een regel maakte die alle mail doorstuurt naar een extern adres. Dit wijst op een overgenomen account.',
     'remediation': '1. Reset het wachtwoord van pieter@incasso-noord.nl.\n2. Trek alle sessies in.\n3. Verwijder de doorstuurregel.\n4. Controleer de MFA-methodes.', 'eventCount': 3},
    {'id': 880, 'title': 'Brute force attempt blocked', 'status': 'resolved', 'createdAt': _st(80), 'resolvedAt': _st(70), 'accountName': 'Bakkerij De Korenaar',
     'description': 'Veel mislukte aanmeldingen vanaf een bekend kwaadaardig IP; geblokkeerd door voorwaardelijke toegang.', 'remediation': 'Geen actie nodig.', 'eventCount': 40},
]


def _nep_siem(sl, pad, params=None, methode='GET', body=None, timeout=60):
    p = sl.get('p', 'ksiem')
    if pad == '/customers':
        return _SIEM_KL[p]
    if pad == '/reports/events':
        q = params or {}
        e, size, van = q.get('alertStatus'), int(q.get('size') or 10), int(q.get('from') or 0)
        if e not in (None, 'low', 'medium', 'critical') or q.get('timeSort') not in (None, 'asc', 'desc') or not 0 < size <= 1000 or van + size > 10000:
            raise ApiFout('SaaS Alerts-API 400: ongeldige parameters', 400)
        r = [x for x in _SIEM_EV[p] if (not e or x['alertStatus'] == e) and str(q.get('start') or '') <= x['time'] <= str(q.get('end') or '9')]
        return sorted(r, key=lambda x: x['time'], reverse=q.get('timeSort') != 'asc')[van:van + size]
    raise ApiFout(f'(testmodus) SIEM kent {pad} niet', 404)


def _nep_rc(sl, pad, params=None, timeout=60):
    if pad == '/account':
        return {'name': 'Justdata (testmodus)'}
    if pad == '/incidents':
        q = params or {}
        size, n = int(q.get('pageSize') or 100), int(q.get('page') or 1)
        if q.get('status') not in ('open', 'resolved') or not 0 < size <= 1000 or n < 1:
            raise ApiFout('RocketCyber 400: ongeldige parameters', 400)
        r = [i for i in _SIEM_INC if i['status'] == q['status']]
        deel = r[(n - 1) * size:n * size]
        return {'totalCount': len(r), 'currentPage': n, 'totalPages': -(-len(r) // size), 'dataCount': len(deel), 'data': deel}
    raise ApiFout(f'(testmodus) RocketCyber kent {pad} niet', 404)


_HS._req = _nep_siem
_HS._rc = _nep_rc
_HS._tenant_info = lambda c: (str(c.tid or '').lower(), next((k['name'] for k in KLANTEN if k['id'] == c.tid), ''),
                              [next((k['domain'] for k in KLANTEN if k['id'] == c.tid), '')])
from . import h_meldingen as _HME  # noqa: E402
_meld_oud = API['meld.lijst']
API['meld.lijst'] = lambda c, b: {**_meld_oud(c, b), 'items': _HME._soc() + _meld_oud(c, b)['items']}


# ---------- v2.98: Dark Web ID (via Autotask-tickets) en BullPhish ID (rapporten uit een mailbox), nagebootst ----------
import base64 as _b64  # noqa: E402
from . import h_darkweb as _HDW, h_bullphish as _HBP, h_appinrichting as _HAI  # noqa: E402


def _dw_t(i, comp, mail, ww, herkomst, gevonden, dagen, soort='Email', pii=''):
    oms = '\n'.join([f'DWID-Type: {soort}', f'DWID-Gevonden: {mail}', f'DWID-Wachtwoord: {ww}', 'DWID-Wachtwoordcriteria: ' + ('8 tekens, hoofdletter' if ww else ''),
                     'DWID-Bron: ID Theft Forum', f'DWID-Herkomst: {herkomst}', 'DWID-Lek: Breach', f'DWID-Gevonden-op: {gevonden}',
                     f'DWID-Toegevoegd-op: {(_sdt.now() - _std(days=dagen)).strftime("%Y-%m-%d")}', f'DWID-PII: {pii}', f'DWID-ID: uuid-{i}'])
    return {'id': 9100 + i, 'ticketNumber': f'T2026120{i}.91{i:02d}', 'title': f'Dark Web ID: {mail} ({soort})', 'description': oms, 'status': 1,
            'createDate': (_sdt.now() - _std(days=dagen)).strftime('%Y-%m-%dT08:00:00Z'), 'companyID': comp, 'assignedResourceID': None}


_DW_T = [_dw_t(1, 101, 'anna.devries@bakkerij.test', 'Zo******24', 'fietsforum.example', '2026-11-28', 1),
         _dw_t(2, 101, 'jan@bakkerij.test', '', 'webshop-lek.example', '2026-11-20', 9, pii='naam, adres'),
         _dw_t(3, 102, 'pieter@incasso.test', 'We******1!', 'linkedin-scrape.example', '2026-11-30', 2),
         _dw_t(4, 102, 'oud.medewerker@incasso.test', 'ab***12', 'oude-dump.example', '2021-03-02', 20),
         _dw_t(5, 103, 'incasso.test', '', 'combolist.example', '2026-10-15', 40, soort='Domain')]
_HDW._tickets_ruw = lambda at, dagen: [t for t in _DW_T if (_sdt.now() - _sdt.strptime(t['createDate'][:10], '%Y-%m-%d')).days <= dagen]
_HDW._bedrijfsnamen = lambda at, ids: {101: 'Bakkerij De Korenaar B.V.', 102: 'Incassobureau Noord', 103: 'Installatiebedrijf Bos'}
_HDW._m365 = lambda c, e: ({'checked': True, 'exists': False} if 'oud.' in e['email'] else
                           {'checked': False, 'reason': 'Klant niet gekoppeld aan Microsoft 365.'} if not e.get('tid') else
                           {'checked': True, 'exists': True, 'id': 'u1', 'name': e['email'].split('@')[0].replace('.', ' ').title(), 'firstName': e['email'].split('@')[0].split('.')[0].title(),
                            'upn': e['email'], 'enabled': True, 'pwChanged': '2026-11-29' if e['email'].startswith('jan') else '2026-05-01',
                            'pwChangedText': '29-11-2026' if e['email'].startswith('jan') else '01-05-2026', 'pwAfterLeak': e['email'].startswith('jan')})
_meld_oud2 = API['meld.lijst']
API['meld.lijst'] = lambda c, b: {**_meld_oud2(c, b), 'items': _HME._darkweb() + _meld_oud2(c, b)['items']}
_meld_oud3 = API['meld.lijst']   # v2.160: inkoopmails te controleren / niet gelezen (echte berekening op de testpakbonnen)
API['meld.lijst'] = lambda c, b: {**_meld_oud3(c, b), 'items': _HME._inkoopmails(c) + _meld_oud3(c, b)['items']}

_HAI._rollen = lambda: ['Mail.Send', 'Calendars.ReadWrite', 'Mail.Read']
_HBP._instellingen = lambda vers=False: {'mailbox': 'bullphish@justdata.test', 'days': 180,
                                         'map': {'bakkerij.test': {'tid': 't-1111', 'companyId': 101, 'name': 'Bakkerij De Korenaar B.V.'}}}


def _bp_csv(dom, mensen):
    regels = ['Phishing', 'Name,Email,Position,"Microsoft 365 inlogpagina - November test (2026-11-04 09:00)","Pakketbezorging - Oktober test (2026-10-07 09:00)"']
    regels += [f'{n},{m}@{dom},{f},{p1},{p2}' for n, m, f, p1, p2, *_ in mensen]
    regels += ['', 'Training', 'Name,Email,Position,"Phishing herkennen - November training (2026-11-01 08:00)","Sterke wachtwoorden - Oktober training (2026-10-01 08:00)",Completion Rate']
    regels += [f'{n},{m}@{dom},{f},{t1},{t2},{r}' for n, m, f, _, _, t1, t2, r in mensen]
    return '\n'.join(regels)


_BP_MAIL = {
    'm1': ('BullPhish ID User Report for Bakkerij De Korenaar', 'gebruikersrapport.csv', _bp_csv('bakkerij.test', [
        ('Anna de Vries', 'anna', 'Eigenaar', 'Email Opened', 'Sent', 'Completed Training (Completed)', 'Completed Training (Completed)', '100%'),
        ('Jan Bakker', 'jan', 'Bakker', 'Clicked Link', 'Submitted Data', 'Opened Training', 'Sent', '0%'),
        ('Fatima El Amrani', 'fatima', 'Verkoop', 'Sent', 'Sent', 'Completed Training (Completed)', 'Completed Training (Failed)', '50%'),
        ('Kees Jansen', 'kees', 'Bezorging', 'Clicked Link', 'No Action', 'Not Started', 'Opened Email', '0%'),
        ('Lisa Smit', 'lisa', 'Administratie', 'Email Opened', 'Email Opened', 'Completed Training (Completed)', 'Completed Training (Completed)', '100%')])),
    'm2': ('BullPhish ID User Report for Tandartspraktijk Smit', 'gebruikersrapport.csv', _bp_csv('tandarts.test', [
        ('Dr. Smit', 'dr.smit', 'Tandarts', 'Sent', 'Sent', 'Completed Training (Completed)', 'Completed Training (Completed)', '100%'),
        ('Balie', 'balie', 'Assistent', 'Email Opened', 'Sent', 'Completed Training (Completed)', 'Completed Training (Completed)', '100%'),
        ('Mila Visser', 'mila', 'Mondhygienist', 'Sent', 'Email Opened', 'Completed Training (Completed)', 'Opened Training', '50%')])),
}


def _nep_bp_graph(pad):
    if '/attachments' in pad:
        mid = pad.split('/messages/')[1].split('/')[0]
        _, naam, tekst = _BP_MAIL[mid]
        return {'value': [{'name': naam, 'contentBytes': _b64.b64encode(tekst.encode()).decode()}]}
    if not pad.startswith('/users/bullphish%40justdata.test/messages?$filter=receivedDateTime ge '):
        raise ApiFout('(testmodus) Graph: ' + pad[:80] + ' bestaat niet', 404)
    return {'value': [{'id': k, 'subject': v[0], 'receivedDateTime': (_sdt.now() - _std(days=2 + i)).strftime('%Y-%m-%dT07:00:00Z')} for i, (k, v) in enumerate(_BP_MAIL.items())]}


_HBP._graph = _nep_bp_graph


# ---------- Klantrapportages (v2.99): Microsoft 365 per klant zonder Graph (zelfde vorm als het licentieoverzicht)
from . import h_administratie as _HADMX  # noqa: E402
_HADMX.klant_overzicht = lambda auth, tid, naam: _adm_klant(next((k for k in KLANTEN if k['id'] == tid), {'id': tid, 'name': naam, 'domain': 'klant.test'}), 1)


# ---------- v2.101: Signify (nagebootst; statussen lopen vanzelf door naar ondertekend) ----------
from . import h_signify as _HSG  # noqa: E402

_HSG.OPENEN = False
_HSG.ELKE = 15
_SG = {'n': 4100, 'docs': {}}
_SG_PDF = _b64.b64encode(b'%PDF-1.4 testmodus Signify %%EOF').decode()


def _sg_req(op, body, sl=None, timeout=90):
    time.sleep(0.3)
    if op == 'filter-documents':
        return {'status': 'SUCCESS', 'documents': [], 'totalElements': len(_SG['docs'])}
    if op == 'create-document-with-multiple':
        _SG['n'] += 1
        _SG['docs'][_SG['n']] = {'name': body['documentName'], 'files': [f['fileName'] for f in body['files']], 'status': 'DRAFT', 'recipients': []}
        return {'status': 'SUCCESS', 'documentId': _SG['n']}
    d = _SG['docs'].get(int(body.get('documentId') or 0)) if 'documentId' in body else None
    if op == 'set-document-details':
        if not d:
            raise ApiFout('Signify: Document not found', 404)
        d['recipients'] = [{'id': i + 1, 'name': r['name'], 'email': r['email'], 'role': r['role'], 'orderNumber': r.get('orderNumber'),
                            'status': 'PENDING' if r['role'] == 'SIGNER' and i else ('PENDING_ON_USER' if r['role'] == 'SIGNER' else 'NO_ACTION_REQUIRED')}
                           for i, r in enumerate(body['recipients'])]
        d.update(status='SHARED', t=time.time())
        return {'status': 'SUCCESS', 'documentId': body['documentId'], 'documentStatus': 'SHARED', 'recipients': d['recipients']}
    if op == 'share-document':
        d.update(status='SHARED', t=time.time())
        return {'status': 'SUCCESS', 'documentStatus': 'SHARED'}
    if op == 'get-documents-status':
        uit = []
        for i in body['documentIds']:
            d = _SG['docs'].get(int(i))
            if not d:
                continue
            if d['status'] == 'SHARED':   # na 20 s tekent de eerste, na 40 s is alles getekend
                oud = time.time() - d.get('t', time.time())
                tekenaars = [r for r in d['recipients'] if r['role'] == 'SIGNER']
                for n, r in enumerate(tekenaars):
                    if oud > 20 * (n + 1):
                        r.update(status='FINISHED', actionTime=_sdt.now().strftime('%Y-%m-%dT%H:%M:%S'))
                    elif oud > 20 * n:
                        r['status'] = 'PENDING_ON_USER'
                if all(r['status'] == 'FINISHED' for r in tekenaars):
                    d['status'] = 'FINISHED'
            uit.append({'documentId': int(i), 'documentStatus': d['status'], 'documentStatusChangeTime': _sdt.now().strftime('%Y-%m-%dT%H:%M:%S'),
                        'recipientsStatus': [{'id': r['id'], 'name': r['name'], 'email': r['email'], 'status': r['status'], 'actionTime': r.get('actionTime')} for r in d['recipients']]})
        return {'status': 'SUCCESS', 'documentsStatus': uit}
    if op == 'download-document':
        return {'status': 'SUCCESS', 'documents': [{'fileName': f, 'base64': _SG_PDF} for f in (d or {}).get('files', [])]}
    if op == 'download-evidence-report':
        return {'status': 'SUCCESS', 'base64': _SG_PDF}
    if op == 'recall-document':
        d['status'] = 'CANCELED'
        return {'status': 'SUCCESS'}
    if op == 'delete-document':
        _SG['docs'].pop(int(body['documentId']), None)
        return {'status': 'SUCCESS'}
    raise ApiFout(f'Signify: onbekende operatie {op} (testmodus)')


_HSG._req = _sg_req
_HSG._token = lambda sl, vers=False: 'testtoken'
_meld_oud_sg = API['meld.lijst']
API['meld.lijst'] = lambda c, b: (lambda r: {**r, 'items': _HSG.meldingen(c.staat) + r['items']})(_meld_oud_sg(c, b))


# ---------- v2.102: wijziging invoeren bij afronden als Ready to Invoice (echte controle, aanvragen in het geheugen) ----------
from . import h_licenties as _HLIC  # noqa: E402


def _met_wijziging(oud, invoice, items):
    """Laat de nagebootste afrondacties de echte controle doen (afronden_controleren) en de opgegeven wijzigingen als aanvraag vastleggen."""
    def f(c, b):
        lijst = [(tid, ch) for tid, ch, inv in items(b) if inv]
        gecontroleerd = [(tid, _HLIC.afronden_controleren(tid, ch)) for tid, ch in lijst]
        r = oud(c, b)
        for tid, wijz in gecontroleerd:
            for x in wijz:
                API['lic.aanvragen'](c, {**x, 'ticketId': tid or 950, 'ticketNumber': f'T20261127.{int(tid or 950):04d}', 'companyId': b.get('companyId') or 101,
                                         'companyName': 'Bakkerij De Korenaar', 'atClose': True})
        return r
    return f


API['sd.afsluiten'] = _met_wijziging(API['sd.afsluiten'], 'invoice', lambda b: [(x['id'], x.get('changes'), x.get('end') == 'invoice') for x in b.get('items') or []])
API['sd.tijd'] = _met_wijziging(API['sd.tijd'], 'invoice', lambda b: [(b['id'], b.get('changes'), b.get('end') == 'invoice')])
API['ts.nieuw'] = _met_wijziging(API['ts.nieuw'], 'invoice', lambda b: [(b.get('refId'), b.get('changes'), b.get('kind') == 'ticket' and b.get('close') == 'invoice')])
API['ts.ticket'] = _met_wijziging(API['ts.ticket'], 'invoice', lambda b: [(None, b.get('changes'), bool(b.get('done')) and b.get('endStatus') == 'invoice')])
API['at.boek'] = _met_wijziging(API['at.boek'], 'invoice', lambda b: [(None, b.get('changes'), b.get('sluit') == 'invoice')])


# ---------- v2.103: contractdocumenten (bijlagen met id, ook weghalen) ----------
_at_req_oud = _NEP_AT.req
_NEP_BIJLAGEN = {}


def _at_req_103(methode, pad, body=None):
    if methode == 'POST' and pad.endswith('Attachments'):
        nid = 9100 + len(_NEP_BIJLAGEN)
        _NEP_BIJLAGEN[nid] = (body or {}).get('title')
        return {'itemId': nid}
    if methode == 'DELETE' and 'Attachments/' in pad:
        _NEP_BIJLAGEN.pop(int(pad.rsplit('/', 1)[1]), None)
        return {}
    return _at_req_oud(methode, pad, body)


_NEP_AT.req = _at_req_103


# ---------------------------------------------------------------- toegang voor collega's (testmodus: geen SharePoint)
from . import h_toegang as _HTG  # noqa: E402
_HTG.auto = lambda staat: None
_TG_STAND = {'ok': False}


def _tg_lijst():
    return [{'name': n, 'exists': True, 'unique': _TG_STAND['ok'], 'ok': _TG_STAND['ok'], 'read': _TG_STAND['ok']} for n in _HTG.LIJSTEN]


API['toegang.status'] = lambda c, b: {'lists': _tg_lijst(), 'ok': _TG_STAND['ok'], 'errors': [], 'site': 'https://voorbeeld.sharepoint.test'}


def _tg_regelen(c, b):
    _TG_STAND['ok'] = True
    return {'lists': _tg_lijst(), 'ok': True, 'errors': [], 'site': 'https://voorbeeld.sharepoint.test'}


API['toegang.regelen'] = _tg_regelen


# v2.104.2 documentatie: bewerken, verwijderen en archiveren van alle soorten documenten in de testmodus
_IG_WEG: set = set()
_ig_index3_oud = _ig_index2


def _ig_index3():
    r = _ig_index3_oud()
    r['docs'] = [d for d in r['docs'] if str(d['id']) not in _IG_WEG]
    return r


_nep_ig_req_oud = _nep_ig_req


def _nep_ig_req2(methode, pad, params=None, body=None, sleutel=None):
    delen = pad.strip('/').split('/')
    if methode == 'DELETE':
        if pad.startswith('/flexible_assets/'):
            _IG_WEG.add(delen[1])
            return {}
        if '/relationships/documents/' in pad:
            _IG_WEG.add('d' + delen[-1])
            return {}
        raise ApiFout('(testmodus) niet ondersteund', 404)
    if methode == 'PATCH' and (body or {}).get('data', {}).get('attributes', {}).get('archived'):
        _IG_WEG.add(('d' + delen[-1]) if 'documents' in pad else delen[1])
        return {}
    if methode == 'PATCH' and '/relationships/documents/' in pad:
        return {'data': {'id': delen[-1]}}
    if methode == 'GET' and pad.startswith('/flexible_assets/') and delen[1] not in _IG_ASSETS:
        d = next((x for x in (_HIG._INDEX.get('docs') or []) if str(x['id']) == delen[1]), None)
        if not d:
            raise ApiFout('niet gevonden', 404)
        _IG_ASSETS[delen[1]] = {'name': d['title'], 'org': d['org'], 'traits': {
            'titel': d['title'], 'vraag-of-probleem': f"<p>{d['text'][:200]}</p>",
            'oplossing': '<ol><li>Open het beheercentrum.</li><li>Pas de instelling aan.</li><li>Controleer of het werkt.</li></ol>',
            'trefwoorden': 'test, voorbeeld', 'gekoppeld': {'type': 'Configurations', 'values': [{'id': 5, 'name': 'Server01'}]}}}
    return _nep_ig_req_oud(methode, pad, params, body, sleutel)


_HIG.ophalen_index = _ig_index3
_HIG._req = _nep_ig_req2


# v2.104.3: L1/L2 filteren per medewerker en per rol (gedeelde servicedesk-resource met een rol per collega)
_sdq_oud = _sdq
_SD_ROL = {33: 'Servicedesk', 34: 'Servicedesk', 35: 'Stage', 30: 'Beheer', 31: 'Tweede lijn', 32: 'Tweede lijn'}


def _sdq2(queue, max_=300):
    from datetime import datetime, timedelta, timezone
    nu = datetime.now(timezone.utc)
    uit = []
    for i, x in enumerate(_sdq_oud(queue, max_)):
        x = dict(x)
        wid = x.get('assignedId')
        x.update({'contact': ['Medewerker Receptie', 'Pieter Test', 'Fatima Demo', ''][i % 4], 'type': ['Incident', 'Service Request', 'Incident', 'Change Request'][i % 4],
                  'kind': ['incident', 'service', 'incident', 'change'][i % 4], 'source': ['E-mail', 'Telefoon', 'Monitoring', 'Klantportaal'][i % 4],
                  'createdAt': (nu - timedelta(hours=x['hours'])).isoformat(), 'lastActivity': (nu - timedelta(hours=x['hours'] / (i % 3 + 2))).isoformat(),
                  'dueAt': (nu + timedelta(hours=(i % 5) * 9 - 12)).isoformat(), 'due': (nu + timedelta(hours=(i % 5) * 9 - 12)).astimezone().strftime('%d-%m-%Y'),
                  'assignedName': x.get('assigned', ''), 'assignedRole': _SD_ROL.get(wid, '') if wid else '', 'assignedRoleId': (500 + wid) if wid else None,
                  'assignedKey': str(wid) if wid else ''})
        if wid in (33, 34):   # zoals bij Justdata: gedeelde resource 'Servicedesk' met een rol per collega
            naam = 'Jan' if wid == 33 else 'Eva'
            x.update({'assignedId': 36, 'assignedName': 'Servicedesk', 'assignedRole': f'Servicedesk {naam}', 'assignedRoleId': 600 + wid,
                      'assignedKey': f'36:{600 + wid}', 'assigned': f'Servicedesk (Servicedesk {naam})'})
        uit.append(x)
    return uit


_HSDN._queue_tickets = _sdq2
_HSDN._leden = lambda welke: ([{'id': 30, 'name': 'Beheerder Test', 'lead': True}, {'id': '36:633', 'name': 'Servicedesk (Servicedesk Jan)', 'lead': False},
                               {'id': '36:634', 'name': 'Servicedesk (Servicedesk Eva)', 'lead': False}, {'id': 35, 'name': 'Stagiair E', 'lead': False}] if welke == 'l1'
                              else [{'id': 31, 'name': 'Tweede Lijn A', 'lead': False}, {'id': 32, 'name': 'Tweede Lijn B', 'lead': False}])


# v2.104.6: toegang controleren / herstellen (testmodus: eerst ontbrekende rollen, na herstel in orde)
_GDAP_OK = {'ok': False}


def _gdap_check(c, b):
    goed = _GDAP_OK['ok']
    if 'Bakkerij' in (getattr(c.t, 'naam', '') or ''):   # relatie die met 0 rollen is goedgekeurd
        return {'tenant': c.t.naam, 'tenantId': getattr(c.t, 'id', 't-bakkerij'), 'needNew': True, 'relations': [{'name': 'Justdata tijdelijk 202612011000', 'status': 'actief', 'active': True,
                'end': '2027-03-01', 'roles': 0, 'link': '', 'assignments': []}], 'effective': [], 'missing': [], 'inGroup': True, 'consent': None, 'exo': False,
                'exoError': 'Geen rechten', 'problems': ["De GDAP-relatie 'Justdata tijdelijk 202612011000' bevat 0 rollen (zo is hij goedgekeurd). Daardoor heb je bij deze klant geen enkel recht."], 'ok': False}
    return {'tenant': 'Testklant', 'tenantId': 't-test', 'needNew': False, 'relations': [{'name': 'Justdata tijdelijk Testklant 202612041200', 'status': 'actief', 'active': True, 'end': '2027-03-04', 'roles': 24, 'link': '',
                                                  'assignments': [{'group': 'AdminAgents', 'mine': True, 'status': 'active', 'roles': 24 if goed else 2}]}],
            'effective': ['Application Administrator', 'Cloud Application Administrator'] + (['Exchange Administrator', 'User Administrator'] if goed else []),
            'missing': [] if goed else ['Exchange Administrator', 'User Administrator', 'Groups Administrator'], 'inGroup': True, 'consent': True,
            'exo': goed, 'exoError': '' if goed else 'Geen rechten', 'problems': [] if goed else ['3 rollen uit de relatie zijn (nog) niet aan jouw groep toegewezen.'], 'ok': goed}


def _gdap_herstel(c, b):
    for tekst in ('GDAP-relaties en toewijzingen nakijken...', 'De GDAP-toewijzing hangt al 62 minuten bij Microsoft; opnieuw aanmaken...',
                  'Wachten tot Microsoft de GDAP-toewijzing activeert (5 s, meestal 1 tot 3 minuten)...', 'Exchange Online opnieuw verbinden...'):
        VOORTGANG['t-test'] = (tekst, time.time())
        time.sleep(2)
    VOORTGANG.pop('t-test', None)
    _GDAP_OK['ok'] = True
    return {**_gdap_check(c, b), 'changed': True}


API['gdap.check'] = _gdap_check
API['gdap.herstel'] = _gdap_herstel
API['gdap.opnieuw'] = lambda c, b: {'link': 'https://admin.microsoft.com/AdminPortal/Home#/partners/invitation/granularAdminRelationships/rel-wacht',
                                    'name': 'Justdata tijdelijk Testklant 202612042142', 'reused': bool(b.get('hergebruik')), 'roles': 25, 'end': '',
                                    'terminated': ['Justdata tijdelijk Testklant 202612042056'], 'waiting': 1}


# ---------- v2.105: abonnementen (Intune-beheer, Secudoc) en offerte definitief (nagebootst) ----------
from . import h_abonnementen as _HABO  # noqa: E402
from . import h_contractdocs as _HCD  # noqa: E402
_ABO_STAND: dict = {}


def _abo_stand_set(c, b):
    uit = []
    for r in b.get('rows') or []:
        _ABO_STAND[str(r['companyId'])] = {'company': r.get('company') or '', 'counts': r.get('counts') or {}, 'at': time.strftime('%Y-%m-%d %H:%M'), 'by': 'Testgebruiker'}
        uit.append({'companyId': r['companyId'], 'company': r.get('company') or '',
                    'result': [f"{k}: 0 -> {n} op Full Service - {r.get('company') or ''}" for k, n in (r.get('counts') or {}).items() if n]})
    c.L(f'(testmodus) Abonnementen: {len(uit)} klant(en) op het contract gezet (beginstand, niet naar Facturatie).')
    return {'results': uit, 'errors': []}


def _abo_wijzig(c, b):
    naam = next((x['name'] for x in _HABO.lijst() if x['key'] == b.get('key')), None) or {11: 'Basis', 12: 'Extra Veilig', 13: 'Extra Veilig++'}.get(b.get('itemId'), 'pakket')
    n = int(b.get('qty') or 0)
    c.L(f"(testmodus) {n:+d} {naam} bij {b.get('company')}.")
    return {'result': f"{n:+d} {naam}: op contract 'Full Service - {b.get('company') or ''}' (nu {max(0, 3 + n)})"}


def _off_def(c, b):
    cid = int(b['companyId'])
    rec, _ = _HCD.bij_kans(_HCD._json(f'contractdocs:{cid}', vers=True), [], b.get('opportunityId'))
    data = dict(rec.get('data') or {})
    o = dict(data.get('offerte') or {})
    naam = data.get('naam') or 'Klant'
    via = str(b.get('via') or '')
    wie = _SD_MENSEN.get(int(b.get('assignee') or b.get('leadId') or 0), '')
    werk = {'workTicket': {'id': 101, 'ticketNumber': 'T20261211.0009', 'title': f"Uitvoering offerte {o.get('nummer')}", 'assignee': wie}} if via == 'ticket' else \
        {'project': {'id': 61, 'number': 'P20261211.0004', 'name': f"Offerte {o.get('nummer')} - {naam}"}} if via == 'project' else {}
    if b.get('kind') == 'klus':   # v2.141: eenmalige opdracht (nagebootst): vaste prijs plus ticket of project
        _HCD._uitvoering_eisen(b)
        o['contract'] = {'at': time.strftime('%d-%m-%Y %H:%M'), 'by': 'Testgebruiker', 'kind': 'klus', 'contracts': [{'id': 904, 'name': f"Offerte {o.get('nummer')} - {naam}", 'kind': 'fixed'}],
                         'errors': [], 'via': via, **werk}
        data['offerte'] = o
        _HCD._bewaar(cid, data=data, signed=None if (rec.get('signed') or {}).get('offerte') else ('offerte', {'at': time.strftime('%d-%m-%Y'), 'by': 'Testgebruiker'}),
                     kans=b.get('opportunityId'))
        if b.get('won') and b.get('opportunityId'):
            _mock_definitief(None, b['opportunityId'])
        return {'contract': o['contract'], 'errors': [], 'won': bool(b.get('won')), 'ordered': sum(1 for r in o.get('regels') or [] if str(r.get('code') or '')[:1] == 'P'), 'fromStock': []}
    calc, let_op = _HCD._offerte_calc(o, 'tm' if b.get('kind') == 'tm' else 'full')
    let_op = [x for x in let_op if not x.startswith('#P ')]
    cons = [{'id': 901, 'name': f"Full Service - {naam}", 'kind': 'full'}] if b.get('kind') != 'tm' else \
        [{'id': 902, 'name': f"Time & Materials - {naam}", 'kind': 'tm'}] + ([{'id': 903, 'name': f'Diensten - {naam}', 'kind': 'services'}] if calc['lines'] else [])
    o['contract'] = {'at': time.strftime('%d-%m-%Y %H:%M'), 'by': 'Testgebruiker', 'kind': b.get('kind'), 'contracts': cons,
                     'monthly': calc['monthly'], 'yearly': calc['yearly'], 'setup': calc['setup'], 'errors': let_op, **werk}
    data['offerte'] = o
    if b.get('won') and b.get('opportunityId'):
        _mock_definitief(None, b['opportunityId'])
    _HCD._bewaar(cid, data=data, signed=None if (rec.get('signed') or {}).get('offerte') else ('offerte', {'at': time.strftime('%d-%m-%Y'), 'by': 'Testgebruiker'}),
                 kans=b.get('opportunityId'))
    c.L(f"(testmodus) Offerte definitief: {', '.join(x['name'] for x in cons)} ({len(calc['lines'])} regel(s), € {calc['monthly']:.2f} p/m).")
    return {'contract': o['contract'], 'errors': let_op, 'won': bool(b.get('won'))}


API['abo.stand'] = lambda c, b: {'rows': sorted(({'companyId': int(k), **v} for k, v in _ABO_STAND.items()), key=lambda x: x['company'].lower()),
                                 'items': _HABO.lijst(), 'canEdit': True}
API['abo.stand.set'] = _abo_stand_set
API['abo.wijzig'] = _abo_wijzig
API['abo.product.set'] = lambda c, b: {'items': _HABO.lijst(), 'autotaskError': ''}
API['sa.offerte.definitief'] = _off_def


def _sa_bedrag(c, b):
    from .h_contractdocs_tekst import is_klus, klus_regels, offerte_totalen
    o = _HCD.offertes_per_kans(_HCD._json(f"contractdocs:{int(b['companyId'])}", vers=True)).get(str(b.get('opportunityId'))) or {}
    t = offerte_totalen(klus_regels(o.get('regels')) if is_klus(o) else o.get('regels'))
    for x in _SA:
        if x['id'] == b.get('opportunityId'):
            x.update(amount=round(t['eenmalig'] + t['maand'] * 12 + t['jaar'], 2), monthly=t['maand'])
    return {'amount': t['eenmalig']}


API['sa.kans.bedrag'] = _sa_bedrag


# ---------- v2.106: monitoring servicedesk (echte berekening op nep-tickets) ----------
import random as _rnd  # noqa: E402
from datetime import datetime as _dt, timedelta as _td, timezone as _tz  # noqa: E402
_KPI_DATA: dict = {}


def _kpi_nep():
    """Een jaar aan nep-tickets en tijdregels (eenmalig, vaste seed)."""
    if _KPI_DATA:
        return _KPI_DATA
    r = _rnd.Random(7)
    nu = _dt.now(_tz.utc)
    mensen = {30: ('Beheerder Test', 1.0), 33: ('Servicedesk C', 0.8), 34: ('Servicedesk D', 1.3), 35: ('Stagiair E', 1.9), 31: ('Tweede Lijn A', 1.0), 32: ('Tweede Lijn B', 1.5)}
    l1, l2 = [30, 33, 34, 35], [31, 32]
    klanten = {501: ('Bakkerij De Korenaar', 6), 502: ('Installatiebedrijf Bos', 4), 503: ('Stichting Zorgpunt', 9), 504: ('Advocatenkantoor De Wit', 3),
               505: ('Tandartspraktijk Smile', 2), 506: ('Gemeente Voorbeeld', 5), 507: ('Transport Van Dijk', 2), 0: ('Justdata', 1)}
    kw = [k for k, (_, g) in klanten.items() for _ in range(g)]
    deadline_h = {'1': 4, '2': 8, '3': 24, '4': 2}   # 1 High, 2 Medium, 3 Low, 4 Critical
    tickets, tijd, tid, eid = [], [], 9000, 1
    iso = lambda d: d.strftime('%Y-%m-%dT%H:%M:%S.000Z') if d else None  # noqa: E731
    dag = nu - _td(days=380)
    while dag < nu:
        n = 0 if dag.weekday() >= 5 and r.random() < .6 else (1 if dag.weekday() >= 5 else r.randint(8, 16))
        for _ in range(n):
            tid += 1
            aan = dag.replace(hour=r.choice([7, 8, 8, 9, 9, 9, 10, 10, 11, 12, 13, 13, 14, 15, 16, 17, 19]), minute=r.randint(0, 59), second=0, microsecond=0) - _td(hours=1)
            if aan > nu:
                continue
            p = r.choice(['2', '2', '2', '3', '3', '1', '4'])
            esc = r.random() < .17
            wie = r.choice(l2) if esc else r.choice(l1)
            factor = mensen[wie][1]
            alert = r.random() < .12
            due = aan + _td(hours=deadline_h[p])
            duur = r.lognormvariate(1.0 if not esc else 2.6, 1.0) * factor
            klaar = aan + _td(hours=duur)
            fr = aan + _td(minutes=r.expovariate(1 / (25 * factor)))
            af = klaar if klaar < nu - _td(hours=1) and r.random() > (.02 if (nu - aan).days > 20 else .25) else None
            status = 5 if af else r.choice([1, 8, 8, 8, 7, 12])
            tickets.append({'id': tid, 'ticketNumber': f"T{aan.strftime('%Y%m%d')}.{tid % 10000:04d}", 'companyID': r.choice(kw),
                            'title': r.choice(['Outlook start niet', 'Wachtwoord vergeten', 'Printer offline', 'Nieuwe medewerker', 'VPN werkt niet', 'Teams geluid',
                                               'Laptop traag', 'Gedeeld postvak toevoegen', 'MFA nieuwe telefoon', 'OneDrive synchroniseert niet', 'Licentie erbij']),
                            'createDate': iso(aan), 'completedDate': iso(af), 'status': status, 'queueID': 3 if alert else (2 if esc else 1),
                            'assignedResourceID': None if (not af and r.random() < .08) else wie, 'completedByResourceID': wie if af else None,
                            'firstResponseDateTime': iso(fr) if fr < nu else None, 'serviceLevelAgreementHasBeenMet': (af <= due + _td(hours=2)) if af else None,
                            'dueDateTime': iso(due), 'priority': int(p), 'ticketType': 1})
            if af:
                for _ in range(r.randint(1, 2)):
                    eid += 1
                    h = round(max(.25, min(4, duur / 6)) * 4) / 4
                    tijd.append({'id': eid, 'resourceID': wie, 'hoursWorked': h, 'hoursToBill': h, 'isNonBillable': r.random() < .55, 'ticketID': tid,
                                 'taskID': None, 'roleID': 1, 'dateWorked': iso(af)})
        if dag.weekday() < 5:   # projecturen en interne tijd
            for wie in mensen:
                eid += 1
                tijd.append({'id': eid, 'resourceID': wie, 'hoursWorked': r.choice([0, 1, 2, 3]) * (2 if wie in l2 else 1), 'hoursToBill': None,
                             'isNonBillable': wie in l1, 'ticketID': None, 'taskID': 77 if r.random() < .7 else None, 'roleID': 1,
                             'dateWorked': iso(dag.replace(hour=12))})
        dag += _td(days=1)
    _KPI_DATA.update({'tickets': tickets, 'tijd': tijd, 'mensen': mensen, 'klanten': klanten})
    return _KPI_DATA


def _kpi_ophalen_nep(van, tot):
    d = _kpi_nep()
    tijd_van = lambda s: _dt.fromisoformat(s.replace('Z', '+00:00')) if s else None  # noqa: E731
    in_p = lambda s: s and van <= tijd_van(s) < tot  # noqa: E731
    i = {**_HSDN.STANDAARD, 'l1Queue': 1, 'l2Queue': 2, 'monQueue': 3, 'l1': [33, 34, 35], 'l1Leads': [30], 'l2': [31, 32]}
    return {'i': i, 'lang': {str(x) for x in _LANG}, 'klaar': {'5'},
            'nieuw': [t for t in d['tickets'] if in_p(t['createDate'])], 'afgerond': [t for t in d['tickets'] if in_p(t['completedDate'])],
            'open': [t for t in d['tickets'] if t['status'] != 5], 'tijd': [x for x in d['tijd'] if in_p(x['dateWorked'])], 'los': {},
            'res': {k: {'name': n, 'norm': {35: 24, 32: 32}.get(k, 40)} for k, (n, _) in d['mensen'].items()},
            'bedr': {k: n for k, (n, _) in d['klanten'].items()}, 'rollen': {1: 75.0}, 'web': '',
            'labels': {'status': {'1': 'New', '5': 'Complete', '8': 'In Progress', '7': 'Waiting Customer', '12': 'Wachten op leverancier'},
                       'priority': {'1': 'High', '2': 'Medium', '3': 'Low', '4': 'Critical'}, 'type': {'1': 'Incident'}}}


def _kpi_test(c, b):
    time.sleep(0.4)
    return _HSDN.sd_kpi(c, b)


_HSDN._kpi_ophalen = _kpi_ophalen_nep
API['sd.kpi'] = _kpi_test


# ---------- v2.107: collega inschakelen (nagebootst; antwoorden via e-mail werken alleen met een echt postvak) ----------
_COLL = [{'key': '31', 'id': 31, 'roleId': None, 'name': 'Tweede Lijn A', 'mail': 'tweedelijn.a@voorbeeld.nl'},
         {'key': '32', 'id': 32, 'roleId': None, 'name': 'Tweede Lijn B', 'mail': 'tweedelijn.b@voorbeeld.nl'},
         {'key': '33', 'id': 33, 'roleId': None, 'name': 'Servicedesk C', 'mail': 'servicedesk.c@voorbeeld.nl'}]
API['sd.collega.opties'] = lambda c, b: {'colleagues': _COLL, 'replyBox': 'antwoord@voorbeeld.nl', 'waitStatus': 'Waiting Colleague', 'answeredStatus': ''}


def _collega_test(c, b):
    namen = ', '.join(m['name'] for m in _COLL if m['key'] in [str(x) for x in b.get('colleagues') or []])
    if not namen or len(str(b.get('message') or '').strip()) < 3:
        raise ApiFout('Kies een collega en schrijf je vraag.')
    c.L(f"(testmodus) Ticket {b.get('ticketNumber')}: {namen} gemaild" + (', status Waiting Colleague' if b.get('wait') else '') + '.')
    return {'done': [f'{namen} gemaild', 'notitie op het ticket'] + (['status Waiting Colleague'] if b.get('wait') else []), 'replyBox': 'antwoord@voorbeeld.nl'}


API['sd.collega'] = _collega_test


# ---------- v2.110.4: tickets op Ready to Invoice met wat er in het ticket staat (echte uit_ticket draait op deze nepgegevens) ----------
from . import h_wijzigingen as _HWZ  # noqa: E402
_RTI_TEST = [{'id': 99101, 'number': 'T20261124.0178', 'title': '4 nieuwe medewerkers', 'companyId': 101, 'company': 'Bakkerij De Korenaar B.V.', 'date': '2026-11-24', 'url': ''},
             {'id': 99102, 'number': 'T20261112.0030', 'title': 'Licentie verandering medewerker', 'companyId': 102, 'company': 'Advocatenkantoor De Wit', 'date': '2026-11-12', 'url': ''},
             {'id': 99103, 'number': 'T20261201.0036', 'title': 'Slecht internet in lokaal 6', 'companyId': 101, 'company': 'Bakkerij De Korenaar B.V.', 'date': '2026-12-01', 'url': ''}]
_HWZ._rti_tickets = lambda at: [dict(t) for t in _RTI_TEST]
_NEP_AT.notities += [{'id': 8801, 'ticketID': 99101, 'title': 'Uitgevoerde acties', 'createDateTime': '2026-11-24T10:00:00',
                      'description': 'Gebruiker aangemaakt: Jan Voorbeeld\nLicentie Microsoft 365 Business Premium toegewezen aan Jan Voorbeeld\nLicentie Microsoft 365 Business Premium toegewezen aan Piet Test'},
                     {'id': 8802, 'ticketID': 99102, 'title': 'Notitie', 'createDateTime': '2026-11-12T09:00:00',
                      'description': 'Klant wil van Business Standard naar Business Premium.\nBusiness Standard -1 opgezegd, Business Premium +1 besteld in Pax8.'}]
_oude_query = _NEP_AT.query


def _query_rti(entiteit, filters, velden=None, max_=500, limiet=2000):
    ids = next((f['value'] for f in filters if f['op'] == 'in'), None)
    if ids is not None and entiteit == 'TicketNotes':
        return [n for n in _NEP_AT.notities if n.get('ticketID') in ids]
    if ids is not None and entiteit == 'Tickets':
        return [{'id': i, 'description': 'Graag 4 nieuwe medewerkers aanmaken met een Business Premium-licentie.' if i == 99101 else 'Internet valt steeds weg.',
                 'resolution': '4 accounts aangemaakt, 4x Microsoft 365 Business Premium (maand-jaar) besteld.' if i == 99101 else ''} for i in ids]
    if ids is not None and entiteit == 'TimeEntries':
        return [{'ticketID': 99103, 'summaryNotes': 'Router herstart, kabel vervangen.', 'dateWorked': '2026-12-01'}]
    return _oude_query(entiteit, filters, velden, max_, limiet)


_NEP_AT.query = _query_rti

# v2.110.4: looptijd per abonnement zoals de echte lic.klant (zelfde functies)
from .h_licenties import opzegbaar as _opzegbaar, termijn_van as _termijn_van  # noqa: E402
API['lic.klant'] = (lambda f: lambda c, b: (lambda r: {**r, 'licenses': [{**x, 'termGuess': _termijn_van(x['term'], x['end']), 'until': _opzegbaar(x['term'], x['end'])}
                                                                         for x in r['licenses']]})(f(c, b)))(API['lic.klant'])


# ---------- v2.111: projectwerk (koppelingen per taak, informatie verzamelen, metingen) ----------
from . import h_projectwerk as _HPW  # noqa: E402
from . import h_projecten as _HPR  # noqa: E402


def _tpl_maak2(c, naam, niveau=None):
    r = _pr_nieuw(c, {'name': naam, 'companyId': 0, 'start': '2026-12-01', 'end': '2027-01-31'})
    fasen = _HPT.inhoud(niveau) if niveau else []
    for i, f in enumerate(fasen):
        fid = 1000 + r['id'] * 20 + i
        _PR_FASEN.append({'id': fid, 'p': r['id'], 'title': f['title'], 'end': '2026-12-20'})
        for t in f['tasks']:
            _PR_TAKEN.append({'id': 50000 + len(_PR_TAKEN), 'p': r['id'], 'title': t['title'], 'phaseId': fid, 'statusId': 1, 'assignedId': None,
                              'estimated': t['hours'], 'worked': 0, 'end': '2026-12-20', 'description': t['description']})
    _TPL.append({'id': r['id'], 'name': naam, 'description': ''})
    return {'id': r['id'], 'name': naam, 'phases': len(fasen), 'tasks': sum(len(f['tasks']) for f in fasen), 'errors': []}


def _tpl_std2(c, b):
    l = [_tpl_maak2(c, _HPT.NAMEN[k], k) for k in (b.get('keys') or list(_HPT.NAMEN)) if not any(t['name'] == _HPT.NAMEN[k] for t in _TPL)]
    return {'results': l, 'created': len(l), 'errors': []}


def _pr_nieuw2(c, b):
    tpl = b.get('templateId')
    r = _pr_nieuw(c, b)
    if not tpl:
        return r
    s = str(tpl)
    if s.startswith('std:'):
        bron = next((t for t in _TPL if t['name'] == _HPT.NAMEN[s[4:]]), None) or _tpl_maak2(c, _HPT.NAMEN[s[4:]], s[4:])
        bron_id = bron['id']
    else:
        bron_id = int(s)
    kaart = {}
    plan = _HPR._plan(b)   # v2.142.1: uitgevinkte fasen/taken overslaan, zelf toegevoegde erbij (zelfde sleutels als de echte)
    titel = {f['id']: f['title'] for f in _PR_FASEN if f['p'] == bron_id}
    for f in [f for f in _PR_FASEN if f['p'] == bron_id and _HPR.fase_sleutel(f['title']) not in plan['skipPhases']]:
        kaart[f['id']] = 3000 + r['id'] * 40 + len(kaart)
        _PR_FASEN.append({**f, 'id': kaart[f['id']], 'p': r['id']})
    n = 0
    for t in [t for t in _PR_TAKEN if t['p'] == bron_id]:
        if (t['phaseId'] and t['phaseId'] not in kaart) or _HPR.taak_sleutel(titel.get(t['phaseId'], ''), t['title']) in plan['skipTasks']:
            continue
        _PR_TAKEN.append({**t, 'id': 60000 + len(_PR_TAKEN), 'p': r['id'], 'phaseId': kaart.get(t['phaseId']), 'statusId': 1})
        n += 1
    nieuw_fase = {_HPR.fase_sleutel(titel[k]): v for k, v in kaart.items()}
    extra = [(nieuw_fase.get(k), t) for k, l in plan['addTasks'].items() for t in l]
    for f in plan['addPhases']:
        fid = 3000 + r['id'] * 40 + len(kaart)
        kaart[f'x{fid}'] = fid
        _PR_FASEN.append({'id': fid, 'p': r['id'], 'title': f['title'], 'end': '2026-12-20'})
        extra += [(fid, t) for t in f['tasks']]
    for fid, t in extra:
        _PR_TAKEN.append({'id': 60000 + len(_PR_TAKEN), 'p': r['id'], 'title': t['title'], 'phaseId': fid, 'statusId': 1, 'assignedId': None,
                          'estimated': t['hours'] or 0, 'worked': 0, 'end': '2026-12-20', 'description': t['description'] or ''})
        n += 1
    soort = s[4:] if s.startswith('std:') and s[4:] in _HPT.BEGELEID else next((k for k, v in _HPT.BEGELEID.items()
                                                                                  if any(t['id'] == bron_id and t['name'] == v[0] for t in _TPL)), None)
    _HPW.zet_soort(r['id'], soort)
    return {**r, 'phases': len(kaart), 'tasks': n}


_pr_project0 = API['pr.project']


def _pr_project2(c, b):
    r = _pr_project0(c, b)
    ruw = {x['id']: x.get('description') or '' for x in _PR_TAKEN}
    for t in r['tasks']:
        oms, marks = _HPW.markeringen(ruw.get(t['id'], ''))
        t['description'], t['marks'] = oms, marks
    return r


def _pr_meet(c, profiel, company_id, bedrijf):
    time.sleep(0.8)
    cx = _rd_ctx(c)
    return _HR._rapport(cx, profiel), _rd_feiten(c), bedrijf or 'Testklant'


_HPW._meet = _pr_meet
API['pr.template.standaard'] = _tpl_std2
API['pr.template.nieuw'] = lambda c, b: _tpl_maak2(c, b['name'], str(b.get('van'))[4:] if str(b.get('van')).startswith('std:') else None)
API['pr.nieuw'] = _pr_nieuw2


def _tpl_inhoud(c, b):
    s = str(b.get('templateId') or '')
    if s.startswith('std:'):
        bestaand = next((t for t in _TPL if t['name'] == _HPT.NAMEN[s[4:]]), None)
        if not bestaand:
            fasen = [{'title': f['title'], 'description': '', 'days': f"dag {f['from']} tot {f['to']}",
                      'tasks': [_HPT._taak_info(None, t['title'], t['description'], t['hours']) for t in f['tasks']]} for f in _HPT.inhoud(s[4:])]
            naam = _HPT.NAMEN[s[4:]]
        s = str(bestaand['id']) if bestaand else ''
    if s:
        tid = int(s)
        naam = next((t['name'] for t in _TPL if t['id'] == tid), 'Template')
        fasen = [{'title': f['title'], 'description': '', 'tasks': [_HPT._taak_info(None, t['title'], t.get('description'), t.get('estimated'),
                                                                             _SD_MENSEN.get(t.get('assignedId'))) for t in _PR_TAKEN if t['p'] == tid and t['phaseId'] == f['id']]}
                 for f in _PR_FASEN if f['p'] == tid]
    for f in fasen:
        f['key'], f['parentKey'] = _HPR.fase_sleutel(f['title']), None
        for t in f['tasks']:
            t['key'] = _HPR.taak_sleutel(f['title'], t['title'])
    return {'name': naam, 'description': '', 'phases': fasen, 'hours': sum(t['hours'] or 0 for f in fasen for t in f['tasks']), 'tasks': sum(len(f['tasks']) for f in fasen)}


API['pr.template.inhoud'] = _tpl_inhoud
API['pr.project'] = _pr_project2
API['doc.project'] = lambda c, b: (time.sleep(1), {'project': _PR[int(b['projectId'])]['name'], 'company': _PR[int(b['projectId'])]['company'],
                                                   'docs': [{'soort': d, 'url': ''} for d in _HPW.pr_werk(c, {'projectId': b['projectId'], 'name': _PR[int(b['projectId'])]['name'],
                                                                                                               'tasks': []})['docs']], 'ai': False})[1]


# ---------------------------------------------------------------- v2.112 IT Glue-tools in Documentatie (testmodus)
from . import h_docitglue as _HDI
from datetime import date as _date, timedelta as _td


def _di_org(org_id):
    return {'configurations': [{'id': f'c{i}', 'name': n, 'type': t, 'status': 'Active', 'updated': '2025-03-01', 'url': '', 'os': os_}
                               for i, (n, t, os_) in enumerate([('SRV-DC01', 'Server', 'Windows Server 2019'), ('PC-OUD-07', 'Workstation', 'Windows 10'),
                                                                ('LT-012', 'Laptop', 'Windows 11'), ('FW-01', 'Firewall', '')])],
            'contactList': [{'name': 'Eva Jansen', 'email': 'eva@voorbeeld.nl'}],
            'counts': {'contacts': 1, 'locations': 1, 'domains': 2, 'passwords': 14},
            'assetTypes': {'Netwerk': 1, 'Back-up': 0, 'Documentatie (Justdata beheer)': 2}}


def _di_verloop():
    v = lambda d: (_date.today() + _td(days=d)).isoformat()  # noqa: E731
    return [{'id': '1', 'name': 'voorbeeld.nl', 'kind': 'Domain', 'date': v(12), 'org': 'Bakkerij De Korenaar B.V.', 'orgId': '1', 'url': ''},
            {'id': '2', 'name': 'remote.voorbeeld.nl', 'kind': 'SSL Certificate', 'date': v(-5), 'org': 'Bakkerij De Korenaar B.V.', 'orgId': '1', 'url': ''},
            {'id': '3', 'name': 'SRV-DC01 garantie', 'kind': 'Configuration Warranty', 'date': v(64), 'org': 'Justdata', 'orgId': '3', 'url': ''}]


_HDI.ophalen_org = _di_org
_HDI.ophalen_verloop = _di_verloop
_HDI.m365_feiten = lambda c, company_id, naam: {
    'tenant': naam, 'tenantId': '00000000-0000-0000-0000-000000000001', 'created': '2019-04-02', 'users': 14, 'country': 'NL', 'city': 'Utrecht',
    'language': 'nl', 'techMails': ['it@voorbeeld.nl'], 'sync': False, 'lastSync': '',
    'gdap': {'roles': ['Exchange Administrator', 'User Administrator', 'Intune Administrator'], 'end': (_date.today() + _td(days=300)).isoformat()},
    'domains': [{'name': 'voorbeeld.nl', 'default': True, 'verified': True, 'auth': 'Managed', 'services': ['Email', 'OfficeCommunicationsOnline', 'Intune']},
                {'name': 'voorbeeld.onmicrosoft.com', 'default': False, 'verified': True, 'auth': 'Managed', 'services': []}],
    'licenses': [{'sku': 'SPB', 'used': 12, 'total': 14, 'status': 'Enabled'}, {'sku': 'EXCHANGESTANDARD', 'used': 2, 'total': 2, 'status': 'Enabled'}],
    'securityDefaults': False,
    'ca': [{'name': 'MFA voor iedereen', 'state': 'enabled', 'who': 'alle gebruikers (uitgezonderd: noodaccount)', 'apps': 'alle apps', 'action': 'MFA vereist',
            'operator': '', 'conditions': ''},
           {'name': 'Oude authenticatie blokkeren', 'state': 'enabledForReportingButNotEnforced', 'who': 'alle gebruikers', 'apps': 'alle apps',
            'action': 'blokkeren', 'operator': '', 'conditions': 'client-apps: oude protocollen'}],
    'globalAdmins': 2, 'intune': 11,
    'userList': [{'name': f'Medewerker {i}', 'upn': f'medewerker{i}@voorbeeld.nl', 'title': 'Adviseur' if i % 2 else 'Office manager', 'department': 'Kantoor',
                  'enabled': i != 14, 'licenses': ['Microsoft 365 Business Premium'], 'created': '2021-02-01', 'lastSignIn': '2026-12-01', 'synced': False}
                 for i in range(1, 15)],
    'guests': [{'name': 'Gast Leverancier', 'mail': 'gast@leverancier.example', 'created': '2025-06-01', 'lastSignIn': '2026-10-02'}],
    'groups': [{'name': 'Kantoor', 'mail': 'kantoor@voorbeeld.nl', 'kind': 'Team', 'visibility': 'Private', 'created': '2021-03-01', 'description': 'Team van kantoor'},
               {'name': 'Info', 'mail': 'info@voorbeeld.nl', 'kind': 'Distributielijst', 'visibility': '', 'created': '2020-01-01', 'description': ''}],
    'roles': [{'role': 'Global Administrator', 'members': ['beheer@voorbeeld.nl', 'noodaccount@voorbeeld.nl']},
              {'role': 'User Administrator', 'members': ['medewerker2@voorbeeld.nl']}],
    'authMethods': [{'name': 'MicrosoftAuthenticator', 'state': 'enabled'}, {'name': 'Sms', 'state': 'disabled'}],
    'secureScore': {'current': 48, 'max': 80},
    'deviceList': [{'name': 'LT-012', 'user': 'medewerker1@voorbeeld.nl', 'os': 'Windows 11', 'model': 'Laptop 14', 'serial': 'SN-0012', 'compliance': 'compliant',
                    'sync': '2026-12-05', 'encrypted': True, 'owner': 'company'}],
    'profiles': ['Windows - BitLocker', 'Windows - Updates'], 'compliancePolicies': ['Windows - basis'], 'apps': ['Microsoft 365 Apps', 'Microsoft Edge'],
    'shared': [{'name': 'Info', 'mail': 'info@voorbeeld.nl'}],
    'sites': [{'title': 'Kantoor', 'url': 'https://voorbeeld.sharepoint.com/sites/kantoor', 'template': 'Teamsite', 'storageMb': 2048, 'owner': 'Kantoor',
               'sharing': 1, 'modified': '2026-11-30'}],
    'exchange': {'dkim': [{'domain': 'voorbeeld.nl', 'enabled': True}], 'rules': [{'name': 'Disclaimer', 'state': 'Enabled', 'priority': 0}],
                 'inbound': [], 'outbound': [], 'forwarding': 'Off'}}
_nep_ig_req_v112 = _HIG._req


def _nep_ig_req3(methode, pad, params=None, body=None, sleutel=None):
    if methode == 'PATCH' and pad.startswith('/configurations/'):
        return {'data': {'id': pad.split('/')[2]}}
    return _nep_ig_req_v112(methode, pad, params, body, sleutel)


_HIG._req = _nep_ig_req3


# ---------------------------------------------------------------- v2.115 projecten naar de klant (testmodus)
from . import h_projectklant as _HPK  # noqa: E402

_HPK._contacten = lambda cid: ([{'id': 9101, 'name': 'Contact Directie', 'email': 'directie@voorbeeld.nl', 'title': 'Directeur', 'primary': True},
                                 {'id': 9102, 'name': 'Contact Kantoor', 'email': 'kantoor@voorbeeld.nl', 'title': 'Office manager', 'primary': False}]
                                if cid not in (None, '', 0) else [])
_HPK._openen = lambda pad: None
_pr_project3_basis = API['pr.project']


def _pr_project3(c, b):
    r = _pr_project3_basis(c, b)
    for t in r['tasks']:
        t.setdefault('completed', t['end'] if t.get('done') else '')
    return r


API['pr.project'] = _pr_project3
API['pr.template.verwijzingen'] = lambda c, b: (c.L('(testmodus) Templateverwijzingen bijgewerkt.'), {'updated': 12, 'errors': []})[1]


# ---------------------------------------------------------------- v2.116 IT Glue-mappen en documenten in mappen (testmodus)
_IGM = {'folders': {'1': [{'id': '501', 'attributes': {'name': 'Netwerk documentatie', 'parent-id': None, 'documents-count': 2}}]}, 'docs': {}, 'secties': {}, 'n': 600}
_nep_ig_req_v116 = _HIG._req
_ig_alle_v116 = _HIG._alle


def _nep_ig_req4(methode, pad, params=None, body=None, sleutel=None):
    m = re.match(r'^/organizations/(\w+)/relationships/document_folders(?:/(\w+))?$', pad)
    if m:
        org, fid = m.group(1), m.group(2)
        lijst = _IGM['folders'].setdefault(org, [])
        if methode == 'GET':
            return {'data': lijst}
        if methode == 'POST':
            _IGM['n'] += 1
            a = body['data']['attributes']
            f = {'id': str(_IGM['n']), 'attributes': {'name': a['name'], 'parent-id': a.get('parent-id'), 'documents-count': 0,
                                                       'resource-url': f"https://voorbeeld.eu.itglue.com/{org}/docs/folder/{_IGM['n']}"}}
            lijst.append(f)
            return {'data': f}
        if methode == 'PATCH':
            f = next(x for x in lijst if x['id'] == fid)
            f['attributes'].update(body['data']['attributes'])
            return {'data': f}
        if methode == 'DELETE':   # alleen in bulk (met body), en een map met documenten of submappen wordt geweigerd
            if fid:
                raise ApiFout('niet gevonden', 404)
            weg = {str(x['attributes']['id']) for x in body['data']}
            if any(v['folder'] in weg and v['org'] == org for v in _IGM['docs'].values()) or any(str(x['attributes'].get('parent-id')) in weg for x in lijst):
                raise ApiFout('IT Glue: the folder is not empty', 422)
            _IGM['folders'][org] = [x for x in lijst if x['id'] not in weg]
            return {'data': []}
    m = re.match(r'^/organizations/(\w+)/relationships/documents(?:/(\w+))?$', pad)
    if m and methode == 'PATCH' and 'content' in body['data']['attributes']:   # de inhoud zit in de secties, niet in het document
        raise ApiFout('IT Glue: content is not a permitted attribute', 422)
    if m and methode in ('POST', 'PATCH') and (methode == 'PATCH' or 'document_folder_id' in body['data']['attributes'] or 'document-folder-id' in body['data']['attributes']):
        org, did = m.group(1), m.group(2)
        a = body['data']['attributes']
        if methode == 'POST':
            _IGM['n'] += 1
            did = str(_IGM['n'])
            fid = str(a.get('document_folder_id') or a.get('document-folder-id'))
            _IGM['docs'][did] = {'name': a['name'], 'folder': fid, 'org': org}
            for f in _IGM['folders'].get(org, []):
                if f['id'] == fid:
                    f['attributes']['documents-count'] = (f['attributes'].get('documents-count') or 0) + 1
        elif did == '77':   # het voorbeelddocument dat al in IT Glue stond
            _IGM['docs'].setdefault(did, {'name': a.get('name', ''), 'folder': '0', 'org': org})['name'] = a.get('name', '')
        elif did not in _IGM['docs']:
            raise ApiFout('niet gevonden', 404)
        else:
            _IGM['docs'][did]['name'] = a.get('name', _IGM['docs'][did]['name'])
        d = _IGM['docs'][did]
        return {'data': {'id': did, 'attributes': {'name': d['name'], 'document-folder-id': int(d['folder']),
                                                   'resource-url': f"https://voorbeeld.eu.itglue.com/{org}/docs/{did}"}}}
    m = re.match(r'^/documents/(\w+)/relationships/sections(?:/(\w+))?$', pad)
    if m:
        did, sid = m.group(1), m.group(2)
        lijst = _IGM['secties'].setdefault(did, [])
        if methode == 'GET':
            return {'data': lijst}
        if methode == 'POST':
            _IGM['n'] += 1
            lijst.append({'id': str(_IGM['n']), 'attributes': {**body['data']['attributes']}})
            return {'data': lijst[-1]}
        if methode == 'PATCH':
            next(x for x in lijst if x['id'] == sid)['attributes'].update(body['data']['attributes'])
            return {'data': {'id': sid}}
        if methode == 'DELETE':
            _IGM['secties'][did] = [x for x in lijst if x['id'] != sid]
            return {}
    if re.match(r'^/documents/\w+/(publish|relationships/attachments)$', pad):
        return {}
    if methode == 'PATCH' and pad.startswith('/flexible_assets/') and 'archived' in ((body or {}).get('data') or {}).get('attributes', {}):
        return {'data': {'id': pad.split('/')[2]}}
    if methode == 'GET' and pad == '/organizations':
        return {'data': [{'id': '1', 'attributes': {'name': 'Bakkerij De Korenaar B.V.'}}, {'id': '2', 'attributes': {'name': 'Advocatenkantoor De Wit'}},
                         {'id': '3', 'attributes': {'name': 'Justdata'}}]}
    return _nep_ig_req_v116(methode, pad, params, body, sleutel)


_HIG._req = _nep_ig_req4
_HIG._alle = lambda pad, params=None, max_=20000: (_nep_ig_req4('GET', pad).get('data') or [])


# ---------------------------------------------------------------- v2.116.4 klantdossier met documenten per map (testmodus)
from . import h_docklant as _HDK  # noqa: E402


def _dk_docs(org_id):
    from . import h_itgluemap as _M
    _M.structuur(org_id, True)
    mappen = _M._mappen_van(org_id)
    per = {m['name']: m['id'] for m in mappen}
    voorbeeld = [('1. Microsoft 365-omgeving', 'Microsoft 365-omgeving', 'Tenant met 14 gebruikers, MFA via voorwaardelijke toegang.'),
                 ('2. Werkplekken en servers', 'Werkplekken en servers', '11 werkplekken en 1 server (SRV-DC01).'),
                 ('4. Contactpersonen en escalatie', 'Contactpersonen', 'Primaire contactpersoon: Contact Directie.'),
                 ('5. Netwerk', 'Netwerkdocumentatie hoofdkantoor', 'Firewall, wifi en VLANs.'),
                 ('9. Servicedesk', 'Outlook start niet: profiel herstellen', 'Profiel opnieuw aanmaken via het configuratiescherm.')]
    docs = [{'id': f'd9{i}', 'title': t, 'folder': per.get(m), 'updated': '2026-11-2' + str(i), 'url': '', 'text': x} for i, (m, t, x) in enumerate(voorbeeld)]
    docs += [{'id': f"d{k}", 'title': v['name'], 'folder': v['folder'], 'updated': '2026-12-01', 'url': '', 'text': ''} for k, v in _IGM['docs'].items() if v['org'] == str(org_id)]
    docs.append({'id': 'd980', 'title': 'Oude handleiding printer', 'folder': None, 'updated': '2024-02-01', 'url': '', 'text': 'Printer installeren.'})
    return {'folders': mappen, 'docs': docs, 'supported': True, 'error': ''}


_HDK.ophalen_klantdocs = _dk_docs


# Capaciteitsplanner (v2.116.9): voorbeeldgegevens, de echte berekening (h_capaciteit.bereken) draait erop
from . import h_capaciteit as _HCAP  # noqa: E402


def _cap_ophalen(at, van, tot):
    from datetime import datetime as _dt, timedelta as _td, timezone as _tz
    ma = van.astimezone(_tz.utc).replace(hour=7, minute=0, second=0, microsecond=0)

    def d(dagen, uur=8):
        return (ma + _td(days=dagen)).replace(hour=uur).strftime('%Y-%m-%dT%H:%M:%SZ')
    res = [{'id': 30, 'name': 'Beheerder Test', 'email': 'beheerder@voorbeeld.nl'}, {'id': 31, 'name': 'Collega Een', 'email': 'een@voorbeeld.nl'},
           {'id': 32, 'name': 'Collega Twee', 'email': 'twee@voorbeeld.nl'}, {'id': 33, 'name': 'Collega Drie', 'email': 'drie@voorbeeld.nl'},
           {'id': 34, 'name': 'Collega Vier', 'email': 'vier@voorbeeld.nl'}, {'id': 35, 'name': 'Koppeling Beheer', 'email': 'beheer@voorbeeld.nl'},
           {'id': '36:5', 'name': 'Collega Vijf', 'email': 'vijf@voorbeeld.nl', 'shared': False, 'resourceId': 36, 'roleId': 5, 'via': 'Servicedesk Medewerker'},
           {'id': '36:6', 'name': 'Collega Zes', 'email': '', 'shared': False, 'resourceId': 36, 'roleId': 6, 'via': 'Servicedesk Medewerker'},
           {'id': '36:7', 'name': 'Collega Zeven', 'email': '', 'shared': False, 'resourceId': 36, 'roleId': 7, 'via': 'Servicedesk Medewerker'}]   # v2.116.14: gedeeld account per rol
    t = []

    def taak(i, titel, pid, proj, klant, wie, s, e, est, gew=0):
        t.append({'id': i, 'title': titel, 'projectId': pid, 'project': proj, 'company': klant, 'assignedId': wie,
                  'start': d(s) if s is not None else None, 'end': d(e, 16) if e is not None else None, 'estimated': est, 'worked': gew})
    taak(901, 'Inventarisatie huidige omgeving', 81, 'Migratie naar Microsoft 365', 'Voorbeeld BV', 30, -7, 1, 12, 4)
    taak(902, 'Postvakken migreren', 81, 'Migratie naar Microsoft 365', 'Voorbeeld BV', 30, 2, 9, 24)
    taak(903, 'Intune-profielen inrichten', 81, 'Migratie naar Microsoft 365', 'Voorbeeld BV', 31, 7, 18, 30)
    taak(904, 'Gebruikers instrueren', 81, 'Migratie naar Microsoft 365', 'Voorbeeld BV', None, 14, 18, 8)
    taak(905, 'Firewall vervangen', 82, 'Netwerk vernieuwen', 'Testklant Zorg', 32, 0, 4, 16)
    taak(906, 'Switches plaatsen', 82, 'Netwerk vernieuwen', 'Testklant Zorg', 32, 3, 4, 14)
    taak(907, 'Wifi-meting', 82, 'Netwerk vernieuwen', 'Testklant Zorg', None, 7, 11, 6)
    taak(908, 'Documentatie opleveren', 82, 'Netwerk vernieuwen', 'Testklant Zorg', 33, -10, -2, 6, 1)
    taak(909, 'Laptops uitrollen', 83, 'Werkplekken 2027', 'Bakkerij De Test', 34, 14, 25, 40)
    taak(910, 'Back-up herinrichten', 83, 'Werkplekken 2027', 'Bakkerij De Test', 33, 7, 11, None)
    taak(911, 'Teams-telefonie', 84, 'Telefonie', 'Voorbeeld BV', None, None, None, 10)
    calls = [{'id': 701, 'start': d(1, 9), 'end': d(1, 12), 'text': 'Op locatie: printer en netwerk', 'resources': [31]},
             {'id': 702, 'start': d(3, 13), 'end': d(3, 17), 'text': 'Serverkast opruimen', 'resources': [32, 33]},
             {'id': 703, 'start': d(9, 9), 'end': d(9, 13), 'text': 'Kantoorverhuizing voorbereiden', 'resources': [30]}]
    return {'resources': res, 'tasks': t, 'calls': calls,
            'ticketWeeks': {'30': [12, 10, 14, 0, 11, 13, 12, 9], '31': [20, 18, 22, 19, 0, 0, 21, 17], '32': [15, 14, 16, 13, 15, 0, 14, 16],
                            '33': [26, 28, 25, 30, 24, 27, 0, 26], '34': [8, 6, 7, 9, 0, 8, 7, 6], '36:5': [22, 20, 24, 21, 0, 23, 22, 20], '36:6': [18, 19, 0, 17, 20, 18, 19, 21], '36:7': [25, 24, 26, 0, 23, 25, 24, 26]},
            'openTickets': {'30': 7, '31': 12, '32': 5, '33': 18, '34': 3, '36:5': 6, '36:6': 4, '36:7': 5},
            'agenda': {'30': [{'start': d(0, 9), 'end': d(0, 11), 'subject': 'Teamoverleg', 'oof': False, 'allDay': False},
                              {'start': d(2, 13), 'end': d(2, 16), 'subject': 'Klantbezoek Voorbeeld BV', 'oof': False, 'allDay': False},
                              {'start': d(2, 14), 'end': d(2, 15), 'subject': 'Privé', 'oof': False, 'allDay': False}],
                       '32': [{'start': d(10, 0), 'end': d(12, 0), 'subject': 'Vrij (Outlook)', 'oof': True, 'allDay': True}],
                       '33': [{'start': d(1, 8), 'end': d(1, 17), 'subject': 'Cursus Azure', 'oof': False, 'allDay': False}]},
            'agendaError': '', 'agendaCount': 5}


_HCAP.ophalen = _cap_ophalen
API['cap.reserveer'] = lambda c, b: (_HCAP._CACHE.clear(), {'ok': True, 'blocks': len(b.get('blocks') or [])})[1]   # testmodus: geen agenda


# ---------- v2.116.16: declaraties als onkosten in Autotask (testmodus: nagebootst, echte toetsing van bedrag en soort) ----------
from . import h_onkosten as _HON
_HON_CATS = [{'value': '1', 'label': 'Parkeren', 'kind': ''}, {'value': '2', 'label': 'Kilometers', 'kind': 'km'}, {'value': '3', 'label': 'Lunch met klant', 'kind': 'locatie'},
             {'value': '4', 'label': 'Materiaal', 'kind': ''}, {'value': '5', 'label': 'Overig', 'kind': ''}]
_HON.opties = lambda at: {'categories': _HON_CATS, 'payments': {'eigen': True, 'zakelijk': True}}
_HON_NR = {'n': 5000}


def _hon_naar(did, ex=None, wie=''):
    d = next(x for x in _HDC._lees(True) if x['id'] == did)
    ex = {k: v for k, v in (ex or {}).items() if v not in (None, '')}
    bedrag = ex.get('amount', d.get('amount'))
    cat = str(ex.get('category') or d.get('category') or _HON.voorstel_categorie(d.get('text', ''), _HON_CATS))
    fout = ('Vul het bedrag in.' if not bedrag or float(str(bedrag).replace(',', '.')) <= 0 else
            'Bij kilometers vraagt Autotask het aantal kilometers, vertrekpunt en bestemming.' if cat == '2' and not (ex.get('miles') or d.get('miles')) else '')
    if fout:
        _HDC._wijzig(did, lambda x: x.__setitem__('autotask', {**(x.get('autotask') or {}), 'error': fout + ' Er is niets aangemaakt.'}))
        raise ApiFout(fout + ' Er is niets aangemaakt.')
    _HON_NR['n'] += 1

    def zet(x):
        x.update({k: v for k, v in ex.items() if k != 'amount'}, category=cat)
        if 'amount' in ex:
            x['amount'] = round(float(str(ex['amount']).replace(',', '.')), 2)
        x['autotask'] = {'reportId': _HON_NR['n'], 'itemId': _HON_NR['n'] + 1, 'submitted': True, 'statusLabel': 'Awaiting Approval', 'attachments': len(x.get('files') or []), 'at': time.time()}
    _HDC._wijzig(did, zet)
    return next(x for x in _HDC._lees(True) if x['id'] == did)


_HON.naar_autotask = _hon_naar
_HON.achtergrond = lambda staat: None


# ---------------------------------------------------------------- v2.116.20 bestelproces, producten op projecten, ticketacties bij projecttaken (testmodus)
from . import h_bestelproces as _HBP  # noqa: E402
from . import h_taakticket as _HTT  # noqa: E402

_V['ProjectCharges'] = [{'id': 9301, 'projectID': 61, 'name': 'HP USB-C Dock G5', 'description': 'Taak: Intune-inschrijving laptops', 'productID': 802, 'unitQuantity': 2,
                         'unitPrice': 219.0, 'datePurchased': '2026-12-03T09:00:00Z', 'isBillableToCompany': True, 'isBilled': False}]
_V_PL['ProjectCharges'] = _V_PL['TicketCharges']
_at_req_v120 = _NEP_AT.req


def _at_req_120(methode, pad, body=None):
    import re as _re
    m = _re.match(r'^/?Projects/(\d+)/Charges(?:/(\d+))?$', pad)
    if m:
        pad = 'ProjectCharges' + (f'/{m.group(2)}' if m.group(2) else '')
    if pad.strip('/').startswith('ProjectCharges'):
        delen = pad.strip('/').split('/')
        time.sleep(0.15)
        if methode == 'POST':
            _V_ID[0] += 1
            _V['ProjectCharges'].append({**body, 'id': _V_ID[0]})
            return {'itemId': _V_ID[0]}
        if methode == 'DELETE':
            _V['ProjectCharges'] = [x for x in _V['ProjectCharges'] if str(x['id']) != delen[-1]]
            return {}
    return _at_req_v120(methode, pad, body)


_NEP_AT.req = _at_req_120
_at_req_v135 = _NEP_AT.req


def _at_req_135(methode, pad, body=None):
    """v2.135: contactpersoon bij ticket 104 en losse contactpersonen en bedrijven (VPN-mail, procedure op het ticket)."""
    r = _at_req_v135(methode, pad, body)
    soort, _, nr = pad.partition('/')
    if methode == 'GET' and nr.isdigit() and soort in ('Tickets', 'Contacts', 'Companies'):
        vast = {'Tickets': {'id': int(nr), 'ticketNumber': f'T20261128.{int(nr):04d}', 'companyID': 101, 'contactID': 501, 'status': 8},
                'Contacts': next((x for x in _NEP_AT.contacten if x['id'] == int(nr)), {}),
                'Companies': {'id': int(nr), 'companyName': 'Bakkerij De Korenaar B.V.' if nr == '101' else 'Advocatenkantoor De Wit'}}[soort]
        return {**(r or {}), 'item': {**vast, **{k: v for k, v in ((r or {}).get('item') or {}).items() if v is not None}}}
    return r


_NEP_AT.req = _at_req_135
_at_req_soepel = _NEP_AT.req


def _at_req_streng(methode, pad, body=None):
    """Zelfde eisen als de echte Autotask bij aanmaken, zodat de testmodus niet groen is waar het in het echt misgaat."""
    ent, b = pad.strip('/').split('/')[0] if pad.strip('/').count('/') == 0 else '', body or {}
    if methode == 'POST' and ent:
        eis = {'TimeEntries': ('resourceID', 'hoursWorked', 'startDateTime', 'endDateTime'), 'Tickets': ('companyID', 'title', 'status', 'priority'),
               'CompanyNotes': ('actionType', 'assignedResourceID', 'companyID', 'startDateTime', 'endDateTime'),
               'ServiceCalls': ('companyID', 'startDateTime', 'endDateTime'), 'Contracts': ('companyID', 'contractName', 'contractType', 'startDate', 'endDate', 'status')}.get(ent, ())
        for veld in eis:
            if b.get(veld) in (None, ''):
                raise ApiFout(f'Autotask: Missing Required Field: {veld} on record number [1].', 500)
        if ent in ('TimeEntries', 'ServiceCalls') and str(b['endDateTime']) <= str(b['startDateTime']):
            raise ApiFout('Autotask: The endDateTime must be after the startDateTime on record number [1].', 500)
        if ent == 'TimeEntries' and (float(b['hoursWorked']) <= 0 or ((b.get('ticketID') or b.get('taskID')) and not str(b.get('summaryNotes') or '').strip())):
            raise ApiFout('Autotask: hoursWorked and summaryNotes are required for ticket and task time on record number [1].', 500)
        if ent == 'Contracts':
            x = next((r for r in _V['Companies'] if r['id'] == b['companyID']), None)
            soort = next((p['label'] for p in _V_PL['Companies']['companyType'] if x and p['value'] == x.get('companyType')), 'Customer')
            if x and (soort != 'Customer' or x.get('isActive') in (False, 0)):
                raise ApiFout('Autotask: The companyID must reference an active Customer on record number [1].', 500)
        if ent == 'Tickets' and not b.get('ticketType'):
            body = {**b, 'ticketType': 1}   # zonder soort maakt Autotask er een Service Request van
    return _at_req_soepel(methode, pad, body)


_NEP_AT.req = _at_req_streng


def _bp_project_info(at, pid, taak=None):
    p = _PR[int(pid)]
    t = next((x for x in _PR_TAKEN if x['id'] == int(taak)), None) if taak else None
    return {'id': p['id'], 'name': p['name'], 'number': p['number'], 'companyId': p.get('companyId'), 'company': p['company'],
            'taskId': t['id'] if t else None, 'taskTitle': t['title'] if t else ''}


_HBP.project_info = _bp_project_info
_TT_TICKETS: dict = {}


def _pr_taak_ticket(c, b):
    taak = int(b['taskId'])
    p = _bp_project_info(None, b['projectId'], taak)
    nieuw = taak not in _TT_TICKETS
    if nieuw:
        _TT_TICKETS[taak] = {'id': 9000 + taak, 'number': f'T20261206.{taak:04d}', 'title': f"{p['name']}: {p['taskTitle']}", 'status': 'In Progress',
                             'company': p['company'], 'companyId': p['companyId'], 'contact': '', 'contactId': None, 'kind': 'service', 'type': 'Service Request'}
        _HTT._KAART['ticket'][9000 + taak] = taak
        c.L(f"(testmodus) Werkticket voor projecttaak {p['taskTitle']} aangemaakt.")
    return {'ticket': {**_TT_TICKETS[taak], 'projectTask': {'projectId': p['id'], 'taskId': taak}}, 'created': nieuw}


API['pr.taak.ticket'] = _pr_taak_ticket
_HTT._KAART['t'] = time.time() + 10 ** 9   # testmodus: kaart niet uit GEDEELD lezen

# bestellingen voor een project(taak) en uit een offerte om het bestelproces te laten zien
_st_v120 = __import__('json').loads(_HBK.GEDEELD.lees_raw('voorraad', 0) or '{}')
_st_v120.setdefault('orders', []).extend([
    {'id': 'o8', 'at': '2026-12-03T10:00', 'by': 'Projectleider', 'brand': 'HP', 'name': 'EliteBook 840 G11 (16 GB, 512 GB)', 'qty': 4, 'note': 'Voor de oplevering',
     'productId': 801, 'projectId': 61, 'projectName': 'Migratie naar Microsoft 365', 'taskId': 702, 'taskTitle': 'Intune-inschrijving laptops',
     'company': 'Bakkerij De Korenaar B.V.', 'companyId': 101, 'source': 'project', 'status': 'besteld', 'orderedAt': '2026-12-03T11:00', 'orderedBy': 'Sales Medewerker',
     'supplier': 'Voorbeeld Distributie', 'supplierRef': 'SO-449120', 'stage': 'bevestigd', 'expected': (_dt.now() + _td(days=3)).strftime('%Y-%m-%d')},
    {'id': 'o9', 'at': '2026-12-05T15:30', 'by': 'Sales Medewerker', 'brand': '', 'name': 'Firewall voor kleine kantoren', 'qty': 1, 'note': 'Offerte OF-2026-041',
     'productId': None, 'quoteNumber': 'OF-2026-041', 'quoteLine': 'P1', 'company': 'Advocatenkantoor De Wit', 'companyId': 102, 'source': 'offerte', 'status': 'open'}])
_HBK.GEDEELD.schrijf_raw('voorraad', __import__('json').dumps(_st_v120))


def _mock_bestelstanden():
    """v2.170: van elke stand een voorbeeld (wacht op akkoord, te laat, deels binnen, nog leveren, geleverd, afwijking, geannuleerd, retour, beschadigd).
    De echte acties draaien erop: 'Geleverd aan klant' bij de dock op ticket 705 zet hem bijvoorbeeld meteen in Facturatie."""
    import json as _j

    def dag(n, tijd=''):
        return (_dt.now() + _td(days=n)).strftime('%Y-%m-%d') + (f'T{tijd}' if tijd else '')
    t705 = {'ticketId': 705, 'ticketNumber': 'T20261116.0705', 'ticketTitle': 'Printer offline', 'company': 'Installatiebedrijf Bos', 'companyId': 103}
    t703 = {'ticketId': 703, 'ticketNumber': 'T20261113.0703', 'ticketTitle': 'Wachtwoord vergeten', 'company': 'Advocatenkantoor De Wit', 'companyId': 102}
    basis = {'by': 'Beheerder Test', 'at': dag(-12, '09:10'), 'note': '', 'source': 'ticket', 'deliver': True, 'charged': False, 'responsible': 'Beheerder Test', 'responsibleKey': '30'}
    besteld = {'status': 'besteld', 'orderedAt': dag(-11, '10:00'), 'orderedBy': 'Sales Medewerker', 'supplier': 'Voorbeeld Distributie'}
    binnen = {**besteld, 'status': 'binnen', 'receivedAt': dag(-3, '11:20'), 'receivedBy': 'Servicedesk Medewerker'}
    hist = lambda *r: [{'at': dag(n, '10:00'), 'what': w, 'text': t, 'by': b} for n, w, t, b in r]  # noqa: E731
    _V['TicketCharges'] += [
        {'id': 9102, 'ticketID': 705, 'name': 'HP USB-C Dock G5', 'productID': 802, 'unitQuantity': 1, 'unitPrice': 219.0, 'datePurchased': dag(-3, '11:20:00Z'),
         'isBillableToCompany': True, 'isBilled': False},
        {'id': 9103, 'ticketID': 703, 'name': 'Logitech MX Keys Business toetsenbord', 'productID': 804, 'unitQuantity': 1, 'unitPrice': 115.0, 'datePurchased': dag(-3, '11:20:00Z'),
         'isBillableToCompany': True, 'isBilled': False}]
    vr = _j.loads(_HBK.GEDEELD.lees_raw('voorraad', 0))
    vr['orders'] += [
        {**basis, **t705, 'id': 'o31', 'brand': 'HP', 'name': 'Monitor 24 inch P24 G5', 'productId': 803, 'qty': 2, 'status': 'open', 'approval': 'wacht', 'at': dag(-1, '15:05'),
         'wanted': dag(9), 'history': hist((-1, 'aangevraagd', '', 'Beheerder Test'))},
        {**basis, **t705, **besteld, 'id': 'o32', 'brand': 'HP', 'name': 'Monitor 24 inch P24 G5', 'productId': 803, 'qty': 1, 'expected': dag(-2), 'cost': 139.0, 'poId': 1, 'poNumber': 'PO-10231',
         'history': hist((-12, 'aangevraagd', '', 'Beheerder Test'), (-11, 'besteld', 'bij Voorbeeld Distributie', 'Sales Medewerker'))},
        {**basis, **t703, **besteld, 'id': 'o33', 'brand': 'Logitech', 'name': 'MX Keys Business toetsenbord', 'productId': 804, 'qty': 1, 'partly': True, 'partOf': 'o35', 'expected': dag(4), 'cost': 79.0,
         'history': hist((-3, 'deellevering', '1 van 2 binnen; deze 1 komen nog', 'Servicedesk Medewerker'))},
        {**basis, **t705, **binnen, 'id': 'o34', 'brand': 'HP', 'name': 'USB-C Dock G5', 'productId': 802, 'qty': 1, 'charged': True, 'chargeId': 9102, 'cost': 159.0,
         'history': hist((-3, 'binnen', '1 stuks binnen', 'Servicedesk Medewerker'))},
        {**basis, **t703, **binnen, 'id': 'o35', 'brand': 'Logitech', 'name': 'MX Keys Business toetsenbord', 'productId': 804, 'qty': 1, 'charged': True, 'chargeId': 9103, 'cost': 79.0,
         'deliveredAt': dag(-2, '14:00'), 'deliveredBy': 'Beheerder Test', 'history': hist((-3, 'binnen', '1 stuks binnen', 'Servicedesk Medewerker'), (-2, 'geleverd', 'aan de klant', 'Beheerder Test'))},
        {**basis, **besteld, 'id': 'o36', 'brand': 'HP', 'name': 'USB-C Dock G5', 'productId': 802, 'qty': 2, 'status': 'binnen', 'receivedAt': dag(-1, '09:40'), 'receivedBy': 'Servicedesk Medewerker',
         'cost': 159.0, 'source': 'los', 'deviations': [{'id': 'afw1', 'kind': 'prijs', 'text': 'Inkoopprijs op factuur 2026-10299 € 171,50, op de bestelling € 159,00', 'at': dag(-1, '09:45'),
                                                         'by': 'Sales Medewerker'}]},
        {**basis, **t703, **besteld, 'id': 'o37', 'brand': 'HP', 'name': 'Monitor 24 inch P24 G5', 'productId': 803, 'qty': 1, 'status': 'geannuleerd', 'prevStatus': 'besteld', 'stoppedAt': dag(-1, '16:00'),
         'stoppedBy': 'Beheerder Test', 'stopReason': 'Klant heeft er zelf nog een', 'poId': 2, 'poNumber': 'PO-10240', 'poCheck': True},
        {**basis, **t705, **binnen, 'id': 'o38', 'brand': 'Lenovo', 'name': 'Chromebook-scherm (reparatie)', 'productId': 805, 'qty': 1, 'status': 'retour', 'prevStatus': 'binnen', 'stoppedAt': dag(-2, '13:00'),
         'stoppedBy': 'Servicedesk Medewerker', 'stopReason': 'Verkeerd model geleverd'},
        {**basis, **t705, **binnen, 'id': 'o39', 'brand': 'Lenovo', 'name': 'Chromebook-scherm (reparatie)', 'productId': 805, 'qty': 1, 'status': 'beschadigd', 'prevStatus': 'binnen', 'stoppedAt': dag(-1, '10:30'),
         'stoppedBy': 'Servicedesk Medewerker', 'stopReason': 'Scherm gebarsten bij het uitpakken',
         'deviations': [{'id': 'afw2', 'kind': 'beschadigd', 'text': 'Beschadigd: Scherm gebarsten bij het uitpakken', 'at': dag(-1, '10:30'), 'by': 'Servicedesk Medewerker'}]}]
    _HBK.GEDEELD.schrijf_raw('voorraad', _j.dumps(vr))


_mock_bestelstanden()
_meld_oud_best = API['meld.lijst']   # v2.170: te laat, afwijking en nog leveren (echte berekening op de testbestellingen)
API['meld.lijst'] = lambda c, b: (lambda r: {**r, 'items': r['items'] + _HME._voorraad('Beheerder Test')})(_meld_oud_best(c, b))


# ---------- v2.117 Management: financieel, medewerkers, klanten (nagebootste Autotask; de echte berekening draait erop) ----------
from . import h_mgcijfers as _HMC


def _mock_mgcijfers(van0, tot):
    import random
    from datetime import date as _date, timedelta as _td
    rnd = random.Random(f'{van0}{tot}')
    res = {101: ('Beheerder Test', 40), 102: ('Servicedesk Medewerker', 40), 103: ('Collega Test', 32), 104: ('Projectleider Test', 40)}
    namen = ['Bakkerij De Korenaar', 'Advocatenkantoor De Wit', 'Installatiebedrijf Bos', 'Stichting Zorgpunt', 'Adviesbureau Meijer',
             'Incassobureau Noord', 'Tandartspraktijk Zuid', 'Transport Van Dijk']
    bedrijven = {200 + i: {'id': 200 + i, 'companyName': n, 'createDate': f'20{18 + i % 7}-0{1 + i % 9}-01T00:00:00Z', 'ownerResourceID': 101 + i % 2} for i, n in enumerate(namen)}
    bedrijven[0] = {'id': 0, 'companyName': 'Justdata (intern)'}
    soorten = {'1': 'Time & Materials', '3': 'Fixed Price', '4': 'Block Hours', '7': 'Recurring Service'}
    contracten, eenheden = {}, []
    for i, cid in enumerate(sorted(c for c in bedrijven if c)):
        typ = ['7', '7', '1', '7', '4', '1', '7', '3'][i]
        contracten[900 + i] = {'id': 900 + i, 'companyID': cid, 'contractName': f"{soorten[typ]} - {bedrijven[cid]['companyName']}", 'contractType': typ,
                               'status': 1, 'startDate': '2025-01-01', 'endDate': '2027-12-31', 'isDefaultContract': True}
        if typ == '7':
            gebr = rnd.randint(8, 45)
            eenheden.append({'contractID': 900 + i, 'serviceBundleID': rnd.choice([71, 72, 73]), 'units': gebr, 'price': rnd.choice([39, 55, 79]),
                             'cost': rnd.choice([9, 14, 21]), 'startDate': '2025-01-01T00:00:00Z', 'endDate': '2027-12-31T00:00:00Z'})
            for s in range(rnd.randint(1, 3)):
                sid = rnd.choice([81, 82, 83, 84])
                eenheden.append({'contractID': 900 + i, 'serviceID': sid, 'units': rnd.randint(2, gebr), 'price': {81: 20.6, 82: 12.5, 83: 5.5, 84: 2.0}[sid],
                                 'cost': {81: 17.3, 82: 10.2, 83: 4.1, 84: 0}[sid], 'vendorCompanyID': {81: 501, 82: 501, 83: 502, 84: None}[sid],
                                 'startDate': '2025-01-01T00:00:00Z', 'endDate': '2027-12-31T00:00:00Z'})
        elif typ == '1':   # Time & Materials met een los 'Diensten'-contract voor licenties
            contracten[950 + i] = {'id': 950 + i, 'companyID': cid, 'contractName': f"Diensten - {bedrijven[cid]['companyName']}", 'contractType': '7',
                                   'status': 1, 'startDate': '2025-01-01', 'endDate': '2027-12-31', 'isDefaultContract': False}
            eenheden.append({'contractID': 950 + i, 'serviceID': 81, 'units': rnd.randint(3, 12), 'price': 20.6, 'cost': 17.3, 'vendorCompanyID': 501,
                             'startDate': '2025-01-01T00:00:00Z', 'endDate': '2027-12-31T00:00:00Z'})
    gewicht = [5, 2, 3, 6, 2, 1, 4, 2]
    klanten = sorted(c for c in bedrijven if c)
    tickets, tijd, open_, charges, mp, bi, taf = {}, [], [], [], [], [], []
    tid, teid = 50000, 700000
    d = van0
    vandaag = _date.today()
    while d < min(tot, vandaag + _td(days=1)):
        if d.weekday() < 5:
            dag_tickets = []
            for _ in range(rnd.randint(3, 8)):
                tid += 1
                cid = rnd.choices(klanten, gewicht)[0]
                af = d + _td(days=rnd.choice([0, 0, 0, 1, 1, 2, 4, 9]))
                klaar = af < vandaag and rnd.random() < 0.93
                door = rnd.choice([101, 102, 102, 103, 103, 104])
                t = {'id': tid, 'ticketNumber': f'T{d:%Y%m%d}.{tid % 10000:04d}', 'title': 'Melding', 'companyID': cid, 'contractID': 900 + klanten.index(cid),
                     'createDate': f'{d}T0{rnd.randint(7, 9)}:15:00Z', 'completedDate': f'{af}T1{rnd.randint(0, 6)}:30:00Z' if klaar else None,
                     'firstResponseDateTime': f'{d}T10:05:00Z', 'assignedResourceID': door, 'completedByResourceID': door if klaar else None,
                     'serviceLevelAgreementHasBeenMet': rnd.random() < 0.88, 'dueDateTime': f'{d + _td(days=2)}T17:00:00Z', 'priority': 2, 'status': 5 if klaar else 1}
                tickets[tid] = t
                dag_tickets.append(t)
                if not klaar:
                    open_.append(tid)
            for rid, (_, norm) in res.items():
                uren = norm / 5 * rnd.uniform(0.8, 1.02)
                while uren > 0.2:
                    h = min(uren, rnd.choice([0.25, 0.5, 0.75, 1, 1.5, 2]))
                    uren -= h
                    teid += 1
                    x = {'id': teid, 'resourceID': rid, 'hoursWorked': h, 'hoursToBill': h, 'isNonBillable': rnd.random() < 0.08, 'dateWorked': f'{d}T00:00:00Z',
                         'roleID': 1, 'ticketID': None, 'taskID': None, 'contractID': None}
                    if rnd.random() < (0.12 if rid != 104 else 0.08):
                        pass   # algemene/interne tijd
                    elif rid == 104 and rnd.random() < 0.6:
                        x['taskID'] = 8000 + rnd.randint(0, 5)
                    else:
                        t = rnd.choice(dag_tickets)
                        x['ticketID'], x['contractID'] = t['id'], t['contractID']
                    tijd.append(x)
                    if (x['ticketID'] or x['taskID']) and not x['isNonBillable'] and d < vandaag - _td(days=12) and rnd.random() < 0.85:
                        bi.append({'id': teid, 'timeEntryID': teid, 'companyID': None, 'itemDate': f'{d}T00:00:00Z', 'totalAmount': h * 90, 'ourCost': 0,
                                   'invoiceID': 1 if rnd.random() < 0.7 else None})
            if rnd.random() < 0.35:
                t = rnd.choice(dag_tickets)
                n = rnd.randint(1, 3)
                pid = rnd.choice([301, 302, 303, 304])
                prijs = {301: 1199, 302: 249, 303: 89, 304: 159}[pid]
                charges.append({'kind': 'ticket', 'ticketID': t['id'], 'name': 'Product', 'productID': pid, 'unitQuantity': n, 'unitPrice': prijs,
                                'unitCost': 0, 'isBillableToCompany': True, 'datePurchased': f'{d}T00:00:00Z'})
                charges[-1]['unitCost'] = round(prijs * {301: 0.82, 302: 0.7, 303: 0.62, 304: 1.04}[pid], 2) if pid != 303 or rnd.random() < 0.7 else 0
        if d.day == 1:
            mp.append({'contractID': 907, 'amount': 2400, 'dateDue': f'{d}T00:00:00Z', 'status': 1, 'title': 'Termijn'})
            if rnd.random() < 0.6:
                taf.append({'id': 9100 + d.month, 'projectID': 61, 'assignedResourceID': 104, 'completedDateTime': f'{d}T12:00:00Z', 'title': 'Taak'})
        d += _td(days=1)
    for x in bi:
        t = tickets.get(next((y['ticketID'] for y in tijd if y['id'] == x['timeEntryID']), None))
        x['companyID'] = t['companyID'] if t else 201
    kansen = [{'id': 1, 'title': 'Migratie naar Microsoft 365', 'companyID': 204, 'ownerResourceID': 101, 'amount': 14500, 'cost': 6000, 'probability': 60, 'status': 1,
               'kind': 'open', 'stage': 2, 'source': 1, 'createDate': f'{vandaag - _td(days=40)}T00:00:00Z', 'projectedCloseDate': f'{vandaag + _td(days=20)}T00:00:00Z'},
              {'id': 2, 'title': 'Nieuwe laptops', 'companyID': 206, 'ownerResourceID': 104, 'amount': 8200, 'cost': 6900, 'probability': 80, 'status': 1, 'kind': 'open',
               'stage': 3, 'source': 2, 'createDate': f'{vandaag - _td(days=12)}T00:00:00Z', 'projectedCloseDate': f'{vandaag - _td(days=5)}T00:00:00Z'},
              {'id': 3, 'title': 'Beveiliging op orde', 'companyID': 200, 'ownerResourceID': 101, 'amount': 6900, 'probability': 40, 'status': 1, 'kind': 'open',
               'stage': 1, 'source': 3, 'createDate': f'{vandaag - _td(days=130)}T00:00:00Z', 'projectedCloseDate': f'{vandaag + _td(days=75)}T00:00:00Z'}]
    for i in range(rnd.randint(6, 12)):
        dd = van0 + _td(days=rnd.randint(0, max(1, (min(tot, vandaag) - van0).days - 1)))
        bedrag = rnd.choice([2500, 4800, 9600, 12000])
        kansen.append({'id': 10 + i, 'title': rnd.choice(['Werkplekken vervangen', 'Full Service-contract', 'Netwerk vernieuwen', 'Back-up uitbreiden', 'Upgrade naar Extra Veilig']),
                       'companyID': rnd.choice(klanten), 'ownerResourceID': rnd.choice([101, 104]), 'amount': bedrag, 'cost': round(bedrag * rnd.uniform(0.3, 0.7)),
                       'probability': 100, 'status': 2, 'closedDate': f'{dd}T00:00:00Z', 'createDate': f'{dd - _td(days=rnd.randint(5, 70))}T00:00:00Z',
                       'stage': rnd.choice([1, 2, 3]), 'source': rnd.choice([1, 2, 3, 4]), 'kind': 'won' if rnd.random() < 0.65 else 'lost'})
    taken = {8000 + i: {'id': 8000 + i, 'projectID': 61 + i % 2, 'title': 'Taak'} for i in range(6)}
    projecten = {61: {'id': 61, 'companyID': 200, 'projectName': 'Migratie naar Microsoft 365'}, 62: {'id': 62, 'companyID': 203, 'projectName': 'Beveiliging op orde'}}
    return {'tijd': tijd, 'tickets': tickets, 'open': open_, 'taken': taken, 'projecten': projecten, 'takenAf': taf, 'charges': charges, 'mijlpalen': mp,
            'contracten': contracten, 'eenheden': eenheden, 'billing': bi, 'kansen': kansen, 'bedrijven': bedrijven,
            'blokken': [{'contractID': 904, 'hours': 40, 'hourlyRate': 95, 'datePurchased': f'{van0 + _td(days=20)}T00:00:00Z'}, {'contractID': 904, 'hours': 40, 'hourlyRate': 95, 'datePurchased': f'{tot - _td(days=40)}T00:00:00Z'}],
            'res': {k: {'name': n, 'email': '', 'norm': norm} for k, (n, norm) in res.items()}, 'echte': list(res), 'rollen': {1: 95.0},
            'contractsoort': soorten, 'i': {'tariefL1': 75.0, 'tariefL2': 127.5, 'l1': [102, 103], 'l2': [101, 104], 'l1Leads': []}, 'intern': 0, 'web': '',
            'producten': {301: {'name': 'HP EliteBook 840 G11', 'brand': 'HP', 'vendor': 503}, 302: {'name': 'Monitor 24 inch P24 G5', 'brand': 'HP', 'vendor': 503},
                          303: {'name': 'Logitech MX Keys', 'brand': 'Logitech', 'vendor': 504}, 304: {'name': 'USB-C Dock G5', 'brand': 'HP', 'vendor': 503}},
            'diensten': {81: {'name': 'Microsoft 365 Business Premium (maand-jaar)', 'vendor': 501}, 82: {'name': 'Exchange Online Plan 1 (maand-jaar)', 'vendor': 501},
                         83: {'name': 'Inky - e-mailbeveiliging', 'vendor': 502}, 84: {'name': 'Telefoon- en tabletbeheer (Intune)', 'vendor': None}},
            'bundels': {71: {'name': 'Basis'}, 72: {'name': 'Extra Veilig'}, 73: {'name': 'Extra Veilig++'}},
            'leveranciers': {501: 'Pax8', 502: 'Kaseya', 503: 'Copaco', 504: 'Bol.com zakelijk'},
            'kanslabels': {'stage': {'1': 'Kennismaking', '2': 'Offerte', '3': 'Onderhandeling'}, 'source': {'1': 'Bestaande klant', '2': 'Website', '3': 'Netwerk', '4': 'Partner'},
                           'rating': {}},
            'kansstand': {1: {'next': 'Offerte: In bewerking', 'wait': 'sales', 'offer': 'In bewerking'}, 2: {'next': 'Offerte: wacht op ondertekening', 'wait': 'klant', 'offer': 'Wacht op ondertekening'}}}


_HMC.ophalen = lambda van0, tot: (time.sleep(1.2), _mock_mgcijfers(van0, tot))[1]
_HBK.GEDEELD.schrijf_raw('management-instellingen', _json.dumps({'kostUur': 38, 'doelFact': 70}))


# ---------- v2.119: producten importeren (AI nagebootst: vaste orderbevestiging van een webshop) ----------
from . import h_productimport as _HPI


def _pi_uitlezen(inhoud):
    time.sleep(1.0)
    r = lambda merk, prod, typ, art, n, prijs, zeker=True, tw='': {'merk': merk, 'product': prod, 'type': typ, 'artikelnummer': art, 'aantal': n,
                                                                  'stukprijs': prijs, 'prijsBekend': prijs > 0, 'zeker': zeker, 'twijfel': tw}
    return {'soort': 'webshopbestelling', 'leverancier': 'Voorbeeldshop B.V.', 'documentnummer': 'WS-2026-4471', 'datum': '2026-12-06',
            'regels': [r('HP', 'USB-C Dock G5', '5TW10AA', 'VS-88120', 2, 152.5),          # bestaat (typenummer)
                       r('HP', 'Monitor 24 inch P24 G5 FHD', '', 'VS-77001', 3, 135.0),     # lijkt op 803
                       r('Ubiquiti', 'UniFi U7 Pro access point', 'U7-PRO', 'VS-55012', 4, 172.0),   # nieuw
                       r('APC', 'Back-UPS 950VA', 'BX950MI', '', 1, 0, False, 'prijs onleesbaar'),   # nieuw, prijs invullen
                       r('Ubiquiti', 'UniFi U7 Pro access point', 'U7-PRO', 'VS-55012', 1, 172.0)],  # zelfde als regel 3
            'aantalRegels': 5, 'totaalAantal': 11, 'opmerking': ''}


_HPI._uitlezen = _pi_uitlezen


# ---------- v2.121: standaard-SLA (nep-Autotask: SLA-picklist, contracten, open tickets, werktijden, feestdagen; de echte h_sla draait erop) ----------
class _NepSlaAt:
    """Eigen nep-Autotask voor h_sla, met dezelfde VOOR_POST-haak als de echte Autotask.req."""
    picklist_cache: dict = {}
    sla = [{'value': '1', 'label': 'Standard'}, {'value': '2', 'label': 'Justdata SLA 1.0'}]
    contracten = [{'id': 1, 'contractName': 'Full Service - Bakkerij De Korenaar', 'companyID': 101, 'serviceLevelAgreementID': 1, 'status': 1},
                  {'id': 2, 'contractName': 'Time & Materials - Advocatenkantoor De Wit', 'companyID': 102, 'serviceLevelAgreementID': None, 'status': 1},
                  {'id': 3, 'contractName': 'Full Service - Installatiebedrijf Bos', 'companyID': 103, 'serviceLevelAgreementID': 2, 'status': 1}]
    tickets = [{'id': 11, 'ticketNumber': 'T20261201.0001', 'serviceLevelAgreementID': 1, 'status': 1},
               {'id': 12, 'ticketNumber': 'T20261201.0002', 'serviceLevelAgreementID': None, 'status': 2},
               {'id': 13, 'ticketNumber': 'T20261201.0003', 'serviceLevelAgreementID': 2, 'status': 2}]
    locatie = {'id': 1, 'name': 'Justdata Lelystad', 'isDefault': True, 'timeZoneID': 1, 'mondayBusinessHoursStartTime': '2000-01-01T08:00:00',
               'mondayBusinessHoursEndTime': '2000-01-01T17:00:00'}
    sets: list = []
    feest: list = []

    def picklists(self, entiteit):
        if entiteit == 'Contracts':
            return {'serviceLevelAgreementID': self.sla, 'status': [{'value': '1', 'label': 'Active'}, {'value': '0', 'label': 'Inactive'}]}
        if entiteit == 'Tickets':
            return {'status': [{'value': 5, 'label': 'Complete'}]}
        if entiteit == 'InternalLocationWithBusinessHours':
            return {'timeZoneID': [{'value': '1', 'label': '(UTC) Coordinated Universal Time'}, {'value': '31', 'label': '(UTC+01:00) Amsterdam, Berlin, Bern, Rome'}]}
        return {}

    def query(self, entiteit, filters, velden=None, max_=500, limiet=2000):
        bron = {'Contracts': self.contracten, 'Tickets': self.tickets, 'InternalLocationWithBusinessHours': [self.locatie], 'HolidaySets': self.sets,
                'Holidays': self.feest}.get(entiteit, [])
        uit = bron
        for f in filters:
            if f['op'] == 'in':
                uit = [x for x in uit if x.get(f['field']) in [int(v) for v in f['value']]]
            elif f['op'] == 'notIn':
                uit = [x for x in uit if x.get(f['field']) not in [int(v) for v in f['value']]]
            elif f['op'] == 'eq':
                uit = [x for x in uit if str(x.get(f['field'])) == str(f['value'])]
        return [dict(x) for x in uit]

    def req(self, methode, pad, body=None):
        if methode == 'POST' and isinstance(body, dict):
            for haak in _HAT.VOOR_POST:
                body = haak(self, pad, body)
        bron = {'Contracts': self.contracten, 'Tickets': self.tickets, 'HolidaySets': self.sets, 'Holidays': self.feest}.get(pad)
        if methode == 'POST' and bron is not None:
            nid = 100 + len(bron)
            bron.append({**body, 'id': nid, 'status': 1})
            return {'itemId': nid}
        if methode == 'PATCH' and pad == 'InternalLocationWithBusinessHours':
            self.locatie.update(body)
            return {'itemId': body['id']}
        if methode == 'PATCH' and bron is not None:
            for x in bron:
                if x['id'] == body['id']:
                    x.update(body)
            return {'itemId': body['id']}
        if methode == 'GET' and pad.startswith('HolidaySets/'):
            return {'item': next((x for x in self.sets if str(x['id']) == pad.split('/')[1]), None)}
        return {}


_NEP_SLA_AT = _NepSlaAt()
from . import h_sla as _HSLA  # noqa: E402
_HSLA._at = lambda: _NEP_SLA_AT

# v2.122: klantenoverzicht Pax8 met verschil t.o.v. vorige maand
_P8_ABO['c1'][0]['startDate'] = '2025-03-01'
_P8_ABO['c1'][1]['startDate'] = '2026-06-10'
_P8_ABO['c1'].append({'id': 's3', 'productId': 'p-inky', 'productName': 'Inky Phish Fence', 'quantity': 15, 'billingTerm': 'Monthly',
                      'commitmentTerm': {'term': 'Monthly'}, 'price': 3.5, 'partnerCost': 2.4, 'status': 'Active', 'startDate': '2026-12-02'})
_P8_ABO['c2'] = [{'id': 's4', 'productId': 'p-bs', 'productName': 'Microsoft 365 Business Standard', 'quantity': 8, 'billingTerm': 'Annual',
                  'commitmentTerm': {'term': '1-Year', 'endDate': '2027-05-01'}, 'price': 148.2, 'partnerCost': 118.56, 'status': 'Active', 'startDate': '2026-05-01'},
                 {'id': 's5', 'productId': 'p-ex1', 'productName': 'Exchange Online (Plan 1)', 'quantity': 2, 'billingTerm': 'Monthly',
                  'commitmentTerm': {'term': 'Monthly'}, 'price': 4.8, 'partnerCost': 3.84, 'status': 'Cancelled', 'startDate': '2025-01-01', 'endDate': '2026-12-03'}]
_P8_ABO['c3'] = [{'id': 's6', 'productId': 'p-bp', 'productName': 'Microsoft 365 Business Premium', 'quantity': 5, 'billingTerm': 'Monthly',
                  'commitmentTerm': {'term': '3-Year', 'endDate': '2028-02-01'}, 'price': 21.0, 'partnerCost': 16.8, 'status': 'Active', 'startDate': '2025-02-01'},
                 {'id': 's7', 'productId': 'p-acr', 'productName': 'Acronis Cyber Protect Cloud - per workstation', 'quantity': 6, 'billingTerm': 'Monthly',
                  'commitmentTerm': {'term': 'Monthly'}, 'price': 6.0, 'partnerCost': 4.1, 'status': 'PendingCancel', 'startDate': '2024-09-01', 'endDate': '2026-12-31'}]
_RAW['pax8-maandstand'] = _json.dumps({'2026-11': {'at': '2026-11-30 17:12', 'c': {
    'c1': {'p-bp|1j|Monthly': 10, 'p-ex1|maand|Monthly': 3},
    'c2': {'p-bs|1j|Annual': 8, 'p-ex1|maand|Monthly': 2},
    'c3': {'p-bp|3j|Monthly': 5, 'p-acr|maand|Monthly': 6}}}})

# v2.122.1: zoals de echte Pax8-API: termijn in 'commitment' (geen commitmentTerm), Microsoft-SKU als JSON
_P8_ABO['c1'].append({'id': 's8', 'productId': 'p-bp', 'productName': 'Microsoft 365 Business Premium', 'quantity': 4, 'billingTerm': 'Monthly',
                      'commitment': {'term': 'Monthly'}, 'price': 26.4, 'partnerCost': 21.12, 'status': 'Active', 'startDate': '2026-10-01'})
_P8_PROD[0]['vendorSku'] = '{"productId": "CFQ7TTC0LCHC", "skuId": "0002"}'


# ---------- Vrije licenties (v2.122.4): Microsoft 365-licenties per klant zonder Graph
from . import h_licenties as _HLICV  # noqa: E402
_HLICV._ms_licenties = lambda staat, tid: {'subs': [], 'skus': [{'id': next((x['id'] for x in SKUS if x['name'] == s['name']), s['sku']), 'name': s['name'], 'part': s['part'], 'total': s['bought'], 'used': s['assigned'], 'free': s['free']}
                                                               for s in _HADMX.klant_overzicht(None, tid, '')['skus'] if s['paid']]}


# ---------- v2.125.1: testen als de administratie zonder Autotask-account (M365_ROL=administratie) ----------
if _os.environ.get('M365_ROL') == 'administratie':
    from . import h_autotask as _HA_ADM, h_declaratie as _HDC_ADM, rechten as _R_ADM

    def _geen_ik(at):
        raise ApiFout('Er is geen Autotask-medewerker gekoppeld aan deze login.')
    _HA_ADM._ik = _geen_ik
    _HDC_ADM.is_administratie = lambda staat: True
    _R_ADM.is_directie = lambda staat: False
    _R_ADM.is_beheerder = lambda staat: False
    _R_ADM._mail_hash = lambda staat: ''
    API['app.rol'] = lambda c, b: {'admin': False, 'justdata': True, 'directie': False, 'billing': True, 'administratie': True,
                                   'alleenAdministratie': True, 'sales': False, 'salesEdit': False, 'pax8Inkoop': False}
    _detail_adm = API['sd.ticket.detail']
    API['sd.ticket.detail'] = lambda c, b: {**_detail_adm(c, b), 'readOnly': True, 'me': {'id': None, 'name': 'Administratie Test'}}


# ---------- Rapport actieve medewerkers: de echte h_medewerkersrapport draait op de nep-Graph ----------
from . import h_medewerkersrapport as _HMW  # noqa: E402
_HMW._skus = lambda c: [{**SKUS[0], 'id': 'x', 'kind': 'betaald'}]
_HMW._gedeeld = lambda c: [{'mail': u['upn']} for u in _users(_dom())[2:3]]


def _mw_ctx(c):
    ns = _nep_ctx(c)
    ns.t.naam = next((k['name'] for k in KLANTEN if k['id'] == STAAT['tenant']), 'Testklant')
    return ns


API['mw.rapport'] = lambda c, b: _HMW.mw_rapport(_mw_ctx(c), b)
API['mw.keuze'] = lambda c, b: _HMW.mw_keuze(_mw_ctx(c), b)
API['mw.pdf'] = lambda c, b: _HMW.mw_pdf(_mw_ctx(c), b)

from . import h_rapport as _HRP  # noqa: E402
_HRP._openen = lambda pad: None   # testmodus: geen PDF's openen


# ---------- UniFi (nagebootst): nep-API, de echte verwerking in h_unifi draait erop ----------
from . import h_unifi as _HUN  # noqa: E402
_HUN._sleutel = lambda: 'x' * 30
_HUN._bedrijven = lambda: {101: 'Bakkerij De Korenaar B.V.', 102: 'Installatiebedrijf Bos', 103: 'Advocatenkantoor De Wit', 104: 'Justdata', 105: 'Tandarts Zuid'}
_HUN._TEMPO = 0.15
_UN_OUD = ['Tandarts Zuid', 'Kapsalon Lisa', 'Garage Noord', 'Default', 'Bloemist Oost', 'Fysio Centrum']   # oude eigen controller met sites van meerdere klanten
_UN_WIFI: dict = {}
_UN_USERS: dict = {}
_UN_NET: dict = {}
_UN_HOSTS = [('H1', 'Bakkerij De Korenaar', 'UDM Pro'), ('H2', 'Installatiebedrijf Bos', 'UCG Ultra'), ('H3', 'Advocatenkantoor De Wit', 'UDM SE'), ('H4', 'Vestiging Noord', 'UX')]


def _un_site(h, naam, gw, i):
    st = [dict(totalDevice=6, offlineDevice=0, offlineGatewayDevice=0, pendingUpdateDevice=0, wifiClient=23, wiredClient=11, guestClient=2, criticalNotification=0),
          dict(totalDevice=9, offlineDevice=1, offlineGatewayDevice=0, pendingUpdateDevice=3, wifiClient=31, wiredClient=19, guestClient=0, criticalNotification=0),
          dict(totalDevice=5, offlineDevice=0, offlineGatewayDevice=0, pendingUpdateDevice=0, wifiClient=12, wiredClient=8, guestClient=0, criticalNotification=1),
          dict(totalDevice=3, offlineDevice=0, offlineGatewayDevice=0, pendingUpdateDevice=1, wifiClient=4, wiredClient=2, guestClient=0, criticalNotification=0)][i]
    return {'siteId': f'S{i + 1}', 'hostId': h, 'meta': {'desc': 'Default', 'name': 'default', 'timezone': 'Europe/Amsterdam'},
            'statistics': {'counts': {**st, 'gatewayDevice': 1, 'wifiDevice': 3, 'wiredDevice': 2, 'wanConfiguration': 2, 'lanConfiguration': 3, 'wifiConfiguration': 2},
                           'gateway': {'shortname': gw, 'ipsMode': 'ips', 'inspectionState': 'on', 'ipsSignature': {'rulesCount': 53031}},
                           'internetIssues': [{'type': 'highLatency'}] if i == 2 else [], 'ispInfo': {'name': ['KPN', 'Ziggo', 'Odido', 'KPN'][i]},
                           'percentages': {'wanUptime': [100, 99.8, 96.4, 100][i]}}, 'permission': 'admin', 'isOwner': True}


def _un_devs(i):
    basis = [('Router', 'UDM Pro', 'ONLINE'), ('Switch kantoor', 'USW Pro 24 PoE', 'ONLINE'), ('Switch magazijn', 'USW Lite 8 PoE', 'ONLINE'),
             ('AP kantine', 'U6 Pro', 'ONLINE'), ('AP kantoor', 'U6 Lite', 'OFFLINE' if i == 1 else 'ONLINE'), ('AP buiten', 'U6 Mesh', 'ONLINE')]
    return [{'id': f'D{i}{j}', 'name': n, 'model': m, 'ipAddress': f'192.168.{i + 1}.{j + 1}', 'macAddress': f'70:a7:41:0{i}:0{j}:aa', 'state': s,
             'firmwareVersion': '4.1.13' if j else '4.0.21', 'firmwareUpdatable': i == 1 and j in (1, 3, 4), 'features': ['switching'] if 'USW' in m else ['accessPoint'] if 'U6' in m else ['gateway']}
            for j, (n, m, s) in enumerate(basis)]


def _un_req(methode, pad, key=None, params=None, body=None, timeout=40, pogingen=3):
    import re as _re
    if pad == '/v1/hosts':
        return {'data': [{'id': h, 'type': 'console', 'ipAddress': f'203.0.113.{k + 10}', 'reportedState': {'name': n, 'version': '4.1.13', 'state': 'connected'}}
                         for k, (h, n, _) in enumerate(_UN_HOSTS)] + [{'id': 'H5', 'type': 'network-server', 'ipAddress': '203.0.113.99', 'reportedState': {'name': 'Controller Justdata', 'version': '9.0.114', 'state': 'connected'}}]}
    if pad == '/v1/sites':
        oud = [{**_un_site('H5', 'x', 'USG', 3), 'siteId': f'O{q}', 'meta': {'desc': n, 'name': f'site{q}', 'timezone': 'Europe/Amsterdam'}} for q, n in enumerate(_UN_OUD)]
        for q, w in ((1, dict(offlineDevice=3, offlineGatewayDevice=1, wifiClient=0, wiredClient=0)), (3, dict(totalDevice=0, wifiClient=0, wiredClient=0, gatewayDevice=0)), (5, dict(offlineDevice=3, offlineGatewayDevice=1, wifiClient=0, wiredClient=0))):
            oud[q]['statistics']['counts'].update(w)   # uitgevallen, leeg en al langer uit
        return {'data': [_un_site(h, n, g, k) for k, (h, n, g) in enumerate(_UN_HOSTS)] + oud}
    if pad == '/v1/devices':
        return {'data': [{'hostId': h, 'hostName': n, 'devices': [{'id': d['id'], 'mac': d['macAddress'], 'name': d['name'], 'model': d['model'], 'ip': d['ipAddress'],
                                                                     'status': d['state'].lower(), 'version': d['firmwareVersion'], 'updateAvailable': '4.1.20' if d['firmwareUpdatable'] else None,
                                                                     'productLine': 'network', 'isConsole': d['name'] == 'Router'} for d in _un_devs(k)]}
                         for k, (h, n, _) in enumerate(_UN_HOSTS)]}
    m = _re.match(r'/v1/isp-metrics/(5m|1h)', pad)
    if m:
        import datetime as _dt
        n = 288 if m.group(1) == '5m' else 168
        stap = 5 if m.group(1) == '5m' else 60
        nu = _dt.datetime.utcnow()
        uit = []
        for k in range(4):
            uit.append({'siteId': f'S{k + 1}', 'hostId': _UN_HOSTS[k][0], 'periods': [{'metricTime': (nu - _dt.timedelta(minutes=stap * (n - q))).strftime('%Y-%m-%dT%H:%M:%SZ'),
                        'data': {'wan': {'avgLatency': [9, 14, 48, 11][k] + (q * 7 % 11) + (40 if k == 2 and q % 37 < 4 else 0), 'maxLatency': 90 if k == 2 else 30,
                                         'packetLoss': 1.4 if k == 2 and q % 9 == 0 else 0, 'uptime': 100 if not (k == 2 and q % 50 == 0) else 70,
                                         'downtime': 0 if not (k == 2 and q % 50 == 0) else 2, 'download_kbps': 250000, 'upload_kbps': 40000,
                                         'ispName': ['KPN', 'Ziggo', 'Odido', 'KPN'][k]}}} for q in range(n)]})
        return {'data': uit}
    if pad.startswith('/v1/connector/consoles/H5/'):
        raise ApiFout('UniFi 408: Device ID: test, Error: timeout', 408)
    mk = _re.match(r'/v1/connector/consoles/(H\d)/proxy/network/api/s/([^/]+)/(.*)', pad)
    if mk:   # klassieke Network-API (VLAN per poort)
        k = int(mk.group(1)[1]) - 1
        rest = mk.group(3)
        gebr = _UN_USERS.setdefault(k, {f'aa:bb:cc:0{k}:{q:02x}:01': {'_id': f'u{k}{q}', 'mac': f'aa:bb:cc:0{k}:{q:02x}:01', 'name': '', 'oui': 'Dell' if q % 2 else 'Apple',
                                                                    'use_fixedip': q == 4, 'fixed_ip': f'192.168.{k + 1}.104' if q == 4 else '', 'network_id': 'n1' if q == 4 else ''} for q in range(14)})
        if k == 0 and 'aa:bb:cc:00:99:01' not in gebr:
            gebr['aa:bb:cc:00:99:01'] = {'_id': 'u099', 'mac': 'aa:bb:cc:00:99:01', 'name': 'Oude laptop', 'blocked': True, 'last_ip': '192.168.1.199'}
        if methode == 'POST' and rest == 'cmd/stamgr':
            for m in body.get('macs') or [body.get('mac')]:
                if body['cmd'] in ('block-sta', 'unblock-sta'):
                    gebr.setdefault(m, {'_id': 'u' + m[-5:], 'mac': m})['blocked'] = body['cmd'] == 'block-sta'
                if body['cmd'] == 'forget-sta':
                    gebr.pop(m, None)
            return {'meta': {'rc': 'ok'}, 'data': []}
        if methode == 'POST' and rest == 'group/user':
            m = body['objects'][0]['data']['mac']
            gebr[m] = {'_id': 'u' + m[-5:], 'mac': m}
            return {'data': [{'data': [gebr[m]]}]}
        if methode == 'PUT' and rest.startswith('rest/user/'):
            u = next(x for x in gebr.values() if x['_id'] == rest.split('/')[-1])
            u.update(body)
            return {'data': [u]}
        if rest == 'rest/user':
            return {'data': list(gebr.values())}
        if rest == 'rest/networkconf':
            return {'data': [{'_id': 'n1', 'name': 'Kantoor', 'purpose': 'corporate', 'attr_no_delete': True, 'ip_subnet': f'192.168.{k + 1}.1/24'},
                             {'_id': 'n2', 'name': 'Gasten', 'purpose': 'guest', 'vlan_enabled': True, 'vlan': 20, 'ip_subnet': '10.20.0.1/24'},
                             {'_id': 'n3', 'name': 'Camera en IoT', 'purpose': 'corporate', 'vlan_enabled': True, 'vlan': 30, 'ip_subnet': '10.30.0.1/24'},
                             {'_id': 'w1', 'name': 'Internet 1', 'purpose': 'wan'}]}
        if rest == 'rest/portconf':
            return {'data': [{'_id': 'pAll', 'name': 'All', 'forward': 'all'}, {'_id': 'pCam', 'name': 'Camera', 'forward': 'native', 'native_networkconf_id': 'n3'}]}
        if rest == 'stat/device':
            uit = []
            for d in _un_devs(k):
                if 'USW' not in d['model']:
                    continue
                pt = [{'port_idx': q, 'name': f'Port {q}', 'up': bool(q % 3), 'is_uplink': q == 8,
                       **({'native_networkconf_id': 'n1', 'tagged_vlan_mgmt': 'auto'} if q in (1, 8) else
                          {'portconf_id': 'pCam'} if q in (5, 6) else
                          {'native_networkconf_id': 'n2', 'tagged_vlan_mgmt': 'block_all'} if q == 4 else
                          {'native_networkconf_id': 'n1', 'tagged_vlan_mgmt': 'custom', 'excluded_networkconf_ids': ['n2']} if q == 2 else
                          {'native_networkconf_id': 'n1', 'tagged_vlan_mgmt': 'block_all'})} for q in range(1, 9)]
                uit.append({'mac': d['macAddress'], 'name': d['name'], 'port_table': pt, 'port_overrides': [{'port_idx': 3, 'name': 'Printer receptie'}]})
            return {'data': uit}
        if rest == 'stat/sta':
            sw = _un_devs(k)[1]['macAddress']
            return {'data': [{'mac': f'aa:bb:cc:0{k}:{q:02x}:01', 'name': n, 'vlan': [None, 30, 20][q % 3] if q < 6 else None, 'network': ['Kantoor', 'Camera en IoT', 'Gasten'][q % 3],
                              'sw_mac': sw if q % 3 == 0 else None, 'sw_port': (q // 3) + 1 if q % 3 == 0 else None}
                             for q, n in enumerate(['LT-ANNA', 'Camera 1', 'Gast', 'NAS', 'Camera 2', 'Telefoon', 'Printer'])]}
        return {'data': []}
    m = _re.match(r'/v1/connector/consoles/(H\d)/network/integration/v1/(.*)', pad)
    if not m:
        raise ApiFout('404 niet gevonden', 404)
    k = int(m.group(1)[1]) - 1
    rest = m.group(2)
    if methode == 'POST':
        return {}
    mw = _re.search(r'/wifi/broadcasts/(W\d)$', rest)
    if mw:
        w = _UN_WIFI.setdefault((k, mw.group(1)), {'id': mw.group(1), 'name': 'Kantoor' if mw.group(1) == 'W1' else 'Gasten', 'enabled': True, 'type': 'STANDARD', 'hideName': False,
                                                  'clientIsolationEnabled': mw.group(1) == 'W2', 'metadata': {'origin': 'USER'},
                                                  'securityConfiguration': {'type': 'OPEN', 'radiusConfiguration': None} if (k == 2 and mw.group(1) == 'W2') else
                                                  {'type': 'WPA2_PERSONAL', 'passphrase': 'Voorbeeld-wachtwoord-1', 'pmfMode': 'OPTIONAL'}})
        if methode == 'PUT':
            assert 'id' not in body and 'metadata' not in body
            w.update(body)
        return w
    mn = _re.search(r'/networks/(N\d)$', rest)
    if mn:
        q = int(mn.group(1)[1])
        n = _UN_NET.setdefault((k, q), {'id': mn.group(1), 'name': ['Kantoor', 'Gasten', 'Camera en IoT'][q - 1], 'vlanId': [1, 20, 30][q - 1], 'enabled': True, 'default': q == 1,
                                        'management': 'GATEWAY', 'internetAccessEnabled': q != 3, 'isolationEnabled': q == 2, 'metadata': {'origin': 'USER'},
                                        'ipv4Configuration': {'hostIpAddress': f'192.168.{k + 1}.1' if q == 1 else f'10.{q}0.0.1', 'prefixLength': 24,
                                                              'dhcpConfiguration': {'mode': 'SERVER', 'ipAddressRange': {'start': f'192.168.{k + 1}.100' if q == 1 else f'10.{q}0.0.10',
                                                                                    'stop': f'192.168.{k + 1}.250' if q == 1 else f'10.{q}0.0.200'}, 'leaseTimeSeconds': 86400,
                                                                                    **({'dnsServerIpAddressesOverride': ['1.1.1.1', '9.9.9.9']} if q == 2 else {})}}})
        if methode == 'PUT':
            assert 'id' not in body
            n.update(body)
        return n
    if rest == 'sites':
        return {'data': [{'id': f'L{k}', 'internalReference': 'default', 'name': 'Default'}], 'totalCount': 1}
    devs = _un_devs(k)
    if rest.endswith('/devices'):
        return {'data': devs, 'totalCount': len(devs)}
    mm = _re.search(r'/devices/(D\d+)(/statistics/latest)?$', rest)
    if mm:
        d = next(x for x in devs if x['id'] == mm.group(1))
        if mm.group(2):
            return {'cpuUtilizationPct': 12.5, 'memoryUtilizationPct': 48.1, 'uptimeSec': 864000, 'uplink': {'rxRateBps': 1200000, 'txRateBps': 800000}} if d['state'] == 'ONLINE' else {}
        poorten = [{'idx': q, 'state': 'UP' if q % 3 else 'DOWN', 'speedMbps': 1000 if q % 3 else None, 'maxSpeedMbps': 1000, 'connector': 'RJ45',
                    'poe': {'enabled': True, 'state': 'UP' if q % 2 else 'DOWN', 'standard': '802.3at', 'type': 2}} for q in range(1, 9)] if 'USW' in d['model'] else []
        radios = [{'frequencyGHz': 2.4, 'channel': 6, 'channelWidthMHz': 20, 'wlanStandard': '802.11ax'}, {'frequencyGHz': 5, 'channel': 44, 'channelWidthMHz': 80, 'wlanStandard': '802.11ax'}] if 'U6' in d['model'] else []
        return {**d, 'interfaces': {'ports': poorten, 'radios': radios}, 'uplink': {'deviceId': devs[0]['id']} if d is not devs[0] else {}, 'adoptedAt': '2025-03-01T10:00:00Z'}
    if rest.endswith('/clients'):
        namen = ['LT-ANNA', 'LT-PIET', 'iPhone van Sanne', 'Printer begane grond', 'NAS', 'TV vergaderruimte', 'LT-KEES', 'Galaxy-S24', 'Telefoon receptie', 'Camera ingang']
        return {'data': [{'id': f'C{k}{q}', 'name': namen[q % len(namen)] + ('' if q < len(namen) else f' {q}'), 'ipAddress': f'192.168.{k + 1}.{100 + q}',
                          'macAddress': f'aa:bb:cc:0{k}:{q:02x}:01', 'type': 'WIRELESS' if q % 3 else 'WIRED', 'connectedAt': '2026-12-09T07:5%d:00Z' % (q % 10),
                          'access': {'type': 'GUEST' if q == 7 else 'DEFAULT'}, 'uplinkDeviceId': devs[3 + q % 3]['id'] if q % 3 else devs[1]['id']} for q in range(14)], 'totalCount': 14}
    if rest.endswith('/networks'):
        return {'data': [{'id': 'N1', 'name': 'Kantoor', 'vlanId': 1, 'enabled': True, 'default': True, 'management': 'GATEWAY', 'ipSubnet': f'192.168.{k + 1}.0/24'},
                         {'id': 'N2', 'name': 'Gasten', 'vlanId': 20, 'enabled': True, 'management': 'GATEWAY', 'ipSubnet': '10.20.0.0/24'},
                         {'id': 'N3', 'name': 'Camera en IoT', 'vlanId': 30, 'enabled': True, 'management': 'GATEWAY', 'ipSubnet': '10.30.0.0/24'}]}
    if rest.endswith('/wifi/broadcasts'):
        return {'data': [{'id': 'W1', 'name': 'Kantoor', 'enabled': True, 'securityConfiguration': {'type': 'WPA2_WPA3_PERSONAL'}, 'network': {'name': 'Kantoor'}, 'broadcastingFrequenciesGHz': [2.4, 5]},
                         {'id': 'W2', 'name': 'Gasten', 'enabled': True, 'securityConfiguration': {'type': 'OPEN' if k == 2 else 'WPA2_PERSONAL'}, 'network': {'name': 'Gasten'}, 'clientIsolationEnabled': True}]}
    if rest.endswith('/wans'):
        return {'data': [{'id': 'WAN1', 'name': 'Internet 1'}, {'id': 'WAN2', 'name': 'Internet 2 (4G)'}]}
    if rest.endswith('/vpn/servers'):
        return {'data': [{'id': 'V1', 'name': 'Thuiswerken', 'type': 'WIREGUARD', 'enabled': True}]} if k != 3 else {'data': []}
    if rest.endswith('/firewall/policies'):
        return {'data': [{'id': f'F{q}'} for q in range(12)]}
    return {'data': []}


_HUN._req = _un_req


# ---------- pfSense (nagebootst): de Datto-job + server-script in Python, de echte versleuteling en verwerking van h_pfsense ----------
from urllib.parse import unquote as _ontcijfer  # noqa: E402

from . import h_pfsense as _HPF  # noqa: E402
import base64  # noqa: E402
import json  # noqa: E402
import datetime as _pf_dt  # noqa: E402
from cryptography import x509 as _pf_x509  # noqa: E402
from cryptography.hazmat.primitives import hashes as _pf_h, serialization as _pf_ser  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa as _pf_rsa  # noqa: E402

_PF_SRV = _pf_rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PF_BEST: dict = {}
_PF_GEBRUIKT: set = set()
_HPF._schrijf_bestand = lambda pad, data: _PF_BEST.__setitem__(pad, data)
_HPF._lees_bestand = lambda pad: _PF_BEST.get(pad)


def _pf_backups(c, b):
    fw = _HPF._fw(str(b.get('id') or ''))
    pre = f"{_HPF.MAP}/{fw['id']}/backups/"
    return {'items': sorted([{'name': k[len(pre):-4], 'size': len(v), 'at': '2026-12-09T08:00:00Z', 'by': 'Justdata beheer'} for k, v in _PF_BEST.items() if k.startswith(pre)],
                            key=lambda x: x['name'], reverse=True)}


API['pf.backups'] = _pf_backups


def _pf_toestand():
    leases = [('192.168.10.21', '00:15:5d:0a:01:21', 'SRV-DC01', True), ('192.168.10.22', '00:15:5d:0a:01:22', 'SRV-APP01', True),
              ('192.168.10.23', '00:15:5d:0a:01:23', 'SRV-SQL01', True), ('192.168.10.150', '3c:ec:ef:11:22:33', 'idrac-host01', True),
              ('192.168.10.151', '3c:ec:ef:11:22:34', 'idrac-host02', False), ('192.168.20.101', 'b8:27:eb:44:55:66', 'nas-backup', True),
              ('192.168.10.160', '00:50:56:aa:bb:cc', 'vcenter', True)]
    return {
        'dhcp': [{'id': 'lan', 'enable': True, 'range_from': '192.168.10.100', 'range_to': '192.168.10.199', 'dnsserver': ['192.168.10.21'], 'domain': 'klant.local',
                  'staticmap': [{'id': 0, 'mac': '00:15:5d:0a:01:21', 'ipaddr': '192.168.10.21', 'hostname': 'SRV-DC01', 'descr': 'Domeincontroller'},
                                {'id': 1, 'mac': '00:15:5d:0a:01:22', 'ipaddr': '192.168.10.22', 'hostname': 'SRV-APP01', 'descr': ''}]},
                 {'id': 'opt1', 'enable': True, 'range_from': '192.168.20.100', 'range_to': '192.168.20.150', 'dnsserver': [], 'staticmap': []}],
        'leases': [{'ip': ip, 'mac': mac, 'hostname': h, 'if': 'opt1' if ip.startswith('192.168.20') else 'lan', 'starts': '2026/12/09 07:12:00', 'ends': '2026/12/09 09:12:00',
                    'online_status': 'active/online' if on else 'idle/offline', 'active_status': 'active'} for ip, mac, h, on in leases],
        'rules': [{'id': i, 'interface': [ifc], 'type': t, 'protocol': p, 'source': s, 'destination': d, 'destination_port': port, 'descr': ds, 'disabled': dis, 'tracker': 1700000000 + i, 'ipprotocol': 'inet'}
                  for i, (ifc, t, p, s, d, port, ds, dis) in enumerate([
                      ('wan', 'pass', 'tcp', 'any', 'wan:ip', '443', 'RDP Gateway (HTTPS)', False), ('wan', 'pass', 'udp', 'any', 'wan:ip', '1194', 'OpenVPN', False),
                      ('wan', 'pass', 'tcp', 'Justdata_kantoor', 'wan:ip', '8443', 'Beheer alleen vanaf Justdata', False),
                      ('lan', 'pass', 'any', 'lan', 'any', None, 'Standaard LAN naar alles', False), ('opt1', 'block', 'any', 'opt1', 'lan', None, 'Back-up-VLAN niet naar LAN', False),
                      ('opt1', 'pass', 'tcp', 'opt1', 'any', '443', 'Back-up naar cloud', False), ('lan', 'pass', 'tcp', 'lan', 'any', '25', 'Oude SMTP-relay (tijdelijk)', True)])],
        'nat': [{'id': 0, 'interface': 'wan', 'protocol': 'tcp', 'source': 'any', 'destination': 'wan:ip', 'destination_port': '443', 'target': '192.168.10.22', 'local_port': '443', 'descr': 'RDP Gateway', 'disabled': False},
                {'id': 1, 'interface': 'wan', 'protocol': 'tcp', 'source': 'any', 'destination': 'wan:ip', 'destination_port': '3389', 'target': '192.168.10.22', 'local_port': '3389', 'descr': 'RDP direct (oud)', 'disabled': True}],
        'users': [{'id': 0, 'name': 'admin', 'descr': 'System Administrator', 'scope': 'system', 'disabled': False, 'priv': ['page-all']},
                  {'id': 1, 'name': 'vpn.beheer', 'descr': 'OpenVPN Justdata', 'scope': 'user', 'disabled': False, 'cert': ['c1']},
                  {'id': 2, 'name': 'vpn.leverancier', 'descr': 'OpenVPN leverancier ERP', 'scope': 'user', 'disabled': True, 'cert': ['c2']},
                  {'id': 3, 'name': 'j.jansen', 'descr': 'Thuiswerker', 'scope': 'user', 'disabled': False, 'cert': ['c3']}],
        'services': [{'id': i, 'name': n, 'description': d, 'status': st} for i, (n, d, st) in enumerate([
            ('unbound', 'DNS Resolver', True), ('dhcpd', 'DHCP Service', True), ('openvpn', 'OpenVPN server: Thuiswerken', True), ('ntpd', 'NTP clock sync', True), ('syslogd', 'System Logger', True)])],
    }


_PF_T: dict = {}
_PF_CAKEY = _pf_rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _pf_cert(cn, dagen_geleden, dagen_geldig, ca=False):
    naam = _pf_x509.Name([_pf_x509.NameAttribute(_pf_x509.NameOID.COMMON_NAME, cn)])
    uitgever = _pf_x509.Name([_pf_x509.NameAttribute(_pf_x509.NameOID.COMMON_NAME, 'Klant-OpenVPN-CA')])
    k = _PF_CAKEY if ca else _pf_rsa.generate_private_key(public_exponent=65537, key_size=2048)
    begin = _pf_dt.datetime.now(_pf_dt.timezone.utc) - _pf_dt.timedelta(days=dagen_geleden)
    c = (_pf_x509.CertificateBuilder().subject_name(naam).issuer_name(uitgever).public_key(k.public_key()).serial_number(_pf_x509.random_serial_number())
         .not_valid_before(begin).not_valid_after(begin + _pf_dt.timedelta(days=dagen_geldig)).sign(_PF_CAKEY, _pf_h.SHA256()))
    pem = c.public_bytes(_pf_ser.Encoding.PEM)
    prv = k.private_bytes(_pf_ser.Encoding.PEM, _pf_ser.PrivateFormat.PKCS8, _pf_ser.NoEncryption())
    return base64.b64encode(pem).decode(), base64.b64encode(prv).decode()


def _pf_certs_start():
    ca_crt, ca_prv = _pf_cert('Klant-OpenVPN-CA', 2000, 3650, ca=True)
    certs = []
    for i, (cn, oud, geldig) in enumerate([('fw-klant-server', 800, 3650), ('vpn.beheer', 380, 365), ('vpn.leverancier', 700, 3650), ('j.jansen', 360, 375)]):
        crt, prv = _pf_cert(cn, oud, geldig)
        certs.append({'id': i, 'refid': f'c{i}', 'descr': cn, 'caref': 'ca1', 'type': 'server' if i == 0 else 'user', 'crt': crt, 'prv': prv})
    return [{'id': 0, 'refid': 'ca1', 'descr': 'Klant-OpenVPN-CA', 'crt': ca_crt, 'prv': ca_prv}], certs


def _pf_zoek(t, p):
    """Zoeken zoals de REST API: alle meegegeven velden moeten kloppen."""
    from urllib.parse import parse_qsl
    q = {k: v for k, v in parse_qsl(p.split('?', 1)[1]) if k != 'limit'}
    return [x for x in t['nat' if '/port_forwards' in p else 'rules'] if all(str(x.get(k) if x.get(k) is not None else 'null') == v for k, v in q.items())]


def _pf_zet(lijst, x, plek):
    if x is not None and plek is not None:
        lijst.remove(x)
        lijst.insert(plek, x)
    for n, y in enumerate(lijst):
        y['id'] = n


def _pf_fout(t, b):
    """Adrescontrole van de REST API (FilterAddressField): any, IP, netwerk, alias, interface of interface:ip."""
    import ipaddress as _ip
    for k in ('source', 'destination'):
        a = str(b.get(k) or 'any').lstrip('!')
        if a in ('any', '(self)', 'Justdata_kantoor') or a.removesuffix(':ip') in ('wan', 'lan', 'opt1', 'opt2'):
            continue
        try:
            _ip.ip_network(a, strict=False)
        except ValueError:
            return {'s': 400, 'b': json.dumps({'code': 400, 'message': f'Field `{k}` received invalid value `{a}`'}), 'e': ''}
    return None


def _pf_verwerk(fid, r):
    if fid not in _PF_T:
        _PF_T[fid] = _pf_toestand()
        _PF_T[fid]['cas'], _PF_T[fid]['certs'] = _pf_certs_start()
    t = _PF_T[fid]
    m, p, b = r['m'], r['p'], r.get('b') or {}
    ok = lambda d: {'s': 200, 'b': json.dumps({'code': 200, 'status': 'ok', 'data': d}), 'e': ''}  # noqa: E731
    if m == 'GET':
        if p.endswith('/status/system'):
            return ok({'cpu_usage': 6.2, 'mem_usage': 34, 'disk_usage': 12, 'uptime': '41 Days 03 Hours 12 Minutes', 'platform': 'pfSense', 'cpu_model': 'Intel Atom C3558', 'cpu_count': 4, 'temp_c': 48})
        if p.endswith('/system/version'):
            return ok({'version': _PF_JD.get(fid, {}).get('v', '2.7.2-RELEASE'), 'base': _PF_JD.get(fid, {}).get('v', '2.7.2').split('-')[0], 'patch': '0'})
        if p.endswith('/status/interfaces'):
            return ok([{'name': 'wan', 'descr': 'WAN', 'hwif': 'igb0', 'status': 'up', 'ipaddr': '203.0.113.20', 'subnet': 29, 'gateway': '203.0.113.17', 'macaddr': '00:08:a2:01:02:03', 'media': '1000baseT <full-duplex>', 'inerrs': 0, 'outerrs': 0},
                       {'name': 'lan', 'descr': 'LAN servers', 'hwif': 'igb1', 'status': 'up', 'ipaddr': '192.168.10.1', 'subnet': 24, 'macaddr': '00:08:a2:01:02:04', 'media': '1000baseT <full-duplex>'},
                       {'name': 'opt1', 'descr': 'BACKUP', 'hwif': 'igb1.20', 'status': 'up', 'ipaddr': '192.168.20.1', 'subnet': 24, 'vlan_tag': 20},
                       {'name': 'opt2', 'descr': 'IDRAC', 'hwif': 'igb1.30', 'status': 'down', 'ipaddr': '192.168.30.1', 'subnet': 24, 'vlan_tag': 30}])
        if p.endswith('/api/v2/interfaces'):
            return ok([{'id': 'wan', 'if': 'igb0', 'descr': 'WAN', 'enable': True, 'typev4': 'static'}, {'id': 'lan', 'if': 'igb1', 'descr': 'LAN servers', 'enable': True, 'typev4': 'static'}])
        if p.endswith('/status/gateways'):
            return ok([{'name': 'WAN_GW', 'srcip': '203.0.113.20', 'monitorip': '1.1.1.1', 'delay': '4.1ms', 'loss': '0.0%', 'status': 'online'},
                       {'name': 'WAN2_4G', 'srcip': '10.64.1.2', 'monitorip': '8.8.8.8', 'delay': '0ms', 'loss': '100.0%', 'status': 'down', 'substatus': 'highloss'}])
        if p.endswith('/interface/vlans'):
            return ok([{'if': 'igb1', 'tag': 20, 'vlanif': 'igb1.20', 'descr': 'Back-up'}, {'if': 'igb1', 'tag': 30, 'vlanif': 'igb1.30', 'descr': 'iDRAC / beheer'}])
        if p.endswith('/dhcp_server/leases'):
            return ok(t['leases'])
        if p.endswith('/services/dhcp_servers'):
            return ok(t['dhcp'])
        if '/firewall/rules?' in p or '/port_forwards?' in p:
            return ok(_pf_zoek(t, p))
        if p.endswith('/firewall/rules'):
            return ok(t['rules'])
        if p.endswith('/nat/port_forwards'):
            return ok(t['nat'])
        if p.endswith('/firewall/aliases'):
            return ok([{'name': 'Justdata_kantoor', 'type': 'host', 'address': ['198.51.100.10', '198.51.100.11'], 'descr': 'Kantoor Justdata'}])
        if p.endswith('/status/openvpn/servers'):
            return ok([{'name': 'Thuiswerken', 'port': '1194', 'mode': 'server_user', 'conns': [{'common_name': 'vpn.beheer'}]}])
        if p.endswith('/status/ipsec/sas'):
            return ok([{'con_id': 'Kantoor-Datacenter', 'remote_host': '198.51.100.50', 'state': 'ESTABLISHED', 'child_sas': [{}, {}]}])
        if '/users?name=' in p:
            return ok([x for x in t['users'] if x['name'] == _ontcijfer(p.split('name=')[1].split('&')[0])])
        if p.endswith('/users'):
            return ok(t['users'])
        if p.endswith('/system/certificates'):
            return ok(t['certs'])
        if p.endswith('/system/certificate_authorities'):
            return ok(t['cas'])
        if p.endswith('/vpn/openvpn/servers'):
            return ok([{'vpnid': 1, 'description': 'Thuiswerken', 'mode': 'server_tls_user', 'protocol': 'UDP4', 'local_port': '1194', 'interface': 'wan', 'caref': 'ca1',
                        'certref': 'c0', 'dev_mode': 'tun', 'tls_type': 'crypt', 'digest': 'SHA256', 'data_ciphers': ['AES-256-GCM', 'AES-128-GCM'],
                        'tls': base64.b64encode(b'-----BEGIN OpenVPN Static key V1-----\n' + b'0123456789abcdef' * 16 + b'\n-----END OpenVPN Static key V1-----').decode()}])
        if p.endswith('/status/services'):
            return ok(t['services'])
        return {'s': 404, 'b': json.dumps({'code': 404, 'message': 'Endpoint not found'}), 'e': ''}
    if p.endswith('/system/certificate/generate'):
        crt, prv = _pf_cert(b['dn_commonname'], 0, int(b.get('lifetime') or 3650))
        nr = len(t['certs'])
        t['certs'].append({'id': nr, 'refid': f'n{nr}', 'descr': b['descr'], 'caref': b['caref'], 'type': 'user', 'crt': crt, 'prv': prv})
        return ok({'refid': f'n{nr}', 'descr': b['descr']})
    if p.endswith('/system/certificate/renew'):
        return {'s': 404, 'b': json.dumps({'code': 404, 'message': 'Endpoint not found'}), 'e': ''}   # oudere REST API: app maakt dan een nieuw certificaat
    if p.startswith('/api/v2/services/dhcp_server/static_mapping'):
        if m == 'POST':
            d = next(x for x in t['dhcp'] if x['id'] == b['parent_id'])
            d['staticmap'].append({'id': len(d['staticmap']), 'mac': b['mac'], 'ipaddr': b['ipaddr'], 'hostname': b.get('hostname'), 'descr': b.get('descr')})
            return ok(b)
        q = dict(x.split('=') for x in p.split('?', 1)[1].split('&'))
        d = next(x for x in t['dhcp'] if x['id'] == q['parent_id'])
        d['staticmap'] = [x for x in d['staticmap'] if str(x['id']) != q['id']]
        return ok({})
    lijst = {'/api/v2/firewall/rule': 'rules', '/api/v2/firewall/nat/port_forward': 'nat', '/api/v2/user': 'users'}.get(p)
    if lijst and m == 'PATCH':
        x = next((x for x in t[lijst] if x['id'] == b.get('id')), None)
        if not x:
            return {'s': 400, 'b': json.dumps({'code': 400, 'message': 'Field `id` is required.'}), 'e': ''}
        if lijst != 'users' and (mis := _pf_fout(t, b)):
            return mis
        x.update({k: v for k, v in b.items() if k not in ('id', 'password', 'placement')})
        _pf_zet(t[lijst], x, b.get('placement'))
        return ok(x)
    if m == 'DELETE' and p.startswith(('/api/v2/users?name=', '/api/v2/system/certificates?refid=')):
        k, veld = ('users', 'name') if '/users?' in p else ('certs', 'refid')
        w = _ontcijfer(p.split(f'{veld}=')[1].split('&')[0])
        if k == 'certs' and any(w in (u.get('cert') or []) for u in t['users']):
            return {'s': 403, 'b': json.dumps({'code': 403, 'message': 'Certificate cannot be deleted because it is in use by one or more services.'}), 'e': ''}
        weg = [x for x in t[k] if x[veld] == w]
        t[k][:] = [x for x in t[k] if x not in weg]
        for i, x in enumerate(t[k]):
            x['id'] = i   # pfSense nummert opnieuw
        return ok([{'id': x['id'], veld: x[veld]} for x in weg])
    if m == 'DELETE' and ('/port_forwards?' in p or '/firewall/rules?' in p):
        weg, k = _pf_zoek(t, p), 'nat' if '/port_forwards?' in p else 'rules'
        uit_ = [dict(x) for x in weg]
        t[k][:] = [x for x in t[k] if x not in weg]
        _pf_zet(t[k], None, None)
        return ok(uit_)
    if lijst in ('nat', 'rules') and m == 'POST':
        if mis := _pf_fout(t, b):
            return mis
        x = {**{k: v for k, v in b.items() if k != 'placement'}, 'id': len(t[lijst]), 'tracker': 1800000000 + len(t[lijst])}
        t[lijst].append(x)
        _pf_zet(t[lijst], x, b.get('placement'))
        return ok({'id': x['id']})
    if lijst == 'users' and m == 'POST':
        t['users'].append({'id': len(t['users']), 'name': b['name'], 'descr': b.get('descr'), 'scope': 'user', 'disabled': False, 'cert': b.get('cert') or []})
        return ok({})
    if p.endswith('/diagnostics/command_prompt') and 'jd' in b['command']:
        return ok({'output': _pf_jd(fid, b['command'])})
    if p.endswith('/diagnostics/command_prompt'):
        return ok({'output': '<?xml version="1.0"?>\n<pfsense>\n  <version>23.9</version>\n  <system><hostname>fw-klant</hostname></system>\n</pfsense>\n'})
    if p.endswith('/apply') or p.endswith('/status/service') or p.endswith('/diagnostics/reboot'):
        return ok({})
    return {'s': 404, 'b': '{}', 'e': ''}


_PF_JD: dict = {}   # firewall -> wat het updatescript in de testmodus heeft staan


def _pf_jd(fid, c):
    """Nep-firewall voor h_pfupdate: zet bestanden echt in elkaar, controleert de vingerafdruk en speelt de update versneld na."""
    import hashlib as _hl
    import re as _re
    d = _PF_JD.setdefault(fid, {'f': {}, 'v': '2.7.2-RELEASE'})
    f = d['f']
    if m := _re.match(r"printf %s '([^']*)' >> (\S+)", c):
        f[m[2]] = f.get(m[2], '') + m[1]
        return ''
    if 'echo GEZET' in c:
        pad = _re.search(r'rm -f (\S+)\.b64', c)[1]
        data = base64.b64decode(f.pop(pad + '.b64', ''))
        if _hl.sha256(data).hexdigest() != _re.search(r'= ([0-9a-f]{64})', c)[1]:
            return ''
        f[pad] = data
        return 'GEZET'
    if c.startswith('rm -f /conf/jd/plan.json'):
        f.pop('/conf/jd/plan.json', None)
        d.pop('s', None)
        return ''
    if 'jd.php weg' in c:
        if (d.get('s') or {}).get('state') == 'gepland':
            d['s'] = {**d['s'], 'state': 'weg', 'tekst': 'Geannuleerd'}
        return json.dumps(d.get('s') or {})
    if 'jd.php plan' in c:
        p = json.loads(f['/conf/jd/plan.json'])
        d['s'] = {'id': p['id'], 'state': 'gepland' if p['at'] > time.time() else 'bezig', 'tekst': 'Gestart', 'nu': d['v'], 'ts': time.time(), 'doel': p['versie'], 'at': p['at']}
        return json.dumps(d['s'])
    if c.startswith('cat /conf/jd/stand.json'):
        s = d.get('s') or {}
        if s.get('state') in ('gepland', 'bezig') and time.time() > max(s['at'], s['ts']) + 20:
            d['v'] = s['doel'] + '-RELEASE'
            d['s'] = s = {**s, 'state': 'klaar', 'tekst': f"Bijgewerkt naar {d['v']}", 'nu': d['v']}
        return json.dumps(s)
    if 'cat /tmp/jd-kijk.json' in c:
        nu = d['v'].split('-')[0]
        return json.dumps({'ts': time.time(), 'versie': d['v'], 'repo': '2_7_2', 'rc': 0, 'nieuw': '', 'uit': 'Your system is up to date', 'vrij': 9100, 'api': '2.4_3', 'ha': False, 'carp': 0,
                           'pakketten': ['openvpn-client-export', 'RESTAPI'], 'wg': 0, 'bezig': False, 'repos': [] if nu != '2.7.2' else [
                               {'name': '2_7_2', 'descr': 'Current Stable Version (2.7.2)'}, {'name': '2_8_1', 'descr': 'Latest Stable Version (2.8.1)'}, {'name': 'devel', 'descr': 'Latest Development Snapshots (2.9.0 DEVEL)'},
                               {'name': '2_8_0', 'descr': 'Previous Stable Version (2.8.0)'}, {'name': 'plus', 'descr': 'Upgrade to pfSense Plus (25.07)'}]})
    return ''


from . import h_pfupdate as _HPU  # noqa: E402
_HPU.api_pakketten = lambda: {v: {'url': 'https://example.com/x.pkg', 'sha': ''} for v in ('2.7.2', '2.8.1')}


def _pf_uitvoer(fw, v):
    from cryptography.hazmat.primitives.asymmetric import padding as _pad
    time.sleep(1.5)   # een Datto-job duurt in het echt 30-90 s
    if v['Actie'] == 'init':
        pub = _HPF._pub_van(_PF_SRV)
        return f"JDPF-PUB:{pub['n']}|{pub['e']}|{fw.get('deviceName') or 'SRV'}"
    d = [base64.b64decode(x) for x in v['Verzoek'].split('|')]
    sl = _PF_SRV.decrypt(d[0], _pad.OAEP(mgf=_pad.MGF1(_HPF.hashes.SHA1()), algorithm=_HPF.hashes.SHA1(), label=None))
    dec = _HPF.Cipher(_HPF.algorithms.AES(sl[:32]), _HPF.modes.CBC(d[1])).decryptor()
    u = _HPF.sympad.PKCS7(128).unpadder()
    verzoek = json.loads(u.update(dec.update(d[2]) + dec.finalize()) + u.finalize())
    if verzoek['nr'] in _PF_GEBRUIKT:
        return 'FOUT: dit verzoek is al uitgevoerd.'
    _PF_GEBRUIKT.add(verzoek['nr'])
    vorig, uitk = {}, []
    import re as _re

    def vul(x):
        t = json.dumps(x)

        def rep(m):
            o = vorig.get(int(m.group(1)))
            for n in m.group(2).split('.'):
                if isinstance(o, list):
                    o = o[0] if len(o) == 1 else None
                o = (o or {}).get(n) if isinstance(o, dict) else None
            return json.dumps(o)
        return json.loads(_re.sub(r'"@@(\d+):([A-Za-z0-9_.]+)@@"', rep, t))
    for i, r in enumerate(verzoek['reqs']):
        if r.get('als') is not None and not (vorig.get(int(r['als'])) or {}).get('code', 999) < 300:
            uitk.append({'s': 0, 'b': '', 'e': 'overgeslagen'})
            continue
        x = _pf_verwerk(fw['id'], vul(r))
        try:
            vorig[i] = json.loads(x['b'])
        except ValueError:
            pass
        uitk.append(x)
    res = {'ok': True, 'server': fw.get('deviceName'), 'pin': 'AB12CD34EF56', 'err': '', 'results': uitk}
    # versleutelen voor de app: zelfde opbouw als het script (gzip + envelop)
    import gzip as _gz
    return 'JDPF-RES:\n' + _HPF._envelop(verzoek['pub'], _gz.compress(json.dumps(res).encode())) + '\nJDPF-END'


_HPF.UITVOER = _pf_uitvoer
_HPF.component = lambda vers=False: 'comp-pf'
_RAW['unifi-uit'] = json.dumps({'H5|O5': int(time.time()) - 30 * 86400, 'H5|O1': int(time.time()) - 5400})
_RAW['pfsense'] = json.dumps({'firewalls': [
    {'id': 'pf1', 'companyId': 104, 'companyName': 'Advocatenkantoor De Wit', 'name': 'pfSense serverruimte', 'address': '192.168.10.1', 'port': 8443, 'scheme': 'https',
     'deviceUid': 'd-4', 'deviceName': 'DEWIT-SRV01', 'state': 'gekoppeld', 'version': '2.7.2-RELEASE', 'linkedAt': '01-12-2026 10:00', 'pub': _HPF._pub_van(_PF_SRV), 'pin': 'AB12CD34EF56'},
    {'id': 'pf2', 'companyId': 101, 'companyName': 'Bakkerij De Korenaar B.V.', 'name': 'pfSense hosting', 'address': '10.10.0.1', 'port': 443, 'scheme': 'https',
     'deviceUid': 'd-1', 'deviceName': 'KOR-LT-001', 'state': 'sleutel', 'pub': _HPF._pub_van(_PF_SRV)},
    {'id': 'pf3', 'companyId': 101, 'companyName': 'Bakkerij De Korenaar B.V.', 'name': 'pfSense kantoor', 'address': '192.168.40.1', 'port': 443, 'scheme': 'https',
     'deviceUid': 'd-1', 'deviceName': 'KOR-DC01', 'state': 'gekoppeld', 'version': '2.7.2-RELEASE', 'linkedAt': '01-12-2026 10:00', 'pub': _HPF._pub_van(_PF_SRV), 'pin': 'AB12CD34EF57'}]})


# ---------- Netgear Orbi (nagebootst): de echte verwerking van h_orbi op een nep-Orbi; niets gaat het netwerk op ----------
from . import h_orbi as _HOB, mock_orbi as _MOB  # noqa: E402

_ORBI = {'ob1': _MOB.Orbi(), 'ob2': _MOB.Orbi()}


def _ob_uitvoer(o, device, v):
    import gzip as _gz
    import re as _re
    from cryptography.hazmat.primitives.asymmetric import padding as _pad
    time.sleep(1.5)   # een Datto-job duurt in het echt 30-90 s
    if v['Actie'] == 'init':
        pub = _HPF._pub_van(_PF_SRV)
        return f"JDPF-PUB:{pub['n']}|{pub['e']}|{device['name']}"
    if v['Actie'] == 'verbruik':
        n, e = v['Verzoek'].split('|')
        f = 1 + sum(map(ord, device['name'])) % 5
        r = {'ok': True, 'server': device['name'], 'bron': 'windows', 'down': int(f * 1.31e9), 'up': int(f * 1.1e8), 'sinds': '', 'gw': '', 'err': '',
             'apps': [{'n': 'OneDrive.exe', 'd': int(f * 7e8), 'u': int(f * 8e7)}, {'n': 'msedge.exe', 'd': int(f * 4e8), 'u': int(f * 2e7)}, {'n': 'System', 'd': int(f * 2.1e8), 'u': int(f * 1e7)}]}
        return 'JDPF-RES:\n' + _HPF._envelop({'n': n, 'e': e}, _gz.compress(json.dumps(r).encode())) + '\nJDPF-END'
    d = [base64.b64decode(x) for x in v['Verzoek'].split('|')]
    sl = _PF_SRV.decrypt(d[0], _pad.OAEP(mgf=_pad.MGF1(_HPF.hashes.SHA1()), algorithm=_HPF.hashes.SHA1(), label=None))
    dec = _HPF.Cipher(_HPF.algorithms.AES(sl[:32]), _HPF.modes.CBC(d[1])).decryptor()
    u = _HPF.sympad.PKCS7(128).unpadder()
    verzoek = json.loads(u.update(dec.update(d[2]) + dec.finalize()) + u.finalize())
    nep = _ORBI.setdefault(o['id'], _MOB.Orbi())
    res = {'ok': True, 'err': '', 'mac': '020000000001', 'basis': 'http://192.168.1.1:5000', 'results': nep.voer_uit(verzoek['reqs'])}
    if verzoek.get('k') == 'fout':   # in de testmodus: wachtwoord 'fout' = geweigerd
        res = {'ok': False, 'err': 'Het wachtwoord van de Orbi klopt niet. Er is maar een poging gedaan.', 'results': []}
    return 'JDPF-RES:\n' + _HPF._envelop(verzoek['pub'], _gz.compress(json.dumps(res).encode())) + '\nJDPF-END'


def _ob_dagen():
    from datetime import date as _d, timedelta as _tdl
    return {(_d.today() - _tdl(days=i)).isoformat(): g for i, g in enumerate([16.1, 12.22, 9.4, 3.1, 2.2, 14.8, 18.9, 20.3, 11.7, 8.8])}


_HOB.UITVOER = _ob_uitvoer
_HOB.component = lambda vers=False: 'comp-orbi'
_RAW['orbi'] = json.dumps({'orbis': [
    {'id': 'ob1', 'companyId': 101, 'companyName': 'Bakkerij De Korenaar B.V.', 'name': 'Orbi winkel', 'address': '192.168.1.1', 'deviceUid': 'd-1', 'deviceName': 'KOR-LT-001', 'limitGb': 20,
     'state': 'gekoppeld', 'model': 'RBR850', 'linkedAt': '01-12-2026 10:00', 'linkedDay': '2026-12-01', 'pub': _HPF._pub_van(_PF_SRV), 'days': _ob_dagen()}]})


# ---------- v2.129.0: schermdashboard (tv); met M365_SCHERM=1 is de testlogin het schermaccount ----------
import os as _os  # noqa: E402
from . import h_scherm as _HTV  # noqa: E402


def _tv_tickets(van, open_ook):
    d = _kpi_nep()
    tv = lambda s: _dt.fromisoformat(s.replace('Z', '+00:00')) if s else None  # noqa: E731
    lab = {'1': 'New', '5': 'Complete', '8': 'In Progress', '7': 'Waiting Customer', '12': 'Wachten op leverancier', '9': 'Planned'}
    for i, t in enumerate(d['tickets']):
        if t['status'] == 8 and i % 4 == 0:
            t['status'] = 9
    return {'nieuw': [t for t in d['tickets'] if tv(t['createDate']) >= van], 'af': [t for t in d['tickets'] if t['completedDate'] and tv(t['completedDate']) >= van],
            'open': [t for t in d['tickets'] if t['status'] != 5][-70:] if open_ook else [], 'status': lab, 'priority': {'1': 'High', '2': 'Medium', '3': 'Low', '4': 'Critical'},
            'type': {'1': 'Incident'}, 'monQueue': 3, 'l1Queue': 1, 'l2Queue': 2, 'leden': list(d['mensen']), 'mensen': {str(k): n for k, (n, _) in d['mensen'].items()}}


def _tv_planning():
    nu = _dt.now(_tz.utc)
    return [{'start': (nu + _td(hours=u)).isoformat(), 'end': (nu + _td(hours=u + 1)).isoformat(), 'done': False, 'who': [w], 'number': f'T20261209.{n:04d}'}
            for u, w, n in ((-3, 'Servicedesk C', 12), (-.4, 'Tweede Lijn A', 31), (1, 'Servicedesk D', 40), (1.5, 'Tweede Lijn B', 44))]


_HTV.ophalen_tickets, _HTV.ophalen_planning = _tv_tickets, _tv_planning
if _os.environ.get('M365_SCHERM'):
    from . import rechten as _RTV
    import hashlib as _hl
    _RTV.SCHERM = {_hl.sha256(b'beheerder@voorbeeld.nl').hexdigest()}
    _login_tv = API['auth.login']

    def _l_tv(c, b):
        r = _login_tv(c, b)
        c.staat.beheerder = {**c.staat.beheerder, 'scherm': True}
        return {**r, 'user': c.staat.beheerder}
    API['auth.login'] = _l_tv


# ---------- v2.130: vaste telefonie-werkwijze: in de testmodus voor 'Installatiebedrijf Bos' (tickets 107 en 108) ----------
def _mock_telproc():
    import hashlib
    from . import h_licenties as L, h_telproc as T
    T.KLANTEN.add(hashlib.sha256(b'installatiebedrijf').hexdigest())
    from . import h_svproc as S
    S.SERVER.add(hashlib.sha256(b'bakkerij').hexdigest())   # klant met een server: langere procedure
    T.WACHT = (0, 4, 4, 4, 30)
    daan, keer = {}, {}   # wat er in de testmodus in Microsoft 365 is gedaan; de eerste controle is het postvak er nog niet

    def merk(naam, wie):
        oud = API[naam]

        def f(c, b):
            r = oud(c, b)
            daan[T._schoon(wie(b)).lower()] = (r or {}).get('upn') or ''
            return r
        API[naam] = f
    merk('user.create', lambda b: b.get('name') or f"{b.get('given', '')} {b.get('sur', '')}")
    merk('offboard', lambda b: b.get('name') or '')

    def stand(staat, r, email=''):
        n, uit = r['naam'].lower(), r['soort'] == 'uit'
        gedaan = n in daan
        keer[n] = keer.get(n, 0) + 1 if gedaan else 0
        p = [(True, f'Account gevonden: {email or n}')] if gedaan or uit else [(False, 'Er is geen account gevonden met ' + (f'het adres {email}' if email else f"de naam {r['naam']}") + '.')]
        if uit:
            p += [(gedaan, 'Aanmelden is geblokkeerd' if gedaan else 'Aanmelden is nog niet geblokkeerd'), (gedaan, 'De licenties zijn verwijderd' if gedaan else 'Er staan nog licenties op het account')]
        elif gedaan:
            p += [(True, 'Er is een licentie toegewezen'), (keer[n] > 2, 'Het postvak en e-mailadres werken' if keer[n] > 2 else 'Het postvak bestaat nog niet. Na het toewijzen van de licentie duurt dat meestal enkele minuten')]
        return {'ok': all(x[0] for x in p), 'punten': [{'ok': a, 'tekst': t} for a, t in p], 'email': email or daan.get(n, '')}
    T.m365_stand = stand
    # v2.137.2: serveraccount uitschakelen in de testmodus; de nep-server antwoordt na 25 seconden
    srv = {}

    def uitschakelen(c, b):
        if b['sam'] not in ('s.voorbeeld', 'p.test', 'j.jansen', 'a.devries') and not b.get('zeker'):
            raise ApiFout(f"{b['sam']} staat niet in de lijst met actieve gebruikers van KOR-DC01. Kies het account uit de lijst.")
        uid = f'srvjob-{len(srv) + 1}'
        srv[uid] = time.time()
        if b.get('procRun'):
            S.server_gestart(c, str(b['procRun']), b.get('ticketId'), b['sam'], uid, 'kor-dc', 'KOR-DC01')
        return {'job': {'uid': uid, 'name': 'AD-account uitschakelen'}, 'device': 'KOR-DC01'}
    API['omg.serveruitschakelen'] = uitschakelen
    from . import h_omgevingen as O
    echt = O.omg_job
    O.omg_job = lambda c, b: {'jobs': [{'uid': j['uid'], 'done': time.time() - srv[j['uid']] > 25, 'ok': True, 'status': 'completed', 'output': 'KLAAR'} for j in b['jobs']]} if b['jobs'][0]['uid'] in srv else echt(c, b)
    S._online = lambda uid: {'name': 'KOR-DC01', 'online': True, 'seen': ''}
    L.afronden_vastleggen = lambda c, at, tid, ch: [f"+{x['qty']} {x['product']} op 'Diensten' (testmodus)" for x in ch]


_mock_telproc()


# ---------- v2.131: Windows-updates (de echte verwerking van h_winupdates/h_win11 op een nep-Graph en nep-Datto) ----------
class _WuGraph:
    """Onthoudt groepen en beleid per klant en controleert de aanvragen zoals Microsoft dat doet."""

    def __init__(self, tid):
        self.tid, self.groepen, self.beleid, self.log = tid, {}, {'quality': {}, 'feature': {}}, []
        self.configs = []

    def _pcs(self):
        n = {'t-1111': 9, 't-2222': 8, 't-3333': 5}.get(self.tid, 4)
        vers = ['10.0.26200.10248', '10.0.26200.9820', '10.0.19045.6456', '10.0.26100.9820', '10.0.26100.10248', '10.0.19045.6456', '10.0.22631.5909', '10.0.19045.6456', '10.0.26300.9901']
        uit = []
        for i in range(n):
            naam = 'KOR-PC-RECEPTIE' if self.tid == 't-1111' and i == 5 else f"{self.tid[2:4]}-LT-{i + 1:03d}"
            uit.append({'id': f'{self.tid}-m{i}', 'deviceName': naam, 'operatingSystem': 'Windows', 'osVersion': vers[i], 'userDisplayName': NAMEN[i % len(NAMEN)],
                        'lastSyncDateTime': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - (40 if i == 3 else i % 3) * 86400)),
                        'azureADDeviceId': f'{self.tid}-a{i}', 'managedDeviceOwnerType': 'personal' if i == 6 else 'company', 'manufacturer': 'Lenovo', 'model': 'ThinkPad T14'})
        return uit

    def all(self, pad):
        pad = pad.split('graph.microsoft.com/beta')[-1]
        if pad.startswith('/deviceManagement/managedDevices'):
            return self._pcs()
        if pad.startswith('/devices'):
            return [{'id': f"obj-{d['azureADDeviceId']}", 'deviceId': d['azureADDeviceId'], 'displayName': d['deviceName'], 'operatingSystem': 'Windows', 'trustType': 'AzureAd'} for d in self._pcs()]
        if pad.startswith('/subscribedSkus'):
            from .h_winupdates import PLAN
            return [{'capabilityStatus': 'Enabled', 'servicePlans': [{'servicePlanId': PLAN if self.tid != 't-2222' else 'x', 'servicePlanName': 'INTUNE_A'}]}]
        if pad.startswith('/deviceManagement/windowsUpdateCatalogItems'):
            def q(dag, naam, b):
                return {'@odata.type': '#microsoft.graph.windowsQualityUpdateCatalogItem', 'displayName': naam, 'releaseDateTime': dag + 'T18:00:00Z', 'classification': 'security',
                        'isExpeditable': True, 'productRevisions': [{'osBuild': {'buildNumber': x, 'updateBuildRevision': u}, 'knowledgeBaseArticle': {'articleId': kb}} for x, u, kb in b]}

            def f(v, eind):
                return {'@odata.type': '#microsoft.graph.windowsFeatureUpdateCatalogItem', 'displayName': v, 'version': v, 'endOfSupportDate': eind + 'T00:00:00Z'}
            return [q('2026-12-08', '2026.12 B Security Updates for Windows', [(26100, 10248, 'KB5135566'), (26200, 10248, 'KB5135566'), (26300, 10248, 'KB5135566'), (22631, 7711, 'KB5131087')]),
                    q('2026-11-10', '2026.11 B Security Updates for Windows', [(26100, 9820, 'KB5130001'), (26200, 9820, 'KB5130001'), (26300, 9820, 'KB5130001'), (22631, 7600, 'KB5130002')]),
                    f('Windows 11, version 26H2', '2029-10-09'), f('Windows 11, version 26H1', '2029-03-13'), f('Windows 11, version 25H2', '2028-10-10'), f('Windows 10, version 22H2', '2025-10-14')]
        if 'metricDevices' in pad:
            if self.tid == 't-2222' and not any(x.get('assignments') for x in self.configs):
                raise ApiFout('Endpoint analytics is not enabled', 400)
            return [{'deviceId': d['id'], 'upgradeEligibility': 'notCapable' if i == 7 else 'capable', 'tpmCheckFailed': i == 7, 'processorFamilyCheckFailed': i == 7} for i, d in enumerate(self._pcs())]
        if pad.startswith('/deviceManagement/deviceConfigurations'):
            return self.configs + ([{'@odata.type': '#microsoft.graph.windowsUpdateForBusinessConfiguration', 'displayName': 'Ring breed', 'featureUpdatesDeferralPeriodInDays': 30, 'assignments': [{'id': 'a1'}]}] if self.tid == 't-1111' else [])
        for k in ('quality', 'feature'):
            if pad.startswith(f'/deviceManagement/windows{k.title()}UpdateProfiles'):
                return list(self.beleid[k].values())
        if pad.startswith('/groups?'):
            naam = pad.split("displayName eq '")[1].split("'")[0]
            return [g for g in self.groepen.values() if g['displayName'] == naam]
        if pad.startswith('/groups/'):
            return [{'id': i} for i in self.groepen[pad.split('/')[2]]['leden']]
        return []

    def get(self, pad):
        return {'value': self.all(pad)}

    def post(self, pad, body=None):
        pad = pad.split('graph.microsoft.com/beta')[-1]
        self.log.append(('POST', pad, body))
        if pad == '/groups':
            assert body['securityEnabled'] and not body['mailEnabled'] and len(body['mailNickname']) <= 64 and ' ' not in body['mailNickname'], body
            g = {**body, 'id': f'g{len(self.groepen) + 1}', 'leden': []}
            self.groepen[g['id']] = g
            return g
        if pad.endswith('/syncDevice'):
            return {}
        if pad == '/deviceManagement/deviceConfigurations':
            if 'windowsUpdateForBusiness' in body['@odata.type']:
                assert body['automaticUpdateMode'] == 'autoInstallAtMaintenanceTime' and 0 <= body['qualityUpdatesDeferralPeriodInDays'] <= 30 and body['installationSchedule']['activeHoursStart'].endswith(':00:00.0000000'), body
            else:
                assert body['@odata.type'] == '#microsoft.graph.windowsHealthMonitoringConfiguration' and body['allowDeviceHealthMonitoring'] == 'enabled', body
            self.configs.append({**body, 'id': f'c{len(self.configs) + 1}', 'assignments': []})
            return self.configs[-1]
        if pad.startswith('/deviceManagement/deviceConfigurations/') and pad.endswith('/assign'):
            assert body['assignments'][0]['target']['@odata.type'] == '#microsoft.graph.allDevicesAssignmentTarget', body
            assert all(a['target'].get('groupId', next(iter(self.groepen), '')) in self.groepen or not a['target'].get('groupId') for a in body['assignments']), body
            next(x for x in self.configs if x['id'] == pad.split('/')[3])['assignments'] = body['assignments']
            return {}
        for k in ('quality', 'feature'):
            basis = f'/deviceManagement/windows{k.title()}UpdateProfiles'
            if pad == basis:
                if self.tid == 't-3333':
                    raise ApiFout('An error has occurred - Operation not allowed for this tenant', 400)
                assert body['@odata.type'] == f'#microsoft.graph.windows{k.title()}UpdateProfile'
                if k == 'quality':
                    u = body['expeditedUpdateSettings']
                    if u['qualityUpdateRelease'][:10] in WU_WEIGER:
                        raise ApiFout('Unknown quality update release date: ' + u['qualityUpdateRelease'][:10], 400)
                    assert u['daysUntilForcedReboot'] in (0, 1, 2) and u['qualityUpdateRelease'].endswith('T00:00:00Z')
                else:
                    assert body['featureUpdateVersion'].startswith('Windows 11, version ')
                p = {**body, 'id': f'{k}-{len(self.beleid[k]) + 1}'}
                self.beleid[k][p['id']] = p
                return p
            if pad.startswith(basis) and pad.endswith('/assign'):
                doel = body['assignments'][0]
                assert doel['target']['groupId'] in self.groepen and doel['@odata.type'].endswith('ProfileAssignment')
                self.beleid[k][pad.split('/')[3]]['groep'] = doel['target']['groupId']
                return {}
        raise ApiFout(f'onbekend pad {pad}', 404)

    def patch(self, pad, body):
        pad = pad.split('graph.microsoft.com/beta')[-1]
        self.log.append(('PATCH', pad, body))
        if pad.startswith('/groups/'):
            leden = [x.rsplit('/', 1)[1] for x in body['members@odata.bind']]
            assert len(leden) <= 20
            self.groepen[pad.split('/')[2]]['leden'] += leden
        elif pad.startswith('/deviceManagement/deviceConfigurations/'):
            next(x for x in self.configs if x['id'] == pad.split('/')[3]).update(body)
        else:
            self.beleid['quality'][pad.rsplit('/', 1)[1]].update(body)
        return {}

    def delete(self, pad):
        pad = pad.split('graph.microsoft.com/beta')[-1]
        self.log.append(('DELETE', pad, None))
        if pad.endswith('/$ref'):
            self.groepen[pad.split('/')[2]]['leden'].remove(pad.split('/')[4])
            return {}
        if pad.startswith('/deviceManagement/deviceConfigurations/'):
            self.configs.remove(next(x for x in self.configs if x['id'] == pad.split('/')[3]))
            return {}
        d = self.groepen if pad.startswith('/groups/') else self.beleid['quality' if 'Quality' in pad else 'feature']
        del d[pad.rsplit('/', 1)[1]]
        return {}


WU_WEIGER: set = set()   # updates die Intune (nog) niet versneld aanbiedt
_WU_GRAPH: dict = {}
_WU_JOBS: dict = {}
_WU_HOME = ['wu-15']   # computer met Windows Home


def _mock_winupdates():
    from types import SimpleNamespace
    from . import h_omgevingen as O, h_winupdates as W, mock_patch as PM

    def open_(staat, tid, naam):
        if tid == 't-5555':
            raise ApiFout('De GDAP-relatie bevat geen (Cloud) Application Administrator.')
        return SimpleNamespace(staat=staat, g=_WU_GRAPH.setdefault(tid, _WuGraph(tid)), t=SimpleNamespace(id=tid, naam=naam), tid=tid)
    W._open = open_
    for i, (naam, site, os_, aan, extra) in enumerate([
            ('22-LT-003', 's-n', 'Microsoft Windows 10 Pro 10.0.19045', True, {}), ('22-LT-006', 's-n', 'Microsoft Windows 10 Pro 10.0.19045', True, {}),
            ('22-LT-002', 's-n', 'Microsoft Windows 11 Pro 10.0.26200', True, {'rebootRequired': True, 'patchManagement': {'patchStatus': 'NoPolicy'}}), ('22-LT-004', 's-n', 'Microsoft Windows 11 Pro 10.0.26100', False, {}),
            ('33-LT-002', 's-t', 'Microsoft Windows 11 Pro 10.0.26200', True, {'patchManagement': {'patchStatus': 'NoPolicy'}}), ('33-LT-003', 's-t', 'Microsoft Windows 10 Pro 10.0.19045', True, {}),
            ('NOORD-SRV01', 's-n', 'Microsoft Windows Server 2022 Standard 10.0.20348', True, {'deviceType': {'category': 'Server'}, 'patchManagement': {'patchStatus': 'ApprovedPending'}}),
            ('BOS-PC-010', 's-2', 'Microsoft Windows 10 Pro 10.0.19045', True, {}), ('BOS-PC-011', 's-2', 'Microsoft Windows 10 Enterprise LTSC 10.0.19044', True, {}),
            ('11-LT-002', 's-1', 'Microsoft Windows 11 Pro 10.0.26200', True, {'patchManagement': {'patchStatus': 'FullyPatched', 'patchesNotApproved': 2}}),
            ('11-LT-009', 's-1', 'Microsoft Windows 11 Pro 10.0.26300', True, {}),
            ('66-LT-001', 's-2', 'Microsoft Windows 11 Pro 10.0.26200', True, {}), ('66-LT-002', 's-2', 'Microsoft Windows 11 Pro 10.0.26200', True, {}), ('66-LT-004', 's-2', 'Microsoft Windows 11 Pro 10.0.26100', True, {}),
            ('PC-BALIE', 's-x', 'Microsoft Windows 11 Pro 10.0.26200', True, {'patchManagement': {'patchStatus': 'NoPolicy'}}), ('PC-HOME', 's-x', 'Microsoft Windows 11 Home 10.0.26200', True, {'patchManagement': {'patchStatus': 'NoPolicy'}}),
            ('PC-MAGAZIJN', 's-x', 'Microsoft Windows 11 Pro 10.0.26200', False, {'patchManagement': {'patchStatus': 'NoPolicy'}}),
            ('SRV-KASSA', 's-x', 'Microsoft Windows Server 2022 Standard 10.0.20348', True, {'deviceType': {'category': 'Server'}, 'patchManagement': {'patchStatus': 'NoPolicy'}}), *PM.SERVERS]):
        _NEP_DEV.append({'uid': f'wu-{i}', 'hostname': naam, 'siteName': {'s-n': 'Incassobureau Noord', 's-t': 'Tandartspraktijk Smit', 's-2': 'Installatiebedrijf Bos', 's-1': 'Bakkerij De Korenaar B.V.', 's-x': 'Bloemenhuis De Roos'}[site], 'siteUid': site, 'online': aan,
                         'operatingSystem': os_, 'deviceType': {'category': 'Desktop'}, 'patchManagement': {'patchStatus': 'ApprovedPending', 'patchesApprovedPending': 3, 'patchesNotApproved': 0}, 'lastLoggedInUser': 'AzureAD\\gebruiker', **extra})
    oud = _HRMM._req
    comps = [{'uid': 'c-wu', 'name': 'Windows-update forceren', 'variables': [{'name': 'RebootHours'}]},
             {'uid': 'c-beh', 'name': 'Windows-updatebeheer', 'variables': [{'name': 'Mode'}, {'name': 'Settings'}]},
             {'uid': 'c-pb', 'name': 'Justdata Patchbeheer', 'variables': [{'name': 'Mode'}, {'name': 'When'}, {'name': 'Update'}]},
             {'uid': 'c-w11', 'name': 'Windows 11-upgrade', 'variables': [{'name': 'Mode'}, {'name': 'Version'}, {'name': 'StartAt'}]}]

    def req(methode, pad, sl=None, **kw):
        if pad.startswith('/api/v2/account/components'):
            r = oud(methode, pad, sl, **kw) or {}
            return {**r, 'components': [*(r.get('components') or []), *comps]}
        if pad.endswith('/policies/patch-management'):
            u = pad.split('/')[4]
            audit = next((d['hostname'] for d in _NEP_DEV if d['uid'] == u), '') in ('11-LT-009', '66-LT-001', '66-LT-002')
            return {'policies': [{'policyId': 1, 'policyUid': 'pol-controle' if audit else 'pol-werkplekken', 'policyName': 'Alleen controleren' if audit else 'Patchbeheer werkplekken', 'enabled': True,
                                  'schedule': {'scheduleType': 'Weekly', 'daysOfWeek': 'TUESDAY,THURSDAY', 'startDate': '2026-01-06T12:00:00', 'duration': 4},
                                  'approval': {'auditOnly': audit, 'allPatches': False}, 'rebootBehavior': {'forceReboot': False}}], 'pageDetails': {}}
        if pad.endswith('/patches'):
            naam = next((d['hostname'] for d in _NEP_DEV if d['uid'] == pad.split('/')[4]), '')
            if kw['params'].get('installStatus') == 'NOT_APPROVED':
                return {'patches': [{'title': 'Intel - Net - 12.19.2.65', 'category': ['Drivers'], 'releaseDate': '2026-10-01'}]}
            return {'patches': [{'title': '2026-12 Cumulatieve update voor Windows (KB5135566)', 'kbArticleId': '5135566', 'category': ['Security Updates'], 'releaseDate': '2026-12-08'}]
                    + ([{'title': 'Windows 11, version 25H2', 'category': ['Upgrades'], 'releaseDate': '2025-09-30'}] if naam == 'KOR-PC-RECEPTIE' else [])}
        if methode == 'PUT' and pad.endswith('/quickjob') and kw['json']['jobComponent']['componentUid'] in ('c-wu', 'c-w11', 'c-beh', 'c-pb'):
            jc = kw['json']['jobComponent']
            var = {v['name']: v['value'] for v in jc['variables']}
            assert all(var.values()) and set(var) == {v['name'] for c in comps if c['uid'] == jc['componentUid'] for v in c['variables']}, var
            uid = f'wuj-{len(_WU_JOBS) + 1}'
            _WU_JOBS[uid] = (time.time(), pad.split('/')[4], jc['componentUid'], var)
            return {'job': {'uid': uid}}
        if pad.startswith('/api/v2/job/wuj-'):
            j = _WU_JOBS[pad.split('/')[4]]
            klaar = time.time() - j[0] > 2
            if pad.endswith('/stdout'):
                if j[2] == 'c-wu':
                    return [{'stdData': 'BUILD=26200.9820\nGeinstalleerd: KB5135566\nBUILD=26200.9820\nHERSTART=ja\nKLAAR'}]
                if j[2] == 'c-pb':
                    x = next(d for d in _NEP_DEV if d['uid'] == j[1])
                    return [{'stdData': PM.uitvoer(x['hostname'], x['operatingSystem'], j[3]['Mode'], j[3]['When'], j[3]['Update'])}]
                if j[2] == 'c-beh':
                    if j[1] == _WU_HOME[0] and j[3]['Mode'] != 'uit':
                        return [{'stdData': 'FOUT: Windows Home is niet centraal te beheren. Zet deze computer over naar Windows Pro.'}]
                    return [{'stdData': 'UITGEZET\nKLAAR' if j[3]['Mode'] == 'uit' else f"INGESTELD={j[3]['Settings']}\nKLAAR"}]
                if j[3]['Mode'] == 'controle':
                    return [{'stdData': 'CONTROLE=nee: geen TPM 2.0\nKLAAR' if j[1] == 'wu-1' else 'CONTROLE=ok\nKLAAR'}]
                return [{'stdData': f"CONTROLE=ok\nGEPLAND={j[3]['StartAt']}\nKLAAR"}]
            if pad.endswith('/stderr'):
                return []
            if '/results/' in pad:
                return {'componentResults': [{'componentStatus': 'success'}], 'jobDeploymentStatus': 'success'} if klaar else {}
            return {'job': {'uid': pad.split('/')[4], 'status': 'completed' if klaar else 'active'}}
        return oud(methode, pad, sl, **kw)
    _HRMM._req = req
    O._CACHE.pop('comp', None)
    for n in _ECHT_WU:
        API[n] = _ECHT_WU[n]
    API['wu.overzicht'] = _wu_demo


from . import h_win11 as _HW11, h_winupdates as _HWU, h_wumeting as _HWM, h_wupatch as _HWP  # noqa: E402
_HWM.WACHT, _HWM.TUSSEN = 3, .3
from . import h_wulokaal as _HWL  # noqa: E402
_HWL.WACHT, _HWL.TUSSEN = 2, .1
from . import h_wubeheer as _HWB  # noqa: E402
from . import h_patchstand as _HPS  # noqa: E402
_WU_DEMO = []


def _wu_demo(c, b):
    """Overzicht met een paar maanden nep-verleden, zodat de grafieken iets laten zien."""
    r = _HWU.wu_overzicht(c, b)
    if r['ready'] and not _WU_DEMO:
        _WU_DEMO.append(1)
        from . import mock_patch as PM
        PM.verleden()
        r = _HWU.wu_overzicht(c, b)
    return r


_ECHT_WU = {'wu.pc': _HPS.pc, 'wu.klant': _HPS.klant, 'wu.controle': _HPS.controle, 'wu.server.doe': _HPS.server_doe, 'wu.terug': _HPS.terug, 'wu.ring': _HPS.ring, 'wu.beheer.vooraf': _HWB.vooraf, 'wu.beheer.vooraf.stand': _HWB.vooraf_stand, 'wu.beheer.zet': _HWB.zet, 'wu.beheer.uit': _HWB.uit, 'wu.beheer.lezen': _HWB.lezen, 'wu.beheer.nvt': _HWB.nvt, 'wu.auto': _HWM.wu_auto, 'wu.patch': _HWP.wu_patch, 'wu.componenten': _HWU.wu_componenten, 'wu.start': _HWU.wu_start, 'wu.stand': _HWU.wu_stand, 'wu.overzicht': _HWU.wu_overzicht, 'wu.script': _HWU.wu_script, 'wu.voortgang': _HWU.wu_voortgang,
            'wu.vooraf': _HWU.wu_vooraf, 'wu.forceer': _HWU.wu_forceer, 'wu.opruimen': _HWU.wu_opruimen, 'wu.w11.controle': _HW11.w11_controle, 'wu.w11.plan': _HW11.w11_plan}
_mock_winupdates()


# ---------- DrayTek (nagebootst): de echte verwerking van h_draytek op nep-routers; niets gaat het netwerk op ----------
def _mock_draytek():
    import threading as _th
    import time as _t
    from . import h_draytek as D, draytek_cli as CLI, draytek_fw as FW, draytek_web as WEB
    D._STAAT['mock'] = True
    D.OVER, D.CLAIM = .3, 0
    toe = {
        '203.0.113.10': {'model': 'Vigor2865ac', 'v': '4.5.2_STD', 'up': '212:04:10', 'bind': {'192.168.1.20': ('00-50-7f-22-33-55', 'printer')}, 'on': True, 'strikt': False},
        '203.0.113.20': {'model': 'Vigor2927', 'v': '4.5.3.1', 'up': '31:10:00', 'bind': {}, 'on': False, 'strikt': False},
        '203.0.113.30': {'model': 'Vigor2862n', 'v': '3.7.4_MDM1', 'up': '3021:00:00', 'bind': {}, 'on': False, 'strikt': False},
        '203.0.113.40': {'model': 'Vigor2136ax', 'v': '5.3.1', 'up': '90:00:00', 'bind': {}, 'on': False, 'strikt': False},
        '203.0.113.60': {'model': 'Vigor2925n', 'v': '3.9.8.6', 'up': '4100:00:00', 'bind': {}, 'on': False, 'strikt': False}}

    def antwoord(r, regel):
        if regel == 'sys version':
            return f"Router Model: {r['model']}   Version: {r['v']} English\nFirmware Build Date/Time: Mon Mar 2 2026 10:00:00\nRouter Name: DrayTek"
        if regel == 'show status':
            return (f"System Uptime:{r['up']}\nLAN Status\nPrimary DNS:8.8.8.8 Secondary DNS:1.1.1.1\nIP Address:192.168.1.1 Tx Rate:1 Rx Rate:2\n"
                    "WAN 1 Status: Connected\nEnable:Yes Line:VDSL2 Name:glas\nMode:PPPoE Up Time:200:01:02 IP:203.0.113.10 GW IP:203.0.113.1\nTX Packets:1\n"
                    "WAN 2 Status: Disconnected\nEnable:No Line:Ethernet Name:\nMode:--- Up Time:00:00:00 IP:--- GW IP:---")
        if regel == 'show lan':
            return '[V]LAN1 192.168.1.1 255.255.255.0 [V] 192.168.1.10 100 192.168.1.1\n[X]LAN2 192.168.2.1 255.255.255.0 [V] 192.168.2.10 100 192.168.2.1'
        if regel == 'srv dhcp status':
            return 'DHCP server: Running\nIndex IP Address MAC Address Leased Time HOST ID\n1 192.168.1.20 00-50-7F-22-33-55 23:10:11 printer-balie\n2 192.168.1.31 3C-EC-EF-11-22-33 10:00:00 LAPTOP-01\n3 192.168.1.32 3C-EC-EF-11-22-34 11:00:00 LAPTOP-02'
        if regel == 'ip arp status':
            return '[ARP Table]\nIP Address MAC Address Netbios Name Interface\n192.168.1.20 00-50-7F-22-33-55 printer-balie LAN1\n192.168.1.5 B8-27-EB-44-55-66 NAS01 LAN1'
        if regel == 'ip bindmac show':
            kop = f"ip bind mac function is turned {'ON' if r['on'] else 'OFF'}\nip bind mac function is {'STRICT ON' if r['strikt'] else 'STRICT OFF'}\nShow all IP Bind MAC entries.\n"
            return kop + ''.join(f'IP : {i} bind MAC : {m} Comment : {k}\n' for i, (m, k) in r['bind'].items())
        if regel == 'mngt accesslist list':
            return '%Access list :\nIndex IP address Subnet mask\n1 198.51.100.4 255.255.255.255'
        if regel == 'srv nat portmap table':
            return 'NAT Port Redirection Configuration Table:\nIndex Service Name Protocol Public Port Private IP Private Port\n1 camera 6 8080 192.168.1.5 80\n2 rdp 6 3390 192.168.1.31 3389\n3 0 0 0.0.0.0 0'
        if regel == 'show session':
            return '% Maximum Session Number: 50000\n% Maximum Session Usage: 900\n% Current Session Usage: 341'
        if regel.startswith('ip bindmac add '):
            d = regel.split()
            r['bind'][d[3]] = (d[4], d[5] if len(d) > 5 else '')
        elif regel.startswith('ip bindmac del '):
            r['bind'].pop(regel.split()[3], None)
        elif regel.startswith('ip bindmac '):
            w = regel.split()[2]
            r.update({'strikt': w == 'strict_on'} if w.startswith('strict') else {'on': w == 'on'})
        elif regel in ('sys reboot', 'exec reboot_system 0'):
            r['up'] = '0:00:40'
        elif regel != 'sys commit':
            return '% Unknown command'
        return ''

    def opdrachten(host, poort, user, ww, regels, pin='', wacht=25):
        _t.sleep(.4)
        if host not in toe:
            raise CLI.niet_bereikbaar(host, poort)
        return [antwoord(toe[host], x) for x in regels], 'SHA256:test'
    CLI.opdrachten = opdrachten
    CLI.bereikbaar = lambda host, poort, wacht=4: host in toe
    WEB.certificaat = lambda host, poort: 'SHA256:test'
    WEB.VENSTER = lambda url: None
    WEB.backup = lambda r, ww: b'nep-configuratie ' * 100

    def firmware(r, ww, fw, meld=lambda t: None):
        FW.bewaak(fw['file'], fw['data'], fw['series'], fw['version'])
        meld('Firmware versturen naar de router...')
        _t.sleep(1.5)
        toe[r['host']].update(v=fw['version'], up='0:00:40')
    WEB.firmware = firmware
    basis = 'https://www.draytek.nl/storage/test/'
    FW.lijst = lambda vers=False: [{'series': s, 'suffix': '', 'version': v, 'date': dd, 'zip': basis + z, 'notes': basis + 'notities.pdf'} for s, v, dd, z in (
        ('2865', '4.5.3.3', '2026-10-14', 'a.zip'), ('2927', '4.5.3.1', '2026-12-03', 'b.zip'), ('2862', '3.9.9.14', '2026-12-07', 'c.zip'), ('2136', '5.4.5', '2026-11-19', 'd.zip'), ('2925', '3.9.8.6', '2025-08-19', 'e.zip'))]
    from . import draytek_oud as OUD
    OUD.levensduur = lambda wacht=True: {'tabel': [{'series': s, 'suffix': '', 'status': st, 'eos': '', 'eol': e, 'new': n, 'bron': OUD.TABEL} for s, st, e, n in (
        ('2865', 'Available', '', ''), ('2927', 'Available', '', ''), ('2136', 'Available', '', ''), ('2862', 'End of Sale', '2028-05-12', 'Vigor2865 Series'))],
        'ouder': [{'series': '2925', 'suffix': '', 'status': 'End of Life', 'eos': '', 'eol': '', 'new': 'Vigor 2927 / 2927ax', 'bron': OUD.OUDER}]}
    OUD.lekken = lambda m, v, d, wacht=True: [{'id': 'CVE-2024-00001', 'score': 9.8, 'date': '2026-01-10'}] if '2925' in m else []

    def kies(modelnaam, nu, z=None):
        n, s, t = FW.nieuwste(modelnaam), FW.model(modelnaam)[0], FW.variant(nu)
        v = n['version'] + (f'_{t}' if t else '')
        return {'zip': n['zip'], 'path': 'x.all', 'file': f"v{s}_{v.replace('.', '')}.all", 'version': v, 'variant': t, 'size': 1, 'series': s}

    def haal(modelnaam, nu):
        f = kies(modelnaam, nu)
        return {**f, 'data': b'\0\0\0\0r' + FW.MERK + f"v{f['series']}".encode() + b'\0' * 6 + f['version'].encode() + b'\0' * 9}
    FW.kies, FW.haal = kies, haal
    sleutel = D.Fernet.generate_key()
    vast = {'ssh': 22, 'web': 443, 'user': 'admin', 'pinSsh': 'SHA256:test', 'pinWeb': 'SHA256:test', 'addedAt': '01-12-2026 10:00', 'pw': D.Fernet(sleutel).encrypt(b'nep').decode()}
    _RAW['draytek'] = json.dumps({'dataKey': sleutel.decode(), 'taken': [], 'modellen': {}, 'routers': [
        {'id': 'dt1', 'companyId': 104, 'companyName': 'Advocatenkantoor De Wit', 'name': 'Hoofdkantoor', 'host': '203.0.113.10', **vast},
        {'id': 'dt2', 'companyId': 101, 'companyName': 'Bakkerij De Korenaar B.V.', 'name': 'Winkel', 'host': '203.0.113.20', **vast},
        {'id': 'dt3', 'companyId': 101, 'companyName': 'Bakkerij De Korenaar B.V.', 'name': 'Bakkerij', 'host': '203.0.113.30', **vast},
        {'id': 'dt4', 'companyId': 105, 'companyName': 'Installatiebedrijf Bos', 'name': 'Magazijn', 'host': '203.0.113.40', **vast},
        {'id': 'dt5', 'companyId': 105, 'companyName': 'Installatiebedrijf Bos', 'name': 'Buitenlocatie', 'host': '203.0.113.50', **vast},
        {'id': 'dt6', 'companyId': 104, 'companyName': 'Advocatenkantoor De Wit', 'name': 'Archief', 'host': '203.0.113.60', **vast}]})
    best: dict = {}
    D._sp = lambda: (None, '')
    from . import h_declaratie as _HDEC
    echt = _HDEC._upload
    _HDEC._upload = lambda g, site, pad, data: best.__setitem__(pad, data) if pad.startswith(D.MAP) else echt(g, site, pad, data)
    API['dt.backups'] = lambda c, b: {'items': sorted(({'name': k.split('/')[-1][:-4], 'size': len(v), 'at': ''} for k, v in best.items() if f"/{b.get('id')}/" in k), key=lambda i: i['name'], reverse=True)}
    API['dt.backup.download'] = lambda c, b: {'name': str(b.get('name'))}

    def lees_alles():
        for r in D._doc()['routers']:
            try:
                with D._Bezig(r['id'], 'lezen', 'Router uitlezen...', 5):
                    D._lees(r)
            except Exception:  # noqa: BLE001
                pass
    _th.Thread(target=lees_alles, daemon=True).start()


_mock_draytek()

# v2.134: een alias die met 'bezet' begint, hoort in de testmodus al bij iemand anders
_ALIAS_GOED = API['user.alias']
API['user.alias'] = lambda c, b: {'conflict': {'alias': b['alias'], 'name': 'Petra Voorbeeld', 'kind': 'gebruiker', 'primary': True, 'next': 'petra@voorbeeld.nl', 'on': False, 'can': True, 'why': '', 'login': True}} \
    if b.get('action') == 'add' and str(b.get('alias') or '').startswith('bezet') else _ALIAS_GOED(c, b)


# ---------------------------------------------------------------- v2.137.1 vervangingsrapport en Intune-project (testmodus)
from . import h_projecttemplates_intune as _HPTI, h_vervanging as _HVV  # noqa: E402
_HPTI._klant_stand = lambda c, cid, b: _HPTI._vorm(API['std.stand'](c, {'fresh': True}), lambda: API['std.teams.stand'](c, {}))
_VV = [('KOR-LT-001', 'Intel(R) Core(TM) i5-1245U CPU @ 1.60GHz', 'Dell Inc.', 'Latitude 5430', 16, '2022-08-01', '2027-08-01'), ('KOR-PC-RECEPTIE', 'Intel(R) Core(TM) i5-9500 CPU @ 3.00GHz', 'HP', 'ProDesk 600 G5', 8, '2019-11-01', '2022-11-01'),
       ('11-LT-002', 'Intel(R) Core(TM) i5-10210U CPU @ 1.60GHz', 'LENOVO', 'ThinkPad L14', 8, '2020-09-15', '2023-09-15'), ('BOS-PC-010', 'Intel(R) Core(TM) i5-6500 CPU @ 3.20GHz', 'Hewlett-Packard', 'EliteDesk 800 G2', 4, '2016-03-01', '2019-03-01'),
       ('BOS-LT-007', 'AMD Ryzen 5 PRO 4650U with Radeon Graphics', 'LENOVO', 'ThinkPad T14', 16, '2020-10-01', '')]
_vv_req = _HRMM._req


def _nep_rmm_audit(methode, pad, sl=None, **kw):
    if not pad.startswith('/api/v2/audit/device/'):
        return _vv_req(methode, pad, sl, **kw)
    time.sleep(0.15)
    naam = next((d['hostname'] for d in _NEP_DEV if d['uid'] == pad.rsplit('/', 1)[1]), '')
    x = next((v for v in _VV if v[0] == naam), None)
    if not x:
        return {}
    return {'systemInfo': {'manufacturer': x[2], 'model': x[3], 'totalPhysicalMemory': x[4] * 1073741824}, 'processors': [{'name': x[1]}], 'bios': {'releaseDate': x[5] + 'T00:00:00Z', 'serialNumber': 'SN' + naam},
            'logicalDisks': [{'diskIdentifier': 'C:', 'size': 256 * 1073741824, 'freespace': (12 if x[4] == 4 else 90) * 1073741824}]}


_HRMM._req = _nep_rmm_audit
for _d in _NEP_DEV:
    _x = next((v for v in _VV if v[0] == _d['hostname']), None)
    if _x:
        _d.setdefault('warrantyDate', _x[6])
_HVV._uit_intune = lambda c, comp, naam: []


# ---------- Inrichting NEN 7510 / NIS2 (v2.143): de echte code op de nagebootste tenant ----------
from . import h_m365standaard as _CSTD  # noqa: E402
_CSTD_CA: list = []
_CSTD_SD = {'on': False}


def _cstd_ctx(c):
    n = _rd_ctx(c)
    n.t.cache = lambda k, fn, ttl=0, vers=False: fn()
    n.staat, n.naam, n.tid = c.staat, c.naam, c.tid
    n.klus = getattr(c, 'klus', None)
    return n


_CSTD_DOE = _CSTD._uitvoeren


def _cstd_post(c, pid, body):
    if pid:
        p = next(x for x in _CSTD_CA if x['id'] == pid)
        p.update(body)
    else:
        _CSTD_CA.append(dict(body, id=f'jd-{len(_CSTD_CA) + 1}'))


def _cstd_fix(c, k):
    _rd_apply(c, {'key': k}) if k in ('autoforward', 'attachments') else None
    if k == 'ual':
        _EXO_STAND.setdefault('_ual', True)


_CSTD._rapport = lambda c, profiel, vers: _HR._rapport(_rd_ctx(c), profiel)
_CSTD._ca_beleid = lambda c: [dict(x) for x in _CSTD_CA] + [{'displayName': 'MFA voor beheerders', 'state': 'enabled'}]
_CSTD._security_defaults = lambda c: _CSTD_SD['on']
_CSTD._gebruikers = lambda c: [{'id': u['id'], 'displayName': u['name'], 'userPrincipalName': u['upn'], 'accountEnabled': u['on']} for u in _users(_dom())] + [
    {'id': 'u-nood', 'displayName': 'Noodaccount Justdata', 'userPrincipalName': 'nood.justdata@' + _dom(), 'accountEnabled': True}][:1 if getattr(getattr(c, 'g', None), 'nood', True) else 0]
_CSTD._ca_post = _cstd_post
_CSTD._fix = lambda c, k: (time.sleep(0.4), _cstd_fix(c, k))[1]
API['cstd.stand'] = lambda c, b: (time.sleep(0.5), _CSTD.cstd_stand(_cstd_ctx(c), b))[1]
_CSTD._uitvoeren = lambda c, k, keus: (time.sleep(0.5), _CSTD_DOE(_cstd_ctx(c), k, keus))[1]
API['cstd.zet'] = lambda c, b: _CSTD.cstd_zet(_cstd_ctx(c), b)
API['cstd.aanzetten'] = lambda c, b: _CSTD.cstd_aanzetten(_cstd_ctx(c), b)


# ---------- v2.143: planning met akkoordknop (testmodus: de klant geeft na 20 s vanzelf akkoord) ----------
_PLAN_SRV: dict = {'plan': {}, 'pkl': {}}
_htd_post_oud = _HTD._post


def _htd_post_plan(body, ondertekend=True):
    a = body.get('actie')
    if a == 'pzet':
        _PLAN_SRV['plan'][f"{body['pid']}-{body['nr']}"] = dict(body['inhoud'], t=time.time())
        return {'ok': True}
    if a == 'pklaar':
        for k, v in _PLAN_SRV['plan'].items():
            if time.time() - v['t'] > 20 and k not in _PLAN_SRV['pkl'] and not v.get('klaar'):
                _PLAN_SRV['pkl'][k] = {'status': 'akkoord', 'naam': 'Contact Directie', 'tekst': '', 'at': int(time.time())}
        return {'ok': True, 'pklaar': dict(_PLAN_SRV['pkl'])}
    if a == 'pbevestigd':
        for k in body.get('pids') or []:
            _PLAN_SRV['pkl'].pop(k, None)
            if k in _PLAN_SRV['plan']:
                _PLAN_SRV['plan'][k]['klaar'] = True
        return {'ok': True}
    return _htd_post_oud(body, ondertekend)


_HTD._post = _htd_post_plan


# ---------- v2.143: afspraken in projecten (service call op een projecttaak, nep-agenda) ----------
from . import h_projectafspraak as _HPA  # noqa: E402
_V.update({'ServiceCallTasks': [], 'ServiceCallTaskResources': []})


def _hpa_post(at, pad, los, body):
    ent = 'ServiceCallTasks' if pad.endswith('/Tasks') else 'ServiceCallTaskResources'
    return _v_req('POST', f'{ent}', body).get('itemId')


def _hpa_project(at, pid):
    p = _PR.get(int(pid))
    if not p:
        raise ApiFout('Project niet gevonden.')
    return {'id': p['id'], 'name': p['name'], 'number': p.get('number') or '', 'companyId': p.get('companyId'), 'company': p.get('company') or ''}


def _hpa_taak(at, pid, tid):
    t = next((x for x in _PR_TAKEN if x['id'] == int(tid)), None)
    if not t:
        raise ApiFout('Taak niet gevonden.')
    return {'id': t['id'], 'title': t.get('title') or '', 'status': t.get('statusId')}


_HPA._post_kind = _hpa_post
_HPA._project = _hpa_project
_HPA._taak = _hpa_taak
_HPA._tijd_na = lambda at, tid, datum: False
_HPA._registreer()


# ---- v2.145: Security & Compliance (gevoeligheidslabels) nagebootst
from . import h_labelsm365 as _HLAB  # noqa: E402


class _NepIpps:
    """v2.161.11: zo streng als Security & Compliance bij een klant (logboek 18-12): hashtabel alleen als GenericHashTable, geen
    'Enabled = False' zonder tekst, alleen bestaande parameters, 'already published' bij dubbel toevoegen."""
    anker = ''   # het echte venster zet hier de X-AnchorMailbox
    labels: dict = {'vertrouwelijk': {'Name': 'Vertrouwelijk', 'DisplayName': 'Vertrouwelijk', 'Guid': 'g-oud-1', 'Priority': 2, 'Settings': ['[color, #c87800]'],
                                      'ContentType': 'File, Email', 'LabelActions': []}}
    beleid: dict = {}
    PARAMS = {'Name', 'Identity', 'DisplayName', 'Tooltip', 'Comment', 'AdvancedSettings', 'ContentType', 'Priority', 'EncryptionEnabled', 'EncryptionProtectionType',
              'EncryptionRightsDefinitions', 'EncryptionContentExpiredOnDateInDaysOrNever', 'EncryptionOfflineAccessDays', 'SiteAndGroupProtectionEnabled',
              'SiteAndGroupProtectionPrivacy', 'SiteAndGroupProtectionAllowAccessToGuestUsers'} | {f'ApplyContentMarking{k}{v}' for k in ('Footer', 'Header')
                                                                                                 for v in ('Enabled', 'Text', 'FontSize', 'FontColor', 'Alignment')}

    @staticmethod
    def _ht(v, naam):
        if not (isinstance(v, dict) and v.get('@odata.type') == '#Exchange.GenericHashTable'):
            raise ApiFout(f"Cannot process argument transformation on parameter '{naam}'. Cannot convert value to type PswsHashtable.")
        return {k: w for k, w in v.items() if not k.startswith('@')}

    def _lab(self, ident):
        return next((x for x in self.labels.values() if ident in (x['Guid'], x['Name'], x['DisplayName'])), None)

    def _acties(self, x):
        import json as _j
        uit = [_j.dumps({'Type': 'applycontentmarking', 'SubType': sub, 'Settings': [{'Key': 'text', 'Value': x[f'_{pre}']}]})
               for pre, sub in (('Footer', 'footer'), ('Header', 'header')) if x.get(f'_{pre}')]
        if x.get('_enc'):
            uit.append(_j.dumps({'Type': 'encrypt', 'SubType': None, 'Settings': [{'Key': 'rightsdefinitions', 'Value': _j.dumps(
                [{'Identity': d.split(':')[0], 'Rights': d.split(':')[1]} for d in x['_enc'].split(';')])}]}))
        if x.get('_pg'):
            uit.append(_j.dumps({'Type': 'protectgroup', 'SubType': None, 'Settings': [{'Key': 'privacy', 'Value': x['_pg'][0]},
                                                                                     {'Key': 'allowaccesstoguestusers', 'Value': str(x['_pg'][1]).lower()}]}))
        # zoals Microsoft: wat uit staat blijft als actie met disabled = true
        uit += [_j.dumps({'Type': t, 'SubType': sub, 'Settings': [{'Key': 'disabled', 'Value': 'true'}]})
                for t, sub, aan in (('encrypt', None, x.get('_enc')), ('protectgroup', None, x.get('_pg')),
                                    ('applycontentmarking', 'footer', x.get('_Footer')), ('applycontentmarking', 'header', x.get('_Header'))) if not aan]
        x['LabelActions'] = uit

    def run(self, cmdlet, **p):
        import uuid as _u
        p.pop('_timeout', None)
        if cmdlet == 'Get-Label':
            if p.get('Identity'):
                x = self._lab(p['Identity'])
                if not x:
                    raise ApiFout("The operation couldn't be performed because object couldn't be found (ManagementObjectNotFound).")
                return [dict(x)]
            return [dict(x) for x in self.labels.values()]
        if cmdlet in ('New-Label', 'Set-Label'):
            onbekend = set(p) - self.PARAMS
            if onbekend:
                raise ApiFout('Parameter set cannot be resolved using the specified named parameters. Invalid cmdlet parameters specified. ' + ', '.join(sorted(onbekend)))
            x = self._lab(p['Identity']) if cmdlet == 'Set-Label' else None
            if cmdlet == 'Set-Label' and not x:
                raise ApiFout("The operation couldn't be performed because object couldn't be found (ManagementObjectNotFound).")
            if cmdlet == 'New-Label':
                if p['Name'].lower() in self.labels:
                    raise ApiFout(f"Label {p['Name']} already exists.")
                x = {'Name': p['Name'], 'DisplayName': p.get('DisplayName') or p['Name'], 'Guid': 'g-' + _u.uuid4().hex[:8], 'Priority': len(self.labels),
                     'ContentType': 'File, Email', 'Settings': []}
            nieuw = dict(x)
            if 'AdvancedSettings' in p:
                kl = self._ht(p['AdvancedSettings'], 'AdvancedSettings').get('color')
                nieuw['Settings'] = [y for y in nieuw.get('Settings') or [] if not y.startswith('[color')] + ([f'[color, {kl}]'] if kl else [])
            for pre in ('Footer', 'Header'):
                if f'ApplyContentMarking{pre}Enabled' in p:
                    if p[f'ApplyContentMarking{pre}Enabled']:
                        if not (p.get(f'ApplyContentMarking{pre}Text') or nieuw.get(f'_{pre}')):
                            raise ApiFout('The text can not be empty.')
                        nieuw[f'_{pre}'] = p.get(f'ApplyContentMarking{pre}Text') or nieuw.get(f'_{pre}')
                    else:
                        if not (p.get(f'ApplyContentMarking{pre}Text') or nieuw.get(f'_{pre}')):
                            raise ApiFout('The text can not be empty.')
                        nieuw[f'_{pre}'] = ''
                elif p.get(f'ApplyContentMarking{pre}Text') and nieuw.get(f'_{pre}'):
                    nieuw[f'_{pre}'] = p[f'ApplyContentMarking{pre}Text']
            if 'EncryptionEnabled' in p:
                nieuw['_enc'] = p.get('EncryptionRightsDefinitions') or nieuw.get('_enc') if p['EncryptionEnabled'] else ''
            if p.get('SiteAndGroupProtectionEnabled'):
                nieuw['_pg'] = (p.get('SiteAndGroupProtectionPrivacy') or 'Unspecified', p.get('SiteAndGroupProtectionAllowAccessToGuestUsers', True))
            for k in ('DisplayName', 'Tooltip', 'Comment', 'ContentType'):
                if k in p:
                    nieuw[k] = p[k]
            if 'Priority' in p:
                rest = sorted((y for y in self.labels.values() if y['Guid'] != nieuw['Guid']), key=lambda y: y.get('Priority', 99))
                rest.insert(min(int(p['Priority']), len(rest)), nieuw)
                for i, y in enumerate(rest):
                    y['Priority'] = i
            if 'site' not in str(nieuw.get('ContentType')).lower():
                nieuw['_pg'] = None
            self._acties(nieuw)
            self.labels[nieuw['Name'].lower()] = nieuw
            return [dict(nieuw)]
        if cmdlet == 'Remove-Label':
            x = self._lab(p['Identity'])
            if x and any(x['Name'] in b['Labels'] for b in self.beleid.values()):
                raise ApiFout(f"The label {x['Name']} is published in a policy and can't be removed.")
            if x:   # zoals Microsoft: blijft eerst nog zichtbaar met Mode PendingDeletion
                x['Mode'] = 'PendingDeletion'
            return []
        if cmdlet == 'Get-LabelPolicy':
            if p.get('Identity'):
                if p['Identity'] not in self.beleid:
                    raise ApiFout("The operation couldn't be performed because object couldn't be found (ManagementObjectNotFound).")
                return [dict(self.beleid[p['Identity']])]
            return [dict(b) for b in self.beleid.values()]
        if cmdlet == 'New-LabelPolicy':
            if 'Settings' in p or 'AdvancedSettings' in p:
                raise ApiFout("Cannot process argument transformation on parameter 'Settings'.")
            self.beleid[p['Name']] = {'Name': p['Name'], 'Labels': [self._lab(n)['Name'] for n in p.get('Labels') or []], 'Settings': [], 'AdvancedSettings': []}
            return [dict(self.beleid[p['Name']])]
        if cmdlet == 'Set-LabelPolicy':
            b = self.beleid[p['Identity']]
            for n in p.get('AddLabels') or []:
                if self._lab(n)['Name'] in b['Labels']:
                    raise ApiFout(f"The labels '{n}' already published.")
                b['Labels'].append(self._lab(n)['Name'])
            for n in p.get('RemoveLabels') or []:
                b['Labels'] = [y for y in b['Labels'] if y != (self._lab(n) or {}).get('Name', n)]
            for k in ('Settings', 'AdvancedSettings'):
                if k in p:
                    d = self._ht(p[k], k)
                    oud = {y.strip('[]').split(', ')[0]: y for y in b[k]}
                    oud.update({kk.lower(): f'[{kk.lower()}, {vv}]' for kk, vv in d.items()})
                    b[k] = list(oud.values())
            return [dict(b)]
        if cmdlet == 'Remove-LabelPolicy':
            if p['Identity'] not in self.beleid:
                raise ApiFout("The operation couldn't be performed because object couldn't be found (ManagementObjectNotFound).")
            self.beleid[p['Identity']]['Mode'] = 'PendingDeletion'   # zoals Microsoft: nog even zichtbaar
            return []
        raise ApiFout(f'Nep: onbekend cmdlet {cmdlet}')


_NEP_IPPS = _NepIpps()
_HLAB._ipps = lambda c: _NEP_IPPS
_HLAB._domeinen = lambda c: [_dom(), _dom().split('.')[0] + '.onmicrosoft.com']   # testklant: domeinen voor versleuteling


# ---- v2.146: printers (status, printserver via Datto, uitrol via Intune) nagebootst
from . import h_printbeheer as _HPB  # noqa: E402

_PG_U1, _PG_U2, _PG_D1, _PG_D2 = ('7e57a000-0000-4000-8000-0000000000a1', '7e57a000-0000-4000-8000-0000000000a2',
                                  '7e57a000-0000-4000-8000-0000000000d1', '7e57a000-0000-4000-8000-0000000000d2')
_PRB = {'groups': [{'id': '7e57a000-0000-4000-8000-000000000001', 'name': 'Printers - Receptie', 'kind': 'users', 'count': 2, 'members': [_PG_U1, _PG_U2]},
                  {'id': '7e57a000-0000-4000-8000-000000000002', 'name': 'Printers - Magazijn pc', 'kind': 'devices', 'count': 1, 'members': [_PG_D1]},
                  # v2.161.2: twee lege kopieen met dezelfde naam (zoals na de oude Graph-fout), om 'dubbele opruimen' te testen
                  {'id': '7e57a000-0000-4000-8000-0000000000e1', 'name': 'Printers - Receptie', 'kind': 'users', 'count': 0, 'members': []},
                  {'id': '7e57a000-0000-4000-8000-0000000000e2', 'name': 'Printers - Receptie', 'kind': 'users', 'count': 0, 'members': []}],
       'pol': [], 'scr': [], 'srv': None, 'jobs': {}, 'n': 0}
_PB_SRV_UIT = '\n'.join([
    'PSRV|{"host":"SRV-PRINT01","spooler":"Running","spoolerStart":"Automatic","connector":"Running","connectorName":"Print Connector Service","spoolFiles":3,"spoolOld":2,"diskFreeGb":41.5,"uptimeH":312.4,"os":"Windows Server 2022 Standard"}',
    'PPRN|{"name":"Magazijn Zebra","share":"Magazijn labels","shared":true,"driver":"ZDesigner ZD420-203dpi ZPL","driverVersion":"8.6.4","driverType":"v3","port":"IP_192.168.10.41","ip":"192.168.10.41","ping":true,"tcp":true,"tcpPort":9100,"status":"Normal","location":"Magazijn","comment":"","jobs":0,"jobsProblem":0}',
    'PPRN|{"name":"HP Kantoor 1","share":"HP-Kantoor-1","shared":true,"driver":"HP Universal Printing PCL 6","driverVersion":"7.3.0","driverType":"v3","port":"IP_192.168.10.31","ip":"192.168.10.31","ping":true,"tcp":true,"tcpPort":9100,"status":"Normal","location":"Kantoor","comment":"","jobs":1,"jobsProblem":0}',
    'PPRN|{"name":"HP Kantoor 2","share":"HP-Kantoor-2","shared":true,"driver":"HP Universal Printing PCL 6","driverVersion":"7.3.0","driverType":"v3","port":"IP_192.168.10.32","ip":"192.168.10.32","ping":false,"tcp":false,"tcpPort":null,"status":"Offline","location":"Kantoor","comment":"","jobs":2,"jobsProblem":2}',
    'PPRN|{"name":"HP Directie","share":"HP-Directie","shared":true,"driver":"HP Universal Printing PCL 6","driverVersion":"7.3.0","driverType":"v3","port":"IP_192.168.10.33","ip":"192.168.10.33","ping":true,"tcp":true,"tcpPort":9100,"status":"Paused","location":"Directie","comment":"","jobs":0,"jobsProblem":0}',
    'PPRN|{"name":"Labelprinter groot 1","share":"Label-Groot-1","shared":true,"driver":"Brady BBP85","driverVersion":"2.1","driverType":"v3","port":"IP_192.168.10.51","ip":"192.168.10.51","ping":true,"tcp":true,"tcpPort":9100,"status":"Normal","location":"Productie","comment":"","jobs":0,"jobsProblem":0}',
    'PPRN|{"name":"Labelprinter groot 2","share":"Label-Groot-2","shared":true,"driver":"Brady BBP85","driverVersion":"2.1","driverType":"v3","port":"IP_192.168.10.52","ip":"192.168.10.52","ping":true,"tcp":false,"tcpPort":null,"status":"Normal","location":"Productie","comment":"","jobs":0,"jobsProblem":0}',
    'PJOB|{"printer":"HP Kantoor 2","id":12,"document":"Factuur 2026-118.pdf","user":"magazijn","status":"Error, Printing","minutes":47,"pages":2,"size":81234}',
    'PEVT|{"time":"2026-12-12 08:14","id":372,"level":"Error","message":"The document Factuur 2026-118.pdf, owned by magazijn, failed to print on printer HP Kantoor 2."}',
    'KLAAR'])
_HPB._connector_info = lambda c: ({'pr3': ['cn1']}, {'cn1': '2026-12-12T00:00:00Z'})
_HPB._uitrol_lezen = lambda c: ([dict(x) for x in _PRB['pol']], [dict(x) for x in _PRB['scr']])
_HPB._groepen_lezen = lambda c: [{k: g[k] for k in ('id', 'name', 'kind')} | {'count': len(g['members'])} for g in _PRB['groups']]
_HPB._groep_leden = lambda c, gid: [{'id': m, 'name': f'Lid {m}', 'upn': '', 'type': 'user'} for m in next(g for g in _PRB['groups'] if g['id'] == gid)['members']]


def _pb_groep_maken(c, naam, soort):
    _PRB['n'] += 1
    g = {'id': f"7e57a000-0000-4000-8000-{_PRB['n']:012d}", 'name': naam, 'kind': soort, 'count': 0, 'members': [], 'nieuw': time.time()}
    _PRB['groups'].append(g)
    return {k: g[k] for k in ('id', 'name', 'kind', 'count')}


def _pb_lid(c, gid, oid, erbij):
    g = next((x for x in _PRB['groups'] if x['id'] == gid), None)
    if g is None or (erbij and time.time() - g.get('nieuw', 0) < 1.5 and not g.get('gezien')):
        if g is not None:
            g['gezien'] = True   # nagebootst: een net gemaakte groep is de eerste seconden nog niet overal bekend (replicatie)
        raise ApiFout(f"Resource '{gid}' does not exist or one of its queried reference-property objects are not present.", 404)
    if erbij and oid not in g['members']:
        g['members'].append(oid)
    if not erbij and oid in g['members']:
        g['members'].remove(oid)


def _pb_beleid(c, naam, waarden, groepen, bestaand):
    x = next((p for p in _PRB['pol'] if p['id'] == bestaand), None)
    if not x:
        x = {'id': f"pol{len(_PRB['pol']) + 1}", 'name': naam, 'groups': [], 'values': waarden}
        _PRB['pol'].append(x)
    x['groups'] = list(groepen)
    return x['id']


def _pb_script(c, naam, inhoud, als, groepen, bestaand):
    x = next((p for p in _PRB['scr'] if p['id'] == bestaand), None)
    if not x:
        x = {'id': f"scr{len(_PRB['scr']) + 1}", 'name': naam, 'runAs': als, 'groups': []}
        _PRB['scr'].append(x)
    x.update(groups=list(groepen), content=inhoud)
    return x['id']


def _pb_job(device_uid, naam, comp_re, comp_naam, var):
    if any(v in (None, '') for v in (var or {}).values()):   # Datto RMM weigert een lege variabele
        raise ApiFout('Datto RMM 400: (testmodus) lege variabele', 400)
    _PRB['n'] += 1
    uid = f"job{_PRB['n']}"
    _PRB['jobs'][uid] = {'start': time.time(), 'comp': comp_naam, 'var': var}
    return {'uid': uid, 'name': naam}


def _pb_resultaat(uid, dev):
    j = _PRB['jobs'].get(uid) or {}
    if time.time() - j.get('start', 0) < 2:
        return {'status': 'active', 'ok': None, 'output': ''}
    if j.get('comp') == 'Printserver controle':
        return {'status': 'completed', 'ok': True, 'output': _PB_SRV_UIT}
    v = j.get('var') or {}
    return {'status': 'completed', 'ok': True, 'output': f"OK {v.get('Actie') or 'klaar'} uitgevoerd {v.get('Printer') or v.get('Pad') or ''} (testmodus)"}


_HPB._groep_maken = _pb_groep_maken
_HPB._lid = _pb_lid
_HPB._beleid_zet = _pb_beleid
_HPB._script_zet = _pb_script
_HPB._datto_job = _pb_job
_HPB._datto_resultaat = _pb_resultaat
_HPB._datto_apparaten = lambda: [{'uid': 'dsrv', 'name': 'SRV-PRINT01', 'site': 'Bakkerij De Korenaar', 'siteUid': 'site1', 'online': True, 'os': 'Windows Server 2022', 'type': 'Server'},
                                 {'uid': 'dpc1', 'user': 'KORENAAR\\receptie', 'name': 'PC-RECEPTIE', 'site': 'Bakkerij De Korenaar', 'siteUid': 'site1', 'online': True, 'os': 'Windows 11', 'type': 'Desktop'},
                                 {'uid': 'dpc2', 'user': 'KORENAAR\\kantoor', 'name': 'PC-KANTOOR-01', 'site': 'Bakkerij De Korenaar', 'siteUid': 'site1', 'online': True, 'os': 'Windows 11', 'type': 'Desktop'},
                                 {'uid': 'dpc3', 'name': 'LT-NIEUW-07', 'site': 'Bakkerij De Korenaar', 'siteUid': 'site1', 'online': True, 'os': 'Windows 11', 'type': 'Laptop'},
                                 {'uid': 'dpc4', 'user': 'KORENAAR\\magazijn', 'name': 'PC-MAGAZIJN', 'site': 'Bakkerij De Korenaar', 'siteUid': 'site1', 'online': False, 'os': 'Windows 10', 'type': 'Desktop'}]
_PB_INV = {
    'dpc1': ['PINV|{"name":"HP Kantoor 1","kind":"ip","ip":"192.168.10.31","port":"IP_192.168.10.31","path":"","driver":"HP Universal Printing PCL 6","driverVersion":"7.3.0.25919","manufacturer":"HP","inf":"hpcu270u.inf","shared":false,"location":"Kantoor","default":true,"scope":"computer","user":""}',
             r'PINV|{"name":"\\\\SRV-PRINT01\\Label-Groot-1","kind":"share","ip":"","port":"","path":"\\\\SRV-PRINT01\\Label-Groot-1","driver":"Brady BBP85","driverVersion":"","manufacturer":"","inf":"","shared":false,"location":"","default":false,"scope":"user","user":"KORENAAR\\receptie"}',
             'PCMP|{"host":"PC-RECEPTIE","os":"Windows 11 Pro","build":"26100","user":"KORENAAR\\receptie"}', 'KLAAR'],
    'dpc2': ['PINV|{"name":"HP Kantoor","kind":"ip","ip":"192.168.10.31","port":"IP_192.168.10.31","path":"","driver":"HP Universal Printing PCL 6","driverVersion":"7.2.0.25780","manufacturer":"HP","inf":"hpcu270u.inf","shared":false,"location":"Kantoor","default":false,"scope":"computer","user":""}',
             'PINV|{"name":"Zebra ZD420","kind":"ip","ip":"192.168.10.41","port":"IP_192.168.10.41","path":"","driver":"ZDesigner ZD420-203dpi ZPL","driverVersion":"8.6.4.0","manufacturer":"Zebra","inf":"zdesigner.inf","shared":false,"location":"","default":true,"scope":"computer","user":""}',
             'PINV|{"name":"HP DeskJet USB","kind":"usb","ip":"","port":"USB001","path":"","driver":"HP DeskJet 2700 series","driverVersion":"","manufacturer":"HP","inf":"","shared":false,"location":"","default":false,"scope":"computer","user":""}',
             'PCMP|{"host":"PC-KANTOOR-01","os":"Windows 11 Pro","build":"26100","user":"KORENAAR\\kantoor"}', 'KLAAR'],
    'dpc3': ['PCMP|{"host":"LT-NIEUW-07","os":"Windows 11 Pro","build":"26100","user":""}', 'KLAAR'],
}
_pb_res_oud = _pb_resultaat


def _pb_resultaat2(uid, dev):
    j = _PRB['jobs'].get(uid) or {}
    if j.get('comp') == 'Printers inventaris' and time.time() - j.get('start', 0) >= 2:
        return {'status': 'completed', 'ok': True, 'output': '\n'.join(_PB_INV.get(dev, ['KLAAR']))}
    if j.get('comp') == 'Printer installeren' and time.time() - j.get('start', 0) >= 2:
        import base64 as _b64
        lijst = json.loads(_b64.b64decode((j.get('var') or {}).get('Printers') or 'W10=').decode())
        return {'status': 'completed', 'ok': True, 'output': '\n'.join(f"OK {x['name']} geinstalleerd (testmodus)" if x.get('kind') == 'share' or x.get('driverUrl') or x.get('driver', '').startswith('HP')
                                                                      else f"FOUT {x['name']}: driver '{x.get('driver')}' staat niet op deze computer en er is geen downloadlink ingesteld" for x in lijst)}
    return _pb_res_oud(uid, dev)


_HPB._datto_resultaat = _pb_resultaat2
_PG_KAND = {'devices': [{'id': _PG_D1, 'name': 'PC-MAGAZIJN', 'sub': '10.0.26100'}, {'id': _PG_D2, 'name': 'PC-RECEPTIE', 'sub': '10.0.26100'}],
            'users': [{'id': _PG_U1, 'name': 'Medewerker Receptie', 'sub': 'receptie@voorbeeld.test'}, {'id': _PG_U2, 'name': 'Medewerker Magazijn', 'sub': 'magazijn@voorbeeld.test'}]}
_HPB._kandidaten = lambda c, soort: [dict(x) for x in _PG_KAND[soort]]
_HPB._intune_apparaat = lambda c, naam: {'id': 'm1', 'deviceName': naam, 'userId': _PG_U1, 'userPrincipalName': 'receptie@voorbeeld.test', 'userDisplayName': 'Medewerker Receptie'}
_HPB._sync = lambda c, mid: None
_PB_GED: dict = {}
_HPB._gedeeld = lambda k: dict(_PB_GED.get(k) or {})
_HPB._gedeeld_zet = lambda k, tid, w: _PB_GED.setdefault(k, {}).__setitem__(tid, w)


def _pb_gedeeld_wijzig(k, tid, fn):
    import copy as _copy
    nieuw = fn(_copy.deepcopy((_PB_GED.get(k) or {}).get(tid)))
    t = _PB_GED.setdefault(k, {})
    if nieuw is None:
        t.pop(tid, None)
    else:
        t[tid] = nieuw
    return nieuw


_HPB._gedeeld_wijzig = _pb_gedeeld_wijzig
_HPB._bestaande_ids = lambda c, ids: {i for i in ids if any(i == x['id'] for x in _PG_KAND['devices'] + _PG_KAND['users'] + _PRB['groups'])}
_HPB._groep_weg = lambda c, gid: _PRB['groups'].__setitem__(slice(None), [g for g in _PRB['groups'] if g['id'] != gid])
_HPB._groep_op_naam = lambda c, naam: [g['id'] for g in _PRB['groups'] if g['name'] == naam]
_HPB._groep_naam = lambda c, gid: next((g['name'] for g in _PRB['groups'] if g['id'] == gid), '')
_HPB._groep_hernoem = lambda c, gid, naam: [g.update(name=naam) for g in _PRB['groups'] if g['id'] == gid] and None
_HPB._toegang = lambda c, sid: (_UP.get('toegang') or {}).get(sid) or {}
# Servicedesk > Apparaten > Printer toevoegen: KOR-LT-001 = de nieuwe laptop, KOR-PC-RECEPTIE = de receptie-pc van de printertest
_PB_SD = {'d-1': 'dpc3', 'd-2': 'dpc1'}
_HPB._apparaat_ctx = lambda c, uid: (next(x for x in _HPB._datto_apparaten() if x['uid'] == _PB_SD.get(str(uid), 'dpc3')), {'uid': 'site1', 'name': 'Bakkerij De Korenaar'}, 't-1111')


# ---- v2.146: AI buiten Copilot nagebootst
from . import h_aibeheer as _HAI  # noqa: E402

_AI = {'consent': 'all', 'pol': None, 'apps': {'sp-otter': True, 'sp-gpt': True}, 'group': [], 'ind': []}
_HAI._apps = lambda c: [
    {'id': 'sp-otter', 'appId': 'a-otter', 'name': 'Otter.ai', 'service': 'notulen', 'enabled': _AI['apps']['sp-otter'], 'publisher': 'Otter.ai, Inc.', 'verified': True, 'created': '2026-09-03T10:00:00Z',
     'scopes': ['Calendars.Read', 'OnlineMeetings.Read', 'User.Read', 'offline_access'], 'risky': ['Calendars.Read', 'OnlineMeetings.Read'], 'everyone': False, 'users': 3},
    {'id': 'sp-gpt', 'appId': 'a-gpt', 'name': 'ChatGPT', 'service': 'chatgpt', 'enabled': _AI['apps']['sp-gpt'], 'publisher': 'OpenAI', 'verified': True, 'created': '2026-05-12T10:00:00Z',
     'scopes': ['Files.Read.All', 'Sites.Read.All', 'User.Read'], 'risky': ['Files.Read.All', 'Sites.Read.All'], 'everyone': False, 'users': 5}]
_HAI._aanmeldingen = lambda c, apps: {'a-otter': {'count': 14, 'users': ['receptie@voorbeeld.test', 'kantoor@voorbeeld.test'], 'last': '2026-12-11T15:02:00Z'},
                                      'a-gpt': {'count': 41, 'users': ['kantoor@voorbeeld.test', 'magazijn@voorbeeld.test', 'directie@voorbeeld.test'], 'last': '2026-12-12T08:40:00Z'}}
_HAI._programmas = lambda c: [{'id': 'd1', 'name': 'ChatGPT', 'version': '1.2026.330', 'devices': 3, 'service': 'chatgpt', 'deviceNames': ['PC-KANTOOR-01', 'LT-NIEUW-07', 'PC-RECEPTIE']},
                              {'id': 'd2', 'name': 'Ollama', 'version': '0.13.1', 'devices': 1, 'service': 'lokaal', 'deviceNames': ['PC-MAGAZIJN']}]
_HAI._licenties = lambda c: {'businessPremium': True, 'copilot': 2, 'skus': ['SPB', 'Microsoft_365_Copilot']}
_HAI._toestemming = lambda c: _AI['consent']


def _ai_consent(c, stand):
    _AI['consent'] = stand


def _ai_app(c, spid, aan):
    _AI['apps'][spid] = aan


def _ai_groep(c, maken):
    if not _AI['group'] and not maken and not _AI.get('gmade'):
        return None
    _AI['gmade'] = True
    return {'id': 'g-ai', 'name': 'AI - Uitzondering', 'members': [{'id': m, 'name': {'u1': 'Medewerker Receptie', 'u2': 'Medewerker Magazijn'}.get(m, m), 'upn': ''} for m in _AI['group']]}


def _ai_beleid_zet(c, doms, gid):
    _AI['pol'] = {'id': 'pol-ai', 'modified': '2026-12-12T09:00:00Z', 'assignments': 2 if gid else 1, 'domains': doms} if doms else None
    return 'pol-ai' if doms else ''


_HAI._toestemming_zet = _ai_consent
_HAI._lid = lambda c, gid, oid, erbij: (_AI['group'].append(oid) if erbij and oid not in _AI['group'] else (_AI['group'].remove(oid) if not erbij and oid in _AI['group'] else None))
_HAI._app_aan = _ai_app
_HAI._groep = _ai_groep
_HAI._beleid = lambda c: _AI['pol']
_HAI._beleid_zet = _ai_beleid_zet
_HAI._mde_app_ok = lambda c: False
_HAI._indicatoren = lambda c: [{'id': v, 'value': v, 'action': 'Block'} for v in _AI['ind']]
_HAI._indicator_zet = lambda c, dm, dienst: _AI['ind'].append(dm)
_HAI._indicator_weg = lambda c, iid: _AI['ind'].remove(iid) if iid in _AI['ind'] else None
_AI_GED: dict = {}
_HAI._gedeeld = lambda: dict(_AI_GED)
_HAI._gedeeld_zet = lambda tid, w: _AI_GED.__setitem__(tid, w)


# ---------------------------------------------------------------- v2.148 uitleg aan medewerkers, wachtwoordmanager, printers (testmodus)
from types import SimpleNamespace as _NS148  # noqa: E402
from . import h_aankondiging as _HAK, h_wachtwoord as _HWM  # noqa: E402

_MW148 = [{'id': f'u{i}', 'name': n, 'mail': f"{n.split()[0].lower()}@voorbeeld.test", 'department': d, 'job': ''} for i, (n, d) in enumerate([
    ('Anna Bakker', 'Administratie'), ('Bram Visser', 'Administratie'), ('Carla Smit', 'Verkoop'), ('Daan Mulder', 'Verkoop'), ('Eva de Boer', 'Verkoop'),
    ('Frank Dekker', 'Productie'), ('Gina Vos', 'Productie'), ('Hugo Peters', ''), ('Iris Jansen', 'Directie')])]


def _ak_klant(c, b):
    naam = str(b.get('company') or '') or 'Bakkerij De Korenaar B.V.'
    return _NS148(t=_NS148(id='t-1111', naam=naam), g=None, staat=c.staat), naam, b.get('companyId') or 501


_HAK._klant = _ak_klant
_HAK._medewerkers = lambda cx: [dict(m) for m in _MW148]
_HAK._contact = lambda cid: {'name': 'Contactpersoon Klant', 'mail': 'contact@voorbeeld.test'}
_HAK._ik_naam = lambda c: ('Medewerker Justdata', 'medewerker@voorbeeld.test')

_IGW = {'folders': {}, 'groups': [], 'n': 900, 'access': []}
_nep_ig_req_v148 = _HIG._req


def _nep_ig_req5(methode, pad, params=None, body=None, sleutel=None):
    m = re.match(r'^/organizations/(\w+)/relationships/password_folders$', pad)
    if m:
        lijst = _IGW['folders'].setdefault(m.group(1), [])
        if methode == 'GET':
            return {'data': lijst}
        _IGW['n'] += 1
        lijst.append({'id': str(_IGW['n']), 'attributes': dict(body['data']['attributes'])})
        return {'data': lijst[-1]}
    if pad == '/groups':
        if methode == 'GET':
            return {'data': _IGW['groups']}
        _IGW['n'] += 1
        _IGW['groups'].append({'id': str(_IGW['n']), 'attributes': {**body['data']['attributes'], 'accounts-user-ids': []}})
        return {'data': _IGW['groups'][-1]}
    m = re.match(r'^/groups/(\w+)$', pad)
    if m and methode == 'PATCH':
        g = next(x for x in _IGW['groups'] if x['id'] == m.group(1))
        g['attributes']['accounts-user-ids'] = body['data']['attributes'].get('accounts_user_ids') or []
        return {'data': g}
    if 'resource_accesses' in pad:
        _IGW['access'].append(pad)
        return {'data': {'id': '1'}}
    if pad == '/users':
        return {'data': [{'id': '71', 'attributes': {'email': 'anna@voorbeeld.test', 'name': 'Anna Bakker', 'role-name': 'MyGlue User', 'last-sign-in-at': '2026-12-01T09:00:00Z'}},
                         {'id': '72', 'attributes': {'email': 'carla@voorbeeld.test', 'name': 'Carla Smit', 'role-name': 'MyGlue User', 'invitation-sent-at': '2026-12-02T09:00:00Z'}},
                         {'id': '73', 'attributes': {'email': 'oud@voorbeeld.test', 'name': 'Oud Medewerker', 'role-name': 'MyGlue User'}},
                         {'id': '5', 'attributes': {'email': 'collega@justdata.test', 'name': 'Collega Justdata', 'role-name': 'Administrator'}}]}
    m = re.match(r'^/organizations/(\w+)/relationships/passwords$', pad)
    if m:
        f = _IGW['folders'].get(m.group(1)) or []
        uit = [{'id': '1', 'attributes': {'name': 'Wifi', 'password-folder-id': int(f[0]['id']) if f else None, 'password-updated-at': '2026-11-01'}},
               {'id': '2', 'attributes': {'name': 'Leverancier', 'password-folder-id': None, 'password-updated-at': '2024-05-01'}}]
        return {'data': uit if f else []}
    return _nep_ig_req_v148(methode, pad, params, body, sleutel)


_HIG._req = _nep_ig_req5
_HIG._alle = lambda pad, params=None, max_=20000: (_nep_ig_req5('GET', pad).get('data') or [])
_HIG.orgs_snel = lambda: [{'id': '1', 'name': 'Bakkerij De Korenaar B.V.', 'status': 'Active'}, {'id': '2', 'name': 'Advocatenkantoor De Wit', 'status': 'Active'},
                          {'id': '3', 'name': 'Justdata', 'status': 'Active'}]

# printers: WSD-Ricoh met algemene driver en software-printers op de receptie-pc; drivers bewaren zonder echte SharePoint
_PB_INV['dpc1'] = _PB_INV['dpc1'][:2] + [
    'PINV|{"name":"RICOH IM C3000 [58387969069B]","kind":"wsd","ip":"192.168.10.55","port":"WSD-5b8c","path":"","driver":"Microsoft IPP Class Driver","driverVersion":"10.0.26100.9711","manufacturer":"Microsoft","inf":"","shared":false,"location":"","default":false,"scope":"computer","user":""}',
    'PINV|{"name":"Foxit PDF Editor Printer","kind":"overig","ip":"","port":"FOXIT_PDF:","path":"","driver":"Foxit PDF Editor Printer driver","driverVersion":"2025.3.10000.0","manufacturer":"Foxit","inf":"","shared":false,"location":"","default":false,"scope":"computer","user":""}',
    'PINV|{"name":"Print to Evernote","kind":"overig","ip":"","port":"nul:","path":"","driver":"Print to Evernote Driver","driverVersion":"0.0.0.0","manufacturer":"","inf":"","shared":false,"location":"","default":false,"scope":"computer","user":""}',
] + _PB_INV['dpc1'][2:]


class _DrvG:
    def post(self, pad, body=None):
        return {'uploadUrl': 'https://voorbeeld.test/upload-sessie'}

    def get(self, pad):
        return {'id': 'drv-' + str(abs(hash(pad)) % 1000), 'size': 18_400_000, '@microsoft.graph.downloadUrl': 'https://voorbeeld.test/download'}


_HPB._drv_graph = lambda: (_DrvG(), '/sites/x/drive')
_pb_res_v148 = _HPB._datto_resultaat


def _pb_resultaat3(uid, dev):
    j = _PRB['jobs'].get(uid) or {}
    if j.get('comp') == 'Printerdriver bewaren':
        if time.time() - j.get('start', 0) < 3:
            return {'status': 'running', 'ok': None}
        return {'status': 'completed', 'ok': True, 'output': f"OK {(j.get('var') or {}).get('Driver')} bewaard (17968 kB, versie 1, pakket x)"}
    return _pb_res_v148(uid, dev)


_HPB._datto_resultaat = _pb_resultaat3
_HPB._groep_computers = lambda g, groepen: {'pcreceptie', 'ltnieuw07', 'pcmagazijn', 'pconbekend'}
_HPB._site_via_autotask = lambda c, R: {'uid': 'site1', 'name': 'Bakkerij De Korenaar', 'auto': True}

# ---- v2.161: printergroepen in de app (Intune of Datto RMM) nagebootst; tenant met Intune
from . import h_printgroepen as _HPG  # noqa: E402
_HPG._intune_lezen = lambda c: _PRB.get('intune', True)
_HPG._entra_bestaat = lambda c, gid: any(g['id'] == gid for g in _PRB['groups'])
_HPG._entra_op_naam = lambda c, naam: next((g['id'] for g in _PRB['groups'] if g['name'] == naam), '')
_HPG._entra_apparaat = lambda c, naam: next((x['id'] for x in _PG_KAND['devices'] if x['name'] == naam), '')
_HPG._script_toewijzen = lambda c, sid, groepen: next((x for x in _PRB['scr'] if x['id'] == sid), {}).__setitem__('groups', list(groepen))

# ---------------------------------------------------------------- v2.149 SaaS Protection per gebruiker (testmodus)
from . import h_saasbeleid as _HSB  # noqa: E402
_EXO149 = [{'service': 'exchange', 'capabilityStatus': 'Enabled'}]
_SB_USERS = [{'id': f'g{i}', 'displayName': n, 'userPrincipalName': m, 'mail': m, 'assignedPlans': p, 'accountEnabled': a, 'userType': 'Member', 'createdDateTime': '2026-12-10T08:00:00Z'}
             for i, (n, m, p, a) in enumerate([('Anna Bakker', 'anna@voorbeeld.test', _EXO149, True), ('Bram Visser', 'bram@voorbeeld.test', [], True),
                                              ('Carla Smit', 'carla@voorbeeld.test', _EXO149, True), ('Daan Mulder', 'daan@voorbeeld.test', _EXO149, False),
                                              ('Eva de Boer', 'eva@voorbeeld.test', _EXO149, True), ('Frank Dekker', 'frank@voorbeeld.test', [], True)])]
_SB_SEATS = {'g0': 'Active', 'g1': 'Active', 'g2': 'Unprotected', 'g3': 'Active', 'g5': 'Paused', 'gx': 'Active', 'sm1': 'Unprotected', 'ga': 'Archived'}
_SB_ADRES = {'gx': 'oud@voorbeeld.test', 'sm1': 'info@voorbeeld.test', 'ga': 'vertrokken@voorbeeld.test'}


def _sb_seats(sid):
    uit = []
    for rid, st in _SB_SEATS.items():
        u = next((x for x in _SB_USERS if x['id'] == rid), None)
        adres = u['mail'] if u else _SB_ADRES[rid]
        uit.append({'name': u['displayName'] if u else adres, 'address': adres, 'type': 'SharedMailbox' if rid.startswith('sm') else 'User', 'typeLabel': '',
                    'state': st, 'status': '', 'remoteId': rid, 'billable': st in ('Active', 'Paused')})
    return uit


def _sb_wijzig(klant, soort, actie, ids):
    for i in ids:
        _SB_SEATS[i] = {'License': 'Active', 'Pause': 'Paused', 'Unlicense': 'Unprotected'}[actie]
    return len(ids)


_HSB._klanten = lambda: [{'sid': '9001', 'name': 'Bakkerij De Korenaar', 'domain': 'voorbeeld.test', 'sub': 'sub-1', 'product': 'Office365'},
                         {'sid': '9002', 'name': 'Advocatenkantoor De Wit', 'domain': 'dewit-advocaten.nl', 'sub': 'sub-2', 'product': 'Office365'}]
_HSB._seats = _sb_seats
_HSB._gebruikers = lambda staat, tid: [dict(u) for u in _SB_USERS] if tid == 't-1111' else None
_HSB._tenant = lambda staat, klant, beleid, seats: beleid.get('tid') or ('t-1111' if klant['sid'] == '9001' else '')
_HSB._wijzig = _sb_wijzig

# ---------------------------------------------------------------- v2.149 MyGlue via Intune (testmodus)
from . import h_myglue_intune as _HMI  # noqa: E402


class _MiG:
    def __init__(self):
        self.s, self.a = [], []

    def all(self, url):
        if 'deviceManagementScripts' in url:
            return list(self.s)
        if 'mobileApps' in url:
            return list(self.a)
        return [{'id': 'grp-1', 'displayName': 'Alle medewerkers'}, {'id': 'grp-2', 'displayName': 'Administratie'}]

    def get(self, url):
        return {'successDeviceCount': 7, 'errorDeviceCount': 1}

    def post(self, url, body):
        if url.endswith('/deviceManagementScripts'):
            self.s.append({'id': 'scr-1', 'displayName': body['displayName']})
            return {'id': 'scr-1'}
        if url.endswith('/mobileApps'):
            self.a.append({'id': 'app-1', 'displayName': body['displayName'], 'appStoreUrl': body['appStoreUrl']})
            return {'id': 'app-1'}
        return {}

    def patch(self, url, body):
        return {}


_MI_G = _MiG()
_HMI._cx = lambda c, b: SimpleNamespace(g=_MI_G, L=lambda *a: None)
_HMI._bundel_id = lambda: 'com.itglue.myglue.test'

# ---------------------------------------------------------------- v2.150 Jaarlijks alignement (testmodus)
from . import h_alignement as _HAL  # noqa: E402
_HAL.met_pakket = lambda: [{'companyId': 1, 'name': 'Bakkerij De Korenaar B.V.', 'package': 'Extra Veilig'},
                           {'companyId': 2, 'name': 'Advocatenkantoor De Wit', 'package': 'Extra Veilig++'}]


# ---------------------------------------------------------------- batch 4 (M12): groepen in bulk verwijderen (testmodus)
from . import h_groepen as _HGR  # noqa: E402


def _mock_groep_weg(sub, g):
    """Testmodus: een distributielijst uit de lokale AD lukt niet, de rest wel; zo is te zien dat alleen wat echt weg is verdwijnt."""
    time.sleep(0.4)
    if g.get('type') == 'Distributielijst':
        raise ApiFout('Deze distributielijst komt uit de lokale Active Directory en kan alleen daar worden verwijderd.')


_HGR.group_delete = _mock_groep_weg


# ---------------------------------------------------------------- batch 4 (M7): afvinklijst per medewerker (testmodus, ticket 104)
from . import h_afvinklijst as _HAV  # noqa: E402
_LIJSTEN_TEST: dict = {}


def _test_lijsten(tid: int) -> list:
    if tid not in _LIJSTEN_TEST:
        def lijst(key, wie, mail, klaar):
            return {'key': key, 'ticketId': tid, 'soort': 'nieuw', 'medewerker': wie, 'email': mail, 'tid': STAAT.get('tenant') or 't',
                    'items': [{'key': k, 'tekst': t, 'done': k in klaar} for k, t in _HAV.NIEUW]}
        _LIJSTEN_TEST[tid] = [lijst(str(tid), 'Sanne Voorbeeld', 'sanne@voorbeeld.nl', {'account', 'licentie'}),
                              lijst(f'{tid}-2', 'Tom Voorbeeld', 'tom@voorbeeld.nl', {'account'})]
    return _LIJSTEN_TEST[tid]


def _lijsten_zaaien():
    """v2.170: de echte h_afvinklijst en h_inuit draaien op de gedeelde opslag in het geheugen; alleen IT Glue doet niets."""
    import json as _j
    from datetime import date as _d, datetime as _dt, timedelta as _td
    dag = lambda n: (_d.today() + _td(days=n)).isoformat()  # noqa: E731
    uit = {}
    for l, datum, wie in zip(_test_lijsten(104), (dag(0), ''), ('Beheerder Test', '')):
        uit[l['key']] = {**l, 'ticketNumber': 'T20261127.0104', 'company': 'Bakkerij De Korenaar B.V.', 'org': 'Bakkerij De Korenaar B.V.', 'at': _dt.now().isoformat(timespec='minutes'),
                         'datum': datum, **({'wie': {'key': '30', 'name': wie}, 'aanvraag': {'functie': 'Planner', 'licenties': 'Business Premium', 'aanvrager': 'Anna Voorbeeld'}} if wie else {})}
    uit['105'] = {'key': '105', 'ticketId': 105, 'ticketNumber': 'T20261127.0105', 'soort': 'uit', 'medewerker': 'Piet Voorbeeld', 'email': 'piet@voorbeeld.nl', 'tid': 't', 'at': _dt.now().isoformat(timespec='minutes'),
                  'company': 'Installatiebedrijf Bos', 'org': 'Installatiebedrijf Bos', 'datum': dag(-1), 'tijd': '17:00', 'wie': {'key': '31', 'name': 'Servicedesk Medewerker'}, 'aanvraag': {},
                  'items': [{'key': k, 'tekst': t, 'done': k in ('aanvraag', 'blokkeren')} for k, t in _HAV.UIT]}
    _HBK.GEDEELD.schrijf_raw('afvinklijsten', _j.dumps(uit))


_lijsten_zaaien()
_HAV._itglue = lambda l: None
from . import h_afsluiten as _HAF  # noqa: E402
_HAF.heeft_tijd = lambda at, i: int(i) == 105
_punten_echt = _HAF.open_punten
_HAF.open_punten = lambda at, ids: {i: ["To-do: klant terugbellen over de levering"] for i in (106, 404) if i in {int(x) for x in ids}}


def _sd_afsluiten_regels(c, b):
    """De echte afsluitregels (afvinklijst, reden zonder tijd, open punten) op het nagebootste afronden."""
    from .h_afsluiten import na_afronden, punten_eis, zonder_tijd
    goed, fout = [], []
    for x in b.get('items') or []:
        nr = f"T20261127.{int(x['id']):04d}"
        try:
            _HAF.lijst_eis(x['id'], ('contract',) if x.get('end') == 'invoice' else ())
            punten_eis(_HAF.open_punten(None, [x['id']]).get(int(x['id'])), x.get('toch'))
            if not int(x.get('minutes') or 0):
                zonder_tijd(None, x['id'], x.get('reden'))
            goed.append(x)
        except ApiFout as e:
            fout.append({'id': x['id'], 'number': nr, 'ok': False, 'error': f'Ticket {nr}: {e}', 'toch': bool(getattr(e, 'toch', False))})
    r = _sd_afsluiten_kaal(c, {**b, 'items': goed}) if goed else {'results': [], 'ok': 0}
    for x in goed:
        na_afronden(c, x['id'], x.get('end'))
    return {'results': r['results'] + fout, 'ok': r['ok'], 'failed': len(fout)}


_sd_afsluiten_kaal = API['sd.afsluiten']
API['sd.afsluiten'] = _sd_afsluiten_regels


# v2.161: historie bij een paar testbestellingen (Meer > Historie in Voorraad en bij de bestelling in het ticketvenster)
def _mock_historie():
    import json as _j
    vr = _j.loads(_HBK.GEDEELD.lees_raw('voorraad', 0) or '{}')
    for o in vr.get('orders', []):
        if o.get('id') == 'o3' and not o.get('history'):
            o['history'] = [{'at': o.get('at') or '2026-12-01T10:15', 'what': 'aangevraagd', 'text': '3 stuks voor het ticket', 'by': 'Servicedesk Medewerker'},
                            {'at': '2026-12-02T09:30', 'what': 'besteld', 'text': 'bij Voorbeeld Distributie inkooporder PO-1001', 'by': 'Sales Medewerker'},
                            {'at': '2026-12-03T16:05', 'what': 'levering', 'text': 'PostNL: onderweg, verwacht morgen', 'doc': 'pb4'}]
        if o.get('id') == 'o23' and not o.get('history'):
            o['history'] = [{'at': '2026-12-04T09:00', 'what': 'besteld', 'text': 'bij Voorbeeld Distributie, order SO-450200', 'by': 'Sales Medewerker'},
                            {'at': '2026-12-05T11:20', 'what': 'gekoppeld', 'text': 'aan ticket T20261127.0003', 'by': 'Servicedesk Medewerker'}]
    _HBK.GEDEELD.schrijf_raw('voorraad', _j.dumps(vr))


_mock_historie()

# ---------- v2.161: offerteaanvragen in de testmodus (verzonnen), zodat Servicedesk > Offertes een tabel met alle statussen toont ----------
def _oa_test():
    def o(i, nr, titel, bedrijf, cid, status, door, mail, at, regels=None, **x):
        return {'id': f'oa-test-{i}', 'nr': nr, 'title': titel, 'company': bedrijf, 'companyId': cid, 'ticketId': 4 if i % 2 else None,
                'ticketNumber': 'T20261128.0004' if i % 2 else '', 'projectName': '' if i % 2 else 'Werkplekken vervangen', 'by': door, 'byMail': mail,
                'status': status, 'at': at, 'need': titel, 'quote': {'regels': regels or [], 'labour': 'vast'}, 'history': [], **x}
    return [
        o(1, 'OA-2026-031', 'Vijf laptops voor nieuwe medewerkers', 'Bakkerij De Korenaar', 101, 'aangevraagd', 'Collega Test', 'collega@voorbeeld.nl', '2026-12-09 10:12'),
        o(2, 'OA-2026-030', 'Microsoft 365 Business Premium voor 8 gebruikers', 'Advocatenkantoor De Wit', 102, 'in_behandeling', 'Beheerder Test', 'beheerder@voorbeeld.nl',
          '2026-12-08 14:40', [{'naam': 'Microsoft 365 Business Premium', 'code': 'M-BP', 'prijs': 20.6, 'aantal': 8, 'periode': 'maand'}]),
        o(3, 'OA-2026-028', 'Nieuwe firewall met installatie', 'Installatiebedrijf Bos', 103, 'verstuurd', 'Collega Test', 'collega@voorbeeld.nl', '2026-12-02 09:05',
          [{'naam': 'Firewall', 'code': 'P-FW', 'prijs': 645, 'aantal': 1, 'periode': 'eenmalig'}, {'naam': 'Installatie', 'code': 'L-INST', 'prijs': 95, 'aantal': 3, 'periode': 'eenmalig'}]),
        o(4, 'OA-2026-027', 'Drie extra telefoontoestellen', 'Advocatenkantoor De Wit', 102, 'in_uitvoering', 'Beheerder Test', 'beheerder@voorbeeld.nl', '2026-11-28 16:20',
          [{'naam': 'Telefoontoestel', 'code': 'T-TEL', 'prijs': 89, 'aantal': 3, 'periode': 'eenmalig'}], execution={'errors': ['Bestelling kon niet worden aangemaakt (test)'], 'at': '2026-12-01 10:00'}),
        o(5, 'OA-2026-022', 'Back-up voor de server', 'Bakkerij De Korenaar', 101, 'afgerond', 'Collega Test', 'collega@voorbeeld.nl', '2026-11-14 11:00',
          [{'naam': 'Back-up server', 'code': 'A-BK', 'prijs': 39, 'aantal': 1, 'periode': 'maand'}]),
    ]


_RAW.setdefault('offerte-aanvragen', json.dumps(_oa_test(), ensure_ascii=False))

# v2.161: een verzonnen klantdashboard, zodat Servicedesk > Klantdashboard in de testmodus gegevens toont
_RAW.setdefault('klantdashboards', json.dumps([{'id': 'kdtest01', 'name': 'Bakkerij De Korenaar', 'parentId': 101, 'parentName': 'Bakkerij De Korenaar',
                                                 'prefix': '', 'extra': [], 'viewers': []}], ensure_ascii=False))

# v2.161: verzonnen contractdocumenten in drie stappen, zodat Sales > Contractdocumenten in de testmodus rijen toont
_RAW.setdefault('contractdocs-index', json.dumps({'101': {'company': 'Bakkerij De Korenaar B.V.', 'opportunityId': None, 'at': '2026-12-10T10:00'},
                                                  '102': {'company': 'Advocatenkantoor De Wit', 'opportunityId': None, 'at': '2026-12-08T14:00'},
                                                  '103': {'company': 'Installatiebedrijf Bos', 'opportunityId': None, 'at': '2026-11-30T09:00'}}))
_RAW.setdefault('contractdocs:101', json.dumps({'data': {'naam': 'Bakkerij De Korenaar B.V.'}, 'history': [
    {'id': 'v101a', 'at': '2026-12-10T10:00', 'by': 'Beheerder Test', 'docs': ['nda', 'vwo'], 'formats': ['pdf']}]}))
_RAW.setdefault('contractdocs:102', json.dumps({'data': {'naam': 'Advocatenkantoor De Wit'}, 'history': [
    {'id': 'v102a', 'at': '2026-12-08T14:00', 'by': 'Beheerder Test', 'docs': ['nda', 'vwo', 'sla'], 'formats': ['pdf', 'mail'], 'mailedTo': {'name': 'Contact Voorbeeld', 'email': 'contact@voorbeeld.nl'}}]}))
_RAW.setdefault('contractdocs:103', json.dumps({'data': {'naam': 'Installatiebedrijf Bos'}, 'history': [
    {'id': 'v103a', 'at': '2026-11-30T09:00', 'by': 'Collega Test', 'docs': ['nda', 'vwo', 'sla'], 'formats': ['pdf']}],
    'signed': {'nda': {'at': '2026-12-02', 'via': 'e-mail'}, 'vwo': {'at': '2026-12-02', 'via': 'e-mail'}, 'sla': {'at': '2026-12-03', 'via': 'post'}}}))


# ---------- v2.162: Baselines (nep-tenants per klant, echte meet- en zetlogica) ----------
from . import mock_baselines  # noqa: E402,F401
from . import mock_hardening  # noqa: E402,F401   (v2.164 tenanthardening)

# ---------- Agendarechten (echte verwerking op een nep-Exchange) ----------
from . import mock_agenda  # noqa: E402,F401


# v2.167: de kiosk gebruikt dezelfde hulpfuncties voor groepen, maar dan op de nagebootste Intune
def _pb_of_intune(naam, nep):
    echt = _HPB_ECHT[naam]
    return lambda c, wat, *a: echt(c, wat, *a) if isinstance(getattr(c, 'g', None), _MI.NepIntune) else nep(c, wat, *a)


for _k in _HPB_ECHT:
    setattr(_HPB, _k, _pb_of_intune(_k, getattr(_HPB, _k)))


# ---------- Authenticatiemethoden: de echte code van h_authenticatie op een nep-Graph (v2.170; was in de testmodus niet te openen) ----------
_AM_GROEP = {'g-pilot': 'Pilot MFA', 'g1': 'Kantoor'}
_AM = {k: {'id': k, '@odata.type': f'#microsoft.graph.{k[0].lower()}{k[1:]}AuthenticationMethodConfiguration', 'state': st,
           'includeTargets': [{'id': doel, 'targetType': 'group', 'isRegistrationRequired': False}], 'excludeTargets': []}
       for k, st, doel in (('MicrosoftAuthenticator', 'enabled', 'all_users'), ('Fido2', 'enabled', 'g-pilot'), ('Sms', 'enabled', 'all_users'), ('Voice', 'disabled', 'all_users'),
                           ('Email', 'enabled', 'all_users'), ('TemporaryAccessPass', 'disabled', 'all_users'), ('SoftwareOath', 'disabled', 'all_users'),
                           ('X509Certificate', 'disabled', 'all_users'), ('QRCodePin', 'disabled', 'all_users'))}
_AM_POL = {'allowedToUseSSPR': True, 'allowEmailVerifiedUsersToJoinOrganization': False}


class _AmGraph:
    def get(self, pad, **_):
        from .h_authenticatie import POL
        if pad == POL:
            return {'authenticationMethodConfigurations': [dict(x) for x in _AM.values()], 'policyMigrationState': 'migrationComplete', 'lastModifiedDateTime': '2026-12-01T09:00:00Z'}
        if pad.startswith(POL + '/authenticationMethodConfigurations/'):
            return dict(_AM[pad.rsplit('/', 1)[1]])
        if pad.startswith('/groups/'):
            return {'displayName': _AM_GROEP.get(pad.split('/')[2].split('?')[0], 'Groep')}
        if pad.startswith('/policies/authorizationPolicy'):
            return dict(_AM_POL)
        raise ApiFout(f'(testmodus) onbekend: GET {pad}')

    def patch(self, pad, body, **_):
        if pad.startswith('/policies/authorizationPolicy'):
            if set(body) - set(_AM_POL):   # strikt, zoals Microsoft
                raise ApiFout('(testmodus) onbekend veld in authorizationPolicy')
            _AM_POL.update(body)
            return {}
        x = _AM[pad.rsplit('/', 1)[1]]
        if body.get('@odata.type') != x['@odata.type'] or any(set(t) - {'id', 'targetType', 'isRegistrationRequired', 'authenticationMode', 'allowedPasskeyProfiles'} for t in body.get('includeTargets') or []):
            raise ApiFout('(testmodus) Microsoft weigert deze wijziging (ongeldige velden).')
        x.update(body)
        return {}


_AM_G = _AmGraph()
for _k in ('auth.methods', 'auth.method.set', 'auth.sspr'):
    API[_k] = (lambda f: lambda c, b: f(SimpleNamespace(g=_AM_G, L=c.L, tid='t-1111', staat=SimpleNamespace(auth=None), t=SimpleNamespace(id='t-1111')), b))(API[_k])

# ---------- SharePoint-beheer en bulk op de nep-klant (v2.170; zie mock_exchange) ----------
from . import h_gebruikers_bulk as _HGB, h_sharepoint as _HSPB, mock_exchange as _MEX  # noqa: E402
_HSPB._sp = _MEX.sp
_HGB.user_create = _mock_user_create
from . import mock_m365extra  # noqa: E402,F401  (nieuwe Microsoft-functies op een strenge nep-Graph en nep-Exchange)

# ---------- Datto RMM-meldingen, Patch Now, ticketgeschiedenis, apparaat op ticket, waarschuwing, SOC, BCDR en Pax8-concept (zie mock_kaseya) ----------
from . import mock_kaseya as _MKS  # noqa: E402
_MKS.zet(_NEP_DEV, _NEP_AT)

# ---------- Controle: afwijkingen, kwaliteitscontrole, tickets zonder uren, logboek (v2.170, zie mock_controle) ----------
from . import mock_controle as _MCT  # noqa: E402
_MCT.zet()

# ---------- Datto EDR-meldingen duiden en de controle op de computer (v2.170, zie mock_edrduiding) ----------
from . import mock_edrduiding as _MED  # noqa: E402
_MED.zet(_EDR_ALERTS)

# ---------- E-mailhandtekeningen voor INKY (v2.170, zie mock_handtekening) ----------
from . import mock_handtekening as _MHT  # noqa: E402
_MHT.zet(KLANTEN)
from . import mock_inkyvenster as _MIV  # noqa: E402
_MIV.zet()

# ---------- Livetest 'Werkt alles?' (zie mock_livetest; als laatste, legt zich over de nep-koppelingen heen) ----------
from . import mock_livetest as _MLT  # noqa: E402
_MLT.zet()


# ---------- v2.173: UniView pc-back-up uitrollen (de echte h_uniuitrol op nagebootste computers) ----------
from . import h_uniuitrol as _HUU, h_omgevingen as _OMU  # noqa: E402
_UNI_NU = _sdt.now(_stz.utc)
_UNI_T = lambda uren: (_UNI_NU - _std(hours=uren)).isoformat()  # noqa: E731
_UNI_ASS = [{'id': 'A1', 'name': 'KOR-PC-RECEPTIE', 'customerName': 'Bakkerij De Korenaar', 'backupEnabled': True, 'createdTimestamp': _UNI_T(900), 'lastSuccessfulBackupTimestamp': _UNI_T(5)}]
_ut_oud = _HBK._ut_alle
_HBK._ut_alle = lambda pad, params=None: list(_UNI_ASS) if 'epb' in pad else [{'id': 'k1', 'name': 'Bakkerij De Korenaar'}, {'id': 'k2', 'name': 'Installatiebedrijf Bos'}] if pad.endswith('/customers') else _ut_oud(pad, params)
_sl_oud = _HBK._sleutels
_HBK._sleutels = lambda bron: _sl_oud(bron) or (('a', 'b') if bron == 'unitrends' else None)
_cl_oud = _OMU._componentenlijst
_OMU._componentenlijst = lambda vers=False: [*_cl_oud(vers), {'uid': 'c-unib', 'name': 'Datto Endpoint Backup Agent v2 [WIN]', 'description': '', 'variables': ['usrAction', 'usrDEBToken', 'usrDEBEncryption']}]

# ---------- v2.173: beheerdersrollen per gebruiker (de echte h_gebruikersrollen op een nagebootste Entra ID) ----------
from . import h_gebruikersrollen as _HGR  # noqa: E402
_GR_DEF = [{'id': _HGR.GA if n == 'Global Administrator' else f'rol-{i:02d}', 'templateId': _HGR.GA if n == 'Global Administrator' else f'rol-{i:02d}', 'displayName': n, 'description': '', 'isEnabled': True}
           for i, n in enumerate(k for k in _HGR.BEKEND if not k.startswith('Azure AD'))] + [
    {'id': 'rol-90', 'templateId': 'rol-90', 'displayName': 'Attribute Assignment Reader', 'description': 'Read custom security attribute keys and values.', 'isEnabled': True},
    {'id': 'rol-91', 'templateId': 'rol-91', 'displayName': 'Partner Tier1 Support', 'description': 'Do not use', 'isEnabled': True}]
_GR_TOE = {'u1': [{'id': 'toe-1', 'principalId': 'u1', 'roleDefinitionId': _HGR.GA, 'directoryScopeId': '/'}], 'u2': [{'id': 'toe-2', 'principalId': 'u2', 'roleDefinitionId': 'rol-02', 'directoryScopeId': '/'}]}
_GR_IN = {'wie': ''}


class _NepRollen:
    def _token(self):
        if not _GR_IN['wie']:
            raise _HGR.RolLoginNodig('Rollen wijzigen mag van Microsoft alleen met een Global Administrator van de klant zelf. Log daar een keer mee in; dat blijft alleen deze sessie.')
        return 'x'

    def all(self, pad):
        if '/roleDefinitions' in pad:
            return [dict(d) for d in _GR_DEF]
        if '/roleAssignments?' in pad:
            return [dict(a) for a in _GR_TOE.get(pad.split("'")[1], [])]
        if pad.startswith('/directoryRoles('):
            return [{'id': u, 'accountEnabled': True, '@odata.type': '#microsoft.graph.user'} for u, l in _GR_TOE.items() if any(a['roleDefinitionId'] == _HGR.GA for a in l)]
        return []

    def req(self, m, pad, body=None, headers=None):
        self._token()
        if m == 'POST':
            if set(body) != {'@odata.type', 'principalId', 'roleDefinitionId', 'directoryScopeId'} or not any(d['id'] == body['roleDefinitionId'] for d in _GR_DEF):
                raise ApiFout('Graph 400: (testmodus) onvolledige toewijzing', 400)
            a = {'id': f'toe-{time.time_ns()}', **{k: v for k, v in body.items() if k[0] != '@'}}
            _GR_TOE.setdefault(body['principalId'], []).append(a)
            return dict(a)
        aid = pad.rsplit('/', 1)[1]
        for l in _GR_TOE.values():
            for a in [a for a in l if a['id'] == aid]:
                l.remove(a)
                return None
        raise ApiFout('Graph 404: (testmodus) toewijzing niet gevonden', 404)


def _gr_met(fn):
    def doe(c, b):
        nep = _NepRollen()
        cx = SimpleNamespace(tid=c.tid, g=nep, L=c.L, t=SimpleNamespace(cache=lambda k, f, ttl=0: f()), staat=SimpleNamespace(auth=SimpleNamespace(
            home_tenant='', rol_account=lambda t: (_GR_IN['wie'], 'x' if _GR_IN['wie'] else ''), rol_oid=lambda t: 'u-beheer', rol_vergeet=lambda t: _GR_IN.update(wie=''),
            rol_login=lambda t, ander=True: _GR_IN.update(wie='beheer@korenaar.onmicrosoft.com') or _GR_IN['wie'])))
        return fn(cx, b)
    return doe


_HGR._graph = lambda c: c.g
for _k in ('user.rollen', 'user.rollen.login', 'user.rollen.zet'):
    API[_k] = _gr_met(API[_k])


# ---------------------------------------------------------------- v2.173 Datto RMM: alle apparaatgegevens en beleid per klant
from . import mock_rmminfo as _MRI  # noqa: E402
_MRI.zet(_HRMM, _NEP_DEV)


# ---------------------------------------------------------------- v2.173 klanttevredenheid, rapporten en blokuren
from . import mock_tevredenheid as _MKT  # noqa: E402
_MKT.zet(_V, _KIND, _RAW, _HKR, _NEP_AT)

# ---------------------------------------------------------------- v2.174 klantenportaal
from . import mock_portaal as _MKP  # noqa: E402
_MKP.zet(_RAW)
_NepAutotask.h = {'Username': 'app@voorbeeld.test'}   # het portaal eist een andere API-gebruiker dan de app zelf
