"""Livetest, deel 2: 'Ook aanmaken en opruimen'. Alleen eigen testobjecten in de eigen Justdata-omgeving.

Elke wijziging gaat via de echte handler van de app (Run.doe), en daarna leest de test bij de dienst zelf terug of het er echt staat.
De bewaking (tenant, vaste lijst, eigen object) zit in h_livetest; hier staat alleen wat er getest wordt en hoe het wordt opgeruimd.
Elk product begint met 'Resten van een vorige test' en eindigt met 'Opruimen' (die loopt altijd, ook na een fout of na stoppen)."""
from __future__ import annotations

import json
import logging
import re
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import unquote, urlsplit

from .clients import ApiFout
from .h_livetest import NEP, Geweigerd, LetOp, Overslaan, Register, VeiligeAT, is_weg, schrijf

log = logging.getLogger('m365beheer')

# welke soorten testobjecten bij welk product horen, in de volgorde van opruimen
VAN = {'m365-gebruikers': ('gebruiker',), 'm365-groepen': ('groep',), 'm365-exchange': ('lijst', 'postvak', 'gebruiker'), 'm365-sharepoint': ('map',),
       'm365-intune': ('profiel',), 'autotask': ('servicecall', 'tijd', 'checklist', 'tweede', 'notitie', 'ticketstatus'), 'itglue': ('document',),
       'mail': ('afspraak',), 'opslag': ('opslag',)}
NAAM_SOORT = {'gebruiker': 'de testgebruiker', 'groep': 'de testgroep', 'lijst': 'de testlijst', 'postvak': 'het testpostvak', 'map': 'de testmap', 'profiel': 'het testsjabloon',
              'servicecall': 'de service call', 'tijd': 'de tijdregel', 'checklist': 'de checklistregel', 'tweede': 'de tweede behandelaar', 'notitie': 'de notitie',
              'ticketstatus': 'de status van het testticket', 'document': 'het testdocument', 'afspraak': 'de afspraak', 'opslag': 'de proefregel'}


# ---------------------------------------------------------------- opruimen
def _hoort(x: dict, product: str) -> bool:
    if x['soort'] not in VAN.get(product, ()):
        return False
    return x['soort'] != 'gebruiker' or (x.get('bij') == 'postvak') == (product == 'm365-exchange')


def opruimen(r, product: str, oud: bool | None = None) -> dict:
    """Alles van deze test (oud=False), van eerdere tests (oud=True) of beide (None) weghalen. Alleen wat in het register staat met een id;
    de bewaker controleert vlak ervoor nog een keer de naam. Een fout bij het een houdt de rest niet tegen."""
    uit: dict[str, Any] = {'weg': 0, 'fout': [], 'let': []}
    l = [x for x in r.register.alles() if _hoort(x, product) and (oud is None or (x.get('run') != r.naam) == oud)]
    for x in sorted(l, key=lambda x: VAN[product].index(x['soort'])):
        wat = NAAM_SOORT.get(x['soort'], x['soort'])
        if not x.get('id'):   # aanmaken gaf geen antwoord: zonder nummer wordt er nooit iets verwijderd
            uit['let'].append(f"Van {wat} met de naam '{x['naam']}' is geen nummer bekend. Kijk zelf of die is blijven staan.")
            r.register.weg(x)
            continue
        try:
            let = WEG[x['soort']](r, x)
            r.register.weg(x)
            uit['weg'] += 1
            if let:
                uit['let'].append(let)
        except Exception as e:  # noqa: BLE001
            log.info('Livetest opruimen %s: %s', x['soort'], type(e).__name__)
            uit['fout'].append(f"{wat} ('{x['naam']}'): {str(e)[:200]}")
    return uit


def _tekst(u: dict, niets: str) -> str:
    if u['fout']:
        raise ApiFout('Niet alles is opgeruimd. De volgende test probeert het opnieuw. ' + ' '.join(u['fout'] + u['let']))
    if u['let']:
        raise LetOp(f"{u['weg']} testobject(en) verwijderd. " + ' '.join(u['let']))
    return f"{u['weg']} testobject(en) verwijderd en nagekeken." if u['weg'] else niets


def _resten(product: str) -> None:
    @schrijf(product, 'Resten van een vorige test', sleutel='resten')
    def _(r):
        u = opruimen(r, product, True)
        if u['fout']:
            raise LetOp('Van een vorige test staat nog iets dat niet weg wilde: ' + ' '.join(u['fout']))
        return _tekst(u, 'Er stond niets meer van een vorige test.')


def _einde(product: str) -> None:
    @schrijf(product, 'Opruimen', sleutel='opruimen')
    def _(r):
        return _tekst(opruimen(r, product, False), 'Er was niets op te ruimen.')


# ---------------------------------------------------------------- hulp bij Microsoft 365
def _t(r):
    t = r.tenant('schrijven')
    if not t._bewaker.mijn_id:
        t._bewaker.mijn_id = str(t.graph.get(f"/users/{t._bewaker.mij}?$select=id,userPrincipalName").get('id') or '')
    return t


def _domein(t) -> str:
    """Het .onmicrosoft.com-domein: daar mailt niemand naartoe en het hoort zeker bij deze omgeving."""
    return next((d['id'] for d in t.domeinen if d.get('initial')), t.standaard_domein)


def _er(g, pad: str) -> dict | None:
    try:
        return g.get(pad)
    except ApiFout as e:
        if e.status == 404:
            return None
        raise


def _exo_er(t, cmdlet: str, adres: str) -> dict | None:
    try:
        return t.exo.een(cmdlet, Identity=adres)
    except ApiFout as e:
        if is_weg(e):
            return None
        raise


def _mijn(r, soort: str) -> dict:
    """Het testobject van deze test uit het register."""
    x = next((x for x in reversed(r.register.alles()) if x['soort'] == soort and x.get('run') == r.naam and x.get('id') and not x.get('bij')), None)
    if not x:
        raise ApiFout(f'{NAAM_SOORT.get(soort, soort).capitalize()} staat niet in het register van de test.')
    return x


def _klus(r, d: dict, sec: float = 90) -> None:
    """Wachten op een achtergrondklus van de app; een fout in de klus is een fout van de stap."""
    from . import klussen
    kid = d.get('job') or d.get('id')
    st = r.herhaal(lambda: klussen.status_van(kid), sec, 0.5, klopt=lambda s: not s.get('bezig'), door=True)
    fout = [str(x.get('fout') or x.get('error') or '') for x in st.get('resultaten') or [] if x.get('fout') or x.get('error') or x.get('ok') is False]
    if st.get('fout') and not isinstance(st.get('fout'), int):
        fout.append(str(st['fout']))
    if fout:
        raise ApiFout(fout[0])


def _definitief_weg(r, g, oid: str, sec: float) -> str:
    """Uit de prullenbak van Entra halen. Lukt dat niet, dan doet Microsoft het zelf na 30 dagen."""
    pad = f'/directory/deletedItems/{oid}'
    try:
        r.herhaal(lambda: _er(g, pad), sec, 3, door=True)
    except ApiFout:
        return ''   # niet in de prullenbak: meteen helemaal weg (bijv. beveiligingsgroepen)
    try:
        g.delete(pad)
    except ApiFout as e:
        if e.status == 404:
            return ''
        if isinstance(e, Geweigerd):
            raise
        log.info('Livetest definitief verwijderen: %s', e.status)
        return 'Het testobject staat nog in de prullenbak van Entra (definitief verwijderen mag niet met deze rechten). Microsoft wist het na 30 dagen zelf.'
    r.herhaal(lambda: _er(g, pad) is None, 30, 3, 'Definitief verwijderen', door=True)
    return ''


def _weg_gebruiker(r, x: dict) -> str:
    g = _t(r).graph
    if x.get('bij') == 'postvak':   # het account van een gedeeld postvak verdwijnt met het postvak
        try:
            r.herhaal(lambda: _er(g, f"/users/{x['id']}?$select=id") is None, 60, 4, door=True)
        except ApiFout:
            raise ApiFout('het account van het postvak staat er nog; Microsoft haalt het meestal binnen een paar minuten weg') from None
        return _definitief_weg(r, g, x['id'], 30)
    if _er(g, f"/users/{x['id']}?$select=id"):
        g.delete(f"/users/{x['id']}")
    return _definitief_weg(r, g, x['id'], 30)


def _weg_groep(r, x: dict) -> str:
    g = _t(r).graph
    if _er(g, f"/groups/{x['id']}?$select=id"):
        r.doe('group.delete', {'type': 'Beveiliging', 'id': x['id'], 'name': x['naam']})
        r.herhaal(lambda: _er(g, f"/groups/{x['id']}?$select=id") is None, 45, 3, 'Verwijderen van de groep', door=True)
    return _definitief_weg(r, g, x['id'], 9)


def _weg_exo(soort: str, ty: str, cmdlet: str):
    def weg(r, x: dict) -> str:
        t = _t(r)
        t.wacht_op_exo()
        if t.exo is None:
            raise ApiFout('Exchange is niet bereikbaar')
        if _exo_er(t, cmdlet, x['id']):
            r.doe('group.delete', {'type': ty, 'mail': x['id'], 'id': x['id'], 'name': x['naam']})
            r.herhaal(lambda: _exo_er(t, cmdlet, x['id']) is None, 90, 5, f'Verwijderen van {NAAM_SOORT[soort]}', door=True)
        return ''
    return weg


def _weg_map(r, x: dict) -> str:
    drive, item = x['id'].split('|', 1)
    g = _t(r).graph
    if _er(g, f'/drives/{drive}/items/{item}?$select=id,name'):
        g.delete(f'/drives/{drive}/items/{item}')
        r.herhaal(lambda: _er(g, f'/drives/{drive}/items/{item}?$select=id,name') is None, 30, 2, 'Verwijderen van de map', door=True)
    return ''


GP = 'https://graph.microsoft.com/beta/deviceManagement/groupPolicyConfigurations'


def _weg_profiel(r, x: dict) -> str:
    g = _t(r).graph
    if _er(g, f"{GP}/{x['id']}"):
        r.doe('in.profile.delete', {'kind': 'gp', 'id': x['id'], 'name': x['naam']})
        r.herhaal(lambda: _er(g, f"{GP}/{x['id']}") is None, 45, 3, 'Verwijderen van het sjabloon', door=True)
    return ''


# ================================================================ Gebruikers
class _MetWachtwoord(dict):
    """Body voor user.create. De handler leest het wachtwoord met b['password']; h_inlog kijkt met b.get('password') of er iets op een ticket moet
    komen. Zo wordt het account echt aangemaakt, maar komt het (willekeurige, nooit bewaarde) wachtwoord nergens terecht."""

    def get(self, k, d=None):
        return d if k == 'password' else super().get(k, d)


_resten('m365-gebruikers')


@schrijf('m365-gebruikers', 'Testgebruiker aanmaken', sleutel='maken', recht='User.ReadWrite.All en de rol Gebruikersbeheerder')
def _(r):
    t = _t(r)
    d = r.doe('user.create', _MetWachtwoord(name=r.naam, given='TEST', sur='Justdata beheer', alias=r.alias, domain=_domein(t), password=secrets.token_urlsafe(30) + 'aA1!',
                                            force=True, loc='NL'))
    if d.get('inlog'):
        raise ApiFout('De app wilde inloggegevens van de testgebruiker vastleggen; dat hoort niet.')
    x = _mijn(r, 'gebruiker')
    if str(d.get('id')) != x['id']:
        raise ApiFout('Het antwoord geeft een ander nummer dan Microsoft.')
    if d.get('problems'):
        raise LetOp('Aangemaakt, met een opmerking: ' + '; '.join(map(str, d['problems'])))
    return 'Aangemaakt: uitgeschakeld en zonder licentie.'


def _user(r, klopt, wat: str) -> dict:
    x = _mijn(r, 'gebruiker')
    return r.herhaal(lambda: r.doe('user.get', {'id': x['id']}), 60, 3, wat, klopt)


@schrijf('m365-gebruikers', 'Teruglezen', na='maken', sleutel='lezen')
def _(r):
    d = _user(r, lambda d: d.get('name') == r.naam, 'De nieuwe gebruiker')
    if d.get('on') is not False:
        raise ApiFout('De testgebruiker staat niet uit.')
    if d.get('licenses'):
        raise ApiFout('De testgebruiker heeft een licentie; dat hoort niet.')
    return 'Staat in Microsoft 365, uitgeschakeld en zonder licentie.'


@schrijf('m365-gebruikers', 'Gegevens wijzigen en teruglezen', na='lezen', sleutel='wijzigen')
def _(r):
    x = _mijn(r, 'gebruiker')
    nieuw = f'{r.naam} gewijzigd'
    r.doe('user.update', {'id': x['id'], 'name': nieuw, 'title': 'Testfunctie', 'dept': 'Testafdeling'})
    _user(r, lambda d: d.get('name') == nieuw and d.get('title') == 'Testfunctie' and d.get('dept') == 'Testafdeling', 'De wijziging')
    return 'Naam, functie en afdeling zijn doorgevoerd.'


@schrijf('m365-gebruikers', 'Aanmelden blokkeren en sessies intrekken', na='lezen', sleutel='blokkeren')
def _(r):
    r.doe('user.block', {'id': _mijn(r, 'gebruiker')['id'], 'blocked': True})
    _user(r, lambda d: d.get('on') is False, 'De blokkade')
    return 'Geblokkeerd en sessies ingetrokken.'


@schrijf('m365-gebruikers', 'Verwijderen', na='lezen', sleutel='verwijderen')
def _(r):
    x, g = _mijn(r, 'gebruiker'), _t(r).graph
    _klus(r, r.doe('users.bulkdelete', {'ids': [x['id']]}))
    r.herhaal(lambda: _er(g, f"/users/{x['id']}?$select=id") is None, 60, 3, 'Het verwijderen')
    r.herhaal(lambda: _er(g, f"/directory/deletedItems/{x['id']}"), 60, 3, 'De verwijderde gebruiker')
    return 'Weg uit de lijst en terug te vinden bij de verwijderde gebruikers.'


@schrijf('m365-gebruikers', 'Terughalen uit verwijderd', na='verwijderen', sleutel='terughalen', recht='User.DeleteRestore.All of de rol Gebruikersbeheerder')
def _(r):
    x, g = _mijn(r, 'gebruiker'), _t(r).graph
    r.doe('user.restore', {'id': x['id'], 'name': x['naam']})
    r.herhaal(lambda: _er(g, f"/users/{x['id']}?$select=id"), 60, 3, 'Het terughalen')
    return 'De testgebruiker is terug (nog steeds uitgeschakeld).'


_einde('m365-gebruikers')

# ================================================================ Groepen
_resten('m365-groepen')


@schrijf('m365-groepen', 'Testgroep aanmaken en teruglezen', sleutel='maken', recht='Group.ReadWrite.All en de rol Groepsbeheerder')
def _(r):
    t = _t(r)
    r.doe('group.create', {'name': r.naam, 'alias': r.alias, 'domain': _domein(t), 'kind': 'Beveiliging'})
    x = _mijn(r, 'groep')
    r.herhaal(lambda: _er(t.graph, f"/groups/{x['id']}?$select=id,displayName"), 60, 3, 'De nieuwe groep', lambda d: bool(d) and d.get('displayName') == r.naam)
    return 'Aangemaakt en terug te vinden.'


@schrijf('m365-groepen', 'Lid erbij en eraf', na='maken', sleutel='leden')
def _(r):
    t, x = _t(r), _mijn(r, 'groep')
    ik = t._bewaker.mijn_id
    if not ik:
        raise Overslaan('je eigen account is niet gevonden in deze omgeving')

    def leden():
        return [m['id'] for m in r.doe('group.members', {'type': 'Beveiliging', 'id': x['id']})['members']]
    r.herhaal(lambda: r.doe('group.add', {'type': 'Beveiliging', 'id': x['id'], 'userId': ik}) is not None, 30, 3, 'Lid toevoegen')
    r.herhaal(leden, 60, 3, 'Het nieuwe lid', lambda l: l == [ik])
    r.doe('group.remove', {'type': 'Beveiliging', 'id': x['id'], 'members': [{'id': ik, 'key': t._bewaker.mij, 'name': 'eigen account'}]})
    r.herhaal(leden, 60, 3, 'Het weghalen', lambda l: not l)
    return 'Je eigen account is toegevoegd en weer weggehaald.'


@schrijf('m365-groepen', 'Hernoemen en teruglezen', na='maken', sleutel='hernoemen')
def _(r):
    t, x, nieuw = _t(r), _mijn(r, 'groep'), f'{r.naam} gewijzigd'
    r.doe('group.rename', {'type': 'Beveiliging', 'id': x['id'], 'name': x['naam'], 'newName': nieuw})
    r.herhaal(lambda: _er(t.graph, f"/groups/{x['id']}?$select=id,displayName"), 60, 3, 'De nieuwe naam', lambda d: bool(d) and d.get('displayName') == nieuw)
    return 'De nieuwe naam is doorgevoerd.'


_einde('m365-groepen')

# ================================================================ Exchange
_resten('m365-exchange')


def _xt(r):
    t = _t(r)
    t.wacht_op_exo()
    if t.exo is None:
        raise ApiFout(f"Exchange is niet bereikbaar. {t.exo_fout or ''}".strip(), 403)
    return t


def _exo_maken(r, kind: str, soort: str, cmdlet: str, toevoeging: str, letters: str) -> str:
    t = _xt(r)
    r.doe('group.create', {'name': f'{r.naam} {toevoeging}', 'alias': r.alias + letters, 'domain': _domein(t), 'kind': kind})
    x = _mijn(r, soort)
    r.herhaal(lambda: _exo_er(t, cmdlet, x['id']), 120, 5, f'{NAAM_SOORT[soort].capitalize()}', lambda d: bool(d) and d.get('DisplayName') == x['naam'])
    return 'Aangemaakt en terug te vinden in Exchange.'


def _exo_hernoemen(r, ty: str, soort: str, cmdlet: str) -> str:
    t, x = _xt(r), _mijn(r, soort)
    nieuw = f"{x['naam']} gewijzigd"
    r.doe('group.rename', {'type': ty, 'id': x['id'], 'mail': x['id'], 'name': x['naam'], 'newName': nieuw})
    r.herhaal(lambda: _exo_er(t, cmdlet, x['id']), 90, 5, 'De nieuwe naam', lambda d: bool(d) and d.get('DisplayName') == nieuw)
    return 'De nieuwe naam is doorgevoerd.'


@schrijf('m365-exchange', 'Distributielijst aanmaken en teruglezen', sleutel='lijst', recht='de rol Exchange-beheerder')
def _(r):
    return _exo_maken(r, 'Distributielijst', 'lijst', 'Get-DistributionGroup', 'lijst', 'l')


@schrijf('m365-exchange', 'Lid van de lijst erbij en eraf', na='lijst', sleutel='lijstleden')
def _(r):
    t, x = _xt(r), _mijn(r, 'lijst')
    ik, mij = t._bewaker.mijn_id, t._bewaker.mij

    def aantal():
        return len(r.doe('group.members', {'type': 'Distributielijst', 'id': x['id'], 'mail': x['id']})['members'])
    r.herhaal(lambda: r.doe('group.add', {'type': 'Distributielijst', 'id': x['id'], 'mail': x['id'], 'userId': ik}) is not None, 60, 5, 'Lid toevoegen')
    r.herhaal(aantal, 60, 4, 'Het nieuwe lid', lambda n: n == 1)
    r.doe('group.remove', {'type': 'Distributielijst', 'id': x['id'], 'mail': x['id'], 'members': [{'id': ik, 'key': mij, 'name': 'eigen account'}]})
    r.herhaal(aantal, 60, 4, 'Het weghalen', lambda n: n == 0)
    return 'Je eigen account is toegevoegd en weer weggehaald.'


@schrijf('m365-exchange', 'Distributielijst hernoemen', na='lijst', sleutel='lijsthernoemen')
def _(r):
    return _exo_hernoemen(r, 'Distributielijst', 'lijst', 'Get-DistributionGroup')


@schrijf('m365-exchange', 'Gedeeld postvak aanmaken en teruglezen', sleutel='postvak', na='resten', recht='de rol Exchange-beheerder')
def _(r):
    return _exo_maken(r, 'Gedeeld', 'postvak', 'Get-Mailbox', 'postvak', 'p')


@schrijf('m365-exchange', 'Rechten op het postvak geven en weghalen', na='postvak', sleutel='rechten')
def _(r):
    t, x = _xt(r), _mijn(r, 'postvak')
    ik, mij = t._bewaker.mijn_id, t._bewaker.mij

    def heb(cmdlet: str, veld: str) -> bool:
        return any(mij in str(p.get(veld) or '').lower() and not p.get('Deny') for p in t.exo.run(cmdlet, Identity=x['id']))
    r.herhaal(lambda: r.doe('group.add', {'type': 'Gedeeld postvak', 'id': x['id'], 'mail': x['id'], 'userId': ik, 'full': True, 'send': True, 'auto': False}) is not None,
              90, 6, 'Rechten geven')
    r.herhaal(lambda: heb('Get-MailboxPermission', 'User') and heb('Get-RecipientPermission', 'Trustee'), 90, 5, 'De rechten')
    r.doe('group.remove', {'type': 'Gedeeld postvak', 'id': x['id'], 'mail': x['id'], 'members': [{'id': ik, 'key': mij, 'name': 'eigen account', 'full': True, 'send': True}]})
    r.herhaal(lambda: not heb('Get-MailboxPermission', 'User') and not heb('Get-RecipientPermission', 'Trustee'), 90, 5, 'Het weghalen')
    return 'Volledige toegang en verzenden als: gegeven, teruggelezen en weggehaald.'


@schrijf('m365-exchange', 'Agendarecht geven, wijzigen en weghalen', na='postvak', sleutel='agenda')
def _(r):
    t, x = _xt(r), _mijn(r, 'postvak')
    mij = t._bewaker.mij

    def rechten() -> int:
        return len([p for p in r.doe('cal.get', {'mailbox': x['id']})['rights'] if p.get('kind') not in ('default', 'anonymous')])
    voor = r.herhaal(lambda: [rechten()], 120, 6, 'De agenda van het postvak')[0]
    r.doe('cal.set', {'targets': [x['id']], 'who': mij, 'role': 'Reviewer', 'notify': False})
    r.herhaal(rechten, 60, 4, 'Het agendarecht', lambda n: n == voor + 1)
    r.doe('cal.set', {'targets': [x['id']], 'who': mij, 'role': 'Editor', 'notify': False})
    fid = t.agenda_cache.get(x['id']) or f"{x['id']}:\\Calendar"
    r.herhaal(lambda: 'Editor' in str(t.exo.run('Get-MailboxFolderPermission', Identity=fid, User=mij)), 60, 4, 'Het gewijzigde recht')
    r.doe('cal.remove', {'mailbox': x['id'], 'users': [mij]})
    r.herhaal(rechten, 60, 4, 'Het weghalen', lambda n: n == voor)
    return 'Lezer gegeven, gewijzigd naar Bewerker en weggehaald.'


@schrijf('m365-exchange', 'Automatisch antwoord aan en uit', na='postvak', sleutel='antwoord')
def _(r):
    x = _mijn(r, 'postvak')

    def staat() -> str:
        return str(r.doe('ar.get', {'mailbox': x['id']}).get('state') or '').lower()
    uit = r.herhaal(staat, 90, 5, 'De instelling van het postvak')
    r.doe('ar.set', {'mailbox': x['id'], 'state': 'aan', 'internal': 'Dit is een test van Justdata beheer.', 'audience': 'None'})
    r.herhaal(staat, 60, 4, 'Het automatische antwoord', lambda s: bool(s) and s != uit)
    r.doe('ar.set', {'mailbox': x['id'], 'state': 'uit'})
    r.herhaal(staat, 60, 4, 'Het uitzetten', lambda s: s == uit)
    return 'Aangezet, teruggelezen en weer uitgezet.'


@schrijf('m365-exchange', 'Gedeeld postvak hernoemen', na='postvak', sleutel='postvakhernoemen')
def _(r):
    return _exo_hernoemen(r, 'Gedeeld postvak', 'postvak', 'Get-Mailbox')


_einde('m365-exchange')

# ================================================================ SharePoint
_resten('m365-sharepoint')


def _spm(r, actie: str, extra: dict | None = None) -> dict:
    """Mapmachtigingen lopen via SharePoint zelf (niet via Graph): hier dus nog een eigen controle op site, map en persoon, vlak voor de aanroep."""
    from . import h_spmappen as S
    t, m, extra = _t(r), r.geheugen.get('w.map') or {}, extra or {}
    c = r.ctx(actie, 'schrijven')
    t._bewaker.eis(actie, t.id, (lambda: S._token(c, S._host(m['site']))) if not NEP else None)
    if actie not in ('spm.libs', 'spm.folders', 'spm.perms'):
        x = r.register.zoek('map', m.get('reg'))
        if not x or x.get('run') != r.naam or not m.get('itemId') or actie not in ('spm.grant', 'spm.revoke', 'spm.inherit'):
            raise Geweigerd(f'Tegengehouden: dit is niet de testmap ({actie}).')
        if any(str(p.get('upn') or '').lower() != t._bewaker.mij for p in extra.get('principals') or []):
            raise Geweigerd(f'Tegengehouden: alleen het eigen account mag toegang krijgen ({actie}).')
    return r.doe(actie, {'site': m['site'], 'listId': m.get('listId'), 'itemId': m.get('itemId'), 'label': 'de testmap', **extra})


@schrijf('m365-sharepoint', 'Testmap aanmaken', sleutel='maken', recht='Sites.ReadWrite.All')
def _(r):
    g = _t(r).graph
    site = g.get('/sites/root?$select=id,webUrl')
    drive = g.get(f"/sites/{site['id']}/drive?$select=id,webUrl")
    d = g.post(f"/drives/{drive['id']}/root/children", {'name': r.naam, 'folder': {}, '@microsoft.graph.conflictBehavior': 'fail'})
    r.geheugen['w.map'] = {'site': str(site['webUrl']).rstrip('/'), 'bieb': unquote(urlsplit(str(drive['webUrl'])).path).rstrip('/'), 'reg': f"{drive['id']}|{d['id']}"}
    return 'Aangemaakt in Documenten van de hoofdsite.'


@schrijf('m365-sharepoint', 'Testmap terugvinden via Mapmachtigingen', na='maken', sleutel='lezen')
def _(r):
    m = r.geheugen['w.map']
    libs = _spm(r, 'spm.libs')['libs']
    lib = next((x for x in libs if str(x['path']).rstrip('/').lower() == m['bieb'].lower()), None)
    if not lib:
        raise ApiFout(f'De bibliotheek Documenten staat niet tussen de {len(libs)} gevonden bibliotheken.')
    f = r.herhaal(lambda: next((x for x in _spm(r, 'spm.folders', {'path': lib['path'], 'listId': lib['id']})['folders'] if x['name'] == r.naam), None), 45, 3, 'De map')
    m.update(listId=lib['id'], itemId=f['itemId'])
    return 'De map is terug te vinden.'


@schrijf('m365-sharepoint', 'Toegang geven, weghalen en overname herstellen', na='lezen', sleutel='rechten')
def _(r):
    mij = _t(r)._bewaker.mij
    m = r.geheugen['w.map']
    d = _spm(r, 'spm.grant', {'level': 'read', 'principals': [{'upn': mij, 'name': 'eigen account'}]})
    if d.get('errors'):
        raise ApiFout('; '.join(map(str, d['errors'])))

    def ikke() -> list:
        p = _spm(r, 'spm.perms')
        m['unique'] = p.get('unique')
        return [x for x in p['perms'] if str(x.get('email') or '').lower() == mij or mij in str(x.get('name') or '').lower()]
    ik = r.herhaal(ikke, 45, 3, 'De toegang')[0]
    if not m['unique']:
        raise ApiFout('De map heeft geen eigen machtigingen gekregen.')
    _spm(r, 'spm.revoke', {'principalId': ik['id'], 'name': 'eigen account'})
    r.herhaal(lambda: not ikke(), 45, 3, 'Het weghalen')
    _spm(r, 'spm.inherit')
    r.herhaal(lambda: (ikke(), m['unique'] is False)[1], 45, 3, 'De overname')
    return 'Leesrecht gegeven, teruggelezen, weggehaald en de overname hersteld.'


_einde('m365-sharepoint')

# ================================================================ Intune
_resten('m365-intune')


@schrijf('m365-intune', 'Leeg beheersjabloon aanmaken', sleutel='maken', recht='DeviceManagementConfiguration.ReadWrite.All en de rol Intune-beheerder')
def _(r):
    d = r.doe('in.profile.new', {'mode': 'gp', 'name': r.naam, 'desc': 'Test van Justdata beheer, wordt direct verwijderd.'})
    if str(d.get('id')) != _mijn(r, 'profiel')['id']:
        raise ApiFout('Het antwoord geeft een ander nummer dan Intune.')
    return 'Aangemaakt, aan niemand toegewezen.'


@schrijf('m365-intune', 'Teruglezen, wijzigen en opnieuw lezen', na='maken', sleutel='wijzigen')
def _(r):
    x, nieuw = _mijn(r, 'profiel'), f'{r.naam} gewijzigd'

    def naam() -> str:
        return r.doe('in.profile.detail', {'kind': 'gp', 'id': x['id']}).get('name') or ''
    r.herhaal(naam, 45, 3, 'Het sjabloon', lambda n: n == r.naam)
    r.doe('in.profile.save', {'kind': 'gp', 'id': x['id'], 'name': nieuw, 'desc': 'Gewijzigd door de test.', 'changes': []})
    r.herhaal(naam, 45, 3, 'De wijziging', lambda n: n == nieuw)
    return 'Naam en omschrijving zijn doorgevoerd.'


_einde('m365-intune')

# ================================================================ Autotask
_resten('autotask')


def _at(r, ticket: int | None = None) -> VeiligeAT:
    """Autotask achter de bewaker, vast op het interne testticket."""
    from . import h_autotask as A
    from . import h_zelftest as Z
    if ticket is None and r.geheugen.get('w.ticket') is None:
        r.bewaker.eis('Autotask testticket')
        r.geheugen['w.ticket'] = int(Z._zelftest_ticket(A._at()))
    return VeiligeAT(A._at(), r.bewaker, ticket or r.geheugen['w.ticket'])


def _at_doe(r, actie: str, body: dict, soort: str = '', nr=None) -> dict:
    """Handler van de app die zelf met Autotask praat: vlak ervoor controleren dat het om het testticket en een eigen testregel gaat."""
    at = _at(r)
    if int(body.get('ticketId') or at.ticket) != at.ticket or (soort and not r.register.zoek(soort, nr)):
        raise Geweigerd(f'Tegengehouden: dit hoort niet bij het interne testticket ({actie}).')
    at.controle(actie)
    return r.doe(actie, body)


def _item(at, pad: str) -> dict:
    try:
        return (at.req('GET', pad) or {}).get('item') or {}
    except ApiFout as e:
        if e.status == 404:
            return {}
        raise


def _status(at, woorden: tuple) -> Any:
    return next((p['value'] for p in at.picklists('Tickets').get('status', []) if str(p.get('label') or '').strip().lower() in woorden), None)


def _ik(r, at) -> dict:
    from . import h_autotask as A
    ik = A._ik(at.at)
    if not ik.get('id'):
        raise ApiFout('Je account is niet aan een Autotask-medewerker gekoppeld.')
    return ik


@schrijf('autotask', 'Intern testticket openen', sleutel='ticket', recht='rechten om tickets aan te maken en te wijzigen')
def _(r):
    at = _at(r)
    at.controle('testticket')
    open_ = _status(at, ('in progress', 'in behandeling'))
    if open_ is None:
        raise ApiFout("De status 'In Progress' bestaat niet in Autotask.")
    with r.register.maken('ticketstatus', r.naam, id=str(at.ticket), ticket=at.ticket):
        at.req('PATCH', 'Tickets', {'id': at.ticket, 'status': open_, 'description': f'{r.naam}. Dit ticket gebruikt Justdata beheer voor tests; niet verwijderen.'})
    t = r.herhaal(lambda: _item(at, f'Tickets/{at.ticket}'), 30, 2, 'De status', lambda t: str(t.get('status')) == str(open_))
    if r.naam not in str(t.get('description') or ''):
        raise ApiFout('De omschrijving van het testticket is niet doorgevoerd.')
    return 'Status en omschrijving gewijzigd en teruggelezen.'


@schrijf('autotask', 'Tweede behandelaar erbij en eraf', na='ticket', sleutel='tweede')
def _(r):
    from . import h_tweede as T
    at = _at(r)
    ik = _ik(r, at)
    if T.toevoegen(at, at.ticket, ik['id']).get('already'):
        raise LetOp('Je stond al als tweede behandelaar op het testticket; er is niets gewijzigd.')
    l = [x for x in T.lijst(at, at.ticket) if x['resourceId'] == ik['id']]
    if not l:
        raise ApiFout('Na het toevoegen sta je niet in de lijst.')
    for x in l:
        T.weghalen(at, at.ticket, x['id'])
    if any(x['resourceId'] == ik['id'] for x in T.lijst(at, at.ticket)):
        raise ApiFout('Het weghalen is niet doorgevoerd.')
    return 'Toegevoegd, teruggelezen en weggehaald.'


@schrijf('autotask', 'Tijd boeken en wijzigen', na='ticket', sleutel='tijd')
def _(r):
    from . import h_autotask as A
    at = _at(r)
    ik = _ik(r, at)
    d = A._tijdregel(at, {'id': at.ticket}, ik, 15, f'{r.naam}, wordt direct verwijderd', A._instellingen(), controle=False)   # wordt verwijderd: geen weekcontrole
    i = d.get('id')
    if not i:
        raise ApiFout('Autotask gaf geen nummer voor de tijdregel terug.')
    e = _item(at, f'TimeEntries/{i}')
    if e.get('ticketID') != at.ticket or e.get('resourceID') != ik['id'] or abs(float(e.get('hoursWorked') or 0) - 0.25) > 0.01:
        raise ApiFout('De tijdregel staat er niet goed: ticket, medewerker of uren wijken af.')
    r.geheugen['w.tijd'] = i
    _at_doe(r, 'sd.tijd.wijzig', {'ticketId': at.ticket, 'timeId': i, 'minutes': 30, 'text': f'{r.naam}, gewijzigd'}, 'tijd', i)
    r.herhaal(lambda: _item(at, f'TimeEntries/{i}'), 20, 2, 'De wijziging', lambda e: abs(float(e.get('hoursWorked') or 0) - 0.5) < 0.01)
    return '15 minuten geboekt met de juiste rol, gewijzigd naar 30 en teruggelezen.'


@schrijf('autotask', 'Tijd niet factureren en terug', na='tijd', sleutel='factureren')
def _(r):
    from .h_tarieven import weer_factureerbaar
    at, i = _at(r), r.geheugen['w.tijd']
    at.req('PATCH', 'TimeEntries', {'id': i, 'isNonBillable': True})
    if not _item(at, f'TimeEntries/{i}').get('isNonBillable'):
        raise ApiFout('Autotask zette de tijdregel niet op niet-factureerbaar.')
    weer_factureerbaar(at, i)
    return 'Op niet-factureerbaar gezet en terug.'


@schrijf('autotask', 'Tijd goedkeuren en intrekken', na='tijd', sleutel='goedkeuren')
def _(r):
    from .h_tarieven import tijd_goedkeuren
    at, i = _at(r), r.geheugen['w.tijd']
    ik = _ik(r, at)
    for weg in (False, True):
        d = tijd_goedkeuren(at, [i], ik, intrekken=weg)
        if d['errors']:
            raise ApiFout(('Intrekken: ' if weg else 'Goedkeuren: ') + '; '.join(map(str, d['errors'])))
        if bool(_item(at, f'TimeEntries/{i}').get('billingApprovalDateTime')) == weg:
            raise ApiFout('De goedkeuring is niet ' + ('ingetrokken.' if weg else 'terug te zien.'))
    return 'Goedgekeurd, teruggelezen en ingetrokken.'


@schrijf('autotask', 'Tijd verwijderen', na='tijd', sleutel='tijdweg')
def _(r):
    at, i = _at(r), r.geheugen['w.tijd']
    _at_doe(r, 'sd.tijd.weg', {'ticketId': at.ticket, 'timeId': i}, 'tijd', i)
    r.herhaal(lambda: not _item(at, f'TimeEntries/{i}'), 20, 2, 'Het verwijderen')
    return 'De tijdregel is weg.'


@schrijf('autotask', 'Checklist: aanmaken, afvinken, verwijderen', na='ticket', sleutel='checklist')
def _(r):
    at = _at(r)
    body = {'ticketID': at.ticket, 'itemName': r.naam, 'isCompleted': False}
    pad = f'Tickets/{at.ticket}/ChecklistItems'
    try:
        d = at.req('POST', pad, body)
    except ApiFout as e:
        if e.status not in (404, 405):
            raise
        pad = 'TicketChecklistItems'
        d = at.req('POST', pad, body)
    i = d.get('itemId')

    def regel() -> dict:
        return next(iter(at.query('TicketChecklistItems', [{'op': 'eq', 'field': 'ticketID', 'value': at.ticket}, {'op': 'eq', 'field': 'id', 'value': i}], ['id', 'itemName', 'isCompleted'], 5)), {})
    at.req('PATCH', pad, {'id': i, 'isCompleted': True})
    if not regel().get('isCompleted'):
        raise ApiFout('De checklistregel is niet afgevinkt.')
    at.req('DELETE', f'Tickets/{at.ticket}/ChecklistItems/{i}')
    if regel():
        raise ApiFout('De checklistregel staat er na het verwijderen nog.')
    return 'Aangemaakt, afgevinkt, teruggelezen en verwijderd.'


@schrijf('autotask', 'Interne notitie: aanmaken, wijzigen, verwijderen', na='ticket', sleutel='notitie')
def _(r):
    from . import h_autotask as A
    at = _at(r)
    publish = A.intern_publish(at)
    if publish is None:
        raise Overslaan("Autotask heeft geen zichtbaarheid 'Internal Only' voor notities")
    i = A._notitie(at, at.ticket, r.naam, 'Test van Justdata beheer.', A._instellingen(), publish=publish)
    if not i:
        raise ApiFout('Autotask gaf geen nummer voor de notitie terug.')
    _at_doe(r, 'sd.notitie.wijzig', {'ticketId': at.ticket, 'noteId': i, 'title': r.naam, 'text': 'Gewijzigd door de test.'}, 'notitie', i)
    if 'Gewijzigd' not in str(_item(at, f'Tickets/{at.ticket}/Notes/{i}').get('description') or ''):
        raise ApiFout('De wijziging van de notitie is niet terug te lezen.')
    d = _at_doe(r, 'sd.notitie.weg', {'ticketId': at.ticket, 'noteId': i}, 'notitie', i)
    r.register.weg(r.register.zoek('notitie', i))
    return 'Aangemaakt, gewijzigd en ' + ('verwijderd.' if d.get('deleted') else 'leeggemaakt (Autotask laat verwijderen niet toe; er blijft een lege regel op het testticket).')


@schrijf('autotask', 'Service call plannen, verzetten en annuleren', na='ticket', sleutel='servicecall')
def _(r):
    from . import h_autotask as A
    from . import h_servicecall as S
    at = _at(r)
    ik, mij = _ik(r, at), r.bewaker.mij
    wie = next((m for m in S.mensen(at.at) if m.get('resourceId') == ik['id'] and str(m.get('mail') or '').lower() == mij), None)
    if not wie:
        raise Overslaan('je Autotask-medewerker heeft een ander agenda-adres dan je eigen adres; de test zet niets in de agenda van een ander')
    dag = datetime.now() + timedelta(days=1)

    def tijden(uur: int) -> dict:
        return {'start': f'{dag:%Y-%m-%d}T{uur:02d}:00', 'end': f'{dag:%Y-%m-%d}T{uur:02d}:30'}
    r.register.voornemen('servicecall', r.naam, ticket=at.ticket)
    try:
        d = _at_doe(r, 'sc.nieuw', {'ticketId': at.ticket, 'who': wie['key'], 'description': r.naam, **tijden(6)})
        i = d['id']
    except ApiFout:   # misschien staat hij er toch: opzoeken op de exacte tekst, zodat hij wordt opgeruimd
        bedrijf = int(A._instellingen().get('internCompanyID') or 0)
        l = at.query('ServiceCalls', [{'op': 'eq', 'field': 'companyID', 'value': bedrijf}, {'op': 'eq', 'field': 'description', 'value': r.naam}], ['id', 'description'], 5)
        for x in l:
            if x.get('description') == r.naam:
                r.register.gemaakt('servicecall', x['id'], r.naam, ticket=at.ticket)
        if not l:
            r.register.weg({'soort': 'servicecall', 'naam': r.naam, 'id': ''})
        raise
    r.register.gemaakt('servicecall', i, r.naam, ticket=at.ticket)

    def mijn() -> dict:
        return next((x for x in _at_doe(r, 'sc.lijst', {'ticketId': at.ticket})['calls'] if x['id'] == i), {})
    if not mijn().get('start', '').endswith('06:00'):
        raise ApiFout('De service call staat niet op de gekozen tijd (tijdzone?).')
    _at_doe(r, 'sc.wijzig', {'id': i, 'description': r.naam, **tijden(7)}, 'servicecall', i)
    r.herhaal(mijn, 20, 2, 'De nieuwe tijd', lambda x: str(x.get('start') or '').endswith('07:00'))
    _at_doe(r, 'sc.verwijder', {'id': i}, 'servicecall', i)
    r.herhaal(lambda: not mijn(), 20, 2, 'Het annuleren')
    r.register.weg({'soort': 'servicecall', 'naam': r.naam, 'id': str(i)})
    if not d.get('calendar'):
        raise LetOp(f"In Autotask werkt het, maar de afspraak kwam niet in je agenda: {d.get('calendarError') or 'onbekend'}")
    return 'Gepland voor morgen (ook in je eigen agenda), verzet en geannuleerd.'


def _weg_servicecall(r, x: dict) -> str:
    at = _at(r, x.get('ticket'))
    sc = _item(at, f"ServiceCalls/{x['id']}")
    if not sc:
        return ''
    if sc.get('description') != x['naam']:
        raise Geweigerd('achter dit nummer staat een andere service call; er is niets verwijderd')
    at.controle('service call verwijderen')
    r.doe('sc.verwijder', {'id': int(x['id'])})
    return ''


def _weg_at(pad: str, veld: str):
    def weg(r, x: dict) -> str:
        at = _at(r, x.get('ticket'))
        if x['soort'] == 'tijd':
            e = _item(at, f"TimeEntries/{x['id']}")
            if not e:
                return ''
            if x['naam'] not in str(e.get(veld) or '') or e.get('ticketID') != at.ticket:
                raise Geweigerd('achter dit nummer staat een andere tijdregel; er is niets verwijderd')
            if e.get('billingApprovalDateTime'):
                at.req('PATCH', 'TimeEntries', {'id': int(x['id']), 'billingApprovalDateTime': None, 'billingApprovalResourceID': None})
        try:
            at.req('DELETE', pad.format(t=at.ticket, i=int(x['id'])))
        except ApiFout as e:
            if isinstance(e, Geweigerd) or not is_weg(e):
                raise
        return ''
    return weg


def _weg_notitie(r, x: dict) -> str:
    at = _at(r, x.get('ticket'))
    n = _item(at, f"Tickets/{at.ticket}/Notes/{x['id']}")
    if not n or str(n.get('title') or '').startswith('(verwijderd)'):
        return ''
    if n.get('title') != x['naam']:
        raise Geweigerd('achter dit nummer staat een andere notitie; er is niets verwijderd')
    at.controle('notitie verwijderen')
    r.doe('sd.notitie.weg', {'ticketId': at.ticket, 'noteId': int(x['id'])})
    return ''


def _weg_ticketstatus(r, x: dict) -> str:
    """Het testticket blijft bestaan (Autotask kent geen verwijderen), maar staat na afloop altijd weer op afgerond."""
    from . import h_autotask as A
    at = _at(r, x.get('ticket'))
    eind = A.eindstatussen(at.at)['complete']
    if str(_item(at, f'Tickets/{at.ticket}').get('status')) != str(eind):
        at.req('PATCH', 'Tickets', {'id': at.ticket, 'status': eind})
        r.herhaal(lambda: str(_item(at, f'Tickets/{at.ticket}').get('status')) == str(eind), 30, 2, 'Het afronden', door=True)
    return ''


_einde('autotask')

# ================================================================ IT Glue
_resten('itglue')


def itglue_org(r) -> dict:
    """De eigen Justdata-organisatie in IT Glue: precies een, op naam, en de app moet bij die naam ook echt die organisatie kiezen."""
    from . import h_itglue as IG
    l = [o for o in IG.orgs_snel() if re.match(r'^justdata( b\.?v\.?)?$', str(o.get('name') or '').strip(), re.I)]
    if len(l) != 1:
        raise Overslaan(f"de eigen organisatie 'Justdata' is {'niet' if not l else 'vaker dan een keer'} gevonden in IT Glue")
    if str((IG._organisatie(l[0]['name']) or {}).get('id')) != str(l[0]['id']):
        raise Overslaan('de naam Justdata is in de app aan een andere IT Glue-organisatie gekoppeld')
    return l[0]


def _ig_eis(r, wat: str, org_id, doc=None) -> None:
    """Vlak voor elke wijziging in IT Glue: eigen organisatie, en een document van deze test."""
    r.bewaker.eis(wat)
    if str(org_id) != str(itglue_org(r)['id']):
        raise Geweigerd(f'Tegengehouden: dit is niet de eigen Justdata-organisatie ({wat}).')
    if doc is not None and not r.register.zoek('document', doc):
        raise Geweigerd(f'Tegengehouden: dit document is niet van de test ({wat}).')


def _ig_doc(org, did: str) -> dict | None:
    from . import h_itglue as IG
    paden = (f'/organizations/{org}/relationships/documents/{did[1:]}', f'/documents/{did[1:]}') if did.startswith('d') else (f'/flexible_assets/{did}',)
    for i, pad in enumerate(paden):
        try:
            return (IG._req('GET', pad) or {}).get('data') or None
        except ApiFout as e:
            if e.status != 404 and i == len(paden) - 1:
                raise
    return None


def _ig_naam(d: dict | None) -> str:
    a = (d or {}).get('attributes') or {}
    return str(a.get('name') or (a.get('traits') or {}).get('titel') or '')


@schrijf('itglue', 'Testdocument aanmaken', sleutel='maken', recht='een API-sleutel met schrijfrechten')
def _(r):
    from . import h_itgluemap as MAP
    o = itglue_org(r)
    try:
        mappen = MAP._mappen_van(o['id'])
    except MAP.MapNiet as e:
        raise Overslaan(f'IT Glue geeft de mappen niet vrij ({e})') from None
    if not mappen:
        raise Overslaan('de organisatie Justdata heeft nog geen map in IT Glue; de test maakt geen mappen aan')
    m = next((x for x in mappen if not x.get('parent')), mappen[0])
    _ig_eis(r, 'document aanmaken', o['id'])
    with r.register.maken('document', r.naam, org=str(o['id'])):
        d = r.doe('doc.nieuw', {'title': r.naam, 'content': 'Dit is een test van Justdata beheer en wordt direct verwijderd.', 'kind': 'Overig', 'org': o['name'],
                                'folderId': m['id'], 'folderName': m['name']})
        if d.get('id'):
            r.register.gemaakt('document', d['id'], r.naam, org=str(o['id']))
    if not d.get('id'):
        raise ApiFout('IT Glue gaf geen nummer voor het document terug.')
    if not str(d['id']).startswith('d'):
        raise LetOp('Aangemaakt, maar als los onderdeel en niet als document in een map (de API laat documenten in mappen niet toe).')
    return 'Aangemaakt in een bestaande map.'


@schrijf('itglue', 'Teruglezen, wijzigen en opnieuw lezen', na='maken', sleutel='wijzigen')
def _(r):
    from . import h_documentatie as D
    x = _mijn(r, 'document')
    if not x['id'].startswith('d'):
        raise Overslaan('het testdocument is geen document in een map')
    d = {'id': x['id'], 'orgId': x['org'], 'org': itglue_org(r)['name'], 'title': r.naam}
    r.herhaal(lambda: _ig_naam(_ig_doc(x['org'], x['id'])), 30, 2, 'Het document', lambda n: n == r.naam)
    if 'test van justdata beheer' not in D._document_inhoud(d).lower():
        raise ApiFout('De titel staat er, maar de inhoud is niet terug te lezen.')
    nieuw = f'{r.naam} gewijzigd'
    _ig_eis(r, 'document wijzigen', x['org'], x['id'])
    r.register.hernoemd('document', x['id'], nieuw)
    D._document_opslaan(r.ctx('doc.opslaan', m365=False), d, {'titel': nieuw, 'inhoud': 'Gewijzigd door de test.'})
    r.herhaal(lambda: _ig_naam(_ig_doc(x['org'], x['id'])), 30, 2, 'De nieuwe titel', lambda n: n == nieuw)
    if 'gewijzigd door de test' not in D._document_inhoud(d).lower():
        raise ApiFout('De titel is gewijzigd, maar de nieuwe inhoud is niet terug te lezen.')
    return 'Titel en inhoud zijn doorgevoerd.'


def _weg_document(r, x: dict) -> str:
    from . import h_documentatie as D
    from . import h_itgluemap as MAP
    d = _ig_doc(x['org'], x['id'])
    if d:
        if not r.register.naam_klopt(x, _ig_naam(d)):
            raise Geweigerd('achter dit nummer staat een ander document; er is niets verwijderd')
        _ig_eis(r, 'document verwijderen', x['org'], x['id'])
        D._verwijder_een({'id': x['id'], 'orgId': x['org']})
        r.herhaal(lambda: _ig_doc(x['org'], x['id']) is None, 30, 2, 'Het verwijderen', door=True)
    for k, v in list((MAP._stand('itglue-docs', True).get(str(x['org'])) or {}).items()):
        if str(v) == x['id'][1:]:
            MAP._stand_zet('itglue-docs', x['org'], k, None)
    return ''


_einde('itglue')

# ================================================================ E-mail en agenda
_resten('mail')


def _eigen_adres(r, wat: str) -> str:
    from .h_mail import afzender
    r.bewaker.eis(wat)
    a = afzender(r.staat)
    if not a or a != r.bewaker.mij or '@' not in a:
        raise Geweigerd(f'Tegengehouden: alleen het eigen adres van de beheerder mag gebruikt worden ({wat}).')
    return a


@schrijf('mail', 'Proefmail aan jezelf', sleutel='mail', na='resten', recht='Mail.Send op de app-registratie')
def _(r):
    _eigen_adres(r, 'proefmail')
    r.doe('mail.test', {})
    return 'Verstuurd. Kijk in je postvak of hij is aangekomen en er goed uitziet.'


@schrijf('mail', 'Afspraak in je eigen agenda: maken, verzetten, verwijderen', sleutel='afspraak', na='resten', recht='Calendars.ReadWrite op de app-registratie')
def _(r):
    from . import h_servicecall as S
    a = _eigen_adres(r, 'afspraak')
    start = (datetime.now(timezone.utc) + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
    t = {'number': '', 'company': '', 'title': r.naam}
    with r.register.maken('afspraak', r.naam):
        i = S._afspraak(a, t, start, start + timedelta(minutes=15), 'Test van Justdata beheer.', 'de test')
        if i:
            r.register.gemaakt('afspraak', i, r.naam)
    if not i:
        raise ApiFout('Outlook gaf geen nummer voor de afspraak terug.')

    def begin() -> str:
        return str((S._graph('GET', f'/users/{a}/events/{i}?$select=id,subject,start').get('start') or {}).get('dateTime') or '')[:16]
    if begin() != f'{start:%Y-%m-%dT%H:%M}':
        raise ApiFout('De afspraak staat niet op de gekozen tijd.')
    later = start + timedelta(hours=1)
    _eigen_adres(r, 'afspraak verzetten')
    S._afspraak(a, t, later, later + timedelta(minutes=15), 'Verzet door de test.', 'de test', i)
    r.herhaal(begin, 20, 2, 'De nieuwe tijd', lambda s: s == f'{later:%Y-%m-%dT%H:%M}')
    _weg_afspraak(r, _mijn(r, 'afspraak'))
    r.register.weg({'soort': 'afspraak', 'naam': r.naam, 'id': str(i)})
    return 'Gemaakt, teruggelezen, verzet en verwijderd.'


def _weg_afspraak(r, x: dict) -> str:
    from . import h_servicecall as S
    a = _eigen_adres(r, 'afspraak verwijderen')
    pad = f"/users/{a}/events/{x['id']}"
    try:
        d = S._graph('GET', pad + '?$select=id,subject')
    except ApiFout as e:
        if e.status == 404:
            return ''
        raise
    if x['naam'] not in str(d.get('subject') or ''):
        raise Geweigerd('achter dit nummer staat een andere afspraak; er is niets verwijderd')
    S._graph('DELETE', pad)
    return ''


_einde('mail')

# ================================================================ Gedeelde opslag
_resten('opslag')


def _opslag(r, wat: str, titel: str) -> Any:
    """De gedeelde lijst, alleen voor een eigen proefregel."""
    from .h_backup import GEDEELD
    r.bewaker.eis(wat)
    if not re.match(r'^livetest-proef-\d{14}$', titel):
        raise Geweigerd(f'Tegengehouden: de test schrijft alleen in een eigen proefregel ({wat}).')
    return GEDEELD


@schrijf('opslag', 'Proefregel schrijven en teruglezen', sleutel='maken')
def _(r):
    titel = f'livetest-proef-{r.stempel}'
    G = _opslag(r, 'opslag schrijven', titel)
    with r.register.maken('opslag', titel, id=titel):
        G.schrijf_raw(titel, json.dumps({'stand': 1}))
    r.herhaal(lambda: json.loads(G.lees_vers_tag(titel)[0] or '{}'), 30, 2, 'De proefregel', lambda d: d.get('stand') == 1)
    return 'Geschreven en vers teruggelezen.'


@schrijf('opslag', 'Wijzigen, ook als een collega tegelijk wijzigt', na='maken', sleutel='wijzigen')
def _(r):
    from .h_backup import Botsing
    titel = f'livetest-proef-{r.stempel}'
    G = _opslag(r, 'opslag wijzigen', titel)
    _, tag = G.lees_vers_tag(titel)
    G.schrijf_als(titel, json.dumps({'stand': 2}), tag)
    if json.loads(G.lees_vers_tag(titel)[0] or '{}').get('stand') != 2:
        raise ApiFout('De wijziging is niet terug te lezen.')
    _opslag(r, 'opslag wijzigen', titel)
    try:
        G.schrijf_als(titel, json.dumps({'stand': 3}), tag)   # met de oude versie: een collega was ons net voor
    except Botsing:
        return 'Gewijzigd, en een wijziging op een verouderde versie wordt tegengehouden.'
    raise LetOp('Gewijzigd, maar SharePoint houdt een verouderde versie niet tegen: twee collega\'s die tegelijk opslaan kunnen elkaar overschrijven.')


def _weg_opslag(r, x: dict) -> str:
    G = _opslag(r, 'opslag opruimen', x['id'])
    G.schrijf_raw(x['id'], None)
    if G.lees_raw(x['id'], 0) is not None:
        raise ApiFout('de proefregel staat er nog')
    return ''


_einde('opslag')

WEG = {'gebruiker': _weg_gebruiker, 'groep': _weg_groep, 'lijst': _weg_exo('lijst', 'Distributielijst', 'Get-DistributionGroup'),
       'postvak': _weg_exo('postvak', 'Gedeeld postvak', 'Get-Mailbox'), 'map': _weg_map, 'profiel': _weg_profiel, 'servicecall': _weg_servicecall,
       'tijd': _weg_at('TimeEntries/{i}', 'summaryNotes'), 'checklist': _weg_at('Tickets/{t}/ChecklistItems/{i}', ''), 'tweede': _weg_at('Tickets/{t}/SecondaryResources/{i}', ''),
       'notitie': _weg_notitie, 'ticketstatus': _weg_ticketstatus, 'document': _weg_document, 'afspraak': _weg_afspraak, 'opslag': _weg_opslag}
