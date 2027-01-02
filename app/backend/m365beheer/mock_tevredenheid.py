"""Testgegevens voor klanttevredenheid, periodieke rapporten en blokuren (v2.173). Alles verzonnen; de echte code draait erop."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta


def zet(V: dict, KIND: dict, RAW: dict, HKR, AT) -> None:
    from . import h_klantrapportage as RP
    nu, j = date.today(), date.today().year
    KIND['Blocks'] = 'ContractBlocks'
    V['Contracts'].append({'id': 9401, 'contractName': f'Blokuren {j - 1}', 'companyID': 101, 'contractType': 4, 'status': 1, 'isDefaultContract': True,
                           'startDate': f'{j - 1}-01-01T00:00:00Z', 'endDate': f'{j}-06-30T00:00:00Z'})
    V['ContractBlocks'] = [{'id': 9402, 'contractID': 9401, 'startDate': f'{j - 1}-01-01T00:00:00Z', 'endDate': f'{j}-06-30T00:00:00Z', 'hours': 100, 'hourlyRate': 95}]
    uren = [(360 - i * 9, 1 + (i * 7 % 5) * 0.5) for i in range(40)]
    V.setdefault('TimeEntries', []).extend([{'id': 94100 + i, 'contractID': 9401, 'ticketID': 1 + i % 7, 'taskID': None, 'resourceID': 30, 'hoursWorked': u, 'hoursToBill': u, 'isNonBillable': False,
                         'dateWorked': (nu - timedelta(days=d)).isoformat() + 'T00:00:00Z', 'summaryNotes': 'Werkzaamheden',
                         'startDateTime': (nu - timedelta(days=d)).isoformat() + 'T09:00:00Z', 'endDateTime': (nu - timedelta(days=d)).isoformat() + 'T10:00:00Z'} for i, (d, u) in enumerate(uren)])
    vraag = AT.query

    def query(ent, filters, *a, **k):   # de tickets waar de blokuren op geschreven zijn, met nummer en onderwerp
        ids = next((f['value'] for f in filters if f.get('op') == 'in' and f.get('field') == 'id'), None)
        if ent == 'Tickets' and ids and all(1 <= int(i) <= 7 for i in ids):
            return [{'id': i, 'ticketNumber': f'T{j - 1}1127.{int(i):04d}', 'title': ['Outlook start niet op bij receptie', 'Nieuwe medewerker per 1 december', 'Offerte nieuwe firewall', 'Printer drukt niet meer af',
                                                                              'VPN werkt niet thuis', 'Migratie fileserver naar SharePoint', 'Wachtwoord vergeten'][int(i) - 1]} for i in ids]
        return vraag(ent, filters, *a, **k)
    AT.query = query
    oud = HKR.ophalen

    def ophalen(company, van, tot):
        ids = company if isinstance(company, (list, tuple, set)) else [company]
        return oud(list(ids)[0], van, tot)
    HKR.ophalen = ophalen
    kw = RP.laatst_afgerond('K')
    vorig = RP._vorige(kw)
    stuur = lambda i, p, delen, hoe='los': {'id': i, 'period': p['key'], 'label': p['label'], 'van': p['van'].strftime('%Y-%m-%d'), 'tot': p['tot'].strftime('%Y-%m-%d'), 'title': '', 'parts': delen, 'to': ['contact@voorbeeld.nl'], 'at': (datetime.now() - timedelta(days=2)).isoformat(timespec='minutes'), 'by': 'Beheerder Test', 'how': hoe}  # noqa: E731
    dag = lambda n: (datetime.now() + timedelta(days=n)).strftime('%Y-%m-%dT10:00')  # noqa: E731
    RAW.setdefault('klant-tevreden', json.dumps({'ids': [101, 102]}))
    RAW.setdefault('klant-tevreden-101', json.dumps({
        'companyId': 101, 'company': 'Bakkerij De Korenaar B.V.', 'parts': {'bullphish': 'nee'}, 'sent': [stuur('s1', kw, ['tickets', 'blokuren']), stuur('s2', vorig, ['tickets', 'blokuren', 'backup'])],
        'talks': [{'id': 'g1', 'soort': 'jaar', 'form': 'teams', 'date': f'{j - 1}-01-14T10:00', 'minutes': 60, 'with': 'Contact Voorbeeld', 'to': ['contact@voorbeeld.nl'], 'place': '', 'status': 'gehouden', 'who': 'Beheerder Test',
                   'answers': {'snel': 3, 'bereik': 4}, 'grade': 7, 'nps': 7, 'good': 'Vriendelijk en goed bereikbaar.', 'better': 'Sneller antwoord op aanvragen.', 'wishes': 'Meer uitleg over Teams.', 'agreements': 'Wij reageren binnen een uur.', 'by': 'Beheerder Test'},
                  {'id': 'g2', 'soort': 'jaar', 'form': 'teams', 'date': dag(9), 'minutes': 60, 'with': 'Contact Voorbeeld', 'to': ['contact@voorbeeld.nl'], 'place': '', 'status': 'gepland', 'who': 'Beheerder Test', 'answers': {}, 'grade': None, 'nps': None,
                   'good': '', 'better': '', 'wishes': '', 'agreements': '', 'by': 'Beheerder Test', 'invitedAt': dag(-1), 'eventId': 'ev1', 'mailbox': 'beheerder@voorbeeld.nl'}],
        'plans': [{'id': 'v1', 'name': 'Sneller antwoord op aanvragen', 'reason': 'Kwam naar voren in het jaargesprek.', 'status': 'loopt', 'measure': (nu + timedelta(days=40)).isoformat(), 'created': dag(-60), 'by': 'Beheerder Test',
                   'points': [{'id': 'p1', 'text': 'Elke aanvraag binnen een uur beantwoorden', 'goal': '90% binnen een uur', 'owner': 'Servicedesk', 'due': (nu - timedelta(days=3)).isoformat(), 'status': 'bezig', 'result': 'Sinds december vaste ochtendronde.'},
                              {'id': 'p2', 'text': 'Korte uitleg over Teams voor het kantoor', 'goal': '', 'owner': 'Beheerder Test', 'due': (nu + timedelta(days=20)).isoformat(), 'status': 'open', 'result': ''}]}]}, ensure_ascii=False))
    RAW.setdefault('klant-tevreden-102', json.dumps({'companyId': 102, 'company': 'Advocatenkantoor De Wit', 'parts': {}, 'freq': 'geen', 'why': 'Klant wil dit niet', 'sent': [], 'talks': [], 'plans': []}))
