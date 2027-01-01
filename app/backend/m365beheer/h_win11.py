"""Bewaking > Windows-updates > Windows 10 naar 11: controleren of een computer Windows 11 aankan en de upgrade inplannen.

- Geschikt: Intune (Eindpuntanalyse: upgradeEligibility met per onderdeel wat niet voldoet) of het Datto-component
  'Windows 11-upgrade' (server/datto/Windows-11-upgrade.ps1) met Mode=controle. Onbekend = eerst controleren, nooit zomaar inplannen.
- Inplannen (alleen directie): via Intune een functie-updatebeleid (windowsFeatureUpdateProfiles) met startdatum op een eigen groep,
  via Datto hetzelfde component met Mode=upgrade: een geplande taak op de computer zelf, die de upgrade door Windows Update laat doen.
- Rondes, voortgang en het stoppen ervan lopen via h_winupdates.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import is_directie

BETA = 'https://graph.microsoft.com/beta'
PROFIEL = BETA + '/deviceManagement/windowsFeatureUpdateProfiles'
COMPONENT = re.compile(r'windows[\s-]*11[\s-]*upgrade', re.I)
SCRIPT = 'Windows-11-upgrade.ps1'
MIST = {'tpmCheckFailed': 'geen TPM 2.0', 'secureBootCheckFailed': 'Secure Boot niet mogelijk of uit', 'processorFamilyCheckFailed': 'processor te oud',
        'processorCoreCountCheckFailed': 'te weinig processorkernen', 'processorSpeedCheckFailed': 'processor te langzaam',
        'processor64BitCheckFailed': 'geen 64-bits processor', 'ramCheckFailed': 'te weinig geheugen (minimaal 4 GB)',
        'storageCheckFailed': 'schijf te klein (minimaal 64 GB)', 'osCheckFailed': 'huidige Windows-versie te oud'}
GEEN_UPGRADE = {'26H1'}   # alleen voor nieuwe apparaten, niet als upgrade


def versies(catalogus: list) -> list[str]:
    """Windows 11-versies uit de catalogus van Microsoft waar je naartoe kunt, nieuwste eerst ('Windows 11, version 25H2')."""
    uit: dict = {}
    vandaag = date.today().isoformat()
    for x in catalogus:
        v = str(x.get('version') or '')
        m = re.fullmatch(r'Windows 11, version (\d\dH\d)', v)
        if 'feature' in str(x.get('@odata.type') or '').lower() and m and m[1] not in GEEN_UPGRADE and str(x.get('endOfSupportDate') or '9999')[:10] > vandaag:
            uit[v] = m[1]
    return sorted(uit, key=lambda v: uit[v], reverse=True)


def geschikt(g) -> dict:
    """{Intune-apparaat-id: {ok: True/False/None, why}} uit de Eindpuntanalyse. Staat die uit, dan is de lijst leeg."""
    velden = 'deviceId,upgradeEligibility,' + ','.join(MIST)
    uit = {}
    for x in g.all(f"{BETA}/deviceManagement/userExperienceAnalyticsWorkFromAnywhereMetrics('allDevices')/metricDevices?$select={velden}"):
        st = str(x.get('upgradeEligibility') or '').lower()
        mist = [t for k, t in MIST.items() if x.get(k) is True]
        if x.get('deviceId'):
            uit[x['deviceId']] = {'ok': True if st in ('capable', 'upgraded') else False if st == 'notcapable' else None, 'why': ', '.join(mist)}
    return uit


def route(d: dict, lic, comp: str, gemeten: dict | None) -> None:
    """elig: ja / nee / onbekend met uitleg; via11: intune / datto / '' met reden; check11: via Datto te controleren."""
    d.update(elig='', eligWhy='', via11='', why11='', check11=False)
    if not d['w10']:
        return
    b = d.get('w11') or {}
    if gemeten and (b.get('ok') is None or gemeten.get('ok') is False):   # op de computer zelf gemeten
        b = gemeten
    d['elig'] = 'ja' if b.get('ok') else 'nee' if b.get('ok') is False else 'onbekend'
    d['eligWhy'] = b.get('why') or ''
    if d['ltsc']:
        d['why11'] = 'LTSC-versie: alleen met een nieuwe installatie.'
        return
    prive = d['owner'] == 'personal'
    datto = bool(d['uid'] and comp and d['online'] and not prive)
    if d['elig'] == 'nee':
        d['why11'] = 'Voldoet niet aan de vereisten' + (f": {d['eligWhy']}" if d['eligWhy'] else '') + '.'
        d['check11'] = datto   # opnieuw controleren kan, bijvoorbeeld na een BIOS-wijziging
        return
    if d['elig'] == 'onbekend':
        d['check11'] = datto
        d['why11'] = 'Nog niet bekend of deze computer Windows 11 aankan.' + (
            '' if datto else ' Privéapparaat.' if prive else " Het Datto-component 'Windows 11-upgrade' is nog niet klaargezet." if d['uid'] and not comp
            else ' Staat nu uit; de app controleert hem zodra hij online gezien wordt.' if d['uid']
            else ' Intune meet dit; de uitslag komt meestal binnen een dag nadat de computer opnieuw is gestart.' if d['meting'] == 'aan'
            else ' Deze klant heeft het meten in Intune zelf uitgeschakeld.' if d['meting'] == 'geweigerd'
            else ' Niet in Datto RMM; de meting in Intune staat nog uit.')
        return
    if d['beheer'] != 'datto' and d['iid'] and not prive and lic is not False and d['entraId'] and d['trust'] in ('AzureAd', 'ServerAd'):
        d['via11'] = 'intune'
    elif datto:
        d['via11'] = 'datto'
    else:
        d['why11'] = 'Datto-patchbeheer regelt deze computer, dus inplannen gaat via Datto. ' if d['beheer'] == 'datto' else ''
        d['why11'] += ('Privéapparaat.' if prive else 'Niet via Intune te plannen en niet in Datto RMM.' if not d['uid']
                      else "Het Datto-component 'Windows 11-upgrade' is nog niet klaargezet." if not comp else 'Staat uit of is offline (Datto).')


def uitstel(g) -> str:
    """Update-ring die de upgrade bij deze klant kan tegenhouden of vertragen (Microsoft: uitstel op 0 bij een functie-updatebeleid)."""
    try:
        for x in g.all(BETA + '/deviceManagement/deviceConfigurations'):
            if 'windowsUpdateForBusiness' not in str(x.get('@odata.type') or ''):
                continue
            if x.get('featureUpdatesPaused'):
                return f"Update-ring '{x.get('displayName')}' heeft functie-updates op pauze staan; de upgrade wacht tot de pauze eraf is."
            if (x.get('featureUpdatesDeferralPeriodInDays') or 0) > 0:
                return f"Update-ring '{x.get('displayName')}' stelt functie-updates {x['featureUpdatesDeferralPeriodInDays']} dagen uit; dat kan de upgrade vertragen."
    except ApiFout:
        pass
    return ''


# ---------------------------------------------------------------- uitvoeren (aangeroepen door h_winupdates)
def kort(versie: str) -> str:
    return versie.rsplit(' ', 1)[-1]


def naam(r: dict) -> str:
    return f"Justdata Windows 11-upgrade {kort(r['version'])} {(r.get('start') or '')[:10] or 'direct'}"


def variabelen(meta: dict) -> dict:
    """Altijd alle drie en nooit leeg: Datto weigert onbekende of lege variabelen."""
    return {'Mode': 'controle' if meta['kind'] == 'w11check' else 'upgrade', 'Version': kort(meta.get('version') or '25H2'), 'StartAt': meta.get('start') or 'direct'}


def intune_plan(c: Ctx, dev: list, meta: dict) -> dict:
    from . import h_winupdates as W
    from .h_intune import _probeer
    g, nm = c.g, naam(meta)
    gid, mis = W._groep(c, dev, nm, 'Gemaakt door Justdata beheer: computers die de upgrade naar Windows 11 krijgen. Laat de groep staan tot alles over is.')

    def beleid() -> None:
        p = next((x for x in g.all(PROFIEL) if x.get('displayName') == nm), None)
        if not p:
            body = {'@odata.type': '#microsoft.graph.windowsFeatureUpdateProfile', 'displayName': nm, 'featureUpdateVersion': meta['version'],
                    'description': 'Gemaakt door Justdata beheer (Windows 10 naar 11).', 'roleScopeTagIds': ['0'],
                    'installLatestWindows10OnWindows11IneligibleDevice': False, 'installFeatureUpdatesOptional': False}
            if meta.get('start'):
                start = datetime.fromisoformat(meta['start']).astimezone(timezone.utc)
                body['rolloutSettings'] = {'@odata.type': 'microsoft.graph.windowsUpdateRolloutSettings', 'offerStartDateTimeInUTC': start.strftime('%Y-%m-%dT%H:%M:%SZ'),
                                           'offerEndDateTimeInUTC': None, 'offerIntervalInDays': None}
            p = g.post(PROFIEL, body)
        W._toewijzen(g, PROFIEL, p['id'], gid, 'windowsFeatureUpdateProfile')
    _probeer(c, beleid)
    W._sync(g, [d for d in dev if d['id'] not in mis])
    return mis


def uitkomst(x: dict) -> dict | None:
    """Uitvoer van het component -> stand (None = nog bezig)."""
    t = x.get('output') or ''
    if x.get('ok') is None and x.get('status') not in ('completed', 'expired', 'failed'):
        return None
    if x.get('status') == 'expired' and not t:
        return {'jobOk': False, 'text': 'De Datto-job is verlopen: de computer was niet online.'}
    uit: dict = {'jobOk': True}
    if 'CONTROLE=ok' in t:
        uit['w11'] = {'ok': True, 'why': ''}
        uit['text'] = 'Geschikt voor Windows 11.'
    m = re.search(r'CONTROLE=nee:?\s*(.*)', t)
    if m:
        uit['w11'] = {'ok': False, 'why': m[1].strip()[:200]}
        uit['text'] = 'Niet geschikt: ' + m[1].strip()[:200]
    m = re.search(r'GEPLAND=(.+)', t)
    if m:
        uit['text'] = f'Staat gepland op de computer: {m[1].strip()}.'
    m = re.search(r'FOUT:?\s*(.+)', t)
    if m or x.get('ok') is False and 'w11' not in uit:
        uit.update(jobOk=False, text=(m[1].strip() if m else 'De Datto-job is mislukt.')[:200])
    if x.get('ok') is None and 'text' not in uit:   # job klaar zonder uitslag
        from .h_omgevingen import ONBEKEND
        return {'jobOk': False, 'onb': True, 'text': ONBEKEND}
    uit.setdefault('text', 'Klaar.')
    return uit


def onthoud(regels: list, nieuw: dict) -> None:
    """Uitkomst van de controle per Datto-apparaat bewaren (gedeeld), zodat iedereen hem ziet."""
    from . import h_winupdates as W
    erbij = {d['uid']: {**nieuw[d['id']]['w11'], 'at': date.today().isoformat()} for d in regels if d.get('uid') and (nieuw.get(d['id']) or {}).get('w11')}
    if erbij:
        W._doc_zetten(lambda doc: doc.setdefault('w11', {}).update(erbij))


def stand(r: dict, d: dict, x: dict | None) -> tuple[str, str]:
    """Stand van een computer in een ronde (x = de computer in het overzicht van nu)."""
    if d.get('jobOk') is False and not (d.get('onb') and x and not x['w10']):
        return 'fout', d.get('text') or 'De Datto-job is mislukt.'
    if r['kind'] == 'w11check':
        return ('klaar', d.get('text') or 'Gecontroleerd.') if d.get('jobOk') else ('bezig', 'Controle loopt.')
    if x and not x['w10']:
        return 'klaar', f"Over op {x['release']}."
    if (d.get('w11') or {}).get('ok') is False:
        return 'fout', d.get('text') or 'Niet geschikt.'
    start = r.get('start') or ''
    if start and datetime.fromisoformat(start) > datetime.now():
        wanneer = datetime.fromisoformat(start).strftime('%d-%m-%Y %H:%M' if d['via'] == 'datto' else '%d-%m-%Y')
        return 'gepland', f'Gepland op {wanneer}.'
    if x and x['away']:
        return 'weg', f"Al {x['days']} dagen niet online." if x['days'] is not None else 'Nooit online gezien.'
    return 'bezig', 'De upgrade is aangeboden. Downloaden en installeren kan enkele uren duren, daarna is een herstart nodig.'


def annuleren(r: dict) -> list[str]:
    """Geplande taak van computers via Datto weghalen. Geeft de fouten."""
    from . import h_winupdates as W
    from .h_omgevingen import _quickjob
    dev = [d for d in r['devices'] if d['via'] == 'datto' and not d.get('error') and d.get('jobOk') is not False]
    nu = {d['id']: d for o in W._organisaties('')[0] for d in o['devices']}
    dev = [d for d in dev if d['id'] not in nu or nu[d['id']]['w10']]
    comp = W._component(COMPONENT) if dev else ''
    fout = []
    for d in dev:
        if not comp or not (nu.get(d['id']) or {}).get('online'):
            fout.append(f"{d['name']}: {'staat uit, probeer het later opnieuw' if comp else 'het Datto-component ontbreekt'}")
            continue
        try:
            _quickjob(d['uid'], f"Windows 11-upgrade annuleren - {d['name']}", comp, {**variabelen(r), 'Mode': 'annuleren'})
        except Exception as e:  # noqa: BLE001
            fout.append(f"{d['name']}: {str(e)[:120]}")
    return fout


# ---------------------------------------------------------------- acties
def _keuze(c: Ctx, b: dict, veld: str) -> tuple[list, int]:
    from . import h_winupdates as W
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout('Alleen de directie kan dit.')
    if not W._JOB['eind']:
        raise ApiFout('Haal eerst de stand van alle klanten op.')
    ids = {str(i) for i in b.get('devices') or []}
    return [{**d, 'orgName': o['name'], 'via': d['via11'] if veld == 'via11' else 'datto'} for o in W._organisaties('')[0] for d in o['devices'] if d['id'] in ids and d[veld]], len(ids)


@api('wu.w11.controle')
def w11_controle(c: Ctx, b: dict) -> dict:
    """{devices: [id]}: via Datto op de computer zelf nagaan of Windows 11 kan. Verandert niets op de computer."""
    from . import h_winupdates as W
    gekozen, n = _keuze(c, b, 'check11')
    if not gekozen:
        raise ApiFout('Geen van de gekozen computers kan nu via Datto worden gecontroleerd.')
    rid = W._ronde_starten(c, {'kind': 'w11check', 'release': ''}, gekozen, W._component(COMPONENT))
    c.L(f'Controle op Windows 11 gestart op {len(gekozen)} computer(s).')
    return {'id': rid, 'devices': len(gekozen), 'skipped': n - len(gekozen)}


@api('wu.w11.plan')
def w11_plan(c: Ctx, b: dict) -> dict:
    """{devices: [id], version, start: 'JJJJ-MM-DDTUU:MM' of ''}: upgrade naar Windows 11 inplannen ('' = zo snel mogelijk)."""
    from . import h_winupdates as W
    versie = str(b.get('version') or '')
    if not re.fullmatch(r'Windows 11, version \d\dH\d', versie) or W._JOB['versies'] and versie not in W._JOB['versies']:
        raise ApiFout('Kies een Windows 11-versie uit de lijst.')
    start = str(b.get('start') or '')
    if start:
        try:
            start = datetime.fromisoformat(start).strftime('%Y-%m-%dT%H:%M')
        except ValueError:
            raise ApiFout('Kies een geldige datum en tijd.') from None
        if datetime.fromisoformat(start) <= datetime.now():
            raise ApiFout('Kies een moment in de toekomst.')
    gekozen, n = _keuze(c, b, 'via11')
    from . import h_wupatch as PB
    gekozen = [d for i, d in enumerate(gekozen) if i >= 100 or d['beheer'] != 'datto' or not PB.win11_via_beleid(d['uid'])]   # zelfde grens als wu.vooraf
    if not gekozen:
        raise ApiFout('Bij geen van de gekozen computers kan de upgrade worden ingepland.')
    rid = W._ronde_starten(c, {'kind': 'w11', 'release': '', 'version': versie, 'start': start}, gekozen, W._component(COMPONENT))
    c.L(f"Upgrade naar {versie} ingepland voor {len(gekozen)} computer(s){' op ' + start.replace('T', ' ') if start else ', zo snel mogelijk'}.")
    return {'id': rid, 'devices': len(gekozen), 'skipped': n - len(gekozen)}
