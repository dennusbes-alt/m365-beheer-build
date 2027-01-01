"""Begeleid opzeggen en minderen van Pax8-abonnementen (overal waar licenties staan) en het tabblad Ongebruikt (Pax8 naast Microsoft 365).

Opzegadvies per abonnement (`advies`): Microsoft (NCE) laat minderen/opzeggen alleen toe in de eerste 7 dagen na bestellen of verlengen.
Daarbuiten: opzeggen per einde termijn (tot dan betaalt de klant door) en minderen = een geplande verlaging die de app zelf uitvoert in
het 7-dagenvenster na de verlenging (gedeeld 'pax8-gepland'; uitgevoerd door elke open app met Pax8-inkooprechten, eens per 30 min).

Ongebruikt (`px.inkoop.ongebruikt`): per gekoppelde klant (centrale klantkoppeling) de Pax8-abonnementen naast Microsoft 365: niet
toegewezen, toegewezen aan uitgeschakelde accounts en accounts die meer dan 90 dagen niet hebben aangemeld. Achtergrondklus, 4 klanten
tegelijk, stil token (nooit een browserlogin).
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from datetime import date, datetime

from . import h_pax8 as P
from .clients import ApiFout
from .context import Ctx, api
from .h_afwijkingen import muteer
from .h_backup import GEDEELD
from .h_pax8contract import BEZET_SEC, _toch_melden, autotask_bedrijf, pak, verwerken
from .h_pax8inkoop import _alle_subs, _bedrijven_alle, _binnen_7_dagen, _eis, _fout, _ik, _logregel, _sub, _sub_vers, eis_beheer

log = logging.getLogger('m365beheer')
GEPLAND = 'pax8-gepland'
_UIT: dict = {'at': 0.0, 'busy': False}


def advies(s: dict) -> dict:
    """{now, date, reduceNow, reason, kind}: wanneer kan dit abonnement eraf (s = uitkomst van _sub of een regel van het klantenoverzicht)."""
    vandaag = date.today().isoformat()
    eind = str(s.get('commitmentEnd') or '')[:10]
    label = str(s.get('termLabel') or s.get('soort') or '')
    calc = ' (berekend, Pax8 gaf geen actuele einddatum)' if s.get('endEstimated') else ''
    if s.get('status') == 'PendingCancel' or s.get('endingOn'):
        return {'kind': 'gepland', 'now': False, 'date': str(s.get('endingOn') or s.get('cancelDate') or eind), 'reduceNow': False, 'reason': 'Al opgezegd: loopt af op ' + _nl(str(s.get('endingOn') or eind)) + '.'}
    if s.get('nceWindow'):
        return {'kind': 'venster', 'now': True, 'date': vandaag, 'reduceNow': True,
                'reason': 'Binnen 7 dagen na bestellen of verlengen: per direct opzeggen of minderen kan nog; Microsoft rekent dan naar rato.'}
    if s.get('endEstimated') and eind:   # Pax8 gaf geen einddatum: per direct proberen mag (Pax8 weigert als het niet mag), of per de berekende datum
        return {'kind': 'onzeker', 'now': True, 'date': eind, 'reduceNow': True,
                'reason': f"Pax8 geeft voor dit abonnement geen einddatum. Berekend uit de startdatum: {_nl(eind)}. Per direct opzeggen kan als Pax8 het toestaat; "
                          'na het doorgeven controleert de app in Pax8 wat er echt is vastgelegd.'}
    if not eind or eind <= vandaag:
        return {'kind': 'direct', 'now': True, 'date': vandaag, 'reduceNow': True,
                'reason': 'Geen lopende termijn bekend: per direct opzeggen of minderen (Pax8 meldt het als dat toch niet mag).'}
    if label == 'maand-maand':
        return {'kind': 'maand', 'now': False, 'date': eind, 'reduceNow': False,
                'reason': f"Maandlicentie: de lopende maand is betaald. Opzeggen gaat per einde van de maandtermijn ({_nl(eind)}){calc}."}
    return {'kind': 'jaar', 'now': False, 'date': eind, 'reduceNow': False,
            'reason': f"Jaarlicentie: vast tot {_nl(eind)}{calc} (Microsoft). Opzeggen kan per einde termijn; tot dan betaalt de klant door. "
                      'Minderen zet de app klaar en voert het uit direct na de verlenging.'}


def _nl(d: str) -> str:
    return '-'.join(reversed(str(d)[:10].split('-'))) if d else ''


def _gepland(vers: bool = False) -> list:
    try:
        return json.loads(GEDEELD.lees_raw(GEPLAND, 0 if vers else 120) or '[]')
    except ValueError:
        return []


@api('px.inkoop.advies')
def px_inkoop_advies(c: Ctx, b: dict) -> dict:
    """{ids: [...]}: actuele stand en opzegadvies per abonnement (vers uit Pax8)."""
    _eis(c)
    namen = {x['id']: x['name'] for x in _bedrijven_alle()}
    uit = []
    for sid in [str(x) for x in (b.get('ids') or [])][:60]:
        try:
            s = _sub(_sub_vers(sid), namen)
            uit.append({**s, 'advice': advies(s)})
        except ApiFout as e:
            uit.append({'id': sid, 'error': str(e)})
    plan = {x['id']: x for x in _gepland() if not x.get('done')}
    for s in uit:
        if s.get('id') in plan:
            s['planned'] = plan[s['id']]
    gebruik_erbij(c, uit)
    return {'subscriptions': uit, 'today': date.today().isoformat()}


def gebruik_erbij(c: Ctx, subs: list[dict]) -> None:
    """v2.122.5: per abonnement hoeveel er in Microsoft 365 van de klant in gebruik en vrij zijn (used/total/free), zodat je ziet welke
    licentie het meest gebruikt wordt (de klant weet dat vaak zelf niet). Lukt het niet (geen tenant, geen toegang), dan zonder."""
    from .h_licenties import _kern, _ms_licenties
    from .h_omgevingen import tenant_van
    per: dict = {}
    for s in subs:
        pid = s.get('companyId')
        if not pid or s.get('error'):
            continue
        if pid not in per:
            try:
                at_id, naam = autotask_bedrijf(str(pid))
                k = tenant_van(c.staat, at_id, naam or s.get('company') or '') if at_id is not None or naam else None
                m = _ms_licenties(c.staat, k['id']) if k and k.get('access') is not False else None
                per[pid] = {_kern(x['name']): x for x in (m or {}).get('skus') or []} if m else None
            except Exception as e:  # noqa: BLE001
                log.info('Pax8 opzeggen: gebruik in Microsoft 365 (%s): %s', s.get('company'), e)
                per[pid] = None
        skus = per[pid]
        if skus is None:
            continue
        sku = skus.get(_kern(s.get('product') or ''))
        if sku:
            s.update(used=sku.get('used'), total=sku.get('total'), free=sku.get('free'))
    rang = sorted([s for s in subs if s.get('used') is not None], key=lambda s: -(s['used'] or 0))
    for i, s in enumerate(rang):
        s['usageRank'] = i + 1


@api('px.inkoop.opzeg.uitvoeren')
def px_inkoop_opzeg_uitvoeren(c: Ctx, b: dict) -> dict:
    """{items: [{id, mode: 'opzeggen'|'minder', qty?, when: 'nu'|'einde'|'JJJJ-MM-DD'}], ticketId?, requestId?, confirm}: per abonnement uitvoeren.
    Minderen buiten het 7-dagenvenster = geplande verlaging (direct na de verlenging uitgevoerd door de app)."""
    from .h_pax8inkoop import _aanvraag_na, _aanvraag_vrij, px_inkoop_opzeggen, px_inkoop_wijzig
    _eis(c)
    eis_beheer(c)
    if not b.get('confirm'):
        raise ApiFout('Bevestig het opzeggen.')
    if b.get('requestId'):
        _aanvraag_vrij(str(b['requestId']))
    contracten = []
    tk = {'ticketId': b['ticketId']} if b.get('ticketId') else {}
    namen = {x['id']: x['name'] for x in _bedrijven_alle()}
    uit, wat = [], []
    for it in (b.get('items') or [])[:60]:
        sid = str(it.get('id') or '')
        try:
            s = _sub(_sub_vers(sid), namen)
            if it.get('mode') == 'minder' and int(it.get('qty') or 0) >= 1:
                n = int(it['qty'])
                if n >= s['qty']:
                    raise ApiFout(f"Nieuw aantal ({n}) is niet lager dan nu ({s['qty']}).")
                if advies(s)['reduceNow']:
                    r = px_inkoop_wijzig(c, {'id': sid, 'quantity': n, **tk})
                    contracten.append(r.get('contract') or '')
                    uit.append({'id': sid, 'ok': True, 'text': r.get('what') or f"{s['product']}: nu {n}."})
                else:
                    t = _plannen(c, s, n, b.get('ticketId'))
                    contracten.append('Contract: wordt aangepast zodra de verlaging in Pax8 ingaat.')
                    uit.append({'id': sid, 'ok': True, 'planned': True, 'text': t})
            else:
                wanneer = str(it.get('when') or ('nu' if advies(s)['now'] else 'einde'))
                r = px_inkoop_opzeggen(c, {'id': sid, 'when': wanneer, 'confirm': True, **tk})
                contracten.append(r.get('contract') or '')
                uit.append({'id': sid, 'ok': True, 'text': r.get('what') or 'Opgezegd.'})
            wat.append(uit[-1]['text'])
        except ApiFout as e:
            uit.append({'id': sid, 'ok': False, 'text': f"{it.get('product') or sid}: {e}"})
    if b.get('requestId') and wat:   # licentieaanvraag (-N): het contract is hier al geregeld, afronden doet het niet nog eens
        # lukte niet alles, dan blijft de aanvraag open voor de rest (anders stond hij op verwerkt)
        let_op = _aanvraag_na(c, str(b['requestId']), ' '.join(wat), ' '.join(x for x in contracten if x), any(not x['ok'] for x in uit))
        if let_op:
            uit.append({'id': '', 'ok': False, 'text': let_op})
    return {'results': uit, 'what': ' '.join(wat)}


def _plannen(c: Ctx, s: dict, n: int, ticket) -> str:
    naam, _ = _ik(c)
    eind = s.get('commitmentEnd') or ''

    def zet(lijst: list) -> None:
        if any(x['id'] == s['id'] and not x.get('done') and _bezet(x) for x in lijst):
            raise ApiFout('De app voert nu net een eerder klaargezette verlaging voor dit abonnement uit. Probeer het over een paar minuten opnieuw.')
        lijst[:] = [x for x in lijst if not (x['id'] == s['id'] and not x.get('done'))][-399:]
        lijst.append({'id': s['id'], 'key': uuid.uuid4().hex[:8], 'companyId': s['companyId'], 'company': s['company'], 'product': s['product'], 'from': s['qty'], 'to': n,
                      'due': eind, 'by': naam, 'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'ticketId': ticket or None})
    muteer(GEPLAND, zet, list)
    tekst = f"Pax8: {s['product']} bij {s['company']} van {s['qty']} naar {n} klaargezet; de app voert dit uit direct na de verlenging ({_nl(eind)})."
    _logregel(c, 'gepland', tekst, {'subscriptionId': s['id'], 'companyId': s['companyId'], 'company': s['company'], 'from': s['qty'], 'to': n, 'due': eind})
    return tekst


@api('px.inkoop.gepland')
def px_inkoop_gepland(c: Ctx, b: dict) -> dict:
    _eis(c)
    uitvoeren_achter()
    return {'planned': [x for x in _gepland() if not x.get('done') or b.get('all')]}


@api('px.inkoop.gepland.weg')
def px_inkoop_gepland_weg(c: Ctx, b: dict) -> dict:
    _eis(c)
    eis_beheer(c)

    def weg(lijst: list) -> None:
        x = next((x for x in lijst if x.get('key') == b.get('key')), None)
        if not x or x.get('done'):
            raise ApiFout('Deze verlaging staat niet meer klaar (al uitgevoerd of geannuleerd). Vernieuw de lijst.')
        if _bezet(x):
            raise ApiFout('De app geeft deze verlaging nu net door aan Pax8; annuleren kan niet meer. Vernieuw de lijst over een paar minuten.')
        lijst.remove(x)
    muteer(GEPLAND, weg, list)
    c.L('Geplande Pax8-verlaging geannuleerd.')
    return {}


def uitvoeren() -> int:
    """Geplande verlagingen uitvoeren zodra het abonnement in het 7-dagenvenster na de verlenging zit. Geeft het aantal uitgevoerd."""
    try:   # opzeggingen per einde termijn: de contractwijziging in Autotask op de opzegdatum
        from .h_pax8contract import gepland_uitvoeren
        gepland_uitvoeren()
    except Exception as e:   # noqa: BLE001
        log.info('Pax8-contract gepland: %s', e)
    open_ = [x for x in _gepland() if not x.get('done')]
    vandaag = date.today().isoformat()
    klaar = 0
    for x in open_:
        if x.get('due') and _dag_na(x['due']) > vandaag:   # Pax8: pas na het einde van de termijn (+ ~24 uur) verlagen
            continue
        mijn = False
        try:
            ruw = _sub_vers(x['id'])
            if str(ruw.get('status')) in ('Cancelled', 'Converted'):
                _markeer(x['key'], 'abonnement bestaat niet meer')
                continue
            if not _binnen_7_dagen(ruw):
                continue
            stand = pak(GEPLAND, x['key'])
            if stand == 'nee':   # al gedaan, geannuleerd of een collega is bezig
                continue
            mijn = True
            ruw = _sub_vers(x['id'])   # opnieuw: een collega kan net klaar zijn
            if int(float(ruw.get('quantity') or 0)) <= int(x['to']):
                twijfel = stand == 'onderbroken' or x.get('lastTry')   # misschien ging het aantal eerder wel naar Pax8, maar het contract niet mee
                if twijfel:
                    _toch_melden(*autotask_bedrijf(str(ruw.get('companyId') or x.get('companyId') or '')), [{'productId': ruw.get('productId'), 'productName': ruw.get('productName') or x.get('product'),
                                 'term': P.sub_termijn(ruw), 'delta': int(x['to']) - int(x.get('from') or 0)}], {'ticketId': x.get('ticketId')}, x.get('by') or '', 'pax8-gepland', 'verlaging eerder onderbroken')
                _markeer(x['key'], f"al {int(float(ruw.get('quantity') or 0))} in Pax8, niets te doen" + ('; controleer het contract in Autotask' if twijfel else ''))
                continue
            P._req('PUT', f"/subscriptions/{x['id']}", body={'quantity': int(x['to'])})   # noqa: SLF001
            try:
                na = _sub_vers(x['id'])
            except ApiFout:   # Pax8 nam de wijziging aan; alleen nalezen lukt even niet
                na = {}
            if na and int(float(na.get('quantity') or 0)) != int(x['to']):
                raise ApiFout(f"Pax8 toont na het doorgeven {na.get('quantity')} i.p.v. {x['to']}")
            contract = verwerken(str(ruw.get('companyId') or x.get('companyId') or ''), [{'productId': ruw.get('productId'), 'productName': ruw.get('productName') or x.get('product'),
                                                                                         'term': P.sub_termijn(ruw), 'delta': int(x['to']) - int(float(ruw.get('quantity') or x.get('from') or 0))}],
                                 {'ticketId': x.get('ticketId')} if x.get('ticketId') else None, door=x.get('by') or '', bron='pax8-gepland')
            _markeer(x['key'], f"uitgevoerd {datetime.now().strftime('%d-%m-%Y %H:%M')}" + (f'. {contract}' if contract else ''))
            log.info('Pax8: geplande verlaging uitgevoerd (%s naar %s)', x.get('product'), x.get('to'))
            klaar += 1
        except Exception as e:   # noqa: BLE001
            log.info('Pax8: geplande verlaging nog niet gelukt: %s', _fout(e) if isinstance(e, ApiFout) else e)
            _poging(x['key'], _fout(e) if isinstance(e, ApiFout) else str(e), mijn)
    try:
        from .h_pax8inkoop import opzeggingen_nacontroleren
        opzeggingen_nacontroleren()
    except Exception as e:   # noqa: BLE001
        log.info('Pax8-opzeggingen nacontroleren: %s', e)
    return klaar


def _dag_na(d: str) -> str:
    from datetime import timedelta
    try:
        return (date.fromisoformat(d[:10]) + timedelta(days=1)).isoformat()
    except ValueError:
        return d


def _bezet(x: dict) -> bool:
    return bool(x.get('busy')) and time.time() - float(x['busy']) < BEZET_SEC


def _poging(key: str, fout: str, los: bool = False) -> None:
    def zet(lijst: list) -> None:
        for x in lijst:
            if x.get('key') == key:
                x['lastTry'], x['lastError'] = datetime.now().strftime('%Y-%m-%d %H:%M'), fout[:200]
                if los:
                    x.pop('busy', None)
    muteer(GEPLAND, zet, list)


def _stand_verlaging(x: dict) -> dict:
    """wacht (voor de verlenging) / nu (in het venster: de app voert het uit) / te-laat (venster voorbij, niet gelukt)."""
    from datetime import timedelta
    vandaag = date.today()
    try:
        due = date.fromisoformat(str(x.get('due'))[:10])
    except ValueError:
        return {'state': 'onbekend', 'from': '', 'until': ''}
    van, tot = due + timedelta(days=1), due + timedelta(days=7)
    st = 'wacht' if vandaag < van else 'nu' if vandaag <= tot else 'te-laat'
    return {'state': st, 'from': van.isoformat(), 'until': tot.isoformat()}


@api('px.inkoop.toekomst')
def px_inkoop_toekomst(c: Ctx, b: dict) -> dict:
    """Alles wat nog gaat gebeuren: lopen af (opgezegd, nog actief, volgens Pax8), klaargezette verlagingen (de app voert ze uit na de
    verlenging) en contractwijzigingen op een datum. Met per opzegging of Pax8 het bevestigde."""
    _eis(c)
    from .h_pax8inkoop import OPZEG_SLEUTEL
    uitvoeren_achter()
    namen = {x['id']: x['name'] for x in _bedrijven_alle()}
    try:
        via_app = json.loads(GEDEELD.lees_raw(OPZEG_SLEUTEL, 60) or '[]')
    except ValueError:
        via_app = []
    app_per_id = {}
    for x in via_app:
        app_per_id[str(x.get('id'))] = x
    lopen_af = []
    for ruw in _alle_subs(bool(b.get('fresh'))):
        s = _sub(ruw, namen)
        if not s.get('endingOn'):
            continue
        a = app_per_id.get(str(s['id'])) or {}
        lopen_af.append({**s, 'by': a.get('by') or '', 'ticketId': a.get('ticketId'), 'viaApp': bool(a)})
    lopen_af.sort(key=lambda s: s['endingOn'])
    gezien = {str(s['id']) for s in lopen_af}
    vandaag = date.today().isoformat()
    onbevestigd = [x for x in via_app if not x.get('confirmed') and str(x.get('id')) not in gezien and (x.get('date') or '') >= vandaag]
    verlagingen = [{**x, **_stand_verlaging(x)} for x in _gepland() if not x.get('done')]
    verlagingen.sort(key=lambda x: str(x.get('due')))
    try:
        from .h_pax8contract import _gepland as contract_gepland
        contract = [x for x in contract_gepland() if not x.get('done')]
    except Exception:   # noqa: BLE001
        contract = []
    return {'ending': lopen_af, 'unconfirmed': onbevestigd, 'reductions': verlagingen, 'contract': contract, 'today': vandaag}


def _markeer(key: str, uitkomst: str) -> None:
    def zet(lijst: list) -> None:
        for x in lijst:
            if x.get('key') == key:
                x['done'], x['result'] = True, uitkomst
                x.pop('busy', None)
    muteer(GEPLAND, zet, list)


def uitvoeren_achter() -> None:
    if _UIT['busy'] or time.time() - _UIT['at'] < 1800:
        return
    _UIT.update(busy=True, at=time.time())

    def doe():
        try:
            uitvoeren()
        except Exception as e:   # noqa: BLE001
            log.info('Pax8 geplande verlagingen: %s', e)
        finally:
            _UIT['busy'] = False
    threading.Thread(target=doe, daemon=True, name='pax8-gepland').start()


# ---------------------------------------------------------------- Ongebruikt: Pax8 naast Microsoft 365
_ONG: dict = {'busy': False, 'at': '', 'data': None, 'step': '', 'done': 0, 'total': 0}


def _ongebruikt_klus(staat) -> None:
    from .clients import Draden, achtergrond
    from .h_administratie import klant_overzicht
    from .h_koppel import klant
    from .h_licenties import zelfde_licentie
    try:
        with achtergrond():
            namen = {x['id']: x['name'] for x in _bedrijven_alle()}
            subs = [_sub(x, namen) for x in _alle_subs(False)]
            subs = [s for s in subs if s['status'] not in ('Cancelled', 'Converted') and s['qty'] > 0]
            per_bedrijf: dict = {}
            for s in subs:
                per_bedrijf.setdefault(s['companyId'], []).append(s)
            klanten = []
            for pid, l in per_bedrijf.items():
                k = klant(staat, None, '', pid, namen.get(pid, ''))
                klanten.append((pid, l, k))
            _ONG.update(total=len(klanten), done=0, step='Microsoft 365 per klant lezen...')
            from .h_koppel import _m365
            m365 = {x['id']: x for x in _m365(staat)}
            rijen, zonder = [], []

            def een(item):
                pid, l, k = item
                tid = k.get('tid')
                t = m365.get(tid) if tid else None
                if not t or t.get('access') is False:
                    _ONG['done'] += 1
                    zonder.append({'pax8Id': pid, 'company': namen.get(pid, ''), 'companyId': k.get('companyId'),
                                   'reason': 'geen Microsoft 365-koppeling' if not tid else 'geen GDAP-toegang'})
                    return
                try:
                    ov = klant_overzicht(staat.auth, tid, t.get('name') or '')
                except Exception as e:   # noqa: BLE001
                    zonder.append({'pax8Id': pid, 'company': namen.get(pid, ''), 'companyId': k.get('companyId'), 'reason': f'Microsoft 365 niet te lezen: {str(e)[:100]}'})
                    return
                finally:
                    _ONG['done'] += 1
                skus = ov.get('skus') or ov.get('licenses') or []
                # meerdere abonnementen op dezelfde licentie (bijv. maand-maand en jaar): het overschot een keer verdelen,
                # eerst over wat het eerst kan (per direct, daarna de vroegste einddatum)
                over: dict = {}
                for s in sorted(l, key=lambda s: (not advies(s)['now'], advies(s)['date'] or '9999')):
                    sku = next((x for x in skus if zelfde_licentie(s['product'], x.get('name') or '')), None)
                    if not sku:
                        continue
                    gebr = sku.get('users') or []
                    uit = [u for u in gebr if u.get('use') == 'uit']
                    oud = [u for u in gebr if u.get('use') == 'ongebruikt']
                    vrij = max(0, int(sku.get('free') or 0))
                    sleutel = sku.get('sku') or sku.get('name')
                    if sleutel not in over:
                        over[sleutel] = vrij + len(uit) + len(oud)
                    weg = min(over[sleutel], s['qty'])
                    if weg <= 0:
                        continue
                    over[sleutel] -= weg
                    per_stuk = (s['monthCost'] or 0) / s['qty'] if s.get('monthCost') is not None and s['qty'] else None
                    adv = advies(s)
                    rijen.append({'id': s['id'], 'pax8Id': pid, 'company': s['company'], 'companyId': k.get('companyId'), 'tid': tid, 'tenant': t.get('name') or '',
                                  'product': s['product'], 'termLabel': s['termLabel'], 'qty': s['qty'], 'msTotal': sku.get('bought'), 'msUsed': sku.get('assigned'),
                                  'free': vrij, 'disabled': len(uit), 'inactive': len(oud), 'removable': weg,
                                  'users': [{'name': u.get('name') or u.get('upn') or '', 'upn': u.get('upn') or '', 'use': u.get('use'), 'last': u.get('last') or u.get('lastSignIn') or ''}
                                            for u in uit + oud][:50],
                                  'monthCost': s.get('monthCost'), 'saving': round(per_stuk * weg, 2) if per_stuk is not None else None,
                                  'commitmentEnd': s.get('commitmentEnd'), 'nceWindow': s.get('nceWindow'), 'status': s['status'], 'advice': adv})
            with Draden(max_workers=4) as ex:
                list(ex.map(een, klanten))
            rijen.sort(key=lambda r: (-(r['saving'] or 0), r['company'].lower()))
            _ONG['data'] = {'rows': rijen, 'without': sorted(zonder, key=lambda x: x['company'].lower()), 'at': datetime.now().strftime('%d-%m-%Y %H:%M')}
            _ONG['step'] = ''
    except Exception as e:   # noqa: BLE001
        log.info('Pax8 ongebruikt: %s', e)
        _ONG['step'] = f'Fout: {str(e)[:200]}'
    finally:
        _ONG['busy'] = False
        _ONG['at'] = datetime.now().strftime('%H:%M')


@api('px.inkoop.ongebruikt')
def px_inkoop_ongebruikt(c: Ctx, b: dict) -> dict:
    """{start?}: stand van de vergelijking Pax8 <-> Microsoft 365 (start de klus bij `start` of als er nog niets is; na een fout alleen bij `start`)."""
    _eis(c)
    from .h_koppel import _vul
    _vul(c)
    if (b.get('start') or (_ONG['data'] is None and not _ONG['step'].startswith('Fout'))) and not _ONG['busy']:
        _ONG.update(busy=True, step='Pax8-abonnementen ophalen...', done=0, total=0)
        threading.Thread(target=_ongebruikt_klus, args=(c.staat,), daemon=True, name='pax8-ongebruikt').start()
    return {'busy': _ONG['busy'], 'step': _ONG['step'], 'done': _ONG['done'], 'total': _ONG['total'], 'data': _ONG['data']}
