"""Declaraties in Autotask (v2.116.16): elke declaratie wordt een onkostenpost (Expense) in Autotask.

Werkwijze (bron: Autotask REST-documentatie ExpenseReports / ExpenseItems / ExpenseReportAttachments / TicketCharges):
- Per declaratie één onkostenrapport (ExpenseReports: name, submitterID = Autotask-medewerker van de indiener, weekEnding) met één
  post (ExpenseItems: description, expenseDate, expenseCategory, paymentType, haveReceipt, isBillableToCompany,
  expenseCurrencyExpenseAmount, en ticketID als de declaratie voor een ticket is). De bon(nen) als bijlage bij het rapport
  (max. ~6 MB per bestand en 10 MB per 5 minuten via de API; grotere blijven alleen in SharePoint). Daarna indienen (submit = true):
  het rapport staat dan bij de goedkeurder in Autotask (Awaiting Approval). Goedkeuren kan NIET via de API (status en approverID
  zijn alleen-lezen): dat doet de goedkeurder in Autotask.
- Onkostenrapporten en -posten kunnen NIET worden verwijderd via de API. Daarom: eerst alles controleren (`controleer`, op de
  echte veldregels uit entityInformation/fields: bestaande velden, verplichte velden, actieve keuzelijstwaarden, lengtes), pas
  daarna aanmaken; het rapport-id wordt direct bewaard zodat een volgende poging hetzelfde rapport hergebruikt (nooit dubbel).
- Nooit dubbel factureren: de onkostenpost is altijd isBillableToCompany = false (alleen terugbetalen aan de medewerker).
  Doorbelasten aan de klant gaat via 'Kosten op ticket' (TicketCharge met verkoopprijs, h_declaratie.dc.product).
- Betaalwijze: 'eigen' (eigen geld: Cash, terugbetalen) of 'zakelijk' (zakelijke creditcard: niet terugbetalen). Autotask zet
  isReimbursable zelf op basis van de betaalwijze; de app leest het terug.
- Mileage (kilometers) vraagt van/naar/km; Entertainment vraagt een locatie (regels van Autotask).
- Weekeinde: de weekdag wordt afgeleid uit bestaande onkostenrapporten (anders zaterdag); weigert Autotask de datum, dan de andere
  gangbare weekdagen.
- Status terug (elke 10 min): Rejected in Autotask = declaratie afgewezen (met de reden, e-mail aan de medewerker); Paid of
  Transferred = afgehandeld. Nieuwe declaraties (ook uit de Android-app) gaan automatisch naar Autotask; oudere alleen met de knop.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
from collections import Counter
from datetime import date, datetime, timedelta

from . import h_inventaris as INV
from .clients import ApiFout

log = logging.getLogger('m365beheer')
VANAF = datetime(2026, 12, 6).timestamp()   # declaraties vanaf deze versie gaan automatisch naar Autotask
MAX_BIJLAGE = 6 * 1024 * 1024
MAX_BIJLAGEN = 9 * 1024 * 1024
CLAIM_SEC = 600
_CACHE: dict = {}
_lk = threading.Lock()


# ---------------------------------------------------------------- veldregels van Autotask
def _actief(f: dict) -> list[dict]:
    return [p for p in (f.get('picklistValues') or []) if p.get('isActive', True)]


def controleer(at, ent: str, body: dict, later: tuple = ()) -> dict:
    """Body opschonen en vooraf toetsen aan de veldregels van deze Autotask: onbekende en alleen-lezen velden weg, keuzelijstwaarden
    moeten bestaan en actief zijn, tekst op de maximale lengte, verplichte velden aanwezig (behalve `later`). Fout = ApiFout vóór er
    iets in Autotask is aangemaakt."""
    info = INV.velden(at, ent)
    if not info:
        return {k: v for k, v in body.items() if v is not None}
    schoon = {}
    for k, v in body.items():
        if v is None:
            continue
        f = info.get(k)
        if f is None:
            log.info('Autotask %s kent het veld %s niet; weggelaten', ent, k)
            continue
        if f.get('isReadOnly') and k != 'id':
            log.info('Autotask %s: veld %s is alleen-lezen; weggelaten', ent, k)
            continue
        if f.get('isPickList'):
            waarden = {str(p.get('value')): p.get('label') for p in _actief(f)}
            if waarden and str(v) not in waarden:
                raise ApiFout(f"Autotask ({ent}): de keuze {v} voor '{k}' bestaat niet of staat uit in Autotask. Ververs het scherm en kies opnieuw.")
        if isinstance(v, str) and f.get('length'):
            v = v[:int(f['length'])]
        schoon[k] = v
    mist = [k for k, f in info.items() if f.get('isRequired') and not f.get('isReadOnly') and k not in later and schoon.get(k) in (None, '')]
    if mist:
        raise ApiFout(f"Autotask ({ent}): verplicht maar niet ingevuld: {', '.join(mist)}. Er is niets aangemaakt.")
    return schoon


def _post(at, paden: list[str], body: dict) -> int:
    """POST op de eerste URL die Autotask kent (404/405 = volgende)."""
    laatste = None
    for pad in paden:
        try:
            r = at.req('POST', pad, body)
            nid = (r or {}).get('itemId')
            if not nid:
                raise ApiFout(f'Autotask gaf geen nummer terug ({pad}).')
            return int(nid)
        except ApiFout as e:
            if e.status not in (404, 405):
                raise
            laatste = e
    raise laatste or ApiFout('Autotask kent deze URL niet.')


def _keuze(at, ent: str, veld: str) -> list[dict]:
    f = INV.velden(at, ent).get(veld) or {}
    lijst = _actief(f)
    if not lijst:   # zonder veldinformatie: de picklist-cache van de client
        lijst = [{'value': p['value'], 'label': p['label'], 'isDefaultValue': p.get('default')} for p in at.picklists(ent).get(veld, [])]
    return lijst


def _kies(lijst: list[dict], patronen: list[str]):
    for pat in patronen:
        p = next((x for x in lijst if re.search(pat, str(x.get('label') or ''), re.I)), None)
        if p:
            return p.get('value')
    return None


# ---------------------------------------------------------------- keuzes voor het scherm
KM = re.compile(r'mile|kilomet|\bkm\b', re.I)
LOCATIE = re.compile(r'entertain|represent', re.I)
_VOORSTEL = [(r'parkeer|parkeren|parking|garage', [r'park']),
             (r'\btrein|\bns\b|\bov\b|ov-?chip|\bbus\b|\btram|\bmetro|taxi|uber', [r'train|rail|transport|travel|taxi|reis|vervoer']),
             (r'tank|brandstof|benzine|diesel|laadpaal|opladen|\bladen\b', [r'fuel|gas|petrol|brandstof']),
             (r'lunch|diner|ontbijt|eten|maaltijd|koffie', [r'meal|maaltijd|food|lunch']),
             (r'hotel|overnacht', [r'lodg|hotel|accom|overnacht']),
             (r'vlieg|vlucht|ticket.*(klm|transavia)', [r'air|flight|vlucht']),
             (r'telefoon|bellen|sim', [r'phone|tele']),
             (r'tol\b|tolweg|veerpont|pont', [r'toll|tol']),
             (r'kabel|adapter|onderdeel|muis|toetsenbord|hardware|usb|hdmi|lader|kopen|gekocht', [r'suppl|material|equip|hardware|kantoor|office'])]


def opties(at) -> dict:
    item = _CACHE.get('opties')
    if item and time.time() - item[0] < 3600:
        return item[1]
    cats = [{'value': str(p['value']), 'label': p['label'], 'kind': 'km' if KM.search(str(p['label'])) else 'locatie' if LOCATIE.search(str(p['label'])) else ''}
            for p in _keuze(at, 'ExpenseItems', 'expenseCategory')]
    betaal = _keuze(at, 'ExpenseItems', 'paymentType')
    uit = {'categories': cats, 'payments': {'eigen': _betaal(betaal, 'eigen') is not None, 'zakelijk': _betaal(betaal, 'zakelijk') is not None}}
    _CACHE['opties'] = (time.time(), uit)
    return uit


def voorstel_categorie(tekst: str, cats: list[dict]) -> str | None:
    gewoon = [c for c in cats if not c['kind']]
    for soort, woorden in (('km', r'\d\s*km\b|\bkm\b|kilometer|gereden|reiskosten|\brit\b'), ('locatie', r'representatie|zakenlunch|zakendiner|relatiegeschenk|met (de )?klant (geluncht|gegeten)')):
        if re.search(woorden, tekst or '', re.I):
            c = next((c for c in cats if c['kind'] == soort), None)
            if c:
                return str(c['value'])
    for woorden, labels in _VOORSTEL:
        if re.search(woorden, tekst or '', re.I):
            v = _kies(gewoon, labels)
            if v is not None:
                return str(v)
    v = _kies(gewoon, [r'^other|overig|misc|divers|anders'])
    return str(v) if v is not None else (gewoon[0]['value'] if gewoon else None)


def _betaal(lijst: list[dict], wijze: str):
    if wijze == 'zakelijk':
        return _kies(lijst, [r'company credit', r'company card', r'bedrijf.*(card|kaart)', r'zakelijk'])
    return _kies(lijst, [r'^cash$', r'contant', r'personal check', r'^other$', r'^overig'])


# ---------------------------------------------------------------- weekeinde van het onkostenrapport
def _weekdag(at) -> tuple[int, str, bool]:
    """(weekdag 0=ma..6=zo, tijddeel, uit bestaande rapporten?) afgeleid uit bestaande onkostenrapporten; anders zaterdag, middernacht UTC."""
    if 'week' in _CACHE:
        return _CACHE['week']
    uit = (5, 'T00:00:00Z', False)
    try:
        r = at.query('ExpenseReports', [{'op': 'exist', 'field': 'id'}], ['id', 'weekEnding'], 60)
        dagen, tijden = Counter(), Counter()
        for x in r:
            s = str(x.get('weekEnding') or '')
            m = re.match(r'(\d{4}-\d{2}-\d{2})(T[\d:.]+Z?)?', s)
            if not m:
                continue
            d = date.fromisoformat(m.group(1))
            t = m.group(2) or 'T00:00:00Z'
            if int(t[1:3] or 0) >= 12:   # lokale middernacht in UTC opgeslagen (bijv. 23:00Z de dag ervoor)
                d += timedelta(days=1)
            dagen[d.weekday()] += 1
            tijden[t] += 1
        if dagen:
            uit = (dagen.most_common(1)[0][0], tijden.most_common(1)[0][0], True)
            log.info('Onkosten: weekeinde uit %d bestaande rapporten: weekdag %s, tijd %s', sum(dagen.values()), uit[0], uit[1])
    except ApiFout as e:
        log.info('Onkosten: bestaande rapporten niet gelezen (%s); weekeinde zaterdag', e)
    _CACHE['week'] = uit
    return uit


def _weekeinde(d: date, dag: int, tijd: str) -> str:
    eind = d + timedelta(days=(dag - d.weekday()) % 7)
    if int(tijd[1:3] or 0) >= 12:
        eind -= timedelta(days=1)
    return eind.isoformat() + tijd


# ---------------------------------------------------------------- declaratie -> Autotask
def _medewerker(at, mail: str) -> dict:
    from .h_mailantwoord import _resource
    r = _resource(at, mail)
    if not r:
        raise ApiFout(f'Er is geen Autotask-medewerker voor {mail}. Koppel de login bij Instellingen > Autotask > Medewerkers.')
    return r


def bouw_post(at, d: dict, ex: dict) -> dict:
    """De onkostenpost (zonder rapport-id), al gecontroleerd op de veldregels."""
    try:
        bedrag = round(float(str(ex.get('amount') if ex.get('amount') not in (None, '') else d.get('amount')).replace(',', '.')), 2)
    except (TypeError, ValueError):
        bedrag = 0
    if bedrag <= 0:
        raise ApiFout('Vul het bedrag van de declaratie in; zonder bedrag kan Autotask geen onkostenpost maken.')
    o = opties(at)
    cat = str(ex.get('category') or d.get('category') or voorstel_categorie(d.get('text', ''), o['categories']) or '')
    c = next((x for x in o['categories'] if x['value'] == cat), None)
    if not c:
        raise ApiFout('Kies de soort kosten (de gekozen soort bestaat niet (meer) in Autotask).')
    wijze = ex.get('payment') or d.get('payment') or 'eigen'
    betaal = _betaal(_keuze(at, 'ExpenseItems', 'paymentType'), wijze)
    if betaal is None:
        raise ApiFout(f"Autotask heeft geen betaalwijze voor {'eigen geld (Cash)' if wijze == 'eigen' else 'een zakelijke creditcard'}.")
    datum = str(d.get('date') or '')[:10] or date.today().isoformat()
    post = {'description': (d.get('text') or '').split('\n')[0].strip()[:128] or 'Declaratie', 'expenseDate': f'{datum}T12:00:00Z',
            'expenseCategory': int(cat) if cat.isdigit() else cat, 'paymentType': int(betaal) if str(betaal).isdigit() else betaal,
            'haveReceipt': bool(d.get('files')), 'isBillableToCompany': False, 'expenseCurrencyExpenseAmount': bedrag,
            'ticketID': int(d['ticket']['id']) if (d.get('ticket') or {}).get('id') else None}
    km = ex.get('miles', d.get('miles'))
    if c['kind'] == 'km':
        van, naar = str(ex.get('origin') or d.get('origin') or '').strip(), str(ex.get('destination') or d.get('destination') or '').strip()
        try:
            km = float(str(km).replace(',', '.'))
        except (TypeError, ValueError):
            km = 0
        if km <= 0 or not van or not naar:
            raise ApiFout('Bij kilometers vraagt Autotask het aantal kilometers, vertrekpunt en bestemming.')
        post.update(miles=km, origin=van[:128], destination=naar[:128])
    if c['kind'] == 'locatie':
        loc = str(ex.get('location') or d.get('location') or '').strip()
        if not loc:
            raise ApiFout('Bij deze soort kosten vraagt Autotask een locatie (waar was het).')
        post['entertainmentLocation'] = loc[:128]
    return controleer(at, 'ExpenseItems', post, later=('expenseReportID',))


def _rapport(at, d: dict, res: dict, wie_naam: str) -> int:
    dag, tijd, bekend = _weekdag(at)
    datum = date.fromisoformat(str(d.get('date') or '')[:10] or date.today().isoformat())
    naam = f"Declaratie {wie_naam or res.get('name') or ''}: {(d.get('text') or '').splitlines()[0]}".strip()
    pogingen = [dag] + ([] if bekend else [x for x in (6, 4, 0) if x != dag])
    fout = None
    for wd in pogingen:
        body = controleer(at, 'ExpenseReports', {'name': naam[:100], 'submitterID': int(res['id']), 'weekEnding': _weekeinde(datum, wd, tijd)})
        try:
            rid = _post(at, ['ExpenseReports'], body)
            if wd != dag:
                _CACHE['week'] = (wd, tijd, True)
                log.info('Onkosten: weekeinde werkt op weekdag %s', wd)
            return rid
        except ApiFout as e:
            fout = e
            if not re.search(r'week', str(e), re.I):
                raise
            log.info('Onkosten: weekeinde %s geweigerd (%s)', body['weekEnding'], str(e)[:150])
    raise fout


def _bijlagen(at, rid: int, d: dict) -> tuple[int, list[str]]:
    from .h_declaratie import _graph
    from .clients import GB
    n, overgeslagen, totaal = 0, [], 0
    if not d.get('files'):
        return 0, []
    g, _site = _graph()
    for f in d['files']:
        if not f.get('item') or not f.get('drive'):
            continue
        if int(f.get('size') or 0) > MAX_BIJLAGE or totaal + int(f.get('size') or 0) > MAX_BIJLAGEN:
            overgeslagen.append(f.get('name') or 'bijlage')
            continue
        r = g.s.get(f"{GB}/drives/{f['drive']}/items/{f['item']}/content", headers={'Authorization': 'Bearer ' + g._token()}, timeout=120)
        if r.status_code >= 400:
            overgeslagen.append(f.get('name') or 'bijlage')
            continue
        totaal += len(r.content)
        body = {'id': 0, 'attachmentType': 'FILE_ATTACHMENT', 'fullPath': (f.get('name') or 'bon')[:255], 'publish': 1,
                'title': (f.get('name') or 'bon')[:255], 'data': base64.b64encode(r.content).decode()}
        try:
            _post(at, [f'ExpenseReports/{rid}/Attachments'], body)
            n += 1
        except ApiFout as e:
            log.info('Onkosten: bijlage %s niet bij rapport %s: %s', f.get('name'), rid, str(e)[:200])
            overgeslagen.append(f.get('name') or 'bijlage')
    return n, overgeslagen


def status_labels(at) -> dict:
    return {str(p['value']): p['label'] for p in _keuze(at, 'ExpenseReports', 'status')}


INGEDIEND = re.compile(r'await|approv|submit|paid|transfer|goedgekeurd|ingediend|betaald', re.I)


def naar_autotask(did: str, ex: dict | None = None, wie: str = '') -> dict:
    """Declaratie als onkostenpost in Autotask (zie bovenaan). Geeft de bijgewerkte declaratie; fout = ApiFout (en de fout staat bij
    de declaratie, zodat iedereen ziet wat er mis is)."""
    from . import h_autotask as A
    from .h_declaratie import _lees, _wijzig
    ex = ex or {}
    d = next((x for x in _lees(True) if x.get('id') == did), None)
    if not d:
        raise ApiFout('Declaratie niet gevonden.')
    s = dict(d.get('autotask') or {})
    if s.get('submitted'):
        return d
    if s.get('claim') and s['claim'] != wie and time.time() - float(s.get('claimAt') or 0) < CLAIM_SEC:
        raise ApiFout('Deze declaratie wordt op dit moment al naar Autotask gezet (door een collega). Probeer het over een paar minuten opnieuw.')

    def claim(x):
        st = dict(x.get('autotask') or {})
        if st.get('submitted'):
            return False
        st.update(claim=wie, claimAt=time.time())
        x['autotask'] = st
        for k in ('amount', 'category', 'payment', 'miles', 'origin', 'destination', 'location'):   # aanvullingen bij de declaratie bewaren
            if ex.get(k) not in (None, ''):
                x[k] = round(float(str(ex[k]).replace(',', '.')), 2) if k == 'amount' else ex[k]
    if _wijzig(did, claim) is None:
        return next((x for x in _lees(True) if x.get('id') == did), d)
    d = next((x for x in _lees(True) if x.get('id') == did), d)
    st = dict(d.get('autotask') or {})

    def bewaar(**kw):
        st.update(kw)
        _wijzig(did, lambda x: x.__setitem__('autotask', dict(st)))

    try:
        at = A._at()
        post = bouw_post(at, d, ex)   # eerst alles controleren: niets aanmaken als de post toch niet zou lukken
        vinger = json.dumps(post, sort_keys=True, default=str)   # zo is te zien of de post na een eerdere poging is aangepast
        res = _medewerker(at, d.get('by') or '')
        rid = st.get('reportId')
        if rid:   # eerdere poging: hetzelfde rapport hergebruiken (rapporten zijn niet te verwijderen)
            r = at.req('GET', f'ExpenseReports/{int(rid)}').get('item') or {}
            label = status_labels(at).get(str(r.get('status')), '')
            if r and st.get('itemId') and INGEDIEND.search(label):   # al ingediend of goedgekeurd (bijv. in Autotask zelf): klaar, geen tweede rapport
                bewaar(submitted=True, submitError=None, status=str(r.get('status') or ''), statusLabel=label, claim=None, error=None)
                return next((x for x in _lees(True) if x.get('id') == did), d)
            if not r or not re.search(r'progress|process|reject', label, re.I):
                rid = None
                st.update(itemId=None, attachmentsDone=False)   # nieuw rapport: ook de post en de bijlagen opnieuw
        if not rid:
            rid = _rapport(at, d, res, d.get('byName') or '')
            bewaar(reportId=rid, error=None)
        if not st.get('itemId'):
            iid = _post(at, ['ExpenseItems', f'ExpenseReports/{rid}/Items'], {**post, 'expenseReportID': rid})
            bewaar(itemId=iid, post=vinger)
        elif st.get('post') != vinger:   # de post staat er al, maar het bedrag of de soort is intussen aangepast
            wijz = {'id': int(st['itemId']), **{k: v for k, v in post.items() if v is not None}}
            try:
                try:
                    at.req('PATCH', 'ExpenseItems', wijz)
                except ApiFout as e:
                    if e.status not in (404, 405):
                        raise
                    at.req('PATCH', f'ExpenseReports/{rid}/Items', wijz)
            except ApiFout as e:
                raise ApiFout(f'De onkostenpost staat al in Autotask, maar de wijziging is niet overgenomen: {str(e)[:200]} Pas hem daar aan (rapport {rid}).', e.status) from None
            bewaar(post=vinger)
        if not st.get('attachmentsDone'):
            n, over = _bijlagen(at, rid, d)
            bewaar(attachments=n, skipped=over, attachmentsDone=True)
        try:
            at.req('PATCH', 'ExpenseReports', {'id': rid, 'submit': True})
            bewaar(submitted=True, submitError=None)
        except ApiFout as e:   # post staat erin; indienen kan de medewerker ook in Autotask
            log.info('Onkosten: rapport %s indienen: %s', rid, e)
            bewaar(submitError=str(e)[:200])
        try:
            r = at.req('GET', f'ExpenseReports/{rid}').get('item') or {}
            it = at.query('ExpenseItems', [{'op': 'eq', 'field': 'id', 'value': int(st['itemId'])}], ['id', 'internalCurrencyReimbursementAmount'], 1)
            bewaar(status=str(r.get('status') or ''), statusLabel=status_labels(at).get(str(r.get('status')), ''),
                   reimburse=(it[0].get('internalCurrencyReimbursementAmount') if it else None))
        except ApiFout:
            pass
        bewaar(claim=None, at=datetime.now().strftime('%d-%m-%Y %H:%M'), by=wie, error=None)
        log.info('Declaratie %s in Autotask: rapport %s, post %s, %s bijlage(n), ingediend: %s', did, rid, st.get('itemId'), st.get('attachments'), st.get('submitted'))
    except ApiFout as e:
        bewaar(claim=None, error=str(e)[:300], errorAt=datetime.now().strftime('%d-%m-%Y %H:%M'))
        log.info('Declaratie %s niet naar Autotask: %s', did, e)
        raise
    return next((x for x in _lees(True) if x.get('id') == did), d)


# ---------------------------------------------------------------- op de achtergrond: nieuwe declaraties doorzetten, status terughalen
_ACHTER = {'t': 0.0, 'status': 0.0}


def achtergrond(staat) -> None:
    """Vanuit de declaratie-lus (elke minuut). Doet alleen iets met een Autotask-koppeling."""
    from . import h_autotask as A
    from .h_declaratie import _lees, mijn_adres
    if A._sleutel() is None:
        return
    nu = time.time()
    if nu - _ACHTER['t'] >= 60:
        _ACHTER['t'] = nu
        wie = mijn_adres(staat)
        for d in _lees(True):
            s = d.get('autotask') or {}
            if (d.get('status') == 'open' and d.get('ts', 0) >= VANAF and not s.get('submitted') and not s.get('error') and not s.get('submitError')
                    and d.get('amount') not in (None, '') and not (s.get('claim') and nu - float(s.get('claimAt') or 0) < CLAIM_SEC)):
                try:
                    naar_autotask(d['id'], wie=wie)
                except ApiFout:
                    pass
    if nu - _ACHTER['status'] >= 600:
        _ACHTER['status'] = nu
        status_ophalen(staat)


def status_ophalen(staat) -> int:
    """Status van ingediende rapporten terughalen; Rejected = afgewezen, Paid/Transferred = afgehandeld (als de declaratie nog open is)."""
    from . import h_autotask as A
    from .h_declaratie import _lees, _mail_afgewezen, _wijzig
    lijst = [d for d in _lees(True) if (d.get('autotask') or {}).get('reportId') and not re.search(r'paid|transfer', str((d['autotask'] or {}).get('statusLabel') or ''), re.I)]
    if not lijst:
        return 0
    at = A._at()
    labels = status_labels(at)
    n = 0
    for i in range(0, len(lijst), 100):
        deel = lijst[i:i + 100]
        try:
            r = at.query('ExpenseReports', [{'op': 'in', 'field': 'id', 'value': [int(d['autotask']['reportId']) for d in deel]}], ['id', 'status', 'rejectionReason'], 100)
        except ApiFout as e:
            log.info('Onkosten: status ophalen: %s', e)
            return n
        per = {int(x['id']): x for x in r}
        for d in deel:
            x = per.get(int(d['autotask']['reportId']))
            if not x:
                continue
            label = labels.get(str(x.get('status')), '')
            if label == d['autotask'].get('statusLabel'):
                continue
            n += 1

            def zet(y, x=x, label=label):
                y['autotask'] = {**(y.get('autotask') or {}), 'status': str(x.get('status')), 'statusLabel': label}
                if y.get('status') != 'open':
                    return
                if re.search(r'reject', label, re.I):
                    y.update(status='afgewezen', doneBy='Autotask', doneAt=datetime.now().strftime('%d-%m-%Y %H:%M'), via='autotask',
                             reason=f"In Autotask afgewezen: {x.get('rejectionReason') or 'geen reden opgegeven'}")
                elif re.search(r'paid|transfer', label, re.I):
                    y.update(status='afgehandeld', doneBy='Autotask', doneAt=datetime.now().strftime('%d-%m-%Y %H:%M'), via='autotask', note=f'In Autotask: {label}')
            y = _wijzig(d['id'], zet)
            if y and y.get('via') == 'autotask' and y.get('status') == 'afgewezen' and d.get('status') == 'open':
                _mail_afgewezen(y)
    if n:
        log.info('Onkosten: status van %d declaratie(s) bijgewerkt uit Autotask', n)
    return n
