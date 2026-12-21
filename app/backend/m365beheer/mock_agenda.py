"""Testmodus: agendarechten met de echte verwerking (h_groepen, common.agenda_recht) op een nep-Exchange.

De nep-Exchange gedraagt zich zoals Exchange Online bij Add/Set/Remove-MailboxFolderPermission (dezelfde weigeringen)
en geeft de uitvoer in de vorm die Exchange Online echt teruggeeft: bij Get-MailboxFolderPermission is User meestal
alleen de weergavenaam (tekst), zonder adres of soort (gezien bij een klant, 21-12-2026). Eén vermelding (extern) komt
als object, zodat die vorm ook getest blijft. Het eerste postvak heeft ook 'overige toegang' (volledige toegang,
verzenden namens met een verborgen gemachtigde-regel, een regel die doorstuurt), zoals bij 'krijgt meldingen maar
heeft geen agendarecht'.
"""
from __future__ import annotations

from types import SimpleNamespace

from . import h_groepen as HG
from .clients import ApiFout
from .mock import API, NAMEN, STAAT, _dom

ROLLEN = {'Owner', 'PublishingEditor', 'Editor', 'PublishingAuthor', 'Author', 'NonEditingAuthor', 'Reviewer', 'Contributor',
          'LimitedDetails', 'AvailabilityOnly', 'None'}
_STAND: dict[str, dict] = {}   # tenant -> {'postvakken', 'groepen', 'rechten', 'toegang', 'regels', 'fwd'}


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
    groepen = [{'PrimarySmtpAddress': 'it@' + d, 'DisplayName': 'IT', 'RecipientTypeDetails': 'MailUniversalSecurityGroup'},
               {'PrimarySmtpAddress': 'alle@' + d, 'DisplayName': 'Alle medewerkers', 'RecipientTypeDetails': 'MailUniversalSecurityGroup'}]
    rechten = {m['PrimarySmtpAddress'].lower(): [{'kind': 'default', 'role': ['AvailabilityOnly'], 'flags': ''},
                                                 {'kind': 'anonymous', 'role': ['None'], 'flags': ''}] for m in pv}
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
    # Overige toegang op het eerste postvak: Gijs volledige toegang, Hanna oude gemachtigde (verzenden namens + verborgen regel)
    toegang = {eerste: {'full': {_persoon(6)[1]}, 'send': set(), 'behalf': {_persoon(7)[1]}}}
    regels = {eerste: [
        {'Identity': eerste + '\\1', 'RuleIdentity': '1', 'Name': 'Schedule+ EMS Interface', 'Enabled': True, 'hidden': True,
         'ForwardTo': [f'"{_persoon(7)[0]}" [SMTP:{_persoon(7)[1]}]'], 'Description': 'Als het bericht een vergaderverzoek of -antwoord is\r\nDoorsturen naar ' + _persoon(7)[0]},
        {'Identity': eerste + '\\2', 'RuleIdentity': '2', 'Name': 'Facturen naar boekhouder', 'Enabled': True, 'hidden': False,
         'RedirectTo': ['"Boekhouder" [SMTP:boekhouder@voorbeeld-extern.nl]'], 'Description': 'Als het onderwerp "factuur" bevat\r\nOmleiden naar boekhouder@voorbeeld-extern.nl'},
        {'Identity': eerste + '\\3', 'RuleIdentity': '3', 'Name': 'Nieuwsbrieven', 'Enabled': True, 'hidden': False,
         'MoveToFolder': 'Nieuwsbrieven', 'Description': 'Verplaatsen naar map Nieuwsbrieven'},
    ]}
    _STAND[tid] = {'postvakken': pv, 'groepen': groepen, 'rechten': rechten, 'toegang': toegang, 'regels': regels, 'fwd': {}}
    return _STAND[tid]


def _uitvoer(r: dict) -> dict:
    """Een rij zoals Exchange Online hem teruggeeft: User als tekst (weergavenaam), behalve bij een externe (object)."""
    if r['kind'] in ('default', 'anonymous'):
        user = 'Default' if r['kind'] == 'default' else 'Anonymous'
    elif r['kind'] == 'external':
        user = {'DisplayName': r['name'], 'UserType': {'Value': 'External'}, 'ADRecipient': None, 'RecipientPrincipal': r['mail']}
    else:
        user = r['name']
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

    def een(self, cmdlet: str, **p):
        r = self.run(cmdlet, **p)
        return r[0] if r else None

    def run(self, cmdlet: str, **p):
        st = _begin()
        if cmdlet == 'Get-Mailbox':
            if p.get('Identity'):
                m = next((m for m in st['postvakken'] if m['PrimarySmtpAddress'].lower() == p['Identity'].lower()), None)
                if not m:
                    raise ApiFout('Mailbox niet gevonden')
                t = st['toegang'].get(m['PrimarySmtpAddress'].lower(), {})
                namen = [next((x['DisplayName'] for x in st['postvakken'] if x['PrimarySmtpAddress'] == a), a) for a in t.get('behalf', ())]
                return [{**m, 'GrantSendOnBehalfTo': namen, **st['fwd'].get(m['PrimarySmtpAddress'].lower(), {})}]
            return [dict(m) for m in st['postvakken']]
        if cmdlet == 'Get-Recipient':
            w = str(p['Identity']).lower()
            for m in st['postvakken'] + st['groepen']:
                if w in (m['PrimarySmtpAddress'].lower(), m['DisplayName'].lower()):
                    return [dict(m)]
            raise ApiFout(f"The operation couldn't be performed because object '{p['Identity']}' couldn't be found.")
        if cmdlet in ('Get-MailboxPermission', 'Get-RecipientPermission'):
            t = st['toegang'].get(p['Identity'].lower(), {})
            if cmdlet == 'Get-MailboxPermission':
                return [{'User': 'NT AUTHORITY\\SELF', 'AccessRights': ['FullAccess'], 'IsInherited': False}] + \
                       [{'User': u, 'AccessRights': ['FullAccess'], 'IsInherited': False, 'Deny': False} for u in t.get('full', ())]
            return [{'Trustee': u, 'AccessRights': ['SendAs']} for u in t.get('send', ())]
        if cmdlet in ('Add-MailboxPermission', 'Remove-MailboxPermission', 'Add-RecipientPermission', 'Remove-RecipientPermission'):
            t = st['toegang'].setdefault(p['Identity'].lower(), {'full': set(), 'send': set(), 'behalf': set()})
            soort = 'full' if 'Mailbox' in cmdlet else 'send'
            wie = str(p.get('User') or p.get('Trustee')).lower()
            (t.setdefault(soort, set()).add if cmdlet.startswith('Add') else t.setdefault(soort, set()).discard)(wie)
            return []
        if cmdlet == 'Set-Mailbox':
            mail = p['Identity'].lower()
            if 'GrantSendOnBehalfTo' in p:
                h = p['GrantSendOnBehalfTo']
                t = st['toegang'].setdefault(mail, {'full': set(), 'send': set(), 'behalf': set()}).setdefault('behalf', set())
                if h.get('Add'):
                    t.add(str(h['Add']).lower())
                if h.get('Remove'):
                    t.discard(str(h['Remove']).lower())
            if 'ForwardingSmtpAddress' in p:
                st['fwd'][mail] = {} if not isinstance(p['ForwardingSmtpAddress'], str) else {'ForwardingSmtpAddress': p['ForwardingSmtpAddress'], 'DeliverToMailboxAndForward': p.get('DeliverToMailboxAndForward')}
            return []
        if cmdlet == 'Get-InboxRule':
            l = st['regels'].get(p['Mailbox'].lower(), [])
            return [{k: v for k, v in g.items() if k != 'hidden'} for g in l if p.get('IncludeHidden') or not g['hidden']]
        if cmdlet in ('Disable-InboxRule', 'Remove-InboxRule'):
            l = st['regels'].get(p['Mailbox'].lower(), [])
            g = next((g for g in l if g['Identity'] == p['Identity']), None)
            if not g:
                raise ApiFout(f"The rule {p['Identity']} couldn't be found.")
            if cmdlet == 'Remove-InboxRule':
                l.remove(g)
            else:
                g['Enabled'] = False
            return []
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
            o = next((m for m in st['postvakken'] + st['groepen'] if wie.lower() in (m['PrimarySmtpAddress'].lower(), m['DisplayName'].lower())), None)
            if o:
                kind = 'group' if 'Group' in str(o['RecipientTypeDetails']) else 'user'
                r = {'kind': kind, 'name': o['DisplayName'], 'mail': o['PrimarySmtpAddress'], 'role': ['None'], 'flags': ''}
            elif '@' in wie:
                r = {'kind': 'external', 'name': wie, 'mail': wie, 'role': ['None'], 'flags': ''}
            else:
                raise ApiFout(f"The user \"{wie}\" was not found. Please make sure you have typed it correctly.")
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


_CACHE: dict = {}


def _ns(c):
    def cache(k, fn, ttl=0, vers=False):
        sleutel = (STAAT.get('tenant'), k)
        if vers or sleutel not in _CACHE:
            _CACHE[sleutel] = fn()
        return _CACHE[sleutel]
    t = SimpleNamespace(id=STAAT.get('tenant') or 't', agenda_cache={}, cache=cache, markeer=lambda *a: None, _cache={})
    return SimpleNamespace(x=_NepAgendaExo(), t=t, L=c.L, exo_ok=True)


def _postvak_van_agenda(b: dict) -> bool:
    return str(b.get('mail') or b.get('mailbox') or '').lower() in _begin()['rechten']


_OUD = {k: API.get(k) for k in ('shared.member.set', 'fwd.set', 'group.remove')}
API['cal.mailboxes'] = lambda c, b: HG.cal_mailboxes(_ns(c), b)
API['cal.get'] = lambda c, b: HG.cal_get(_ns(c), b)
API['cal.set'] = lambda c, b: HG.cal_set(_ns(c), b)
API['cal.remove'] = lambda c, b: HG.cal_remove(_ns(c), b)
API['cal.extra'] = lambda c, b: HG.cal_extra(_ns(c), b)
API['cal.rule'] = lambda c, b: HG.cal_rule(_ns(c), b)
API['group.remove'] = lambda c, b: HG.group_remove(_ns(c), b) if b.get('type') == 'Gedeeld postvak' and _postvak_van_agenda(b) else _OUD['group.remove'](c, b)
API['shared.member.set'] = lambda c, b: HG.shared_member_set(_ns(c), b) if _postvak_van_agenda(b) else _OUD['shared.member.set'](c, b)


def _fwd(c, b):
    """Doorsturen uitzetten op een postvak uit deze testgegevens: echte verwerking; anders de bestaande testmodus."""
    if not _postvak_van_agenda(b):
        return _OUD['fwd.set'](c, b)
    from . import h_afwezig
    ns = _ns(c)
    ns.t.weg = lambda *a: None
    return h_afwezig.fwd_set(ns, b)


API['fwd.set'] = _fwd
