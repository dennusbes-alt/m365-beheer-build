"""Agendarechten, groepen en gedeelde postvakken."""
from __future__ import annotations

import logging
import re
from typing import Any

from . import common as C
from .clients import ApiFout, parallel, hashtabel
from .context import Ctx, api

SPECIAAL = {'Default', 'Standaard', 'Anonymous', 'Anoniem'}
log = logging.getLogger('m365beheer')
_GELOGD = set()

RECHT_NL = {'ReadItems': 'items lezen', 'CreateItems': 'items maken', 'EditOwnedItems': 'eigen items bewerken',
            'DeleteOwnedItems': 'eigen items verwijderen', 'EditAllItems': 'alle items bewerken', 'DeleteAllItems': 'alle items verwijderen',
            'CreateSubfolders': 'submappen maken', 'FolderOwner': 'mapeigenaar', 'FolderContact': 'mapcontactpersoon',
            'FolderVisible': 'map zien'}
POSTVAK_SOORT = {'UserMailbox': 'user', 'SharedMailbox': 'shared', 'RoomMailbox': 'room', 'EquipmentMailbox': 'equipment'}


def _velden_loggen(soort: str, d: Any) -> None:
    """Eén keer per soort de veldnamen (nooit waarden) in het logboek, om de vorm van de REST-uitvoer te kunnen controleren."""
    if soort not in _GELOGD and isinstance(d, dict) and d:   # lege vermelding (bijv. Standaard) zegt niets
        _GELOGD.add(soort)
        log.info('Agendarecht %s: velden %s', soort, sorted(d.keys()))


def _gebruiker_van_recht(p: dict) -> tuple[str, str, str]:
    """Naam, sleutel (mailadres indien bekend) en soort (default, anonymous, user, group, external, unknown)
    uit een MailboxFolderPermission. Het veld User kan een object of tekst zijn."""
    u = p.get('User')
    naam = str(p.get('UserDisplayName') or '')
    sleutel = ''
    utype = ''
    rtype = ''
    if isinstance(u, dict):
        _velden_loggen('User', u)
        naam = naam or str(u.get('DisplayName') or '')
        utype = str(C._waarde(u.get('UserType')) or '')
        r = u.get('ADRecipient') or {}
        if isinstance(r, dict):
            _velden_loggen('ADRecipient', r)
            sleutel = str(r.get('PrimarySmtpAddress') or '')
            rtype = str(C._waarde(r.get('RecipientTypeDetails')) or C._waarde(r.get('RecipientType')) or '')
        rp = u.get('RecipientPrincipal')
        if not sleutel and isinstance(rp, str):
            sleutel = rp
    elif u:
        naam = naam or str(u)
    naam = naam or 'Onbekend'
    if utype in ('Default', 'Anonymous') or (not sleutel and naam in SPECIAAL):
        k = utype if utype in ('Default', 'Anonymous') else C.SPECIAAL_WIE[naam.lower()]
        return k, k, k.lower()
    if naam.upper().startswith(('NT:S-', 'S-1-5-')) and not rtype:
        soort = 'orphan'   # verweesde vermelding (verwijderde gebruiker of groep)
    elif 'group' in rtype.lower():
        soort = 'group'
    elif utype == 'External':
        soort = 'external'
    elif rtype or utype == 'Internal':
        soort = 'user'
    else:
        soort = 'unknown'
    return naam, sleutel or naam, soort


def _rij(p: dict) -> dict:
    naam, sleutel, soort = _gebruiker_van_recht(p)
    ar = C.agenda_rechten(p.get('AccessRights'))
    vl = C.agenda_vlaggen(p.get('SharingPermissionFlags'))
    rol = ar[0] if len(ar) == 1 and ar[0] in C.AGENDA_ROLLEN else ('None' if not ar else 'Custom')
    return {'name': naam, 'key': sleutel, 'kind': soort, 'role': rol, 'rights': ar,
            'rightsText': ', '.join(RECHT_NL.get(x, x) for x in ar), 'delegate': 'Delegate' in vl,
            'priv': 'CanViewPrivateItems' in vl, 'flags': vl, 'special': soort in ('default', 'anonymous')}


@api('cal.mailboxes')
def cal_mailboxes(c: Ctx, b: dict) -> dict:
    """Alle postvakken met een agenda: personen, gedeelde postvakken, ruimtes en apparatuur."""
    x = c.x

    def ophalen() -> list[dict]:
        l = [{'mail': str(m.get('PrimarySmtpAddress') or ''), 'name': str(m.get('DisplayName') or ''),
              'kind': POSTVAK_SOORT.get(str(C._waarde(m.get('RecipientTypeDetails'))), 'user')}
             for m in x.run('Get-Mailbox', RecipientTypeDetails=list(POSTVAK_SOORT), ResultSize='Unlimited')]
        return sorted([m for m in l if m['mail']], key=lambda m: m['name'].lower())
    return {'mailboxes': c.t.cache('agendapostvakken', ophalen, C.TTL_GROEPEN, bool(b.get('fresh')))}


ONTV_TTL = 600   # opgezochte namen 10 minuten onthouden


def _ontvanger(c: Ctx, naam: str) -> dict | None:
    """Een naam of adres uit een agendarecht opzoeken in Exchange (Get-Recipient). Exchange Online geeft bij
    Get-MailboxFolderPermission de persoon vaak alleen als weergavenaam terug, zonder adres of soort."""
    x = c.x

    def zoek() -> dict | None:
        try:
            r = x.een('Get-Recipient', Identity=naam)
        except ApiFout:
            return None   # niet gevonden of de naam is niet uniek
        if not r:
            return None
        return {'mail': str(r.get('PrimarySmtpAddress') or ''), 'name': str(r.get('DisplayName') or naam),
                'type': str(C._waarde(r.get('RecipientTypeDetails')) or C._waarde(r.get('RecipientType')) or '')}
    return c.t.cache('ontv:' + naam.lower(), zoek, ONTV_TTL)


def _soort_van(rtype: str) -> str:
    t = rtype.lower()
    if 'group' in t:
        return 'group'
    if 'mailbox' in t:   # UserMailbox, SharedMailbox, RoomMailbox, ...
        return 'user'
    if t in ('mailuser', 'mailcontact', 'guestmailuser') or 'contact' in t:
        return 'external'
    return 'user' if t else 'unknown'


def _aanvullen(c: Ctx, rijen: list[dict]) -> None:
    """Rijen zonder adres of soort aanvullen via Get-Recipient (alle tegelijk)."""
    open_ = [r for r in rijen if r['kind'] == 'unknown']
    if not open_:
        return
    gevonden = parallel({r['key']: (lambda n=r['key']: _ontvanger(c, n)) for r in open_})
    for r in open_:
        o = gevonden.get(r['key'])
        if isinstance(o, dict):
            r['kind'] = _soort_van(o['type'])
            r['key'] = o['mail'] or r['key']
            r['name'] = o['name'] or r['name']
        elif '@' in r['key']:
            r['kind'] = 'external'   # adres dat Exchange niet als ontvanger kent: iemand buiten de organisatie


@api('cal.get')
def cal_get(c: Ctx, b: dict) -> dict:
    fid = C.agenda_id(c, b['mailbox'])
    ruw = c.x.run('Get-MailboxFolderPermission', Identity=fid)
    if ruw:
        _velden_loggen('vermelding', ruw[0])
    rijen = [_rij(p) for p in ruw]
    _aanvullen(c, rijen)
    volg = {'default': 0, 'anonymous': 1}
    rijen.sort(key=lambda r: (volg.get(r['kind'], 2), r['name'].lower()))
    return {'rights': rijen, 'folder': fid.split(':', 1)[-1].lstrip('\\')}


_ADRES = re.compile(r'SMTP:([^\]\s>]+)', re.I)


def _doelen(v) -> list[str]:
    """Ontvangers uit een regel (ForwardTo e.d.): '"Naam" [SMTP:adres]' -> adres, anders de naam."""
    uit = []
    for x in (v if isinstance(v, list) else [v] if v else []):
        t = str(x)
        m = _ADRES.search(t)
        uit.append(m.group(1) if m else t.split('[')[0].strip().strip('"') or t)
    return uit


@api('cal.extra')
def cal_extra(c: Ctx, b: dict) -> dict:
    """Alles buiten de agendarechten waardoor iemand meldingen, vergaderverzoeken of herinneringen van dit postvak kan
    krijgen: volledige toegang (postvak in Outlook, herinneringen), verzenden namens (oude gemachtigde in Outlook classic),
    doorsturen op het postvak en regels die doorsturen (ook verborgen regels, zoals de gemachtigde-regel)."""
    mail = str(b['mailbox'])
    x = c.x
    r = parallel({
        'rechten': lambda: C._rechten_van(x, mail),   # niet in de rechtenkaart: die is alleen voor gedeelde postvakken
        'namens': lambda: _namens(c, mail),
        'postvak': lambda: x.een('Get-Mailbox', Identity=mail) or {},
        'regels': lambda: x.run('Get-InboxRule', Mailbox=mail, IncludeHidden=True),
        'zichtbaar': lambda: x.run('Get-InboxRule', Mailbox=mail),
    })
    fouten = {k: str(v) for k, v in r.items() if isinstance(v, Exception)}
    for k, v in fouten.items():
        log.info('cal.extra %s: %s', k, v)
    toegang = {}
    if not isinstance(r['rechten'], Exception):
        for u in r['rechten']['full']:
            toegang.setdefault(u.lower(), {'key': u})['full'] = True
        for u in r['rechten']['send']:
            toegang.setdefault(u.lower(), {'key': u})['send'] = True
    if isinstance(r['namens'], set):
        for u in r['namens']:
            toegang.setdefault(u.lower(), {'key': u})['behalf'] = True
    mb = r['postvak'] if isinstance(r['postvak'], dict) else {}
    fwd = {'smtp': re.sub(r'(?i)^smtp:', '', str(mb.get('ForwardingSmtpAddress') or '')),
           'address': str(mb.get('ForwardingAddress') or ''), 'keep': bool(mb.get('DeliverToMailboxAndForward'))}
    zichtbaar = set()
    if isinstance(r['zichtbaar'], list):
        zichtbaar = {str(g.get('RuleIdentity') or g.get('Identity') or g.get('Name')) for g in r['zichtbaar']}
    regels = []
    for g in (r['regels'] if isinstance(r['regels'], list) else []):
        doel = {'forward': _doelen(g.get('ForwardTo')), 'redirect': _doelen(g.get('RedirectTo')),
                'attachment': _doelen(g.get('ForwardAsAttachmentTo'))}
        if not any(doel.values()):
            continue   # alleen regels die iets naar een ander sturen
        rid = str(g.get('RuleIdentity') or g.get('Identity') or g.get('Name'))
        regels.append({'id': str(g.get('Identity') or rid), 'name': str(g.get('Name') or ''), 'enabled': g.get('Enabled') is not False,
                       'hidden': isinstance(r['zichtbaar'], list) and rid not in zichtbaar,
                       'to': doel, 'text': str(g.get('Description') or '')[:600]})
    return {'access': sorted(toegang.values(), key=lambda t: t['key'].lower()), 'forward': fwd, 'rules': regels,
            'errors': {k: v[:300] for k, v in fouten.items()}}


@api('cal.rule')
def cal_rule(c: Ctx, b: dict) -> dict:
    """Een regel in een postvak uitzetten of verwijderen (Disable-/Remove-InboxRule)."""
    mail, rid = str(b['mailbox']), str(b['id'])
    if b.get('action') == 'remove':
        c.x.run('Remove-InboxRule', Mailbox=mail, Identity=rid, Confirm=False)
        c.L(f"Regel '{b.get('name') or rid}' verwijderd uit {mail}.")
    else:
        c.x.run('Disable-InboxRule', Mailbox=mail, Identity=rid, Confirm=False)
        c.L(f"Regel '{b.get('name') or rid}' uitgezet in {mail}.")
    return {}


@api('cal.set')
def cal_set(c: Ctx, b: dict) -> dict:
    doel = list(b.get('targets') or [])
    if b.get('mutual'):
        paren = [(o, g) for o in doel for g in doel if o.lower() != g.lower()]
    else:
        wie = str(b.get('who') or '').strip()
        if not wie:
            raise ApiFout('Kies wie het recht krijgt.')
        paren = [(o, wie) for o in doel if o.lower() != wie.lower()]
    if not paren:
        raise ApiFout('Er is niets in te stellen (iemand heeft altijd al volledige toegang tot de eigen agenda).')
    fouten = []
    for postvak, wie in paren:
        try:
            C.agenda_recht(c, postvak, wie, b['role'], bool(b.get('delegate')), bool(b.get('priv')), bool(b.get('notify')))
            from .h_sessie import AGENDA_ROLLEN
            rol = dict(AGENDA_ROLLEN).get(b['role'], b['role']).split(' - ')[0]
            naam = {'default': 'Standaard (iedereen)', 'anonymous': 'Anoniem'}.get(str(wie).lower(), wie)
            extra = ' als gemachtigde' if b['role'] == 'Editor' and b.get('delegate') else ''
            extra += ' (ook privé-afspraken)' if extra and b.get('priv') else ''
            c.L(f"{naam} heeft nu {rol}{extra} op de agenda van {postvak}" + (', met melding.' if b.get('notify') else '.'))
        except ApiFout as e:
            c.L(f'FOUT {wie} op {postvak}: {e}')
            fouten.append(f'{wie} op {postvak}: {e}')
    if fouten and len(fouten) == len(paren):
        raise ApiFout('Niet gelukt: ' + '; '.join(fouten[:5]) + (f' (en nog {len(fouten) - 5})' if len(fouten) > 5 else ''))
    return {'done': len(paren) - len(fouten), 'errors': fouten}


@api('cal.remove')
def cal_remove(c: Ctx, b: dict) -> dict:
    fid = C.agenda_id(c, b['mailbox'])
    fouten = []
    for k in b.get('users') or []:
        if C.SPECIAAL_WIE.get(str(k).lower()):
            fouten.append(f'{k}: Standaard en Anoniem kun je niet verwijderen, alleen op Geen toegang zetten')
            continue
        try:
            c.x.run('Remove-MailboxFolderPermission', Identity=fid, User=k, Confirm=False)
            c.L(f'Rechten van {k} verwijderd.')
        except ApiFout as e:
            c.L(f'FOUT {k}: {e}')
            fouten.append(f'{k}: {e}')
    if fouten:
        raise ApiFout('Niet gelukt: ' + '; '.join(fouten))
    return {}


@api('groups.list')
def groups_list(c: Ctx, b: dict) -> dict:
    l = list(C.groepen(c, vers=bool(b.get('fresh'))))
    s = [{'id': m['mail'], 'name': m['name'], 'mail': m['mail'], 'type': 'Gedeeld postvak', 'sync': False, 'edit': True}
         for m in C.gedeeld_lijst(c, vers=bool(b.get('fresh')))]
    return {'groups': l + s}


@api('group.members')
def group_members(c: Ctx, b: dict) -> dict:
    rows = []
    ty = b.get('type')
    if ty in ('M365', 'Beveiliging', 'Dynamisch'):
        for m in c.g.all(f"/groups/{b['id']}/members?$select=id,displayName,userPrincipalName,mail&$top=999"):
            soort = {'user': 'Gebruiker', 'group': 'Groep', 'device': 'Apparaat'}.get(
                str(m.get('@odata.type', '')).replace('#microsoft.graph.', ''), 'Overig')
            rows.append({'id': m['id'], 'key': m.get('userPrincipalName') or m.get('mail') or '', 'name': m.get('displayName') or '', 'info': soort})
    elif ty == 'Gedeeld postvak':
        r = parallel({'rechten': lambda: C.rechten_van_postvak(c, b['mail']), 'namens': lambda: _namens(c, b['mail'])})
        if isinstance(r['rechten'], Exception):
            raise r['rechten']
        rechten = r['rechten']
        namens = r['namens'] if isinstance(r['namens'], set) else set()
        for u in sorted(rechten['full'] | rechten['send'] | namens):
            full, send, behalf = u in rechten['full'], u in rechten['send'], u in namens
            info = ', '.join(x for x, ok in (('Volledige toegang', full), ('Verzenden als', send), ('Verzenden namens', behalf)) if ok)
            rows.append({'id': u, 'key': u, 'name': u, 'info': info, 'full': full, 'send': send, 'behalf': behalf})
    else:
        for m in c.x.run('Get-DistributionGroupMember', Identity=b['mail'], ResultSize='Unlimited'):
            adres = str(m.get('PrimarySmtpAddress') or '')
            rows.append({'id': adres, 'key': adres, 'name': m.get('DisplayName') or adres, 'info': str(m.get('RecipientType') or '')})
    return {'members': rows}


def _namens(c: Ctx, mail: str) -> set[str]:
    """Wie mag 'verzenden namens' (GrantSendOnBehalfTo). Exchange geeft namen terug; die worden e-mailadressen."""
    mb = c.x.een('Get-Mailbox', Identity=mail) or {}
    namen = [str(n) for n in (mb.get('GrantSendOnBehalfTo') or []) if str(n).strip()]
    if not namen:
        return set()
    x = c.x
    r = parallel({n: (lambda n=n: x.een('Get-Recipient', Identity=n)) for n in namen})
    return {str((v or {}).get('PrimarySmtpAddress') or k).lower() for k, v in r.items() if not isinstance(v, Exception)}


@api('shared.member.set')
def shared_member_set(c: Ctx, b: dict) -> dict:
    """Rechten van één persoon op een gedeeld postvak aanpassen (zoals Add/Remove-MailboxPermission, -RecipientPermission
    en Set-Mailbox -GrantSendOnBehalfTo). Automapping is niet uit te lezen; is er een keuze gemaakt, dan wordt volledige
    toegang opnieuw gezet met die automapping."""
    mail, wie = str(b['mail']), str(b['key'])
    was = b.get('was') or {}
    full, send, behalf = bool(b.get('full')), bool(b.get('send')), bool(b.get('behalf'))
    auto = b.get('auto')   # None = ongewijzigd, True/False = aan/uit
    x = c.x
    if not (full or send or behalf):
        raise ApiFout('Laat minimaal een recht aan, of verwijder de persoon uit de lijst.')
    gedaan: list[str] = []
    try:
        _gedeeld_zetten(x, mail, wie, was, full, send, behalf, auto, gedaan)
    except ApiFout as e:
        if not gedaan:
            raise
        c.t.weg('gedeeldrechten')   # half gelukt: de bewaarde rechten kloppen niet meer
        raise ApiFout(f"{wie}: {', '.join(gedaan)} is gelukt, de rest niet. Vernieuw het scherm en stel het opnieuw in. (Microsoft meldt: {e})", e.status) from e
    # Bewaarde rechtenkaart bijwerken (voor het scherm Gebruikers)
    C.rechten_bijwerken(c, mail, wie, full and not was.get('full'), send and not was.get('send'), erbij=True)
    C.rechten_bijwerken(c, mail, wie, was.get('full') and not full, was.get('send') and not send, erbij=False)
    c.L(f"{wie}: {', '.join(gedaan) if gedaan else 'niets gewijzigd'}.")
    return {}


def _gedeeld_zetten(x, mail: str, wie: str, was: dict, full: bool, send: bool, behalf: bool, auto, gedaan: list[str]) -> None:
    """Alleen wat verandert; 'gedaan' houdt bij wat al gelukt is, ook als Microsoft halverwege weigert."""
    if full and (not was.get('full') or auto is not None):
        if was.get('full'):   # automapping wijzigen: eerst weghalen, dan opnieuw met de gekozen automapping
            x.run('Remove-MailboxPermission', Identity=mail, User=wie, AccessRights=['FullAccess'], InheritanceType='All', Confirm=False)
            gedaan.append('volledige toegang weggehaald')
        x.run('Add-MailboxPermission', Identity=mail, User=wie, AccessRights=['FullAccess'], InheritanceType='All',
              AutoMapping=True if auto is None else bool(auto))
        gedaan[:] = []   # opnieuw gezet: het weghalen hierboven hoeft niemand te zien
        gedaan.append('volledige toegang' + ('' if auto is None else f" (automapping {'aan' if auto else 'uit'})"))
    elif not full and was.get('full'):
        x.run('Remove-MailboxPermission', Identity=mail, User=wie, AccessRights=['FullAccess'], InheritanceType='All', Confirm=False)
        gedaan.append('volledige toegang weggehaald')
    if send != bool(was.get('send')):
        if send:
            x.run('Add-RecipientPermission', Identity=mail, Trustee=wie, AccessRights=['SendAs'], Confirm=False)
        else:
            x.run('Remove-RecipientPermission', Identity=mail, Trustee=wie, AccessRights=['SendAs'], Confirm=False)
        gedaan.append('verzenden als ' + ('aan' if send else 'uit'))
    if behalf != bool(was.get('behalf')):
        x.run('Set-Mailbox', Identity=mail, GrantSendOnBehalfTo=hashtabel(**({'Add': wie} if behalf else {'Remove': wie})))
        gedaan.append('verzenden namens ' + ('aan' if behalf else 'uit'))


@api('group.add')
def group_add(c: Ctx, b: dict) -> dict:
    u = C.gebruiker(c, b['userId'])
    if b.get('type') == 'Gedeeld postvak':
        if not (b.get('full') or b.get('send') or b.get('behalf')):
            raise ApiFout('Vink minimaal een recht aan.')
        C.gedeeld_rechten(c, b['mail'], u['userPrincipalName'], bool(b.get('full')), bool(b.get('send')), bool(b.get('auto')))
        if b.get('behalf'):
            c.x.run('Set-Mailbox', Identity=b['mail'], GrantSendOnBehalfTo=hashtabel(Add=u['userPrincipalName']))
        C.rechten_bijwerken(c, b['mail'], u['userPrincipalName'], bool(b.get('full')), bool(b.get('send')), erbij=True)
    else:
        C.lid_toevoegen(c, b['type'], b['id'], b.get('mail') or '', u)
    c.L(f"{u.get('displayName')} toegevoegd.")
    return {}


@api('group.remove')
def group_remove(c: Ctx, b: dict) -> dict:
    gedeeld = b.get('type') == 'Gedeeld postvak'
    x = c.x if gedeeld or b.get('type') in ('Distributielijst', 'Mail-beveiliging') else None

    def een(m: dict) -> None:
        if gedeeld:
            if m.get('full'):
                x.run('Remove-MailboxPermission', Identity=b['mail'], User=m['key'], AccessRights=['FullAccess'], InheritanceType='All', Confirm=False)
            if m.get('send'):
                x.run('Remove-RecipientPermission', Identity=b['mail'], Trustee=m['key'], AccessRights=['SendAs'], Confirm=False)
            if m.get('behalf'):
                x.run('Set-Mailbox', Identity=b['mail'], GrantSendOnBehalfTo=hashtabel(Remove=m['key']))
            C.rechten_bijwerken(c, b['mail'], m['key'], bool(m.get('full')), bool(m.get('send')), erbij=False)
        else:
            C.lid_verwijderen(c, b['type'], b['id'], b.get('mail') or '', {'id': m['id'], 'userPrincipalName': m['key']})

    leden = list(b.get('members') or [])
    # Alle leden tegelijk verwijderen in plaats van een voor een
    uitkomst = parallel({str(i): (lambda m=m: een(m)) for i, m in enumerate(leden)})
    for i, m in enumerate(leden):
        r = uitkomst[str(i)]
        c.L(f"FOUT {m.get('name')}: {r}" if isinstance(r, Exception) else f"{m.get('name')} verwijderd.")
    return {}


@api('group.rename')
def group_rename(c: Ctx, b: dict) -> dict:
    """v2.139: weergavenaam van een groep of gedeeld postvak wijzigen. Het e-mailadres, de leden en de rechten blijven zoals ze zijn."""
    naam, ty = ' '.join(str(b.get('newName') or '').split()), b.get('type')
    if not naam:
        raise ApiFout('Vul een naam in.')
    if len(naam) > 256:
        raise ApiFout('De naam is te lang (maximaal 256 tekens).')
    try:
        if ty in ('M365', 'Beveiliging', 'Dynamisch'):
            c.g.patch(f"/groups/{b['id']}", {'displayName': naam})
        elif ty in ('Distributielijst', 'Mail-beveiliging'):
            c.x.run('Set-DistributionGroup', Identity=b['mail'], DisplayName=naam, BypassSecurityGroupManagerCheck=True)
        elif ty == 'Gedeeld postvak':
            c.x.run('Set-Mailbox', Identity=b['mail'], DisplayName=naam)
        else:
            raise ApiFout('Van dit type kan de naam hier niet gewijzigd worden.')
    except ApiFout as e:
        if re.search(r'on-premises|write scope|dirsync|synchroni[sz]ed', str(e), re.I):
            raise ApiFout('Deze komt van de eigen server van de klant (Active Directory). Wijzig de naam daar; na de synchronisatie staat hij ook in Microsoft 365.')
        raise
    c.L(f"{b.get('name')} heet nu {naam}.")
    return {'name': naam}


@api('group.delete')
def group_delete(c: Ctx, b: dict) -> dict:
    ty = b.get('type')
    if ty in ('M365', 'Beveiliging', 'Dynamisch'):
        c.g.delete(f"/groups/{b['id']}")
    elif ty in ('Distributielijst', 'Mail-beveiliging'):
        c.x.run('Remove-DistributionGroup', Identity=b['mail'], BypassSecurityGroupManagerCheck=True, Confirm=False)
    elif ty == 'Gedeeld postvak':
        c.x.run('Remove-Mailbox', Identity=b['mail'], Confirm=False)
    else:
        raise ApiFout('Dit type kan hier niet verwijderd worden.')
    c.L(f"{b.get('name')} verwijderd.")
    return {}


_BEZET = re.compile(r'al in gebruik|already being used|already exists|already (?:been )?taken|is used by another|not unique|already in use', re.I)


def _exo_aanmaken(c: Ctx, cmdlet: str, naam: str, alias: str, domein: str, **extra) -> str:
    """Postvak of distributielijst aanmaken op precies het gekozen adres; geeft de gebruikte alias terug.

    Exchange maakt van de alias zelf ook een adres op het hoofddomein. Is jan@hoofddomein al bezet, dan weigert hij jan@ander-domein, terwijl
    dat vrij is (v2.139.1). Dan opnieuw met een eigen interne naam; het gekozen adres en de weergavenaam blijven gelijk."""
    from .h_gebruikers import _adres_bij
    adres = f'{alias}@{domein}'.lower()
    eigen = re.sub(r'[^a-z0-9]+', '', str(domein).lower().rsplit('.', 1)[0])[:20] or 'postvak'
    pogingen = [(naam, alias)] + [(a, a) for a in (f'{alias[:40]}.{eigen}', f'{alias[:40]}.{eigen}2')]
    for i, (intern, al) in enumerate(pogingen):
        try:
            c.x.run(cmdlet, Name=intern[:64], DisplayName=naam, Alias=al, PrimarySmtpAddress=adres, **extra)
            return al
        except ApiFout as e:
            if not _BEZET.search(str(e)):
                raise
            if i == 0:
                try:
                    bij = _adres_bij(c, adres)
                except ApiFout:
                    bij = None
                if bij:
                    raise ApiFout(f"{adres} bestaat al: het hoort bij {bij['name']} ({bij['kind']})."
                                  + ('' if bij['primary'] else ' Daar is het een extra adres (alias). Haal het daar eerst weg, dan kun je het hier aanmaken.')) from e
            if adres in str(e).lower():
                raise ApiFout(f'Exchange geeft aan dat {adres} al in gebruik is, maar het is niet te vinden bij wie. Kijk in het Exchange-beheercentrum, ook bij verwijderde postvakken.') from e
            if i == len(pogingen) - 1:
                raise ApiFout(f'{adres} aanmaken lukte niet. Exchange meldt: {e}') from e
    return alias


@api('group.create')
def group_create(c: Ctx, b: dict) -> dict:
    naam, alias = b['name'], b['alias']
    adres = f"{alias}@{b.get('domain')}"
    soort = b.get('kind')
    if soort == 'M365':
        # Zonder 'visibility' maakt Microsoft de groep openbaar: iedereen in de organisatie kan dan bij de bestanden en gesprekken
        c.g.post('/groups', {'displayName': naam, 'mailNickname': alias, 'mailEnabled': True, 'securityEnabled': False, 'groupTypes': ['Unified'],
                             'visibility': 'Public' if b.get('visibility') == 'Public' else 'Private'})
    elif soort == 'Beveiliging':
        c.g.post('/groups', {'displayName': naam, 'mailNickname': alias, 'mailEnabled': False, 'securityEnabled': True, 'groupTypes': []})
    elif soort == 'Distributielijst':
        _exo_aanmaken(c, 'New-DistributionGroup', naam, alias, b.get('domain'), Type='Distribution')
    elif soort == 'Gedeeld':
        _exo_aanmaken(c, 'New-Mailbox', naam, alias, b.get('domain'), Shared=True)
    else:
        raise ApiFout('Onbekend type.')
    c.L(f"{naam} aangemaakt{' met adres ' + adres if soort in ('Distributielijst', 'Gedeeld') else ''}.")
    return {}


@api('group.deletemany')
def group_deletemany(c: Ctx, b: dict) -> dict:
    """Meerdere groepen of gedeelde postvakken in één keer verwijderen (op de achtergrond, met voortgang)."""
    from . import klussen
    items = [g for g in b.get('groups') or [] if g.get('type') != 'Dynamisch' or g.get('id')]

    def een(sub: Ctx, g: dict) -> dict:
        group_delete(sub, g)
        return {'gid': g.get('id') or g.get('mail') or ''}   # M12: de interface verbergt alleen wat echt weg is
    k = klussen.start(c, f'{len(items)} groepen/postvakken verwijderen', items, een, lambda g: g.get('name', ''), tegelijk=4)
    c.t.weg('groepen', 'gedeeld', 'gedeeldrechten')
    return k
