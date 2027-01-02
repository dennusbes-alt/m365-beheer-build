"""Testgegevens voor het klantenportaal (v2.174): een portaal in het geheugen dat net zo streng is als server/portaal/api.php.
Alles verzonnen; de echte handlers van h_portaal draaien erop. Er gaat niets naar buiten en er opent geen browser."""
from __future__ import annotations

import base64
import json
import secrets
import time
from datetime import date, datetime, timedelta

ONTHOUDEN: dict = {}


class Nep:
    def __init__(self, recht: dict):
        self.recht = recht   # recht -> onderdeel
        self.inst, self.b, self.g, self.best, self.ber, self.log, self.aanvr, self.beo, self.nr = {}, {}, {}, {}, {}, [], [], [], 0

    def nieuw(self) -> int:
        self.nr += 1
        return self.nr

    def vraag(self, actie: str, door: str = '', **d) -> dict:
        from .clients import ApiFout
        from .h_portaal import FOUT, _geheim
        if not _geheim():
            raise ApiFout('Het klantenportaal is nog niet ingericht.')
        uit = getattr(self, 'a_' + actie.replace('.', '_'))(json.loads(json.dumps(d)), door)
        if isinstance(uit, str):
            f, _, wie = uit.partition('|')
            raise ApiFout({'overlap': f'Deze organisatie (of een onderliggende) hoort in het portaal al bij {wie}.', 'bestaat': f'Dit e-mailadres heeft al toegang, bij {wie}.'}.get(f) or FOUT.get(f) or f)
        return {'ok': True, **json.loads(json.dumps(uit or {}))}

    def schrijf(self, bid, wat, detail, door):
        self.log.insert(0, {'bedrijf': bid, 'tijd': int(time.time()), 'naam': 'Justdata: ' + door, 'actie': wat, 'detail': detail, 'ip': ''})

    def a_stand(self, d, door):
        i = self.inst
        return {'versie': '1.0.0', 'php': '8.4', 'adres': i.get('adres', ''), 'client': i.get('client', ''), 'autotask': bool(i.get('autotask')), 'doorgeef': bool(i.get('doorgeef')), 'contact': i.get('contact', {}),
                'woorden': i.get('woorden_tijd', 0), 'upload': 10 * 2 ** 20, 'bedrijven': len(self.b), 'gebruikers': sum(1 for g in self.g.values() if g['actief']), 'aanvragen': len(self.aanvr), 'beoordelingen': len(self.beo), 'nu': int(time.time())}

    def a_instel(self, d, door):
        for k, v in d['v'].items():
            self.inst[k] = v
            if k == 'woorden':
                self.inst['woorden_tijd'] = int(time.time())

    def a_proef(self, d, door):
        return {'delen': [{'n': n, 'ok': True} for n in ('tickets', 'berichten', 'werkzaamheden', 'projecten', 'taken', 'fasen', 'afspraken', 'contactpersonen', 'bijlagen', 'stappenlijst')]}

    def a_lijst(self, d, door):
        g = lambda x: {**{k: x[k] for k in ('id', 'bedrijf', 'email', 'naam', 'upn', 'contact', 'at_bedrijf', 'rol', 'rechten', 'actief', 'uitn_tot', 'uitgenodigd', 'laatst')}, 'ms': int(bool(x['oid'])), 'ww': int(bool(x['ww'])), 'open': int(bool(x['uitn']))}  # noqa: E731
        return {'bedrijven': [{**b, 'gebruikers': sorted((g(x) for x in self.g.values() if x['bedrijf'] == b['id']), key=lambda x: x['naam'].lower())} for b in sorted(self.b.values(), key=lambda b: b['naam'].lower())],
                'berichten': sorted((x for x in self.ber.values() if x['tot'] > time.time() - 30 * 86400), key=lambda x: -x['van'])}

    def a_bedrijf_zet(self, d, door):
        if not d['naam'] or (d['tid'] and len(d['tid']) != 36):
            return 'gegevens'
        for b in self.b.values():
            if b['id'] != d['id'] and {d['id'], *d['ids']} & {b['id'], *b['ids']}:
                return 'overlap|' + b['naam']
        oud = self.b.get(d['id']) or {'gemaakt': int(time.time()), 'ververst': 0, 'bezig': 0}
        self.b[d['id']] = {**oud, 'id': d['id'], 'naam': d['naam'], 'actief': d['actief'], 'tid': d['tid'], 'ids': d['ids'], 'onderdelen': [o for o in d['onderdelen'] if o in self.recht.values()], 'opties': d['opties']}
        self.schrijf(d['id'], 'instellingen gewijzigd', '', door)

    def a_bedrijf_weg(self, d, door):
        if d['id'] not in self.b:
            return 'onbekend'
        del self.b[d['id']]
        self.g = {k: g for k, g in self.g.items() if g['bedrijf'] != d['id']}

    def a_gebruiker_zet(self, d, door):
        if d['bedrijf'] not in self.b:
            return 'onbekend'
        if '@' not in d['email'] or not d['naam']:
            return 'gegevens'
        ander = next((g for g in self.g.values() if g['email'] == d['email'] and g['id'] != d.get('id')), None)
        if ander:
            return 'bestaat|' + self.b[ander['bedrijf']]['naam']
        gid = d.get('id') or self.nieuw()
        oud = self.g.get(gid)
        if d.get('id') and not oud:
            return 'onbekend'
        leeg = {'oid': '', 'ww': '', 'uitn': '', 'uitn_tot': 0, 'uitgenodigd': 0, 'laatst': 0}
        g = {**leeg, **(oud or {}), **{k: d.get(k) for k in ('bedrijf', 'email', 'naam', 'upn', 'contact', 'at_bedrijf', 'rol', 'actief')}, 'id': gid, 'rechten': [r for r in d['rechten'] if r in self.recht]}
        if oud and (oud['email'], oud['upn']) != (g['email'], g['upn']):
            g.update(oid='', ww='', uitn='')
        self.g[gid] = g
        self.schrijf(d['bedrijf'], 'gebruiker gewijzigd' if oud else 'gebruiker toegevoegd', d['naam'], door)
        return {'id': gid}

    def a_gebruiker_weg(self, d, door):
        g = self.g.pop(d['id'], None)
        if not g:
            return 'onbekend'
        self.schrijf(g['bedrijf'], 'gebruiker verwijderd', g['naam'], door)

    def a_gebruiker_uitnodigen(self, d, door):
        g = self.g.get(d['id'])
        if not g:
            return 'onbekend'
        if d.get('opnieuw'):
            g.update(oid='', ww='')
        g.update(uitn='x', uitn_tot=int(time.time()) + 14 * 86400, uitgenodigd=int(time.time()))
        self.schrijf(g['bedrijf'], 'uitnodiging gemaakt', g['naam'], door)
        return {'link': self.inst.get('adres', '') + '?p=welkom&t=' + secrets.token_hex(32)}

    def a_inkijk(self, d, door):
        return ({'link': self.inst.get('adres', '') + '?p=inkijk&t=' + secrets.token_hex(32)} if door else 'gegevens') if d['id'] in self.g else 'onbekend'

    def a_gegevens_zet(self, d, door):
        if d['bedrijf'] not in self.b:
            return 'onbekend'
        if d.get('klaar'):
            self.b[d['bedrijf']].update(ververst=int(time.time()), bezig=0)

    def a_aandebeurt(self, d, door):
        return {'bedrijf': None}

    def a_bestand_zet(self, d, door):
        ruw = base64.b64decode(d['data'])
        if not ruw.startswith(b'%PDF-') or len(ruw) > 7_000_000 or d['recht'] not in self.recht or d['soort'] not in ('rapport', 'handleiding', 'overig'):
            return 'gegevens'
        if d.get('sleutel'):
            self.best = {k: x for k, x in self.best.items() if (x['bedrijf'], x['sleutel']) != (d['bedrijf'], d['sleutel'])}
        i = self.nieuw()
        self.best[i] = {'id': i, 'bedrijf': d['bedrijf'], 'soort': d['soort'], 'titel': d['titel'], 'recht': d['recht'], 'naam': d['naam'], 'grootte': len(ruw), 'sleutel': d.get('sleutel', ''), 'tijd': int(time.time())}
        return {'id': i}

    def a_bestand_lijst(self, d, door):
        return {'bestanden': sorted((x for x in self.best.values() if x['bedrijf'] in (-1, d['bedrijf'])), key=lambda x: -x['tijd'])}

    def a_bestand_weg(self, d, door):
        return None if self.best.pop(d['id'], None) else 'onbekend'

    def a_aanvragen(self, d, door):
        return {'aanvragen': self.aanvr, 'beoordelingen': self.beo}

    def a_verwerkt(self, d, door):
        self.aanvr = [x for x in self.aanvr if x['id'] not in d['aanvragen']]

    def a_bericht_zet(self, d, door):
        if not d['titel'] or d['tot'] <= time.time():
            return 'gegevens'
        i = self.nieuw()
        self.ber[i] = {'id': i, **{k: d[k] for k in ('bedrijf', 'soort', 'titel', 'tekst', 'van', 'tot')}}
        return {'id': i}

    def a_bericht_weg(self, d, door):
        self.ber.pop(d['id'], None)

    def a_logboek(self, d, door):
        return {'regels': [{k: v for k, v in x.items() if k != 'bedrijf'} for x in self.log if x['bedrijf'] == d['bedrijf']][:300]}


def zet(RAW: dict) -> Nep:
    from . import h_portaal as P, h_portaal_data as D
    nep = Nep({k: o for k, _, o in P.RECHTEN})
    nu = int(time.time())
    P.vraag = nep.vraag
    P.planner = lambda staat: None
    P._tid = lambda cid: '11111111-2222-3333-4444-555555555555' if int(cid) == 101 else ''   # de testklanten hebben korte tenant-ID's; het portaal wil echte
    P._openen = lambda link: ONTHOUDEN.__setitem__('inkijk', link[:link.index('?')])   # in de testmodus opent er niets
    P._zone = lambda x: 'https://webservices99.autotask.voorbeeld'
    P._registreren = lambda adres, door: (P._stap('Browser geopend: log in als beheerder van Justdata.'), time.sleep(1), P._stap('Ingelogd. De registratie wordt gemaakt.'), time.sleep(1),
                                          nep.vraag('instel', door, v={'client': '66666666-7777-8888-9999-000000000000'}), P._stap('Klaar. Klanten kunnen nu inloggen met Microsoft.'))
    P.bijwerken = lambda c, k: (time.sleep(1.5), nep.vraag('gegevens.zet', bedrijf=k['id'], delen={}, klaar=1), [])[2]
    class NepGraph:   # Microsoft 365 van de testklant: het portaal is er nog niet toegestaan
        sp, toe = [], []

        def all(self, pad):
            if pad.startswith('/servicePrincipals') and P_GRAPH in pad:
                return [{'id': 'graph'}]
            return [dict(x) for x in (self.sp if pad.startswith('/servicePrincipals') else self.toe)]

        def post(self, pad, body):
            (self.sp if pad == '/servicePrincipals' else self.toe).append({'id': 'x1', **body})
            return {'id': 'x1'}
    from .h_appinrichting import GRAPH_ID as P_GRAPH
    nepg = NepGraph()
    echt = P._ms_client

    def ms_client(c, b):
        oud, D._tenant = D._tenant, lambda *a: type('T', (), {'g': nepg})()
        try:
            return echt(c, b)
        finally:
            D._tenant = oud
    P._ms_client = ms_client
    D.voorstel = lambda at: {
        'status': [{'id': str(i), 'label': n, 'groep': D._groep(n, i == 5)} for i, n in ((1, 'New'), (8, 'In Progress'), (7, 'Waiting Customer'), (12, 'Waiting Vendor'), (13, 'Waiting Colleague'), (15, 'Planned'), (20, 'Ready to Invoice'), (5, 'Complete'))],
        'project': [{'id': str(i), 'label': n, 'groep': D._groep(n, i == 5, True)} for i, n in ((1, 'New'), (2, 'In Progress'), (4, 'Waiting Customer'), (0, 'Inactive'), (5, 'Complete'))],
        'nieuw': {'status': '1', 'status_reactie': '8', 'haast_hoog': '1', 'haast_normaal': '2', 'haast_laag': '3', 'queue': '29682833', 'bron': '6', 'soort_storing': '2', 'soort_vraag': '1', 'soort_wijziging': '4', 'notitie': '1'},
        'keuzes': {k: [{'value': str(i), 'label': n} for i, n in v] for k, v in {'status': ((1, 'New'), (8, 'In Progress'), (7, 'Waiting Customer')), 'prioriteit': ((1, 'High'), (2, 'Medium'), (3, 'Low')),
                   'queue': ((29682833, 'Level I Support'), (29682834, 'Level II Support')), 'bron': ((4, 'E-mail'), (6, 'Client Portal')), 'soort': ((1, 'Service Request'), (2, 'Incident'), (4, 'Change Request')), 'notitie': ((1, 'Task Notes'), (2, 'Task Detail'))}.items()}}
    D.woorden = lambda at, inst: ({'status': {}}, {})
    adres = 'https://klantportaal.voorbeeld.nl/'
    con = {'tel': '088 - 123 45 67', 'mail': 'servicedesk@voorbeeld.nl', 'uren': 'Maandag tot en met vrijdag van 8.30 tot 17.00 uur', 'spoed': 'Ligt alles stil? Bel ons dan direct.'}
    RAW.setdefault(P.GEHEIM, 'ab' * 32)
    RAW.setdefault(P.INST, json.dumps({'adres': adres, 'contact': con, 'nagekeken': '2027-01-02T10:00', 'getest': '2027-01-02T10:05', 'status': {}, 'project': {}, 'nieuw': {}}))
    nep.inst = {'adres': adres, 'contact': con, 'autotask': {'x': 1}, 'woorden_tijd': nu, 'client': '66666666-7777-8888-9999-000000000000'}
    alle = [k for k, _, _ in D.ONDERDELEN]
    rol = {r[0]: r[3] for r in P.ROLLEN}
    z = nep.vraag
    z('bedrijf.zet', 'Beheerder Test', id=101, naam='Bakkerij De Korenaar B.V.', actief=1, tid='11111111-2222-3333-4444-555555555555', ids=[], onderdelen=alle, opties={'aanspreek': 'Piet', 'werk': True, 'notities': 'klant', 'taken': 'alles', 'vanaf': '2027-01-01'})
    z('bedrijf.zet', 'Beheerder Test', id=102, naam='Advocatenkantoor De Wit', actief=1, tid='', ids=[], onderdelen=['projecten', 'afspraken', 'cijfers', 'documenten'], opties={'werk': True, 'notities': 'klant', 'taken': 'fasen', 'vanaf': '2027-01-01'})
    for bed, naam, mail, r, ander in ((101, 'Anna de Graan', 'anna@korenaar.test', 'directie', {'oid': 'x', 'laatst': nu - 7200, 'uitgenodigd': nu - 86400}), (101, 'Bram Meel', 'bram@korenaar.test', 'contact', {'ww': 'x', 'laatst': nu - 90000, 'uitgenodigd': nu - 86400 * 2}),
                                      (101, 'Carla Gist', 'carla@korenaar.test', 'hr', {'uitn': 'x', 'uitn_tot': nu + 86400 * 9, 'uitgenodigd': nu - 86400 * 5}), (101, 'Dirk Oven', 'dirk@korenaar.test', 'medewerker', {}),
                                      (102, 'Eva Toga', 'eva@dewit.test', 'directie', {'uitn': 'x', 'uitn_tot': nu - 3600, 'uitgenodigd': nu - 86400 * 14})):
        i = z('gebruiker.zet', 'Beheerder Test', bedrijf=bed, naam=naam, email=mail, upn=mail if bed == 101 else '', contact=1, at_bedrijf=bed, rol=r, rechten=rol[r], actief=1)['id']
        nep.g[i].update(ander)
    nep.b[101]['ververst'] = nu - 3600 * 5
    for t, s in (('Klantrapport vierde kwartaal 2026', 'rapport'), ('Werken met OneDrive', 'handleiding')):
        z('bestand.zet', bedrijf=101, soort=s, titel=t, recht='documenten', naam='document.pdf', data=base64.b64encode(b'%PDF-1.4 ' + b'x' * 240000).decode())
    z('bericht.zet', bedrijf=-1, soort='onderhoud', titel='Onderhoud aan de back-up', tekst='Zondagochtend werken wij aan de back-upservers. U merkt hier niets van.', van=nu, tot=nu + 86400 * 3)
    k = json.loads(RAW.get('klant-tevreden-101') or '{}')
    if k and not k.get('ratings'):
        k['ratings'] = [{'ticket': 1, 'gebruiker': 2, 'nummer': f'T{date.today().year - 1}1127.0001', 'cijfer': 5, 'tekst': 'Snel en vriendelijk geholpen.', 'door': 'Bram Meel', 'at': (datetime.now() - timedelta(days=4)).isoformat(timespec='minutes')}]
        RAW['klant-tevreden-101'] = json.dumps(k)
    return nep
