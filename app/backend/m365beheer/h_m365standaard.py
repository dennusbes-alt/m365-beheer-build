"""Inrichting NEN 7510 / NIS2 in Microsoft 365 (v2.143, 'cstd.', Microsoft 365 > Compliance > Inrichting NEN 7510 / NIS2).

Zelfde opzet als de Standaardinrichting van Intune: per onderdeel wat in orde is en wat ontbreekt, en met één klik (of per onderdeel) goed zetten.
- `cstd.stand {profile: 'nen'|'nis2', fresh}` leest alleen: de controles van de meting (h_readiness, profiel nen of nis2) per onderdeel (`DELEN`),
  het beleid voor voorwaardelijke toegang dat de app beheert ('Justdata - ...', met stand Aan / Alleen rapporteren), een voorstel voor het
  noodaccount (uitgesloten van voorwaardelijke toegang) en of de klant Entra ID P1 heeft.
- `cstd.zet {parts, profile, mode: 'report'|'on', exclude: [userId], publicGroups}` = klus die de gekozen onderdelen na elkaar inricht:
  - voorwaardelijke toegang: 'Justdata - MFA voor alle gebruikers', '- MFA voor beheerders', '- Oude aanmeldmethoden blokkeren'. Gebruikers van
    Justdata via GDAP (serviceProvider) en het gekozen noodaccount zijn altijd uitgesloten. Eerst 'Alleen rapporteren' (aanbevolen) of direct aan;
    nog een keer uitvoeren werkt het bestaande Justdata-beleid bij (niets dubbel). Zonder Entra ID P1: Security Defaults aan (alleen als er geen
    beleid voor voorwaardelijke toegang bestaat).
  - de directe acties uit h_readiness.FIXES (toestemming voor apps, app-registraties, DKIM, externe afzenders, extern doorsturen, bijlagen,
    SharePoint/OneDrive delen, standaard deellink, auditlog, postvak-auditing, optioneel openbare groepen privé).
- Wat niet automatisch kan (DNS-records voor SPF/DMARC, gevoeligheidslabels in Purview, inactieve accounts, aantal beheerders) staat er met de
  precieze stap en een knop naar het onderdeel van de app. Apparaten verwijzen naar de Standaardinrichting van Intune.
NIET getest met een echte klant (vooral voorwaardelijke toegang met het rolsjabloon-id's en Security Defaults).
"""
from __future__ import annotations

import logging

from . import klussen
from .clients import ApiFout
from .context import Ctx, VERS, api

log = logging.getLogger('m365beheer')
VOOR = 'Justdata - '
CA_PAD = '/identity/conditionalAccess/policies'
SD_PAD = '/policies/identitySecurityDefaultsEnforcementPolicy'
# rolsjablonen (vast bij Microsoft): beheerdersrollen die altijd MFA moeten gebruiken
ROLLEN_BEHEER = {
    '62e90394-69f5-4237-9190-012177145e10': 'Global Administrator', '194ae4cb-b126-40b2-bd5b-6091b380977d': 'Security Administrator',
    '29232cdf-9323-42fd-ade2-1d097af3e4de': 'Exchange Administrator', 'f28a1f50-f6e7-4571-818b-6a12f2af6b6c': 'SharePoint Administrator',
    'fe930be7-5e62-47db-91af-98c3a49a38b1': 'User Administrator', 'b0f54661-2d74-4c50-afa3-1ec803f12efe': 'Billing Administrator',
    'b1be1c3e-b65d-4f19-8427-f6fa0d97feb9': 'Conditional Access Administrator', '3a2c62db-5318-420d-8d74-23affee5d9d5': 'Intune Administrator',
    '729827e3-9c14-49f7-bb1b-9608f156bbb8': 'Helpdesk Administrator', 'e8611ab8-c189-46e8-94e1-60213ab1f814': 'Privileged Role Administrator',
    '9b895d92-2cd3-44c7-9d02-a6ac2d5ea5c3': 'Application Administrator', '158c047a-c907-4556-b7ef-446551a6b5f7': 'Cloud Application Administrator',
    'c4e39bd9-1100-46d3-8c65-fb160da0071f': 'Authentication Administrator', '7be44c8a-adaf-4e2a-84d6-ab2649e08a13': 'Privileged Authentication Administrator',
}
CA_BELEID = {
    'ca_mfa': (VOOR + 'MFA voor alle gebruikers', 'Iedereen meldt zich aan met MFA bij alle apps.'),
    'ca_admin': (VOOR + 'MFA voor beheerders', 'Beheerdersrollen altijd met MFA, ook als het andere beleid zou ontbreken.'),
    'ca_legacy': (VOOR + 'Oude aanmeldmethoden blokkeren', 'POP, IMAP, SMTP-aanmelding en oude ActiveSync zonder MFA worden geblokkeerd.'),
}

# onderdeel: (sleutel, titel, wat het doet, wat de medewerkers merken, controles, acties (ca_* of FIXES-sleutel), handmatig)
DELEN = [
    ('mfa', 'Aanmelden met MFA', 'Voorwaardelijke toegang: iedereen met MFA, beheerders altijd met MFA, oude aanmeldmethoden geblokkeerd.',
     'Medewerkers zonder MFA moeten bij de volgende aanmelding de Authenticator-app instellen. Oude mailprogramma\'s (POP/IMAP) werken niet meer.',
     ['mfa_reg', 'mfa_enf', 'admins_mfa', 'legacy'], ['ca_mfa', 'ca_admin', 'ca_legacy'], ''),
    ('apps', 'Apps en toestemming', 'Gebruikers geven geen toestemming meer aan apps van buiten en maken geen app-registraties.',
     'Een medewerker die een nieuwe app wil koppelen, vraagt dat aan bij de servicedesk.', ['consent', 'apps'], ['consent', 'apps_create'], ''),
    ('mail', 'E-mailbeveiliging', 'DKIM aan, externe afzenders gemarkeerd, extern doorsturen geblokkeerd en gevaarlijke bijlagen tegengehouden.',
     'Mail van buiten krijgt het label "Extern". Automatisch doorsturen naar een privéadres werkt niet meer.',
     ['spf', 'dkim', 'dmarc', 'extern', 'forward', 'bijlagen'], ['dkim', 'externaltag', 'autoforward', 'attachments'],
     'SPF en DMARC staan in de DNS van de domeinen: die kan de app niet zetten. Zie Domeinen voor het juiste record (DMARC minimaal p=quarantine).'),
    ('delen', 'Delen van bestanden', 'Geen anonieme links in SharePoint en OneDrive; de standaard deellink wordt "Specifieke personen".',
     'Bestaande "Iedereen"-links werken niet meer; externen worden uitgenodigd en melden zich aan.', ['sp', 'od', 'linktype', 'openbaar'],
     ['sp_sharing', 'od_sharing', 'sp_linktype'], ''),
    ('logging', 'Logging en audit', 'Unified Audit Log en postvak-auditing aan: nodig om incidenten te onderzoeken en vragen van een auditor te beantwoorden.',
     'Niets.', ['ual', 'mbaudit'], ['ual', 'mailboxaudit'], ''),
    ('accounts', 'Accounts en beheerders', 'Noodaccount, 2 tot 4 Global Administrators, aparte beheeraccounts, geen ongebruikte accounts en actuele gasten.',
     'Niets, zolang ongebruikte accounts echt ongebruikt zijn.', ['breakglass', 'ga', 'admin_apart', 'inactief', 'gasten'], [],
     'Dit vraagt een keuze per account: ruim op via Inactieve gebruikers en Gebruikers beheren. Leg het noodaccount vast in IT Glue.'),
    ('apparaten', 'Apparaten', 'Beheerd in Intune, versleuteld, bijgewerkt en een nalevingsbeleid.', 'Zie de Standaardinrichting van Intune.',
     ['intune', 'cpol', 'bitlocker', 'os', 'patch', 'stale'], [], 'Richt dit in met de Standaardinrichting (Apparaten > Standaardinrichting).'),
    ('labels', 'Gevoeligheidslabels', 'Classificatie van documenten en mail (bijv. Openbaar, Intern, Vertrouwelijk, Medisch).',
     'Medewerkers kiezen een label bij documenten en mail; versleutelde labels beschermen gevoelige informatie.', ['labels'], [],
     'Labels maak je in Microsoft Purview volgens het labelplan van het project (Projecten > het project > Gevoeligheidslabels), met instructie voor de medewerkers.'),
]
TITEL = {k: t for k, t, *_ in DELEN}
LINK = {'accounts': 'opruim', 'apparaten': 'istandaard', 'labels': 'nen7510', 'mail': 'domeinen'}


# ---------------------------------------------------------------- lezen (los te vervangen in de testmodus)
def _rapport(c: Ctx, profiel: str, vers: bool) -> dict:
    from . import h_readiness as R
    from . import h_projectwerk  # noqa: F401 - registreert het NIS2-profiel
    if vers:
        c.t.weg('readiness-feiten', 'compliance-gebruikers', 'compliance-apparaten')
    return R._rapport(c, profiel)


def _ca_beleid(c: Ctx) -> list[dict] | None:
    """Alle beleidsregels voor voorwaardelijke toegang; None = niet beschikbaar (geen Entra ID P1 of geen rechten)."""
    try:
        return c.g.all(CA_PAD)
    except ApiFout as e:
        log.info('Voorwaardelijke toegang lezen: %s', e)
        return None


def _security_defaults(c: Ctx) -> bool | None:
    try:
        return bool((c.g.get(SD_PAD) or {}).get('isEnabled'))
    except ApiFout:
        return None


def _gebruikers(c: Ctx) -> list[dict]:
    return c.g.all('/users?$select=id,displayName,userPrincipalName,accountEnabled&$top=999')


def _noodaccounts(users: list[dict]) -> list[dict]:
    import re
    p = re.compile(r'nood|break.?glass|emergency|glas', re.I)
    return [{'id': u['id'], 'name': u.get('displayName') or '', 'upn': u.get('userPrincipalName') or ''} for u in users
            if p.search(str(u.get('displayName') or '') + ' ' + str(u.get('userPrincipalName') or ''))]


def _stand(c: Ctx, profiel: str, vers: bool) -> dict:
    from . import h_readiness as R
    r = _rapport(c, profiel, vers)
    per = {x['key']: x for x in r['checks']}
    beleid = _ca_beleid(c)
    eigen = {p.get('displayName'): p for p in beleid or [] if str(p.get('displayName') or '').startswith(VOOR)}
    sd = _security_defaults(c)
    try:
        users = _gebruikers(c)
    except ApiFout:
        users = []
    from . import h_ca as CA
    namen = {u['id']: u.get('displayName') or u.get('userPrincipalName') or '' for u in users}
    delen = []
    for k, titel, wat, merkt, ctrl, acties, hand in DELEN:
        punten = []
        for ck in ctrl:
            x = per.get(ck)
            if x:
                punten.append({'key': ck, 'title': x['title'], 'status': x['status'], 'text': x['text'], 'ref': x.get('ref') or ''})
        act = []
        for a in acties:
            if a.startswith('ca_'):
                naam, uitleg = CA_BELEID[a]
                p = eigen.get(naam)
                act.append({'key': a, 'title': naam.replace(VOOR, ''), 'what': uitleg, 'impact': '', 'auto': beleid is not None,
                            'state': 'ok' if p and p.get('state') == 'enabled' else 'report' if p and p.get('state') == 'enabledForReportingButNotEnforced' else 'off' if p else 'missing',
                            'kept': _behouden(CA._model(p), namen) if p else []})
            elif a in R.FIXES:
                fx = R.FIXES[a]
                act.append({'key': a, 'title': fx['what'], 'what': fx['what'], 'impact': fx['impact'], 'auto': True, 'state': None})
        open_ = [x for x in punten if x['status'] in ('err', 'warn')]
        onbekend = [x for x in punten if x['status'] == 'unknown']
        ca_open = [x for x in act if x['key'].startswith('ca_') and x['state'] != 'ok']
        staat = 'ok' if not open_ and not ca_open and punten else 'onbekend' if onbekend and not open_ else 'mist' if open_ and len(open_) == len(punten) else 'deels'
        if not punten and not act:
            staat = 'onbekend'
        delen.append({'key': k, 'title': titel, 'what': wat, 'notice': merkt, 'points': punten, 'actions': act, 'manual': hand, 'link': LINK.get(k),
                      'state': staat, 'todo': len(open_) + len(ca_open), 'canApply': any(x['auto'] for x in act)})
    return {'profile': profiel, 'score': r['score'], 'parts': delen, 'p1': beleid is not None, 'securityDefaults': sd,
            'otherCa': len([p for p in beleid or [] if not str(p.get('displayName') or '').startswith(VOOR)]),
            'breakglass': _noodaccounts(users), 'users': len(users), 'errors': list((r.get('errors') or {}).keys())}


@api('cstd.stand')
def cstd_stand(c: Ctx, b: dict) -> dict:
    profiel = 'nis2' if b.get('profile') == 'nis2' else 'nen'
    return c.t.cache(f'cstd.stand:{profiel}', lambda: _stand(c, profiel, bool(b.get('fresh'))), VERS, bool(b.get('fresh')))


# ---------------------------------------------------------------- inrichten
def model(sleutel: str, mode: str, uitsluiten: list[str]) -> dict:
    """Model voor h_ca._naar_graph (zelfde vorm als het scherm Voorwaardelijke toegang)."""
    m = {'name': CA_BELEID[sleutel][0], 'state': 'enabled' if mode == 'on' else 'enabledForReportingButNotEnforced',
         'users': {'include': 'all', 'includeUsers': [], 'includeGroups': [], 'includeRoles': [], 'excludeUsers': list(uitsluiten), 'excludeGroups': [],
                   'excludeRoles': [], 'excludeGuests': False, 'excludeServiceProvider': True},
         'apps': {'include': 'all', 'includeApps': [], 'excludeApps': [], 'action': ''},
         'clientAppTypes': [], 'platforms': {'include': [], 'exclude': []}, 'locations': {'include': [], 'exclude': []}, 'signInRisk': [], 'userRisk': [],
         'grant': {'block': False, 'controls': ['mfa'], 'operator': 'OR', 'strength': ''},
         'session': {'frequency': None, 'frequencyType': 'hours', 'everyTime': False, 'persistentBrowser': '', 'appEnforced': False}}
    if sleutel == 'ca_admin':
        m['users'].update({'include': 'select', 'includeRoles': list(ROLLEN_BEHEER)})
    if sleutel == 'ca_legacy':
        m['clientAppTypes'] = ['exchangeActiveSync', 'other']
        m['grant'] = {'block': True, 'controls': [], 'operator': 'OR', 'strength': ''}
    return m


def _ca_zet(c: Ctx, sleutel: str, mode: str, uitsluiten: list[str]) -> str:
    from . import h_ca as CA
    beleid = _ca_beleid(c)
    if beleid is None:
        raise ApiFout('Voorwaardelijke toegang is bij deze klant niet beschikbaar (Entra ID P1 nodig, bijvoorbeeld in Business Premium).')
    naam = CA_BELEID[sleutel][0]
    bestaand = next((p for p in beleid if p.get('displayName') == naam), None)
    m = model(sleutel, mode, uitsluiten)
    if bestaand:
        if bestaand.get('state') == 'enabled' and mode != 'on':
            m['state'] = 'enabled'   # staat al aan: nooit terug naar alleen rapporteren
        oud = CA._model(bestaand)
        _behoud(m, oud)   # M1: uitzonderingen en voorwaarden die er al in staan blijven staan
        body = CA._naar_graph(m, bestaand)
        _ca_post(c, bestaand['id'], body)
        bleef = _behouden(oud)
        return f"{naam}: bijgewerkt ({CA.STATUS.get(body['state'], body['state'])})" + (f"; bleef staan: {'; '.join(bleef)}" if bleef else '') + '.'
    body = CA._naar_graph(m)
    _ca_post(c, None, body)
    return f"{naam}: aangemaakt ({CA.STATUS.get(body['state'], body['state'])})."


def _behoud(m: dict, oud: dict) -> None:
    """M1: bij een bestaand Justdata-beleid de eigen uitzonderingen en voorwaarden van de beheerder overnemen in het nieuwe model
    (uitgesloten gebruikers/groepen/rollen/gasten, uitgezonderde apps, locaties, platforms, risico en sessie). Het noodaccount komt erbij."""
    ou = oud.get('users') or {}
    m['users']['excludeUsers'] = list(dict.fromkeys([*(ou.get('excludeUsers') or []), *m['users']['excludeUsers']]))
    for k in ('excludeGroups', 'excludeRoles'):
        m['users'][k] = list(ou.get(k) or [])
    m['users']['excludeGuests'] = bool(ou.get('excludeGuests'))
    m['apps']['excludeApps'] = list((oud.get('apps') or {}).get('excludeApps') or [])
    for k in ('platforms', 'locations'):
        x = oud.get(k) or {}
        if x.get('include') or x.get('exclude'):
            m[k] = {'include': list(x.get('include') or []), 'exclude': list(x.get('exclude') or [])}
    for k in ('signInRisk', 'userRisk'):
        if oud.get(k):
            m[k] = list(oud[k])
    s = oud.get('session') or {}
    if s.get('frequency') or s.get('everyTime') or s.get('persistentBrowser') or s.get('appEnforced'):
        m['session'] = dict(s)


def _behouden(oud: dict, namen: dict | None = None) -> list[str]:
    """M1: wat er in een bestaand Justdata-beleid aan eigen uitzonderingen en voorwaarden staat (blijft bij bijwerken staan), in gewone taal."""
    u, uit = oud.get('users') or {}, []
    ids = [i for i in u.get('excludeUsers') or [] if i]
    if ids:
        bekend = [namen[i] for i in ids if namen and namen.get(i)]
        rest = len(ids) - len(bekend)
        uit.append('uitgesloten: ' + ', '.join(bekend + ([f'{rest} gebruiker(s)'] if rest else [])))
    if u.get('excludeGroups'):
        uit.append(f"{len(u['excludeGroups'])} uitgesloten groep(en)")
    if u.get('excludeRoles'):
        uit.append(f"{len(u['excludeRoles'])} uitgesloten rol(len)")
    if u.get('excludeGuests'):
        uit.append('gasten uitgesloten')
    if (oud.get('apps') or {}).get('excludeApps'):
        uit.append(f"{len(oud['apps']['excludeApps'])} uitgezonderde app(s)")
    lo, pl = oud.get('locations') or {}, oud.get('platforms') or {}
    if lo.get('include') or lo.get('exclude'):
        uit.append('voorwaarde op locatie')
    if pl.get('include') or pl.get('exclude'):
        uit.append('voorwaarde op platform')
    if oud.get('signInRisk') or oud.get('userRisk'):
        uit.append('voorwaarde op risico')
    s = oud.get('session') or {}
    if s.get('frequency') or s.get('everyTime') or s.get('persistentBrowser') or s.get('appEnforced'):
        uit.append('sessie-instellingen')
    return uit


def _ca_post(c: Ctx, pid: str | None, body: dict) -> None:
    if pid:
        c.g.patch(f'{CA_PAD}/{pid}', body)
    else:
        c.g.post(CA_PAD, body)


def _security_defaults_aan(c: Ctx) -> str:
    beleid = _ca_beleid(c)
    if beleid:
        return 'Security Defaults niet aangezet: er bestaat al beleid voor voorwaardelijke toegang.'
    if _security_defaults(c):
        return 'Security Defaults stond al aan (MFA voor iedereen, oude aanmeldmethoden geblokkeerd).'
    c.g.patch(SD_PAD, {'isEnabled': True})
    return 'Security Defaults aangezet: iedereen registreert MFA, beheerders altijd met MFA en oude aanmeldmethoden zijn geblokkeerd.'


def _fix(c: Ctx, sleutel: str) -> None:
    from . import h_readiness as R
    R.FIXES[sleutel]['fn'](c)


def _uitvoeren(c: Ctx, sleutel: str, keus: dict) -> dict:
    from . import h_readiness as R
    deel = next(x for x in DELEN if x[0] == sleutel)
    regels = []
    acties = list(deel[5])
    if sleutel == 'delen' and keus['publicGroups']:
        acties.append('public_groups')
    stappen = len(acties) or 1
    for i, a in enumerate(acties):
        klussen.stap(c, (CA_BELEID[a][0] if a.startswith('ca_') else R.FIXES[a]['what'])[:80], (i + 0.5) / stappen)
        try:
            if a.startswith('ca_'):
                if not keus['p1']:
                    if a == 'ca_mfa':
                        regels.append(_security_defaults_aan(c))
                    continue
                regels.append(_ca_zet(c, a, keus['mode'], keus['exclude']))
            else:
                _fix(c, a)
                regels.append(f"Toegepast: {R.FIXES[a]['what']}")
        except ApiFout as e:
            regels.append(f"FOUT bij {CA_BELEID[a][0] if a.startswith('ca_') else R.FIXES[a]['what']}: {e}")
            c.L(f'FOUT: {e}')
    c.t.weg('readiness-feiten', 'compliance-gebruikers', 'securescore', 'cstd.stand:nen', 'cstd.stand:nis2')
    for r in regels:
        c.L(r)
    return {'tekst': '\n'.join(regels), 'errors': sum(1 for r in regels if r.startswith('FOUT'))}


@api('cstd.zet')
def cstd_zet(c: Ctx, b: dict) -> dict:
    volg = [k for k, *_ in DELEN]
    delen = [k for k in volg if k in {str(x) for x in b.get('parts') or []} and next(x for x in DELEN if x[0] == k)[5]]
    if not delen:
        raise ApiFout('Kies minimaal één onderdeel dat de app kan inrichten.')
    p1 = _ca_beleid(c) is not None
    uitsluiten = [str(x) for x in b.get('exclude') or [] if x]
    if 'mfa' in delen and p1 and not uitsluiten and not b.get('noBreakglass'):
        raise ApiFout('Kies het noodaccount dat buiten voorwaardelijke toegang blijft (of bevestig dat er nog geen is). Zonder noodaccount kun je jezelf buitensluiten.')
    keus = {'mode': 'on' if b.get('mode') == 'on' else 'report', 'exclude': uitsluiten, 'publicGroups': bool(b.get('publicGroups')), 'p1': p1}
    c.L(f"Inrichting {'NIS2' if b.get('profile') == 'nis2' else 'NEN 7510'} gestart: {', '.join(TITEL[k] for k in delen)}"
        + (f" (voorwaardelijke toegang {'direct aan' if keus['mode'] == 'on' else 'eerst alleen rapporteren'})" if 'mfa' in delen else '') + '.')
    return klussen.start(c, 'Inrichting NEN 7510 / NIS2', delen, lambda sub, k: {'key': k, **_uitvoeren(sub, k, keus)}, lambda k: TITEL[k], tegelijk=1)


@api('cstd.aanzetten')
def cstd_aanzetten(c: Ctx, b: dict) -> dict:
    """Justdata-beleid voor voorwaardelijke toegang van 'Alleen rapporteren' naar 'Aan' (na controle van de aanmeldingen)."""
    beleid = _ca_beleid(c)
    if beleid is None:
        raise ApiFout('Voorwaardelijke toegang is bij deze klant niet beschikbaar.')
    aan = [p for p in beleid if str(p.get('displayName') or '').startswith(VOOR) and p.get('state') == 'enabledForReportingButNotEnforced' and
           (not b.get('keys') or any(CA_BELEID[k][0] == p.get('displayName') for k in b['keys'] if k in CA_BELEID))]
    if aan and _security_defaults(c):   # Microsoft weigert ander beleid zolang dit aan staat; Baselines regelt de overstap (noodaccount, dan uit)
        raise ApiFout('Security Defaults staat bij deze klant aan; Microsoft laat voorwaardelijke toegang dan niet aanzetten. '
                      'Zet dit beleid aan via Baselines: daar kies je het noodaccount en gaat Security Defaults in dezelfde stap uit.')
    n, mis = 0, []
    for p in aan:
        try:
            _ca_post(c, p['id'], {'state': 'enabled'})
        except ApiFout as e:
            mis.append(f"{p['displayName']}: {str(e)[:200]}")
            continue
        c.L(f"{p['displayName']}: staat nu aan.")
        n += 1
    c.t.weg('cstd.stand:nen', 'cstd.stand:nis2')
    if mis:
        raise ApiFout(f"{n} van {len(aan)} aangezet. Niet gelukt: {'; '.join(mis)}")
    return {'enabled': n}
