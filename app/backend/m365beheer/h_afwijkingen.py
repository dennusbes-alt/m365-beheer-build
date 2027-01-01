"""Afwijkingen (v2.170, adviesrapport 5.5.7, 5.7.6 en 5.7.10): een plek voor alles wat niet klopt, met een eigenaar, de oorzaak, wat er is
gedaan en een hercontrole. Gedeeld in GEDEELD 'afwijkingen'.

Stappen: open -> opgelost (met wat er is gedaan) -> akkoord (hercontrole door iemand anders). Keurt de controleur het af, dan is hij weer open.
Andere onderdelen melden zelf via `melden(bron=, sleutel=, klant=, tekst=, ticket_id=)`; dezelfde bron + sleutel geeft nooit een tweede regel.
Zolang een afwijking niet akkoord is, houdt hij het goedkeuren van de factuur met dat ticket tegen (h_facturatie)."""
from __future__ import annotations

import json
import logging
import secrets
import threading
import time
from datetime import datetime, timedelta

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth

log = logging.getLogger('m365beheer')
TITEL = 'afwijkingen'
BRONNEN = {'handmatig': 'Zelf gemeld', 'kwaliteit': 'Kwaliteitscontrole', 'facturatie': 'Facturatie', 'bestelling': 'Bestelling of levering', 'licentie': 'Licenties en contract',
           'tijd': 'Tijdregistratie', 'koppeling': 'Koppeling', 'zonderuren': 'Ticket zonder uren'}
OORZAKEN = ['Niet of verkeerd geregistreerd', 'Uren ontbreken of kloppen niet', 'Verkeerd contract of tarief', 'Aantal klopt niet', 'Prijs klopt niet', 'Levering klopt niet',
            'Fout in een koppeling', 'Afspraak met de klant onduidelijk', 'Anders']
BEWAAR = 400   # dagen dat een afgehandelde afwijking zichtbaar blijft
_lock = threading.Lock()


def muteer(titel: str, fn, leeg=dict):
    """Gedeelde stand vers lezen, met fn(stand) aanpassen en wegschrijven; was een collega net eerder, dan opnieuw. Geeft wat fn teruggeeft."""
    from .h_backup import Botsing
    with _lock:
        for poging in range(6):
            w, tag = GEDEELD.lees_vers_tag(titel)
            try:
                d = json.loads(w) if w else leeg()
            except ValueError:   # beschadigd: nooit als leeg opslaan, dan is alles van iedereen weg
                log.warning('Gedeelde opslag %s is onleesbaar (%d tekens)', titel, len(w))
                raise ApiFout('De gedeelde gegevens hiervan zijn niet te lezen; er is niets gewijzigd. Meld dit bij de app-beheerder.') from None
            if not isinstance(d, type(leeg())):
                d = leeg()
            uit = fn(d)
            try:
                GEDEELD.schrijf_als(titel, json.dumps(d, ensure_ascii=False, separators=(',', ':')), tag)
                return uit
            except Botsing:
                time.sleep(0.3 * (poging + 1))
    raise ApiFout('Een collega wijzigde dit tegelijk. Probeer het opnieuw.')


def lees(titel: str, leeg=dict, ttl: int = 30):
    w = GEDEELD.lees_raw(titel, ttl)
    try:
        d = json.loads(w) if w else leeg()
    except ValueError:
        d = leeg()
    return d if isinstance(d, type(leeg())) else leeg()


def _nu() -> str:
    return datetime.now().isoformat(timespec='minutes')


def _items(d: dict) -> list[dict]:
    return d.setdefault('items', [])


def alle(ttl: int = 30) -> list[dict]:
    return _items(lees(TITEL, ttl=ttl))


def open_voor(ticket_ids) -> dict[int, list[dict]]:
    """{ticketId: afwijkingen die nog niet akkoord zijn}"""
    ids = {int(x) for x in ticket_ids if str(x or '').isdigit()}
    uit: dict[int, list[dict]] = {}
    for a in alle():
        if a.get('status') != 'akkoord' and a.get('ticketId') in ids:
            uit.setdefault(a['ticketId'], []).append(a)
    return uit


def melden(bron: str, sleutel: str = '', klant: str = '', tekst: str = '', ticket_id=None, eigenaar: dict | None = None, oorzaak: str = '', door: str = '') -> dict:
    """Een afwijking vastleggen (ook vanuit andere onderdelen). Staat hij er al (zelfde bron en sleutel, nog niet akkoord), dan wordt die
    bijgewerkt en niet nog een keer gemeld."""
    tekst = str(tekst or '').strip()
    if not tekst:
        raise ApiFout('Schrijf wat er niet klopt.')

    def doe(d):
        nu = _nu()
        grens = (datetime.now() - timedelta(days=BEWAAR)).isoformat()
        d['items'] = [a for a in _items(d) if a.get('status') != 'akkoord' or str(a.get('controleAt') or '') >= grens]
        if sleutel:
            oud = next((a for a in d['items'] if a.get('bron') == bron and a.get('sleutel') == str(sleutel) and a.get('status') != 'akkoord'), None)
            if oud:
                oud['tekst'] = tekst[:1000]
                if eigenaar and not oud.get('eigenaar'):
                    oud['eigenaar'] = eigenaar
                return oud
        nieuw = {'id': secrets.token_hex(5), 'bron': bron if bron in BRONNEN else 'handmatig', 'sleutel': str(sleutel or ''), 'klant': str(klant or '')[:160],
                 'tekst': tekst[:1000], 'ticketId': int(ticket_id) if str(ticket_id or '').isdigit() else None, 'eigenaar': eigenaar or None,
                 'oorzaak': str(oorzaak or '')[:120], 'status': 'open', 'door': str(door or '')[:120], 'at': nu, 'verloop': []}
        d['items'].append(nieuw)
        return nieuw
    return muteer(TITEL, doe)


def _wie(c: Ctx) -> str:
    from .h_declaratie import mijn_naam
    return mijn_naam(c.staat)


def _ik_sleutel() -> set[str]:
    """Hoe ik als eigenaar kan voorkomen: mijn Autotask-medewerker, op een gedeeld account alleen met mijn eigen rol."""
    from . import h_autotask as A
    try:
        ik = A._ik(A._at())
    except ApiFout:
        return set()
    return {f"{ik['id']}:{ik.get('role')}"} if ik.get('shared') else {str(ik['id']), f"{ik['id']}:{ik.get('role')}"}


def _eigenaar(c: Ctx, sleutel) -> dict | None:
    from . import h_autotask as A
    if not sleutel:
        return None
    m = next((m for m in A.medewerkers(A._at()) if m['key'] == str(sleutel)), None)
    if not m:
        raise ApiFout('Deze medewerker staat niet (meer) in Autotask. Kies een andere eigenaar.')
    return {'key': m['key'], 'name': m['name']}


def _pak(d: dict, i) -> dict:
    a = next((a for a in _items(d) if a['id'] == str(i)), None)
    if not a:
        raise ApiFout('Deze afwijking staat niet meer in de lijst. Ververs het overzicht.')
    return a


def _spoor(a: dict, wie: str, wat: str) -> None:
    a['verloop'] = [*(a.get('verloop') or []), {'at': _nu(), 'wie': wie, 'wat': wat[:400]}][-25:]


@api('afw.lijst')
def afw_lijst(c: Ctx, b: dict) -> dict:
    """{fresh?}: alle afwijkingen, met de keuzelijsten en wie ik ben (voor 'Van mij')."""
    from . import h_autotask as A
    _zet_auth(c)
    items = alle(0 if b.get('fresh') else 30)
    try:
        mensen = [{'key': m['key'], 'name': m['name']} for m in A.medewerkers(A._at())]
    except ApiFout:
        mensen = []
    mij = _ik_sleutel()
    volg = {'open': 0, 'opgelost': 1, 'akkoord': 2}
    wie = _wie(c)
    uit = [{**a, 'bronNaam': BRONNEN.get(a.get('bron'), a.get('bron')), 'mijn': (a.get('eigenaar') or {}).get('key') in mij, 'zelf': a.get('opgelostDoor') == wie,
            'dagen': (datetime.now() - datetime.fromisoformat(a['at'])).days if a.get('at') else 0} for a in items]
    uit.sort(key=lambda a: str(a.get('at') or ''), reverse=True)
    uit.sort(key=lambda a: volg.get(a.get('status'), 0))
    return {'items': uit, 'mensen': mensen, 'oorzaken': OORZAKEN, 'bronnen': BRONNEN}


@api('afw.nieuw')
def afw_nieuw(c: Ctx, b: dict) -> dict:
    """{tekst, klant?, ticketId?, eigenaar?, oorzaak?, bron?}"""
    _zet_auth(c)
    if len(str(b.get('tekst') or '').strip()) < 5:
        raise ApiFout('Schrijf kort wat er niet klopt.')
    bron = b.get('bron') if b.get('bron') in BRONNEN else 'handmatig'
    a = melden(bron=bron, sleutel=str(b.get('sleutel') or ''), klant=b.get('klant') or '', tekst=b['tekst'], ticket_id=b.get('ticketId'),
               eigenaar=_eigenaar(c, b.get('eigenaar')), oorzaak=b.get('oorzaak') or '', door=_wie(c))
    c.L(f"Afwijking gemeld{': ' + a['klant'] if a['klant'] else ''}: {a['tekst'][:160]}")
    return {'id': a['id']}


@api('afw.wijzig')
def afw_wijzig(c: Ctx, b: dict) -> dict:
    """{id, eigenaar?, oorzaak?, tekst?}"""
    _zet_auth(c)
    eig = _eigenaar(c, b.get('eigenaar')) if 'eigenaar' in b else None
    wie = _wie(c)

    def doe(d):
        a = _pak(d, b.get('id'))
        if a['status'] == 'akkoord':
            raise ApiFout('Deze afwijking is al afgerond.')
        if 'eigenaar' in b and (a.get('eigenaar') or {}).get('key') != (eig or {}).get('key'):
            a['eigenaar'] = eig
            _spoor(a, wie, f"Eigenaar: {eig['name'] if eig else 'niemand'}")
        if 'oorzaak' in b and str(b['oorzaak'] or '') != a.get('oorzaak'):
            a['oorzaak'] = str(b['oorzaak'] or '')[:120]
            _spoor(a, wie, f"Oorzaak: {a['oorzaak'] or 'leeg'}")
        if str(b.get('tekst') or '').strip():
            a['tekst'] = str(b['tekst']).strip()[:1000]
        return dict(a)
    a = muteer(TITEL, doe)
    c.L(f"Afwijking bijgewerkt: {a['tekst'][:120]}")
    return {}


@api('afw.opgelost')
def afw_opgelost(c: Ctx, b: dict) -> dict:
    """{id, oplossing, oorzaak}: wat er is gedaan. Daarna controleert iemand anders."""
    _zet_auth(c)
    opl, oorzaak, wie = str(b.get('oplossing') or '').strip(), str(b.get('oorzaak') or '').strip(), _wie(c)
    if len(opl) < 5:
        raise ApiFout('Schrijf kort wat je hebt gedaan om het op te lossen.')
    if not oorzaak:
        raise ApiFout('Kies de oorzaak, dan zien we wat vaker misgaat.')

    def doe(d):
        a = _pak(d, b.get('id'))
        if a['status'] == 'akkoord':
            raise ApiFout('Deze afwijking is al afgerond.')
        a.update(status='opgelost', oplossing=opl[:1000], oorzaak=oorzaak[:120], opgelostDoor=wie, opgelostAt=_nu())
        _spoor(a, wie, f'Opgelost: {opl}')
        return dict(a)
    a = muteer(TITEL, doe)
    c.L(f"Afwijking opgelost: {a['tekst'][:120]} ({opl[:160]}).")
    return {}


@api('afw.controle')
def afw_controle(c: Ctx, b: dict) -> dict:
    """{id, akkoord, reden?}: hercontrole door iemand anders dan wie het oploste (de directie mag het altijd)."""
    from .rechten import is_directie
    _zet_auth(c)
    ok, reden, wie = bool(b.get('akkoord')), str(b.get('reden') or '').strip(), _wie(c)
    if not ok and len(reden) < 5:
        raise ApiFout('Schrijf kort wat er nog niet klopt.')

    def doe(d):
        a = _pak(d, b.get('id'))
        if a['status'] != 'opgelost':
            raise ApiFout('Deze afwijking is nog niet opgelost, of is al gecontroleerd.')
        if a.get('opgelostDoor') == wie and not is_directie(c.staat):
            raise ApiFout('Je hebt deze afwijking zelf opgelost. Laat een collega de controle doen.')
        if ok:
            a.update(status='akkoord', controleDoor=wie, controleAt=_nu())
            _spoor(a, wie, 'Gecontroleerd en akkoord')
        else:
            a.update(status='open')
            _spoor(a, wie, f'Niet akkoord: {reden}')
        return dict(a)
    a = muteer(TITEL, doe)
    c.L(f"Hercontrole {'akkoord' if ok else 'niet akkoord'}: {a['tekst'][:120]}")
    return {}


def melding(ik: dict) -> list[dict]:
    """Meldingencentrum: open afwijkingen op mijn naam."""
    mij = {f"{ik['id']}:{ik.get('role')}"} if ik.get('shared') else {str(ik['id']), f"{ik['id']}:{ik.get('role')}"}
    return [{'id': f"afw-{a['id']}-{len(a.get('verloop') or [])}", 'kind': 'afwijking', 'title': f"Afwijking voor jou{': ' + a['klant'] if a.get('klant') else ''}",
             'text': a['tekst'][:200], 'at': str(a.get('at') or '')[11:], 'go': 'afwijkingen'} for a in alle(120) if a.get('status') == 'open' and (a.get('eigenaar') or {}).get('key') in mij]
