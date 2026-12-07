"""Management (v2.121.11): waar verdienen we aan en waar geven we het aan uit, plus een volledige salesrapportage.

Rekent op dezelfde gegevens als h_mgcijfers (`ophalen`, alleen lezen uit Autotask; de testmodus vervangt alleen `ophalen`).

Omzetstromen (`stromen`):
- producten: Ticket-/ProjectCharges (aantal x verkoop) tegenover de inkoop (aantal x kostprijs), per product en leverancier.
- fullservice: terugkerende contracteenheden op Full Service-contracten (naam 'Full Service', een Service Bundle erop of het
  standaardcontract van soort Recurring Service) tegenover de inkoop van die diensten, plus de uren binnen die contracten (kostprijs).
- abonnementen: overige terugkerende eenheden (licenties, losse diensten, 'Diensten - klant').
- uren: facturabele uren buiten contracten / Time & Materials (uren x tarief) tegenover de uren x kostprijs.
- vast: vaste-prijsmijlpalen en blokuren tegenover de uren op die contracten.
- nietdoorbelast: niet-facturabele klanturen buiten contracten (alleen kosten), intern: uren zonder klant (alleen kosten).
Brutomarge = omzet - inkoop; netto (dekking) = brutomarge - uren x kostprijs (alleen als de kostprijs is ingesteld).
Uitgaven per leverancier: inkoop van producten (ProductVendors) en diensten (Services.vendorCompanyID / eenheid.vendorCompanyID).

Sales (`sales`): alle kansen (open nu, gesloten in de periode, aangemaakt in de periode) met fase, bron, eigenaar, doorlooptijd,
gewogen waarde, prognose per maand (verwachte sluitdatum x kans), per verkoper/fase/bron/klant, nieuwe of bestaande klant,
offerte- en processtand (h_kansstand).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from .h_mgcijfers import MAANDEN, _d, _f, _maand_grenzen, _maanden, _med, _pct, _soort_contract

STROMEN = [('producten', 'Producten'), ('fullservice', 'Full Service'), ('abonnementen', 'Losse abonnementen'), ('uren', 'Uurtje factuurtje'),
           ('vast', 'Vaste prijs en blokuren'), ('nietdoorbelast', 'Niet doorbelaste klanturen'), ('intern', 'Interne uren')]
NAAM = dict(STROMEN)


def _r(x, n=0):
    return round(x, n) if x is not None else None


def stromen(r: dict, van: date, tot: date, inst: dict) -> dict:
    i, intern = r['i'], r['intern']
    L1, L2 = set(i.get('l1') or []) | set(i.get('l1Leads') or []), set(i.get('l2') or [])
    t1, t2 = _f(i.get('tariefL1')) or 75.0, _f(i.get('tariefL2')) or 127.5
    kost_alg = _f(inst.get('kostUur'))
    heeft_kost = bool(kost_alg or inst.get('kostPer'))
    kost = lambda rid: _f((inst.get('kostPer') or {}).get(str(rid))) or kost_alg  # noqa: E731
    in_p = lambda v: (dd := _d(v)) is not None and van <= dd < tot  # noqa: E731
    mkey = lambda d: f'{d.year}-{d.month:02d}'  # noqa: E731
    bedrijven, res = r['bedrijven'], r['res']
    prod_info, dienst_info, bundel_info = r.get('producten') or {}, r.get('diensten') or {}, r.get('bundels') or {}
    lev_naam = r.get('leveranciers') or {}
    cnaam = lambda cid: (bedrijven.get(cid) or {}).get('companyName') or f'Bedrijf {cid}'  # noqa: E731

    def tarief(x):
        rid = x.get('resourceID')
        return t1 if rid in L1 else t2 if rid in L2 else (r['rollen'].get(x.get('roleID')) or t1)

    # ---- soort per contract: Full Service of los abonnement (terugkerend), T&M, vast/blok
    bundel_op = {u.get('contractID') for u in r['eenheden'] if u.get('serviceBundleID')}
    soort: dict = {}
    for kid, k in r['contracten'].items():
        s = _soort_contract(r['contractsoort'].get(str(k.get('contractType')), ''))
        if s == 'terugkerend':
            naam = str(k.get('contractName') or '').lower()
            s = 'fullservice' if ('full service' in naam or kid in bundel_op or (k.get('isDefaultContract') and not naam.startswith('diensten'))) else 'abonnementen'
        elif s in ('vast', 'blok'):
            s = 'vast'
        else:
            s = 'uren'
        soort[kid] = s

    maanden = _maanden(van, tot)
    leeg = lambda: {'rev': 0.0, 'cost': 0.0, 'labor': 0.0, 'hours': 0.0}  # noqa: E731
    S = {k: leeg() for k, _ in STROMEN}
    PM = {f'{j}-{m:02d}': {k: leeg() for k, _ in STROMEN} for j, m in maanden}
    K: dict = {}            # klant -> stroom -> bedragen
    PR: dict = {}           # product -> ...
    DI: dict = {}           # dienst/bundel -> ...
    LV: dict = {}           # leverancier -> ...
    MW: dict = {}           # medewerker -> uren per stroom
    regels: list = []       # productregels (verkoop)
    zonder_inkoop: dict = {}

    def kl(cid):
        return K.setdefault(cid, {k: leeg() for k, _ in STROMEN})

    def boek(stroom, cid, maand, rev=0.0, cost=0.0, labor=0.0, hours=0.0):
        for doel in (S[stroom], PM[maand][stroom]) + ((kl(cid)[stroom],) if cid is not None else ()):
            doel['rev'] += rev
            doel['cost'] += cost
            doel['labor'] += labor
            doel['hours'] += hours

    def lev(vid, naam, bedrag, soort_):
        key = vid or f'?{soort_}'
        x = LV.setdefault(key, {'id': vid, 'name': (lev_naam.get(vid) if vid else '') or ('Onbekende leverancier' if not vid else f'Leverancier {vid}'),
                                'products': 0.0, 'services': 0.0, 'items': set(), 'customers': set()})
        x['products' if soort_ == 'p' else 'services'] += bedrag
        x['items'].add(naam)
        return x

    # ---- uren
    for x in r['tijd']:
        if not in_p(x.get('dateWorked')):
            continue
        h, rid = _f(x.get('hoursWorked')), x.get('resourceID')
        t = r['tickets'].get(x.get('ticketID')) or {}
        if x.get('ticketID'):
            cid = t.get('companyID')
        else:
            p = r['projecten'].get((r['taken'].get(x.get('taskID')) or {}).get('projectID'))
            cid = p.get('companyID') if p else None
        mk = mkey(_d(x.get('dateWorked')))
        lab = h * kost(rid)
        m = MW.setdefault(rid, {k: 0.0 for k, _ in STROMEN} | {'rev': 0.0})
        if cid is None or cid == intern:
            boek('intern', None, mk, labor=lab, hours=h)
            m['intern'] += h
            continue
        con = x.get('contractID') or t.get('contractID')
        st = soort.get(con, 'uren')
        if st == 'uren':
            if x.get('isNonBillable'):
                boek('nietdoorbelast', cid, mk, labor=lab, hours=h)
                m['nietdoorbelast'] += h
            else:
                bill = _f(x.get('hoursToBill')) if x.get('hoursToBill') is not None else h
                w = bill * tarief(x)
                boek('uren', cid, mk, rev=w, labor=lab, hours=h)
                m['uren'] += h
                m['rev'] += w
        else:
            boek(st, cid, mk, labor=lab, hours=h)
            m[st] += h

    # ---- producten
    for x in r['charges']:
        if not in_p(x.get('datePurchased')) or x.get('isBillableToCompany') is False:
            continue
        cid = (r['tickets'].get(x.get('ticketID')) or {}).get('companyID') if x['kind'] == 'ticket' else (r['projecten'].get(x.get('projectID')) or {}).get('companyID')
        if cid is None or cid == intern:
            continue
        n = _f(x.get('unitQuantity')) or 1
        rev, cost = n * _f(x.get('unitPrice')), n * _f(x.get('unitCost'))
        dd = _d(x.get('datePurchased'))
        boek('producten', cid, mkey(dd), rev=rev, cost=cost)
        info = prod_info.get(x.get('productID')) or {}
        naam = info.get('name') or x.get('name') or 'Product'
        key = x.get('productID') or naam
        p = PR.setdefault(key, {'id': x.get('productID'), 'name': naam, 'brand': info.get('brand') or '', 'vendor': info.get('vendor'), 'qty': 0.0,
                                'rev': 0.0, 'cost': 0.0, 'customers': set(), 'lines': 0, 'below': 0})
        p['qty'] += n
        p['rev'] += rev
        p['cost'] += cost
        p['customers'].add(cid)
        p['lines'] += 1
        onder = cost > 0 and rev <= cost
        p['below'] += onder
        if not cost and rev:
            zonder_inkoop[naam] = zonder_inkoop.get(naam, 0) + rev
        v = lev(info.get('vendor'), naam, cost, 'p')
        v['customers'].add(cid)
        regels.append({'date': dd.isoformat(), 'customerId': cid, 'customer': cnaam(cid), 'product': naam, 'vendor': v['name'], 'qty': n,
                       'price': round(_f(x.get('unitPrice')), 2), 'cost': round(_f(x.get('unitCost')), 2), 'revenue': round(rev, 2),
                       'gross': round(rev - cost, 2), 'grossPct': _pct(rev - cost, rev), 'below': onder, 'noCost': not cost and bool(rev)})

    # ---- vaste prijs en blokuren
    for x in r['mijlpalen']:
        if in_p(x.get('dateDue')):
            cid = (r['contracten'].get(x.get('contractID')) or {}).get('companyID')
            if cid is not None and cid != intern:
                boek('vast', cid, mkey(_d(x.get('dateDue'))), rev=_f(x.get('amount')))
    for x in r.get('blokken') or []:
        if in_p(x.get('datePurchased')):
            cid = (r['contracten'].get(x.get('contractID')) or {}).get('companyID')
            if cid is not None and cid != intern:
                boek('vast', cid, mkey(_d(x.get('datePurchased'))), rev=_f(x.get('hours')) * _f(x.get('hourlyRate')))

    # ---- terugkerend (naar rato per maand) en MRR
    vandaag = date.today()
    mrr = {'fullservice': 0.0, 'abonnementen': 0.0}
    mrr_kost = {'fullservice': 0.0, 'abonnementen': 0.0}
    for u in r['eenheden']:
        kd = r['contracten'].get(u.get('contractID')) or {}
        cid = kd.get('companyID')
        if cid is None or cid == intern:
            continue
        st = soort.get(u.get('contractID'))
        st = st if st in ('fullservice', 'abonnementen') else 'abonnementen'
        s, e = _d(u.get('startDate')) or date(2000, 1, 1), (_d(u.get('endDate')) or date(2999, 1, 1)) + timedelta(days=1)
        n = _f(u.get('units'))
        prijs, kostp = n * _f(u.get('price')), n * _f(u.get('cost'))
        if u.get('serviceBundleID'):
            naam, vid, srt = (bundel_info.get(u['serviceBundleID']) or {}).get('name') or f"Pakket {u['serviceBundleID']}", u.get('vendorCompanyID'), 'Pakket (bundel)'
        else:
            di = dienst_info.get(u.get('serviceID')) or {}
            naam, vid, srt = di.get('name') or f"Dienst {u.get('serviceID')}", u.get('vendorCompanyID') or di.get('vendor'), 'Dienst'
        totaal_rev = totaal_cost = 0.0
        for j, m_ in maanden:
            a, b_ = _maand_grenzen(j, m_)
            lo, hi = max(a, van, s), min(b_, tot, e)
            if hi <= lo:
                continue
            deel = (hi - lo).days / (b_ - a).days
            boek(st, cid, f'{j}-{m_:02d}', rev=prijs * deel, cost=kostp * deel)
            totaal_rev += prijs * deel
            totaal_cost += kostp * deel
        nu_loopt = s <= vandaag < e
        if nu_loopt:
            mrr[st] += prijs
            mrr_kost[st] += kostp
        if not totaal_rev and not totaal_cost and not nu_loopt:
            continue
        d = DI.setdefault((st, naam), {'name': naam, 'stream': st, 'kind': srt, 'vendor': None, 'rev': 0.0, 'cost': 0.0, 'customers': set(), 'units': 0.0,
                                       'mrr': 0.0, 'mrrCost': 0.0})
        d['rev'] += totaal_rev
        d['cost'] += totaal_cost
        d['customers'].add(cid)
        if nu_loopt:
            d['units'] += n
            d['mrr'] += prijs
            d['mrrCost'] += kostp
        if vid:
            d['vendor'] = vid
        if totaal_cost:
            lev(vid, naam, totaal_cost, 's')['customers'].add(cid)
        if totaal_rev and not totaal_cost:
            zonder_inkoop[naam] = zonder_inkoop.get(naam, 0) + totaal_rev

    # ---- afronden
    def maak(x: dict, extra: dict | None = None) -> dict:
        bruto = x['rev'] - x['cost']
        netto = bruto - x['labor'] if heeft_kost else None
        return {'revenue': round(x['rev']), 'purchase': round(x['cost']), 'gross': round(bruto), 'grossPct': _pct(bruto, x['rev']),
                'labor': round(x['labor']) if heeft_kost else None, 'net': _r(netto), 'netPct': _pct(netto, x['rev']) if netto is not None else None,
                'hours': round(x['hours'], 1), 'perHour': round(x['rev'] / x['hours'], 2) if x['hours'] else None, **(extra or {})}

    stroomlijst = []
    for k, label in STROMEN:
        n_klanten = sum(1 for v in K.values() if v[k]['rev'] or v[k]['hours'])
        stroomlijst.append({'key': k, 'label': label, **maak(S[k]), 'customers': n_klanten,
                            'mrr': round(mrr[k]) if k in mrr else None, 'mrrGross': round(mrr[k] - mrr_kost[k]) if k in mrr else None})
    tot_rev = sum(S[k]['rev'] for k in S)
    for x in stroomlijst:
        x['share'] = _pct(x['revenue'], tot_rev)

    klanten = []
    for cid, v in K.items():
        rij = {'id': cid, 'name': cnaam(cid)}
        som = leeg()
        for k, _ in STROMEN:
            for veld in ('rev', 'cost', 'labor', 'hours'):
                som[veld] += v[k][veld]
            rij[f'{k}Rev'] = round(v[k]['rev'])
            rij[f'{k}Gross'] = round(v[k]['rev'] - v[k]['cost'])
            rij[f'{k}Net'] = round(v[k]['rev'] - v[k]['cost'] - v[k]['labor']) if heeft_kost else None
        hoofd = max((k for k, _ in STROMEN[:5]), key=lambda k: v[k]['rev'])
        rij.update(maak(som), main=NAAM[hoofd] if v[hoofd]['rev'] else 'Alleen kosten', mainKey=hoofd if v[hoofd]['rev'] else '')
        klanten.append(rij)
    klanten.sort(key=lambda x: -x['revenue'])

    producten = sorted(({'id': p['id'], 'name': p['name'], 'brand': p['brand'], 'vendor': (lev_naam.get(p['vendor']) if p['vendor'] else '') or 'Onbekend',
                         'qty': round(p['qty'], 2), 'customers': len(p['customers']), 'lines': p['lines'], 'below': p['below'],
                         'avgPrice': round(p['rev'] / p['qty'], 2) if p['qty'] else None, 'avgCost': round(p['cost'] / p['qty'], 2) if p['qty'] else None,
                         **maak({'rev': p['rev'], 'cost': p['cost'], 'labor': 0.0, 'hours': 0.0})} for p in PR.values()), key=lambda x: -x['gross'])
    diensten = sorted(({'name': d['name'], 'stream': d['stream'], 'streamLabel': NAAM[d['stream']], 'kind': d['kind'],
                        'vendor': (lev_naam.get(d['vendor']) if d['vendor'] else '') or 'Onbekend', 'customers': len(d['customers']),
                        'units': round(d['units'], 2), 'mrr': round(d['mrr']), 'mrrGross': round(d['mrr'] - d['mrrCost']),
                        **maak({'rev': d['rev'], 'cost': d['cost'], 'labor': 0.0, 'hours': 0.0})} for d in DI.values()), key=lambda x: -x['revenue'])
    personeel = sum(S[k]['labor'] for k in S)
    leveranciers = sorted(({'id': v['id'], 'name': v['name'], 'products': round(v['products']), 'services': round(v['services']),
                            'total': round(v['products'] + v['services']), 'items': len(v['items']), 'customers': len(v['customers']),
                            'topItems': sorted(v['items'])[:6]} for v in LV.values() if v['products'] or v['services']), key=lambda x: -x['total'])
    uitgaven_tot = sum(x['total'] for x in leveranciers) + (personeel if heeft_kost else 0)
    for x in leveranciers:
        x['share'] = _pct(x['total'], uitgaven_tot)
    maandlijst = []
    for j, m_ in maanden:
        x = PM[f'{j}-{m_:02d}']
        rij = {'key': f'{j}-{m_:02d}', 'label': f'{MAANDEN[m_ - 1]} {str(j)[2:]}'}
        rev = cost = lab = 0.0
        for k, _ in STROMEN:
            rij[f'{k}Rev'] = round(x[k]['rev'])
            rij[f'{k}Gross'] = round(x[k]['rev'] - x[k]['cost'])
            rev += x[k]['rev']
            cost += x[k]['cost']
            lab += x[k]['labor']
        rij.update(revenue=round(rev), purchase=round(cost), gross=round(rev - cost), labor=round(lab) if heeft_kost else None,
                   net=round(rev - cost - lab) if heeft_kost else None, grossPct=_pct(rev - cost, rev))
        maandlijst.append(rij)
    medewerkers = []
    for rid, m in MW.items():
        if not any(m[k] for k, _ in STROMEN):
            continue
        h = sum(m[k] for k, _ in STROMEN)
        medewerkers.append({'id': rid, 'name': (res.get(rid) or {}).get('name') or f'#{rid}', 'hours': round(h, 1),
                            **{k: round(m[k], 1) for k, _ in STROMEN}, 'revenue': round(m['rev']), 'cost': round(h * kost(rid)) if heeft_kost else None,
                            'billablePct': _pct(m['uren'], h)})
    medewerkers.sort(key=lambda x: -x['hours'])

    # ---- inzichten in gewone taal
    inz = []
    def zeg(niveau, tekst, tab=None):
        inz.append({'level': niveau, 'text': tekst, 'tab': tab})
    beste = sorted((x for x in stroomlijst if x['revenue']), key=lambda x: -(x['net'] if x['net'] is not None else x['gross']))
    if beste:
        b = beste[0]
        zeg('info', f"Meeste {'netto ' if b['net'] is not None else ''}marge: {b['label']} ({_eur(b['net'] if b['net'] is not None else b['gross'])}, "
                    f"{b['netPct'] if b['netPct'] is not None else b['grossPct']}% van de omzet).")
    for x in stroomlijst:
        if x['net'] is not None and x['revenue'] and x['net'] < 0:
            zeg('err', f"{x['label']} kost meer dan het oplevert: {_eur(x['net'])} na inkoop en uren.", x['key'])
    fs = S['fullservice']
    if fs['hours'] and fs['rev']:
        uren_ph = _eur(S['uren']['rev'] / S['uren']['hours']) if S['uren']['hours'] else '-'
        zeg('info', f"Full Service levert {_eur(fs['rev'] / fs['hours'])} omzet per gewerkt uur op; uurtje factuurtje {uren_ph} per uur.")
    verlies = [k for k in klanten if k['net'] is not None and k['net'] < 0 and k['revenue']]
    if verlies:
        zeg('warn', f"{len(verlies)} klant(en) kosten meer dan ze opleveren (na inkoop en uren), samen {_eur(sum(k['net'] for k in verlies))}. "
                    f"Grootste: {', '.join(k['name'] for k in sorted(verlies, key=lambda k: k['net'])[:3])}.", 'klanten')
    onder = [x for x in regels if x['below']]
    if onder:
        zeg('warn', f"{len(onder)} productregel(s) verkocht voor of onder de inkoopprijs ({_eur(sum(x['gross'] for x in onder))}).", 'producten')
    if zonder_inkoop:
        zeg('warn', f"Bij {len(zonder_inkoop)} product(en)/dienst(en) staat geen inkoopprijs ({_eur(sum(zonder_inkoop.values()))} omzet): de marge lijkt daar te hoog.",
            'producten')
    nb = S['nietdoorbelast']
    if nb['hours']:
        prijs = f" (kostprijs {_eur(nb['labor'])})" if heeft_kost else ''
        zeg('warn', f"{round(nb['hours'])} uur klantwerk buiten contracten is niet facturabel geboekt{prijs}.", 'uren')
    if klanten and tot_rev:
        top = sum(k['revenue'] for k in klanten[:5])
        if top / tot_rev > 0.5:
            zeg('warn', f"De 5 grootste klanten zijn samen {_pct(top, tot_rev)}% van de omzet: afhankelijk van weinig klanten.", 'klanten')
    if leveranciers:
        zeg('info', f"Grootste leverancier: {leveranciers[0]['name']} ({_eur(leveranciers[0]['total'])}, {leveranciers[0]['share']}% van de uitgaven).", 'leveranciers')
    if not heeft_kost:
        zeg('warn', 'Stel de kostprijs per uur in (Management > Instellingen) om de netto marge per stroom en per klant te zien.')
    return {'streams': stroomlijst, 'customers': klanten, 'products': producten, 'productLines': sorted(regels, key=lambda x: x['date'], reverse=True)[:3000],
            'services': diensten, 'vendors': leveranciers, 'staff': round(personeel) if heeft_kost else None, 'months': maandlijst,
            'employees': medewerkers, 'insights': inz, 'hasCost': heeft_kost, 'mrr': round(mrr['fullservice'] + mrr['abonnementen']),
            'spend': round(uitgaven_tot), 'revenue': round(tot_rev)}


def _eur(x) -> str:
    if x is None:
        return '-'
    return ('-' if x < 0 else '') + '€ ' + f'{abs(x):,.0f}'.replace(',', '.')


# ================================================================ sales
def sales(r: dict, van: date, tot: date) -> dict:
    in_p = lambda v: (dd := _d(v)) is not None and van <= dd < tot  # noqa: E731
    lab = r.get('kanslabels') or {}
    stand = r.get('kansstand') or {}
    bedrijven, res = r['bedrijven'], r['res']
    vandaag = date.today()
    rijen = []
    for k in r['kansen']:
        if not k.get('id'):
            continue
        soort = k['kind']
        dicht = soort in ('won', 'lost')
        if dicht and not in_p(k.get('closedDate')) and not in_p(k.get('createDate')):
            continue
        if soort == 'anders' and not in_p(k.get('createDate')):
            continue
        cd, sd, pd = _d(k.get('createDate')), _d(k.get('closedDate')), _d(k.get('projectedCloseDate'))
        b = bedrijven.get(k.get('companyID')) or {}
        bc = _d(b.get('createDate'))
        nieuw = bool(bc and cd and (cd - bc).days <= 120)
        bedrag, kosten, kans = _f(k.get('amount')), _f(k.get('cost')), _f(k.get('probability'))
        st = stand.get(k['id']) or stand.get(str(k['id'])) or {}
        rijen.append({
            'id': k['id'], 'title': k.get('title') or '', 'companyId': k.get('companyID'), 'company': b.get('companyName') or '',
            'owner': (res.get(k.get('ownerResourceID')) or {}).get('name', '') or 'Onbekend', 'ownerId': k.get('ownerResourceID'),
            'status': {'open': 'Open', 'won': 'Gewonnen', 'lost': 'Verloren'}.get(soort, 'Overig'), 'kind': soort,
            'stage': (lab.get('stage') or {}).get(str(k.get('stage')), '') or '-', 'source': (lab.get('source') or {}).get(str(k.get('source')), '') or '-',
            'rating': (lab.get('rating') or {}).get(str(k.get('rating')), '') or '-',
            'amount': round(bedrag), 'cost': round(kosten), 'margin': round(bedrag - kosten) if kosten else None, 'probability': kans,
            'weighted': round(bedrag * kans / 100) if soort == 'open' else None,
            'created': cd.isoformat() if cd else '', 'closed': sd.isoformat() if sd else '', 'expected': pd.isoformat() if pd else '',
            'createdInPeriod': in_p(k.get('createDate')), 'closedInPeriod': dicht and in_p(k.get('closedDate')),
            'age': (vandaag - cd).days if cd and soort == 'open' else None, 'cycle': (sd - cd).days if cd and sd and dicht else None,
            'overdue': bool(soort == 'open' and pd and pd < vandaag), 'newCustomer': nieuw, 'customerType': 'Nieuwe klant' if nieuw else 'Bestaande klant',
            'next': st.get('next') or '', 'wait': st.get('wait') or '', 'offer': st.get('offer') or ''})
    open_ = [x for x in rijen if x['kind'] == 'open']
    won = [x for x in rijen if x['kind'] == 'won' and x['closedInPeriod']]
    lost = [x for x in rijen if x['kind'] == 'lost' and x['closedInPeriod']]
    nieuw_in = [x for x in rijen if x['createdInPeriod']]
    som = lambda l, v='amount': sum(x[v] or 0 for x in l)  # noqa: E731

    def groep(veld: str) -> list[dict]:
        g: dict = {}
        for x in rijen:
            a = g.setdefault(x[veld] or '-', {'name': x[veld] or '-', 'open': 0, 'openAmount': 0, 'weighted': 0, 'won': 0, 'wonAmount': 0, 'lost': 0,
                                                'lostAmount': 0, 'created': 0, 'cycles': []})
            if x['kind'] == 'open':
                a['open'] += 1
                a['openAmount'] += x['amount']
                a['weighted'] += x['weighted'] or 0
            if x['kind'] == 'won' and x['closedInPeriod']:
                a['won'] += 1
                a['wonAmount'] += x['amount']
                if x['cycle'] is not None:
                    a['cycles'].append(x['cycle'])
            if x['kind'] == 'lost' and x['closedInPeriod']:
                a['lost'] += 1
                a['lostAmount'] += x['amount']
            if x['createdInPeriod']:
                a['created'] += 1
        uit = []
        for a in g.values():
            cyc = a.pop('cycles')
            uit.append({**a, 'winRate': _pct(a['won'], a['won'] + a['lost']), 'avgDeal': round(a['wonAmount'] / a['won']) if a['won'] else None,
                        'cycle': _med(cyc)})
        return sorted(uit, key=lambda x: -(x['wonAmount'] + x['weighted']))

    # prognose: open kansen per verwachte sluitmaand (gewogen), 12 maanden vooruit; verlopen = deze maand
    prog: dict = {}
    for x in open_:
        pd = _d(x['expected']) or vandaag
        pd = max(pd, date(vandaag.year, vandaag.month, 1))
        sleutel = f'{pd.year}-{pd.month:02d}'
        p = prog.setdefault(sleutel, {'key': sleutel, 'label': f'{MAANDEN[pd.month - 1]} {str(pd.year)[2:]}', 'n': 0, 'amount': 0, 'weighted': 0})
        p['n'] += 1
        p['amount'] += x['amount']
        p['weighted'] += x['weighted'] or 0
    prognose = sorted(prog.values(), key=lambda x: x['key'])[:13]
    # per maand in de periode: instroom, gewonnen, verloren
    pm = []
    for j, m_ in _maanden(van, tot):
        a, b_ = _maand_grenzen(j, m_)
        binnen = lambda v: (dd := _d(v)) is not None and a <= dd < b_ and van <= dd < tot  # noqa: E731
        pm.append({'key': f'{j}-{m_:02d}', 'label': f'{MAANDEN[m_ - 1]} {str(j)[2:]}', 'created': sum(1 for x in rijen if binnen(x['created'])),
                   'createdAmount': sum(x['amount'] for x in rijen if binnen(x['created'])),
                   'won': sum(1 for x in won if binnen(x['closed'])), 'wonAmount': sum(x['amount'] for x in won if binnen(x['closed'])),
                   'lost': sum(1 for x in lost if binnen(x['closed'])), 'lostAmount': sum(x['amount'] for x in lost if binnen(x['closed']))})
    cycli = [x['cycle'] for x in won if x['cycle'] is not None]
    kpi = {'open': len(open_), 'pipeline': som(open_), 'weighted': som(open_, 'weighted'), 'won': len(won), 'wonAmount': som(won),
           'wonMargin': sum(x['margin'] or 0 for x in won), 'lost': len(lost), 'lostAmount': som(lost), 'winRate': _pct(len(won), len(won) + len(lost)),
           'winRateAmount': _pct(som(won), som(won) + som(lost)), 'avgDeal': round(som(won) / len(won)) if won else None, 'cycle': _med(cycli),
           'created': len(nieuw_in), 'createdAmount': som(nieuw_in), 'overdue': sum(1 for x in open_ if x['overdue']),
           'overdueAmount': som([x for x in open_ if x['overdue']]), 'newCustomersWon': sum(1 for x in won if x['newCustomer']),
           'newCustomersAmount': som([x for x in won if x['newCustomer']]), 'stale': sum(1 for x in open_ if (x['age'] or 0) > 90),
           'waitCustomer': sum(1 for x in open_ if x['wait'] == 'klant'), 'actionSales': sum(1 for x in open_ if x['wait'] == 'sales'),
           'nextQuarter': sum(p['weighted'] for p in prognose[:3])}
    inz = []
    if kpi['overdue']:
        inz.append({'level': 'warn', 'text': f"{kpi['overdue']} open kans(en) zijn over de verwachte sluitdatum ({_eur(kpi['overdueAmount'])}): bijwerken of afsluiten."})
    if kpi['stale']:
        inz.append({'level': 'warn', 'text': f"{kpi['stale']} kans(en) staan al langer dan 90 dagen open."})
    if kpi['actionSales']:
        inz.append({'level': 'warn', 'text': f"Bij {kpi['actionSales']} kans(en) is sales aan zet (offerte maken, versturen of opvolgen)."})
    if kpi['winRate'] is not None:
        duur = f", doorlooptijd {kpi['cycle']} dagen (mediaan)" if kpi['cycle'] is not None else ''
        inz.append({'level': 'info', 'text': f"Winratio {kpi['winRate']}% op aantal en {kpi['winRateAmount']}% op bedrag; gemiddelde deal {_eur(kpi['avgDeal'])}{duur}."})
    bron = [b for b in groep('source') if b['won'] and b['name'] != '-']
    if bron:
        inz.append({'level': 'info', 'text': f"Beste bron: {bron[0]['name']} ({bron[0]['won']} gewonnen, {_eur(bron[0]['wonAmount'])})."})
    return {'kpi': kpi, 'rows': sorted(rijen, key=lambda x: (x['kind'] != 'open', -(x['amount'] or 0))), 'owners': groep('owner'), 'stages': groep('stage'),
            'sources': groep('source'), 'customerTypes': groep('customerType'), 'companies': groep('company'), 'forecast': prognose, 'months': pm,
            'insights': inz}
