"""Inloggegevens op het ticket (v2.81.1, afspraak Justdata): gebruikersnaam en wachtwoord van elk account dat de app aanmaakt (Microsoft 365,
bulk, automatisering en serveraccount) komen ALTIJD als interne notitie op het ticket.

- Meteen na het aanmaken (niet pas na het wachten op een postvak), met controle in Autotask of de notitie er echt staat.
- Geen ticket bekend? Dan wacht de notitie (alleen in het geheugen) tot er een ticket is: gekozen in de ticketbalk, automatisch gemaakt, of
  gekozen in de melding op het scherm. De interface toont altijd de uitkomst; mislukt het, dan zie je dat met de reden en 'Opnieuw'.
- Zodra de notitie staat, wordt het wachtwoord uit het geheugen gewist. Het komt nooit in het logboek, op schijf of in de omschrijving van tijd.
"""
from __future__ import annotations

import logging
import re
import secrets
import threading
import time

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
_lk = threading.RLock()
_I: dict[str, dict] = {}   # sleutel -> {key, tid, titel, tekst, wie, stand: wacht|bezig|ok|fout, ticket, fout, t}


def _tekst_m365(naam: str, upn: str, ww: str, force: bool, licenties: int) -> str:
    r = ['Inloggegevens nieuwe medewerker (intern; kopieer dit naar de klant):', '', f'Naam: {naam}', f'Gebruikersnaam: {upn}', f'E-mailadres: {upn}', f'Tijdelijk wachtwoord: {ww}',
         'Bij de eerste aanmelding moet het wachtwoord worden gewijzigd.' if force else 'Het wachtwoord hoeft bij de eerste aanmelding niet gewijzigd te worden.', '',
         'Aanmelden: https://www.office.com (of in Outlook / Teams met het e-mailadres hierboven).']
    return '\n'.join(r + ([f'Gekozen licentie(s): {licenties}'] if licenties else []))


def _tekst_server(naam: str, sam: str, ww: str, domein: str, server: str, kopie: str) -> str:
    return '\n'.join(['Inloggegevens serveraccount (intern; kopieer dit naar de klant):', '', f'Naam: {naam}', f'Gebruikersnaam: {sam}' + (f' (of {sam}@{domein})' if domein else ''),
                      f'Tijdelijk wachtwoord: {ww}', 'Bij de eerste aanmelding moet het wachtwoord worden gewijzigd.', '',
                      f"Aanmelden op de computers in het domein{(' ' + domein) if domein else ''}. Het account wordt aangemaakt via Datto RMM op {server} als kopie van {kopie}; "
                      'of het gelukt is staat in de volgende notitie.'])


def _keuzes(at, ent: str, inst: dict) -> list[dict]:
    """Manieren om de notitie te plaatsen, beste eerst: intern zichtbaar, dan de instelling, dan wat Autotask verder kent."""
    try:
        pl = at.picklists(ent)
    except ApiFout:
        pl = {}
    pub = [p['value'] for p in pl.get('publish', [])]
    intern = [p['value'] for p in pl.get('publish', []) if re.search(r'intern', str(p.get('label') or ''), re.I) and not re.search(r'co-?managed|client|klant', str(p.get('label') or ''), re.I)]
    beste = [p['value'] for p in pl.get('publish', []) if re.search(r'internal only|alleen intern|^internal$', str(p.get('label') or ''), re.I)]
    soort = [inst.get('noteType')] + [p['value'] for p in pl.get('noteType', []) if not re.search(r'system|workflow|systeem|duplicate|merge|outsource|rma', str(p.get('label') or ''), re.I)] + [1]
    soort = [s for s in dict.fromkeys(str(x) for x in soort if x is not None)][:3]
    # nooit een wachtwoord op een notitie die de klant ziet: alleen interne zichtbaarheid (of, als Autotask die niet kent, de instelling)
    zicht = list(dict.fromkeys(str(x) for x in (beste + intern) or ([inst.get('publish')] if inst.get('publish') else pub[:1]) or [1]))
    g = lambda w: int(w) if str(w).lstrip('-').isdigit() else w  # noqa: E731
    return [{'publish': g(z), 'noteType': g(s)} for s in soort for z in zicht][:6]


def _post(at, ticket: dict, titel: str, tekst: str, opnieuw: bool = False) -> int:
    """Notitie plaatsen en controleren. Geeft het id, of gooit een fout met de reden."""
    from . import h_autotask as A
    taak = ticket.get('soort') == 'taak'
    ent, veld, ouder = ('TaskNotes', 'taskID', 'Tasks') if taak else ('TicketNotes', 'ticketID', 'Tickets')
    fout: Exception | None = None
    if opnieuw:   # een eerdere poging kan ondanks een time-out gelukt zijn: nooit dubbel
        staat = [n for n in at.query(ent, [{'op': 'eq', 'field': veld, 'value': int(ticket['id'])}, {'op': 'eq', 'field': 'title', 'value': titel[:250]}], ['id', 'description'], 20)
                 if re.sub(r'\s+', ' ', str(n.get('description') or '')).strip() == re.sub(r'\s+', ' ', tekst).strip()]
        if staat:
            return int(staat[0]['id'])
    for k in _keuzes(at, ent, A._instellingen()):
        body = {veld: int(ticket['id']), 'title': titel[:250], 'description': tekst[:31000], **k}
        try:
            try:
                r = at.req('POST', f"{ouder}/{int(ticket['id'])}/Notes", body)
            except ApiFout as e:
                if e.status not in (404, 405):
                    raise
                r = at.req('POST', ent, body)
            nid = (r or {}).get('itemId')
            if not nid:
                raise ApiFout('Autotask gaf geen bevestiging van de notitie.')
        except ApiFout as e:
            fout = e
            if e.status in (429, 500, 502, 503, 504, 0) or not re.search(r'publish|notetype|note type|zichtbaar', str(e), re.I):
                raise
            continue
        for _ in range(3):
            try:
                if at.query(ent, [{'op': 'eq', 'field': 'id', 'value': int(nid)}], ['id', veld], 1):
                    return int(nid)
            except ApiFout as e:   # controleren lukt even niet: Autotask heeft de notitie wel bevestigd
                log.info('Inlognotitie controleren: %s', str(e)[:120])
                return int(nid)
            time.sleep(1)
        raise ApiFout('Autotask nam de notitie aan, maar hij staat niet op het ticket.')
    raise fout or ApiFout('Notitie niet geplaatst.')


def _plaats(x: dict, ticket: dict) -> bool:
    from . import h_autotask as A
    with _lk:
        if x['stand'] in ('ok', 'bezig'):
            return x['stand'] == 'ok'
        x['n'] = x.get('n', 0) + 1
        x.update(stand='bezig', ticket={'id': int(ticket['id']), 'number': str(ticket.get('number') or ''), 'soort': 'taak' if ticket.get('soort') == 'taak' else 'ticket'}, fout='')
    fout = ''
    for poging in range(4):
        try:
            _post(A._at(), x['ticket'], x['titel'], x['tekst'], bool(poging) or x.get('n', 0) > 1)
            with _lk:
                x.update(stand='ok', tekst='')   # staat op het ticket: wachtwoord niet langer in het geheugen
            log.info('%s als interne notitie op %s', x['titel'].split(':')[0], x['ticket']['number'] or x['ticket']['id'])
            return True
        except Exception as e:  # noqa: BLE001 - zichtbaar in de interface, nooit stil
            fout = str(e)[:240] if isinstance(e, ApiFout) else type(e).__name__
            if isinstance(e, ApiFout) and e.status and 400 <= e.status < 500 and e.status not in (408, 409, 429):
                break
            time.sleep(1.5 * (poging + 1))
    with _lk:
        x.update(stand='fout', fout=fout)
    log.info('%s NIET op het ticket gezet: %s', x['titel'].split(':')[0], fout)
    return False


def _ticket_voor(tid: str, ticket) -> dict | None:
    """Het ticket van de handeling, anders dat van de ticketbalk bij deze klant, anders het gekoppelde ticket ('hieraan werk ik')."""
    from . import h_autotask as A
    from .h_ticketlog import actief
    if ticket and ticket.get('id'):
        return ticket
    s = (A._SESSIES.get(tid) if tid else None) or {}
    g = actief()

    def past() -> bool:   # 'hieraan werk ik' kan een ticket van een andere klant zijn: daar nooit een wachtwoord op
        from .h_rmm import zelfde_naam
        namen = [s.get('klant') or '', (A._klanten().get(tid) or {}).get('name') or '']
        return bool(tid and g.get('company')) and any(n and zelfde_naam(n, g['company']) for n in namen)
    t = s.get('ticket')
    if t and t.get('id'):
        zelfde = g and int(g['id']) == int(t['id']) and (g.get('soort') == 'taak') == (t.get('soort') == 'taak')
        return t if not zelfde or not g.get('company') or past() else None
    if s.get('mode') == 'auto':
        return None   # er komt zo een eigen ticket (lever)
    return g if g and past() else None


def noteer(tid: str, titel: str, tekst: str, ticket: dict | None = None) -> str:
    """Inloggegevens aanbieden. Geeft de sleutel waarmee de interface de uitkomst volgt."""
    key = secrets.token_hex(8)
    nu = time.time()
    with _lk:
        for k in [k for k, v in _I.items() if nu - v['t'] > 12 * 3600 or (v['stand'] == 'ok' and nu - v['t'] > 3600)]:
            _I.pop(k, None)
        x = _I[key] = {'key': key, 'tid': tid, 'titel': titel[:250], 'tekst': tekst, 'stand': 'wacht', 'ticket': None, 'fout': '', 't': nu}
    doel = _ticket_voor(tid, ticket)
    if doel:
        threading.Thread(target=_plaats, args=(x, doel), daemon=True, name='inlognotitie').start()
    return key


def lever(tid: str, ticket: dict) -> None:
    """Er is een ticket bij deze klant (gekozen of gemaakt): wachtende inloggegevens erop."""
    with _lk:
        l = [x for x in _I.values() if x['tid'] == tid and x['stand'] == 'wacht']
    for x in l:
        threading.Thread(target=_plaats, args=(x, ticket), daemon=True, name='inlognotitie').start()


def nieuw_m365(c: Ctx, upn: str, b: dict, skus: int) -> str | None:
    """Na het aanmaken van een Microsoft 365-gebruiker (ook bulk en automatisering)."""
    from .rechten import is_justdata
    try:
        from . import h_autotask as A
        _zet_auth(c)
        if not is_justdata(c.staat) or not A._sleutel() or not b.get('password'):
            return None
        naam = str(b.get('name') or upn)
        t = {'id': int(b['ticketId']), 'number': str(b.get('ticketNumber') or '')} if b.get('ticketId') else None
        return noteer(c.tid or '', f'Inloggegevens: {naam}', _tekst_m365(naam, upn, str(b['password']), bool(b.get('force')), skus), t)
    except Exception as e:  # noqa: BLE001 - de gebruiker bestaat al; de interface meldt dat de notitie ontbreekt
        log.info('Inloggegevens noteren: %s', type(e).__name__)
        return None


def nieuw_server(ticket_id, nummer: str, naam: str, sam: str, ww: str, domein: str, server: str, kopie: str) -> str:
    return noteer('', f'Inloggegevens serveraccount: {naam}', _tekst_server(naam, sam, ww, domein, server, kopie),
                  {'id': int(ticket_id), 'number': nummer} if ticket_id else None)


def _uit(x: dict) -> dict:
    return {'key': x['key'], 'title': x['titel'], 't': x['t'], 'state': x['stand'], 'ticket': x['ticket'], 'error': x['fout']}


@api('at.inlog.stand')
def at_inlog_stand(c: Ctx, b: dict) -> dict:
    """{sinds}: staan de inloggegevens op het ticket? Alles sinds dat moment (s) plus wat nog niet genoteerd is. Alleen uit het geheugen."""
    with _lk:
        return {'items': [_uit(x) for x in _I.values() if x['stand'] != 'ok' or x['t'] >= float(b.get('sinds') or 0)]}


@api('at.inlog.noteer')
def at_inlog_noteer(c: Ctx, b: dict) -> dict:
    """{key, ticket?: {id, number, soort}}: (opnieuw) proberen, eventueel op een gekozen ticket."""
    _zet_auth(c)
    with _lk:
        x = _I.get(str(b.get('key')))
    if not x:
        raise ApiFout('Deze inloggegevens zijn niet meer bekend in de app. Zet ze zelf als notitie op het ticket.')
    t = b.get('ticket') or x.get('ticket') or _ticket_voor(x['tid'], None)
    if not t:
        raise ApiFout('Kies het ticket waar de inloggegevens op moeten.')
    if _plaats(x, t):
        c.L(f"Inloggegevens staan als interne notitie op {x['ticket']['number'] or 'het ticket'}.")
    return {'item': _uit(x)}


def vergeet() -> None:
    with _lk:
        _I.clear()
