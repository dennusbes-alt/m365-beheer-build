"""Licentieaanvragen (Pax8-abonnementen, geen voorraad): een medewerker vraagt vanuit een ticket +N of -N licenties aan
(bijv. nieuwe gebruiker, of uit dienst). Alleen de directie (rechten.DIRECTIE) bestelt in Pax8, pakt een aanvraag op en rondt hem af.

- Aanvragen (`lic.aanvragen`): komt op de lijst (gedeeld 'licentie-aanvragen'); bij +N gaat het ticket op 'Wachten op collega'
  (h_wachten) met een notitie. De directie krijgt een melding (h_meldingen).
- Oppakken (`lic.oppakken`): notitie op het ticket "opgepakt door ..."; de aanvrager krijgt een melding.
- Afronden (`lic.afronden`): kies het contract (standaard het standaard-servicedeskcontract van de klant) en de dienst (Service) of
  het pakket (Service Bundle), eventueel een nieuwe dienst met alleen naam en prijs. Het aantal gaat via ContractServiceAdjustments /
  ContractServiceBundleAdjustments (+N of -N vanaf vandaag). Notitie op het ticket, ticket hervat, de aanvrager krijgt een melding.
NIET getest met een echte Autotask: de veldnamen
van de bundel-aanpassing. Een nieuwe ContractService begint met 0 eenheden (gezien in Autotask, v2.50).
"""
from __future__ import annotations

import json
import re
import logging
import threading
import time
import uuid
from datetime import datetime, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_directie

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
MELDING = 'Licenties en telefonie bestellen en afronden doet de directie.'


def is_tel(o: dict) -> bool:
    return (o or {}).get('soort') == 'telefonie'


def bron(o: dict) -> str:
    return 'IPOne' if is_tel(o) else 'Pax8'


def naam_soort(o: dict) -> str:
    return 'Telefonie' if is_tel(o) else 'Licentie'


# ---------------------------------------------------------------- vaste opmaak van een bestelling/opzegging (v2.110.4)
# Eis gebruiker: wat er besteld of opgezegd is, staat altijd duidelijk en overzichtelijk op het ticket (notitie) en in de tijdregistratie,
# en bij Ready to Invoice zie je per ticket precies wat er is gewijzigd. Bij jaarlicenties staat erbij tot wanneer ze lopen.
TERM_UITLEG = {'month': ('maand-maand', 'maandelijks opzegbaar'), 'year': ('maand-jaar', 'jaarcontract, per maand gefactureerd'),
               'yearUpfront': ('jaar-jaar', 'jaarcontract, per jaar vooraf gefactureerd')}


def _dmj(d) -> str:
    d = str(d or '')[:10]
    return '-'.join(reversed(d.split('-'))) if len(d) == 10 and d[4] == '-' else d


def termijn_van(term: str, eind: str = '') -> str:
    """'year'/'yearUpfront'/'month', of '' als onbekend. Onbekend met een einddatum ruim na deze maand = vermoedelijk een jaarcontract."""
    if term in TERM_UITLEG:
        return term
    try:
        if eind and (datetime.fromisoformat(str(eind)[:10]) - datetime.now()).days > 45:
            return 'year?'
        if eind:
            return 'month?'
    except ValueError:
        pass
    return ''


def opzegbaar(term: str, eind: str = '') -> str:
    """Tot wanneer loopt het en per wanneer kan het eraf, in gewone taal (ook om aan de klant door te geven)."""
    t = termijn_van(term, eind)
    tot = _dmj(eind)
    if t in ('year', 'yearUpfront'):
        return (f"Opzegbaar per jaar: loopt tot {tot}. Eerder eraf kan niet; de klant betaalt tot die datum." if tot
                else 'Opzegbaar per jaar (jaarcontract): eraf kan pas aan het einde van het contractjaar.')
    if t == 'year?':
        return f"Loopt tot {tot} (vermoedelijk een jaarcontract): eerder eraf kan dan niet; de klant betaalt tot die datum."
    if t in ('month', 'month?'):
        return f"Opzegbaar per maand{f': de lopende maand loopt tot {tot}' if tot else ''}."
    return 'Looptijd onbekend: de directie ziet in Pax8 of het per maand of per jaar opzegbaar is.' if not tot else f"Loopt tot {tot}."


def wijziging_tekst(o: dict, fase: str, wie: str = '', extra: list | None = None) -> tuple[str, str]:
    """(titel, tekst) van de notitie bij een bestelling of opzegging. fase: aangevraagd | opgepakt | verwerkt."""
    qty = int(o.get('qty') or 0)
    up = o.get('upgrade') if isinstance(o.get('upgrade'), dict) else None
    actie = ('Bestellen' if qty > 0 else 'Opzeggen') if fase != 'verwerkt' else ('Besteld' if qty > 0 else 'Opgezegd')
    if up:   # v2.161.8: onderdeel van een upgrade (twee aanvragen: oude eraf, nieuwe erbij)
        actie = 'Upgrade' if fase != 'verwerkt' else 'Geupgraded'
    soort = 'Telefonie (IPOne)' if is_tel(o) else 'Licentie (Pax8)'
    sub = o.get('subscription') or {}
    term = str(o.get('term') or sub.get('term') or '')
    eind = str(sub.get('end') or o.get('end') or '')
    vorm = TERM_UITLEG.get(term)
    regels = [f"{soort.upper()} - {actie.upper()} ({qty:+d})",
              f"Product: {o.get('product') or ''}"]
    if up:
        regels.append(f"Upgrade: {up.get('qty') or abs(qty)}x van {up.get('from') or ''} naar {up.get('to') or ''}. In Pax8 het lopende abonnement omzetten "
                      "(upgrade), niet los opzeggen en opnieuw bestellen. Er is een aparte aanvraag voor de oude (eraf) en de nieuwe licentie (erbij), "
                      "zodat het contract voor allebei klopt.")
    if vorm:
        regels.append(f"Vorm: {vorm[0]} ({vorm[1]})")
    elif o.get('termLabel'):
        regels.append(f"Vorm: {o['termLabel']}")
    if qty < 0 and not is_tel(o) and up:
        regels.append('Looptijd: bij een upgrade loopt het abonnement door in de nieuwe licentie; Microsoft staat upgraden binnen de looptijd toe.')
    elif qty < 0 and not is_tel(o):
        regels.append(f"Looptijd: {opzegbaar(term, eind)}")
        if sub.get('qty') is not None and fase != 'verwerkt':
            regels.append(f"Nu bij de klant: {sub.get('qty')} stuks" + (f" ({sub.get('used')} in gebruik, {sub.get('free')} vrij)" if sub.get('used') is not None else '')
                          + f"; daarna {max(0, int(sub.get('qty') or 0) + qty)}")
    if qty > 0 and sub.get('qty') is not None:   # v2.135: erbij op een abonnement dat al loopt
        if fase != 'verwerkt':
            regels.append(f"Ophogen van het lopende abonnement: van {sub['qty']} naar {int(sub['qty'] or 0) + qty} stuks (geen nieuw abonnement bestellen)")
        if term in ('year', 'yearUpfront'):
            regels.append('Looptijd: loopt mee met het jaarcontract' + (f" tot {_dmj(eind)}" if eind else '') + '; eerder opzeggen kan niet. Laat de klant dit weten.')
        elif term == 'month':
            regels.append('Looptijd: maandelijks opzegbaar.')
    elif qty > 0 and term in ('year', 'yearUpfront'):
        regels.append('Looptijd: jaarcontract: vast voor 12 maanden vanaf de bestelling (eerder opzeggen kan niet). Laat de klant dit weten.')
    elif qty > 0 and term == 'month':
        regels.append('Looptijd: maandelijks opzegbaar.')
    if o.get('forWho'):
        regels.append(f"Voor: {o['forWho']}")
    if o.get('company'):
        regels.append(f"Klant: {o['company']}")
    if fase == 'aangevraagd' and up:
        regels.append(f"Status: aangevraagd door {o.get('by') or wie}; de directie voert de upgrade uit in {bron(o)} en past het contract aan.")
    elif fase == 'aangevraagd':
        regels.append(f"Status: aangevraagd door {o.get('by') or wie}; de directie {'bestelt' if qty > 0 else 'zegt op'} in {bron(o)} en past het contract aan.")
    elif fase == 'opgepakt':
        regels.append(f"Status: opgepakt door {wie}; wordt {'besteld' if qty > 0 else 'opgezegd'} in {bron(o)}.")
    else:
        regels.append(f"Status: {'besteld' if qty > 0 else 'opgezegd'} in {bron(o)} en verwerkt door {wie}.")
    regels += [x for x in (extra or []) if x]
    if o.get('note'):
        regels.append(f"Opmerking: {o['note']}")
    titel = (f"Licentie {'upgrade' if fase != 'verwerkt' else 'geupgraded'} ({'oude eraf' if qty < 0 else 'nieuwe erbij'}): {qty:+d} {o.get('product') or ''}" if up
             else f"{'Telefonie' if is_tel(o) else 'Licentie'} {actie.lower()}: {qty:+d} {o.get('product') or ''}")[:250]
    return titel, '\n'.join(regels)


def _stand(vers: bool = False) -> list:
    w = GEDEELD.lees_raw('licentie-aanvragen', 0 if vers else 30)
    try:
        return json.loads(w) if w else []
    except ValueError:
        return []


def _opschonen(lijst: list) -> None:
    # afgeronde aanvragen ruim een jaar bewaren: meldingen, terugzoeken en het overzicht 'Wijzigingen per maand'
    grens = datetime.now().timestamp() - 400 * 86400
    lijst[:] = [x for x in lijst if x.get('status') != 'afgerond' or (x.get('doneTs') or 0) > grens]


def _wijzig(fn):
    """De gedeelde aanvragen vers lezen, met fn(lijst) aanpassen en wegschrijven; een wijziging van een collega op hetzelfde moment blijft staan."""
    from .h_afwijkingen import muteer

    def doe(lijst: list):
        uit = fn(lijst)
        _opschonen(lijst)
        return uit
    with _lock:
        return muteer('licentie-aanvragen', doe, list)


def _mail(c: Ctx) -> str:
    from .h_mail import afzender
    return afzender(c.staat)


def open_aanvragen() -> list:
    return [x for x in _stand() if x.get('status') in ('open', 'opgepakt')]


def alle() -> list:
    return _stand()


def _eis(c: Ctx) -> None:
    if not is_directie(c.staat):
        raise ApiFout(MELDING)


def _iso_nu() -> str:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).strftime('%Y-%m-%dT%H:%M:%SZ')


@api('lic.lijst')
def lic_lijst(c: Ctx, b: dict) -> dict:
    """Iedereen: alle open en opgepakte aanvragen (met wie) en de eigen afgeronde; directie: alles (laatste 30 dagen)."""
    _zet_auth(c)
    ik = _mail(c)
    grens = datetime.now().timestamp() - 30 * 86400
    lijst = [x for x in _stand(bool(b.get('fresh'))) if x.get('status') != 'afgerond' or (x.get('doneTs') or 0) > grens]
    if not is_directie(c.staat):   # iedereen ziet wat open staat en wie het al oppakt; afgeronde alleen de eigen aanvragen
        lijst = [x for x in lijst if x.get('status') != 'afgerond' or x.get('byMail') == ik]
    lijst.sort(key=lambda x: ({'open': 0, 'opgepakt': 1}.get(x.get('status'), 2), x.get('at') or ''))
    from .rechten import is_pax8_inkoop
    return {'requests': lijst, 'canOrder': is_directie(c.staat), 'me': ik, 'pax8Inkoop': is_pax8_inkoop(c.staat)}


@api('lic.aanvragen')
def lic_aanvragen(c: Ctx, b: dict) -> dict:
    """{ticketId?, ticketNumber?, companyId, companyName, product, qty (+N of -N), note, soort?: 'telefonie', iponeKey?, forWho?}."""
    from . import h_autotask as A
    from .h_wachten import wacht
    _zet_auth(c)
    tel = b.get('soort') == 'telefonie'
    if tel:   # IPOne: het product ligt vast in de catalogus (zelfde naam als op de IPOne-factuur)
        from .h_ipone import product as ipone_product
        if not b.get('iponeKey'):
            raise ApiFout('Kies het telefonieproduct (vaste telefonie of mobiel).')
        b = {**b, 'product': ipone_product(str(b['iponeKey']))['name']}
    product = str(b.get('product') or '').strip()
    try:
        qty = int(b.get('qty') or 0)
    except (TypeError, ValueError):
        qty = 0
    if not product:
        raise ApiFout('Vul in welke licentie het is (bijv. Microsoft 365 Business Premium).')
    if qty == 0 or abs(qty) > 500:
        raise ApiFout('Vul het aantal in: bijv. 1 (erbij) of -1 (eraf).')
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies de klant.')
    at = A._at()
    ik = A._ik(at)
    o = {'id': uuid.uuid4().hex[:10], 'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'by': ik['name'], 'byMail': _mail(c), 'byId': ik['id'],
         'companyId': int(b['companyId']), 'company': str(b.get('companyName') or '')[:100], 'product': product[:150], 'qty': qty,
         'note': str(b.get('note') or '').strip()[:500], 'ticketId': int(b['ticketId']) if b.get('ticketId') else None,
         'ticketNumber': str(b.get('ticketNumber') or ''), 'status': 'open'}
    if tel:
        o.update(soort='telefonie', iponeKey=str(b['iponeKey']), forWho=str(b.get('forWho') or '').strip()[:120])
    elif b.get('forWho'):
        o['forWho'] = str(b.get('forWho') or '').strip()[:120]
    if b.get('offerNr'):   # v2.118: uit een offerteaanvraag (akkoord klant): de offerteprijs gaat op het contract (en dus naar Exact)
        o['offerNr'] = str(b['offerNr'])[:20]
        try:
            if b.get('offerPrice') not in (None, ''):
                o['offerPrice'] = round(float(b['offerPrice']), 2)
        except (TypeError, ValueError):
            pass
    if b.get('atClose'):   # opgegeven bij het afronden van het ticket (Ready to Invoice): het ticket wacht niet meer
        o['atClose'] = True
    if b.get('serviceId'):   # gekozen uit de Pax8-licenties: product, termijn en de Autotask-dienst liggen vast
        o.update(serviceId=int(b['serviceId']), productId=str(b.get('productId') or ''), term=str(b.get('term') or ''),
                 termLabel=str(b.get('termLabel') or '')[:80])
    up = b.get('upgrade')
    if isinstance(up, dict) and up.get('from') and up.get('to'):   # v2.161.8: hoort bij een upgrade (oude eraf + nieuwe erbij)
        o['upgrade'] = {'from': str(up['from'])[:150], 'to': str(up['to'])[:150], 'qty': abs(int(up.get('qty') or qty or 0))}
    ab = b.get('subscription')
    if isinstance(ab, dict):   # ophogen of minderen: precies dit lopende abonnement (voor wie het in Pax8 doet)
        o['subscription'] = {k_: ab.get(k_) for k_ in ('key', 'source', 'qty', 'used', 'free', 'end')}
        if not o.get('productId') and ab.get('productId'):
            o.update(productId=str(ab['productId']), term=str(ab.get('term') or ''), termLabel=str(ab.get('termLabel') or '')[:80])
        if ab.get('term') and not o.get('term'):
            o['term'] = str(ab.get('term'))
        if qty < 0 and not o.get('upgrade'):
            o['until'] = opzegbaar(str(ab.get('term') or o.get('term') or ''), str(ab.get('end') or ''))   # ook voor het overzicht en Ready to Invoice
    nu_ = b.get('newUser')
    if isinstance(nu_, dict) and (nu_.get('given') or nu_.get('sur')):   # nieuwe medewerker: na het bestellen verder met aanmaken
        o['newUser'] = {k: str(nu_.get(k) or '')[:100] for k in ('given', 'sur', 'title', 'mobile', 'dept', 'phone')} | {'server': bool(nu_.get('server')), 'm365': bool(nu_.get('m365', True))}
    _wijzig(lambda lijst: lijst.append(o))
    titel, tekst = wijziging_tekst(o, 'aangevraagd', ik['name'])
    wacht_fout = ''
    if o['ticketId'] and not o.get('atClose'):
        inst = A._instellingen()
        try:
            if qty > 0 or b.get('wait'):   # nieuwe licentie (of opzeggen bij uit dienst): het ticket wacht tot de directie het in Pax8 heeft gedaan
                wacht(at, o['ticketId'], 'collega', tekst, ik, inst)
            else:
                A._notitie(at, o['ticketId'], titel, tekst, inst)
        except ApiFout as e:
            wacht_fout = str(e)
    # deze regel komt ook in de omschrijving van de tijdregel (ticketregistratie)
    c.L(f"{naam_soort(o)} {'bestellen' if qty > 0 else 'opzeggen'} aangevraagd: {qty:+d} {product}" + (f" ({o['termLabel']})" if o.get('termLabel') and '(' not in product else '')
        + (f" voor {o['forWho']}" if o.get('forWho') else '') + f" bij {str(o['company']).rstrip('.')}" + (f". {o['until']}" if o.get('until') else '.'))
    return {'request': o, 'waitError': wacht_fout}


_STOP = {'microsoft', 'new', 'commerce', 'experience', 'nce', 'the', 'voor', 'for', 'per', 'annual', 'monthly', 'maand', 'jaar', 'subscription', 'abonnement', 'license', 'licentie',
         'corporate', 'csp', 'legacy', 'commercial'}


def _kern(naam: str) -> frozenset:
    """Betekenisvolle woorden van een licentienaam, zodat Pax8- en Microsoft-namen te vergelijken zijn ('Plan 1' = 'P1', zonder [..])."""
    t = re.sub(r'\[[^\]]*\]', ' ', str(naam or '').lower()).replace('(', ' ').replace(')', ' ')
    t = re.sub(r'\bplan\s*(\d)', r'p\1', t)
    t = re.sub(r'\boffice 365\b|\bmicrosoft 365\b|\bm365\b|\bo365\b', ' ', t)
    return frozenset(w for w in re.findall(r'[a-z0-9+]+', t) if w not in _STOP)


def _ms_licenties(staat, tid: str) -> dict:
    from .common import _licenties_ophalen
    from .h_omgevingen import graph_stil
    g = graph_stil(staat, tid)
    skus = [x for x in _licenties_ophalen(g) if x['total'] > 0 and x['total'] < 10000]   # gratis/proef met duizenden plekken niet
    try:
        subs = g.all('/directory/subscriptions')
    except Exception as e:  # noqa: BLE001 - alleen de abonnementsdata ontbreken dan
        log.info('Abonnementen van Microsoft: %s', str(e)[:120])
        subs = []
    return {'skus': skus, 'subs': subs}


@api('lic.klant')
def lic_klant(c: Ctx, b: dict) -> dict:
    """{companyId, company, email?, fresh?}: de licenties die deze klant nu echt heeft, om te kunnen opzeggen zonder Pax8: per abonnement de
    vorm (maand-maand / maand-jaar / jaar-jaar), aantal, looptijd en hoeveel er in Microsoft 365 in gebruik en vrij zijn."""
    from .clients import Draden as ThreadPoolExecutor
    from . import h_pax8 as P
    from .h_omgevingen import tenant_van
    _zet_auth(c)
    if b.get('companyId') in (None, ''):
        raise ApiFout('Kies de klant.')
    cid, naam = int(b['companyId']), str(b.get('company') or '')
    meld = []

    def pax8():
        if not P._sleutels():
            return None
        p8 = P.pax8_bedrijf(cid, naam)
        return P.abonnementen(p8['id'], bool(b.get('fresh'))) if p8 else None
    k = tenant_van(c.staat, cid, naam, str(b.get('email') or ''))

    def ms():
        return _ms_licenties(c.staat, k['id']) if k and k.get('access') is not False else None
    with ThreadPoolExecutor(max_workers=2) as ex:
        fp, fm = ex.submit(pax8), ex.submit(ms)
        try:
            p8 = fp.result()
        except Exception as e:  # noqa: BLE001
            p8 = None
            log.info('Licenties bij klant (Pax8): %s', e)
        try:
            m = fm.result()
        except Exception as e:  # noqa: BLE001
            m = None
            log.info('Licenties bij klant (Microsoft): %s', e)
    skus = (m or {}).get('skus') or []
    per_kern = {_kern(x['name']): x for x in skus}
    open_ = {}   # al aangevraagde opzeggingen die nog niet verwerkt zijn
    for x in open_aanvragen():
        if x.get('companyId') == cid and (x.get('qty') or 0) < 0:
            sl = (str(x.get('productId') or ''), str(x.get('term') or ''))
            open_[sl] = open_.get(sl, 0) - x['qty']
    diensten = {}
    try:
        for sid, w in P._koppeling()['services'].items():
            diensten.setdefault((w['productId'], w['term']), int(sid))
    except Exception:  # noqa: BLE001
        pass
    rijen, gebruikt = [], set()
    for x in p8 or []:
        if x['qty'] <= 0:
            continue
        sku = per_kern.get(_kern(x['product']))
        if sku:
            gebruikt.add(sku['id'])
        rijen.append({'key': str(x['id']), 'source': 'pax8', 'product': re.sub(r'\s*\[[^\]]*\]', '', x['product']).strip(), 'productId': x['productId'], 'term': x['term'], 'short': P.KORT.get(x['term'], ''),
                      'termLabel': x['termLabel'], 'qty': x['qty'], 'end': x['end'], 'serviceId': diensten.get((x['productId'], x['term'])),
                      'total': sku['total'] if sku else None, 'used': sku['used'] if sku else None, 'free': sku['free'] if sku else None,
                      'pending': open_.get((str(x['productId']), x['term']), 0), 'ending': x.get('ending') or ''})
    for sku in skus:   # wel in Microsoft 365, niet gevonden in Pax8
        if sku['id'] in gebruikt or sku['total'] <= 0:
            continue
        subs = [z for z in (m or {}).get('subs') or [] if z.get('skuId') == sku['id'] and not z.get('isTrial') and str(z.get('status') or '') in ('Enabled', 'Warning')]
        if (m or {}).get('subs') and not subs:
            continue   # gratis of proef: niets op te zeggen
        eind = min((str(z.get('nextLifecycleDateTime') or '')[:10] for z in subs if z.get('nextLifecycleDateTime')), default='')
        rijen.append({'key': f"ms:{sku['id']}", 'source': 'microsoft', 'product': sku['name'], 'productId': '', 'term': '', 'short': '', 'termLabel': '', 'qty': sku['total'], 'end': eind,
                      'serviceId': None, 'total': sku['total'], 'used': sku['used'], 'free': sku['free'], 'pending': 0})
    if p8 is None:
        meld.append('Pax8 is voor deze klant niet te lezen: de vorm (maand of jaar) staat er daarom niet bij; de directie ziet die bij het opzeggen.' if P._sleutels() else 'Pax8 is niet gekoppeld.')
    if not k:
        meld.append('Deze klant staat niet in Microsoft 365 beheer: in gebruik en vrij zijn niet te zien.')
    elif m is None:
        meld.append(f"Microsoft 365 van {k.get('name') or naam} is nu niet te lezen: in gebruik en vrij zijn niet te zien.")
    for x in rijen:   # v2.110.4: per abonnement tot wanneer het loopt en per wanneer het eraf kan (ook bij jaarlicenties uit Microsoft zelf)
        x['termGuess'] = termijn_van(x['term'], x['end'])
        x['until'] = opzegbaar(x['term'], x['end'])
    rijen.sort(key=lambda x: (x['product'].lower(), x['term']))
    return {'licenses': rijen, 'messages': meld, 'at': datetime.now().strftime('%H:%M'), 'microsoft': m is not None, 'pax8': p8 is not None}



_VRIJ: dict = {}


def vrije_licenties(staat, tid: str, vers: bool = False) -> list[dict]:
    """Microsoft 365-licenties van de klant met aantallen (gekocht, in gebruik, vrij); 10 min onthouden."""
    item = _VRIJ.get(tid)
    if item and not vers and time.time() - item[0] < 600:
        return item[1]
    skus = [{'id': s['id'], 'name': s['name'], 'part': s.get('part') or '', 'total': s['total'], 'used': s['used'], 'free': max(0, s['free']),
             'kind': s.get('kind') or '', 'mailbox': s.get('mailbox')}
            for s in _ms_licenties(staat, tid)['skus']]
    _VRIJ[tid] = (time.time(), skus)
    return skus


def zelfde_licentie(a: str, b: str) -> bool:
    ka, kb = _kern(a), _kern(b)
    return bool(ka and kb) and (ka == kb or (len(ka) >= 2 and ka <= kb) or (len(kb) >= 2 and kb <= ka))


@api('lic.vrij')
def lic_vrij(c: Ctx, b: dict) -> dict:
    """{companyId? | tid? | pax8Id?, company?, product?, fresh?}: welke licenties de klant in Microsoft 365 nog vrij (niet toegewezen) heeft.
    Via de centrale klantkoppeling (Autotask <-> Microsoft 365 <-> Pax8). Met product: `match` = dezelfde licentie met vrije plekken."""
    from .h_koppel import _m365, _vul, klant
    _zet_auth(c)
    _vul(c)
    k = klant(c.staat, b.get('companyId'), str(b.get('tid') or ''), str(b.get('pax8Id') or ''), str(b.get('company') or ''))
    tid = k['tid']
    if not tid:
        return {'tid': '', 'licenses': [], 'match': [], 'reason': 'Deze klant is nog niet aan een Microsoft 365-tenant gekoppeld (Instellingen > Klantkoppelingen).'}
    m = next((x for x in _m365(c.staat) if x['id'] == tid), {})
    if m and m.get('access') is False:
        return {'tid': tid, 'tenant': m.get('name') or '', 'licenses': [], 'match': [], 'reason': f"Geen toegang tot Microsoft 365 van {m.get('name') or 'de klant'} (GDAP)."}
    try:
        skus = vrije_licenties(c.staat, tid, bool(b.get('fresh')))
    except Exception as e:   # noqa: BLE001
        from .auth import AANMELD_TEKST, AanmeldenNodig
        if isinstance(e, AanmeldenNodig) or 'AADSTS70043' in str(e) or 'interaction_required' in str(e):
            return {'tid': tid, 'tenant': m.get('name') or k['tenant'], 'licenses': [], 'match': [], 'reason': AANMELD_TEKST, 'relogin': True}
        return {'tid': tid, 'tenant': m.get('name') or k['tenant'], 'licenses': [], 'match': [], 'reason': f'Microsoft 365 is nu niet te lezen: {str(e)[:160]}'}
    prod = re.sub(r'\s*\[[^\]]*\]', '', str(b.get('product') or '')).strip()
    match = [s for s in skus if prod and zelfde_licentie(prod, s['name'])]
    return {'tid': tid, 'tenant': m.get('name') or k['tenant'], 'licenses': [s for s in skus if s['total'] > 0], 'match': match,
            'free': [s for s in skus if s['free'] > 0], 'at': datetime.now().strftime('%H:%M')}

def voor_tickets() -> dict:
    """{ticketId: laatste aanvraag} voor de ticketlijst en het ticketvenster (iedereen ziet of hij al wordt opgepakt en door wie)."""
    uit = {}
    for x in sorted(_stand(), key=lambda x: x.get('at') or ''):
        if x.get('ticketId'):
            uit[int(x['ticketId'])] = {'id': x['id'], 'status': x.get('status'), 'product': x.get('product'), 'qty': x.get('qty'), 'by': x.get('by'),
                                       'pickedBy': x.get('pickedBy') or '', 'pickedAt': x.get('pickedAt') or '', 'doneBy': x.get('doneBy') or '',
                                       'doneAt': x.get('doneAt') or '', 'newUser': x.get('newUser'), 'userCreated': bool(x.get('userCreated'))}
    return uit


@api('lic.gebruiker.klaar')
def lic_gebruiker_klaar(c: Ctx, b: dict) -> dict:
    """{id}: de nieuwe gebruiker na de bestelling is aangemaakt (de knop 'Gebruiker aanmaken' verdwijnt)."""
    _zet_auth(c)
    _wijzig(lambda lijst: _zoek(lijst, str(b.get('id'))).update(userCreated=True))
    return {}


def _zoek(lijst: list, rid: str) -> dict:
    o = next((x for x in lijst if x['id'] == rid), None)
    if not o:
        raise ApiFout('Deze aanvraag bestaat niet meer.')
    return o


@api('lic.oppakken')
def lic_oppakken(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    _eis(c)
    at = A._at()
    ik = A._ik(at)
    mail = _mail(c)

    def pak(lijst: list) -> dict:
        o = _zoek(lijst, str(b.get('id')))
        if o['status'] == 'afgerond':
            raise ApiFout('Deze aanvraag is al afgerond.')
        if o['status'] == 'opgepakt' and o.get('pickedMail') != mail and not b.get('force'):
            raise ApiFout(f"{o.get('pickedBy') or 'Een collega'} heeft deze aanvraag al opgepakt.")
        o.update(status='opgepakt', pickedBy=ik['name'], pickedMail=mail, pickedAt=datetime.now().strftime('%Y-%m-%d %H:%M'))
        return o
    o = _wijzig(pak)
    if o.get('ticketId'):
        try:
            titel, tekst = wijziging_tekst(o, 'opgepakt', ik['name'])
            A._notitie(at, o['ticketId'], f"{titel} (opgepakt)"[:250], tekst, A._instellingen())
        except ApiFout as e:
            log.info('Notitie licentie oppakken: %s', e)
    c.L(f"{naam_soort(o)}aanvraag opgepakt: {o['qty']:+d} {o['product']} ({o['company']}).")
    return {'request': o}


_DIENSTEN: dict = {}


def _actieve_diensten(at) -> list[dict]:
    """Alle actieve Autotask-diensten (tot 2000), 10 min onthouden: veranderen zelden en de opvraging kost enkele seconden."""
    import time as _t
    if _DIENSTEN.get('at') and _t.time() - _DIENSTEN['at'] < 600:
        return _DIENSTEN['lijst']
    lijst = at.query('Services', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name', 'unitPrice'], 2000, 2000)
    _DIENSTEN.update(at=_t.time(), lijst=lijst)
    return lijst


@api('lic.opties')
def lic_opties(c: Ctx, b: dict) -> dict:
    """Contracten van de klant (standaard eerst) met de diensten en pakketten die er echt op staan (naam, prijs, huidig aantal,
    inhoud van het pakket), alle actieve diensten en pakketten, en een voorstel: de dienst die het best bij de aangevraagde
    licentie past (licenties zijn losse services naast het pakket)."""
    _zet_auth(c)
    _eis(c)
    return opties(c, b)


def opties(c: Ctx, b: dict) -> dict:
    """Inhoud van lic.opties zonder de directie-eis (v2.124.5: ook voor het vaste prijs-ticket van iedere medewerker)."""
    from . import h_autotask as A
    from .h_bedrijf import _eenheden
    from .h_contracten import _actief
    from .h_management import _in
    at = A._at()
    company = int(b['companyId'])
    from .clients import Draden as ThreadPoolExecutor

    def bundels():   # alleen de pakketten van Justdata: Basis, Extra Veilig, Extra Veilig++ (ontbrekende worden aangemaakt)
        from .h_prijzen import pakketten
        return [{'id': x['id'], 'name': x['name'], 'unitPrice': x.get('price')} for x in pakketten(at)]
    with ThreadPoolExecutor(max_workers=3) as ex:
        f_con = ex.submit(at.query, 'Contracts', [{'op': 'eq', 'field': 'companyID', 'value': company}, {'op': 'eq', 'field': 'status', 'value': _actief(at)}],
                          ['id', 'contractName', 'isDefaultContract', 'contractType', 'endDate'], 100)
        f_srv = ex.submit(_actieve_diensten, at)
        f_bun = ex.submit(bundels)
        contracten, diensten, pakketten = f_con.result(), f_srv.result(), f_bun.result()
    from .h_kaseya import is_pakketonderdeel, service_ids as _kaseya
    diensten = [x for x in diensten if not is_pakketonderdeel(x.get('name'))]   # 'Basis pakket - per gebruiker' e.d. horen alleen in de bundel
    kaseya = _kaseya()
    # licenties en diensten komen nooit op een Fixed Price-contract (vaste prijs = alleen het werk en eventueel voorraadproducten op
    # het ticket): alleen Recurring Service of Time & Materials, het standaard-servicedeskcontract eerst
    typ0 = {str(p['value']): str(p.get('label') or '') for p in at.picklists('Contracts').get('contractType', [])}
    contracten = [x for x in contracten if not re.search(r'fixed|vaste\s*prijs|block|blok|retainer|per\s*ticket', typ0.get(str(x.get('contractType')), ''), re.I)]
    contracten.sort(key=lambda x: (not x.get('isDefaultContract'), str(x.get('contractName') or '')))
    if b.get('contractId') and not any(str(x['id']) == str(b['contractId']) for x in contracten):
        b = {**b, 'contractId': None}
    cid = int(b['contractId']) if b.get('contractId') else (contracten[0]['id'] if contracten else None)
    op_contract = {'services': [], 'bundles': []}
    if cid:
        try:
            with ThreadPoolExecutor(max_workers=3) as ex:
                fs = ex.submit(at.query, 'ContractServices', [{'op': 'eq', 'field': 'contractID', 'value': cid}], None, 500)
                fb = ex.submit(at.query, 'ContractServiceBundles', [{'op': 'eq', 'field': 'contractID', 'value': cid}], None, 500)
                fu = ex.submit(_eenheden, at, cid)
                cs, cb, eenheden = fs.result(), fb.result(), fu.result()
            snamen = {x['id']: x.get('name') or '' for x in _in(at, 'Services', {x.get('serviceID') for x in cs} - {None}, ['id', 'name'])}
            bnamen = {x['id']: x.get('name') or '' for x in _in(at, 'ServiceBundles', {x.get('serviceBundleID') for x in cb} - {None}, ['id', 'name'])}
            inhoud = {}
            if cb:
                try:
                    for x in at.query('ServiceBundleServices', [{'op': 'in', 'field': 'serviceBundleID', 'value': [y['serviceBundleID'] for y in cb]}], ['serviceBundleID', 'serviceID'], 500):
                        inhoud.setdefault(x['serviceBundleID'], []).append(x['serviceID'])
                    alle_ids = {i for v in inhoud.values() for i in v} - set(snamen)
                    snamen.update({x['id']: x.get('name') or '' for x in _in(at, 'Services', alle_ids, ['id', 'name'])})
                except ApiFout as e:
                    log.info('Inhoud pakketten: %s', e)
            prijs = lambda x: x.get('adjustedPrice') if x.get('adjustedPrice') is not None else x.get('unitPrice')  # noqa: E731
            op_contract['services'] = [{'id': x['serviceID'], 'name': snamen.get(x['serviceID']) or f"Dienst {x['serviceID']}", 'price': prijs(x),
                                        'units': eenheden.get(('s', x['serviceID']))} for x in cs if x.get('serviceID')]
            op_contract['bundles'] = [{'id': x['serviceBundleID'], 'name': bnamen.get(x['serviceBundleID']) or f"Pakket {x['serviceBundleID']}", 'price': prijs(x),
                                       'units': eenheden.get(('b', x['serviceBundleID'])),
                                       'contains': [snamen.get(i, '') for i in inhoud.get(x['serviceBundleID'], []) if snamen.get(i)]} for x in cb if x.get('serviceBundleID')]
        except ApiFout as e:
            log.info('Diensten op contract %s: %s', cid, e)
    pax8 = {}
    try:
        from . import h_pax8
        if h_pax8._sleutels():
            naam = next(iter(_in(at, 'Companies', {company}, ['id', 'companyName'])), {}).get('companyName') or ''
            p8 = h_pax8.pax8_bedrijf(company, naam)
            pax8 = h_pax8.voor_diensten([x['id'] for x in op_contract['services']] + [x['id'] for x in diensten], p8['id'] if p8 else None)
            for x in op_contract['services']:
                x['pax8'] = pax8.get(x['id'])
    except Exception as e:  # noqa: BLE001 - Pax8 is een aanvulling
        log.info('Pax8 bij licentie afronden: %s', e)
    # voorstel: de dienst waarvan de naam het best bij de licentie past (eerst wat al op het contract staat)
    o = next((x for x in _stand() if x.get('id') == b.get('requestId')), None) if b.get('requestId') else None
    product = str(b.get('product') or (o or {}).get('product') or '')
    weg = {'microsoft', '365', 'm365', 'office', 'per', 'licentie', 'license', 'jaarcommitment', 'maandelijks', 'opzegbaar', 'gebruiker', 'user', 'de', 'het', 'een'}
    woorden = lambda t: {w for w in re.findall(r'[a-z0-9]+', t.lower()) if w not in weg}  # noqa: E731
    doel = woorden(product)
    voorstel = None
    if o and o.get('serviceId') and any(x['id'] == int(o['serviceId']) for x in diensten + op_contract['services']):
        voorstel = {'kind': 'service', 'itemId': int(o['serviceId']), 'exact': True}   # aangevraagd met precies deze Pax8-dienst
    elif doel:
        def score(n):
            w = woorden(n)
            return len(doel & w) / max(len(doel), 1) if w else 0
        from .h_pax8 import app_dienst
        kandidaten = [(score(x['name']) + 0.2, 'service', x['id']) for x in op_contract['services']] + \
                     [(score(x.get('name') or ''), 'service', x['id']) for x in diensten if app_dienst(x.get('name')) or pax8.get(x['id'])]   # alleen logische licentiediensten
        kandidaten = [k for k in kandidaten if k[0] >= 0.99 or (k[0] - 0.2 >= 0.99)]
        if kandidaten:
            beste = max(kandidaten, key=lambda k: k[0])
            voorstel = {'kind': beste[1], 'itemId': beste[2]}
    ipone = None
    if o and is_tel(o):   # telefonie: het IPOne-product (dienst 'IPOne - ...' op het contract, prijs 0: facturatie buiten Autotask)
        from .h_ipone import _koppeling, catalogus, is_ipone_dienst
        k_ = _koppeling()
        p_ = next((x for x in catalogus() if x['key'] == o.get('iponeKey')), {})
        ipone = {'key': o.get('iponeKey'), 'name': p_.get('name') or o.get('product'), 'cost': p_.get('cost'), 'price': p_.get('price'), 'serviceId': k_.get(o.get('iponeKey')),
                 'onContract': [x for x in op_contract['services'] if is_ipone_dienst(x.get('name'))]}
        voorstel = None
    typ = {str(q['value']): str(q.get('label') or '') for q in at.picklists('Contracts').get('contractType', [])}
    soort_c = lambda x: 'tm' if re.search(r'time|material|t\s*&\s*m|nacalc', typ.get(str(x.get('contractType')), ''), re.I) else ('full' if re.search(r'recurring|service|dienst', typ.get(str(x.get('contractType')), ''), re.I) else 'other')  # noqa: E731
    return {'contracts': [{'id': x['id'], 'name': x.get('contractName') or '', 'default': bool(x.get('isDefaultContract')), 'kind': soort_c(x),
                           'typeLabel': typ.get(str(x.get('contractType')), '')} for x in contracten],
            'contractId': cid, 'onContract': op_contract, 'suggest': voorstel, 'ipone': ipone,
            'services': sorted([{'id': x['id'], 'name': x.get('name') or '', 'price': x.get('unitPrice'), 'pax8': pax8.get(x['id']), 'kaseya': x['id'] in kaseya,
                                 'logical': bool(pax8.get(x['id'])) or x['id'] in kaseya or __import__('m365beheer.h_pax8', fromlist=['x']).app_dienst(x.get('name'))} for x in diensten],
                               key=lambda x: (not pax8.get(x['id']), x['kaseya'], x['name'].lower())),
            # bij een nieuwe gebruiker: ook het pakket en de Kaseya-diensten per gebruiker op dit contract +1
            'extraOptions': [{'kind': 'bundle', 'id': x['id'], 'name': x['name'], 'units': x.get('units')} for x in op_contract['bundles']]
                            + [{'kind': 'service', 'id': x['id'], 'name': x['name'], 'units': x.get('units')} for x in op_contract['services']
                               if x['id'] in kaseya and kaseya[x['id']].get('unit') == 'gebruiker'],
            'bundles': [{'id': x['id'], 'name': x.get('name') or '', 'price': x.get('unitPrice')} for x in pakketten],
            'bundleError': __import__('m365beheer.h_prijzen', fromlist=['x']).pakket_fout()}   # volgorde Basis, Extra Veilig, Extra Veilig++


def _nieuwe_dienst(at, naam: str, prijs: float, kost: float) -> int:
    from .h_prijzen import _dienst
    sid = _dienst(at, {'name': naam, 'price': prijs, 'unit': 'licentie'}, {})
    if kost:
        try:
            at.req('PATCH', 'Services', {'id': sid, 'unitCost': kost})
        except ApiFout as e:
            log.info('Inkoopprijs dienst %s: %s', naam, e)
    return sid


def contract_aanpassen(at, cid: int, soort: str, item: int, qty: int, prijs_vast=None) -> str:
    """+N/-N eenheden van een dienst of pakket op het contract (vanaf vandaag). Staat hij er nog niet op, dan erbij (bij +N)."""
    from .h_contracten import _post_kind
    con = {}
    try:   # nooit diensten of licenties op een Fixed Price-contract (alleen Recurring Service of Time & Materials)
        con = at.req('GET', f'Contracts/{int(cid)}').get('item') or {}
        lab = next((str(p.get('label') or '') for p in at.picklists('Contracts').get('contractType', []) if str(p['value']) == str(con.get('contractType'))), '')
    except ApiFout:
        lab = ''
    if re.search(r'fixed|vaste\s*prijs', lab, re.I):
        raise ApiFout(f"'{con.get('contractName') or 'Dit contract'}' is een Fixed Price-contract. Licenties en diensten horen op het standaard-servicedeskcontract "
                      '(Recurring Service of Time & Materials), nooit op een vaste prijs.')
    if soort == 'bundle':
        ent, veld, kind, aanp = 'ContractServiceBundles', 'serviceBundleID', 'ServiceBundles', 'ContractServiceBundleAdjustments'
        it = at.req('GET', f'ServiceBundles/{item}').get('item') or {}
    else:
        ent, veld, kind, aanp = 'ContractServices', 'serviceID', 'Services', 'ContractServiceAdjustments'
        it = at.req('GET', f'Services/{item}').get('item') or {}
    prijs, naam_item = it.get('unitPrice'), str(it.get('name') or item)
    if prijs_vast not in (None, ''):   # afwijkende prijs voor deze klant
        prijs = float(prijs_vast)
    bestaat = at.query(ent, [{'op': 'eq', 'field': 'contractID', 'value': cid}, {'op': 'eq', 'field': veld, 'value': item}], None, 1)
    if bestaat and prijs_vast in (None, ''):   # alleen het aantal wijzigt: de (oude of afgesproken) prijs van deze klant blijft staan
        op = bestaat[0].get('adjustedPrice') if bestaat[0].get('adjustedPrice') is not None else bestaat[0].get('unitPrice')
        prijs = op if op is not None else prijs
    wijziging = qty
    if not bestaat:
        if qty < 0:
            raise ApiFout('Deze dienst of dit pakket staat niet op het contract; er kan dus niets af.')
        body = {'contractID': cid, veld: item}
        if prijs is not None:
            body['adjustedPrice' if soort != 'bundle' else 'adjustedPrice'] = prijs
        _post_kind(at, 'Contracts', cid, kind, ent, body)   # een nieuwe regel begint in Autotask met 0 eenheden: het hele aantal erbij
    if wijziging:
        at.req('POST', aanp, {'contractID': cid, veld: item, 'effectiveDate': _iso_nu(), 'unitChange': wijziging,
                              **({'adjustedUnitPrice': prijs} if prijs is not None else {})})
    wat = 'toegevoegd aan het contract' if not bestaat else 'aantal aangepast'
    from .h_wijzigingen import registreer   # maandwijziging voor Exact (Facturatie > Maandwijzigingen)
    registreer(at, {**con, 'id': con.get('id') or cid}, soort, naam_item, wijziging, prijs, wat, prijs_vast)
    return wat


def _prijs_op_contract(at, cid: int, soort: str, item: int) -> float | None:
    """Prijs per eenheid zoals die nu op de contractregel staat, in de periode van de dienst zelf (jaar-jaar = per jaar). None = staat er niet op."""
    ent, veld = ('ContractServiceBundles', 'serviceBundleID') if soort == 'bundle' else ('ContractServices', 'serviceID')
    r = at.query(ent, [{'op': 'eq', 'field': 'contractID', 'value': int(cid)}, {'op': 'eq', 'field': veld, 'value': int(item)}], None, 1)
    if not r:
        return None
    return r[0].get('adjustedPrice') if r[0].get('adjustedPrice') is not None else r[0].get('unitPrice')


def _afronden_contract(at, b: dict, o: dict) -> tuple[str, int, str, int, list[dict]]:
    """Het contractdeel van lic.afronden: geeft (regel voor de notitie, aantal, soort, aantal gelukt, wat niet lukte).
    De prijs bepaalt de app hier zelf: staat de regel er al, dan de prijs die erop staat; anders de offerteprijs of de prijs van de dienst.
    Wat het scherm als prijs toont (omgerekend per maand) gaat nooit naar Autotask: een jaar-jaar-dienst heeft een jaarprijs."""
    qty = int(b.get('qty') or o['qty'])
    soort = str(b.get('kind') or 'service')
    regel = ''
    if o.get('pax8Contract') and not b.get('forceContract'):   # v2.122.5: bij het bestellen in Pax8 al op het contract gezet
        return o['pax8Contract'] + ' (bij het bestellen in Pax8)', qty, 'none', 0, []
    gelukt, mislukt = 0, []
    if b.get('items') is not None:   # licentie (dienst) en/of pakket (bundle) en Kaseya, elk met eigen aantal
        soort = 'none'
        if not b.get('contractId') and b['items']:
            raise ApiFout('Kies het contract.')
        regels = []
        from .h_prijzen import diensten_contract, tm_contract
        klant = o.get('company') or ''
        if str(b.get('contractId')) == 'nieuw-tm' and b['items']:   # klant zonder contract: eerst een Time & Materials-contract
            b['contractId'] = tm_contract(at, int(o['companyId']), klant)
            regels.append('nieuw Time & Materials-contract aangemaakt')
        con_item = (at.req('GET', f"Contracts/{int(b['contractId'])}").get('item') or {}) if b['items'] and b.get('contractId') else {}
        typ_label = next((str(q.get('label') or '') for q in at.picklists('Contracts').get('contractType', []) if str(q['value']) == str(con_item.get('contractType'))), '')
        is_tm = bool(re.search(r'time|material|t\s*&\s*m', typ_label, re.I))
        for x in b['items']:
            n = int(x.get('qty') or 0)
            if not n:
                continue
            k = 'bundle' if x.get('kind') == 'bundle' else 'service'
            if x.get('kind') != 'ipone' and not x.get('newService') and not x.get('itemId'):
                continue
            naam_item, offerte = str(x.get('name') or 'dienst'), None

            def prijs_voor(cid):
                if x.get('kind') == 'ipone':
                    return 0   # telefonie: prijs 0 op het contract
                nu = _prijs_op_contract(at, cid, k, item)   # noqa: B023 - direct aangeroepen
                return nu if nu is not None else offerte   # noqa: B023
            try:
                if x.get('kind') == 'ipone':   # telefonie: IPOne-dienst (aangemaakt als hij er nog niet is)
                    from .h_ipone import dienst_voor
                    item = dienst_voor(at, str(x.get('key') or o.get('iponeKey') or ''))
                elif x.get('newService'):
                    ns = x['newService']
                    item = _nieuwe_dienst(at, str(ns.get('name') or '').strip()[:150], float(ns.get('price') or 0), float(ns.get('cost') or 0))
                    x = {**x, 'newService': None, 'itemId': item}   # bij een volgende poging deze dienst gebruiken, niet nog een aanmaken
                else:
                    item = int(x['itemId'])
                    if o.get('offerPrice') is not None and o.get('serviceId') and int(o['serviceId']) == item and k == 'service':
                        offerte = o['offerPrice']   # v2.118: prijs zoals in de offerte die de klant accepteerde (nieuwe regel)
                naam_item = (at.req('GET', f"{'ServiceBundles' if k == 'bundle' else 'Services'}/{item}").get('item') or {}).get('name') or str(item)
                op = ''
                try:
                    prijs_vast = prijs_voor(int(b['contractId']))
                    wat = contract_aanpassen(at, int(b['contractId']), k, item, n, prijs_vast)
                except ApiFout as e:
                    from .h_autotask import MogelijkVerwerkt
                    if not (is_tm and k == 'service') or isinstance(e, MogelijkVerwerkt):   # geen antwoord: kan al gelukt zijn
                        raise
                    # Autotask staat diensten niet toe op een T&M-contract: naar 'Diensten - klant'
                    dc = diensten_contract(at, int(o['companyId']), klant)
                    prijs_vast = prijs_voor(dc)
                    wat = contract_aanpassen(at, dc, k, item, n, prijs_vast)
                    op = f" op 'Diensten - {klant}' naast Time & Materials"
                extra = ', prijs 0: telefonie wordt buiten Autotask gefactureerd' if x.get('kind') == 'ipone' else ''
                if offerte is not None and prijs_vast is not None and abs(float(prijs_vast) - float(offerte)) > 0.005:
                    extra = f'; let op: op het contract stond al een prijs van EUR {float(prijs_vast):.2f}, in de offerte EUR {float(offerte):.2f}'
                regels.append(f"{n:+d} {naam_item}{op} ({wat}{extra})")
                gelukt += 1
            except ApiFout as e:
                mislukt.append({**{kk: x.get(kk) for kk in ('kind', 'itemId', 'key', 'newService') if x.get(kk)}, 'qty': n, 'name': naam_item, 'error': str(e)[:160]})
        if regels:
            con = (at.req('GET', f"Contracts/{int(b['contractId'])}").get('item') or {}).get('contractName') or str(b['contractId'])
            regel = f"Contract '{con}' (vanaf vandaag): " + '; '.join(regels) + '.'
    elif soort != 'none':
        if not b.get('contractId'):
            raise ApiFout('Kies het contract.')
        cid = int(b['contractId'])
        nieuw = b.get('newService') or None
        if soort == 'service' and nieuw:
            naam = str(nieuw.get('name') or '').strip()
            if not naam:
                raise ApiFout('Vul de naam van de nieuwe dienst in.')
            item = _nieuwe_dienst(at, naam[:150], float(nieuw.get('price') or 0), float(nieuw.get('cost') or 0))
        elif b.get('itemId'):
            item = int(b['itemId'])
        else:
            raise ApiFout('Kies de dienst of het pakket.')
        wat = contract_aanpassen(at, cid, soort, item, qty)
        gelukt += 1
        naam_item = (at.req('GET', f"{'ServiceBundles' if soort == 'bundle' else 'Services'}/{item}").get('item') or {}).get('name') or str(item)
        con = (at.req('GET', f'Contracts/{cid}').get('item') or {}).get('contractName') or str(cid)
        regel = f"{qty:+d} {naam_item} op contract '{con}' ({wat}, vanaf vandaag)."
    for x in b.get('extra') or []:   # nieuwe gebruiker: ook pakket / Kaseya per gebruiker
        if not b.get('contractId') or not x.get('id'):
            continue
        n = 1 if qty > 0 else -1
        try:
            wat2 = contract_aanpassen(at, int(b['contractId']), 'bundle' if x.get('kind') == 'bundle' else 'service', int(x['id']), n)
            regel += f" {n:+d} {x.get('name') or x['id']} ({wat2})."
            gelukt += 1
        except ApiFout as e:
            mislukt.append({'kind': 'bundle' if x.get('kind') == 'bundle' else 'service', 'itemId': int(x['id']), 'qty': n, 'name': str(x.get('name') or x['id']), 'error': str(e)[:160]})
    return regel, qty, soort, gelukt, mislukt


@api('lic.afronden')
def lic_afronden(c: Ctx, b: dict) -> dict:
    """{id, contractId, kind: service|bundle|none, itemId?, newService?: {name, price, cost}, qty, note, extra?: [{kind, id, name}]}."""
    from . import h_autotask as A
    from .h_wachten import hervat, soort_van
    _zet_auth(c)
    _eis(c)
    at = A._at()
    ik, inst = A._ik(at), A._instellingen()
    lijst = _stand(True)
    o = _zoek(lijst, str(b.get('id')))
    if o['status'] == 'afgerond':
        raise ApiFout('Deze aanvraag is al afgerond.')
    from .h_wijzigingen import los, ticket_context
    with ticket_context(ticketId=o.get('ticketId'), ticketNumber=o.get('ticketNumber') or '', aanvraag=o['id'], forWho=o.get('forWho') or '',
                        kind='telefonie' if is_tel(o) else None, by=ik['name'], source='aanvraag') as reg:
        regel, qty, soort, gelukt, mislukt = _afronden_contract(at, b, o)
    if mislukt:   # nooit 'afgerond' als Autotask iets weigerde: de aanvraag blijft open met precies wat er nog op het contract moet
        niet = '; '.join(f"{x['qty']:+d} {x['name']}: {x['error']}" for x in mislukt)
        if not gelukt:
            raise ApiFout(f"Er is niets op het contract aangepast, de aanvraag blijft open. {regel + ' ' if regel else ''}Niet gelukt: {niet}")
        def deels(lijst: list) -> None:
            o = _zoek(lijst, str(b.get('id')))
            o['contractDeels'] = [*(o.get('contractDeels') or []), regel]
            o['contractOpen'] = mislukt
            if o['status'] == 'open':
                o.update(status='opgepakt', pickedBy=ik['name'], pickedAt=datetime.now().strftime('%Y-%m-%d %H:%M'))
        _wijzig(deels)
        raise ApiFout(f"Niet alles is gelukt, de aanvraag blijft open. {regel} Niet gelukt: {niet}. Bij opnieuw afronden staat alleen dit laatste nog klaar.")
    regel = ' '.join([*(o.get('contractDeels') or []), regel]).strip()
    if not reg.get('n') and not o.get('pax8Contract') and not o.get('contractDeels'):   # afgerond zonder contractwijziging: toch als wijziging voor Exact (dan zie je hem en vink je hem af)
        los(at, o.get('companyId'), o.get('company') or '', 'telefonie' if is_tel(o) else 'licentie', f"{o['qty']:+d} {o['product']} (geen contractwijziging in Autotask)",
            o['qty'], o.get('ticketId'), o.get('ticketNumber') or '', source='aanvraag', by=ik['name'])
    mail = _mail(c)

    def klaar(lijst: list) -> dict:
        o = _zoek(lijst, str(b.get('id')))
        o.pop('contractOpen', None)
        o.update(status='afgerond', doneBy=ik['name'], doneMail=mail, doneAt=datetime.now().strftime('%Y-%m-%d %H:%M'),
                 doneTs=datetime.now().timestamp(), result=regel or 'Afgerond zonder contractwijziging.', pickedBy=o.get('pickedBy') or ik['name'])
        return o
    o = _wijzig(klaar)
    hervat_label = ''
    if o.get('ticketId'):
        titel, notitie = wijziging_tekst(o, 'verwerkt', ik['name'], [f"Contract: {regel}" if regel else 'Contract: niet gewijzigd in Autotask',
                                                                     f"Toelichting directie: {str(b.get('note')).strip()}" if b.get('note') else ''])
        try:
            t = at.req('GET', f"Tickets/{o['ticketId']}").get('item') or {}
            if soort_van(at, t.get('status')) == 'collega':
                hervat_label = hervat(at, o['ticketId'], notitie + ('\nHet ticket kan weer verder.' if o['qty'] > 0 else f"\nDe {naam_soort(o).lower()} is opgezegd; het ticket kan worden afgerond.")
                                      + '\nRond het ticket af als licentie-/telefoniewijziging (Ready to Invoice): dan staat het bij de wijzigingen van deze maand.', ik, inst)
            else:
                A._notitie(at, o['ticketId'], titel, notitie, inst)
        except ApiFout as e:
            log.info('Ticket bij licentie afronden: %s', e)
    c.L(f"{naam_soort(o)} {'besteld' if o['qty'] > 0 else 'opgezegd'} en verwerkt: {o['qty']:+d} {o['product']}" + (f" voor {o['forWho']}" if o.get('forWho') else '')
        + f" ({o['company']})" + (f"; contract: {regel}" if regel else '') + '.')
    return {'request': o, 'resumed': hervat_label}


@api('lic.weg')
def lic_weg(c: Ctx, b: dict) -> dict:
    """Aanvraag intrekken (aanvrager zelf of directie)."""
    _zet_auth(c)
    mag = is_directie(c.staat)
    mail = _mail(c)

    def weg(lijst: list) -> dict:
        o = _zoek(lijst, str(b.get('id')))
        if o.get('byMail') != mail and not mag:
            raise ApiFout('Alleen de aanvrager of de directie kan deze aanvraag intrekken.')
        lijst.remove(o)
        return o
    o = _wijzig(weg)
    c.L(f"{naam_soort(o)}aanvraag ingetrokken: {o['qty']:+d} {o['product']}.")
    return {}


# ---------------------------------------------------------------- wijzigingen per maand (Ready to Invoice = de 'bak')
# Bij Justdata is Ready to Invoice in Autotask geen facturatiestap: het is 'afgerond, met een licentie- of telefoniewijziging'.
# Vroeger verzamelde die status de wijzigingen van de maand om ze handmatig na te lopen. Dat overzicht staat nu in
# Wijzigingen (h_wijzigingen, lic.mw.*); hier blijft alleen het op Complete zetten van nagelopen tickets.
# Facturatie verandert niet: dat blijft uurtje-factuurtje en producten (geen licenties of telefonie).

# Geen eigen actie meer (audit X2): Wijzigingen > 'Geen wijziging' (lic.mw.geen) roept dit aan.
def lic_rti_klaar(c: Ctx, b: dict) -> dict:
    """{ids}: wijzigingen nagelopen: tickets van Ready to Invoice naar Complete (directie en administratie). Er wordt niets gefactureerd."""
    from . import h_autotask as A
    from .h_wijzigingen import _mag_afvinken
    _zet_auth(c)
    if not _mag_afvinken(c):   # zelfde groep als 'Verwerkt in Exact' (directie en administratie): het scherm toont hun deze knop
        raise ApiFout('Tickets op Complete zetten doet de directie of de administratie.')
    at = A._at()
    st = A.eindstatussen(at).get('complete')
    if st is None:
        raise ApiFout('De status Complete is niet gevonden in Autotask.')
    from .h_facturatie import tickets_met_open_facturatie
    ids = [int(x) for x in (b.get('ids') or []) if str(x).isdigit()][:200]
    open_f = tickets_met_open_facturatie() if ids else set()   # audit C7: zelfde controle als bij Verwerkt in Exact, andersom
    if open_f is None:
        raise ApiFout('Facturatie kon niet worden nagekeken (staan er nog uren of producten open?). Probeer het zo opnieuw; er is niets gewijzigd.')
    ok, fout, blijft = 0, [], []
    for i in ids:
        if i in open_f:
            blijft.append(str(i))
            continue
        try:
            at.req('PATCH', 'Tickets', {'id': i, 'status': st})
            ok += 1
        except ApiFout as e:
            fout.append(f'{i}: {str(e)[:120]}')
    c.L(f"Wijzigingen nagelopen: {ok} ticket(s) van Ready to Invoice naar Complete" + (f", {len(fout)} niet gelukt" if fout else '')
        + (f", {len(blijft)} blijft op Ready to Invoice (nog open in Facturatie)" if blijft else '') + '.')
    return {'ok': ok, 'errors': fout, 'kept': blijft}


# ---------------------------------------------------------------- afronden als licentie-/telefoniewijziging (Ready to Invoice)
def voor_ticket(ticket_id) -> list[dict]:
    return [x for x in _stand() if ticket_id and str(x.get('ticketId')) == str(ticket_id)]


@api('lic.ticket')
def lic_ticket(c: Ctx, b: dict) -> dict:
    """{ticketId}: licentie- en telefonieaanvragen van dit ticket (voor het afrondvenster)."""
    _zet_auth(c)
    return {'requests': [{'id': x['id'], 'text': f"{x.get('qty', 0):+d} {x.get('product')}" + (f" ({x['termLabel']})" if x.get('termLabel') and '(' not in str(x.get('product')) else '')
                          + (f" voor {x['forWho']}" if x.get('forWho') else ''), 'status': x.get('status'), 'tel': is_tel(x), 'by': x.get('by') or '', 'doneBy': x.get('doneBy') or ''}
                         for x in voor_ticket(b.get('ticketId'))]}


def afronden_controleren(ticket_id, changes) -> list[dict]:
    """Vóór het boeken: afronden als Ready to Invoice kan alleen als vaststaat welke licentie of telefonie er bij of af is gegaan:
    nieuwe wijzigingen (changes) of al een aanvraag bij dit ticket. Geeft de opgeschoonde wijzigingen."""
    uit = []
    for x in changes or []:
        try:
            n = int(x.get('qty') or 0)
        except (TypeError, ValueError):
            n = 0
        tel = x.get('soort') == 'telefonie'
        if tel and not x.get('iponeKey'):
            raise ApiFout('Kies welk telefonieproduct er bij of af is gegaan.')
        if x.get('soort') == 'abonnement' and not x.get('aboKey'):
            raise ApiFout('Kies welk abonnement er bij of af is gegaan.')
        if x.get('soort') == 'pakket' and not x.get('itemId'):
            raise ApiFout('Kies welk pakket er bij of af is gegaan.')
        if x.get('soort') in (None, '', 'licentie') and not str(x.get('product') or '').strip():
            raise ApiFout('Vul in welke licentie er bij of af is gegaan.')
        if not n or abs(n) > 500:
            raise ApiFout('Vul bij elke wijziging het aantal in (bijv. 1 erbij of -1 eraf).')
        uit.append({k: x.get(k) for k in ('soort', 'product', 'productId', 'serviceId', 'term', 'termLabel', 'iponeKey', 'aboKey', 'itemId', 'forWho', 'note')
                    if x.get(k) not in (None, '')} | {'qty': n})
    al_geregistreerd = False
    try:   # wijziging al direct verwerkt tijdens het ticket (bijv. abonnement +1 vanuit het ticketvenster)
        from .h_wijzigingen import _lees
        al_geregistreerd = any(str(y.get('ticketId')) == str(ticket_id) for y in _lees(False).get('items', []))
    except Exception:  # noqa: BLE001
        pass
    if not uit and not voor_ticket(ticket_id) and not al_geregistreerd:
        raise ApiFout('Afronden met een licentie- of telefoniewijziging: vul in welke licentie of telefonie er bij of af is gegaan (en hoeveel). '
                      'Dan wordt het contract aangepast en komt de wijziging bij de maandwijzigingen voor Exact. Geen wijziging? Kies dan Afgerond.')
    return uit


def _direct_verwerken(at, cid: int, klant: str, x: dict, ik: dict, t: dict) -> str | None:
    """Wijziging bij afronden direct op het standaard servicedeskcontract van de klant (v2.105): abonnement, pakket, licentie met een
    gekozen Autotask-dienst (Pax8) en telefonie (IPOne, prijs 0). Geeft de regel tekst, of None als het niet direct kan (dan een aanvraag)."""
    from .h_abonnementen import dienst_voor, op_standaard
    from .h_wijzigingen import ticket_context
    n = int(x['qty'])
    prijs_vast = None
    if x.get('soort') == 'abonnement':
        kind, item = 'service', dienst_voor(at, str(x['aboKey']))
    elif x.get('soort') == 'pakket':
        kind, item = 'bundle', int(x['itemId'])
    elif x.get('soort') == 'telefonie':
        from .h_ipone import dienst_voor as ipone_dienst
        kind, item, prijs_vast = 'service', ipone_dienst(at, str(x['iponeKey'])), 0
    elif x.get('serviceId'):
        kind, item = 'service', int(x['serviceId'])
    else:
        return None   # vrij ingevulde licentie: welke dienst is onbekend, de directie kiest hem (aanvraag)
    with ticket_context(ticketId=int(t['id']), ticketNumber=t.get('ticketNumber') or '', forWho=x.get('forWho') or '', by=ik['name'], source='afronden',
                        kind={'abonnement': 'abonnement', 'pakket': 'pakket', 'telefonie': 'telefonie'}.get(x.get('soort')) or 'licentie'):
        wat = op_standaard(at, cid, kind, item, n, prijs_vast, klant)
    naam = (at.req('GET', f"{'ServiceBundles' if kind == 'bundle' else 'Services'}/{item}").get('item') or {}).get('name') or str(item)
    return f"{n:+d} {naam}" + (f" voor {x['forWho']}" if x.get('forWho') else '') + f" op {wat}"


def afronden_vastleggen(c: Ctx, at, ticket_id, changes: list[dict]) -> list[str]:
    """Na het afronden: elke opgegeven wijziging gaat DIRECT op het standaard servicedeskcontract van de klant (+/-) en komt bij de
    maandwijzigingen voor Exact (v2.105). Alleen een vrij ingevulde licentie (geen Autotask-dienst bekend) of een wijziging die Autotask
    weigert, wordt een aanvraag voor de directie."""
    from . import h_autotask as A
    if not changes:
        return []
    t = at.req('GET', f'Tickets/{int(ticket_id)}').get('item') or {}
    cid = t.get('companyID')
    try:
        naam = str((at.req('GET', f'Companies/{int(cid)}').get('item') or {}).get('companyName') or '')
    except (ApiFout, TypeError, ValueError):
        naam = ''
    ik = A._ik(at)
    regels, aanvragen = [], []
    for x in changes:
        tekst, fout = None, ''
        try:
            tekst = _direct_verwerken(at, int(cid), naam, x, ik, t)
        except (ApiFout, ValueError, TypeError) as e:
            fout = str(e)[:160]
            log.info('Wijziging bij afronden niet direct verwerkt: %s', e)
        if tekst:
            regels.append(tekst)
            if x.get('soort') in (None, '', 'licentie', 'telefonie'):   # historie bij de licentieaanvragen van het ticket (afgerond)
                nu = datetime.now()
                rij = {'id': uuid.uuid4().hex[:10], 'at': nu.strftime('%Y-%m-%d %H:%M'), 'by': ik['name'], 'byMail': _mail(c), 'byId': ik['id'],
                       'companyId': int(cid), 'company': naam[:100], 'product': str(x.get('product') or tekst)[:150], 'qty': int(x['qty']),
                       'note': '', 'ticketId': int(ticket_id), 'ticketNumber': t.get('ticketNumber') or '', 'status': 'afgerond', 'atClose': True,
                       'doneBy': ik['name'], 'doneAt': nu.strftime('%Y-%m-%d %H:%M'), 'doneTs': nu.timestamp(), 'result': tekst, 'auto': True,
                       **({'soort': 'telefonie', 'iponeKey': x.get('iponeKey')} if x.get('soort') == 'telefonie' else {}),
                       **({k: x[k] for k in ('serviceId', 'productId', 'term', 'termLabel', 'forWho') if x.get(k)})}
                _wijzig(lambda lijst, rij=rij: lijst.append(rij))
            continue
        if x.get('soort') in ('abonnement', 'pakket'):
            regels.append(f"{x['qty']:+d} {x.get('product') or x.get('soort')}: NIET verwerkt ({fout or 'onbekend'}); pas het contract aan in het bedrijfsvenster")
            continue
        r = lic_aanvragen(c, {**x, 'ticketId': int(ticket_id), 'ticketNumber': t.get('ticketNumber') or '', 'companyId': cid, 'companyName': naam, 'atClose': True})
        o = r['request']
        aanvragen.append(f"{o['qty']:+d} {o['product']}" + (f" ({o['termLabel']})" if o.get('termLabel') and '(' not in o['product'] else '') + (f" voor {o['forWho']}" if o.get('forWho') else '')
                         + (f" (direct verwerken lukte niet: {fout})" if fout else ''))
    try:
        A._notitie(at, int(ticket_id), 'Abonnements-/licentiewijziging bij afronden',
                   ('Direct verwerkt op het contract: ' + '; '.join(regels) + '.\n' if regels else '')
                   + ('Voor de directie (aanvraag): ' + '; '.join(aanvragen) + '.\n' if aanvragen else '')
                   + 'Alles komt bij Facturatie > Abonnementswijzigingen om in Exact te verwerken. Pax8/IPOne zelf bestellen of opzeggen blijft handwerk. '
                   'Staat alles in Exact, dan gaat het ticket van Ready to Invoice naar Complete.', A._instellingen())
    except ApiFout as e:
        log.info('Notitie wijziging bij afronden: %s', e)
    return regels + aanvragen
