"""Testgegevens voor de handtekeningenhulp (v2.170): een nep-Graph die net zo streng is als Microsoft; de echte h_handtekening draait erop."""
from __future__ import annotations

import base64
import re
import types

from .clients import ApiFout

_V = ('jobTitle', 'department', 'mobilePhone', 'businessPhones', 'onPremisesExtensionAttributes')
_RIJ = [   # naam, functie, afdeling, mobiel, vast, soort
    ('Anna de Vries', 'Bedrijfsleider', 'Directie', '+31 6 12345678', '0201234567', ''), ('Bram Jansen', 'Meesterbakker', 'Bakkerij', '06-23456789', '', ''),
    ('Chantal Bakker', '', 'Winkel', '', '+31 20 1234567', ''), ('Daan Visser', 'Chauffeur', 'Bezorging', '', '06 34567890', ''),
    ('Eva Smit', 'Administratie', 'Kantoor', '0031645678901', '020 123 45 67', ''), ('Finn Meijer', 'Verkoop', 'Winkel', '', '', 'sync'),
    ('Gijs de Boer', 'Eigenaar', 'Directie', '+31 6 56789012', '', 'admin'), ('Gast Extern', '', '', '', '', 'gast'), ('Info', '', '', '', '', 'zonder'),
]


class NepGraph:
    def __init__(self, dom: str = 'korenaar.test'):
        self.calls: list = []
        self.u = {}
        for n, (naam, f, a, m, v, soort) in enumerate(_RIJ):
            self.u[f'h{n}'] = {'id': f'h{n}', 'displayName': naam, 'mail': f"{naam.split()[0].lower()}@{dom}", 'userPrincipalName': f"{naam.split()[0].lower()}@{dom}",
                               'jobTitle': f or None, 'department': a or None, 'mobilePhone': m or None, 'businessPhones': [v] if v else [], 'accountEnabled': True,
                               'assignedLicenses': [] if soort == 'zonder' else [{'skuId': 'x'}], 'userType': 'Guest' if soort == 'gast' else 'Member',
                               'onPremisesSyncEnabled': True if soort == 'sync' else None, '_s': soort,
                               'onPremisesExtensionAttributes': {f'extensionAttribute{k}': ('K-1042' if k == 15 and not n else None) for k in range(1, 16)}}   # veld 15 is al in gebruik
        self.oud = {k: dict(v) for k, v in self.u.items()}   # de lijst van Microsoft loopt na een wijziging even achter

    def _uit(self, u):
        return {k: v for k, v in u.items() if k != '_s'}

    def all(self, pad):
        self.calls.append(('GET', pad))
        if not pad.startswith('/users?'):
            raise ApiFout('Onbekende opvraging', 400)
        return [self._uit(u) for u in self.oud.values()]

    def get(self, pad):
        self.calls.append(('GET', pad))
        if pad.startswith('/organization?'):
            return {'value': [{'displayName': 'Bakkerij De Korenaar B.V.', 'street': 'Molenweg 1', 'postalCode': '1234 AB', 'city': 'Utrecht',
                               'verifiedDomains': [{'name': 'korenaar.onmicrosoft.com', 'isDefault': False}, {'name': 'korenaar.test', 'isDefault': True}]}]}
        m = re.match(r'/users/(\w+)\?', pad)
        if not m or m.group(1) not in self.u:
            raise ApiFout('Niet gevonden', 404)
        return self._uit(self.u[m.group(1)])

    def patch(self, pad, body):
        self.calls.append(('PATCH', pad, body))
        u = self.u.get(pad.rsplit('/', 1)[1])
        if not u:
            raise ApiFout('Niet gevonden', 404)
        if set(body) - set(_V) or not isinstance(body.get('businessPhones', []), list) or len(body.get('businessPhones', [])) > 1 or '' in body.values():
            raise ApiFout('Invalid value specified for property', 400)
        if u['_s'] == 'sync':
            raise ApiFout('Unable to update the specified properties for on-premises mastered Directory Sync objects.', 400)
        if u['_s'] == 'admin' and {'mobilePhone', 'businessPhones'} & set(body):
            raise ApiFout('Insufficient privileges to complete the operation.', 403)
        eigen = body.pop('onPremisesExtensionAttributes', None)
        if eigen is not None:
            if not isinstance(eigen, dict) or not eigen or any(not re.fullmatch(r'extensionAttribute([1-9]|1[0-5])', k) or v == '' for k, v in eigen.items()):
                raise ApiFout('Invalid value specified for property', 400)
            u['onPremisesExtensionAttributes'] = {**u['onPremisesExtensionAttributes'], **eigen}
        u.update(body)
        return {}


def _svg(kleur: str, tekst: str) -> dict:
    s = (f'<svg xmlns="http://www.w3.org/2000/svg" width="300" height="80"><circle cx="40" cy="40" r="36" fill="{kleur}"/>'
         f'<text x="88" y="53" font-family="Georgia" font-weight="700" font-size="40" fill="{tekst}">Korenaar</text></svg>')
    return {'url': 'data:image/svg+xml;base64,' + base64.b64encode(s.encode()).decode(), 'bron': ''}


def _website(url: str, genoeg: bool = False) -> dict:
    """Testmodus: nooit echt naar een website."""
    if 'korenaar' not in url:
        raise ApiFout('De website laat zich niet automatisch uitlezen.', 403)
    return {'url': url, 'naam': 'Bakkerij De Korenaar', 'adres': 'Broodplein 12, 1234 AB Utrecht', 'telefoon': '030-1234567', 'letter': 'Century Gothic',
            'socials': [{'p': 'Facebook', 'url': 'https://www.facebook.com/voorbeeld'}, {'p': 'Instagram', 'url': 'https://www.instagram.com/voorbeeld'}],
            'cta': {'tekst': 'Bestel online', 'url': 'https://www.korenaar.test/bestellen'}, 'kleuren': ['#b4531a', '#2f5d3a', '#e8b04a'],
            'logos': [_svg('#b4531a', '#2f5d3a'), _svg('#ffffff', '#ffffff')]}


def zet(klanten: list) -> None:
    from . import h_handtekening as HT, h_handtekening_site as HS
    HS.lees_website = _website
    graphs: dict = {}
    logos: dict = {}

    def openen(c, team):
        k = next((k for k in klanten if k['name'] == team['name'] or k.get('domain') in (team.get('domains') or [])), None)
        if not k:
            raise ApiFout(f"Ik kan niet vinden welke Microsoft 365-klant bij {team['name']} hoort. Kies hem hieronder zelf.")
        g = graphs.setdefault(k['id'], NepGraph(k.get('domain') or 'voorbeeld.nl'))
        return types.SimpleNamespace(g=g, tid=k['id'], t=types.SimpleNamespace(naam=k['name'], id=k['id'], weg=lambda *a: None), staat=c.staat, L=c.L)

    def bewaar(tid, data, h):
        logos[h] = data
        return {'drive': 'd', 'item': h}
    HT._open = openen
    HT._klant_van = lambda staat, team, rec: next((k for k in klanten if k['id'] == rec.get('tid') or k['name'] == team['name'] or k.get('domain') in (team.get('domains') or [])), None)
    HT._logo_bewaar = bewaar
    HT._logo_haal = lambda logo: logos[logo['item']]
