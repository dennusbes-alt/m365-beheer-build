"""Licentienamen van Pax8, Microsoft 365 en Autotask herkennen als dezelfde licentie (v2.117.1).

De namen verschillen vaak: Microsoft heet intern 'SPB' of 'O365_BUSINESS_PREMIUM' (= Business Standard!), Pax8 schrijft
'Microsoft 365 Business Premium (NCE COM MTH)', Autotask 'Business Premium (maand-jaar)', en sommige producten zijn hernoemd
(Azure AD Premium P1 = Microsoft Entra ID P1, Office 365 Business Premium = Microsoft 365 Business Standard).
Werkwijze, van zeker naar minder zeker:
1. handmatige koppeling door de directie (gedeeld 'licentie-naamkoppeling': Microsoft-code of naamsleutel -> Pax8-product);
2. Microsoft-code (skuPartNumber) via `PART` naar een vaste sleutel;
3. naam normaliseren (`sleutel`): hernoemde producten, Plan 1 = P1, termijn- en ruiswoorden weg;
4. per klant de best passende paren (`koppel`): gelijke sleutel, anders dezelfde onderscheidende woorden (editie, plan, nummer)
   en voldoende overlap; elk Pax8-product hooguit één keer, bij twijfel (twee even goede) geen koppeling.
"""
from __future__ import annotations

import json
import re

from .h_backup import GEDEELD

# Microsoft skuPartNumber -> vaste sleutel (zelfde sleutel als `sleutel()` van de productnaam geeft)
PART = {
    'SPB': 'business premium', 'O365_BUSINESS_PREMIUM': 'business standard', 'O365_BUSINESS_ESSENTIALS': 'business basic',
    'O365_BUSINESS': 'apps business', 'SMB_BUSINESS': 'apps business', 'OFFICESUBSCRIPTION': 'apps enterprise',
    'SMB_BUSINESS_PREMIUM': 'business standard', 'SMB_BUSINESS_ESSENTIALS': 'business basic',
    'EXCHANGESTANDARD': 'exchange p1', 'EXCHANGEENTERPRISE': 'exchange p2', 'EXCHANGEDESKLESS': 'exchange kiosk', 'EXCHANGEESSENTIALS': 'exchange essentials',
    'EXCHANGEARCHIVE_ADDON': 'exchange archiving', 'EXCHANGEARCHIVE': 'exchange archiving',
    'STANDARDPACK': 'o365 e1', 'ENTERPRISEPACK': 'o365 e3', 'ENTERPRISEPREMIUM': 'o365 e5', 'ENTERPRISEPREMIUM_NOPSTNCONF': 'o365 e5',
    'DESKLESSPACK': 'o365 f3', 'SPE_E3': 'm365 e3', 'SPE_E5': 'm365 e5', 'SPE_F1': 'm365 f3', 'M365_F1': 'm365 f1', 'SPE_F5_SECCOMP': 'm365 f5',
    'O365_W/O_TEAMS_BUNDLE_M3': 'm365 e3 no teams', 'O365_W/O_TEAMS_BUNDLE_M5': 'm365 e5 no teams',
    'MICROSOFT_365_BUSINESS_PREMIUM_(NO_TEAMS)': 'business premium no teams', 'MICROSOFT_365_BUSINESS_STANDARD_(NO_TEAMS)': 'business standard no teams',
    'O365_BUSINESS_PREMIUM_NO_TEAMS': 'business standard no teams',
    'AAD_PREMIUM': 'entra p1', 'AAD_PREMIUM_P2': 'entra p2', 'EMS': 'ems e3', 'EMSPREMIUM': 'ems e5', 'INTUNE_A': 'intune p1', 'INTUNE_A_D': 'intune devices',
    'ATP_ENTERPRISE': 'defender office p1', 'THREAT_INTELLIGENCE': 'defender office p2', 'DEFENDER_ENDPOINT_P1': 'defender endpoint p1',
    'MDATP_XPLAT': 'defender endpoint p2', 'WIN_DEF_ATP': 'defender endpoint p2', 'MDE_SMB': 'defender business', 'IDENTITY_THREAT_PROTECTION': 'm365 e5 security',
    'VISIOCLIENT': 'visio p2', 'VISIO_PLAN1_DEPT': 'visio p1', 'VISIO_PLAN2_DEPT': 'visio p2', 'PROJECTPROFESSIONAL': 'project p3', 'PROJECTPREMIUM': 'project p5',
    'PROJECT_P1': 'project p1', 'PROJECT_PLAN1_DEPT': 'project p1', 'PROJECT_PLAN3_DEPT': 'project p3', 'PROJECTESSENTIALS': 'project essentials',
    'POWER_BI_PRO': 'power bi pro', 'PBI_PREMIUM_PER_USER': 'power bi premium per user', 'POWER_BI_STANDARD': 'power bi free',
    'TEAMS_ESSENTIALS_AAD': 'teams essentials', 'MICROSOFT_TEAMS_ESSENTIALS': 'teams essentials', 'TEAMS_EXPLORATORY': 'teams exploratory',
    'MICROSOFT_TEAMS_ENTERPRISE_NEW': 'teams enterprise', 'MICROSOFT_TEAMS_PREMIUM': 'teams premium', 'TEAMS_PREMIUM': 'teams premium',
    'MCOEV': 'teams phone standard', 'MCOEV_VIRTUALUSER': 'teams phone resource account', 'PHONESYSTEM_VIRTUALUSER': 'teams phone resource account',
    'MCOPSTN1': 'teams calling plan domestic', 'MCOPSTN2': 'teams calling plan international', 'MCOPSTNC': 'communications credits',
    'MCOPSTN_5': 'teams calling plan domestic 120', 'MCOPSTNEAU2': 'teams calling plan', 'BUSINESS_VOICE_MED2_TELCO': 'business voice',
    'MCOMEETADV': 'audio conferencing', 'MCOCAP': 'teams shared devices', 'MCOTEAMS_ESSENTIALS': 'teams phone with calling plan',
    'MICROSOFT_365_COPILOT': 'copilot', 'M365_COPILOT': 'copilot', 'COPILOT_PRO': 'copilot pro',
    'WINDOWS_STORE': 'windows store', 'WIN10_VDA_E3': 'windows enterprise e3', 'WIN10_VDA_E5': 'windows enterprise e5', 'WINDOWS_BUSINESS': 'windows business',
    'Microsoft_Entra_Suite': 'entra suite', 'RIGHTSMANAGEMENT': 'azure information protection p1', 'INFORMATION_PROTECTION_COMPLIANCE': 'm365 e5 compliance',
    'FLOW_PER_USER': 'power automate per user', 'POWERAPPS_PER_USER': 'power apps per user', 'DYN365_BUSCENTRAL_ESSENTIAL': 'business central essentials',
    'DYN365_BUSCENTRAL_PREMIUM': 'business central premium', 'DYN365_BUSCENTRAL_TEAM_MEMBER': 'business central team members',
    'O365_EXTRA_STORAGE': 'office 365 extra file storage', 'SHAREPOINTSTORAGE': 'office 365 extra file storage', 'SHAREPOINTSTANDARD': 'sharepoint p1',
    'SHAREPOINTENTERPRISE': 'sharepoint p2', 'ONEDRIVESTANDARD': 'onedrive p1', 'MICROSOFT_BUSINESS_CENTER': 'business center',
}
PART = {k.upper(): v for k, v in PART.items()}

# hernoemde producten en schrijfwijzen (volgorde telt: eerst de langste)
HERNOEMD = [
    (r'office 365 business premium', 'business standard'), (r'office 365 business essentials', 'business basic'),
    (r'office 365 business(?! (basic|standard|premium))', 'apps business'), (r'microsoft 365 apps for business|m365 apps for business|apps for business', 'apps business'),
    (r'microsoft 365 apps for enterprise|apps for enterprise|office 365 proplus|office 365 pro plus', 'apps enterprise'),
    (r'azure (active directory|ad) premium', 'entra'), (r'microsoft entra id|entra id|azure ad', 'entra'),
    (r'enterprise mobility \+ security|enterprise mobility and security|\bems\b', 'ems'),
    (r'microsoft intune|intune', 'intune'), (r'defender for office 365|defender for o365|office 365 advanced threat protection|\batp\b', 'defender office'),
    (r'defender for endpoint', 'defender endpoint'), (r'defender for business', 'defender business'),
    (r'exchange online', 'exchange'), (r'teams phone system|phone system', 'teams phone standard'), (r'teams phone standard|microsoft teams phone', 'teams phone standard'),
    (r'microsoft 365 copilot|copilot for microsoft 365', 'copilot'), (r'visio online', 'visio'), (r'project online', 'project'),
    (r'microsoft teams', 'teams'), (r'microsoft 365 (e\d|f\d)', r'm365 \1'), (r'office 365 (e\d|f\d)', r'o365 \1'),
    (r'microsoft 365 business', 'business'), (r'm365 business', 'business'),
]
# woorden die niets zeggen over welke licentie het is (termijn, verkoopvorm, merk)
RUIS = set('microsoft ms new commerce experience nce com mth ann annual monthly month year yearly trial nonprofit edu corporate csp legacy '
           'commercial subscription abonnement license licentie licenties per user gebruiker the for voor and en with met maand jaar maand-maand '
           'maand-jaar jaar-jaar jaarcommitment maandelijks opzegbaar jaarlijks vooraf commitment billing billed paid upfront term p1y p1m '
           'online plan add-on addon on'.split())
# onderscheidende woorden: moeten aan beide kanten gelijk zijn (anders is het een andere licentie)
ONDERSCHEID = re.compile(r'^(e\d|f\d|p\d|g\d|a\d|basic|standard|premium|essentials|kiosk|business|enterprise|pro|free|apps|no|teams|copilot|exchange|entra|'
                         r'intune|defender|office|endpoint|visio|project|power|bi|phone|calling|domestic|international|audio|archiving|sharepoint|onedrive|'
                         r'm365|o365|ems|windows|security|compliance|storage|resource|central|suite)$')


def sleutel(naam: str) -> str:
    """Vaste sleutel van een licentienaam ('Microsoft 365 Business Premium (NCE COM MTH)' -> 'business premium')."""
    t = str(naam or '').lower()
    t = re.sub(r'\[[^\]]*\]', ' ', t)
    t = re.sub(r'\((?!no teams|zonder teams)[^)]*\)', lambda m: ' ' + m.group(0)[1:-1] + ' ', t)   # (Plan 1) -> plan 1, maar '(no Teams)' blijft betekenis houden
    t = t.replace('zonder teams', 'no teams').replace('without teams', 'no teams').replace('w/o teams', 'no teams')
    t = re.sub(r'\bplan\s*(\d)\b', r'p\1', t)
    t = re.sub(r'\bp\s+(\d)\b', r'p\1', t)
    t = re.sub(r'\s+-\s+', ' ', t)
    for pat, nieuw in HERNOEMD:
        t = re.sub(pat, nieuw, t)
    w = [x for x in re.findall(r'[a-z0-9+]+', t) if x not in RUIS and x != '365']
    if 'teams' in w and 'no' in w:   # 'no teams' als één begrip achteraan
        w = [x for x in w if x not in ('no', 'teams')] + ['no', 'teams']
    uit, gezien = [], set()
    for x in w:
        if x not in gezien:
            gezien.add(x)
            uit.append(x)
    return ' '.join(uit)


def ms_sleutel(part: str, naam: str) -> str:
    return PART.get(str(part or '').upper()) or sleutel(naam)


def _onderscheid(s: str) -> set:
    return {w for w in s.split() if ONDERSCHEID.match(w)}


def score(a: str, b: str) -> float:
    """0 = andere licentie, 1 = zeker dezelfde."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    wa, wb = set(a.split()), set(b.split())
    if _onderscheid(a) != _onderscheid(b):
        return 0.0
    gedeeld = len(wa & wb) / len(wa | wb)
    if wa <= wb or wb <= wa:
        gedeeld = max(gedeeld, 0.8)
    return round(gedeeld, 3) if gedeeld >= 0.6 else 0.0


# ---------------------------------------------------------------- handmatige koppelingen (directie)
def handmatig() -> dict:
    """{ 'ms:<PART>' | 'n:<sleutel>' : pax8ProductId } (voor alle klanten)."""
    w = GEDEELD.lees_raw('licentie-naamkoppeling', 60)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def handmatig_zet(bron: str, product_id: str | None) -> dict:
    w = GEDEELD.lees_raw('licentie-naamkoppeling', 0)
    k = json.loads(w) if w else {}
    if product_id:
        k[bron] = str(product_id)
    else:
        k.pop(bron, None)
    GEDEELD.schrijf_raw('licentie-naamkoppeling', json.dumps(k))
    return k


def koppel(bronnen: list[dict], doelen: list[dict], vast: dict | None = None) -> dict:
    """Beste paren bron -> doel. bronnen/doelen: [{id, key (sleutel), hand (sleutel voor de handmatige koppeling)?}].
    Geeft {bron-id: doel-id}. Elk doel hooguit één keer (behalve handmatig); bij twee even goede kandidaten geen koppeling."""
    vast = vast or {}
    uit: dict = {}
    doel_ids = {d['id'] for d in doelen}
    for b in bronnen:   # 1. handmatig
        h = vast.get(b.get('hand') or '') or vast.get('n:' + b['key'])
        if h and h in doel_ids:
            uit[b['id']] = h
    paren = []
    for b in bronnen:
        if b['id'] in uit:
            continue
        s = sorted(((score(b['key'], d['key']), d['id']) for d in doelen), reverse=True)
        s = [x for x in s if x[0] > 0]
        if not s:
            continue
        if len(s) > 1 and s[0][0] == s[1][0] and s[0][0] < 1:
            continue   # twijfel
        paren.extend((sc, b['id'], did) for sc, did in s)
    bezet = set(uit.values())
    for sc, bid, did in sorted(paren, reverse=True):
        if bid in uit or did in bezet:
            continue
        uit[bid] = did
        bezet.add(did)
    return uit
