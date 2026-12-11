"""Projecttemplates (v2.80, Projecten > Templates): templateprojecten in Autotask (projectType Template) maken en beheren, en de drie
standaard-onboardingtemplates van Justdata op basis van de pakketten: Basis, Extra Veilig en Extra Veilig++. Elk pakket bevat alles van
het pakket eronder (Extra Veilig = Basis + extra, Extra Veilig++ = Extra Veilig + extra), in logische fasen met taken, uitleg en uren.

- `pr.template.lijst`, `pr.template.nieuw` {name, description, van?: 'std:none' | projectId}, `pr.template.standaard` (ontbrekende klaarzetten).
- Overal waar je een template kiest staan de drie ook als ze nog niet bestaan (id 'std:<niveau>'): bij gebruik worden ze aangemaakt.
- Bijwerken = het template openen in Projecten (fasen en taken toevoegen/verwijderen). Bestaande templates worden nooit overschreven.
- v2.111: ook 'NIS2-securitypakket' en 'NEN 7510 / HKZ readiness' (h_projecttemplates_compliance). Taakomschrijvingen bevatten
  markeringen [app:..] [info:..] [meting:..] (h_projectwerk): de app toont daarmee per taak de knop naar het juiste onderdeel,
  de lijsten om informatie te verzamelen en de meting. Onboardingtaken krijgen een voorstel op basis van de titel.
"""
from __future__ import annotations

import logging
import re
import threading
from datetime import datetime, timedelta, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import is_sales

log = logging.getLogger('m365beheer')
_lock = threading.Lock()
from .h_projecttemplates_compliance import TEMPLATES as _COMPLIANCE  # noqa: E402
from .h_projecttemplates_intune import TEMPLATES as _INTUNE  # noqa: E402
from .h_projecttemplates_unifi import TEMPLATES as _UNIFI  # noqa: E402

BEGELEID = {**_INTUNE, **_UNIFI, **_COMPLIANCE}   # met lijsten, knoppen naar de app en eigen documenten

NAMEN = {'none': 'Onboarding Basis', 'extra': 'Onboarding Extra Veilig', 'extraPlus': 'Onboarding Extra Veilig++',
         **{k: v[0] for k, v in BEGELEID.items()}}
VOLGORDE = ['none', 'extra', 'extraPlus']   # onboarding: elk pakket bevat alles van het pakket eronder
OVER = {'none': 'Alles van Basis: beheer en monitoring, updates, antivirus en EDR, back-up, MFA en documentatie.',
        'extra': 'Alles van Basis, plus Intune, voorwaardelijke toegang, DMARC, SaaS Alerts, awareness en vulnerability scan.',
        'extraPlus': 'Alles van Extra Veilig, plus UniFi-firewall, Managed SOC, password manager en pentest.',
        **{k: v[1] for k, v in BEGELEID.items()}}
# (fase, vanaf dag, tot dag, [(niveau, taak, uren, uitleg)])
FASEN = [
    ('1. Voorbereiding en overdracht van sales', 0, 2, [
        ('none', 'Overdracht van sales doornemen', 0.5, 'Pakket, aantal gebruikers en servers, licenties, afspraken en startdatum controleren met de offerte en het contract.'),
        ('none', 'Klant, contactpersonen en contract in Autotask controleren', 0.5, 'Primaire contactpersoon, locatie(s), standaardcontract, pakket als Service Bundle en losse licenties.'),
        ('none', 'Kick-off plannen met de klant', 0.5, 'Planning, contactpersonen, beslissers, werktijden en communicatie naar de medewerkers afspreken.'),
        ('none', 'GDAP-relatie / onboardinglink versturen en laten goedkeuren', 0.5, 'Microsoft 365 beheer > Onboardinglink (definitief). Controleren dat de toegang is toegewezen.'),
    ]),
    ('2. Inventarisatie', 2, 6, [
        ('none', 'Overdracht vorige leverancier regelen', 2, 'Wachtwoorden, beheeraccounts, domeinen, licenties, back-up en lopende contracten opvragen.'),
        ('none', 'Netwerk en netwerkcomponenten inventariseren', 2, 'Router, firewall, switches, accesspoints, IP-plan, VPN en internetverbinding.'),
        ('none', 'Werkplekken, servers en gebruikers inventariseren', 2, 'Aantallen vergelijken met het contract; verouderde systemen en Windows-versies melden.'),
        ('none', 'Microsoft 365-tenant, domeinen en licenties inventariseren', 1, 'Gebruikers, licenties (in gebruik en vrij), domeinen, beheerders en gasten.'),
        ('none', 'Back-up en herstelafspraken vastleggen', 1, 'Wat wordt waarheen gemaakt, bewaartermijn, herstelafspraken en ontbrekende onderdelen.'),
        ('extra', 'Nulmeting beveiliging en alignement (NIS2, ISO, AVG)', 2, 'Secure Score en complianceschermen in de app; uitkomst met de klant bespreken.'),
        ('extraPlus', 'Firewall en netwerk voorbereiden op UniFi en SOC', 2, 'Vervanging/inrichting UniFi Ultimate, segmentatie en logbronnen voor de Managed SOC.'),
    ]),
    ('3. Beheer en monitoring inrichten (Basis)', 6, 12, [
        ('none', 'Datto RMM-site aanmaken en koppelen aan Autotask', 0.5, 'Site aan het Autotask-bedrijf koppelen zodat apparaten en meldingen bij de klant staan.'),
        ('none', 'Datto RMM-agent uitrollen op alle werkplekken en servers', 3, 'Controleren dat het aantal apparaten klopt met het contract; software voor hulp op afstand werkt.'),
        ('none', 'Monitoringbeleid en alerts instellen', 1, 'Alerts komen als ticket in de monitoring-queue; opvolging door Level 1.'),
        ('none', 'Beheer en monitoring netwerkcomponenten inrichten', 2, 'Router, firewall, switches en accesspoints in beheer en bewaakt.'),
        ('none', 'Patchbeleid (Windows- en Microsoft-updates) instellen', 1, 'Beleid toewijzen en na een week controleren.'),
        ('none', 'Antivirus, anti-malware, EDR en ransomware-detectie uitrollen', 2, 'Oude antivirus verwijderen; Datto EDR actief op alle werkplekken en servers.'),
        ('none', 'Lokaal beheeraccount justdata instellen', 0.5, 'Via Datto-component; wachtwoord in IT Glue.'),
        ('none', 'Back-up inrichten en testrestore uitvoeren', 2, 'Back-up toewijzen aan de klant in de app; één bestand en één postvak terugzetten.'),
    ]),
    ('4. Microsoft 365', 8, 14, [
        ('none', 'Microsoft 365-tenant koppelen aan het Autotask-bedrijf', 0.5, 'Klant openen in Microsoft 365 beheer en koppelen in de ticketbalk.'),
        ('none', 'Beheeraccounts en noodaccount vastleggen', 0.5, 'Break-glass-account met sterk wachtwoord in IT Glue.'),
        ('none', 'MFA voor alle gebruikers', 2, 'Beveiligingsstandaarden of voorwaardelijke toegang; medewerkers begeleiden.'),
        ('extra', 'Intune inrichten (configuratieprofielen, apps, inschrijving)', 4, 'Beheer Microsoft 365 Intune: compliance, Windows Hello, apps en automatische inschrijving.'),
        ('extra', 'Voorwaardelijke toegang inrichten', 2, 'Eerst alleen rapporteren, daarna aan; GDAP-beheerders uitgesloten.'),
        ('extra', 'Teams en SharePoint: structuur, rechten en delen', 3, 'Externe deelinstellingen, gasten en mapmachtigingen volgens afspraak.'),
        ('extra', 'BitLocker-audit: alles versleuteld en sleutels in Entra', 1, 'Compliance > Apparaten; ontbrekende sleutels herstellen.'),
        ('extra', 'Windows policy audit uitvoeren', 1.5, 'Afwijkingen vastleggen en oplossen of met de klant afstemmen.'),
    ]),
    ('5. Beveiliging (Extra Veilig)', 12, 18, [
        ('extra', 'SPF, DKIM en DMARC inrichten en monitoring aanzetten', 2, 'EasyDMARC-werkruimte; beleid stapsgewijs naar quarantine/reject.'),
        ('extra', 'E-mailbeveiliging (INKY) inrichten als de klant die afneemt', 1.5, 'Mailstroom omleiden, allow/block-lijst en uitleg melden van verdachte mail.'),
        ('extra', 'SaaS Alerts koppelen', 1, 'Meldingen naar de servicedesk; landen en gebruikers instellen.'),
        ('extra', 'Security awareness-training inrichten', 1.5, 'Gebruikers laden, startcampagne en phishingtest plannen.'),
        ('extra', 'Vulnerability scanner op servers en netwerk', 2, 'Eerste scan, bevindingen beoordelen en opvolging plannen.'),
        ('extra', 'EDR op servers controleren', 0.5, 'Alle servers actief en gekoppeld in Datto EDR.'),
        ('extra', 'Jaarlijks alignement NIS2, ISO en AVG inplannen', 0.5, 'Terugkerende afspraak met de klant.'),
    ]),
    ('6. Beveiliging (Extra Veilig++)', 16, 24, [
        ('extraPlus', 'Managed UniFi Ultimate Firewall leveren en inrichten', 4, 'Segmentatie (VLAN), IPS, VPN, gastnetwerk en beheer op afstand.'),
        ('extraPlus', 'Managed SOC koppelen: organisatie en Microsoft 365', 2, 'Logbronnen, meldroute en contactpersonen.'),
        ('extraPlus', 'Managed SOC koppelen: gebruikers en servers', 2, 'Agents en user focus; testmelding laten afgaan.'),
        ('extraPlus', 'Password manager uitrollen', 2, 'Accounts, gedeelde kluizen en uitleg aan de medewerkers.'),
        ('extraPlus', 'Netwerk-pentest inplannen en uitvoeren', 2, 'Jaarlijks; rapport bespreken en bevindingen als tickets opvolgen.'),
    ]),
    ('7. Documentatie', 18, 26, [
        ('none', 'Klantdocumentatie in IT Glue compleet maken', 2, 'Netwerk, servers, werkplekken, Microsoft 365, back-up, leveranciers en wachtwoorden.'),
        ('none', 'Werkinstructies nieuwe medewerker en uit dienst', 1, 'Klantspecifieke stappen, licenties, groepen en mappen.'),
        ('none', 'Audit Secure7 en jaarlijks basis alignement (Security) inplannen', 0.5, 'Terugkerende afspraak met de klant.'),
        ('extra', 'Beveiligingsmaatregelen en afspraken documenteren', 1, 'Voorwaardelijke toegang, Intune-beleid, DMARC, SaaS Alerts en uitzonderingen.'),
        ('extraPlus', 'SOC-, firewall- en pentestafspraken documenteren', 1, 'Escalatie, contactpersonen buiten kantoortijd en responstijden.'),
    ]),
    ('8. Oplevering en nazorg', 24, 30, [
        ('none', 'Controle: alles uit het pakket is ingericht', 1, 'Aantallen in Datto, EDR, back-up en Microsoft 365 vergelijken met het contract.'),
        ('none', 'Medewerkers informeren over de servicedesk', 0.5, 'Bereikbaarheid, melden van storingen, hulp op afstand.'),
        ('none', 'Oplevergesprek met de klant', 1, 'Opleverdocument doornemen en laten accorderen.'),
        ('none', 'Overdracht aan de servicedesk (Level 1 en Level 2)', 1, 'Bijzonderheden, contactpersonen en openstaande punten.'),
        ('none', 'Nazorg na twee weken', 1, 'Meldingen, back-ups en rapportage nalopen met de klant.'),
        ('extra', 'Eerste beveiligingsrapportage bespreken', 1, 'DMARC, awareness, SaaS Alerts en kwetsbaarheden.'),
        ('extraPlus', 'Eerste SOC-rapportage bespreken', 1, 'Meldingen, acties en verbeterpunten.'),
    ]),
]

# v2.115: elke onboardingtaak verwijst naar waar je hem in de app afhandelt (sleutels van h_projectwerk.LINKS). Ook gebruikt voor
# templates en projecten die al bestonden (op titel, h_projectwerk.vaste_links) en door 'Verwijzingen bijwerken' in Autotask.
_T = [
    ('Overdracht van sales doornemen', 'sales bedrijf'), ('Klant, contactpersonen en contract in Autotask controleren', 'bedrijf'),
    ('Kick-off plannen met de klant', 'klantbericht'), ('GDAP-relatie / onboardinglink versturen en laten goedkeuren', 'klanten'),
    ('Overdracht vorige leverancier regelen', 'vastleggen documentatie'), ('Netwerk en netwerkcomponenten inventariseren', 'rmm vastleggen'),
    ('Werkplekken, servers en gebruikers inventariseren', 'rmm users'), ('Microsoft 365-tenant, domeinen en licenties inventariseren', 'lic domeinen'),
    ('Back-up en herstelafspraken vastleggen', 'backup vastleggen'), ('Nulmeting beveiliging en alignement (NIS2, ISO, AVG)', 'securescore nen7510'),
    ('Firewall en netwerk voorbereiden op UniFi en SOC', 'rmm siem'),
    ('Datto RMM-site aanmaken en koppelen aan Autotask', 'bedrijf rmm'), ('Datto RMM-agent uitrollen op alle werkplekken en servers', 'rmm'),
    ('Monitoringbeleid en alerts instellen', 'rmm servicedesk'), ('Beheer en monitoring netwerkcomponenten inrichten', 'rmm'),
    ('Patchbeleid (Windows- en Microsoft-updates) instellen', 'rmm bitlocker'), ('Antivirus, anti-malware, EDR en ransomware-detectie uitrollen', 'edr'),
    ('Lokaal beheeraccount justdata instellen', 'rmm documentatie'), ('Back-up inrichten en testrestore uitvoeren', 'backup'),
    ('Microsoft 365-tenant koppelen aan het Autotask-bedrijf', 'klanten bedrijf'), ('Beheeraccounts en noodaccount vastleggen', 'users documentatie'),
    ('MFA voor alle gebruikers', 'mfa cstandaard'), ('Intune inrichten (configuratieprofielen, apps, inschrijving)', 'iprofielen iinschrijving'),
    ('Voorwaardelijke toegang inrichten', 'ca cstandaard'), ('Teams en SharePoint: structuur, rechten en delen', 'sharepoint spmappen'),
    ('BitLocker-audit: alles versleuteld en sleutels in Entra', 'bitlocker'), ('Windows policy audit uitvoeren', 'iprofielen bitlocker'),
    ('SPF, DKIM en DMARC inrichten en monitoring aanzetten', 'dmarc domeinen'), ('E-mailbeveiliging (INKY) inrichten als de klant die afneemt', 'inky'),
    ('SaaS Alerts koppelen', 'siem'), ('Security awareness-training inrichten', 'bullphish'),
    ('Vulnerability scanner op servers en netwerk', 'rmm vastleggen'), ('EDR op servers controleren', 'edr'),
    ('Jaarlijks alignement NIS2, ISO en AVG inplannen', 'klantbericht servicedesk'),
    ('Managed UniFi Ultimate Firewall leveren en inrichten', 'rmm vastleggen'), ('Managed SOC koppelen: organisatie en Microsoft 365', 'siem'),
    ('Managed SOC koppelen: gebruikers en servers', 'siem edr'), ('Password manager uitrollen', 'documentatie vastleggen'),
    ('Netwerk-pentest inplannen en uitvoeren', 'vastleggen klantbericht'),
    ('Klantdocumentatie in IT Glue compleet maken', 'documentatie itglue'), ('Werkinstructies nieuwe medewerker en uit dienst', 'documentatie'),
    ('Audit Secure7 en jaarlijks basis alignement (Security) inplannen', 'securescore klantbericht'),
    ('Beveiligingsmaatregelen en afspraken documenteren', 'itglue ca'), ('SOC-, firewall- en pentestafspraken documenteren', 'documentatie vastleggen'),
    ('Controle: alles uit het pakket is ingericht', 'bedrijf rmm'), ('Medewerkers informeren over de servicedesk', 'klantbericht'),
    ('Oplevergesprek met de klant', 'klantbericht'), ('Overdracht aan de servicedesk (Level 1 en Level 2)', 'servicedesk itglue'),
    ('Nazorg na twee weken', 'backup klantbericht'), ('Eerste beveiligingsrapportage bespreken', 'dmarc bullphish'),
    ('Eerste SOC-rapportage bespreken', 'siem'),
]
TAAK_APP: dict[str, list[str]] = {n.lower(): k.split() for n, k in _T}


def groep(k: str) -> str:
    return 'netwerk' if k in _UNIFI else 'inrichting' if k in _INTUNE else 'compliance' if k in _COMPLIANCE else 'onboarding'


def inhoud(niveau: str) -> list[dict]:
    """Fasen met taken van een template. Onboarding: alles van het pakket eronder zit erin. Omschrijving met de markeringen
    voor de app (koppeling naar het onderdeel, gegevens verzamelen, meting)."""
    from .h_projectwerk import markeer, raad
    if niveau in BEGELEID:
        return [{'title': titel, 'from': van, 'to': tot,
                 'tasks': [{'title': n, 'hours': u, 'description': markeer(d, app, info, meting)} for n, u, d, app, info, meting in taken]}
                for titel, van, tot, taken in BEGELEID[niveau][2]]
    mag = set(VOLGORDE[:VOLGORDE.index(niveau) + 1])
    uit = []
    for titel, van, tot, taken in FASEN:
        t = [{'title': n, 'hours': u, 'description': markeer(d, TAAK_APP.get(n.lower()) or raad(n))} for niv, n, u, d in taken if niv in mag]
        if t:
            uit.append({'title': titel, 'from': van, 'to': tot, 'tasks': t})
    for i, f in enumerate(uit, 1):   # doorlopend nummeren (overgeslagen fasen)
        f['title'] = re.sub(r'^\d+', str(i), f['title'])
    return uit


def _type(at):
    from .h_projecten import _projecttype
    tp = _projecttype(at, r'template|sjabloon')
    if tp is None:
        raise ApiFout("Autotask kent geen projecttype 'Template'.")
    return tp


def lijst(at) -> list[dict]:
    from .h_projecten import WEG, _klaar_projecten, _projecttype
    tp = _projecttype(at, r'template|sjabloon')
    if tp is None:
        return []
    weg = {str(x) for x in _klaar_projecten(at)}
    r = at.query('Projects', [{'op': 'eq', 'field': 'projectType', 'value': tp}], ['id', 'projectName', 'description', 'status'], 500)
    return sorted([{'id': x['id'], 'name': x.get('projectName') or '', 'description': (x.get('description') or '')[:300]} for x in r
                   if str(x.get('status')) not in weg and not str(x.get('projectName') or '').startswith(WEG)], key=lambda x: x['name'].lower())


def keuzes(at) -> list[dict]:
    """Voor keuzelijsten: de drie onboardingtemplates eerst (nog niet bestaand = 'std:', wordt bij gebruik aangemaakt), dan de rest."""
    l = lijst(at)
    uit = []
    for k, n in NAMEN.items():
        b = next((x for x in l if x['name'].strip().lower() == n.lower()), None)
        uit.append(b or {'id': f'std:{k}', 'name': n, 'description': 'Standaard-onboardingtemplate; wordt bij gebruik in Autotask aangemaakt.', 'std': True})
    if not l and next((1 for p in at.picklists('Projects').get('projectType', []) if re.search(r'template|sjabloon', str(p.get('label') or ''), re.I)), None) is None:
        return []
    return uit + [x for x in l if x not in uit]


def _maak(at, naam: str, oms: str, fasen: list[dict], ik: dict) -> dict:
    from . import h_autotask as A
    from .h_projecten import _iso, _post_fase, _post_taak, _status_label, _taak_basis
    start = datetime.now(timezone.utc).replace(hour=8, minute=0, second=0, microsecond=0)
    eind = start + timedelta(days=max([f['to'] for f in fasen] + [30]) + 1)
    body = {'projectName': naam[:100], 'companyID': int(A._instellingen().get('internCompanyID') or 0), 'projectType': _type(at),
            'status': _status_label(at, r'^\s*(new|nieuw)\s*$') or _status_label(at, r'^\s*(active|actief)\s*$') or 1,
            'startDateTime': _iso(start), 'endDateTime': _iso(eind), 'description': oms[:7900] or naam, 'projectLeadResourceID': ik['id']}
    try:
        pid = (at.req('POST', 'Projects', body) or {}).get('itemId')
    except ApiFout as e:
        raise ApiFout(f'Template maken in Autotask lukt niet: {e}', e.status) from None
    if not pid:
        raise ApiFout('Autotask gaf geen projectnummer terug.')
    basis = _taak_basis(at)
    n_f = n_t = 0
    fouten: list = []
    for f in fasen:
        van, tot = start + timedelta(days=f['from']), start + timedelta(days=f['to'])
        try:
            fid = _post_fase(at, pid, {'title': f['title'], 'startDate': _iso(van), 'dueDate': _iso(tot)})
            n_f += 1
        except ApiFout as e:
            fouten.append(f"{f['title']}: {str(e)[:140]}")
            continue
        for t in f['tasks']:
            try:
                _post_taak(at, pid, {**basis, 'title': t['title'][:255], 'description': t.get('description') or None, 'estimatedHours': t.get('hours'),
                                     'phaseID': fid, 'startDateTime': _iso(van), 'endDateTime': _iso(tot.replace(hour=17))})
                n_t += 1
            except ApiFout as e:
                fouten.append(f"{t['title']}: {str(e)[:140]}")
    if fouten:
        log.info('Template %s: %d fout(en): %s', naam, len(fouten), fouten[:3])
    return {'id': pid, 'name': naam, 'phases': n_f, 'tasks': n_t, 'errors': fouten[:10]}


def zorg_voor(at, niveau: str) -> dict:
    """Standaardtemplate van dit pakket: bestaande gebruiken, anders aanmaken (nooit dubbel, nooit overschrijven)."""
    from . import h_autotask as A
    if niveau not in NAMEN:
        raise ApiFout('Onbekend standaardtemplate.')
    with _lock:
        b = next((x for x in lijst(at) if x['name'].strip().lower() == NAMEN[niveau].lower()), None)
        if b:
            return {**b, 'bestond': True}
        oms = OVER[niveau] if niveau in BEGELEID else f'Standaard-onboarding van Justdata voor het pakket {NAMEN[niveau][11:]}: alles wat bij dit pakket hoort, in logische fasen.'
        return _maak(at, NAMEN[niveau], oms, inhoud(niveau), A._ik(at))


def soort_van_template(at, w) -> str | None:
    """Soort project (nis2 / nen7510) bij een gekozen template ('std:nis2' of een template met die naam)."""
    s = str(w or '')
    if s.startswith('std:'):
        return ('unifi' if s[4:] in _UNIFI else s[4:]) if s[4:] in BEGELEID else None
    try:
        naam = next((x['name'] for x in lijst(at) if str(x['id']) == s), '')
    except Exception:  # noqa: BLE001
        return None
    k = next((k for k, v in BEGELEID.items() if naam.strip().lower() == v[0].lower()), None)
    return 'unifi' if k in _UNIFI else k


def template_id(at, w) -> int:
    """Keuze uit de lijst ('std:extra' of een project-id) -> project-id van het template."""
    s = str(w)
    return int(zorg_voor(at, s[4:])['id']) if s.startswith('std:') else int(s)


def _taak_info(at, titel, oms, uren, wie=None) -> dict:
    """Een taak zoals een medewerker hem moet zien: wat het inhoudt, hoeveel tijd, wie, en waar in de app."""
    from .h_projectwerk import link_info, markeringen, vaste_links
    tekst, marks = markeringen(oms or '')
    app = [x['label'] for x in (link_info(k) for k in (marks['app'] or vaste_links(titel))) if x]
    return {'title': titel or 'Taak', 'description': tekst, 'hours': float(uren) if uren not in (None, '') else None, 'who': wie, 'app': app,
            'collect': bool(marks['info']), 'measure': bool(marks['meting'])}


def inhoud_van(at, w) -> dict:
    """v2.142.1: fasen en taken van een template (ook een standaardtemplate dat nog niet in Autotask staat), met sleutels op titel
    zodat de medewerker bij het maken van een project fasen of taken kan uitvinken."""
    from .h_projecten import WEG, _mensen, fase_sleutel, taak_sleutel
    s = str(w or '')
    fasen: list[dict] = []
    if s.startswith('std:'):
        niveau = s[4:]
        if niveau not in NAMEN:
            raise ApiFout('Onbekend standaardtemplate.')
        bestaand = next((x for x in lijst(at) if x['name'].strip().lower() == NAMEN[niveau].lower()), None)
        if bestaand:
            return inhoud_van(at, bestaand['id'])
        for f in inhoud(niveau):
            fasen.append({'title': f['title'], 'description': '', 'days': f'dag {f["from"]} tot {f["to"]}',
                          'tasks': [_taak_info(at, t['title'], t['description'], t['hours']) for t in f['tasks']]})
        naam, oms = NAMEN[niveau], OVER.get(niveau, '')
    else:
        tid = int(s)
        tpl = at.req('GET', f'Projects/{tid}').get('item') or {}
        naam, oms = tpl.get('projectName') or 'Template', tpl.get('description') or ''
        rf = at.query('Phases', [{'op': 'eq', 'field': 'projectID', 'value': tid}], ['id', 'title', 'description', 'startDate', 'dueDate', 'parentPhaseID'], 500)
        rt = at.query('Tasks', [{'op': 'eq', 'field': 'projectID', 'value': tid}],
                      ['id', 'title', 'description', 'phaseID', 'estimatedHours', 'assignedResourceID', 'startDateTime'], 2000)
        rf = sorted([f for f in rf if not str(f.get('title') or '').startswith(WEG)], key=lambda f: (str(f.get('startDate') or ''), str(f.get('title') or '')))
        rt = sorted([t for t in rt if not str(t.get('title') or '').startswith(WEG)], key=lambda t: (str(t.get('startDateTime') or ''), t['id']))
        mensen = {m['id']: m['name'] for m in _mensen(at)}
        for f in rf:
            fasen.append({'title': f.get('title') or 'Fase', 'description': f.get('description') or '', 'id': f['id'], 'parent': f.get('parentPhaseID'),
                          'tasks': [_taak_info(at, t.get('title'), t.get('description'), t.get('estimatedHours'), mensen.get(t.get('assignedResourceID')))
                                    for t in rt if t.get('phaseID') == f['id']]})
        los = [_taak_info(at, t.get('title'), t.get('description'), t.get('estimatedHours'), mensen.get(t.get('assignedResourceID')))
               for t in rt if t.get('phaseID') not in {f['id'] for f in rf}]
        if los:
            fasen.append({'title': '', 'description': '', 'loose': True, 'tasks': los})
        namen = {f['id']: f['title'] for f in fasen if f.get('id')}
        for f in fasen:   # subfase: sleutel van de ouder erbij, zodat uitvinken van de ouder haar meeneemt
            f['parentKey'] = fase_sleutel(namen.get(f.pop('parent', None))) if f.get('parent') in namen else None
            f.pop('id', None)
    for f in fasen:
        f['key'] = fase_sleutel(f['title'])
        f.setdefault('parentKey', None)
        for t in f['tasks']:
            t['key'] = taak_sleutel(f['title'], t['title'])
    return {'name': naam, 'description': oms, 'phases': fasen, 'hours': round(sum(t['hours'] or 0 for f in fasen for t in f['tasks']), 2),
            'tasks': sum(len(f['tasks']) for f in fasen)}


@api('pr.template.inhoud')
def pr_template_inhoud(c: Ctx, b: dict) -> dict:
    """{templateId}: welke fasen en taken er in het template zitten en wat ze inhouden (alleen lezen)."""
    from . import h_autotask as A
    _zet_auth(c)
    return inhoud_van(A._at(), b.get('templateId'))


@api('pr.template.lijst')
def pr_template_lijst(c: Ctx, b: dict) -> dict:
    from . import h_autotask as A
    _zet_auth(c)
    return {'templates': keuzes(A._at()),
            'standard': [{'key': k, 'name': n, 'phases': len(inhoud(k)), 'tasks': sum(len(f['tasks']) for f in inhoud(k)),
                          'hours': sum(t['hours'] for f in inhoud(k) for t in f['tasks']), 'about': OVER.get(k, ''),
                          'group': groep(k)} for k, n in NAMEN.items()],
            'canEdit': is_sales(c.staat)}


@api('pr.template.standaard')
def pr_template_standaard(c: Ctx, b: dict) -> dict:
    """De drie onboardingtemplates (of {keys}) in Autotask klaarzetten; wat er al is blijft ongemoeid."""
    from . import h_autotask as A
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Templates beheert de directie.')
    at = A._at()
    res = [zorg_voor(at, k) for k in (b.get('keys') or list(NAMEN))]
    nieuw = [x for x in res if not x.get('bestond')]
    c.L(f"Standaardtemplates: {len(nieuw)} aangemaakt ({', '.join(x['name'] for x in nieuw) or 'alles bestond al'}).")
    return {'results': res, 'created': len(nieuw), 'errors': [e for x in nieuw for e in x.get('errors') or []]}


@api('pr.template.verwijzingen')
def pr_template_verwijzingen(c: Ctx, b: dict) -> dict:
    """v2.115: in de bestaande onboardingtemplates (Basis, Extra Veilig, Extra Veilig++) en in templates met dezelfde taken elke taak
    zonder verwijzing de regel 'In de app: ...' geven (ook zichtbaar in Autotask). Alleen aanvullen: niets weghalen of overschrijven."""
    from . import h_autotask as A
    from .h_projecten import _patch_taak
    from .h_projectwerk import markeer
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Templates beheert de directie.')
    at = A._at()
    ids = [x['id'] for x in lijst(at)]
    bij, fout = 0, []
    for i in range(0, len(ids), 100):
        for t in at.query('Tasks', [{'op': 'in', 'field': 'projectID', 'value': ids[i:i + 100]}], ['id', 'projectID', 'title', 'description'], 5000):
            oms = str(t.get('description') or '')
            keys = TAAK_APP.get(str(t.get('title') or '').strip().lower())
            if not keys or '[app:' in oms:
                continue
            try:
                _patch_taak(at, int(t['projectID']), {'id': t['id'], 'description': markeer(oms, keys)[:7900]})
                bij += 1
            except ApiFout as e:
                fout.append(f"{t.get('title')}: {str(e)[:120]}")
    c.L(f'Templateverwijzingen: {bij} taak/taken aangevuld{f", {len(fout)} fout" if fout else ""}.')
    return {'updated': bij, 'errors': fout[:20]}


@api('pr.template.nieuw')
def pr_template_nieuw(c: Ctx, b: dict) -> dict:
    """{name, description?, van?: project-id of 'std:<niveau>'}: nieuw template, leeg of als kopie van een project/template."""
    from . import h_autotask as A
    from .h_projecten import _kopieer
    _zet_auth(c)
    if not is_sales(c.staat):
        raise ApiFout('Templates beheert de directie.')
    at = A._at()
    naam = str(b.get('name') or '').strip()
    if len(naam) < 3:
        raise ApiFout('Geef het template een naam.')
    if any(x['name'].strip().lower() == naam.lower() for x in lijst(at)):
        raise ApiFout('Er is al een template met deze naam.')
    van = str(b.get('van') or '')
    r = _maak(at, naam, str(b.get('description') or ''), inhoud(van[4:]) if van.startswith('std:') else [], A._ik(at))
    if van and not van.startswith('std:'):
        start = datetime.now(timezone.utc).replace(hour=8, minute=0, second=0, microsecond=0)
        r['phases'], r['tasks'], r['errors'] = _kopieer(at, int(van), int(r['id']), start)
    c.L(f"Projecttemplate '{naam}' aangemaakt ({r['phases']} fase(n), {r['tasks']} taak/taken).")
    return r
