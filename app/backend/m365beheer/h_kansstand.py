"""Stand per verkoopkans (v2.120): werkoffertes (h_offerteaanvraag + h_offerteverzend) en contractdocumenten (offerte, NDA, VWO, SLA,
h_contractdocs + Signify) in één beeld, zodat in Sales > Verkoopkansen per kans te zien is waar het staat en wie aan zet is.

`stand(kansen)` -> {kansId: {items: [{kind, title, label, color, who, wait}], next: {text, who, wait}, waitCustomer, action}}
- kind 'offerte' = werkofferte (OA...), 'docs' = een contractdocument (ook de offerte uit Contractdocumenten).
- wait: 'klant' (ligt bij de klant: verstuurd, ter ondertekening), 'sales' (sales moet iets doen),
  'klaar' (getekend/akkoord) of ''.
Contractdocumenten horen bij een kans via de index (opportunityId); zonder kans in de index bij de open kans van hetzelfde bedrijf,
maar nooit bij een kans die uit een werkofferte komt (een offerte voor bijv. een telefoon staat los van NDA/SLA/VWO).
v2.141: ook `quote` per kans = de offerte uit Contractdocumenten in het kort (nummer, titel, soort, bedragen, stand, al verwerkt), voor de
werklijst van Sales: zo weet het scherm zonder extra vragen wat de ene volgende knop is.
`werkplek(kansen)` -> {kansId: {kind: ticket|project, id, number, title, offer}}: waar het werk van een werkofferte loopt.
Alleen lezen; een fout in een onderdeel laat de rest staan.
"""
from __future__ import annotations

import logging

log = logging.getLogger('m365beheer')
VOLGORDE = {'sales': 0, 'klant': 1, 'klaar': 2, '': 3}   # wat bovenaan de kans komt als 'nu'


def _offertes(per_kans: dict, ids: set) -> None:
    from . import h_offerteaanvraag as OA
    for o in OA._stand():
        kid = o.get('opportunityId')
        if not kid or int(kid) not in ids or o.get('status') in ('ingetrokken',):
            continue
        s = o.get('status')
        sends = [x for x in o.get('sends') or [] if x.get('status') in ('verstuurd', 'SHARED', 'DRAFT')]
        laatste = sends[-1] if sends else None
        if s == 'verstuurd' and o.get('signed'):
            label, kleur, wait = f"Getekend via Signify door {o['signed'].get('by') or 'de klant'}: akkoord uitvoeren", 'g', 'sales'
        elif s == 'verstuurd' and o.get('signRejected'):
            label, kleur, wait = f"Klant weigerde te tekenen{(': ' + o['signRejected']['reason']) if o['signRejected'].get('reason') else ''}", 'r', 'sales'
        elif s == 'verstuurd' and laatste:
            hoe = 'ter ondertekening via Signify' if laatste.get('via') == 'signify' else 'per e-mail' if laatste.get('via') == 'mail' else 'verstuurd'
            label, kleur, wait = f"Bij de klant ({hoe} aan {(laatste.get('to') or {}).get('name') or 'de klant'}), wacht op akkoord", 'b', 'klant'
        elif s == 'verstuurd':
            label, kleur, wait = 'Geen lopende verzending: opnieuw versturen of afgewezen vastleggen', 'o', 'sales'
        else:
            label = OA.STATUS.get(s, s or '')
            kleur = {'aangevraagd': 'o', 'in_behandeling': 'o', 'in_uitvoering': 'g', 'afgerond': 'g', 'afgewezen': 'r'}.get(s, '')
            wait = {'aangevraagd': 'sales', 'in_behandeling': 'sales', 'in_uitvoering': 'klaar',
                    'afgerond': 'klaar', 'afgewezen': ''}.get(s, '')
        per_kans.setdefault(int(kid), []).append({'kind': 'offerte', 'id': o.get('id'), 'title': f"Werkofferte {o.get('nr')}", 'label': label, 'color': kleur,
                                                  'wait': wait, 'who': OA.actiepunt(o).get('text') or ''})


def _offerte_kansen() -> dict:
    from . import h_offerteaanvraag as OA
    return {int(o['opportunityId']): o for o in OA._stand() if o.get('opportunityId') and o.get('status') != 'ingetrokken'}


def werkplek(kansen: list[dict]) -> dict:
    """Kansen uit een werkofferte: het werk loopt in het ticket of project van de aanvraag, dus geen 'nog geen project'."""
    try:
        per = _offerte_kansen()
    except Exception as e:  # noqa: BLE001
        log.info('Werkplek per kans: %s', e)
        return {}
    uit = {}
    for k in kansen:
        o = per.get(k['id'])
        if not o:
            continue
        if o.get('projectId'):
            uit[k['id']] = {'kind': 'project', 'id': o['projectId'], 'number': '', 'title': o.get('projectName') or '', 'offer': o.get('nr'), 'offerId': o.get('id')}
        elif o.get('ticketId'):
            uit[k['id']] = {'kind': 'ticket', 'id': o['ticketId'], 'number': o.get('ticketNumber') or '', 'title': o.get('ticketTitle') or '', 'offer': o.get('nr'), 'offerId': o.get('id')}
    return uit


def _kort(o: dict, st: dict | None) -> dict:
    from .h_contractdocs_tekst import is_klus, klus_regels, offerte_totalen
    regels = [r for r in o.get('regels') or [] if str(r.get('naam') or '').strip()]
    klus = is_klus(o)
    k = o.get('contract') or {}
    st = st or {}
    sig = next((x for x in st.get('channels') or [] if x.get('via') == 'signify' and x.get('state') == 'wacht'), None)
    return {'number': o.get('nummer') or '', 'title': o.get('titel') or '', 'kind': 'klus' if klus else 'contract', 'lines': len(regels),
            'totals': offerte_totalen(klus_regels(regels) if klus else regels), 'state': st.get('state') or 'geen', 'label': st.get('label') or '',
            'at': str(st.get('at') or ''), 'via': 'signify' if sig else st.get('via') or '', 'envelope': (sig or st).get('envelope'),
            'done': bool(k), 'doneAt': k.get('at') or '', 'errors': len(k.get('errors') or []),
            'ticket': k.get('workTicket') if not k.get('workTicketClosed') else None, 'project': k.get('project')}


def _documenten(per_kans: dict, kansen: list[dict], quotes: dict) -> None:
    from . import h_contractdocs as CD
    idx = CD._json(CD.INDEX)
    try:
        van_offerte = set(_offerte_kansen())
    except Exception:  # noqa: BLE001
        van_offerte = set()
    open_per_bedrijf = {}
    for k in kansen:
        if not k.get('final') and k.get('companyId') is not None and k['id'] not in van_offerte:
            open_per_bedrijf.setdefault(str(k['companyId']), []).append(k['id'])
    ids = {k['id'] for k in kansen}
    for cid, i in idx.items():
        kid = i.get('opportunityId')
        try:
            kid = int(kid) if kid not in (None, '') else None
        except (TypeError, ValueError):
            kid = None
        if kid not in ids:
            kandidaten = open_per_bedrijf.get(str(cid)) or []
            kid = kandidaten[0] if kid is None and len(kandidaten) == 1 else None
        try:
            rec = CD._json(f'contractdocs:{int(cid)}')
        except ValueError:
            continue
        env = CD._enveloppen(int(cid))
        # v2.121.11: NDA/VWO/SLA bij de kans van de contractdocumenten, de offerte bij zijn eigen kans
        per_kans_offerte = bool(rec.get('offertes')) or bool(CD._eigenaar(rec))
        regels = []
        if kid is not None:
            regels += [(kid, key, st) for key, st in CD.doc_staat(*CD.bij_kans(rec, env, None)).items() if not (key == 'offerte' and per_kans_offerte)]
        for k, o in CD.offertes_per_kans(rec).items():
            if int(k) in ids:
                st = CD.doc_staat(*CD.bij_kans(rec, env, k)).get('offerte')
                if st or CD._heeft_regels(o):
                    quotes[int(k)] = _kort(o, st)
                if st:
                    regels.append((int(k), 'offerte', st))
        for kid, key, st in regels:
            stand = st.get('state')
            wait = {'wacht': 'klant', 'getekend': 'klaar', 'geweigerd': 'sales', 'gemaakt': 'sales', 'concept': 'sales', 'ingetrokken': 'sales',
                    'verlopen': 'sales'}.get(stand, '')
            wie = {'gemaakt': 'Sales: versturen (Signify of e-mail)', 'concept': 'Sales: definitief maken en versturen',
                   'geweigerd': 'Sales: aanpassen en opnieuw versturen', 'ingetrokken': 'Sales: opnieuw versturen', 'verlopen': 'Sales: opnieuw versturen',
                   'wacht': 'Klant: ondertekenen (herinnering sturen kan)'}.get(stand, '')
            per_kans.setdefault(kid, []).append({'kind': 'docs', 'doc': key, 'companyId': int(cid), 'title': st.get('name') or key, 'label': st.get('label') or '',
                                                 'color': st.get('color') or '', 'wait': wait, 'who': wie})


def stand(kansen: list[dict]) -> dict:
    per_kans: dict = {}
    quotes: dict = {}
    ids = {k['id'] for k in kansen}
    for naam, fn in (('werkoffertes', lambda: _offertes(per_kans, ids)), ('contractdocumenten', lambda: _documenten(per_kans, kansen, quotes))):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - stand is hulp, het overzicht moet altijd komen
            log.info('Stand per kans (%s): %s', naam, e)
    uit = {}
    for kid, items in per_kans.items():
        items.sort(key=lambda x: (VOLGORDE.get(x['wait'], 9), x['kind'] != 'offerte'))
        eerste = items[0]
        tekst = eerste['who'] if eerste['wait'] == 'sales' and eerste['who'] else f"{eerste['title']}: {eerste['label']}"
        nu = {'text': tekst, 'wait': eerste['wait'], 'title': eerste['title']}
        uit[kid] = {'items': items, 'next': nu, 'waitCustomer': sum(1 for x in items if x['wait'] == 'klant'),
                    'action': sum(1 for x in items if x['wait'] == 'sales')}
    for kid, q in quotes.items():
        if kid not in uit:   # wel een offerte ingevuld, nog niets gemaakt of verstuurd
            uit[kid] = {'items': [], 'next': {'text': 'Sales: offerte afmaken en versturen', 'wait': 'sales', 'title': 'Offerte'}, 'waitCustomer': 0, 'action': 1}
        uit[kid]['quote'] = q
    return uit
