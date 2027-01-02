"""Klantenportaal: wat er uit de app naar het portaal gaat (v2.174).

- klantgegevens(): de stand van de ICT per klant, in precies de vormen die server/portaal/paginas.php laat zien. De cijfers komen uit
  h_klantrapportage.rapport(), zodat het portaal en de pdf-rapporten hetzelfde zeggen.
- woorden(): hoe statussen, prioriteiten en collega's voor de klant heten, afgeleid uit de keuzelijsten van Autotask.

Wat NIET meegaat: ticketlijsten, uren per medewerker, interne teksten ('none'-uitleg, notes), bedragen en alles wat niet aan staat.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import date, datetime, timedelta

from .clients import ApiFout
from .context import Ctx, Tenant

log = logging.getLogger('m365beheer')

ONDERDELEN = [
    ('projecten', 'Projecten', 'Lopende en afgeronde projecten met fasen, taken en voortgang'),
    ('afspraken', 'Afspraken', 'Geplande werkzaamheden en bezoeken'),
    ('dienst', 'In en uit dienst', 'Nieuwe medewerkers en vertrekkers melden met een duidelijk formulier'),
    ('cijfers', 'Hoe doen wij het', 'Aantal vragen, hoe snel ze zijn opgelost en het verbeterplan'),
    ('werkplekken', 'Werkplekken', 'Computers en servers, en of ze bijgewerkt zijn'),
    ('backup', 'Back-up', 'Of elke back-up is gelukt'),
    ('beveiliging', 'Beveiliging', 'Antivirus, bewaking, e-mailbeveiliging en gelekte gegevens'),
    ('m365', 'Microsoft 365', 'Licenties: gekocht, in gebruik en vrij'),
    ('training', 'Training', 'Training tegen phishing, zonder namen'),
    ('contract', 'Contract en uren', 'Blokuren, gebruikte uren en lopende contracten'),
    ('documenten', 'Documenten', "Rapporten en handleidingen als pdf"),
]
DEEL_VAN = {'werkplekken': 'apparaten', 'backup': 'backup', 'beveiliging': 'beveiliging', 'm365': 'm365', 'training': 'bullphish'}
GROEPEN = [('nieuw', 'Ontvangen'), ('bezig', 'In behandeling'), ('klant', 'Wacht op uw reactie'), ('derde', 'Wacht op een leverancier'), ('gepland', 'Ingepland'), ('klaar', 'Opgelost')]
PGROEPEN = [('nieuw', 'Nog niet gestart'), ('bezig', 'Loopt'), ('klant', 'Wacht op u'), ('derde', 'Wacht op een leverancier'), ('gepland', 'Ingepland'), ('klaar', 'Afgerond'), ('weg', 'Niet tonen')]


# ---------------------------------------------------------------- woorden uit Autotask
def _groep(label: str, klaar: bool, project: bool = False) -> str:
    t = str(label or '').lower()
    if project and re.search(r'inactive|inactief|cancel|vervallen|geannuleerd', t):
        return 'weg'
    if klaar or re.search(r'invoic|factur|billing', t):
        return 'klaar'
    if re.search(r'wait|wacht|hold|pending', t):
        if re.search(r'customer|klant|contact|client', t):
            return 'klant'
        if re.search(r'vendor|leverancier|material|third|derde|supplier', t):
            return 'derde'
        return 'bezig'
    if re.search(r'planned|gepland|schedul|ingepland|dispatch', t):
        return 'gepland'
    return 'nieuw' if re.fullmatch(r'\s*(new|nieuw|open)\s*', t) else 'bezig'


def _prio(label: str) -> str:
    t = str(label or '').lower()
    return ('Zeer dringend' if re.search(r'critical|kritiek|emergency|p1', t) else 'Dringend' if re.search(r'high|hoog|urgent', t) else
            'Kan wachten' if re.search(r'low|laag', t) else 'Normaal')


def _taak(label: str) -> str:
    return {'nieuw': 'Nog te doen', 'bezig': 'Bezig', 'klant': 'Wacht op u', 'derde': 'Wacht op een leverancier', 'gepland': 'Ingepland', 'klaar': 'Klaar'}[_groep(label, False)]


def _kies(pl: list[dict], patroon: str, anders=None):
    return next((p['value'] for p in pl if re.search(patroon, str(p.get('label') or ''), re.I)), anders)


def _nr(v):
    """Autotask geeft keuzelijstwaarden als tekst; het portaal wil getallen."""
    return int(v) if v is not None and re.fullmatch(r'-?\d+', str(v)) else None


def voorstel(at) -> dict:
    """Alles wat de app zelf kan invullen: groep per status (te wijzigen bij het inrichten) en hoe nieuwe tickets worden aangemaakt."""
    from . import h_autotask as A
    t, p = at.picklists('Tickets'), at.picklists('Projects')
    eind = {str(x) for x in A.eindstatussen(at).values() if x is not None} | {str(x) for x in A._klaar(at, 'Tickets')}
    klaar_p = {str(x) for x in A._klaar(at, 'Projects')}
    st, prio, soort, bron = t.get('status', []), t.get('priority', []), t.get('ticketType', []), t.get('source', [])
    vraag = _kies(soort, r'service\s*request|verzoek')
    nieuw = {'status': _kies(st, r'^\s*(new|nieuw)\s*$'), 'status_reactie': _kies(st, r'(customer|klant).*(note|repl|reac|respon|antwoord)', _kies(st, r'in\s*progress|in\s*behandeling')),
             'haast_hoog': _kies(prio, r'high|hoog'), 'haast_normaal': _kies(prio, r'medium|normal|normaal|gemiddeld'), 'haast_laag': _kies(prio, r'low|laag'),
             'queue': A._l1_queue() or next((q['value'] for q in t.get('queueID', []) if q.get('default')), None), 'bron': _kies(bron, r'portal|portaal', _kies(bron, r'web', _kies(bron, r'e-?mail'))),
             'soort_storing': _kies(soort, r'incident|storing'), 'soort_vraag': vraag, 'soort_wijziging': _kies(soort, r'change|wijziging', vraag),
             'notitie': _kies(at.picklists('TicketNotes').get('noteType', []), r'ticket\s*note|task\s*note|detail|notitie|summary', 1)}
    return {'status': [{'id': str(x['value']), 'label': x['label'], 'groep': _groep(x['label'], str(x['value']) in eind)} for x in st],
            'project': [{'id': str(x['value']), 'label': x['label'], 'groep': _groep(x['label'], str(x['value']) in klaar_p, True)} for x in p.get('status', [])],
            'nieuw': {k: '' if v is None else str(v) for k, v in nieuw.items()},
            'keuzes': {'status': st, 'prioriteit': prio, 'queue': t.get('queueID', []), 'bron': bron, 'soort': soort, 'notitie': at.picklists('TicketNotes').get('noteType', [])}}


def woorden(at, inst: dict) -> tuple[dict, dict]:
    """(woorden, nieuw) zoals het portaal ze wil; inst = wat er bij het inrichten is gekozen (gaat voor op het voorstel)."""
    from . import h_autotask as A
    from .h_sdniveau import inrichting
    v = voorstel(at)
    eigen, peigen = inst.get('status') or {}, inst.get('project') or {}
    naam, pnaam = dict(GROEPEN), dict(PGROEPEN)
    groep = lambda x, e, n: e.get(x['id']) if e.get(x['id']) in n else x['groep']  # noqa: E731
    mensen = {}
    for m in A.medewerkers(at):   # een gedeelde medewerker staat er per rol in: dan alleen de naam van de medewerker zelf
        mensen[str(m['id'])] = (str(m['name']).split(' (')[0].split() or ['Justdata'])[0]
    mon = inrichting().get('monQueue')
    w = {'status': {x['id']: {'t': naam[g], 'g': g} for x in v['status'] for g in [groep(x, eigen, naam)]},
         'projectstatus': {x['id']: {'t': pnaam[g], 'g': g} for x in v['project'] for g in [groep(x, peigen, pnaam)]},
         'prioriteit': {str(x['value']): _prio(x['label']) for x in v['keuzes']['prioriteit']},
         'taakstatus': {str(x['value']): _taak(x['label']) for x in at.picklists('Tasks').get('status', [])},
         'taakklaar': [int(x) for x in A._klaar(at, 'Tasks')],
         'geen_klantproject': [int(x['value']) for x in at.picklists('Projects').get('projectType', []) if re.search(r'internal|intern\b|template|sjabloon|baseline|proposal', str(x.get('label') or ''), re.I)],
         'mensen': mensen, 'verborgen': [int(mon)] if mon not in (None, '') else []}
    n = {**v['nieuw'], **{k: x for k, x in (inst.get('nieuw') or {}).items() if x not in (None, '')}}
    g = lambda k: _nr(n.get(k))  # noqa: E731
    nieuw = {'status': g('status') or 1, 'status_reactie': g('status_reactie'), 'haast': {k: g(f'haast_{k}') for k in ('hoog', 'normaal', 'laag') if g(f'haast_{k}') is not None},
             'queue': g('queue'), 'bron': g('bron'), 'soort': {k: g(f'soort_{k}') for k in ('storing', 'vraag', 'wijziging') if g(f'soort_{k}') is not None}, 'notitie': g('notitie') or 1, 'dagen': 1}
    return w, nieuw


# ---------------------------------------------------------------- hulpjes
def _tekst(s, n: int = 200) -> str:
    return ' '.join(str(s or '').split())[:n]


def _meer(n, een: str, meer: str) -> str:
    return f'{n} {een if n == 1 else meer}'


def _stand(k: str, z: str) -> dict:
    return {'k': k, 'z': z}


def _num(v, d: int = 1):
    if v is None:
        return None
    v = round(float(v), d)
    return int(v) if v == int(v) else v


def _iso(s) -> str:
    """Datum in welke vorm dan ook -> JJJJ-MM-DD ('' als het geen datum is)."""
    t = str(s or '')
    m = re.match(r'(\d{4}-\d\d-\d\d)', t)
    if m:
        return m[1]
    m = re.match(r'(\d\d)-(\d\d)-(\d{4})', t)
    return f'{m[3]}-{m[2]}-{m[1]}' if m else ''


def _os(o: str) -> str:
    o = re.sub(r'\s*\(.*$', '', str(o or 'Onbekend'))
    m = re.search(r'Windows (Server \d{4}|11|10)', o, re.I)
    return f'Windows {m[1]}' if m else 'macOS' if re.search(r'mac|os x', o, re.I) else o[:30]


# ---------------------------------------------------------------- de onderdelen
def _cijfers(kwartaal: dict, maand: dict, comp: int) -> dict:
    perioden = []
    for r in (kwartaal, maand):
        t = r['parts'].get('tickets') or {}
        if t.get('none') or not t.get('kpi'):
            continue
        k, v, lab = t['kpi'], t.get('prev') or {}, r['period']['label']
        perioden.append({'label': lab[:1].upper() + lab[1:], 'kpi': {x: k.get(x) for x in ('created', 'completed', 'firstResponse', 'leadMedian', 'within1')},
                         'prev': {'label': v.get('label') or '', 'created': v.get('created') or 0, 'completed': v.get('completed') or 0}, 'zinnen': _zinnen(t),
                         'months': [{x: m[x] for x in ('label', 'created', 'completed')} for m in t.get('months') or []],
                         'speed': [{x: m[x] for x in ('label', 'count')} for m in t.get('speed') or []], 'types': [{'label': _tekst(m['label'], 60), 'count': m['count']} for m in (t.get('types') or [])[:8]]})
    if not perioden:
        return {}
    w = perioden[0]['kpi'].get('within1')
    z = f'{w}% van uw vragen was binnen een dag opgelost' if w is not None else 'In deze periode waren er geen opgeloste vragen'
    uit = {'stand': _stand('stil' if w is None else 'goed' if w >= 70 else 'let', z), 'perioden': perioden}
    d = _klant(comp)
    grens = (datetime.now() - timedelta(days=365)).isoformat()
    c = [int(x['cijfer']) for x in d.get('ratings') or [] if x.get('at', '') >= grens and x.get('cijfer')]
    if c:
        uit['waardering'] = {'gemiddeld': round(sum(c) / len(c), 1), 'aantal': len(c)}
    # alleen een verbeterplan dat al met de klant is gedeeld (gemaild); een plan in de maak is van ons
    punten = [{'t': _tekst(x['text']), 'klaar': x['status'] == 'klaar', 'datum': x.get('due') or ''} for p in d['plans'] if p.get('mailed') and p.get('status') != 'klaar' for x in p.get('points') or []]
    if punten:
        uit['verbeter'] = punten[:12]
    return uit


def _klant(comp: int) -> dict:
    from .h_tevredenheid import klant
    return klant(comp)


def _zinnen(p: dict) -> list[str]:
    return [_tekst(z, 400) for z in (p.get('summary') or [])[:6]]


def _werkplekken(p: dict) -> dict:
    k, dev = p['kpi'], p.get('devices') or []
    st = lambda d: d.get('patch') if d.get('patch') in ('ok', 'achter', 'geen') else 'onbekend'  # noqa: E731
    bekend = [d for d in dev if st(d) in ('ok', 'achter')]
    achter = sum(1 for d in bekend if st(d) == 'achter')
    pct = round((len(bekend) - achter) * 100 / len(bekend)) if bekend else None
    z = (f"{achter} van de {_meer(len(bekend), 'apparaat', 'apparaten')} {'loopt' if achter == 1 else 'lopen'} achter met updates" if achter else
         'Alle apparaten zijn bijgewerkt' if bekend else f"Wij beheren {_meer(k['total'], 'apparaat', 'apparaten')}")
    return {'stand': _stand('let' if achter else 'goed' if bekend else 'stil', z), 'kpi': {x: k.get(x) or 0 for x in ('workstations', 'servers', 'stale', 'win10')}, 'bijPct': pct, 'zinnen': _zinnen(p),
            'os': [{'label': _tekst(x['label'], 40), 'count': x['count']} for x in (p.get('os') or [])[:8]],
            'lijst': [{'n': _tekst(d['name'], 60), 'u': _tekst(re.sub(r'^[^\\]*\\', '', str(d.get('user') or '')), 60), 'os': _os(d.get('os')), 'p': st(d), 'l': _iso(d.get('last'))} for d in dev[:600]]}


def _backup(p: dict) -> dict:
    k = {x: p['kpi'].get(x) or 0 for x in ('total', 'ok', 'warn', 'err')}
    mis = k['warn'] + k['err']
    z = (f"{_meer(k['err'], 'back-up is', 'back-ups zijn')} niet gelukt; wij zijn ermee bezig" if k['err'] else f"{_meer(k['warn'], 'back-up vraagt', 'back-ups vragen')} aandacht" if k['warn'] else
         'De back-up is in orde' if k['total'] == 1 else f"Alle {k['total']} back-ups zijn in orde")
    st = lambda s: s if s in ('ok', 'warn', 'err') else 'warn'  # noqa: E731
    return {'stand': _stand('fout' if k['err'] else 'let' if mis else 'goed', z), 'kpi': k, 'zinnen': _zinnen(p),
            'lijst': [{'n': _tekst(x['name'], 80), 's': _tekst(x.get('source'), 40), 'l': _tekst(x.get('last'), 30), 'st': st(x.get('status'))} for x in p.get('items') or []]}


def _beveiliging(p: dict, label: str) -> dict:
    uit: dict = {'zinnen': _zinnen(p)}
    av, patch, edr, mail, lek, siem = (p.get(x) or {} for x in ('av', 'patch', 'edr', 'email', 'darkweb', 'siem'))
    if av.get('total'):
        uit['av'] = {'pct': _num(av.get('protectedPct')), 'n': av['total']}
    if patch.get('okPct') is not None:
        uit['patch'] = {'pct': _num(patch['okPct'])}
    if edr:
        uit['edr'] = {'n': edr.get('devices') or 0, 'open': edr.get('openAlerts') or 0}
    if mail:
        if mail.get('pct') is not None:
            uit['mail'] = {'pct': _num(mail['pct'])}
        uit['domeinen'] = [{'d': x['domain'], 'p': x['policy'] if x.get('policy') in ('reject', 'quarantine') else 'none'} for x in mail.get('domains') or []]
    if lek:
        uit['lek'] = {'n': lek.get('found') or 0, 'label': label}
    if siem:
        uit['siem'] = [{'label': _tekst(x['label'], 80), 'count': x['count']} for x in (siem.get('types') or [])[:8]]
    open_, zwak = (uit.get('edr') or {}).get('open') or 0, (uit.get('av') or {}).get('pct')
    lekken = lek.get('open') or 0
    z = (f"{_meer(open_, 'melding wordt', 'meldingen worden')} door ons onderzocht" if open_ else f"{_meer(lekken, 'gelekt gegeven wordt', 'gelekte gegevens worden')} nog afgehandeld" if lekken else
         'Niet elke computer heeft antivirus; wij pakken dit op' if zwak is not None and zwak < 95 else 'Geen open meldingen')
    uit['stand'] = _stand('let' if open_ or lekken or (zwak is not None and zwak < 95) else 'goed', z)
    return uit


def _m365(p: dict, mfa) -> dict:
    k = {x: p['kpi'].get(x) or 0 for x in ('bought', 'assigned', 'free', 'users')}
    return {'stand': _stand('stil', f"{_meer(k['free'], 'licentie is', 'licenties zijn')} vrij" if k['free'] else 'Alle licenties zijn in gebruik'), 'kpi': k, 'mfa': mfa, 'zinnen': _zinnen(p),
            'lijst': [{'n': _tekst(x['name'], 80), 'k': x['bought'], 'g': x['assigned'], 'v': x['free'], 'e': _tekst(x.get('renew'), 20)} for x in p.get('skus') or []]}


def _training(p: dict) -> dict:
    k = {x: p['kpi'].get(x) for x in ('users', 'completionRate', 'phishSent', 'clickRate')}
    r = k['completionRate']
    return {'stand': _stand('stil' if r is None else 'goed' if r >= 80 else 'let', 'De training loopt' if r is None else f'{_num(r, 0)}% van de training is afgerond'),
            'kpi': {x: _num(v) for x, v in k.items()}, 'zinnen': _zinnen(p)}


def _contract(c: Ctx, comp: int, blok: dict) -> dict:
    lijst = [] if blok.get('none') else blok.get('contracts') or []
    b = [{'naam': _tekst(x.get('name') or 'Blokuren', 80), 'gekocht': _num(x['bought'], 2), 'gebruikt': _num(x['used'], 2), 'over': _num(x['left'] if x.get('left') is not None else x['bought'] - x['used'], 2),
          'van': _iso(x.get('from')), 'tot': _iso(x.get('to'))} for x in lijst]
    vandaag = date.today().isoformat()
    b = [x for x in b if not x['tot'] or x['tot'] >= vandaag] or b[:1]
    cn = _contracten(c, comp)
    if not b and not cn:
        return {}
    over, tot = sum(x['over'] for x in b), sum(x['gekocht'] for x in b)
    nl = lambda v: str(_num(v, 2)).replace('.', ',')  # noqa: E731
    z = (f'Nog {nl(over)} van de {nl(tot)} uur over' if b and over >= 0 else f'{nl(-over)} uur boven de blokuren' if b else _meer(len(cn), 'lopend contract', 'lopende contracten'))
    return {'stand': _stand('stil' if not b else 'let' if tot and over < tot * .2 else 'goed', z), 'blokuren': b, 'maanden': [{'label': m['label'], 'hours': m['hours']} for m in (blok.get('months') or [])[-12:]] if b else [],
            'werk': [{'r': _tekst(x['ref'], 40), 't': _tekst(x['title'], 160), 'h': _num(x['hours'], 2)} for x in (blok.get('work') or [])[:60]] if b else [], 'contracten': cn}


def _contracten(c: Ctx, comp: int) -> list[dict]:
    """Lopende vaste contracten met wat erin zit (diensten met aantal), zonder bedragen."""
    from .context import API
    actief = [x for x in API['bd.detail'](c, {'id': comp})['contracts'] if x['active'] and not x['old'] and re.search(r'recurring|abonnement', x['type'], re.I)]
    uit = []
    for k in actief[:6]:
        d = API['bd.contract'](c, {'id': k['id']})
        teksten = [x['text'] or x['name'] for x in d['services']]
        uit.append({'n': _tekst(k['name'], 100), 'tot': k['end'] or '', 'd': [_tekst((f"{_num(s['units'], 0)} x " if s.get('units') and not re.match(r'\d+\s*x', t) else '') + t, 120)
                                                                            for s, t in zip(d['services'], teksten) if s.get('units') != 0][:40]})
    return uit


def _tenant(c: Ctx, comp: int, naam: str, tid: str) -> Ctx | None:
    from .h_automatisering import _klant_openen
    from .h_omgevingen import tenant_van
    k = tenant_van(c.staat, comp, naam, tid=tid) if tid else None   # alleen de vaste koppeling: bij gegevens voor de klant zelf nooit gokken op naam
    if not k or k.get('access') is False:
        return None
    if c.naam.endswith('.auto') and not c.staat.tenants.get(k['id']):   # op de achtergrond: nooit een inlogvenster openen
        t = Tenant(c.staat.auth, k['id'], k.get('name') or naam, geen_browser=True)
        t.openen()
        t.geen_browser = False   # een klik van de gebruiker mag later wel om inloggen vragen
        with c.staat.lock:
            c.staat.tenants.setdefault(k['id'], t)
        return Ctx(c.staat, c.naam, k['id'])
    return Ctx(c.staat, c.naam, _klant_openen(c.staat, k['id'], k.get('name') or naam).id)


def keuzes(cx: Ctx) -> dict:
    """Waar de klant uit kiest bij een nieuwe medewerker: collega's, postvakken, teams, groepen, sites en licenties."""
    from . import common as C
    from .context import API

    def stil(wat, fn, leeg):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - een lijst die niet lukt is in het portaal een leeg veld om zelf in te vullen
            log.info('Klantenportaal, %s: %s', wat, str(e)[:160])
            return leeg
    mensen = [{'n': u['name'], 'e': u['mail']} for u in _medewerkers(cx)]
    domeinen = [d['id'] for d in cx.g.all('/domains?$select=id,isVerified,isDefault') if d.get('isVerified') and not str(d['id']).lower().endswith('.onmicrosoft.com')]
    verberg = re.compile(r'^(all |alle )|intune|autopilot|device|apparaten|conditional|\bca\b|justdata|admin|beheer|licen|mfa|policy|beleid|uitsluit|exclu|pilot|test', re.I)
    rij = stil('groepen', lambda: cx.g.all('/groups?$select=id,displayName,groupTypes,mailEnabled,securityEnabled,resourceProvisioningOptions,visibility&$top=999'), [])
    teams = [g for g in rij if 'Team' in (g.get('resourceProvisioningOptions') or [])]
    groepen = [g for g in rij if g not in teams and 'DynamicMembership' not in (g.get('groupTypes') or []) and not verberg.search(str(g.get('displayName') or ''))]
    naam = lambda l: sorted({_tekst(x.get('displayName'), 80) for x in l if x.get('displayName')}, key=str.lower)  # noqa: E731
    sites = stil('sites', lambda: API['spm.sites'](cx, {})['sites'], [])
    lic = [s for s in stil('licenties', lambda: C.licenties(cx), []) if s['total'] and s['kind'] == 'betaald' and s['status'] in ('Enabled', 'Warning')]
    return {'mensen': mensen[:800], 'domeinen': domeinen[:20], 'postvakken': [{'n': _tekst(m['name'], 80), 'e': m['mail']} for m in stil('postvakken', lambda: C.gedeeld_lijst(cx), [])][:300],
            'teams': naam(teams)[:300], 'groepen': naam(groepen)[:300], 'sites': sorted({_tekst(s['title'], 80) for s in sites if s.get('title')}, key=str.lower)[:300],
            'licenties': [{'n': _tekst(s['name'], 80), 'v': max(0, s['free']), 'o': _tekst(s.get('desc'), 120)} for s in lic][:25]}


def _medewerkers(cx: Ctx) -> list[dict]:
    from .h_aankondiging import _medewerkers as f
    return f(cx)


def _mfa(cx: Ctx) -> int | None:
    """Deel van de medewerkers met een extra controle bij het inloggen (Entra ID P1 nodig; anders onbekend)."""
    r = cx.g.all("/reports/authenticationMethods/userRegistrationDetails?$select=userPrincipalName,isMfaRegistered,userType&$top=999")
    mensen = {str(u.get('userPrincipalName')).lower() for u in cx.g.all('/users?$filter=accountEnabled eq true&$select=userPrincipalName,assignedLicenses,userType&$top=999') if u.get('assignedLicenses') and u.get('userType') != 'Guest'}
    rij = [x for x in r if str(x.get('userPrincipalName')).lower() in mensen]
    return round(sum(1 for x in rij if x.get('isMfaRegistered')) * 100 / len(rij)) if rij else None


# ---------------------------------------------------------------- alles bij elkaar
def klantgegevens(c: Ctx, comp: int, naam: str, tid: str, onderdelen: list[str]) -> tuple[dict, list[str]]:
    """(delen, mislukt). Een deel dat None is haalt het portaal weg (geldt niet voor deze klant); wat mislukt ontbreekt, dan blijft het vorige staan."""
    from . import h_klantrapportage as RP
    aan, delen, fout, begin = set(onderdelen), {}, [], time.time()
    kw, mnd = RP.laatst_afgerond('K')['key'], RP.laatst_afgerond('M')['key']
    z = date.today()
    nu90 = f'V-{z - timedelta(days=89):%Y%m%d}-{z:%Y%m%d}'
    nodig = [DEEL_VAN[k] for k in DEEL_VAN if k in aan]
    label = {k: n for k, n, _ in ONDERDELEN}

    def zet(k, fn):
        try:
            delen[k] = fn() or None
        except Exception as e:  # noqa: BLE001 - één onderdeel dat hapert mag de rest niet tegenhouden
            log.info('Klantenportaal, %s bij bedrijf %s: %s', k, comp, str(e)[:200])
            fout.append(label.get(k, 'keuzelijsten'))
    if 'cijfers' in aan:
        a, b = (RP.rapport(c, comp, s, ['tickets'], naam=naam) for s in (kw, mnd))
        if any((r['parts'].get('tickets') or {}).get('error') for r in (a, b)):
            fout.append(label['cijfers'])
        else:
            zet('cijfers', lambda: _cijfers(a, b, comp))
    r = RP.rapport(c, comp, nu90, nodig, naam=naam)['parts'] if nodig else {}
    cx: Ctx | None = None
    if aan & {'m365', 'dienst'}:
        try:
            cx = _tenant(c, comp, naam, tid)
        except Exception as e:  # noqa: BLE001
            log.info('Klantenportaal, Microsoft 365 openen bij bedrijf %s: %s', comp, str(e)[:160])

    def mfa():
        try:
            return _mfa(cx) if cx else None
        except Exception:  # noqa: BLE001 - zonder Entra ID P1 is dit niet op te vragen
            return None
    maak = {'werkplekken': _werkplekken, 'backup': _backup, 'beveiliging': lambda p: _beveiliging(p, 'de laatste 90 dagen'), 'm365': lambda p: _m365(p, mfa()), 'training': _training}
    for k, bron in DEEL_VAN.items():
        p = r.get(bron) or {}
        if k not in aan:
            delen[k] = None
        elif p.get('error') or (k == 'm365' and 'kon niet' in str(p.get('none') or '')):
            fout.append(label[k])
        elif p.get('none'):
            delen[k] = None
        else:
            zet(k, lambda k=k, p=p: maak[k](p))
    if 'contract' in aan:
        blok = RP.rapport(c, comp, nu90, ['blokuren'], naam=naam)['parts']['blokuren']
        if blok.get('error'):
            fout.append(label['contract'])
        else:
            zet('contract', lambda: _contract(c, comp, blok))
    if 'dienst' in aan and cx:
        zet('keuzes', lambda: keuzes(cx))
    elif 'dienst' in aan:
        fout.append('keuzelijsten (Microsoft 365 niet bereikbaar of niet gekoppeld)')
    for k in ('cijfers', 'contract', 'keuzes'):
        if {'keuzes': 'dienst'}.get(k, k) not in aan:
            delen[k] = None
    log.info('Klantenportaal: gegevens van bedrijf %s klaar in %.1f s%s', comp, time.time() - begin, f' (niet gelukt: {", ".join(fout)})' if fout else '')
    return delen, fout


def geldt(c: Ctx, comp: int, naam: str) -> dict:
    """Voorstel: welke onderdelen zinvol zijn voor deze klant {onderdeel: True | False | None (niet te bepalen)}."""
    from .h_tevredenheid import geldt as g, klant, organisatie, toepassing
    d = klant(comp)
    try:
        ids = organisatie(comp)['ids']
    except ApiFout:
        ids = [comp]
    t = {x['key']: x['auto'] for x in g({**d, 'companyId': comp}, naam, toepassing(c), ids)}
    con = t.get('blokuren')
    return {'projecten': t.get('projecten'), 'afspraken': True, 'dienst': t.get('m365'), 'cijfers': True, 'werkplekken': t.get('apparaten'), 'backup': t.get('backup'), 'beveiliging': t.get('beveiliging'),
            'm365': t.get('m365'), 'training': t.get('bullphish'), 'contract': con if con else None, 'documenten': True}
