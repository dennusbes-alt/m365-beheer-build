"""Tenanthardening (v2.164): onderwerpen met keuzes (variabelen), regels die meten en inrichten, en handmatige stappen.

Een onderwerp (`ONDERWERPEN`) is wat je met de klant bespreekt (bijv. 'Online archief', 'Voorwaardelijke toegang'). Het heeft:
- `vars`: keuzes met standaardwaarde, uitleg en eenheid (bijv. 'Naar het archief na 1 jaar'). De keuzes bepalen wat de regels doen en welke
  regels meedoen (`rules`: sleutel of (sleutel, voorwaarde(v))).
- regels: bestaande Baselines-regels (h_baselineregels.REGELS, dezelfde meting en hetzelfde herstel) of nieuwe regels hieronder (`NIEUW`).
  Nieuwe regels lezen de keuzes uit f['_v'] (meten) en keus['v'] (inrichten).
- `hand`: stappen die de app niet via een API kan zetten (bijv. Copilot-instellingen in het beheercentrum); die worden per klant afgevinkt.
- `func` (functioneel: waarom en wat het oplevert), `notice` (wat medewerkers merken) en `tech(v)` (technische regels voor het technisch ontwerp).

NIET getest met een echte klant: archief/retentie in bulk, Purview-retentie voor Teams, apparaatregistratiebeleid (lokale beheerder, LAPS in Entra),
LAPS- en firewallbeleid in de instellingencatalogus, Edge-favorieten, Tijdelijke toegangspas/passkeys/registratiecampagne, Defender-kwetsbaarheden.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from datetime import datetime, timezone

from . import h_baselineregels as B
from . import klussen
from .clients import ApiFout, parallel

log = logging.getLogger('m365beheer')
BETA = 'https://graph.microsoft.com/beta'
VOOR = 'Justdata - '
G = '#microsoft.graph.'
CAT = BETA + '/deviceManagement/configurationPolicies'
DEVREG = BETA + '/policies/deviceRegistrationPolicy'
AUTOPILOT = BETA + '/deviceManagement/windowsAutopilotDeploymentProfiles'
BEDRIJFSPORTAAL = '9WZDNCRFJ3PZ'
TAG_ARCHIEF = VOOR + 'Naar archief'
TAG_WEG = VOOR + 'Verwijderen'
MRM_BELEID = VOOR + 'Archief en retentie'
TEAMS_BELEID = VOOR + 'Teams bewaren'
FW_NAAM = VOOR + 'Windows Firewall'
LAPS_NAAM = VOOR + 'Windows LAPS'
FAV_NAAM = VOOR + 'Edge favorieten'
UITLEG = 'Gemaakt door Justdata beheer (Tenanthardening). Niet handmatig aanpassen.'

GROEPEN = ['Identiteit en toegang', 'E-mail en archief', 'Teams en samenwerking', 'Apparaten', 'Beveiliging en monitoring', 'Copilot']
ACTIE_NL = {'KeepAndDelete': 'bewaren en daarna verwijderen', 'Keep': 'alleen bewaren (niet automatisch verwijderen)', 'Delete': 'na de termijn verwijderen'}


# =====================================================================================================
# Extra feiten (bovenop h_baselineregels.BRONNEN), elk los: mislukt er een, dan meet alleen die regel 'onbekend'
# =====================================================================================================
def _mbx(c) -> dict:
    """Postvakken met archief en retentiebeleid, plus de MRM-tags en -beleidsregels."""
    if not c.exo_ok:
        raise ApiFout('Exchange niet verbonden')
    from .h_retentie import _lijst
    return _lijst(c)


def _ipps(c):
    from . import h_beleidsoorten as BS   # via de module: de testmodus vervangt _ipps
    return BS._ipps(c)


def _pret(c) -> dict:
    """Bewaarbeleid van Purview uit alle drie de lijsten. Teams-beleid staat niet in de gewone lijst (die vraagt -TeamsPolicyOnly), nieuw
    Teams-beleid maakt Microsoft alleen nog als 'App'-beleid, en zonder -DistributionDetail blijven de locaties leeg."""
    ip = _ipps(c)
    r = parallel({'pol': lambda: ip.run('Get-RetentionCompliancePolicy', DistributionDetail=True),
                  'teams': lambda: ip.run('Get-RetentionCompliancePolicy', DistributionDetail=True, TeamsPolicyOnly=True),
                  'app': lambda: ip.run('Get-AppRetentionCompliancePolicy', DistributionDetail=True),
                  'rule': lambda: ip.run('Get-RetentionComplianceRule'), 'apprule': lambda: ip.run('Get-AppRetentionComplianceRule')})
    for k, v in r.items():
        if isinstance(v, Exception) and k != 'teams':
            raise v
    d = {k: [x for x in v or [] if isinstance(x, dict)] if not isinstance(v, Exception) else [] for k, v in r.items()}
    pol, gezien = [], set()
    for x, app in [(x, False) for x in d['pol'] + d['teams']] + [(x, True) for x in d['app']]:
        sleutel = str(x.get('Guid') or x.get('Name'))
        if sleutel not in gezien:
            gezien.add(sleutel)
            pol.append({**x, '_app': app})
    return {'pol': pol, 'rule': [{**x, '_app': False} for x in d['rule']] + [{**x, '_app': True} for x in d['apprule']]}


def _labels(c) -> dict:
    ip = _ipps(c)
    r = parallel({'label': lambda: ip.run('Get-Label'), 'pol': lambda: ip.run('Get-LabelPolicy')})
    if isinstance(r['label'], Exception):
        raise r['label']
    from .h_labeluitleg import niet_overgenomen
    return {'label': r['label'] or [], 'pol': [] if isinstance(r['pol'], Exception) else r['pol'] or [], 'mis': niet_overgenomen(c.tid)}


def _teams(c) -> list[dict]:
    """Alle Teams met het aantal eigenaren en gasten (Graph $batch, 20 per aanvraag)."""
    lijst = c.g.all("/groups?$filter=resourceProvisioningOptions/Any(x:x eq 'Team')&$select=id,displayName,visibility,createdDateTime&$top=999")[:300]
    if not lijst:
        return []
    eig = c.g.batch_all([f"/groups/{t['id']}/owners?$select=id,displayName,userType" for t in lijst])
    try:
        led = c.g.batch_all([f"/groups/{t['id']}/members?$select=id,userType&$top=999" for t in lijst])
    except Exception:  # noqa: BLE001 - gasten zijn extra informatie
        led = [[] for _ in lijst]
    uit = []
    for t, o, m in zip(lijst, eig, led):
        o = o if isinstance(o, list) else []
        m = m if isinstance(m, list) else []
        uit.append({'id': t['id'], 'name': t.get('displayName') or '', 'visibility': t.get('visibility') or '',
                    'owners': len([x for x in o if str(x.get('userType') or 'Member') != 'Guest']),
                    'guests': len([x for x in m if str(x.get('userType') or '') == 'Guest']), 'members': len(m)})
    return sorted(uit, key=lambda x: x['name'].lower())


MOBAPPS = BETA + '/deviceAppManagement/mobileApps'
_PORTAAL_ID: dict[str, str] = {}   # tid -> net toegevoegde Bedrijfsportal (de lijst van Intune loopt soms achter)


def _wingets(c) -> list[dict]:
    lijst = c.g.all(MOBAPPS + "?$filter=isof('microsoft.graph.winGetApp')&$expand=assignments")
    los = {a['id'] for a in lijst if not a.get('packageIdentifier')}   # de lijst geeft dit kenmerk niet altijd mee: dan per app
    nieuw = _PORTAAL_ID.get(str(c.tid))
    if nieuw and not any(a['id'] == nieuw and a.get('packageIdentifier') and a.get('assignments') for a in lijst):
        los.add(nieuw)
    if los:
        r = parallel({i: (lambda i=i: c.g.get(f'{MOBAPPS}/{i}?$expand=assignments')) for i in los})
        vol = {i: x for i, x in r.items() if isinstance(x, dict) and x.get('id')}
        lijst = [a for a in lijst if a['id'] not in vol] + list(vol.values())
    return lijst


def _fav(c) -> dict | None:
    """Het eigen favorietenbeleid met de instellingen (om te zien of de lijst overeenkomt met de keuze)."""
    lijst = c.g.all(CAT + f"?$filter=name eq '{FAV_NAAM}'&$expand=assignments")
    if not lijst:
        return None
    p = lijst[0]
    p['settings'] = c.g.all(f"{CAT}('{p['id']}')/settings?$top=100")
    return p


def _vuln(c) -> dict:
    """Microsoft Defender (Defender for Business / Endpoint): blootstellingsscore en kwetsbaarheden die apparaten van de klant raken."""
    from .h_aibeheer import _mde
    try:
        score = _mde(c, 'GET', '/exposureScore')
        kw = _mde(c, 'GET', '/vulnerabilities?$top=8000')
    except ApiFout as e:
        return {'available': False, 'reason': _mde_reden(str(e))}
    lijst = [x for x in kw.get('value') or [] if int(x.get('exposedMachines') or 0) > 0]
    tel = {s: sum(str(x.get('severity')) == s for x in lijst) for s in ('Critical', 'High', 'Medium', 'Low')}
    top = sorted(lijst, key=lambda x: ({'Critical': 0, 'High': 1, 'Medium': 2}.get(str(x.get('severity')), 3), -int(x.get('exposedMachines') or 0)))[:25]
    try:
        aanb = [{'t': str(a.get('recommendationName') or ''), 'n': int(a.get('exposedMachinesCount') or 0), 'sev': str(a.get('severityScore') or '')}
                for a in (_mde(c, 'GET', '/recommendations?$top=200').get('value') or []) if str(a.get('status') or 'Active') == 'Active'][:15]
    except ApiFout:
        aanb = []
    sc = score.get('score')
    return {'available': True, 'score': round(sc) if isinstance(sc, (int, float)) else sc, 'count': tel, 'total': len(lijst), 'recommendations': aanb,
            'top': [{'id': str(x.get('id') or ''), 'name': str(x.get('name') or x.get('id') or ''), 'sev': str(x.get('severity') or ''),
                     'n': int(x.get('exposedMachines') or 0), 'exploit': bool(x.get('publicExploit') or x.get('exploitVerified'))} for x in top]}


def _mde_reden(t: str) -> str:
    t2 = t.lower()
    if '403' in t2 or 'forbidden' in t2 or 'scope' in t2 or 'permission' in t2:
        return ('Geen toegang tot de kwetsbaarheden in Microsoft Defender. Nodig: Defender for Business of Defender for Endpoint bij de klant, '
                "de GDAP-rol Security Reader of Security Administrator, en het Defender-recht 'Vulnerability.Read' op de app van Justdata "
                "(nog niet toegevoegd). Tot die tijd de kwetsbaarheden nalopen in het Defender-portaal (Kwetsbaarheidsbeheer).")
    if 'toestemming' in t2 or 'defender for business' in t2:
        return t[:300]
    return f'Microsoft Defender kon niet worden gelezen: {t[:200]}'


def _patch(c) -> dict:
    """Patchstatus uit Datto RMM voor de site van deze klant (via de koppeling klant -> Autotask-bedrijf -> Datto-site)."""
    from . import h_apparatenrapport as AR
    org, _naam = AR._org_van_tenant(c.tid, getattr(c.t, 'naam', '') or '')
    try:
        alle = AR._datto()
    except ApiFout as e:
        return {'available': False, 'reason': str(e)}
    eigen = [d for d in alle if d['org'] == org]
    if not eigen:
        return {'available': False, 'absent': True, 'reason': 'Deze klant heeft geen apparaten in Datto RMM.'}
    tel = {k: sum(d['patchState'] == k for d in eigen) for k in ('ok', 'achter', 'geen', 'onbekend')}
    return {'available': True, 'total': len(eigen), 'count': tel,
            'behind': [{'name': d['name'], 'status': d['patchStatus'], 'user': d['user'], 'last': d['last']} for d in eigen if d['patchState'] != 'ok'][:60]}


def geen_datto(c) -> bool:
    """True als deze klant zeker geen apparaten in Datto RMM heeft (v2.169.5): dan telt het updatebeleid uit Intune. Datto niet te lezen: False."""
    return bool(_patch(c).get('absent'))


def MET_DATTO(v: dict) -> bool:   # voorwaarden voor `rules` bij een onderwerp
    return not v.get('_geen_datto')


def ZONDER_DATTO(v: dict) -> bool:
    return bool(v.get('_geen_datto'))


VOORWAARDE_NL = {MET_DATTO: 'bij klanten met Datto RMM', ZONDER_DATTO: 'bij klanten zonder Datto RMM'}


EXTRA_BRONNEN = {
    'mbx': lambda c, k: _mbx(c),
    'pret': lambda c, k: _pret(c),
    'labels': lambda c, k: _labels(c),
    'teams': lambda c, k: _teams(c),
    'devreg': lambda c, k: c.g.get(DEVREG),
    'ap': lambda c, k: c.g.all(AUTOPILOT) if k.get('intune') else [],
    'wg': lambda c, k: _wingets(c) if k.get('intune') else [],
    'fav': lambda c, k: _fav(c) if k.get('intune') else None,
    'vuln': lambda c, k: _vuln(c),
    'patch': lambda c, k: _patch(c),
}
B.BRONNEN.update(EXTRA_BRONNEN)


# =====================================================================================================
# Keuzes (variabelen)
# =====================================================================================================
def V(k, t, soort, std, uitleg='', **x) -> dict:
    """Een keuze: sleutel, vraag, soort (bool/int/choice/text/list), standaardwaarde, uitleg; x: unit, min, max, opts [(waarde, label)], als (sleutel)."""
    return {'k': k, 't': t, 'type': soort, 'def': std, 'help': uitleg, **x}


def standaard(topics: list[str] | None = None) -> dict:
    return {v['k']: v['def'] for o in ONDERWERPEN if topics is None or o['key'] in topics for v in o['vars']}


def schoon(v: dict) -> dict:
    """Keuzes uit de interface controleren en aanvullen met de standaard (onbekende sleutels vallen weg)."""
    uit = standaard()
    alle = {x['k']: x for o in ONDERWERPEN for x in o['vars']}
    for k, w in (v or {}).items():
        d = alle.get(k)
        if not d:
            continue
        if d['type'] == 'bool':
            uit[k] = bool(w)
        elif d['type'] == 'int':
            try:
                n = int(w)
            except (TypeError, ValueError):
                continue
            uit[k] = max(d.get('min', 0), min(d.get('max', 100000), n))
        elif d['type'] == 'choice':
            if w in [o[0] for o in d['opts']]:
                uit[k] = w
        elif d['type'] == 'text':
            uit[k] = str(w or '').strip()[:200]
        elif d['type'] == 'list':
            uit[k] = [{'name': str(x.get('name') or '').strip()[:80], 'url': str(x.get('url') or '').strip()[:400]}
                      for x in (w or []) if isinstance(x, dict) and str(x.get('url') or '').strip().lower().startswith(('https://', 'http://'))][:60]
    return uit


def waarde_tekst(var: dict, w) -> str:
    """Een keuze in gewone taal (voor de documenten)."""
    if var['type'] == 'bool':
        return 'Ja' if w else 'Nee'
    if var['type'] == 'choice':
        return next((o[1] for o in var['opts'] if o[0] == w), str(w))
    if var['type'] == 'int':
        return f"{w} {var.get('unit', '')}".strip()
    if var['type'] == 'list':
        return ', '.join(f"{x['name'] or x['url']}" for x in w or []) or '(geen)'
    return str(w) if w not in (None, '') else '(standaard)'


# =====================================================================================================
# Nieuwe regels: E-mail en archief
# =====================================================================================================
def _doel_postvakken(f: dict, gedeeld: bool) -> list[dict] | None:
    m = f.get('mbx')
    if m is None:
        return None
    return [x for x in m.get('mailboxes') or [] if x.get('type') == 'Gebruiker' or (gedeeld and x.get('type') == 'Gedeeld')]


def _archief(f):
    v = f.get('_v') or {}
    lijst = _doel_postvakken(f, bool(v.get('archief_gedeeld')))
    if lijst is None:
        return B._geen_exo(f) if f.get('exo') is None else ('onbekend', 'De postvakken konden niet worden gelezen.')
    zonder = [x for x in lijst if not x.get('archive')]
    org = bool((f.get('mbx') or {}).get('autoExpandOrg'))
    extra = ''
    if v.get('archief_uitbreidend') and not org:
        extra = ' Automatisch uitbreidend archief staat nog uit.'
    if not lijst:
        return 'ok', 'Er zijn geen postvakken om een archief voor aan te zetten.'
    if zonder or extra:
        namen = ', '.join(x['mail'] for x in zonder[:5]) + (f' en {len(zonder) - 5} meer' if len(zonder) > 5 else '')
        return 'afwijking', (f'{len(lijst) - len(zonder)} van {len(lijst)} postvakken hebben een online archief' + (f' (nog niet: {namen}).' if zonder else '.') + extra)
    return 'ok', f'Alle {len(lijst)} postvakken hebben een online archief.' + (' Automatisch uitbreidend archief staat aan.' if org else '')


def _archief_zet(c, k):
    v = k.get('v') or {}
    m = _mbx(c)
    lijst = [x for x in m['mailboxes'] if x['type'] == 'Gebruiker' or (v.get('archief_gedeeld') and x['type'] == 'Gedeeld')]
    zonder = [x for x in lijst if not x['archive']]
    goed, fout = 0, []

    def een(x):
        c.x.run('Enable-Mailbox', Identity=x['mail'], Archive=True)
        return x['mail']
    r = parallel({x['mail']: (lambda x=x: een(x)) for x in zonder}) if zonder else {}
    for mail, uit in r.items():
        if isinstance(uit, Exception):
            fout.append(f'{mail}: {str(uit)[:120]}')
        else:
            goed += 1
            c.L(f'{mail}: online archief aangezet.')
    tekst = f'Online archief aangezet voor {goed} postvak{"" if goed == 1 else "ken"}.' if goed else 'Alle postvakken hadden al een archief.'
    if v.get('archief_uitbreidend') and not m.get('autoExpandOrg'):
        c.x.run('Set-OrganizationConfig', AutoExpandingArchive=True)
        c.L('Automatisch uitbreidend archief aangezet voor de hele organisatie (kan niet meer uit).')
        tekst += ' Automatisch uitbreidend archief staat aan.'
    c.t.weg('retentie')
    if fout and not goed and zonder:
        raise ApiFout('Online archief aanzetten lukte niet: ' + '; '.join(fout[:4]))
    if fout:
        tekst += f" Niet gelukt bij {len(fout)}: {'; '.join(fout[:3])}"
    return tekst


def _mrm_dagen(v: dict) -> tuple[int, int]:
    return int(v.get('naar_archief_jaar') or 1) * 365, int(v.get('verwijderen_jaar') or 10) * 365


def _mrm(f):
    v = f.get('_v') or {}
    m = f.get('mbx')
    if m is None:
        return 'onbekend', 'De retentie-instellingen van Exchange konden niet worden gelezen.'
    arch, weg = _mrm_dagen(v)
    tags = {t['name']: t for t in m.get('tags') or []}
    pol = next((p for p in m.get('policies') or [] if p['name'] == MRM_BELEID), None)
    mis = []
    ta, tw = tags.get(TAG_ARCHIEF), tags.get(TAG_WEG)
    if not ta or ta.get('days') != arch or ta.get('action') != 'MoveToArchive':
        mis.append(f'tag "naar archief na {arch // 365} jaar"')
    if not tw or tw.get('days') != weg or tw.get('action') != 'DeleteAndAllowRecovery':
        mis.append(f'tag "verwijderen na {weg // 365} jaar"')
    if not pol:
        mis.append(f"retentiebeleid '{MRM_BELEID}'")
    elif not {TAG_ARCHIEF, TAG_WEG} <= set(pol.get('tags') or []):
        mis.append('de tags in het retentiebeleid')
    elif not pol.get('default'):
        mis.append('het beleid als standaard voor nieuwe postvakken')
    lijst = _doel_postvakken(f, bool(v.get('ret_gedeeld'))) or []
    zonder = [x for x in lijst if x.get('policy') != MRM_BELEID]
    if zonder:
        mis.append(f'{len(zonder)} van {len(lijst)} postvakken op dit beleid')
    if mis:
        return 'afwijking', 'Nog niet geregeld: ' + ', '.join(mis) + '.'
    return 'ok', f'Na {arch // 365} jaar naar het archief, na {weg // 365} jaar verwijderd; geldt voor alle {len(lijst)} postvakken en nieuwe postvakken.'


def _mrm_zet(c, k):
    v = k.get('v') or {}
    arch, weg = _mrm_dagen(v)
    if weg <= arch:
        raise ApiFout('Verwijderen moet later zijn dan naar het archief verplaatsen.')
    m = _mbx(c)
    x = c.x
    tags = {t['name']: t for t in m['tags']}
    gedaan = []
    for naam, dagen, actie, uitleg in ((TAG_ARCHIEF, arch, 'MoveToArchive', f'Na {arch // 365} jaar naar het online archief.'),
                                      (TAG_WEG, weg, 'DeleteAndAllowRecovery', f'Na {weg // 365} jaar verwijderd (nog 14 dagen herstelbaar).')):
        p = {'AgeLimitForRetention': f'{dagen}.00:00:00', 'RetentionAction': actie, 'RetentionEnabled': True, 'Comment': uitleg}
        if naam in tags:
            x.run('Set-RetentionPolicyTag', Identity=naam, Confirm=False, **p)
        else:
            x.run('New-RetentionPolicyTag', Name=naam, Type='All', **p)
        gedaan.append(f"tag '{naam}' ({dagen // 365} jaar)")
    pol = next((p for p in m['policies'] if p['name'] == MRM_BELEID), None)
    if pol:
        links = list(dict.fromkeys([*(t for t in pol['tags'] if t not in (TAG_ARCHIEF, TAG_WEG) and not _is_dpt(tags.get(t))), TAG_ARCHIEF, TAG_WEG]))
        x.run('Set-RetentionPolicy', Identity=MRM_BELEID, RetentionPolicyTagLinks=links, Confirm=False)
    else:
        x.run('New-RetentionPolicy', Name=MRM_BELEID, RetentionPolicyTagLinks=[TAG_ARCHIEF, TAG_WEG])
    gedaan.append(f"beleid '{MRM_BELEID}'")
    try:
        x.run('Set-RetentionPolicy', Identity=MRM_BELEID, IsDefault=True, Confirm=False)
        gedaan.append('standaard voor nieuwe postvakken')
    except ApiFout as e:
        c.L(f'Retentiebeleid als standaard: {e}')
    lijst = [y for y in m['mailboxes'] if y['type'] == 'Gebruiker' or (v.get('ret_gedeeld') and y['type'] == 'Gedeeld')]
    zonder = [y for y in lijst if y['policy'] != MRM_BELEID]
    r = parallel({y['mail']: (lambda y=y: x.run('Set-Mailbox', Identity=y['mail'], RetentionPolicy=MRM_BELEID)) for y in zonder}) if zonder else {}
    fout = [f'{mail}: {str(u)[:100]}' for mail, u in r.items() if isinstance(u, Exception)]
    gedaan.append(f'{len(zonder) - len(fout)} postvak{"" if len(zonder) - len(fout) == 1 else "ken"} op het beleid gezet')
    c.L('Archief en retentie: ' + ', '.join(gedaan) + '.')
    c.t.weg('retentie')
    tekst = 'Ingesteld: ' + ', '.join(gedaan) + '. Exchange verwerkt dit binnen 7 dagen per postvak.'
    if fout:
        tekst += f" Niet gelukt bij {len(fout)}: {'; '.join(fout[:3])}"
    return tekst


def _is_dpt(t: dict | None) -> bool:
    """Een standaardtag (hele postvak) met dezelfde actie mag maar één keer in een beleid: oude eigen standaardtags vallen eruit."""
    return bool(t) and t.get('type') == 'All' and t.get('action') in ('MoveToArchive', 'DeleteAndAllowRecovery', 'PermanentlyDelete')


# =====================================================================================================
# Teams en samenwerking
# =====================================================================================================
def _alle_loc(v) -> bool:
    lijst = v if isinstance(v, list) else [v] if v else []
    return any(str((x.get('Name') or x.get('DisplayName') or x.get('Identity')) if isinstance(x, dict) else x).lower() == 'all' for x in lijst)


# deel: (keuze, naam, naam van ons beleid, waarde voor -Applications, andere waarden die hetzelfde dekken, oude locatie, nieuwe locatie)
TEAMS_DEEL = (('teams_chats', 'chats', TEAMS_BELEID + ' (chats)', 'User:TeamsChatUserInteractions', ('User:MicrosoftTeams',), 'TeamsChatLocation', 'ExchangeLocation'),
              ('teams_kanalen', 'kanaalberichten', TEAMS_BELEID + ' (kanalen)', 'Group:MicrosoftTeams', (), 'TeamsChannelLocation', 'ModernGroupLocation'))


def _apps(p: dict) -> set[str]:
    """['User:A,B', 'Group:C'] -> {'user:a', 'user:b', 'group:c'}"""
    uit = set()
    v = p.get('Applications')
    for x in v if isinstance(v, list) else str(v or '').split(';'):
        soort, _, namen = str(x).partition(':')
        uit |= {f"{soort}:{n.split(':')[-1].strip()}".lower() for n in namen.split(',') if n.strip()}
    return uit


def _teams_delen(d: dict, v: dict) -> list[dict]:
    """Per gekozen deel (chats, kanaalberichten): ons beleid met zijn regel en wat eraan mankeert, of ander beleid dat het deel al dekt."""
    dagen, actie = int(v.get('teams_jaar') or 10) * 365, v.get('teams_actie', 'KeepAndDelete')
    uit = []
    for keuze, naam, beleid, app, ook, oud, nieuw in TEAMS_DEEL:
        if not v.get(keuze, True):
            continue
        waarden = {x.lower() for x in (app, *ook)}
        dekt = [p for p in d['pol'] if (waarden & _apps(p) if p['_app'] else p.get(oud))]
        eigen = next((p for p in d['pol'] if p['_app'] and p.get('Name') == beleid), None) or next((p for p in dekt if p.get('Name') == TEAMS_BELEID), None)
        mis, regel = [], None
        if eigen:
            loc = nieuw if eigen['_app'] else oud
            regel = next((r for r in d['rule'] if r['_app'] == eigen['_app'] and str(r.get('Policy') or '-') in (eigen.get('Name'), str(eigen.get('Guid') or ''))), None)
            if not _alle_loc(eigen.get(loc)):
                mis.append('geldt niet voor iedereen')
            if not regel or str(regel.get('RetentionDuration')) != str(dagen) or str(regel.get('RetentionComplianceAction') or '') != actie:
                mis.append('andere bewaartermijn')
            if eigen.get('Enabled') is False:
                mis.append('staat uit')
        uit.append({'naam': naam, 'beleid': beleid, 'app': app, 'loc': nieuw, 'eigen': eigen, 'regel': regel, 'mis': mis,
                    'ander': [str(p.get('Name')) for p in dekt if p is not eigen and p.get('Enabled') is not False] if not eigen else []})
    return uit


def _teams_ret(f):
    v = f.get('_v') or {}
    d = f.get('pret')
    if d is None:
        return 'onbekend', 'Purview (Security & Compliance) kon niet worden gelezen.' + (f" ({f['_fout']['pret']})" if (f.get('_fout') or {}).get('pret') else '')
    delen = _teams_delen(d, v)
    if not delen:
        return 'onbekend', 'Er is geen keuze gemaakt: kies chats en/of kanaalberichten.'
    leeg = [x['naam'] for x in delen if not x['eigen'] and not x['ander']]
    fout = [f"{x['naam']} ({', '.join(x['mis'])})" for x in delen if x['mis']]
    if leeg or fout:
        return 'afwijking', ' '.join(t for t in (
            f"Er is geen retentiebeleid voor Teams-{' en '.join(leeg)}: die worden niet bewaard (en niet opgeruimd)." if leeg else '',
            f"Het beleid wijkt af voor {' en '.join(fout)}." if fout else '') if t)
    ander = sorted({n for x in delen for n in x['ander']})
    if ander:
        return 'ok', f"Er is al Purview-retentie voor Teams: {', '.join(ander[:3])}. Controleer of de termijn klopt met de afspraak."
    return 'ok', f"Teams-berichten: {ACTIE_NL.get(v.get('teams_actie', 'KeepAndDelete'))}, termijn {int(v.get('teams_jaar') or 10)} jaar."


def _teams_regel(ip, x: dict, pre: str, dagen: int, actie: str) -> None:
    """De bewaartermijn bij het beleid. Vlak na het aanmaken kent Microsoft het beleid soms nog niet: dan even wachten."""
    if x['regel']:
        ip.run(f'Set-{pre}RetentionComplianceRule', Identity=str(x['regel'].get('Guid') or x['regel'].get('Name')), RetentionDuration=dagen, RetentionComplianceAction=actie)
        return
    naam = str((x['eigen'] or {}).get('Name') or x['beleid'])
    for i in range(4):
        try:
            ip.run(f'New-{pre}RetentionComplianceRule', Name=naam + ' - regel', Policy=naam, RetentionDuration=dagen, RetentionComplianceAction=actie,
                   ExpirationDateOption='CreationAgeInDays')
            return
        except ApiFout as e:
            if i == 3 or not re.search(r"not found|couldn't find|can't find|doesn't exist|does not exist|no policy", str(e), re.I):
                raise
            time.sleep(5 + 5 * i)


def _teams_ret_zet(c, k):
    v = k.get('v') or {}
    ip = _ipps(c)
    dagen = int(v.get('teams_jaar') or 10) * 365
    actie = v.get('teams_actie', 'KeepAndDelete')
    delen = _teams_delen(_pret(c), v)
    if not delen:
        raise ApiFout('Kies chats en/of kanaalberichten.')
    klaar, fouten = [], []
    for x in delen:
        if x['ander'] or (x['eigen'] and not x['mis']):   # al geregeld, of beleid van de klant zelf: niet aankomen
            continue
        eigen = x['eigen']
        pre = 'App' if not eigen or eigen['_app'] else ''
        try:
            if not eigen:
                ip.run('New-AppRetentionCompliancePolicy', Name=x['beleid'], Applications=[x['app']], Enabled=True, Comment=UITLEG, **{x['loc']: 'All'})
                c.L(f"Purview: retentiebeleid '{x['beleid']}' aangemaakt.")
            elif 'geldt niet voor iedereen' in x['mis'] or 'staat uit' in x['mis']:
                loc = {'Add' + (x['loc'] if pre else 'TeamsChatLocation' if x['naam'] == 'chats' else 'TeamsChannelLocation'): 'All'} if 'geldt niet voor iedereen' in x['mis'] else {}
                ip.run(f'Set-{pre}RetentionCompliancePolicy', Identity=eigen['Name'], Enabled=True, **loc)
            _teams_regel(ip, x, pre, dagen, actie)
            klaar.append(x['naam'])
        except ApiFout as e:   # lukt het ene deel niet, dan het andere wel
            fouten.append(f"{x['naam']}: {str(e)[:200]}")
    if fouten:
        raise ApiFout('Niet gelukt voor ' + '; '.join(fouten) + (f". Wel gelukt: {', '.join(klaar)}." if klaar else ''))
    c.L(f"Purview: Teams-berichten {ACTIE_NL.get(actie)} na {dagen // 365} jaar.")
    return f"Teams-retentie ingesteld: {ACTIE_NL.get(actie)}, {dagen // 365} jaar. Microsoft past dit binnen 1 tot 7 dagen toe."


def _teams_eigenaar(f):
    v = f.get('_v') or {}
    t = f.get('teams')
    if t is None:
        return 'onbekend', 'De Teams konden niet worden gelezen.'
    if not t:
        return 'ok', 'Er zijn (nog) geen Teams.'
    nodig = int(v.get('teams_min_eigenaren') or 2)
    geen = [x for x in t if x['owners'] == 0]
    te_weinig = [x for x in t if 0 < x['owners'] < nodig]
    if geen or te_weinig:
        delen = []
        if geen:
            delen.append(f"{len(geen)} zonder eigenaar ({', '.join(x['name'] for x in geen[:4])}{'...' if len(geen) > 4 else ''})")
        if te_weinig:
            delen.append(f'{len(te_weinig)} met minder dan {nodig} eigenaren')
        return 'afwijking', f"Van de {len(t)} Teams: " + '; '.join(delen) + '.'
    return 'ok', f'Alle {len(t)} Teams hebben minstens {nodig} eigenaren.'


def _groep_verloop(f):
    v = f.get('_v') or {}
    p = f.get('gverloop')
    if p is None:
        return 'onbekend', 'Het verloopbeleid voor groepen kon niet worden gelezen.'
    dagen = int(v.get('groep_verloop') or 0)
    eigen = p[0] if p else None
    if eigen and int(eigen.get('groupLifetimeInDays') or 0) == dagen and eigen.get('managedGroupTypes') == 'All':
        return 'ok', f'Ongebruikte groepen en Teams verlopen na {dagen} dagen als de eigenaar ze niet verlengt.'
    if eigen:
        return 'afwijking', f"Verloopbeleid staat op {eigen.get('groupLifetimeInDays')} dagen ({eigen.get('managedGroupTypes')}), gekozen is {dagen} dagen voor alle groepen."
    return 'afwijking', 'Er is geen verloopbeleid: ongebruikte groepen en Teams blijven altijd bestaan.'


def _groep_verloop_zet(c, k):
    v = k.get('v') or {}
    dagen = int(v.get('groep_verloop') or 0)
    if 0 < dagen < 30:
        raise ApiFout(f'Microsoft laat groepen op zijn vroegst na 30 dagen verlopen; gekozen is {dagen}. Kies bij de keuzes 30 dagen of meer, of 0 voor niet laten verlopen.')
    p = c.g.all('/groupLifecyclePolicies')
    mail = str(v.get('groep_verloop_mail') or '').strip()
    body = {'groupLifetimeInDays': dagen, 'managedGroupTypes': 'All', 'alternateNotificationEmails': mail}
    if p:
        c.g.patch(f"/groupLifecyclePolicies/{p[0]['id']}", body)
    else:
        c.g.post('/groupLifecyclePolicies', body)
    return f'Verloopbeleid: groepen en Teams verlopen na {dagen} dagen zonder verlenging door de eigenaar (actieve groepen worden vanzelf verlengd).'


B.BRONNEN['gverloop'] = lambda c, k: c.g.all('/groupLifecyclePolicies')


# =====================================================================================================
# Apparaten
# =====================================================================================================
def _devreg_lees(f) -> dict | None:
    return f.get('devreg')


def _geen_admin(f):
    d = _devreg_lees(f)
    if d is None:
        return 'onbekend', 'Het beleid voor apparaatregistratie kon niet worden gelezen.'
    soort = str((((d.get('azureADJoin') or {}).get('localAdmins') or {}).get('registeringUsers') or {}).get('@odata.type') or '')
    if soort.endswith('noDeviceRegistrationMembership'):
        return 'ok', 'Wie een computer aan Entra koppelt, wordt geen lokale beheerder.'
    return 'afwijking', 'Wie een computer aan Entra koppelt, wordt automatisch lokale beheerder (en kan dus alles installeren).'


_DEVREG_HAND = 'Lukt dat niet, zet het dan handmatig: Entra-beheercentrum > Apparaten > Apparaatinstellingen > '
_DEVREG_SLOT = threading.Lock()
_DEVREG_KORT: dict[str, list] = {}   # tid -> [(tijd, wijziging)]: Microsoft wil steeds het hele beleid terug en leest soms nog de oude stand


def _geweigerd(e: ApiFout) -> bool:
    return getattr(e, 'status', 0) in (401, 403) or any(x in str(e).lower() for x in ('authoriz', 'forbidden', 'insufficient privileges'))


def _devreg_zet(c, wijzig, waar: str) -> None:
    """Beleid voor apparaatregistratie wijzigen. v2.169.4: ontbreekt het recht in de koppeling van deze klant, dan vult de app dat aan; weigert
    Microsoft daarna nog (rol), dan met het beheeraccount van de klant, of met de vraag om daarmee in te loggen. Tijdelijke fouten: opnieuw."""
    from .auth import RECHT_DEVREG
    from .koppeling import recht_erbij
    HC = B.HC
    tid = str(c.tid)
    with _DEVREG_SLOT:
        kort = [(t, w) for t, w in _DEVREG_KORT.get(tid) or [] if time.time() - t < 300]
        aangevuld, geweigerd = None, 0
        for poging in range(8):
            g = HC.klant_graph(c) or c.g
            try:
                d = g.get(DEVREG)
                d.pop('@odata.context', None)
                for _, w in kort:
                    w(d)
                wijzig(d)
                g.req('PUT', DEVREG, d)
                break
            except ApiFout as e:
                if _geweigerd(e):
                    if aangevuld is None:
                        klussen.stap(c, 'Ontbrekend recht aanvullen bij deze klant')
                        aangevuld = recht_erbij(c.t, c.staat.auth, RECHT_DEVREG)
                        if aangevuld:
                            continue
                    geweigerd += 1
                    if aangevuld and geweigerd < 3:   # het nieuwe recht werkt soms pas na enkele seconden
                        time.sleep(8)
                        continue
                    if HC.klant_graph(c) is None:
                        raise HC.RolOntbreekt('Microsoft weigert dit voor het Justdata-account. Log in met een Global Administrator van de klant en richt '
                                              'daarna opnieuw in. ' + _DEVREG_HAND + waar + '.', 403) from e
                    raise ApiFout('Microsoft weigert dit, ook met het beheeraccount van de klant' + ('' if aangevuld else
                                  f" (het recht '{RECHT_DEVREG}' kon niet aan de koppeling worden toegevoegd)") + '. ' + _DEVREG_HAND + waar + '.', 403) from e
                if not HC.authz_druk(e) or poging == 7:
                    raise
                time.sleep(min(3 * 2 ** poging, 20))
        _DEVREG_KORT[tid] = kort + [(time.time(), wijzig)]


def _geen_admin_zet(c, k):
    def w(d):
        aj = d.setdefault('azureADJoin', {})
        la = aj.setdefault('localAdmins', {})
        la['registeringUsers'] = {'@odata.type': G + 'noDeviceRegistrationMembership'}
        la.setdefault('enableGlobalAdmins', True)
    _devreg_zet(c, w, "'Registrerende gebruiker wordt als lokale beheerder toegevoegd' op 'Geen'")
    return 'Wie een computer koppelt, wordt geen lokale beheerder meer (geldt voor nieuw gekoppelde computers).'


def _ap_standaard(f):
    ap = f.get('ap')
    if ap is None:
        return 'onbekend', 'De Autopilot-profielen konden niet worden gelezen.'
    if not ap:
        return 'ok', 'Er zijn geen Autopilot-profielen (computers worden niet via Autopilot klaargezet).'
    fout = [p for p in ap if str(_oobe(p).get('userType') or '').lower() != 'standard']
    if fout:
        return 'afwijking', f"In {len(fout)} van {len(ap)} Autopilot-profielen wordt de gebruiker beheerder: {', '.join(str(p.get('displayName')) for p in fout[:4])}."
    return 'ok', f'In alle {len(ap)} Autopilot-profielen wordt de gebruiker een standaardgebruiker (geen beheerder).'


def _oobe(p: dict) -> dict:
    return p.get('outOfBoxExperienceSetting') or p.get('outOfBoxExperienceSettings') or {}


def _ap_standaard_zet(c, k):
    n = 0
    for p in c.g.all(AUTOPILOT):
        veld = 'outOfBoxExperienceSetting' if 'outOfBoxExperienceSetting' in p else 'outOfBoxExperienceSettings'
        o = dict(_oobe(p))
        if str(o.get('userType') or '').lower() == 'standard':
            continue
        o['userType'] = 'standard'
        c.g.patch(f"{AUTOPILOT}/{p['id']}", {'@odata.type': p.get('@odata.type') or G + 'azureADWindowsAutopilotDeploymentProfile', veld: o})
        c.L(f"Autopilot-profiel '{p.get('displayName')}': gebruiker wordt standaardgebruiker.")
        n += 1
    return f'{n} Autopilot-profiel{"" if n == 1 else "en"} aangepast: nieuwe computers krijgen een standaardgebruiker.' if n else 'Stond al goed.'


def _naam_pol(f, naam: str) -> dict | None:
    return next((p for p in f.get('ep') or [] if p.get('name') == naam), None)


def _laps(f):
    d, ep = _devreg_lees(f), f.get('ep')
    if ep is None:
        return 'onbekend', 'Het Intune-beleid kon niet worden gelezen.'
    pol = _naam_pol(f, LAPS_NAAM) or next((p for p in ep if str(((p.get('templateReference') or {}).get('templateId') or '')).startswith('adc46e5a')
                                           and p.get('assignments')), None)
    entra = None if d is None else bool((d.get('localAdminPassword') or {}).get('isEnabled'))
    mis = []
    if not pol or not pol.get('assignments'):
        mis.append('LAPS-beleid in Intune')
    if entra is False:
        mis.append("'LAPS inschakelen' in Entra")
    if mis:
        return 'afwijking', 'Het wachtwoord van het lokale beheerdersaccount wordt niet automatisch beheerd. Ontbreekt: ' + ', '.join(mis) + '.'
    return 'ok', 'Windows LAPS staat aan: elke computer heeft een eigen, wisselend beheerderswachtwoord dat in Entra staat.' + \
        (' (Entra-instelling niet te lezen.)' if entra is None else '')


_L = 'device_vendor_msft_laps_policies_'


def _laps_body(v: dict) -> dict:
    from . import h_klantstandaard as KS
    dagen, lengte = int(v.get('laps_dagen') or 30), int(v.get('laps_lengte') or 20)
    inst = [KS._keuze(_L + 'backupdirectory', '_1', [KS._getal(_L + 'passwordagedays_aad', dagen)]),
            KS._getal(_L + 'passwordlength', lengte),
            KS._keuze(_L + 'passwordcomplexity', '_4'),
            KS._keuze(_L + 'postauthenticationactions', '_3'),
            KS._getal(_L + 'postauthenticationresetdelay', 8)]
    if v.get('laps_account'):
        inst.append(KS._tekst(_L + 'administratoraccountname', str(v['laps_account'])))
    return _catalogus_body(LAPS_NAAM, inst)


def _catalogus_body(naam: str, inst: list) -> dict:
    return {'name': naam, 'description': UITLEG, 'platforms': 'windows10', 'technologies': 'mdm', 'roleScopeTagIds': ['0'],
            'settings': [{'@odata.type': G + 'deviceManagementConfigurationSetting', 'settingInstance': x} for x in inst]}


def _catalogus_zet(c, naam: str, body: dict) -> str:
    """Eigen profiel in de instellingencatalogus aanmaken of bijwerken (PUT) en toewijzen aan alle apparaten."""
    from . import h_klantstandaard as KS
    oud = c.g.all(CAT + f"?$filter=name eq '{naam}'")
    if oud:
        c.g.req('PUT', f"{CAT}/{oud[0]['id']}", body)
        pid = oud[0]['id']
    else:
        pid = c.g.post(CAT, body)['id']
    try:
        KS._nog_eens(lambda: c.g.post(f'{CAT}/{pid}/assign', {'assignments': [{'target': KS._doel(dict(KS.ALLE))}]}))
    except ApiFout:
        if not oud:
            c.g.delete(f'{CAT}/{pid}')
        raise
    c.L(f"Intune-profiel '{naam}' {'bijgewerkt' if oud else 'aangemaakt'} en toegewezen aan alle apparaten.")
    return 'bijgewerkt' if oud else 'aangemaakt'


def _laps_zet(c, k):
    v = k.get('v') or {}
    hoe = _catalogus_zet(c, LAPS_NAAM, _laps_body(v))
    try:
        _devreg_zet(c, lambda d: d.setdefault('localAdminPassword', {}).update(isEnabled=True), "'Microsoft Entra Local Administrator Password Solution (LAPS) inschakelen' op 'Ja'")
    except ApiFout as e:   # half is niet gelukt: zonder de instelling in Entra bewaart geen enkele computer zijn wachtwoord
        raise type(e)(f'Het LAPS-beleid staat in Intune, maar LAPS inschakelen in Entra lukte niet. {e}', e.status) from e
    return f"LAPS-beleid {hoe}: wachtwoord van {v.get('laps_lengte', 20)} tekens, elke {v.get('laps_dagen', 30)} dagen nieuw, na gebruik vernieuwd."


def _portaal(f):
    wg = f.get('wg')
    if wg is None:
        return 'onbekend', 'De apps in Intune konden niet worden gelezen.'
    app = next((a for a in wg if str(a.get('packageIdentifier') or '').upper() == BEDRIJFSPORTAAL), None)
    if app and app.get('assignments'):
        return 'ok', 'De Bedrijfsportal staat op alle computers: medewerkers installeren daar zelf goedgekeurde programma\'s.'
    if app:
        return 'afwijking', 'De Bedrijfsportal staat in Intune, maar is niet toegewezen.'
    return 'afwijking', 'De Bedrijfsportal (zelf goedgekeurde programma\'s installeren) staat niet in Intune.'


def _portaal_zet(c, k):
    from .h_intune import app_toewijzen, in_app_add
    app = next((a for a in _wingets(c) if str(a.get('packageIdentifier') or '').upper() == BEDRIJFSPORTAAL), None)
    doel = [{'kind': 'all_devices', 'intent': 'required'}]
    if app:
        app_toewijzen(c, app['id'], app.get('displayName') or 'Bedrijfsportal', doel)
        return 'Bedrijfsportal toegewezen aan alle computers.'
    aid = in_app_add(c, {'kind': 'store', 'packageId': BEDRIJFSPORTAAL, 'name': 'Bedrijfsportal', 'publisher': 'Microsoft Corporation',
                         'description': 'Zelf goedgekeurde programma\'s installeren (Intune).'})['id']
    _PORTAAL_ID[str(c.tid)] = aid   # eerst onthouden: bij een fout hierna komt er geen tweede bij
    app_toewijzen(c, aid, 'Bedrijfsportal', doel)
    return 'Bedrijfsportal toegevoegd en op alle computers gezet.'


# firewall: gewone instellingencatalogus (geen endpoint-security-sjabloon nodig)
_FW = 'vendor_msft_firewall_mdmstore_'
FW_PROFIELEN = (('domainprofile', 'Domein'), ('privateprofile', 'Privé'), ('publicprofile', 'Openbaar'))


def _firewall(f):
    ep = f.get('ep')
    if ep is None:
        return 'onbekend', 'Het Intune-beleid kon niet worden gelezen.'
    eigen = _naam_pol(f, FW_NAAM)
    if eigen and eigen.get('assignments'):
        return 'ok', 'Windows Firewall staat aan voor alle netwerkprofielen; inkomend verkeer wordt standaard geblokkeerd.'
    ander = [p for p in ep if str((p.get('templateReference') or {}).get('templateFamily') or '') == 'endpointSecurityFirewall' and p.get('assignments')]
    if ander:
        return 'ok', f"Firewallbeleid aanwezig: {', '.join(str(p.get('name')) for p in ander[:3])}. Controleer of het voor alle computers geldt."
    return 'afwijking', 'Er is geen firewallbeleid in Intune: medewerkers of programma\'s kunnen de firewall uitzetten.'


def _firewall_zet(c, k):
    from . import h_klantstandaard as KS
    v = k.get('v') or {}
    inst = []
    for p, _n in FW_PROFIELEN:
        # in de instellingencatalogus horen deze drie ONDER 'firewall aan'; los ernaast weigert Microsoft het profiel
        inst.append(KS._keuze(_FW + p + '_enablefirewall', '_true', [
            KS._keuze(_FW + p + '_defaultinboundaction', '_1' if v.get('fw_inkomend', True) else '_0'),
            KS._keuze(_FW + p + '_defaultoutboundaction', '_0'),
            KS._keuze(_FW + p + '_disableinboundnotifications', '_false' if v.get('fw_meldingen') else '_true')]))
    hoe = _catalogus_zet(c, FW_NAAM, _catalogus_body(FW_NAAM, inst))
    return f"Firewallbeleid {hoe}: aan voor domein, privé en openbaar; inkomend {'geblokkeerd' if v.get('fw_inkomend', True) else 'toegestaan'}, uitgaand toegestaan."


# Edge-favorieten (beheerde favorieten, vast in de favorietenbalk)
_EF = 'device_vendor_msft_policy_config_microsoft_edge~policy~microsoft_edge_managedfavorites'


def _fav_json(v: dict, klant: str) -> str:
    lijst = [{'toplevel_name': str(v.get('fav_map') or klant or 'Bedrijf')[:60]}]
    lijst += [{'name': x['name'] or x['url'], 'url': x['url']} for x in v.get('favorieten') or []]
    return json.dumps(lijst, ensure_ascii=False)


def _fav_meet(f):
    v = f.get('_v') or {}
    if not v.get('favorieten'):
        return 'ok', 'Geen vaste favorieten gekozen.'
    p = f.get('fav')
    if f.get('fav') is None and 'fav' in (f.get('_fout') or {}):
        return 'onbekend', 'Het favorietenbeleid kon niet worden gelezen.'
    if not p or not p.get('assignments'):
        return 'afwijking', f"De {len(v['favorieten'])} vaste favorieten staan nog niet in Edge."
    tekst = json.dumps(p.get('settings') or [])
    mis = [x for x in v['favorieten'] if x['url'] not in tekst.replace('\\/', '/')]
    if mis:
        return 'afwijking', f"Het favorietenbeleid mist {len(mis)} adres{'sen' if len(mis) != 1 else ''}: {', '.join(x['name'] or x['url'] for x in mis[:4])}."
    return 'ok', f"De {len(v['favorieten'])} vaste favorieten staan in Edge (map '{v.get('fav_map') or 'Bedrijf'}')."


def _fav_zet(c, k):
    from . import h_klantstandaard as KS
    v = k.get('v') or {}
    if not v.get('favorieten'):
        return 'Geen favorieten gekozen.'
    inst = [KS._keuze(_EF, '_1', [KS._tekst(_EF + '_managedfavorites', _fav_json(v, getattr(c.t, 'naam', '')))])]
    hoe = _catalogus_zet(c, FAV_NAAM, _catalogus_body(FAV_NAAM, inst))
    return f"Edge-favorieten {hoe}: {len(v['favorieten'])} vaste favorieten in de map '{v.get('fav_map') or 'Bedrijf'}'."


# =====================================================================================================
# Identiteit: aanmeldmethoden
# =====================================================================================================
_AM = '/policies/authenticationMethodsPolicy/authenticationMethodConfigurations/'


def _methode_aan(mid: str, naam: str, wat: str):
    def meet(f):
        m = B._methode(f, mid)
        if m is None:
            return 'onbekend', 'Het beleid voor verificatiemethoden kon niet worden gelezen.'
        return B._ok(m.get('state') == 'enabled', f'{naam} staat aan: {wat}', f'{naam} staat uit.')
    return meet


def _tap_zet(c, k):
    c.g.patch(_AM + 'TemporaryAccessPass', {'@odata.type': G + 'temporaryAccessPassAuthenticationMethodConfiguration', 'state': 'enabled',
                                           'defaultLifetimeInMinutes': 60, 'defaultLength': 8, 'isUsableOnce': True})
    return 'Tijdelijke toegangspas staat aan (eenmalig, 1 uur geldig).'


def _passkey_zet(c, k):
    c.g.patch(_AM + 'Fido2', {'@odata.type': G + 'fido2AuthenticationMethodConfiguration', 'state': 'enabled', 'isSelfServiceRegistrationAllowed': True,
                             'isAttestationEnforced': False})
    return 'Passkeys (FIDO2) staan aan; medewerkers kunnen er zelf een registreren.'


def _campagne(f):
    p = f.get('authm')
    if p is None:
        return 'onbekend', 'Het beleid voor verificatiemethoden kon niet worden gelezen.'
    st = str((((p.get('registrationEnforcement') or {}).get('authenticationMethodsRegistrationCampaign')) or {}).get('state') or '')
    if st in ('enabled', 'default'):
        return 'ok', 'Medewerkers zonder Authenticator-app krijgen bij het aanmelden het verzoek om die in te stellen.' + (' (Microsoft-standaard)' if st == 'default' else '')
    return 'afwijking', 'Medewerkers zonder Authenticator-app krijgen geen verzoek om die in te stellen.'


def _campagne_zet(c, k):
    c.g.patch('/policies/authenticationMethodsPolicy', {'registrationEnforcement': {'authenticationMethodsRegistrationCampaign': {
        'state': 'enabled', 'snoozeDurationInDays': 1, 'enforceRegistrationAfterAllowedSnoozes': True,
        'includeTargets': [{'id': 'all_users', 'targetType': 'group', 'targetedAuthenticationMethod': 'microsoftAuthenticator'}]}}})
    return 'Registratiecampagne aan: wie nog geen Authenticator-app heeft, wordt gevraagd die in te stellen (1 dag uitstellen mogelijk).'


# =====================================================================================================
# Beveiliging en monitoring
# =====================================================================================================
def _labels_meet(f):
    d = f.get('labels')
    if d is None:
        return 'onbekend', 'De gevoeligheidslabels konden niet worden gelezen.'
    lab = [x for x in d['label'] if isinstance(x, dict)]
    pol = [x for x in d['pol'] if isinstance(x, dict)]
    from .h_labelsm365 import nog_mis
    half = {str(x.get('DisplayName') or x.get('Name') or ''): nog_mis(x, (d.get('mis') or {}).get(str(x.get('Guid') or '').lower()) or []) for x in lab}
    half = {n: m for n, m in half.items() if m}
    if lab and pol and half:
        return 'afwijking', f'{len(lab)} gevoeligheidslabels gepubliceerd, maar niet alles is overgenomen. ' + ' '.join(f"Bij '{n}': {'; '.join(m)}." for n, m in half.items())
    if lab and pol:
        return 'ok', f'{len(lab)} gevoeligheidslabel{"s" if len(lab) != 1 else ""}, gepubliceerd in {len(pol)} labelbeleid.'
    if lab:
        return 'afwijking', f'{len(lab)} labels, maar ze zijn niet gepubliceerd: medewerkers zien ze niet.'
    return 'afwijking', 'Er zijn geen gevoeligheidslabels: documenten en mail kunnen niet worden geclassificeerd.'


def _vuln_meet(f):
    d = f.get('vuln')
    if not d or not d.get('available'):
        return 'onbekend', (d or {}).get('reason') or 'Microsoft Defender kon niet worden gelezen.'
    t = d['count']
    tekst = f"Blootstellingsscore {d.get('score', '-')}; {t['Critical']} kritieke en {t['High']} hoge kwetsbaarheden op apparaten van de klant."
    return ('afwijking' if t['Critical'] or t['High'] else 'ok'), tekst


def _patch_meet(f):
    d = f.get('patch')
    if not d or not d.get('available'):
        return 'onbekend', (d or {}).get('reason') or 'Datto RMM kon niet worden gelezen.'
    n = d['count']
    if n['achter'] or n['geen']:
        return 'afwijking', f"{n['ok']} van {d['total']} apparaten volledig bijgewerkt (Datto RMM); {n['achter']} lopen achter, {n['geen']} zonder patchbeleid."
    return 'ok', f"Alle {d['total']} apparaten in Datto RMM zijn bijgewerkt."


def cijfers(f: dict) -> dict:
    """Aantallen die meetellen bij 'nagelopen': regel -> [kritiek, hoog] of [achter, zonder beleid]."""
    uit, v, p = {}, f.get('vuln') or {}, f.get('patch') or {}
    if v.get('available'):
        uit['th_vuln_defender'] = [v['count']['Critical'], v['count']['High']]
    if p.get('available'):
        uit['th_vuln_patch'] = [p['count']['achter'], p['count']['geen']]
    return uit


def _dagen_geleden(iso: str) -> float:
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(iso)).total_seconds() / 86400
    except (TypeError, ValueError):
        return 9999


def nagelopen(h: dict, hand: dict, nu: dict) -> bool:
    """Geldt het vinkje van een nalopen-stap nog? Ja zolang er niets is bijgekomen sinds het afvinken. Zonder vastgelegde aantallen: 30 dagen."""
    if not hand.get('done'):
        return False
    toen = hand.get('cijfers')
    if not toen:
        return _dagen_geleden(hand.get('at')) <= 30
    return all(a <= b for k in h['dekt'] if k in nu and k in toen for a, b in zip(nu[k], toen[k]))


def _copilot_lic(f):
    sk = [s for s in f.get('skus') or [] if 'COPILOT' in str(s.get('skuPartNumber') or '').upper()]
    n = sum(int((s.get('prepaidUnits') or {}).get('enabled') or 0) for s in sk)
    if sk:
        gebruikt = sum(int(s.get('consumedUnits') or 0) for s in sk)
        return 'ok', f'{n} Microsoft 365 Copilot-licentie{"s" if n != 1 else ""}, waarvan {gebruikt} toegewezen.'
    return 'onbekend', 'Nog geen Microsoft 365 Copilot-licenties: medewerkers hebben alleen Copilot Chat (zonder toegang tot bedrijfsgegevens).'


R_ = B.r
E, X, S, I = B.PRODUCTEN
NIEUW: list[dict] = [
    R_('th_archief', X, 'Online archief voor alle postvakken', 'Elk postvak krijgt een online archief (extra opslag in Exchange Online).',
       'Medewerkers zien in Outlook een extra map "Online archief"; oude mail verhuist daar vanzelf naartoe.', ['exo'], ['mbx', 'exo'], _archief, _archief_zet),
    R_('th_mrm', X, 'Retentie: naar archief en verwijderen', 'Exchange-retentiebeleid met een standaardtag naar het archief en een standaardtag die verwijdert.',
       'Mail ouder dan de termijn staat in het online archief (blijft doorzoekbaar); na de bewaartermijn wordt mail verwijderd.', ['exo'], ['mbx', 'exo'], _mrm, _mrm_zet),
    R_('th_teams_ret', S, 'Retentie Teams-chats en -kanalen', 'Purview-retentiebeleid voor Teams-chats en kanaalberichten.',
       'Niets merkbaar; berichten worden bewaard (en na de termijn opgeruimd volgens de keuze).', [], ['pret'], _teams_ret, _teams_ret_zet),
    R_('th_teams_eigenaar', S, 'Teams hebben voldoende eigenaren', 'Elk Team heeft minstens het gekozen aantal eigenaren (geen weesteams).',
       'Niets; eigenaren beheren de leden van hun Team.', [], ['teams'], _teams_eigenaar, None,
       'Wijs per Team zonder (voldoende) eigenaren een eigenaar aan via Samenwerken > Groepen en postvakken.'),
    R_('th_groep_verloop', S, 'Verloopbeleid voor groepen en Teams', 'Ongebruikte Microsoft 365-groepen en Teams verlopen als de eigenaar ze niet verlengt.',
       'Eigenaren van een ongebruikt Team krijgen een mail om het te verlengen; actieve Teams worden vanzelf verlengd.', ['p1'], ['gverloop'], _groep_verloop, _groep_verloop_zet),
    R_('th_geen_admin', E, 'Geen lokale beheerder bij koppelen', 'Wie een computer aan Entra koppelt, wordt geen lokale beheerder.',
       'Medewerkers kunnen zelf geen programma\'s meer installeren; dat gaat via de Bedrijfsportal of de servicedesk.', [], ['devreg'], _geen_admin, _geen_admin_zet),
    R_('th_ap_standaard', I, 'Autopilot: standaardgebruiker', 'Computers die via Autopilot worden klaargezet, krijgen een standaardgebruiker (geen beheerder).',
       'Op een nieuwe computer kan de medewerker zelf niets installeren buiten de Bedrijfsportal.', ['intune'], ['ap'], _ap_standaard, _ap_standaard_zet),
    R_('th_laps', I, 'Windows LAPS (lokaal beheerderswachtwoord)', 'Elke computer krijgt een eigen, regelmatig wisselend wachtwoord voor het lokale beheerdersaccount, opgeslagen in Entra.',
       'Niets; de servicedesk gebruikt dit wachtwoord als er lokaal iets geïnstalleerd moet worden.', ['intune'], ['ep', 'devreg'], _laps, _laps_zet),
    R_('th_portaal', I, 'Bedrijfsportal op alle computers', 'De Bedrijfsportal (Company Portal) staat op elke computer.',
       'Medewerkers installeren goedgekeurde programma\'s zelf via de Bedrijfsportal.', ['intune'], ['wg'], _portaal, _portaal_zet),
    R_('th_updates', I, 'Windows-updates (patchbeleid)', 'Updates via update-ringen en het patchbeleid van Justdata (Standaardinrichting).',
       'Af en toe een melding dat de computer opnieuw moet starten.', ['intune'], ['std'], B._std_meet('updates'), B._std_zet('updates')),
    R_('th_firewall', I, 'Windows Firewall', 'Firewall aan voor alle netwerkprofielen; inkomend verkeer standaard geblokkeerd.',
       'Niets merkbaar; een programma dat zelf verbindingen ontvangt, vraagt soms een uitzondering via de servicedesk.', ['intune'], ['ep'], _firewall, _firewall_zet),
    R_('th_edge_fav', I, 'Edge: vaste favorieten', 'Vaste bedrijfsfavorieten in de favorietenbalk van Edge.',
       'In Edge staat een map met de vaste bedrijfslinks; die kan de medewerker niet verwijderen.', ['intune'], ['fav'], _fav_meet, _fav_zet),
    R_('th_tap', E, 'Tijdelijke toegangspas', 'Beheerders kunnen een tijdelijke toegangspas geven (bijv. nieuwe medewerker of nieuwe telefoon).',
       'Niets; alleen bij een nieuwe telefoon of eerste dag een eenmalige code van de servicedesk.', [], ['authm'],
       _methode_aan('TemporaryAccessPass', 'Tijdelijke toegangspas', 'de servicedesk kan een eenmalige code geven.'), _tap_zet),
    R_('th_passkey', E, 'Passkeys (FIDO2)', 'Aanmelden met een passkey (in de Authenticator-app of een beveiligingssleutel) is toegestaan.',
       'Medewerkers kunnen (optioneel) een passkey instellen: aanmelden zonder wachtwoord en phishingbestendig.', [], ['authm'],
       _methode_aan('Fido2', 'Passkeys (FIDO2)', 'aanmelden zonder wachtwoord kan.'), _passkey_zet),
    R_('th_campagne', E, 'Registratiecampagne Authenticator', 'Wie nog geen Authenticator-app gebruikt, krijgt bij het aanmelden het verzoek die in te stellen.',
       'Medewerkers zonder app krijgen een scherm met het verzoek de Authenticator-app in te stellen (1 dag uitstellen mag).', [], ['authm'], _campagne, _campagne_zet),
    R_('th_labels', S, 'Gevoeligheidslabels', 'Documenten en mail kunnen een label krijgen (bijv. Openbaar, Intern, Vertrouwelijk).',
       'In Word, Excel, PowerPoint en Outlook staat een knop Gevoeligheid.', [], ['labels'], _labels_meet, None,
       'Maak het labelplan met de klant (Projecten > Labels) en zet het neer via Compliance > Gevoeligheidslabels.'),
    R_('th_vuln_defender', I, 'Kwetsbaarheden (Microsoft Defender)', 'Bekende kwetsbaarheden in Windows en programma\'s op de apparaten, volgens Microsoft Defender.',
       'Niets; de servicedesk werkt programma\'s bij of haalt ze weg.', [], ['vuln'], _vuln_meet, None,
       'Loop de lijst met kwetsbaarheden na (zie het rapport) en werk de programma\'s bij. Vink daarna de stap \'Kwetsbaarheden nagelopen\' af.'),
    R_('th_vuln_patch', I, 'Patchstatus (Datto RMM)', 'Windows- en programma-updates volgens het patchbeleid in Datto RMM.',
       'Af en toe een melding dat de computer opnieuw moet starten.', [], ['patch'], _patch_meet, None,
       'Werk de apparaten die achterlopen bij via Datto RMM (patchbeleid of handmatig).'),
    R_('th_copilot_lic', E, 'Copilot-licenties', 'Microsoft 365 Copilot-licenties die bedrijfsgegevens mogen gebruiken.',
       'Medewerkers met een licentie zien Copilot in Word, Excel, PowerPoint, Outlook en Teams.', [], [], _copilot_lic, None,
       'Licenties via Pax8 bestellen en toewijzen (Licenties).'),
]
PER_SLEUTEL = {**B.PER_SLEUTEL, **{x['key']: x for x in NIEUW}}


# =====================================================================================================
# Onderwerpen
# =====================================================================================================
def H(k, t, wat, waar, var: str = '', dekt: tuple = ()) -> dict:
    """Handmatige stap: sleutel, titel, wat (kan {variabele} bevatten), waar in welk beheercentrum, eventueel de keuze waar hij bij hoort.
    dekt = regels die in orde zijn zodra deze stap is afgevinkt (en er sindsdien niets is bijgekomen, zie `nagelopen`)."""
    return {'k': k, 't': t, 'what': wat, 'where': waar, 'var': var, 'dekt': dekt}


def O(key, groep, titel, kort, func, merkt, rules, vars=(), hand=(), tech=None, afh='') -> dict:
    return {'key': key, 'group': groep, 'title': titel, 'short': kort, 'func': func, 'notice': merkt, 'rules': list(rules), 'vars': list(vars),
            'hand': list(hand), 'tech': tech, 'deps': afh}


JA_NEE = [(True, 'Ja'), (False, 'Nee')]
ONDERWERPEN: list[dict] = [
    # ------------------------------------------------ Identiteit en toegang
    O('ca', GROEPEN[0], 'Voorwaardelijke toegang', 'MFA afdwingen, oude aanmeldmethoden blokkeren, beheerders extra beveiligen',
      'Voorwaardelijke toegang bepaalt onder welke voorwaarden iemand bij de gegevens mag: altijd met MFA, nooit via oude protocollen zonder MFA, '
      'en beheerders extra streng. Het beleid wordt eerst neergezet als "alleen rapporteren" (blokkeert niemand); na controle van de aanmeldingen '
      'gaat het aan. Een noodaccount blijft altijd buiten het beleid, zodat niemand buitengesloten raakt.',
      'Medewerkers zonder MFA stellen bij de volgende aanmelding de Authenticator-app in. Oude mailprogramma\'s (POP/IMAP) werken niet meer.',
      ['sd', 'ca_mfa', 'ca_admin', 'ca_legacy', ('ca_apparaat', lambda v: v.get('ca_apparaat')), ('ca_beheersessie', lambda v: v.get('ca_beheer4u', True)), 'nood', 'ga_aantal'],
      [V('ca_apparaat', 'Alleen toegang vanaf beheerde computers (Windows en Mac)', 'bool', False,
         'Grote impact: thuiscomputers en eigen laptops kunnen dan niet meer bij Microsoft 365 (telefoons en web op telefoon wel). Alleen als alle computers in Intune staan.'),
       V('ca_beheer4u', 'Beheerders elke 4 uur opnieuw aanmelden', 'bool', True, 'Beperkt de schade als een beheerderssessie wordt gestolen.')],
      [H('ca_aan', 'Beleid aanzetten na controle', 'Controleer in de aanmeldlogboeken (alleen rapporteren) wie er geblokkeerd zou worden en zet het beleid daarna aan.',
         'Justdata beheer > Tenanthardening > Inrichten > Voorwaardelijke toegang aanzetten'),
       H('nood_kluis', 'Noodaccount in de kluis', 'Wachtwoord van het noodaccount vastgelegd in IT Glue/de wachtwoordkluis, met een FIDO2-sleutel of lang wachtwoord.', 'IT Glue')]),
    O('auth', GROEPEN[0], 'Authenticatiemethoden', 'Welke manieren van aanmelden zijn toegestaan (Authenticator, passkeys, geen sms)',
      'Aanmelden gaat met de Authenticator-app (met nummervergelijking) en eventueel passkeys. Sms en spraakoproep zijn te onderscheppen (simswap) '
      'en gaan uit. Een tijdelijke toegangspas laat de servicedesk een nieuwe medewerker of nieuwe telefoon veilig op weg helpen. Wachtwoorden '
      'verlopen niet meer (advies van Microsoft en NCSC: lange wachtwoorden met MFA zijn veiliger dan steeds wisselen).',
      'Wie alleen sms gebruikt, moet de Authenticator-app instellen. Wachtwoorden hoeven niet meer elke paar maanden te worden gewijzigd.',
      ['authenticator', ('sms_uit', lambda v: v.get('sms_uit', True)), ('th_tap', lambda v: v.get('tap', True)), ('th_passkey', lambda v: v.get('passkey', True)),
       ('th_campagne', lambda v: v.get('campagne', True)), ('wachtwoord', lambda v: v.get('pw_nooit', True))],
      [V('sms_uit', 'Sms en spraakoproep uitzetten', 'bool', True, 'Controleer eerst bij Compliance > Gebruikers en MFA wie alleen sms heeft.'),
       V('tap', 'Tijdelijke toegangspas toestaan', 'bool', True, 'Eenmalige code (1 uur) voor een nieuwe medewerker of nieuwe telefoon.'),
       V('passkey', 'Passkeys (FIDO2) toestaan', 'bool', True, 'Aanmelden zonder wachtwoord, phishingbestendig. Optioneel voor medewerkers.'),
       V('campagne', 'Medewerkers vragen de Authenticator-app in te stellen', 'bool', True, 'Registratiecampagne: verzoek bij het aanmelden, 1 dag uitstellen mag.'),
       V('pw_nooit', 'Wachtwoorden verlopen niet', 'bool', True, 'Advies van Microsoft en NCSC, mits MFA aan staat.')]),
    O('tenant', GROEPEN[0], 'Beheerders en tenantinstellingen', 'Wie mag wat in de tenant: apps, gasten, beheerders',
      'Gewone gebruikers kunnen geen apps toegang geven tot bedrijfsgegevens, geen app-registraties of tenants aanmaken, en gasten zien alleen '
      'zichzelf. Zo blijft de controle over toegang tot bedrijfsgegevens bij de beheerders.',
      'Een app die om toestemming vraagt (bijv. een plug-in) moet door de servicedesk worden goedgekeurd.',
      ['consent', 'apps_maken', 'tenants_maken', 'gast_uitnodigen', 'gast_rechten']),
    # ------------------------------------------------ E-mail en archief
    O('archief', GROEPEN[1], 'Online archief', 'Elk postvak een online archief',
      'Elk postvak krijgt een online archief: extra opslag in Exchange Online (50 GB, met Business Premium/Exchange Plan 2 tot 1,5 TB met '
      'automatisch uitbreiden). Oude mail verhuist er volgens het retentiebeleid vanzelf naartoe, zodat het postvak klein en snel blijft.',
      'In Outlook staat een extra map "Online archief" met oude mail; zoeken werkt ook daarin.',
      ['th_archief'],
      [V('archief_gedeeld', 'Ook gedeelde postvakken een archief geven', 'bool', False,
         'Een archief voor een gedeeld postvak vraagt een licentie op dat postvak (Exchange Online Plan 2 of Exchange Online Archiving).'),
       V('archief_uitbreidend', 'Automatisch uitbreidend archief (tot 1,5 TB)', 'bool', False,
         'Kan NIET meer worden uitgezet. Alleen nodig bij zeer grote postvakken.')]),
    O('retentie', GROEPEN[1], 'Retentie e-mail', 'Na een termijn naar het archief, na de bewaartermijn verwijderen',
      'Een retentiebeleid in Exchange verplaatst mail na de gekozen termijn naar het online archief en verwijdert mail na de bewaartermijn. '
      'Het beleid geldt voor alle (gekozen) postvakken en wordt de standaard voor nieuwe postvakken. Exchange verwerkt een postvak ongeveer '
      'eens per 7 dagen; de eerste keer kan het daardoor een week duren.',
      'Mail ouder dan de archieftermijn staat in de map Online archief. Mail ouder dan de bewaartermijn wordt verwijderd (nog 14 dagen herstelbaar).',
      ['th_mrm'],
      [V('naar_archief_jaar', 'Naar het archief na', 'int', 1, 'Mail ouder dan deze termijn gaat naar het online archief.', unit='jaar', min=1, max=10),
       V('verwijderen_jaar', 'Verwijderen na', 'int', 10, 'Mail ouder dan deze termijn wordt verwijderd. Controleer wettelijke bewaartermijnen (bijv. 7 jaar fiscaal).',
         unit='jaar', min=2, max=50),
       V('ret_gedeeld', 'Ook voor gedeelde postvakken', 'bool', True, 'Zonder archief op een gedeeld postvak wordt daar alleen verwijderd, niet verplaatst.')],
      afh='Werkt samen met Online archief: zonder archief kan mail niet worden verplaatst.'),
    O('mailbeveiliging', GROEPEN[1], 'E-mailbeveiliging (Microsoft Defender)', 'Spam, phishing, bijlagen, links, doorsturen, DKIM/SPF/DMARC',
      'Alle beveiliging van Microsoft voor e-mail volledig ingesteld: phishing en spam naar quarantaine (ook achteraf weghalen), gevaarlijke bijlagen '
      'tegenhouden, links en bijlagen controleren (Defender for Office 365), imitatiebescherming, extern doorsturen blokkeren, externe afzenders '
      'markeren en DKIM, SPF en DMARC voor alle domeinen.',
      'Mail van buiten krijgt het label "Extern". Verdachte mail komt in quarantaine in plaats van de inbox. Automatisch doorsturen naar buiten werkt niet meer.',
      ['doorsturen', 'bijlagen', 'extern_label', 'dkim', 'spf', 'dmarc', 'mailtips', 'modern_auth', 'opslag_owa', 'zap_spam', 'zap_phish', 'hc_spam',
       'hc_phish', 'phish_actie', 'bulk', 'spoof', 'uitgaand', 'smtp_auth', 'phish_drempel', 'postvakintel', 'imitatie', 'safelinks', 'safeattach', 'atp_bestanden']),
    # ------------------------------------------------ Teams en samenwerking
    O('teamsret', GROEPEN[2], 'Retentie Teams', 'Chats en kanaalberichten bewaren (en opruimen)',
      'Een retentiebeleid in Microsoft Purview bewaart Teams-chats en kanaalberichten voor de gekozen termijn. Ook verwijderde berichten blijven '
      'zo terug te vinden (bijv. bij een geschil of onderzoek). Afhankelijk van de keuze worden berichten na de termijn verwijderd.',
      'Niets merkbaar in Teams.',
      ['th_teams_ret'],
      [V('teams_jaar', 'Bewaartermijn', 'int', 10, '', unit='jaar', min=1, max=50),
       V('teams_actie', 'Wat gebeurt er na de termijn', 'choice', 'KeepAndDelete', '',
         opts=[('KeepAndDelete', 'Bewaren en daarna verwijderen'), ('Keep', 'Alleen bewaren (niet automatisch verwijderen)'), ('Delete', 'Na de termijn verwijderen (niet bewaren)')]),
       V('teams_chats', 'Chats (1-op-1 en groepschats)', 'bool', True), V('teams_kanalen', 'Kanaalberichten', 'bool', True)]),
    O('teams', GROEPEN[2], 'Teams en delen nalopen', 'Eigenaren, gasten, openbare Teams, delen met externen',
      'Alle Teams worden nagelopen: elk Team heeft voldoende eigenaren, er zijn geen openbare Teams (iedereen in de organisatie kan erin), '
      'gasten zien alleen wat met hen gedeeld is en delen met anonieme links staat uit of verloopt. Optioneel verlopen ongebruikte groepen en '
      'Teams vanzelf als de eigenaar ze niet verlengt.',
      'Delen gaat standaard met specifieke personen in plaats van met "iedereen met de link". Gasten kunnen bestanden niet verder delen.',
      ['th_teams_eigenaar', 'groepen_prive', 'sp_anoniem', 'od_anoniem', 'sp_anoniem_verloop', 'sp_linktype', 'sp_doordelen', 'sp_gast_verloop',
       ('th_groep_verloop', lambda v: int(v.get('groep_verloop') or 0) > 0)],
      [V('teams_min_eigenaren', 'Minimaal aantal eigenaren per Team', 'int', 2, '', unit='eigenaren', min=1, max=5),
       V('groep_verloop', 'Ongebruikte groepen en Teams laten verlopen na', 'int', 0,
         '0 = niet laten verlopen, anders minimaal 30. Eigenaren krijgen 30, 15 en 1 dag(en) vooraf een mail; actieve Teams worden vanzelf verlengd.', unit='dagen', min=0, max=1095),
       V('groep_verloop_mail', 'Mailadres voor verlopen groepen zonder eigenaar', 'text', '', 'Bijvoorbeeld het servicedeskadres.', als='groep_verloop')],
      [H('teams_extern', 'Externe toegang en gasttoegang in Teams', 'Externe toegang (chatten met andere organisaties) en gasttoegang ingesteld volgens afspraak: {teams_extern}.',
         'Teams-beheercentrum > Gebruikers > Externe toegang en Gasttoegang', 'teams_extern'),
       H('teams_lijst', 'Teams-lijst doorgenomen met de klant', 'De lijst met Teams (eigenaren, gasten, openbaar) doorgenomen; overbodige Teams gearchiveerd of verwijderd.', 'Samenwerken > Groepen en postvakken')]),
    # ------------------------------------------------ Apparaten
    O('installatie', GROEPEN[3], 'Installatierechten via Intune', 'Medewerkers geen beheerder; software via de Bedrijfsportal',
      'Medewerkers werken als standaardgebruiker en zijn geen lokale beheerder. Software installeren gaat via de Bedrijfsportal (door Justdata '
      'goedgekeurde programma\'s) of via de servicedesk. Het lokale beheerdersaccount heeft per computer een eigen, wisselend wachtwoord (Windows '
      'LAPS) dat alleen de servicedesk kan opvragen. Dit voorkomt dat malware of een medewerker zelf onveilige software installeert.',
      'Zelf programma\'s installeren buiten de Bedrijfsportal kan niet meer; vraag de servicedesk. Bestaande computers volgen na de handmatige stap.',
      ['th_geen_admin', 'th_ap_standaard', 'th_laps', ('th_portaal', lambda v: v.get('portaal', True))],
      [V('portaal', 'Bedrijfsportal op alle computers', 'bool', True, 'Medewerkers installeren goedgekeurde programma\'s zelf.'),
       V('laps_lengte', 'Lengte beheerderswachtwoord (LAPS)', 'int', 20, '', unit='tekens', min=14, max=64),
       V('laps_dagen', 'Nieuw beheerderswachtwoord na', 'int', 30, '', unit='dagen', min=7, max=365),
       V('laps_account', 'Naam lokaal beheerdersaccount', 'text', '', 'Leeg = het ingebouwde Administrator-account.')],
      [H('admin_bestaand', 'Bestaande computers: beheerdersrechten weghalen', 'Op computers die al in gebruik zijn, zijn medewerkers nog lokale beheerder. '
         'Haal ze uit de groep Administrators (Intune > Accountbeveiliging > Lokale gebruikersgroep, of via het beheerprogramma van de servicedesk).', 'Intune-beheercentrum')]),
    O('updates', GROEPEN[3], 'Windows-updates', 'Updates automatisch, buiten werktijd, volgens het patchbeleid',
      'Windows-updates worden automatisch geïnstalleerd via update-ringen in Intune (Standaardinrichting van Justdata): eerst een kleine groep, '
      'daarna iedereen, met een vaste termijn voor herstarten. De servicedesk ziet welke apparaten achterlopen.',
      'Af en toe een melding dat de computer opnieuw moet starten; na de termijn gebeurt dat buiten werktijd vanzelf.',
      ['th_updates', ('th_vuln_patch', MET_DATTO)]),
    O('bitlocker', GROEPEN[3], 'BitLocker', 'Schijfversleuteling met herstelsleutel in Entra',
      'De schijf van elke computer wordt versleuteld met BitLocker; de herstelsleutel staat in Entra ID en is alleen voor de servicedesk op te '
      'vragen. Bij verlies of diefstal zijn de gegevens niet leesbaar.',
      'Niets: versleutelen gebeurt op de achtergrond. Wie de herstelsleutel nodig heeft, belt de servicedesk.',
      ['in_bitlocker', 'bitlocker_zelf']),
    O('firewall', GROEPEN[3], 'Firewall', 'Windows Firewall altijd aan, inkomend verkeer geblokkeerd',
      'De Windows Firewall staat via Intune vast aan voor alle netwerken (domein, privé en openbaar) en kan door de medewerker niet worden uitgezet. '
      'Inkomend verkeer wordt standaard geblokkeerd; uitgaand verkeer mag.',
      'Niets merkbaar. Een programma dat zelf verbindingen ontvangt, kan een uitzondering nodig hebben (via de servicedesk).',
      ['th_firewall'],
      [V('fw_inkomend', 'Inkomend verkeer standaard blokkeren', 'bool', True, 'Aanbevolen. Uitzonderingen per programma kunnen in Intune.'),
       V('fw_meldingen', 'Melding tonen als iets wordt geblokkeerd', 'bool', False, 'Meestal uit: medewerkers kunnen er toch niets mee.')]),
    O('edge', GROEPEN[3], 'Edge: instellingen en favorieten', 'Edge aangemeld met het werkaccount, vaste favorieten',
      'Microsoft Edge staat op elke computer, meldt zich aan met het werkaccount (favorieten en wachtwoorden synchroniseren veilig), zoekt met '
      'Google en toont de favorietenbalk. Vaste bedrijfsfavorieten (bijv. intranet, portalen) staan voor iedereen in een eigen map.',
      'Edge opent aangemeld, zonder welkomstscherm; de bedrijfsfavorieten staan in de favorietenbalk.',
      ['in_edge', 'in_edgebeleid', ('th_edge_fav', lambda v: bool(v.get('favorieten')))],
      [V('fav_map', 'Naam van de map met bedrijfsfavorieten', 'text', '', 'Leeg = de naam van de klant.'),
       V('favorieten', 'Vaste favorieten', 'list', [], 'Naam en adres (https://...) per favoriet.')]),
    O('endpoint', GROEPEN[4], 'Apparaatbeveiliging (Microsoft Defender)', 'Antivirus, ASR-regels en naleving',
      'Microsoft Defender Antivirus met realtimebeveiliging, cloudbescherming en netwerkbescherming; regels die aanvalstechnieken blokkeren '
      '(ASR: Office mag geen programma\'s starten, geen scripts uit mail of downloads); en een nalevingsbeleid: alleen computers met versleuteling, '
      'firewall en actuele beveiliging tellen als "in orde" (nodig voor voorwaardelijke toegang op beheerde computers).',
      'Niets merkbaar. Een oude macro of add-in die programma\'s start kan worden geblokkeerd; de medewerker ziet dan een melding.',
      ['antivirus', ('asr', lambda v: v.get('asr_niveau', 'standaard') == 'standaard'), ('asr_streng', lambda v: v.get('asr_niveau') == 'streng'), 'naleving'],
      [V('asr_niveau', 'Niveau ASR-regels', 'choice', 'standaard', '',
         opts=[('standaard', 'Standaard (aanbevolen basis)'), ('streng', 'Streng (alle gangbare regels blokkeren)')])],
      afh='Alleen als Microsoft Defender de virusscanner is (niet naast een ander antivirusprogramma).'),
    O('audit', GROEPEN[4], 'Auditlogs', 'Wie deed wat: auditlogboek en postvak-auditing',
      'Het auditlogboek van Microsoft 365 legt vast wie wat doet (aanmelden, bestanden, mail, beheer). Postvak-auditing legt toegang tot postvakken '
      'vast. Bij een incident is zo te achterhalen wat er gebeurd is. Standaard bewaart Microsoft dit 180 dagen; langer kan met Audit (Premium).',
      'Niets.',
      ['ual', 'postvakaudit'],
      [V('audit_bewaren', 'Bewaartermijn auditlogboek', 'choice', '180', '',
         opts=[('180', '180 dagen (standaard)'), ('365', '1 jaar (Audit Premium, o.a. Microsoft 365 E5)'), ('3650', '10 jaar (extra licentie)')])],
      [H('audit_bewaar', 'Bewaartermijn auditlogboek', 'Bewaartermijn: {audit_bewaren}. Langer dan 180 dagen alleen met Audit (Premium); stel dan een bewaarbeleid in.',
         'Microsoft Purview > Audit > Bewaarbeleid voor audit', 'audit_bewaren')]),
    O('kwetsbaar', GROEPEN[4], 'Kwetsbaarheden', 'Kwetsbaarheden en achterstallige updates nalopen',
      'Microsoft Defender meldt bekende kwetsbaarheden in Windows en programma\'s. Updates worden automatisch geïnstalleerd; apparaten die achterlopen komen aan het licht. '
      'De lijst wordt nagelopen en opgelost (bijwerken, verwijderen of een uitzondering vastleggen).',
      'Af en toe een update of herstart; verouderde programma\'s kunnen worden bijgewerkt of verwijderd.',
      ['th_vuln_defender', ('th_vuln_patch', MET_DATTO), ('th_updates', ZONDER_DATTO)],
      hand=[H('vuln_nalopen', 'Kwetsbaarheden nagelopen', 'De lijst met kwetsbaarheden en achterlopende apparaten doorgenomen en opgelost of met reden geaccepteerd.',
              'Microsoft Defender-portal > Kwetsbaarheidsbeheer', dekt=('th_vuln_defender', 'th_vuln_patch'))]),
    O('compliance', GROEPEN[4], 'Compliance: classificatie', 'Gevoeligheidslabels voor documenten en mail',
      'Met gevoeligheidslabels krijgen documenten en mail een classificatie (bijv. Openbaar, Intern, Vertrouwelijk). Vertrouwelijke stukken kunnen '
      'versleuteld worden of een markering krijgen. Dit is ook de basis om Copilot veilig te gebruiken.',
      'In Office staat een knop Gevoeligheid; bij vertrouwelijke stukken een markering.',
      ['th_labels']),
    # ------------------------------------------------ Copilot
    O('copilot', GROEPEN[5], 'Copilot-instellingen', 'Copilot veilig en volledig instellen',
      'Copilot gebruikt alles waar een medewerker bij kan. Daarom eerst overdelen voorkomen (geen anonieme links, delen met specifieke personen, '
      'geen openbare Teams, labels), en daarna de Copilot-instellingen volgens afspraak: webzoekopdrachten, agents, Copilot in Teams-vergaderingen '
      'en Copilot Chat vastmaken. Interacties met Copilot komen in het auditlogboek.',
      'Medewerkers met een licentie zien Copilot in de Office-apps; iedereen kan Copilot Chat gebruiken (met bedrijfsbescherming).',
      ['th_copilot_lic', 'sp_linktype', 'sp_anoniem', 'groepen_prive', 'th_labels', 'ual'],
      [V('cop_web', 'Copilot mag op het web zoeken', 'bool', True, 'Antwoorden met actuele informatie van internet (zoekvraag gaat zonder bedrijfsgegevens naar Bing).'),
       V('cop_agents', 'Agents', 'choice', 'beheer', '', opts=[('beheer', 'Alleen door Justdata goedgekeurde agents'), ('iedereen', 'Medewerkers mogen agents gebruiken en delen'), ('uit', 'Geen agents')]),
       V('cop_teams', 'Copilot in Teams-vergaderingen', 'choice', 'transcriptie', '',
         opts=[('transcriptie', 'Alleen met opname/transcriptie (deelnemers zien dat)'), ('altijd', 'Ook zonder transcriptie'), ('uit', 'Uit')]),
       V('cop_pin', 'Copilot Chat vastmaken in Teams, Outlook en de Microsoft 365-app', 'bool', True)],
      [H('cop_web', 'Webzoekopdrachten', 'Webzoekopdrachten in Copilot: {cop_web}.', 'Microsoft 365-beheercentrum > Copilot > Instellingen > Webzoekopdrachten', 'cop_web'),
       H('cop_agents', 'Agents', 'Agents: {cop_agents}.', 'Microsoft 365-beheercentrum > Copilot > Agents', 'cop_agents'),
       H('cop_teams', 'Copilot in Teams-vergaderingen', 'Copilot in vergaderingen: {cop_teams}.', 'Teams-beheercentrum > Vergaderingen > Vergaderbeleid > Copilot', 'cop_teams'),
       H('cop_pin', 'Copilot Chat vastmaken', 'Copilot Chat vastgemaakt: {cop_pin}.', 'Microsoft 365-beheercentrum > Copilot > Instellingen > Copilot Chat vastmaken', 'cop_pin')],
      afh='Begin met Teams en delen nalopen en gevoeligheidslabels: Copilot laat alles zien waar een medewerker bij kan.'),
]
PER_ONDERWERP = {o['key']: o for o in ONDERWERPEN}
# keuzes die alleen bij een handmatige stap horen (geen regel): ook in de keuzelijst
for _o in ONDERWERPEN:
    if _o['key'] == 'teams':
        _o['vars'].append(V('teams_extern', 'Externe toegang en gasten in Teams', 'choice', 'beperkt', '',
                            opts=[('beperkt', 'Chatten met andere organisaties mag, gasten alleen via uitnodiging'), ('open', 'Alles open (standaard Microsoft)'),
                                  ('dicht', 'Geen externe toegang en geen gasten')]))


def regels_van(onderwerp: dict, v: dict) -> list[dict]:
    """De regels die bij deze keuzes horen (voorwaardelijke regels vallen weg als de keuze uit staat)."""
    uit = []
    for x in onderwerp['rules']:
        k, voorw = (x, None) if isinstance(x, str) else x
        if voorw is not None and not voorw(v):
            continue
        r = PER_SLEUTEL.get(k)
        if r:
            uit.append(r)
    return uit


def hand_tekst(h: dict, v: dict) -> str:
    """{variabele} in de tekst van een handmatige stap vervangen door de keuze in gewone taal."""
    alle = {x['k']: x for o in ONDERWERPEN for x in o['vars']}

    def vervang(m):
        d = alle.get(m.group(1))
        return waarde_tekst(d, v.get(m.group(1))) if d else m.group(0)
    return re.sub(r'\{(\w+)\}', vervang, h['what'])


def kan_extra(f: dict) -> dict:
    """De licenties van h_baselineregels.kan, aangevuld met wat de nieuwe regels vragen."""
    return dict(f.get('kan') or {})


# =====================================================================================================
# Technisch ontwerp: per regel wat er precies wordt ingesteld (in gewone taal + objectnaam en waarden)
# =====================================================================================================
def tech(regel: dict, v: dict, klant: str = '') -> list[tuple[str, str]]:
    """[(instelling, waarde)] voor het technisch ontwerp."""
    k = regel['key']
    arch, weg = _mrm_dagen(v)
    vaste = {
        'th_archief': [('Exchange Online', 'Enable-Mailbox -Archive voor ' + ('gebruikers- en gedeelde postvakken' if v.get('archief_gedeeld') else 'alle gebruikerspostvakken')),
                       ('Automatisch uitbreidend archief', 'Aan (Set-OrganizationConfig -AutoExpandingArchive, onomkeerbaar)' if v.get('archief_uitbreidend') else 'Uit')],
        'th_mrm': [('Retentietag', f"'{TAG_ARCHIEF}': standaardtag (hele postvak), MoveToArchive na {arch} dagen"),
                   ('Retentietag', f"'{TAG_WEG}': standaardtag, DeleteAndAllowRecovery na {weg} dagen"),
                   ('Retentiebeleid', f"'{MRM_BELEID}' met beide tags, IsDefault (nieuwe postvakken)"),
                   ('Toegewezen aan', 'Gebruikers- en gedeelde postvakken' if v.get('ret_gedeeld', True) else 'Gebruikerspostvakken'),
                   ('Verwerking', 'Managed Folder Assistant (Exchange), circa eens per 7 dagen per postvak')],
        'th_teams_ret': [('Purview-retentiebeleid', ' en '.join(f"'{x[2]}'" for x in TEAMS_DEEL if v.get(x[0], True)) + ' (New-AppRetentionCompliancePolicy)'),
                         ('Locaties', ', '.join(n for n, a in (('Teams-chats', v.get('teams_chats', True)), ('Teams-kanaalberichten', v.get('teams_kanalen', True))) if a) + ' (alle)'),
                         ('Regel', f"{int(v.get('teams_jaar') or 10) * 365} dagen na aanmaak, {ACTIE_NL.get(v.get('teams_actie', 'KeepAndDelete'))}")],
        'th_teams_eigenaar': [('Controle', f"Elk Team minimaal {v.get('teams_min_eigenaren', 2)} eigenaren (Graph /groups/{{id}}/owners)")],
        'th_groep_verloop': [('Entra ID', f"groupLifecyclePolicy: {v.get('groep_verloop')} dagen, alle Microsoft 365-groepen"),
                             ('Melding zonder eigenaar', str(v.get('groep_verloop_mail') or '(geen)'))],
        'th_geen_admin': [('Entra ID > Apparaatinstellingen', "Registrerende gebruiker als lokale beheerder: Geen (deviceRegistrationPolicy)"),
                          ('Global Administrators', 'Blijven lokale beheerder (enableGlobalAdmins)')],
        'th_ap_standaard': [('Autopilot-profielen', 'Gebruikersaccounttype: Standaard (outOfBoxExperienceSetting.userType = standard)')],
        'th_laps': [('Intune-profiel', f"'{LAPS_NAAM}' (instellingencatalogus, alle apparaten)"),
                    ('Back-up', 'Microsoft Entra ID'), ('Wachtwoord', f"{v.get('laps_lengte', 20)} tekens, hoofd- en kleine letters, cijfers, speciale tekens"),
                    ('Nieuw wachtwoord', f"elke {v.get('laps_dagen', 30)} dagen en 8 uur na gebruik (wachtwoord resetten en afmelden)"),
                    ('Account', str(v.get('laps_account') or 'Ingebouwde Administrator')), ('Entra ID', 'LAPS inschakelen: Ja')],
        'th_portaal': [('Intune-app', 'Bedrijfsportal (Microsoft Store, winget 9WZDNCRFJ3PZ), verplicht voor alle apparaten')],
        'th_firewall': [('Intune-profiel', f"'{FW_NAAM}' (instellingencatalogus, alle apparaten)")] +
                       [(f'Profiel {n}', f"Aan; inkomend {'blokkeren' if v.get('fw_inkomend', True) else 'toestaan'}; uitgaand toestaan; meldingen {'aan' if v.get('fw_meldingen') else 'uit'}")
                        for _p, n in FW_PROFIELEN],
        'th_edge_fav': [('Intune-profiel', f"'{FAV_NAAM}' (ManagedFavorites, alle apparaten)"), ('Map', str(v.get('fav_map') or klant or 'Bedrijf'))] +
                       [(x['name'] or 'Favoriet', x['url']) for x in v.get('favorieten') or []],
        'th_tap': [('Verificatiemethode', 'Tijdelijke toegangspas: aan, eenmalig, 60 minuten, 8 tekens')],
        'th_passkey': [('Verificatiemethode', 'Passkeys (FIDO2): aan, zelf registreren toegestaan')],
        'th_campagne': [('Registratiecampagne', 'Aan voor alle gebruikers, Microsoft Authenticator, 1 dag uitstellen')],
    }
    if k in vaste:
        return vaste[k]
    if k.startswith('ca_'):
        return [('Beleid', B.CA_NAAM.get(k, k)), ('Stand na inrichten', 'Alleen rapporteren; na controle Aan'), ('Uitgesloten', 'Noodaccount(s) en Justdata (GDAP)')]
    if k.startswith('in_'):
        return [('Intune (Standaardinrichting)', regel['what'])]
    return [('Instelling', regel['what'])]
