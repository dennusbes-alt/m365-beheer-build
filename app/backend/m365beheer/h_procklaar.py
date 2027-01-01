"""Na de laatste stap van de procedure in dienst / uit dienst: de klant inlichten en het ticket afronden, in een keer (v2.138, 'tel.proc.klaar').

Het bericht staat klaar met wat er echt is gedaan. Alleen wat de app zelf heeft gecontroleerd of uitgevoerd komt er vanzelf in; wat met de hand is
vastgelegd (een reden of toelichting van de medewerker) blijft intern en staat bij de aandachtspunten. Wachtwoorden staan er nooit in.
Volgorde bij afronden: eerst de e-mail, dan tijd en status. Mislukt het boeken, dan weet de app dat de klant al bericht heeft (`ingelicht`).
"""
from __future__ import annotations

from . import h_telproc as T
from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth


def _nieuw(r: dict) -> tuple[list[str], list[str]]:
    """(regels, let op) voor een nieuwe medewerker."""
    k, v, s, th, g = r.get('klaar') or {}, r.get('velden') or {}, r.get('server') or {}, r.get('thuis') or {}, str(r.get('gegevens') or '')
    uit, op = [], []
    if r.get('email') and 'm365' in k:
        uit.append(f"E-mailadres en gebruikersnaam voor Microsoft 365: {r['email']}")
    if 'server' in k:
        if s.get('sam'):
            uit.append(f"Gebruikersnaam op de server: {s['sam']}")
        else:
            op.append(f"{r['naam']}: het serveraccount is met de hand vastgelegd ({s.get('hand') or 'zonder toelichting'}).")
    if th.get('user'):
        uit.append(f"Thuiswerken: gebruikersnaam {th['user']}. De bestanden en de handleiding staan in een aparte e-mail.")
    if v.get('ext'):
        uit.append(f"Telefonie: extensie {v['ext']}" + (f", mobiel nummer {v['nummer']}" if v.get('nummer') else ''))
    if str(r.get('verstuurd') or '').startswith('gemaild aan'):
        uit.append('E-sim: de QR-code en de confirmatiecode staan in een aparte e-mail.')
    if g.startswith('gemaild aan'):
        uit.append('Wachtwoorden: die staan in de aparte e-mail met inloggegevens.')
    elif not g:
        op.append(f"{r['naam']}: de wachtwoorden zijn in deze procedure niet doorgegeven. Ze staan in de interne notitie 'Inloggegevens' op het ticket; geef ze apart door.")
    return uit, op


def _uit(r: dict) -> tuple[list[str], list[str]]:
    """(regels, let op) voor een medewerker uit dienst."""
    k, v, s, vpn, m = r.get('klaar') or {}, r.get('velden') or {}, r.get('server') or {}, r.get('vpn') or {}, r.get('m365') or {}
    uit, op = [], []
    if 'm365' in k and not m.get('reden'):
        uit.append('Microsoft 365: het account' + (f" {r['email']}" if r.get('email') else '') + ' is geblokkeerd. Aanmelden kan niet meer.')
    if 'server' in k:
        if s.get('sam') and not s.get('hand'):
            uit.append(f"Server: het account {s['sam']} is uitgeschakeld.")
        else:
            op.append(f"{r['naam']}: het serveraccount is met de hand vastgelegd ({s.get('hand') or 'zonder toelichting'}).")
    if vpn.get('weg'):
        uit.append('Thuiswerken: de VPN-toegang is verwijderd.')
    elif 'vpn' in k:
        op.append(f"{r['naam']}: geen VPN-gebruiker verwijderd ({vpn.get('tekst') or 'zonder toelichting'}).")
    if v.get('ext'):
        uit.append(f"Telefonie: extensie {v['ext']} staat niet meer op naam van {r['naam']}.")
    return uit, op


def bericht(runs: list[dict]) -> tuple[str, str, list[str]]:
    """(bericht aan de klant, wat er is gedaan voor tijdregel en oplossing, aandachtspunten). Aanhef en afsluiting zet de e-mail er zelf bij."""
    delen, kort, op = [], [], []
    for r in runs:
        regels, o = (_uit if r['soort'] == 'uit' else _nieuw)(r)
        if (r.get('m365') or {}).get('reden'):
            o = [f"{r['naam']}: Microsoft 365 is doorgegaan zonder goedgekeurde controle ({r['m365']['reden']})."] + o
        kop = f"{r['naam']} is uit dienst gemeld. " + ('Dit is uitgevoerd:' if regels else 'Uw melding is verwerkt.') if r['soort'] == 'uit' else f"Alles staat klaar voor {r['naam']}."
        delen.append('\n'.join([kop, *([''] + [f'- {x}' for x in regels] if regels else [])]))
        kort.append(' '.join([f"Medewerker uit dienst: {r['naam']}." if r['soort'] == 'uit' else f"Nieuwe medewerker ingericht: {r['naam']}.", *(x if x.endswith('.') else x + '.' for x in regels)]))
        op += o
    return '\n\n'.join(delen) + '\n\nKlopt er iets niet of mist u nog iets? Laat het ons weten.', '\n'.join(kort), op


def _runs(b: dict) -> tuple[list[dict], list[dict]]:
    """(klare, nog lopende) procedures op het ticket."""
    l = [r for r in T._lees(True)['runs'] if str(r['ticketId']) == str(b.get('ticketId'))]
    return [r for r in l if r['status'] == 'klaar'], [r for r in l if r['status'] == 'open']


def _dicht(at, t: dict) -> bool:
    from . import h_autotask as A
    return str(t.get('status')) in {str(x) for x in A.eindstatussen(at).values() if x is not None}


@api('tel.proc.klaar')
def klaar(c: Ctx, b: dict) -> dict:
    """{ticketId}: voorstel om de klant in te lichten en het ticket af te ronden."""
    from . import h_autotask as A
    from .h_licenties import voor_ticket
    from .h_servicedesk import _ticket
    from .h_wijzigingen import per_ticket
    _zet_auth(c)
    af, loopt = _runs(b)
    if not af:
        raise ApiFout('De procedure op dit ticket is nog niet klaar.')
    at = A._at()
    t = _ticket(at, b['ticketId'])
    tekst, gedaan, op = bericht(af)
    tid = int(b['ticketId'])
    return {'dicht': _dicht(at, t), 'bericht': tekst, 'gedaan': gedaan, 'letOp': op, 'loopt': [{'id': r['id'], 'naam': r['naam']} for r in loopt],
            'ingelicht': next((r['ingelicht'] for r in reversed(af) if r.get('ingelicht')), None), 'uitAdressen': [r['email'].lower() for r in af if r['soort'] == 'uit' and r.get('email')],
            'wijzigingen': len(voor_ticket(tid)) or per_ticket().get(tid, 0)}


@api('tel.proc.klaar.afronden')
def afronden(c: Ctx, b: dict) -> dict:
    """{ticketId, bericht ('' = klant niet mailen), gedaan, minutes, end, niveau, outside, changes}: klant mailen, tijd boeken en ticket afronden."""
    from . import h_autotask as A
    from .h_licenties import afronden_controleren
    from .h_servicedesk import _contact_informeren, _ticket, sd_afsluiten
    _zet_auth(c)
    af, loopt = _runs(b)
    if not af:
        raise ApiFout('De procedure op dit ticket is nog niet klaar.')
    from .h_afsluiten import open_punten, punten_eis, zonder_tijd
    mailt = bool(str(b.get('bericht') or '').strip())
    T.eis_klaar(b['ticketId'], ('contract',) * (b.get('end') == 'invoice') + ('klant',) * mailt)
    tekst, gedaan = str(b.get('bericht') or '').strip()[:6000], str(b.get('gedaan') or '').strip()[:7000]
    # alles nakijken voordat er iets de deur uit gaat
    if len(gedaan) < 5:
        raise ApiFout('Vul in wat er is gedaan; dat komt in het ticket.')
    if b.get('end') not in ('complete', 'invoice'):
        raise ApiFout('Kies hoe het ticket wordt afgerond.')
    if not 0 <= int(b.get('minutes') or 0) <= 960:
        raise ApiFout('Vul de tijd in (0 tot 960 minuten).')
    if b['end'] == 'invoice':
        afronden_controleren(b['ticketId'], b.get('changes'))
    at = A._at()
    t = _ticket(at, b['ticketId'])
    if _dicht(at, t):
        raise ApiFout('Dit ticket is al afgerond, misschien door een collega.')
    punten_eis(open_punten(at, [b['ticketId']]).get(int(b['ticketId'])), b.get('toch'))
    if not int(b.get('minutes') or 0):
        zonder_tijd(at, b['ticketId'], b.get('reden'))
    if A.eindstatussen(at).get(b['end']) is None:
        raise ApiFout('Deze eindstatus bestaat niet in Autotask. Er is niets verstuurd of geboekt.')
    mail = ''
    if tekst:
        mail = _contact_informeren(c, at, t, A._ik(at), tekst, A._instellingen())
        _merk(af, {'ingelicht': {'at': T._nu(), 'hoe': mail}})
        c.L(f"Ticket {t.get('ticketNumber')}: {mail}.")
        _klant_vink(c, b['ticketId'])
    r = sd_afsluiten(c, {'items': [{'id': b['ticketId'], 'number': t.get('ticketNumber'), 'minutes': int(b.get('minutes') or 0), 'text': gedaan, 'end': b['end'],
                                    'niveau': b.get('niveau'), 'outside': b.get('outside'), 'changes': b.get('changes'), 'reden': b.get('reden'), 'toch': True}]})
    x = r['results'][0]
    if not x['ok']:
        return {'ok': False, 'mail': mail, 'error': x.get('error') or 'Het ticket kon niet worden afgerond.'}
    _merk(af, {'ticketKlaar': T._nu()})
    return {'ok': True, 'mail': mail, 'end': b['end'], 'minutes': int(b.get('minutes') or 0)}


def _klant_vink(c, ticket_id) -> None:
    """De klant heeft bericht: die stap op de afvinklijst(en) afvinken, anders kan het ticket niet dicht."""
    from .h_afsluiten import lijst_open
    from .h_afvinklijst import vink_sleutel
    try:
        for _ in range(sum(1 for _, i in lijst_open(ticket_id) if i.get('key') == 'klant')):
            vink_sleutel(c, ticket_id, 'klant')
    except Exception as e:  # noqa: BLE001
        T.log.info('Afvinklijst, klant ingelicht: %s', str(e)[:160])


def _merk(runs: list[dict], w: dict) -> None:
    """Op de procedures bewaren; mag het afronden zelf nooit laten mislukken."""
    ids = {r['id'] for r in runs}
    try:
        with T._lock:
            d = T._lees(True)
            for r in d['runs']:
                if r['id'] in ids:
                    r.update(w)
            T._schrijf(d)
    except Exception as e:  # noqa: BLE001
        T.log.info('Procedure, afronden bewaren: %s', str(e)[:160])
