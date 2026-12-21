"""Testmodus: agendarechten met de echte verwerking (h_groepen, common.agenda_recht) op een nep-Exchange.

De nep-Exchange gedraagt zich zoals Exchange Online bij Add/Set/Remove-MailboxFolderPermission (dezelfde weigeringen),
en geeft de uitvoer in de vormen die de REST-API kan teruggeven (User als object of tekst, enums als {'Value': ...},
SharingPermissionFlags als tekst). Zo test de interface ook rechten die je niet kunt aanvinken en aangepaste rechten.
"""
from __future__ import annotations

from types import SimpleNamespace

from . import h_groepen as HG
from .clients import ApiFout
from .mock import API, NAMEN, STAAT, _dom

ROLLEN = {'Owner', 'PublishingEditor', 'Editor', 'PublishingAuthor', 'Author', 'NonEditingAuthor', 'Reviewer', 'Contributor',
          'LimitedDetails', 'AvailabilityOnly', 'None'}
_STAND: dict[str, dict] = {}   # tenant -> {'postvakken': [...], 'rechten': {mail: [rij]}}


def _persoon(i: int) -> tuple[str, str]:
    n = NAMEN[i]
    return n, n.split()[0].lower() + '.' + n.split()[-1].lower() + '@' + _dom()


def _begin() -> dict:
    tid = STAAT.get('tenant') or 't'
    if tid in _STAND:
        return _STAND[tid]
    d = _dom()
    pv = [{'PrimarySmtpAddress': _persoon(i)[1], 'DisplayName': _persoon(i)[0], 'RecipientTypeDetails': 'UserMailbox'} for i in range(8)]
    pv += [{'PrimarySmtpAddress': 'info@' + d, 'DisplayName': 'Info', 'RecipientTypeDetails': 'SharedMailbox'},
           {'PrimarySmtpAddress': 'vergaderruimte@' + d, 'DisplayName': 'Vergaderruimte 1e verdieping', 'RecipientTypeDetails': 'RoomMailbox'},
           {'PrimarySmtpAddress': 'beamer@' + d, 'DisplayName': 'Beamer', 'RecipientTypeDetails': {'Value': 'EquipmentMailbox'}}]
    rechten = {}
    for m in pv:
        rechten[m['PrimarySmtpAddress'].lower()] = [
            {'kind': 'default', 'role': ['AvailabilityOnly'], 'flags': ''},
            {'kind': 'anonymous', 'role': ['None'], 'flags': ''},
        ]
    eerste = pv[0]['PrimarySmtpAddress'].lower()
    rechten[eerste] = [
        {'kind': 'default', 'role': ['Editor'], 'flags': ''},
        {'kind': 'anonymous', 'role': ['None'], 'flags': ''},
        {'kind': 'group', 'name': 'IT', 'mail': 'it@' + d, 'role': ['Reviewer'], 'flags': ''},
        {'kind': 'group', 'name': 'Alle medewerkers', 'mail': 'alle@' + d, 'role': ['Reviewer'], 'flags': ''},
        {'kind': 'user', 'name': _persoon(1)[0], 'mail': _persoon(1)[1], 'role': ['Editor'], 'flags': 'Delegate, CanViewPrivateItems'},
        {'kind': 'user', 'name': _persoon(2)[0], 'mail': _persoon(2)[1], 'role': ['Editor'], 'flags': 'Delegate'},
        {'kind': 'user', 'name': _persoon(3)[0], 'mail': _persoon(3)[1], 'role': ['Editor'], 'flags': ''},
        {'kind': 'user', 'name': _persoon(4)[0], 'mail': _persoon(4)[1], 'role': ['LimitedDetails'], 'flags': ''},
        {'kind': 'user', 'name': _persoon(5)[0], 'mail': _persoon(5)[1], 'role': ['ReadItems', 'FolderVisible', 'CreateItems'], 'flags': ''},
        {'kind': 'external', 'name': 'Partner Extern', 'mail': 'planning@partner-voorbeeld.nl', 'role': ['Reviewer'], 'flags': ''},
        {'kind': 'unknown', 'name': 'NT:S-1-5-21-1111-2222-3333-1104', 'mail': '', 'role': ['Author'], 'flags': ''},
    ]
    _STAND[tid] = {'postvakken': pv, 'rechten': rechten}
    return _STAND[tid]


def _uitvoer(r: dict) -> dict:
    """Een rij in de vorm van de Exchange REST-uitvoer."""
    if r['kind'] in ('default', 'anonymous'):
        naam = 'Default' if r['kind'] == 'default' else 'Anonymous'
        user = {'DisplayName': naam, 'UserType': {'Value': naam}, 'ADRecipient': None}
    elif r['kind'] == 'unknown':
        user = r['name']   # zoals bij een verweesde vermelding: alleen tekst
    else:
        rt = {'group': 'MailUniversalSecurityGroup', 'user': 'UserMailbox', 'external': ''}[r['kind']]
        user = {'DisplayName': r['name'], 'UserType': {'Value': 'External' if r['kind'] == 'external' else 'Internal'},
                'ADRecipient': {'PrimarySmtpAddress': r['mail'], 'RecipientTypeDetails': rt} if rt else None,
                'RecipientPrincipal': r['mail'] if r['kind'] == 'external' else None}
    return {'FolderName': 'Agenda', 'User': user, 'AccessRights': list(r['role']), 'SharingPermissionFlags': r['flags'] or None}


class _NepAgendaExo:
    def _lijst(self, identity: str) -> list[dict]:
        mail = identity.split(':', 1)[0].lower()
        st = _begin()
        if mail not in st['rechten']:
            raise ApiFout(f"The operation couldn't be performed because '{mail}' couldn't be found.")
        return st['rechten'][mail]

    def _zoek(self, lijst: list[dict], wie: str) -> dict | None:
        w = wie.lower()
        for r in lijst:
            if r['kind'] in ('default', 'anonymous') and w == r['kind']:
                return r
            if w and (w == (r.get('mail') or '').lower() or w == (r.get('name') or '').lower()):
                return r
        return None

    def run(self, cmdlet: str, **p):
        st = _begin()
        if cmdlet == 'Get-Mailbox':
            return [dict(m) for m in st['postvakken']]
        if cmdlet == 'Get-MailboxFolderStatistics':
            if p['Identity'].lower() not in st['rechten']:
                raise ApiFout('Mailbox niet gevonden')
            return [{'FolderType': 'Inbox', 'FolderPath': '/Postvak IN'}, {'FolderType': 'Calendar', 'FolderPath': '/Agenda'}]
        lijst = self._lijst(p['Identity'])
        if cmdlet == 'Get-MailboxFolderPermission':
            if p.get('User'):
                r = self._zoek(lijst, p['User'])
                if not r:
                    raise ApiFout(f"There is no existing permission entry found for user: {p['User']}.")
                return [_uitvoer(r)]
            return [_uitvoer(r) for r in lijst]
        wie = str(p.get('User') or '')
        r = self._zoek(lijst, wie)
        if cmdlet == 'Remove-MailboxFolderPermission':
            if not r:
                raise ApiFout(f'There is no existing permission entry found for user: {wie}.')
            if r['kind'] in ('default', 'anonymous'):
                raise ApiFout('The Default and Anonymous permissions cannot be removed.')
            lijst.remove(r)
            return []
        rol = (p.get('AccessRights') or ['None'])[0]
        vl = str(p.get('SharingPermissionFlags') or '')
        if rol not in ROLLEN:
            raise ApiFout(f'Cannot bind parameter AccessRights: {rol}')
        if cmdlet == 'Add-MailboxFolderPermission':
            if r:
                raise ApiFout(f'An existing permission entry was found for user: {wie}.')
            mail = wie if '@' in wie else ''
            if mail.split('@')[0] in ('it', 'alle'):
                kind, naam = 'group', mail.split('@')[0].upper()
            elif mail.lower().endswith('@' + _dom()):
                kind = 'user'
                naam = next((m['DisplayName'] for m in st['postvakken'] if m['PrimarySmtpAddress'].lower() == mail.lower()), mail)
            elif mail:
                kind, naam = 'external', mail
            else:
                raise ApiFout(f"The user \"{wie}\" was not found. Please make sure you have typed it correctly.")
            r = {'kind': kind, 'name': naam, 'mail': mail, 'role': ['None'], 'flags': ''}
            nieuw = True
        else:
            if not r:
                raise ApiFout(f'There is no existing permission entry found for user: {wie}.')
            nieuw = False
        # Dezelfde weigeringen als Exchange Online
        if r['kind'] == 'anonymous' and rol not in ('None', 'AvailabilityOnly', 'LimitedDetails', 'Reviewer'):
            raise ApiFout('The access rights for Anonymous are invalid.')
        if 'Delegate' in vl and (rol != 'Editor' or r['kind'] != 'user'):
            raise ApiFout('SharingPermissionFlags Delegate can only be set for a user with Editor access rights.')
        if 'CanViewPrivateItems' in vl and 'Delegate' not in vl:
            raise ApiFout('CanViewPrivateItems can only be set together with Delegate.')
        if 'SharingPermissionFlags' not in p and r['flags'] and rol != 'Editor':
            raise ApiFout('A delegate must have Editor access rights. Remove the Delegate flag first.')
        if p.get('SendNotificationToUser') and r['kind'] != 'user':
            raise ApiFout('SendNotificationToUser can only be used for a user.')
        r['role'] = [rol]
        if 'SharingPermissionFlags' in p:
            r['flags'] = '' if vl == 'None' else vl.replace(',', ', ')
        if nieuw:
            lijst.append(r)
        return []


def _ns(c):
    t = SimpleNamespace(id=STAAT.get('tenant') or 't', agenda_cache={}, cache=lambda k, fn, ttl=0, vers=False: fn(), markeer=lambda *a: None)
    return SimpleNamespace(x=_NepAgendaExo(), t=t, L=c.L, exo_ok=True)


API['cal.mailboxes'] = lambda c, b: HG.cal_mailboxes(_ns(c), b)
API['cal.get'] = lambda c, b: HG.cal_get(_ns(c), b)
API['cal.set'] = lambda c, b: HG.cal_set(_ns(c), b)
API['cal.remove'] = lambda c, b: HG.cal_remove(_ns(c), b)
