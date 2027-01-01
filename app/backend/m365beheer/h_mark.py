"""Mark, de AI companion van Justdata beheer (v2.100).

Een zwevende collega rechtsonder in beeld: je typt wat je wilt doen of wat je niet snapt, en Mark
- zoekt in de app waar je dat doet (functies uit functies.js, door de interface meegegeven, met knoppen om er direct heen te gaan);
- legt uit hoe het werkt, in gewone taal en stap voor stap;
- denkt mee bij IT-vragen (Microsoft 365, Windows, Autotask, Datto ...), zoals een ervaren collega.
Gebruikt dezelfde gedeelde Anthropic-sleutel als het AI-advies. Werkt de AI niet (geen sleutel, geen tegoed), dan toont de app Mark niet.
Gesprekken blijven alleen in het geheugen van de interface; er gaat geen klant- of ticketinhoud mee, alleen wat de medewerker zelf typt
(zonder e-mailadressen en telefoonnummers). Voorkeur (aan/uit, klein) per medewerker in mark.json op deze computer.
"""
from __future__ import annotations

import logging

from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger('m365beheer')

VOORKEUR = 'mark.json'

SYSTEEM = (
    'Je bent Mark, de AI companion in de app "Justdata beheer" van Justdata, een Nederlandse IT-dienstverlener (MSP) voor het MKB. '
    'Je bent een vrolijke, behulpzame collega met een droog gevoel voor humor: kort, warm en to the point. Een kleine grap mag af en toe, '
    'maar nooit ten koste van de duidelijkheid, en nooit over klanten of collega\'s. Je spreekt de medewerker aan met je/jij.\n'
    'Je helpt medewerkers van Justdata (servicedesk eerste en tweede lijn, projecten, sales, directie) om alles in de app snel te vinden en te begrijpen, '
    'en je denkt mee bij IT-vragen over Microsoft 365 (Exchange Online, Teams, SharePoint, OneDrive, Entra ID), Intune, Windows, netwerk, '
    'Autotask, IT Glue, Datto (RMM, EDR, back-up), Kaseya en beveiliging.\n'
    'Regels:\n'
    '- Schrijf eenvoudig, duidelijk Nederlands; leg vaktermen kort uit. Geen lappen tekst: liever 3 heldere zinnen dan 10.\n'
    '- Wijs bij voorkeur de functie in Justdata beheer aan (alleen nummers uit de meegegeven lijst, niets verzinnen). '
    'Kan het niet in de app, zeg dat eerlijk en vertel waar het wel kan (bijv. het Microsoft-beheercentrum of Autotask).\n'
    '- Geef stappen alleen als ze echt helpen, concreet (welk tabblad, welke knop), zonder nummers ervoor.\n'
    '- Verzin geen klantgegevens, wachtwoorden of instellingen. Weet je iets niet zeker, zeg dat en stel voor wie het kan weten (tweede lijn, directie).\n'
    '- Bij risicovolle acties (verwijderen, wachtwoorden, beveiliging uitzetten) noem je kort het risico.\n'
    '- Vraag om verduidelijking als de vraag echt onduidelijk is, met hooguit een korte wedervraag.'
)

# Korte plattegrond van de app, zodat Mark ook vragen over de opbouw kan beantwoorden
PLATTEGROND = (
    'Opbouw van Justdata beheer:\n'
    '- Startscherm met groepen tabbladen: Werk (Mijn dag = persoonlijk overzicht; Servicedesk met L1/L2-queues, Mijn tickets, To-do\'s, Licenties, '
    'Apparaten (Datto RMM), Timesheet, Klantdashboard; Projecten), Klanten (Bedrijven = Autotask-bedrijven met contactpersonen en contracten; '
    'Microsoft 365 beheer = klant kiezen en dan Microsoft 365 van die klant beheren; Documentatie = IT Glue), Bewaking (Back-up, E-mailbeveiliging/DMARC, '
    'Datto EDR, Kaseya SIEM, Dark Web ID, BullPhish ID), Commercieel (Sales, Voorraad, Facturatie, Declaraties), Beheer (Management, Instellingen; alleen directie/beheer).\n'
    '- Microsoft 365 beheer bij een klant: menu links met Gebruikers (nieuwe medewerker, uit dienst, licenties, groepen, agenda), E-mail (Exchange, '
    'automatisch antwoord, archief), Apparaten (Intune, Autopilot), Samenwerken (SharePoint, mapmachtigingen), Tenant (domeinen, voorwaardelijke toegang, '
    'huisstijl), Compliance (Secure Score, Copilot-readiness, NEN 7510) en Automatisering. Wisselen van klant met Ctrl+K.\n'
    '- Bovenin: zoekbalk (Ctrl+F of /) voor functies, klanten, gebruikers en tickets; + Ticket (Alt+N) voor een snel nieuw ticket; '
    'Koppel aan ticket (werk telt mee in de tijdregistratie); de bel met meldingen.\n'
    '- Ticketvenster (klik op een ticket): gegevens wijzigen, notities, tijd boeken, afronden, "Hoe los ik dit op?" (AI-advies met IT Glue), '
    'meekijken via Datto, service call plannen, licentie aanvragen, product uit voorraad.\n'
    '- Tijd wordt automatisch geregistreerd per ticket in kwartieren (werksessie loopt door zolang je binnen 20 minuten iets doet).\n'
    '- De Schrijfhulp onder tekstvakken geeft tips voor nette teksten aan klanten.'
)

SCHEMA = {
    'type': 'object', 'additionalProperties': False,
    'required': ['antwoord', 'stappen', 'functies', 'vervolg'],
    'properties': {
        'antwoord': {'type': 'string', 'description': 'Het antwoord in 1-4 korte zinnen, vriendelijk en duidelijk, eventueel met een klein grapje.'},
        'stappen': {'type': 'array', 'items': {'type': 'string'}, 'description': '0-7 concrete stappen zonder nummers ervoor; leeg als het niet nodig is.'},
        'functies': {'type': 'array', 'description': '0-3 functies uit de lijst waar de medewerker direct heen kan, de beste eerst. Alleen nummers uit de lijst.',
                     'items': {'type': 'object', 'additionalProperties': False, 'required': ['nr', 'waarom'],
                               'properties': {'nr': {'type': 'integer'}, 'waarom': {'type': 'string', 'description': 'Max. 10 woorden.'}}}},
        'vervolg': {'type': 'array', 'items': {'type': 'string'}, 'description': '0-3 korte vervolgvragen die de medewerker waarschijnlijk wil stellen (max. 8 woorden).'},
    }}


def _wie(c: Ctx) -> str:
    from .h_mail import afzender
    return afzender(c.staat) or 'anoniem'


def _voorkeur(c: Ctx) -> dict:
    from . import lokaal
    d = lokaal.lees(VOORKEUR, {}) or {}
    v = d.get(_wie(c)) or {}
    return {'on': v.get('on', True) is not False, 'mini': bool(v.get('mini')), 'met': bool(v.get('met'))}


@api('mark.status')
def mark_status(c: Ctx, b: dict) -> dict:
    """Mag Mark in beeld? available = de AI werkt (zonder te wachten; onbekend = later opnieuw vragen), plus de eigen voorkeur."""
    from .h_advies import beschikbaar_snel
    from .h_backup import _zet_auth
    from .rechten import is_justdata
    if not is_justdata(c.staat):
        return {'available': False, 'pending': False, **_voorkeur(c)}
    _zet_auth(c)
    werkt, onbekend = beschikbaar_snel()
    return {'available': werkt, 'pending': onbekend, **_voorkeur(c)}


@api('mark.voorkeur')
def mark_voorkeur(c: Ctx, b: dict) -> dict:
    """{on?, mini?, met?}: Mark aan/uit, klein of open, al eens kennisgemaakt. Per medewerker op deze computer."""
    from . import lokaal
    d = lokaal.lees(VOORKEUR, {}) or {}
    v = dict(d.get(_wie(c)) or {})
    for k in ('on', 'mini', 'met'):
        if k in b:
            v[k] = bool(b[k])
    d[_wie(c)] = v
    lokaal.schrijf(VOORKEUR, d)
    return _voorkeur(c)


@api('mark.vraag')
def mark_vraag(c: Ctx, b: dict) -> dict:
    """{q, history: [{r: 'u'|'m', t}], context: {waar}, functions: [{nr, l, w, h}]} -> {antwoord, stappen, functies, vervolg}."""
    from .h_advies import _vraag, schoon
    from .h_backup import _zet_auth
    _zet_auth(c)
    q = schoon(str(b.get('q') or '').strip(), 1500)
    if len(q) < 2:
        raise ApiFout('Typ eerst wat je wilt weten.')
    functies = '\n'.join(f"{int(f.get('nr'))} | {str(f.get('l') or '')[:90]} | {str(f.get('w') or '')[:40]} | {str(f.get('h') or '')[:90]}"
                         for f in (b.get('functions') or [])[:260] if isinstance(f, dict) and str(f.get('nr', '')).isdigit())
    eerder = []
    for x in (b.get('history') or [])[-8:]:
        if isinstance(x, dict) and x.get('t'):
            eerder.append(f"{'Medewerker' if x.get('r') == 'u' else 'Mark'}: {schoon(str(x['t']), 600)}")
    waar = str((b.get('context') or {}).get('waar') or '')[:120]
    prompt = (f'{PLATTEGROND}\n\nFuncties van de app (nummer | wat | waar | uitleg):\n{functies or "(geen lijst)"}\n\n'
              + (f'De medewerker zit nu in: {waar}\n\n' if waar else '')
              + ('Eerder in dit gesprek:\n' + '\n'.join(eerder) + '\n\n' if eerder else '')
              + f'Vraag van de medewerker:\n{q}')
    r = _vraag(prompt, SCHEMA, 'low', 3000, systeem=SYSTEEM)
    if not isinstance(r, dict):
        raise ApiFout('Het AI-antwoord was onvolledig. Probeer het opnieuw.')
    nrs = {int(f.get('nr')) for f in (b.get('functions') or []) if isinstance(f, dict) and str(f.get('nr', '')).isdigit()}
    return {'antwoord': r.get('antwoord') or '', 'stappen': (r.get('stappen') or [])[:7],
            'functies': [f for f in (r.get('functies') or []) if f.get('nr') in nrs][:3], 'vervolg': (r.get('vervolg') or [])[:3]}
