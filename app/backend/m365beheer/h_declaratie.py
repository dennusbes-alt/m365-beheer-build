"""Declaraties (v2.74, 'dc.'): iedere medewerker met een Justdata-login declareert kosten (bijv. parkeren, een kabel voor een klant)
met een korte omschrijving en optioneel bijlagen. De administratie handelt ze af of wijst ze af (met reden).

- Indienen (`dc.nieuw`): bijlagen naar de documentbibliotheek van de Justdata-rootsite (map 'Justdata beheer/Declaraties/<jaar>/<id>'),
  de declaratie in GEDEELD 'declaraties'. Daarna een e-mail (namens de medewerker, Mail.Send van de app-registratie) aan de
  administratie met de tekst, de bijlagen (tot 3 MB in de mail, altijd ook als link) en twee knoppen: 'Declaratie afgehandeld' en
  'Afwijzen'. De knoppen werken zonder inloggen: ondertekende links naar /todo/declaratie.php (zelfde geheim en server als de
  to-do-knop; GET toont alleen de declaratie, pas de knop (POST) handelt af; afwijzen vraagt een reden).
- De app (elke collega met de app open, elke minuut, `sync`) haalt afhandelingen van de server op, zet de status in GEDEELD en
  bevestigt. Afgewezen = e-mail aan de medewerker (namens de administratie) met de reden.
- In de app (`dc.lijst`, `dc.afhandelen`, `dc.afwijzen`): de administratie en de directie zien alle declaraties; de rest alleen
  de eigen. Wie de administratie is, staat in GEDEELD 'declaratie-instellingen' (e-mailadressen, in te stellen door de directie
  bij Instellingen); geen namen of adressen in de code.
- De administratie heeft geen Autotask-account nodig: in de app ziet zij alleen Facturatie en Declaraties. Afhandelen/afwijzen
  (app en e-mailknop) raakt Autotask nooit en blijft altijd werken.
- Autotask (v2.116.16, `h_onkosten`): elke declaratie wordt ook een onkostenpost in Autotask (onkostenrapport op naam van de
  indiener, ingediend), op de achtergrond; doorbelasten aan de klant blijft een TicketCharge (`dc.product`).
"""
from __future__ import annotations

import base64
import json
import logging
import re
import secrets
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlencode

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _AUTH, GEDEELD, _root_site, _zet_auth
from .rechten import is_directie, is_justdata

log = logging.getLogger('m365beheer')
MAP = 'Justdata beheer/Declaraties'
MAX_BESTAND = 25 * 1024 * 1024
MAX_IN_MAIL = 3 * 1024 * 1024
GELDIG_DAGEN = 60
ADRES = re.compile(r'^[^@\s]+@[^@\s]+\.[a-z]{2,}$', re.I)
_lock = threading.Lock()
_SYNC = {'t': 0.0, 'loop': False}
_DEEL: dict = {'fout': None}   # laatste uitkomst van het delen van de bijlagenmap in deze sessie ('' = gelukt); getoond bij Declaraties


# ---------------------------------------------------------------- wie is de administratie
def instellingen() -> dict:
    w = GEDEELD.lees_raw('declaratie-instellingen', 300)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return {'administratie': [a for a in (d.get('administratie') or []) if ADRES.match(str(a))],
            'deelFout': _DEEL['fout'] if _DEEL['fout'] is not None else str(d.get('deelFout') or '')}


def mijn_adres(staat) -> str:
    try:
        return str((staat.auth.account or {}).get('username') or '').strip().lower()
    except Exception:  # noqa: BLE001
        return ''


def mijn_naam(staat) -> str:
    try:
        return str((staat.auth.account or {}).get('name') or '').strip() or mijn_adres(staat)
    except Exception:  # noqa: BLE001
        return mijn_adres(staat)


def is_administratie(staat) -> bool:
    if not is_justdata(staat):
        return False
    _AUTH.setdefault('auth', staat.auth)   # v2.169.3: direct na het inloggen kende de gedeelde lijst de login nog niet ('Niet aangemeld')
    try:
        return mijn_adres(staat) in {a.lower() for a in instellingen()['administratie']}
    except Exception:  # noqa: BLE001
        return False


def administratie_bekend() -> bool:
    """v2.169.3: is de gedeelde instelling deze sessie echt gelezen? Zo niet, dan zegt 'geen administratie' niets (storing) en moet de
    app het opnieuw vragen in plaats van Facturatie te verbergen."""
    return bool(GEDEELD.geladen)


def _mag_afhandelen(c: Ctx) -> None:
    if not (is_administratie(c.staat) or is_directie(c.staat)):
        raise ApiFout('Declaraties afhandelen doet de administratie.')


# ---------------------------------------------------------------- opslag
def _lees(vers: bool = False) -> list[dict]:
    w = GEDEELD.lees_raw('declaraties', 0 if vers else 60)
    try:
        return json.loads(w) if w else []
    except ValueError:
        return []


def _toevoegen(d: dict) -> None:
    """Declaratie erbij, met versiecontrole: dient een collega op hetzelfde moment ook iets in, dan raakt er geen weg."""
    from .h_afwijkingen import muteer
    grens = time.time() - 2 * 365 * 86400   # 2 jaar bewaren

    def doe(lijst):
        if not any(x.get('id') == d['id'] for x in lijst):
            lijst.append(d)
        lijst[:] = [x for x in lijst if x.get('ts', 0) > grens or x.get('status') == 'open'][-1500:]
    with _lock:
        muteer('declaraties', doe, list)


class _Niets(Exception):
    pass


def _wijzig(did: str, fn) -> dict | None:
    """Vers lezen, één declaratie aanpassen (fn geeft False = niets doen), opslaan met versiecontrole. Geeft de declaratie terug."""
    from .h_afwijkingen import muteer

    def doe(lijst):
        d = next((x for x in lijst if x.get('id') == did), None)
        if not d or fn(d) is False:
            raise _Niets   # niets te wijzigen: ook niets schrijven
        return d
    with _lock:
        try:
            return muteer('declaraties', doe, list)
        except _Niets:
            return None


def _graph_vraag(sessie, methode: str, url: str, **kw):
    """Aanvraag voor een bijlage: geen verbinding of een time-out wordt een gewone melding."""
    import requests
    try:
        return getattr(sessie, methode)(url, **kw)
    except requests.exceptions.RequestException as e:
        raise ApiFout(f'SharePoint gaf geen antwoord ({type(e).__name__}). Controleer de verbinding en probeer het opnieuw.') from None


# ---------------------------------------------------------------- bijlagen in SharePoint (Justdata-rootsite)
def _graph():
    g = GEDEELD._g()
    return g, _root_site(g)


def _upload(g, site: str, pad: str, data: bytes) -> dict:
    from .clients import GB
    kop = {'Authorization': 'Bearer ' + g._token()}
    url = f"{GB}/sites/{site}/drive/root:/{quote(pad)}"
    if len(data) <= 4 * 1024 * 1024:
        r = _graph_vraag(g.s, 'put', url + ':/content', data=data, headers={**kop, 'Content-Type': 'application/octet-stream'}, timeout=120)
        if r.status_code >= 400:
            raise ApiFout(f'Bijlage opslaan mislukt ({r.status_code}): {r.text[:200]}', r.status_code)
        return r.json()
    s = _graph_vraag(g.s, 'post', url + ':/createUploadSession', json={'item': {'@microsoft.graph.conflictBehavior': 'rename'}}, headers=kop, timeout=60)
    if s.status_code >= 400:
        raise ApiFout(f'Bijlage opslaan mislukt ({s.status_code}): {s.text[:200]}', s.status_code)
    up, stuk, r = s.json()['uploadUrl'], 5 * 1024 * 1024, None
    for i in range(0, len(data), stuk):
        deel = data[i:i + stuk]
        r = _graph_vraag(g.s, 'put', up, data=deel, headers={'Content-Range': f'bytes {i}-{i + len(deel) - 1}/{len(data)}'}, timeout=180)
        if r.status_code >= 400:
            raise ApiFout(f'Bijlage opslaan mislukt ({r.status_code}): {r.text[:200]}', r.status_code)
    return r.json()


def deel_met_administratie(g=None, site: str = '', adressen: list | None = None) -> str:
    """De administratie leesrechten geven op de map met declaraties (alle bijlagen erin erven die rechten), zodat de links in de
    e-mail en in SharePoint direct openen. Alleen deze map; de rest van de Justdata-site blijft voor haar afgeschermd.
    Geeft een foutmelding terug (of '')."""
    adressen = [a for a in (adressen if adressen is not None else instellingen()['administratie']) if ADRES.match(str(a))]
    if not adressen:
        return ''
    try:
        if g is None:
            g, site = _graph()
        from urllib.parse import quote as _q
        try:
            map_ = g.get(f"/sites/{site}/drive/root:/{_q(MAP)}?$select=id,parentReference")
        except ApiFout as e:
            if e.status != 404:
                raise
            ouder, naam = MAP.rsplit('/', 1)
            try:
                p = g.get(f"/sites/{site}/drive/root:/{_q(ouder)}?$select=id")
            except ApiFout:
                p = g.post(f'/sites/{site}/drive/root/children', {'name': ouder, 'folder': {}, '@microsoft.graph.conflictBehavior': 'replace'})
            map_ = g.post(f"/sites/{site}/drive/items/{p['id']}/children", {'name': naam, 'folder': {}, '@microsoft.graph.conflictBehavior': 'replace'})
        drive = (map_.get('parentReference') or {}).get('driveId') or g.get(f'/sites/{site}/drive?$select=id')['id']
        g.post(f"/drives/{drive}/items/{map_['id']}/invite", {'recipients': [{'email': a} for a in adressen], 'roles': ['read'],
                                                                 'requireSignIn': True, 'sendInvitation': False})
        log.info('Declaraties: leesrechten op de map voor %d adres(sen)', len(adressen))
        _DEEL['fout'] = ''
        return ''
    except Exception as e:  # noqa: BLE001 - delen mag een declaratie nooit tegenhouden
        log.info('Declaraties delen met de administratie: %s', e)
        _DEEL['fout'] = str(e)[:200]
        return str(e)[:200]


def onbekende_adressen(adressen: list[str]) -> list[str]:
    """Adressen die geen gebruiker en geen groep zijn in Microsoft 365 van Justdata (typfout): daar komt geen mail aan en delen kan niet.
    Niet te controleren (bijv. geen verbinding) telt niet als onbekend."""
    g, _ = _graph()
    uit = []
    for a in adressen:
        filter_ = quote("proxyAddresses/any(p:p eq 'smtp:" + a.replace("'", "''") + "')")
        try:
            try:
                g.get(f'/users/{quote(a)}?$select=id')
                continue
            except ApiFout as e:
                if e.status != 404:
                    raise
            if not any((g.get(f'/{soort}?$select=id&$filter={filter_}') or {}).get('value') for soort in ('users', 'groups')):
                uit.append(a)
        except ApiFout as e:
            log.info('Adres van de administratie controleren: %s', str(e)[:160])
    return uit


def _veilige_naam(n: str) -> str:
    n = re.sub(r'[\\/:*?"<>|#%\x00-\x1f]+', '_', str(n or 'bijlage')).strip(' .') or 'bijlage'
    return n[:120]


# ---------------------------------------------------------------- e-mail met knoppen
def _links(d: dict) -> tuple[str, str]:
    from . import h_todo as T
    g = T._geheim(True)
    exp = int(time.time()) + GELDIG_DAGEN * 86400
    t, v = d['text'][:120], d.get('byName', '')[:120]
    s = T._teken(g, f"d|{d['id']}|{exp}|{t}|{v}")
    basis = T.SERVER + 'declaratie.php?' + urlencode({'i': d['id'], 'e': exp, 't': t, 'v': v, 's': s})
    return basis + '&a=klaar', basis + '&a=afwijzen'


def _bedrag(d: dict) -> str:
    return f"EUR {float(d['amount']):.2f}".replace('.', ',') if d.get('amount') not in (None, '') else ''


def _mail_administratie(d: dict, bijlagen: list[dict]) -> str:
    from .h_mail import KLEUR, opmaak, verstuur
    aan = instellingen()['administratie']
    if not aan:
        return 'Er is nog geen administratie ingesteld (Instellingen > Declaraties); de declaratie staat wel in de app.'
    klaar, af = _links(d)
    html = opmaak(f"Declaratie van {d.get('byName') or d['by']}", 'Er is een declaratie ingediend in Justdata beheer.',
                  [('Van', d.get('byName') or d['by']), ('Datum', d.get('date') or ''), ('Bedrag', _bedrag(d)),
                   ('Bijlagen', ', '.join(f['name'] for f in d.get('files') or []) or 'geen')],
                  tekst=d['text'], link=('Declaratie afgehandeld', klaar))
    import html as _h
    extra = (f'<p style="margin:10px 0 0"><a href="{_h.escape(af)}" style="background:#ffffff;color:#b42318;text-decoration:none;padding:9px 16px;'
             f'border-radius:6px;font-weight:bold;font-size:14px;display:inline-block;border:1px solid #b42318">Afwijzen (met reden)</a></p>')
    links = ''.join(f'<li><a href="{_h.escape(f["url"])}" style="color:{KLEUR}">{_h.escape(f["name"])}</a></li>' for f in d.get('files') or [] if f.get('url'))
    if links:
        extra += f'<p style="margin:14px 0 4px;font-size:13px;color:#6b7785">Bijlagen ook in SharePoint:</p><ul style="margin:0;font-size:13px">{links}</ul>'
    html = html.replace('</td></tr><tr><td style="padding:14px 24px;background:#f7f9fb', extra + '</td></tr><tr><td style="padding:14px 24px;background:#f7f9fb', 1)
    try:
        verstuur(d['by'], aan, f"Declaratie: {d['text'][:80]}", html, bijlagen=bijlagen)
    except ApiFout as e:
        return f'De e-mail aan de administratie is niet verstuurd: {str(e)[:200]}'
    return ''


def _mail_afgewezen(d: dict) -> str:
    from .h_mail import opmaak, verstuur
    adm = instellingen()['administratie']
    van = (d.get('doneByMail') or (adm[0] if adm else '')).lower()
    if not van:
        return 'geen afzender'
    html = opmaak('Je declaratie is afgewezen', f"{d.get('doneBy') or 'De administratie'} heeft je declaratie afgewezen.",
                  [('Declaratie', d['text'][:200]), ('Datum', d.get('date') or ''), ('Bedrag', _bedrag(d))],
                  tekst=f"Reden: {d.get('reason') or '-'}")
    try:
        verstuur(van, [d['by']], f"Declaratie afgewezen: {d['text'][:70]}", html)
    except ApiFout as e:
        log.info('Mail afgewezen declaratie: %s', e)
        return str(e)[:200]
    return ''


# ---------------------------------------------------------------- API
def _vorm(d: dict, ik: str) -> dict:
    a = d.get('autotask') or {}
    return {**{k: d.get(k) for k in ('id', 'by', 'byName', 'at', 'date', 'text', 'amount', 'status', 'doneBy', 'doneAt', 'reason', 'note', 'via', 'mailError', 'ticket', 'charged',
                                     'category', 'payment', 'miles', 'origin', 'destination', 'location')},
            'autotask': {k: a.get(k) for k in ('reportId', 'itemId', 'submitted', 'submitError', 'statusLabel', 'attachments', 'skipped', 'error', 'errorAt', 'at')}
            | {'busy': bool(a.get('claim') and time.time() - float(a.get('claimAt') or 0) < 600)} if a else None,
            'files': [{'name': f.get('name'), 'size': f.get('size'), 'idx': i} for i, f in enumerate(d.get('files') or [])], 'mine': d.get('by') == ik}


@api('dc.nieuw')
def dc_nieuw(c: Ctx, b: dict) -> dict:
    """{text, amount?, date?, files: [{name, type, data (base64)}]}: declaratie indienen."""
    _zet_auth(c)
    ik = mijn_adres(c.staat)
    tekst = str(b.get('text') or '').strip()
    if len(tekst) < 3:
        raise ApiFout('Schrijf kort wat je declareert (bijv. parkeren bij klant X, kabel gekocht voor klant Y).')
    try:
        bedrag = round(float(str(b.get('amount') or '').replace(',', '.')), 2)
    except ValueError:
        raise ApiFout('Vul het bedrag in (bijv. 7,50); dat is nodig voor de onkosten in Autotask.') from None
    if bedrag <= 0:
        raise ApiFout('Vul het bedrag in (bijv. 7,50); dat is nodig voor de onkosten in Autotask.')
    datum = str(b.get('date') or '')[:10] or datetime.now().strftime('%Y-%m-%d')
    bestanden = [f for f in (b.get('files') or []) if isinstance(f, dict) and f.get('data')][:10]
    did = secrets.token_hex(6)
    d = {'id': did, 'by': ik, 'byName': mijn_naam(c.staat), 'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'ts': time.time(), 'date': datum,
         'text': tekst[:4000], 'amount': bedrag, 'status': 'open', 'files': []}
    for k in ('category', 'payment', 'origin', 'destination', 'location'):   # soort kosten, betaalwijze, kilometers (voor Autotask)
        if str(b.get(k) or '').strip():
            d[k] = str(b[k]).strip()[:128]
    if str(b.get('miles') or '').strip():
        try:
            d['miles'] = round(float(str(b['miles']).replace(',', '.')), 1)
        except ValueError:
            raise ApiFout('Het aantal kilometers is geen getal.') from None
    tk = b.get('ticket') if isinstance(b.get('ticket'), dict) else None
    if tk and tk.get('id'):   # optioneel: voor welk ticket (doorbelasten kan later, bij afhandeling)
        d['ticket'] = {'id': int(tk['id']), 'number': str(tk.get('number') or '')[:30], 'title': str(tk.get('title') or '')[:200], 'company': str(tk.get('company') or '')[:200]}
    bijlagen, in_mail = [], 0
    if bestanden:
        g, site = _graph()
        for f in bestanden:
            data = base64.b64decode(str(f['data']).split(',')[-1])
            if len(data) > MAX_BESTAND:
                raise ApiFout(f"{f.get('name')}: te groot (max. 25 MB).")
            naam = _veilige_naam(f.get('name'))
            item = _upload(g, site, f"{MAP}/{datum[:4]}/{did}/{naam}", data)
            d['files'].append({'name': naam, 'size': len(data), 'item': item.get('id'), 'drive': (item.get('parentReference') or {}).get('driveId'),
                               'url': item.get('webUrl') or ''})
            if in_mail + len(data) <= MAX_IN_MAIL:
                in_mail += len(data)
                bijlagen.append({'name': naam, 'type': f.get('type') or 'application/octet-stream', 'data': base64.b64encode(data).decode()})
    _toevoegen(d)
    if d['files']:
        deel_met_administratie(g, site)   # zodat de administratie de bijlagen (ook via de links) kan openen
    fout = _mail_administratie(d, bijlagen)
    if fout:
        try:
            _wijzig(did, lambda x: x.update(mailError=fout))
        except ApiFout as e:   # de declaratie staat er al: geen fout, anders dient iemand hem nog een keer in
            log.info('Declaratie %s: mailfout onthouden: %s', did, str(e)[:160])
    _autotask_achter(did, ik)
    c.L(f"Declaratie ingediend: {tekst[:80]}{(' (' + _bedrag(d) + ')') if bedrag is not None else ''}, {len(d['files'])} bijlage(n).")
    return {'declaration': _vorm(d, ik), 'mailError': fout}


def _autotask_achter(did: str, wie: str) -> None:
    """Direct na indienen op de achtergrond naar Autotask (het scherm wacht er niet op; status zichtbaar in de lijst)."""
    from . import h_autotask as A
    from .clients import achtergrond_fn
    from .h_onkosten import naar_autotask
    if A._sleutel() is None:
        return

    def doe():
        try:
            naar_autotask(did, wie=wie)
        except Exception as e:  # noqa: BLE001 - de fout staat bij de declaratie
            log.info('Declaratie %s naar Autotask: %s', did, e)
    threading.Thread(target=achtergrond_fn(doe), daemon=True, name='declaratie-autotask').start()


@api('dc.opties')
def dc_opties(c: Ctx, b: dict) -> dict:
    """Soorten kosten en betaalwijzen uit Autotask (voor het declaratievenster). Zonder Autotask: leeg (indienen werkt dan gewoon)."""
    from . import h_autotask as A
    from .h_onkosten import opties, voorstel_categorie
    _zet_auth(c)
    if A._sleutel() is None:
        return {'categories': [], 'payments': {}, 'autotask': False}
    try:
        o = opties(A._at())
    except ApiFout as e:
        return {'categories': [], 'payments': {}, 'autotask': False, 'error': str(e)[:200]}
    return {**o, 'autotask': True, 'suggest': voorstel_categorie(str(b.get('text') or ''), o['categories']) if b.get('text') else None}


@api('dc.autotask')
def dc_autotask(c: Ctx, b: dict) -> dict:
    """{id, amount?, category?, payment?, miles?, origin?, destination?, location?}: declaratie (opnieuw) naar Autotask, met
    aanvullingen. De indiener zelf, de administratie of de directie."""
    from .h_onkosten import naar_autotask
    _zet_auth(c)
    ik = mijn_adres(c.staat)
    did = str(b.get('id'))
    d = next((x for x in _lees(True) if x.get('id') == did), None)
    if not d:
        raise ApiFout('Declaratie niet gevonden.')
    if d.get('by') != ik and not (is_administratie(c.staat) or is_directie(c.staat)):
        raise ApiFout('Alleen de indiener of de administratie kan dit doen.')
    if (d.get('autotask') or {}).get('error'):   # vorige fout wissen: dit is een nieuwe poging
        _wijzig(did, lambda x: x.__setitem__('autotask', {**(x.get('autotask') or {}), 'error': None}))
    d = naar_autotask(did, {k: b.get(k) for k in ('amount', 'category', 'payment', 'miles', 'origin', 'destination', 'location')}, ik)
    a = d.get('autotask') or {}
    c.L(f"Declaratie in Autotask: onkostenrapport {a.get('reportId')}" + (' ingediend' if a.get('submitted') else f" (nog niet ingediend: {a.get('submitError')})") + '.')
    return {'declaration': _vorm(d, ik)}


@api('dc.product')
def dc_product(c: Ctx, b: dict) -> dict:
    """{id, ticketId, ticketNumber?, productId? | name, qty, cost, price}: gekochte spullen van een declaratie als kosten op het ticket van
    de klant (factureerbaar). Bestaand product of losse kosten; nooit van de voorraad. Mag de indiener zelf, of de administratie/directie."""
    from . import h_autotask as A
    from .h_voorraad import producten, ticket_kosten, ticket_product
    _zet_auth(c)
    ik = mijn_adres(c.staat)
    did = str(b['id'])
    d = next((x for x in _lees(True) if x.get('id') == did), None)
    if not d:
        raise ApiFout('Declaratie niet gevonden.')
    if d.get('by') != ik and not (is_administratie(c.staat) or is_directie(c.staat)):
        raise ApiFout('Alleen de indiener of de administratie kan deze declaratie doorbelasten.')
    if d.get('charged'):
        raise ApiFout(f"Deze declaratie staat al op ticket {d['charged'].get('number') or d['charged'].get('ticketId')}.")
    if d.get('status') == 'afgewezen':
        raise ApiFout('Een afgewezen declaratie kan niet worden doorbelast.')
    tid = int(b['ticketId'])
    try:
        aantal = max(1.0, float(str(b.get('qty') or 1).replace(',', '.')))
        kost = round(float(str(b.get('cost') or 0).replace(',', '.')), 2)
        prijs = round(float(str(b.get('price') or 0).replace(',', '.')), 2)
    except ValueError:
        raise ApiFout('Aantal, inkoop- en verkoopprijs moeten getallen zijn.') from None
    if prijs <= 0:
        raise ApiFout('Vul de verkoopprijs in (wat de klant betaalt, per stuk).')
    at = A._at()
    t = at.req('GET', f'Tickets/{tid}').get('item') or {}   # vooraf: na het boeken mag hier niets meer op stuklopen
    if not t:
        raise ApiFout('Ticket niet gevonden in Autotask.')
    nummer = t.get('ticketNumber') or str(b.get('ticketNumber') or tid)
    if b.get('productId'):
        p = next((x for x in producten(at) if x['id'] == int(b['productId'])), None)
        if not p:
            raise ApiFout('Product niet gevonden (ververs de lijst).')
        r = ticket_product(at, tid, {**p, 'cost': kost}, aantal, prijs, voorraad=False)
        naam = f"{p.get('brand') or ''} {p.get('name') or ''}".strip()
    else:
        naam = str(b.get('name') or '').strip() or d.get('text', '')[:100]
        r = ticket_kosten(at, tid, naam, aantal, prijs, kost)
    try:
        from .h_inlog import _post
        _post(at, {'id': tid}, f'Gekocht door {d.get("byName") or "medewerker"}: {naam}'[:250],
              f"{aantal:g}x {naam} gekocht door {d.get('byName') or 'een medewerker'} op {d.get('date')} (declaratie: {d.get('text', '')[:300]}).\n"
              f"Inkoop € {kost:.2f} per stuk, aan de klant € {prijs:.2f} per stuk. De bon staat bij de declaratie.")
    except ApiFout as e:
        log.info('Notitie bij doorbelaste declaratie: %s', e)
    gezet = {'ticketId': tid, 'number': nummer, 'name': naam[:100], 'qty': aantal, 'price': prijs, 'cost': kost, 'amount': r['amount'], 'chargeId': r.get('id'),
             'by': mijn_naam(c.staat), 'at': datetime.now().strftime('%d-%m-%Y %H:%M')}
    try:
        _wijzig(did, lambda x: x.update(charged=gezet))
    except ApiFout as e:   # de kosten staan al op het ticket: geen fout, anders betaalt de klant ze dubbel
        log.info('Declaratie %s doorbelast, onthouden lukte niet: %s', did, str(e)[:160])
        c.L(f'FOUT: de kosten staan op ticket {nummer}, maar de app kon dat niet bij de declaratie onthouden. Belast hem niet nog een keer door.')
    c.L(f"Declaratie als kosten op ticket {nummer}: {aantal:g}x {naam} (€ {r['amount']:.2f} aan de klant).")
    return {'charged': gezet}


@api('dc.product.weg')
def dc_product_weg(c: Ctx, b: dict) -> dict:
    """{id}: doorbelasting terugdraaien zolang Autotask de kosten nog niet heeft gefactureerd."""
    from . import h_autotask as A
    _zet_auth(c)
    ik = mijn_adres(c.staat)
    did = str(b['id'])
    d = next((x for x in _lees(True) if x.get('id') == did), None)
    if not d or not d.get('charged'):
        raise ApiFout('Deze declaratie staat niet op een ticket.')
    if d.get('by') != ik and not (is_administratie(c.staat) or is_directie(c.staat)):
        raise ApiFout('Alleen de indiener of de administratie kan dit terugdraaien.')
    cid = d['charged'].get('chargeId')
    if cid:
        at = A._at()
        ch = at.query('TicketCharges', [{'op': 'eq', 'field': 'id', 'value': int(cid)}], ['id', 'isBilled'], 1)
        if ch and ch[0].get('isBilled'):
            raise ApiFout('Deze kosten zijn al gefactureerd; terugdraaien kan alleen in Autotask (creditfactuur).')
        if ch:
            try:
                at.req('DELETE', f"Tickets/{int(d['charged']['ticketId'])}/Charges/{int(cid)}")
            except ApiFout as e:
                if e.status not in (404, 405):
                    raise
                at.req('DELETE', f'TicketCharges/{int(cid)}')
    _wijzig(did, lambda x: x.pop('charged', None))
    c.L(f"Doorbelasting van declaratie teruggedraaid (ticket {d['charged'].get('number')}).")
    return {}


@api('dc.lijst')
def dc_lijst(c: Ctx, b: dict) -> dict:
    """Eigen declaraties; de administratie en directie zien alles (met filter status)."""
    _zet_auth(c)
    start_sync(c.staat)
    ik = mijn_adres(c.staat)
    alles = is_administratie(c.staat) or is_directie(c.staat)
    lijst = [x for x in _lees(bool(b.get('fresh'))) if alles or x.get('by') == ik]
    lijst.sort(key=lambda x: x.get('ts', 0), reverse=True)
    return {'declarations': [_vorm(x, ik) for x in lijst], 'all': alles, 'admin': is_administratie(c.staat),
            'configured': bool(instellingen()['administratie']), 'open': sum(1 for x in lijst if x.get('status') == 'open')}


def _afronden(c: Ctx, did: str, status: str, reden: str = '', notitie: str = '') -> dict:
    wie, mail = mijn_naam(c.staat), mijn_adres(c.staat)

    def zet(d):
        if d.get('status') != 'open':
            raise ApiFout('Deze declaratie is al ' + ('afgehandeld.' if d.get('status') == 'afgehandeld' else 'afgewezen.'))
        d.update(status=status, doneBy=wie, doneByMail=mail, doneAt=datetime.now().strftime('%d-%m-%Y %H:%M'), reason=reden or None, note=notitie or None, via='app')
    d = _wijzig(did, zet)
    if not d:
        raise ApiFout('Declaratie niet gevonden.')
    from . import h_todo as T
    T._post({'actie': 'dgesloten', 'dids': [did]})   # de knoppen in de e-mail tonen dan 'al afgehandeld'
    fout = _mail_afgewezen(d) if status == 'afgewezen' else ''
    return {'declaration': _vorm(d, mijn_adres(c.staat)), 'mailError': fout}


@api('dc.afhandelen')
def dc_afhandelen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _mag_afhandelen(c)
    r = _afronden(c, str(b['id']), 'afgehandeld', notitie=str(b.get('note') or '').strip()[:500])
    c.L('Declaratie afgehandeld.')
    return r


@api('dc.afwijzen')
def dc_afwijzen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _mag_afhandelen(c)
    reden = str(b.get('reason') or '').strip()
    if len(reden) < 3:
        raise ApiFout('Geef een reden op; de medewerker krijgt die in een e-mail.')
    r = _afronden(c, str(b['id']), 'afgewezen', reden=reden[:1000])
    c.L('Declaratie afgewezen; ' + (f"de e-mail met de reden is niet verstuurd ({r['mailError']})." if r['mailError'] else 'de medewerker krijgt een e-mail met de reden.'))
    return r


@api('dc.bijlage')
def dc_bijlage(c: Ctx, b: dict) -> dict:
    """{id, idx}: bijlage downloaden naar Downloads/Declaraties en openen (alleen eigen declaraties of administratie/directie)."""
    _zet_auth(c)
    d = next((x for x in _lees() if x.get('id') == str(b.get('id'))), None)
    if not d:
        raise ApiFout('Declaratie niet gevonden.')
    if d.get('by') != mijn_adres(c.staat) and not (is_administratie(c.staat) or is_directie(c.staat)):
        raise ApiFout('Dit is niet jouw declaratie.')
    bestanden, i = d.get('files') or [], int(b.get('idx') or 0)
    f = bestanden[i] if 0 <= i < len(bestanden) else {}
    if not f.get('drive') or not f.get('item'):
        raise ApiFout('Deze bijlage is niet (meer) te vinden. Kijk in SharePoint bij Justdata beheer > Declaraties.')
    from .clients import GB
    g, _site = _graph()
    r = _graph_vraag(g.s, 'get', f"{GB}/drives/{f['drive']}/items/{f['item']}/content", headers={'Authorization': 'Bearer ' + g._token()}, timeout=120)
    if r.status_code >= 400:
        raise ApiFout(f'Bijlage ophalen mislukt ({r.status_code}).', r.status_code)
    map_ = Path.home() / 'Downloads' / 'Declaraties'
    map_.mkdir(parents=True, exist_ok=True)
    pad = map_ / f"{d.get('date', '')}-{d['id']}-{_veilige_naam(f['name'])}"
    try:
        pad.write_bytes(r.content)
    except PermissionError:   # staat nog open van de vorige keer
        if not pad.exists():
            raise ApiFout(f'De app mag niet schrijven in {map_}.') from None
    from .h_rapport import _openen
    _openen(pad)
    return {'path': str(pad)}


@api('dc.instellingen')
def dc_instellingen(c: Ctx, b: dict) -> dict:
    """Lezen of (directie) instellen: e-mailadres(sen) van de administratie die declaraties afhandelt."""
    _zet_auth(c)
    if b.get('set') is not None:
        if not is_directie(c.staat):
            raise ApiFout('Dit stelt de directie in.')
        adressen = [a.strip().lower() for a in re.split(r'[,;\s]+', str(b['set'] or '')) if a.strip()]
        fout = [a for a in adressen if not ADRES.match(a)]
        if fout:
            raise ApiFout(f"Ongeldig e-mailadres: {', '.join(fout)}")
        vreemd = onbekende_adressen(adressen) if adressen else []
        if vreemd:
            raise ApiFout(f"Niet opgeslagen: {', '.join(vreemd)} bestaat niet in Microsoft 365 van Justdata. Controleer het adres.")
        fout = deel_met_administratie(adressen=adressen)
        GEDEELD.schrijf_raw('declaratie-instellingen', json.dumps({'administratie': adressen, **({'deelFout': fout} if fout else {})}))
        if fout:
            c.L(f'Let op: leesrechten op de map met bijlagen niet gezet ({fout}).')
        c.L('Administratie voor declaraties ingesteld.')
    return instellingen()


# ---------------------------------------------------------------- afhandelingen via de e-mailknoppen ophalen
def sync(staat) -> int:
    from . import h_todo as T
    if time.time() - _SYNC['t'] < 55:
        return 0
    _SYNC['t'] = time.time()
    r = T._post({'actie': 'dklaar'})
    items = (r or {}).get('dklaar') or {}
    if not r.get('ok') or not items:
        return 0
    adm = instellingen()['administratie']
    klaar = []
    for did, v in items.items():
        st = 'afgewezen' if v.get('status') == 'afgewezen' else 'afgehandeld'

        def zet(d, v=v, st=st):
            if d.get('status') != 'open':
                return False
            d.update(status=st, doneBy='Administratie', doneByMail=(adm[0] if adm else ''), doneAt=datetime.fromtimestamp(int(v.get('at') or time.time())).strftime('%d-%m-%Y %H:%M'),
                     reason=(v.get('tekst') or None) if st == 'afgewezen' else None, note=(v.get('tekst') or None) if st == 'afgehandeld' else None, via='e-mail')
        try:
            d = _wijzig(str(did), zet)
            if d and st == 'afgewezen':
                _mail_afgewezen(d)
            klaar.append(str(did))
        except ApiFout as e:
            log.info('Declaratie %s bijwerken: %s', did, e)
    if klaar:
        T._post({'actie': 'dbevestigd', 'dids': klaar})
        log.info('Declaraties via e-mail afgehandeld: %d', len(klaar))
    return len(klaar)


def start_sync(staat) -> None:
    """Achtergrondlus (elke minuut) zolang de app open is met een Justdata-login."""
    with _lock:
        if _SYNC['loop'] or not is_justdata(staat):
            return
        _SYNC['loop'] = True

    def lus():
        try:   # één keer per sessie: leesrechten op de map (ook voor bijlagen van vóór deze versie)
            if is_justdata(staat):
                deel_met_administratie()
        except Exception as e:  # noqa: BLE001
            log.info('Declaraties delen: %s', e)
        while True:
            try:
                if is_justdata(staat):
                    sync(staat)
            except Exception as e:  # noqa: BLE001
                log.info('Declaraties synchroniseren: %s', e)
            try:   # nieuwe declaraties naar Autotask en status terughalen (los van de e-mailknoppen: een fout raakt het afhandelen niet)
                if is_justdata(staat):
                    from .h_onkosten import achtergrond
                    achtergrond(staat)
            except Exception as e:  # noqa: BLE001
                log.info('Declaraties naar Autotask: %s', e)
            try:   # v2.143: antwoorden van klanten op een projectplanning (akkoordknop)
                if is_justdata(staat):
                    from .h_projectplanning import sync_klaar
                    sync_klaar()
            except Exception as e:  # noqa: BLE001
                log.info('Planning-antwoorden: %s', e)
            time.sleep(60)
    threading.Thread(target=lus, daemon=True, name='declaraties').start()
