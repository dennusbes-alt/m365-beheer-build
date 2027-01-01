"""Printers: status, problemen oplossen en uitrol per groep (v2.146, 'prt.', Microsoft 365 > Apparaten > Printers: status en uitrol).

Eén overzicht voor Universal Print (direct gekoppelde printers en printers via de connector) en de printserver (via Datto RMM).
- Status (`prt.status`): per printer soort, merk/model, plek, IP/share/driver, staat met uitleg, wachtende en vastgelopen taken,
  wie mag printen, naar welke groepen hij wordt uitgerold; daaronder de printserver (spooler, connector, schijf, logboek) en een
  lijst problemen met per probleem wat er mis is, waarom, en een knop 'Oplossen' of de stappen.
- Printserver: Datto-componenten 'Printserver controle' (alleen lezen), 'Printserver herstellen' (Actie, Printer) en
  'Printer toevoegen' (Pad, Actie) uit server/datto/. Server = de Datto-machine met de hostnaam van de Universal Print-connector,
  anders gekozen in het scherm (gedeeld 'printservers' {tenantId: {uid, name}}). Laatste controle gedeeld in 'printserver-stand'.
  Oplossen gebeurt alleen na een klik (keuze Justdata).
- Uitrol per groep (Intune): Universal Print-printers alleen per GEBRUIKER (Microsoft: PrinterProvisioning-CSP is user-scope) via
  een settings catalog-beleid 'Justdata Printer - <printer>' (definities worden opgezocht: `_up_definities`); de groepen krijgen
  ook toegang tot de share. Printserver-printers per apparaat (Intune-script als SYSTEM: printui /ga) en per gebruiker (script als
  gebruiker: Add-Printer -ConnectionName). Groepen 'Printers - ...' (beveiligingsgroepen, omschrijving zegt gebruikers of apparaten).
- Op één computer zetten (`prt.computer`): printserver-printer direct via Datto 'Printer toevoegen'; Universal Print-printer: de
  hoofdgebruiker van de computer in de gebruikersgroep van die printer + Intune-synchronisatie.
NIET getest met een echte tenant/printserver: settings catalog-definities voor Printer Provisioning, deviceManagementScripts,
connector-gezondheid (beta deviceHealth) en de uitvoer van de Datto-componenten.
"""
from __future__ import annotations

import base64
import copy
import json
import logging
import re
import threading
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from .clients import ApiFout, parallel
from .context import API, Ctx, api

log = logging.getLogger('m365beheer')
BETA = 'https://graph.microsoft.com/beta'
VOOR = 'Justdata Printer - '
GROEP = 'Printers - '
DETAILS = {
    'paused': ('Gepauzeerd', 'err'), 'mediaJam': ('Papier vast', 'err'), 'mediaNeeded': ('Papier nodig', 'err'), 'mediaEmpty': ('Papier op', 'err'),
    'mediaLow': ('Papier bijna op', 'warn'), 'coverOpen': ('Klep open', 'err'), 'doorOpen': ('Deur open', 'err'), 'interlockOpen': ('Klep/vergrendeling open', 'err'),
    'inputTrayMissing': ('Papierlade ontbreekt', 'err'), 'outputTrayMissing': ('Uitvoerlade ontbreekt', 'err'), 'outputAreaFull': ('Uitvoerlade vol', 'err'),
    'outputAreaAlmostFull': ('Uitvoerlade bijna vol', 'warn'), 'markerSupplyLow': ('Toner/inkt bijna op', 'warn'), 'markerSupplyEmpty': ('Toner/inkt op', 'err'),
    'tonerLow': ('Toner bijna op', 'warn'), 'tonerEmpty': ('Toner op', 'err'), 'markerWasteAlmostFull': ('Restbak bijna vol', 'warn'), 'markerWasteFull': ('Restbak vol', 'err'),
    'fuserOverTemp': ('Fuser te warm', 'err'), 'fuserUnderTemp': ('Fuser warmt op', 'warn'), 'spoolAreaFull': ('Geheugen vol', 'err'), 'shutdown': ('Uitgeschakeld', 'err'),
    'connectingToDevice': ('Verbinden met de printer', 'warn'), 'timedOut': ('Reageert niet (time-out)', 'err'), 'offline': ('Offline', 'err'),
    'movingToPaused': ('Wordt gepauzeerd', 'warn'), 'stopping': ('Stopt', 'warn'), 'developerLow': ('Developer bijna op', 'warn'), 'developerEmpty': ('Developer op', 'err'),
    'opticalPhotoConductorNearEndOfLife': ('Drum bijna versleten', 'warn'), 'opticalPhotoConductorLifeOver': ('Drum versleten', 'err'),
    'other': ('Andere melding (zie de printer)', 'warn'), 'none': ('', 'ok'),
}
SRV_STATUS = {'Normal': ('Klaar', 'ok'), 'Paused': ('Gepauzeerd', 'err'), 'Error': ('Fout', 'err'), 'PendingDeletion': ('Wordt verwijderd', 'warn'),
              'PaperJam': ('Papier vast', 'err'), 'PaperOut': ('Papier op', 'err'), 'ManualFeed': ('Handmatige invoer', 'warn'), 'PaperProblem': ('Papierprobleem', 'err'),
              'Offline': ('Offline', 'err'), 'IOActive': ('Bezig', 'ok'), 'Busy': ('Bezig', 'ok'), 'Printing': ('Bezig met afdrukken', 'ok'), 'OutputBinFull': ('Uitvoerlade vol', 'err'),
              'NotAvailable': ('Niet beschikbaar', 'err'), 'Waiting': ('Wacht', 'ok'), 'Processing': ('Bezig', 'ok'), 'Initializing': ('Start op', 'warn'),
              'WarmingUp': ('Warmt op', 'ok'), 'TonerLow': ('Toner bijna op', 'warn'), 'NoToner': ('Toner op', 'err'), 'PagePunt': ('Fout bij pagina', 'err'),
              'UserIntervention': ('Actie op de printer nodig', 'err'), 'OutOfMemory': ('Geheugen vol', 'err'), 'DoorOpen': ('Deur open', 'err'), 'ServerUnknown': ('Onbekend', 'warn'),
              'PowerSave': ('Energiebesparing', 'ok')}
_lock = threading.Lock()
_JOBS: dict = {}   # tenant -> {'controle': {uid, device, start}}


def _nu() -> datetime:
    return datetime.now(timezone.utc)


def _min_geleden(iso: str) -> float | None:
    try:
        return (_nu() - datetime.fromisoformat(str(iso).replace('Z', '+00:00'))).total_seconds() / 60
    except (ValueError, TypeError):
        return None


def _tid(c: Ctx) -> str:
    return str(getattr(c.t, 'id', '') or 'onbekend')


def _kort(naam: str) -> str:
    return re.sub(r'[^a-z0-9]', '', str(naam or '').lower())


# ================================================================ IO (los, zodat de testmodus ze kan vervangen)
def _connector_info(c: Ctx) -> tuple[dict, dict]:
    """({printerId: [connectorId]}, {connectorId: laatste verbinding ISO of ''})"""
    per, gezond = {}, {}
    try:
        for p in c.g.all('/print/printers?$top=500&$select=id&$expand=connectors($select=id)'):
            per[p['id']] = [x['id'] for x in p.get('connectors') or []]
    except ApiFout as e:
        log.info('Printers met connectors: %s', e)
    try:
        for x in c.g.all(BETA + '/print/connectors?$top=200'):
            gezond[x['id']] = str(((x.get('deviceHealth') or {}).get('lastConnectionTime')) or '')
    except ApiFout as e:
        log.info('Connector-gezondheid (beta): %s', e)
    return per, gezond


def _jobs(c: Ctx, pid: str) -> list[dict]:
    return (API['print.jobs'](c, {'printerId': pid}) or {}).get('jobs') or []


def _toegang(c: Ctx, sid: str) -> dict:
    return API['print.share.access'](c, {'id': sid}) or {}


def _uitrol_lezen(c: Ctx) -> tuple[list, list]:
    """(beleid, scripts) van de app: [{id, name, groups: [groupId]}]."""
    pol, scr = [], []
    for x in c.g.all(BETA + "/deviceManagement/configurationPolicies?$select=id,name&$expand=assignments&$top=500"):
        if str(x.get('name') or '').startswith(VOOR):
            pol.append({'id': x['id'], 'name': x['name'], 'groups': [(a.get('target') or {}).get('groupId') for a in x.get('assignments') or [] if (a.get('target') or {}).get('groupId')]})
    for x in c.g.all(BETA + '/deviceManagement/deviceManagementScripts?$expand=assignments&$top=500'):
        if str(x.get('displayName') or '').startswith(VOOR):
            scr.append({'id': x['id'], 'name': x['displayName'], 'runAs': x.get('runAsAccount') or '',
                        'groups': [(a.get('target') or {}).get('groupId') for a in x.get('assignments') or [] if (a.get('target') or {}).get('groupId')]})
    return pol, scr


def _groepen_lezen(c: Ctx) -> list[dict]:
    uit = []
    for g in c.g.all(f"/groups?$filter=startswith(displayName,'{GROEP.strip()}')&$select=id,displayName,description&$top=999"):
        d = str(g.get('description') or '')
        try:
            n = len(c.g.all(f"/groups/{g['id']}/members?$select=id&$top=999"))
        except Exception:  # noqa: BLE001
            n = None
        uit.append({'id': g['id'], 'name': g.get('displayName') or '', 'kind': 'devices' if 'apparaten' in d.lower() else 'users', 'count': n})
    return uit


def _groep_leden(c: Ctx, gid: str) -> list[dict]:
    return [{'id': x['id'], 'name': x.get('displayName') or '', 'upn': x.get('userPrincipalName') or '', 'type': 'device' if 'device' in str(x.get('@odata.type')) else 'user'}
            for x in c.g.all(f'/groups/{gid}/members?$select=id,displayName,userPrincipalName&$top=999')]


def _groep_maken(c: Ctx, naam: str, soort: str) -> dict:
    alias = re.sub(r'[^a-zA-Z0-9]', '', naam)[:40] or 'printers'
    g = c.g.post('/groups', {'displayName': naam, 'mailNickname': f'{alias}{int(time.time()) % 10000}', 'mailEnabled': False, 'securityEnabled': True, 'groupTypes': [],
                             'description': f"Justdata printergroep: {'apparaten' if soort == 'devices' else 'gebruikers'}"})
    return {'id': g['id'], 'name': naam, 'kind': soort, 'count': 0}


def _lid(c: Ctx, gid: str, oid: str, erbij: bool) -> None:
    if erbij:
        try:
            c.g.post(f'/groups/{gid}/members/$ref', {'@odata.id': f'https://graph.microsoft.com/v1.0/directoryObjects/{oid}'})
        except ApiFout as e:
            if 'already exist' not in str(e).lower():
                raise
    else:
        c.g.delete(f'/groups/{gid}/members/{oid}/$ref')


# v2.161: oorzaak van "Resource '<id>' does not exist or one of its queried reference-property objects are not present" bij
# 'Nieuwe printergroep': de groep werd gemaakt en direct daarna kregen leden een $ref; Entra kent een net aangemaakte groep de eerste
# seconden nog niet op elke server (replicatie). Ook een verwijderde gebruiker/apparaat in de keuzelijst gaf deze fout, en daarna bleef
# een lege groep staan. Nu: ID's vooraf controleren (getByIds), bij een nieuwe groep opnieuw proberen en bij een fout opruimen.
GUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$', re.I)


def bestaat_niet(e: Exception) -> bool:
    """Pure functie: zegt Graph dat het object (nog) niet bestaat?"""
    t = str(e).lower()
    return getattr(e, 'status', 0) == 404 or 'does not exist' in t or 'request_resourcenotfound' in t or 'resource not found' in t


def _bestaande_ids(c: Ctx, ids: list) -> set:
    """Welke object-ID's bestaan echt in Entra ID (gebruikers, apparaten of groepen)."""
    ids = [i for i in dict.fromkeys(str(x) for x in ids) if GUID.match(i)]
    gevonden: set = set()
    for n in range(0, len(ids), 1000):
        r = c.g.post('/directoryObjects/getByIds?$select=id', {'ids': ids[n:n + 1000], 'types': ['user', 'device', 'group']}) or {}
        gevonden |= {str(x.get('id')) for x in r.get('value') or []}
    return gevonden


def _lid_zeker(c: Ctx, gid: str, oid: str, nieuwe_groep: bool, slaap=time.sleep) -> None:
    """Lid toevoegen; kent Entra de (net gemaakte) groep nog niet, dan even wachten en opnieuw (max. ~30 s)."""
    wachten = [1, 2, 4, 8, 15] if nieuwe_groep else [2]
    for n in range(len(wachten) + 1):
        try:
            _lid(c, gid, oid, True)
            return
        except ApiFout as e:
            if not bestaat_niet(e) or n == len(wachten):
                raise
            slaap(wachten[n])


def _groep_weg(c: Ctx, gid: str) -> None:
    c.g.delete(f'/groups/{gid}')


def _groep_hernoem(c: Ctx, gid: str, naam: str) -> None:
    c.g.patch(f'/groups/{gid}', {'displayName': naam})


def _groep_naam(c: Ctx, gid: str) -> str:
    return str((c.g.get(f'/groups/{gid}?$select=id,displayName') or {}).get('displayName') or '')


def _groep_op_naam(c: Ctx, naam: str) -> list[str]:
    """ID's van Entra-groepen met precies deze naam (v2.161.2: nooit twee groepen met dezelfde naam)."""
    q = naam.replace("'", "''")
    return [g['id'] for g in c.g.all(f"/groups?$filter=displayName eq '{q}'&$select=id,displayName&$top=50") if g.get('displayName') == naam]


def _kandidaten(c: Ctx, soort: str) -> list[dict]:
    if soort == 'devices':
        return [{'id': d['id'], 'name': d.get('displayName') or '', 'sub': d.get('operatingSystemVersion') or ''}
                for d in c.g.all("/devices?$filter=operatingSystem eq 'Windows'&$select=id,displayName,operatingSystemVersion,deviceId&$top=999")]
    return [{'id': u['id'], 'name': u.get('displayName') or '', 'sub': u.get('userPrincipalName') or ''}
            for u in c.g.all('/users?$filter=accountEnabled eq true&$select=id,displayName,userPrincipalName&$top=999') if u.get('userPrincipalName')]


def _up_definities(c: Ctx) -> list[dict]:
    """Settings catalog-definities voor Printer Provisioning (worden opgezocht, niet hard gecodeerd; eerste keer gelogd)."""
    defs = []
    for f in ("startswith(id,'user_vendor_msft_printerprovisioning')", "startswith(id,'user_vendor_msft_universalprint')"):
        try:
            defs = c.g.all(BETA + f'/deviceManagement/configurationSettings?$filter={f}')
        except ApiFout as e:
            log.info('Printer Provisioning-definities (%s): %s', f, e)
        if defs:
            break
    if defs and not _JOBS.get('_deflog'):
        _JOBS['_deflog'] = True
        log.info('Printer Provisioning-definities: %s', [(d.get('id'), d.get('@odata.type'), d.get('childIds')) for d in defs][:20])
    return defs


def _beleid_bouwen(defs: list[dict], waarden: dict) -> dict:
    """Settings catalog-instantie (recursief) uit de definities; waarden op trefwoord: clouddeviceid, printersharedid, printersharedname, action=install."""
    per = {d['id']: d for d in defs}
    kind_ids = {k for d in defs for k in (d.get('childIds') or [])}
    top = next((d for d in defs if d['id'] not in kind_ids and 'collection' in str(d.get('@odata.type')).lower()), None) \
        or next((d for d in defs if d['id'] not in kind_ids), None)
    if not top:
        raise ApiFout('De Intune-instellingen voor Printer Provisioning zijn niet gevonden bij deze klant.')

    def inst(d: dict) -> dict:
        t, i = str(d.get('@odata.type') or '').lower(), d['id'].lower()
        kids = [inst(per[k]) for k in d.get('childIds') or [] if k in per]
        if 'groupcollection' in t or 'groupsettingcollection' in t:
            return {'@odata.type': '#microsoft.graph.deviceManagementConfigurationGroupSettingCollectionInstance', 'settingDefinitionId': d['id'],
                    'groupSettingCollectionValue': [{'children': kids}]}
        if 'settinggroup' in t or 'groupsetting' in t:
            return {'@odata.type': '#microsoft.graph.deviceManagementConfigurationGroupSettingInstance', 'settingDefinitionId': d['id'], 'groupSettingValue': {'children': kids}}
        if 'choice' in t:
            opts = d.get('options') or []
            o = next((x for x in opts if 'install' in str(x.get('itemId') or x.get('name') or '').lower() and 'uninstall' not in str(x.get('itemId') or '').lower()), opts[0] if opts else {})
            return {'@odata.type': '#microsoft.graph.deviceManagementConfigurationChoiceSettingInstance', 'settingDefinitionId': d['id'],
                    'choiceSettingValue': {'value': o.get('itemId') or '', 'children': kids}}
        sleutel = next((k for k in waarden if k in i), None)
        return {'@odata.type': '#microsoft.graph.deviceManagementConfigurationSimpleSettingInstance', 'settingDefinitionId': d['id'],
                'simpleSettingValue': {'@odata.type': '#microsoft.graph.deviceManagementConfigurationStringSettingValue', 'value': waarden.get(sleutel, '')}}
    return {'@odata.type': '#microsoft.graph.deviceManagementConfigurationSetting', 'settingInstance': inst(top)}


def _beleid_zet(c: Ctx, naam: str, waarden: dict, groepen: list[str], bestaand: str | None) -> str:
    if not bestaand:
        defs = _up_definities(c)
        body = {'name': naam, 'description': 'Universal Print-printer, uitgerold door Justdata beheer', 'platforms': 'windows10', 'technologies': 'mdm',
                'settings': [_beleid_bouwen(defs, waarden)]}
        bestaand = c.g.post(BETA + '/deviceManagement/configurationPolicies', body)['id']
    c.g.post(BETA + f'/deviceManagement/configurationPolicies/{bestaand}/assign',
             {'assignments': [{'target': {'@odata.type': '#microsoft.graph.groupAssignmentTarget', 'groupId': g}} for g in groepen]})
    return bestaand


def _script_zet(c: Ctx, naam: str, inhoud: str, als: str, groepen: list[str], bestaand: str | None) -> str:
    body = {'displayName': naam, 'description': 'Printer van de printserver, uitgerold door Justdata beheer', 'runAsAccount': als,
            'enforceSignatureCheck': False, 'runAs32Bit': False, 'fileName': 'justdata-printer.ps1',
            'scriptContent': base64.b64encode(inhoud.encode('utf-8')).decode()}
    if bestaand:
        c.g.patch(BETA + f'/deviceManagement/deviceManagementScripts/{bestaand}', body)
    else:
        bestaand = c.g.post(BETA + '/deviceManagement/deviceManagementScripts', body)['id']
    c.g.post(BETA + f'/deviceManagement/deviceManagementScripts/{bestaand}/assign',
             {'deviceManagementScriptAssignments': [{'target': {'@odata.type': '#microsoft.graph.groupAssignmentTarget', 'groupId': g}} for g in groepen]})
    return bestaand


def _intune_apparaat(c: Ctx, naam: str) -> dict | None:
    l = c.g.all(f"/deviceManagement/managedDevices?$filter=deviceName eq '{naam.replace(chr(39), '')}'&$select=id,deviceName,userId,userPrincipalName,userDisplayName")
    return l[0] if l else None


def _sync(c: Ctx, mid: str) -> None:
    c.g.post(f'/deviceManagement/managedDevices/{mid}/syncDevice')


# ---- Datto
def _datto_apparaten() -> list[dict]:
    from . import h_rmm as R
    if not R._sleutels():
        return []
    return R._apparaten()


def _component(naam_re: str, vers: bool = False) -> str:
    from .h_omgevingen import _componentenlijst
    for x in _componentenlijst(vers):
        if re.search(naam_re, x['name'], re.I):
            return x['uid']
    return ''


def _datto_job(device_uid: str, naam: str, comp_re: str, comp_naam: str, var: dict) -> dict:
    from .h_omgevingen import _quickjob
    comp = _component(comp_re) or _component(comp_re, vers=True)   # net aangemaakt in de ComStore: lijst een keer vers ophalen
    if not comp:
        raise ApiFout(f"Het Datto-component '{comp_naam}' staat nog niet in de Datto ComStore. Maak het eenmalig aan met het script "
                      f"server/datto/{comp_naam.replace(' ', '-')}.ps1 (Components > New Component > PowerShell, naam precies '{comp_naam}').")
    return _quickjob(device_uid, naam, comp, var)


def _datto_resultaat(job_uid: str, device_uid: str) -> dict:
    from .h_omgevingen import _resultaat
    return _resultaat(job_uid, device_uid)


def _job_klaar(r: dict) -> bool:
    """Ook klaar als Datto de job afrondt zonder uitslag: dan niet tot de time-out blijven wachten."""
    return r.get('ok') is not None or r.get('status') in ('completed', 'expired', 'failed')


def _gedeeld(sleutel: str) -> dict:
    from .h_backup import GEDEELD
    try:
        return json.loads(GEDEELD.lees_raw(sleutel) or '{}')
    except Exception:  # noqa: BLE001
        return {}


def _gedeeld_schrijf(sleutel: str, fn):
    """Vers lezen, fn(alles) past aan, schrijven met de versie erbij; schreef een collega net ook iets, dan opnieuw lezen en opnieuw toepassen."""
    from .h_backup import GEDEELD, Botsing
    for poging in range(6):
        w, tag = GEDEELD.lees_vers_tag(sleutel)
        alles = json.loads(w or '{}')
        r = fn(alles)
        try:
            GEDEELD.schrijf_als(sleutel, json.dumps(alles), tag)
            return r
        except Botsing:
            time.sleep(0.4 * (poging + 1))
    raise ApiFout('Een collega wijzigde dit tegelijk; probeer het opnieuw.')


def _gedeeld_zet(sleutel: str, tid: str, waarde) -> None:
    _gedeeld_schrijf(sleutel, lambda alles: alles.__setitem__(tid, waarde))


def _gedeeld_wijzig(sleutel: str, tid: str, fn):
    """v2.161: vers lezen, fn(huidige waarde van deze klant) -> nieuwe waarde, en in één keer schrijven: nooit een half opgeslagen stand
    en geen wijziging van een collega overschrijven die net daarvoor is opgeslagen. Gooit fn een fout, dan wordt er niets geschreven."""
    def zet(alles: dict):
        nieuw = fn(copy.deepcopy(alles.get(tid)))
        if nieuw is None:
            alles.pop(tid, None)
        else:
            alles[tid] = nieuw
        return nieuw
    return _gedeeld_schrijf(sleutel, zet)


# ================================================================ printserver
def _server(c: Ctx, connectors: list[dict]) -> dict | None:
    """De printserver in Datto: gekozen, anders de machine met de hostnaam van de connector."""
    gekozen = _gedeeld('printservers').get(_tid(c))
    if gekozen:
        return gekozen
    hosts = {_kort(str(x.get('host') or x.get('name') or '').split('.')[0]) for x in connectors}
    hosts.discard('')
    if not hosts:
        return None
    try:
        d = next((d for d in _datto_apparaten() if _kort(d['name']) in hosts), None)
    except Exception as e:  # noqa: BLE001
        log.info('Printserver in Datto zoeken: %s', e)
        return None
    return {'uid': d['uid'], 'name': d['name'], 'auto': True} if d else None


def parse_controle(tekst: str) -> dict:
    """Uitvoer van 'Printserver controle' -> {server, printers, jobs, events}."""
    uit = {'server': {}, 'printers': [], 'jobs': [], 'events': []}
    for r in str(tekst or '').splitlines():
        soort, _, rest = r.strip().partition('|')
        if soort not in ('PSRV', 'PPRN', 'PJOB', 'PEVT') or not rest:
            continue
        try:
            d = json.loads(rest)
        except ValueError:
            continue
        if soort == 'PSRV':
            uit['server'] = d
        else:
            uit[{'PPRN': 'printers', 'PJOB': 'jobs', 'PEVT': 'events'}[soort]].append(d)
    return uit


def _stand_server(c: Ctx, srv: dict | None) -> dict:
    """Laatste controle (gedeeld) + of er een loopt; een klare job wordt hier verwerkt."""
    st = _gedeeld('printserver-stand').get(_tid(c)) or {}
    job = (_JOBS.get(_tid(c)) or {}).get('controle')
    if job and srv:
        r = _datto_resultaat(job['uid'], job['device'])
        if _job_klaar(r) or time.time() - job['start'] > 900:
            with _lock:
                (_JOBS.get(_tid(c)) or {}).pop('controle', None)
            data = parse_controle(r.get('output') or '')
            if data['server']:
                st = {'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'device': srv.get('name'), **data}
                try:
                    _gedeeld_zet('printserver-stand', _tid(c), st)
                except Exception as e:  # noqa: BLE001
                    log.info('Printserver-stand bewaren: %s', e)
            else:
                st = {**st, 'error': ('De controle gaf geen bruikbare uitvoer: ' + (r.get('output') or 'leeg')[-300:]) if _job_klaar(r) else 'De controle duurde te lang (de server reageerde niet binnen 15 minuten).'}
        else:
            st = {**st, 'running': True}
    return st


# ================================================================ problemen
def _probleem(key, niveau, printer, titel, tekst, fix=None, stappen=None) -> dict:
    return {'key': key, 'level': niveau, 'printer': printer, 'title': titel, 'text': tekst, 'fix': fix, 'steps': stappen or []}


def problemen(printers: list[dict], srv: dict, server: dict | None, licentie) -> list[dict]:
    """Pure functie (los te testen): wat er mis is, waarom, en hoe het op te lossen."""
    p_ = []
    if licentie is False:
        p_.append(_probleem('lic', 'err', '', 'Geen Universal Print-licentie', 'Zonder licentie (Business Premium, E3 of E5) werkt Universal Print niet.',
                            stappen=['Controleer de licenties van de gebruikers die via Universal Print printen.']))
    for p in printers:
        n = p['name']
        if p.get('up'):
            u = p['up']
            for d in u.get('details') or []:
                nl, niv = DETAILS.get(d, (d, 'warn'))
                if niv == 'ok' or not nl:
                    continue
                stap = {'Papier op': 'Papier bijvullen in de juiste lade.', 'Papier vast': 'Papier verwijderen volgens de aanwijzingen op het display van de printer.',
                        'Toner op': 'Toner vervangen (bestel er een via Voorraad als hij er niet is).', 'Toner bijna op': 'Nieuwe toner klaarleggen of bestellen.'}.get(nl)
                p_.append(_probleem(f'up-{u["id"]}-{d}', niv, n, f'{n}: {nl}', 'Gemeld door de printer aan Universal Print.', stappen=[stap] if stap else ['Kijk op het display van de printer.']))
            if u.get('state') == 'stopped' and not u.get('details'):
                p_.append(_probleem(f'up-{u["id"]}-stop', 'err', n, f'{n}: gestopt', u.get('description') or 'De printer meldt dat hij gestopt is.',
                                    stappen=['Printer uit- en aanzetten.', 'Bij een printer via de connector: controleer de printserver hieronder.']))
            if u.get('stuck'):
                p_.append(_probleem(f'up-{u["id"]}-jobs', 'warn', n, f"{n}: {u['stuck']} afdruktaak/-taken hangen", 'Deze taken wachten langer dan 15 minuten; nieuwe afdrukken komen erachter.',
                                    fix={'action': 'up-jobs', 'printerId': u['id'], 'label': 'Vastgelopen taken annuleren'}))
            if u.get('connectorOffline'):
                p_.append(_probleem(f'up-{u["id"]}-con', 'err', n, f"{n}: connector offline", f"De Universal Print-connector op {u['connectorOffline']} is langer dan een uur niet verbonden; afdrukken komen niet aan.",
                                    fix={'action': 'server', 'actie': 'connector', 'label': 'Connector herstarten'} if server else None,
                                    stappen=[] if server else ['Herstart de dienst Print Connector op de printserver.']))
            if not u.get('shares'):
                p_.append(_probleem(f'up-{u["id"]}-share', 'warn', n, f'{n}: niet gedeeld', 'Niemand kan erop printen zolang de printer niet gedeeld is.',
                                    fix={'action': 'open-share', 'label': 'Delen regelen'}))
            elif u.get('noAccess'):
                p_.append(_probleem(f'up-{u["id"]}-access', 'warn', n, f'{n}: niemand heeft toegang', 'De printer is gedeeld, maar er staan geen gebruikers of groepen bij.',
                                    fix={'action': 'open-share', 'label': 'Toegang regelen'}))
        if p.get('srv'):
            s = p['srv']
            st, niv = SRV_STATUS.get(s.get('status') or 'Normal', (s.get('status') or '', 'warn'))
            if s.get('ip') and s.get('ping') is False and s.get('tcp') is False:
                p_.append(_probleem(f'srv-{n}-net', 'err', n, f'{n}: niet bereikbaar op {s["ip"]}', 'De printserver krijgt geen antwoord van de printer (ping en printpoort).',
                                    stappen=['Staat de printer aan en zit de netwerkkabel erin?', 'Kijk op het display van de printer of het IP-adres nog ' + s['ip'] + ' is (DHCP kan het hebben veranderd).',
                                             'Is het IP veranderd: zet een vaste reservering in de router/DHCP of pas de poort aan op de printserver.']))
            elif s.get('ip') and s.get('tcp') is False:
                p_.append(_probleem(f'srv-{n}-port', 'warn', n, f'{n}: printpoort dicht', f"De printer antwoordt op {s['ip']}, maar niet op poort 9100/515/631.", stappen=['Herstart de printer.']))
            onbereikbaar = bool(s.get('ip') and s.get('ping') is False and s.get('tcp') is False)
            if niv != 'ok' and not (onbereikbaar and s.get('status') in ('Offline', 'Error', 'NotAvailable')):
                p_.append(_probleem(f'srv-{n}-st', niv, n, f'{n}: {st}', 'Status op de printserver.',
                                    fix={'action': 'server', 'actie': 'hervatten', 'printer': n, 'label': 'Printer hervatten'} if s.get('status') == 'Paused' else None,
                                    stappen=[] if s.get('status') == 'Paused' else ['Kijk op het display van de printer.']))
            if s.get('jobsProblem'):
                p_.append(_probleem(f'srv-{n}-jobs', 'warn', n, f"{n}: {s['jobsProblem']} afdruktaak/-taken vastgelopen", 'Op de printserver staan taken met een fout of die langer dan 10 minuten wachten.',
                                    fix={'action': 'server', 'actie': 'taken', 'printer': n, 'label': 'Vastgelopen taken weghalen'}))
    sv = srv.get('server') or {}
    if sv:
        host = sv.get('host') or (server or {}).get('name') or 'de printserver'
        if sv.get('spooler') and sv['spooler'] != 'Running':
            p_.append(_probleem('srv-spooler', 'err', '', f'Printspooler op {host} draait niet ({sv["spooler"]})', 'Zonder spooler print niemand via de printserver.',
                                fix={'action': 'server', 'actie': 'spooler', 'label': 'Spooler herstarten'}))
        elif sv.get('spoolOld'):
            p_.append(_probleem('srv-spool', 'warn', '', f"{sv['spoolOld']} vastgelopen bestand(en) in de spoolmap op {host}", 'Oude spoolbestanden laten de spooler vaak hangen.',
                                fix={'action': 'server', 'actie': 'spooler', 'label': 'Spooler herstarten en opschonen'}))
        if sv.get('connectorName') and sv.get('connector') != 'Running':
            p_.append(_probleem('srv-con', 'err', '', f"Universal Print-connector op {host} staat stil ({sv.get('connector')})", 'Printers via de connector krijgen dan geen afdrukken meer.',
                                fix={'action': 'server', 'actie': 'connector', 'label': 'Connector herstarten'}))
        if isinstance(sv.get('diskFreeGb'), (int, float)) and sv['diskFreeGb'] < 2:
            p_.append(_probleem('srv-disk', 'warn', '', f"Weinig schijfruimte op {host} ({sv['diskFreeGb']} GB)", 'Grote afdrukken lopen vast als de schijf vol is.', stappen=['Ruim de schijf op (bijv. tijdelijke bestanden, oude updates).']))
        fouten = [e for e in srv.get('events') or [] if str(e.get('level') or '').lower() in ('error', 'fout', 'critical', 'kritiek')]
        if fouten:
            p_.append(_probleem('srv-events', 'info', '', f'{len(fouten)} fout(en) in het printlogboek (24 uur)', fouten[0].get('message') or '', stappen=[f"{e.get('time')}: {e.get('message')}" for e in fouten[:5]]))
    volg = {'err': 0, 'warn': 1, 'info': 2}
    return sorted(p_, key=lambda x: volg.get(x['level'], 3))


# ================================================================ status
@api('prt.status')
def prt_status(c: Ctx, b: dict) -> dict:
    up_fout = ''
    try:
        ov = API['print.overzicht'](c, {'fresh': bool(b.get('fresh'))}) or {}
    except Exception as e:  # noqa: BLE001  (geen Universal Print bij deze klant: de rest werkt gewoon)
        up_fout, ov = str(e), {'printers': [], 'connectors': [], 'license': None}
    ups = ov.get('printers') or []
    conns = ov.get('connectors') or []
    r = parallel({
        'con': lambda: _connector_info(c),
        'jobs': lambda: {p['id']: _jobs(c, p['id']) for p in ups},
        'toegang': lambda: {s['id']: _toegang(c, s['id']) for p in ups for s in p.get('shares') or [] if not s.get('allowAll')},
        'uitrol': lambda: _uitrol_lezen(c),
        'groepen': lambda: _groepen_lezen(c),
    })
    per_con, gezond = r['con'] if not isinstance(r['con'], Exception) else ({}, {})
    jobs = r['jobs'] if not isinstance(r['jobs'], Exception) else {}
    toegang = r['toegang'] if not isinstance(r['toegang'], Exception) else {}
    pol, scr = r['uitrol'] if not isinstance(r['uitrol'], Exception) else ([], [])
    groepen = r['groepen'] if not isinstance(r['groepen'], Exception) else []
    try:   # v2.161.2: Entra-groepen die bij een printergroep van de app horen
        from .h_printgroepen import _groepen as _app_groepen
        bij = {str(x.get('entraId')): x.get('name') for x in _app_groepen(_tid(c)).values() if x.get('entraId')}
        for g in groepen:
            g['pg'] = bij.get(g['id']) or ''
    except Exception as e:  # noqa: BLE001
        log.info('Printergroepen bij Entra-groepen: %s', e)
    gnaam = {g['id']: g for g in groepen}
    con_naam = {x['id']: x.get('host') or x.get('name') for x in conns}
    server = None
    try:
        server = _server(c, conns)
    except Exception as e:  # noqa: BLE001
        log.info('Printserver bepalen: %s', e)
    srv = _stand_server(c, server) if server else {}
    srvp = {_kort(x.get('name')): x for x in srv.get('printers') or []}
    srvs = {_kort(x.get('share')): x for x in srv.get('printers') or [] if x.get('share')}
    printers, gebruikt = [], set()
    for p in ups:
        js = jobs.get(p['id']) or []
        wacht = [j for j in js if j.get('state') in ('pending', 'processing', 'paused', 'stopped')]
        stuck = [j for j in wacht if (_min_geleden(j.get('created')) or 0) > 15]
        fout24 = [j for j in js if j.get('state') in ('aborted', 'stopped') and (_min_geleden(j.get('created')) or 9e9) < 1440]
        cids = per_con.get(p['id']) or []
        offline = next((con_naam.get(i) or i for i in cids if gezond.get(i) and (_min_geleden(gezond[i]) or 0) > 60), '')
        noacc = bool(p.get('shares')) and all(not s.get('allowAll') and not ((toegang.get(s['id']) or {}).get('users') or (toegang.get(s['id']) or {}).get('groups'))
                                               for s in p['shares']) and bool(toegang)
        s = srvp.get(_kort(p['name'])) or next((srvs.get(_kort(sh['name'])) for sh in p.get('shares') or [] if srvs.get(_kort(sh['name']))), None)
        if s:
            gebruikt.add(_kort(s['name']))
        up = {**p, 'via': 'connector' if cids else 'direct', 'connector': ', '.join(con_naam.get(i) or i for i in cids), 'connectorSeen': max((gezond.get(i) or '' for i in cids), default=''),
              'waiting': len(wacht), 'stuck': len(stuck), 'failed24': len(fout24), 'lastJob': max((j.get('created') or '' for j in js), default=''),
              'connectorOffline': offline, 'noAccess': noacc,
              'access': [{'share': sh['name'], 'all': sh.get('allowAll'), 'users': [u.get('name') for u in (toegang.get(sh['id']) or {}).get('users') or []],
                          'groups': [g.get('name') for g in (toegang.get(sh['id']) or {}).get('groups') or []]} for sh in p.get('shares') or []]}
        printers.append({'key': 'up:' + p['id'], 'name': p['name'], 'kind': 'up-connector' if cids else 'up-direct', 'up': up, 'srv': s})
    for x in srv.get('printers') or []:
        if _kort(x['name']) not in gebruikt:
            printers.append({'key': 'srv:' + x['name'], 'name': x['name'], 'kind': 'server', 'up': None, 'srv': x})
    # uitrol per printer
    for p in printers:
        pb = next((x for x in pol if x['name'] == VOOR + p['name']), None)
        sd = next((x for x in scr if x['name'] == f'{VOOR}{p["name"]} (apparaten)'), None)
        su = next((x for x in scr if x['name'] == f'{VOOR}{p["name"]} (gebruikers)'), None)
        rol = []
        for x, soort in ((pb, 'users'), (su, 'users'), (sd, 'devices')):
            for g in (x or {}).get('groups') or []:
                rol.append({'id': g, 'name': (gnaam.get(g) or {}).get('name') or g, 'kind': soort})
        p['rollout'] = rol
        p['path'] = f"\\\\{(server or {}).get('name') or (srv.get('server') or {}).get('host') or 'printserver'}\\{p['srv']['share']}" if p.get('srv') and p['srv'].get('share') else ''
        p['state'], p['stateText'] = _staat(p)
    printers.sort(key=lambda p: ({'err': 0, 'warn': 1, 'ok': 2}.get(p['state'], 3), p['name'].lower()))
    probl = problemen(printers, srv, server, ov.get('license'))
    lokaal, site = [], None
    from .h_printgroepen import intune_stand, naam_per_printer
    intune = intune_stand(c, _tid(c))
    try:   # v2.148: uitgelezen en zelf toegevoegde printers per groep uitrollen; v2.161.1: via Intune of Datto RMM, ook zonder uitlezing
        site = _site(c)
        bron = _inventaris(_tid(c), site)['printers'] if site else klant_overlay([], _kp(_tid(c)))
        regels = lokale_uitrol(_tid(c))
        for x in bron:
            if x['installable'] and x['kind'] not in ('share', 'up') and x.get('status') != 'vervangen':   # printserver-printers staan al in de lijst
                sc = next((y for y in scr if y['name'] == naam_per_printer(x['name'])), None)
                rol = [{**g, 'via': 'datto'} for g in (regels.get(x['key']) or {}).get('groups') or []]
                rol += [{'id': g, 'name': (gnaam.get(g) or {}).get('name') or g, 'kind': (gnaam.get(g) or {}).get('kind') or 'devices', 'via': 'intune'} for g in (sc or {}).get('groups') or []]
                lokaal.append({'key': x['key'], 'name': x['name'], 'kind': 'lokaal', 'sub': x['kind'], 'ip': x['ip'] or x['path'], 'status': x['status'], 'count': x['count'],
                               'manual': bool(x.get('manual')), 'method': x.get('method') or 'auto', 'rollout': rol})
    except Exception as e:  # noqa: BLE001
        log.warning('Eigen printers voor de uitrol: %s', e)
    return {'upError': up_fout, 'printers': printers, 'local': lokaal, 'problems': probl, 'server': server, 'serverState': srv, 'groups': groepen, 'license': ov.get('license'),
            'intune': intune, 'site': bool(site),
            'connectors': [{**x, 'seen': gezond.get(x['id']) or ''} for x in conns], 'rolloutError': str(r['uitrol']) if isinstance(r['uitrol'], Exception) else ''}


def _staat(p: dict) -> tuple[str, str]:
    teksten, slechtst = [], 'ok'
    rang = {'ok': 0, 'warn': 1, 'err': 2}

    def zet(niv, t):
        nonlocal slechtst
        if t:
            teksten.append(t)
        if rang[niv] > rang[slechtst]:
            slechtst = niv
    u, s = p.get('up'), p.get('srv')
    if u:
        for d in u.get('details') or []:
            nl, niv = DETAILS.get(d, (d, 'warn'))
            if nl:
                zet(niv, nl)
        if u.get('state') == 'stopped' and not u.get('details'):
            zet('err', 'Gestopt')
        if u.get('connectorOffline'):
            zet('err', 'Connector offline')
        if u.get('stuck'):
            zet('warn', f"{u['stuck']} taak/taken hangen")
    if s:
        nl, niv = SRV_STATUS.get(s.get('status') or 'Normal', (s.get('status') or '', 'warn'))
        if niv != 'ok':
            zet(niv, nl)
        if s.get('ip') and s.get('ping') is False and s.get('tcp') is False:
            zet('err', 'Niet bereikbaar')
        elif s.get('ip') and s.get('tcp') is False:
            zet('warn', 'Printpoort dicht')
        if s.get('jobsProblem'):
            zet('warn', f"{s['jobsProblem']} taak/taken vast")
    if not teksten:
        teksten.append({'processing': 'Bezig met afdrukken'}.get((u or {}).get('state'), 'Klaar'))
    return slechtst, ', '.join(dict.fromkeys(teksten))


# ================================================================ printserver: kiezen, controle, oplossen
@api('prt.servers')
def prt_servers(c: Ctx, b: dict) -> dict:
    """Servers in Datto om als printserver te kiezen (servers eerst, naam met 'print' bovenaan)."""
    from . import h_rmm as R
    ds = _datto_apparaten()
    naam = str(getattr(c.t, 'naam', '') or '')
    eigen = [d for d in ds if naam and R.zelfde_naam(naam, d.get('site') or '')]
    lijst = eigen or ds
    lijst = sorted(lijst, key=lambda d: (not re.search(r'print', d['name'], re.I), not re.search(r'server', f"{d.get('type')}{d.get('os')}", re.I), d['name'].lower()))
    return {'devices': [{'uid': d['uid'], 'name': d['name'], 'site': d.get('site') or '', 'online': d.get('online'), 'os': d.get('os') or ''} for d in lijst[:300]], 'filtered': bool(eigen)}


@api('prt.server.kies')
def prt_server_kies(c: Ctx, b: dict) -> dict:
    _gedeeld_zet('printservers', _tid(c), {'uid': str(b['uid']), 'name': str(b.get('name') or '')} if b.get('uid') else None)
    c.L(f"Printserver voor deze klant: {b.get('name') or 'automatisch'}.")
    return {}


def _connectors(c: Ctx) -> list[dict]:
    """Universal Print-connectors als dat lukt; zonder Universal Print (of zonder klantaccount) gewoon geen: de printserver werkt via Datto."""
    try:
        return (API['print.overzicht'](c, {}) or {}).get('connectors') or []
    except Exception as e:  # noqa: BLE001
        log.info('Printserver zonder Universal Print-gegevens: %s', str(e)[:160])
        return []


@api('prt.server.controle')
def prt_server_controle(c: Ctx, b: dict) -> dict:
    srv = _server(c, _connectors(c))
    if not srv:
        raise ApiFout('Kies eerst de printserver (de computer in Datto RMM waar de printers op staan).')
    with _lock:
        if (_JOBS.get(_tid(c)) or {}).get('controle'):
            return {'running': True}
    j = _datto_job(srv['uid'], f"Printserver controle (alleen lezen) - {srv.get('name')}", r'^printserver\s*controle', 'Printserver controle', {})
    with _lock:
        _JOBS.setdefault(_tid(c), {})['controle'] = {'uid': j['uid'], 'device': srv['uid'], 'start': time.time()}
    c.L(f"Printserver {srv.get('name')} wordt gecontroleerd (Datto).")
    return {'running': True}


@api('prt.oplossen')
def prt_oplossen(c: Ctx, b: dict) -> dict:
    """{action: up-jobs | server, printerId?, actie?, printer?}"""
    a = b.get('action')
    if a == 'up-jobs':
        pid = str(b.get('printerId') or '')
        n = 0
        for j in _jobs(c, pid):
            if j.get('state') in ('pending', 'processing', 'paused', 'stopped') and (_min_geleden(j.get('created')) or 0) > 15:
                API['print.job.cancel'](c, {'printerId': pid, 'jobId': j['id']})
                n += 1
        c.L(f'Universal Print: {n} vastgelopen afdruktaak/-taken geannuleerd.')
        return {'done': True, 'text': f'{n} afdruktaak/-taken geannuleerd.'}
    if a == 'server':
        actie = str(b.get('actie') or '')
        if actie not in ('spooler', 'taken', 'alletaken', 'connector', 'hervatten'):
            raise ApiFout('Onbekende actie.')
        if actie in ('alletaken', 'hervatten') and not b.get('printer'):
            raise ApiFout('Kies de printer.')
        srv = _server(c, _connectors(c))
        if not srv:
            raise ApiFout('Kies eerst de printserver.')
        uitleg = {'spooler': 'spooler herstarten', 'taken': 'vastgelopen taken weghalen', 'alletaken': 'alle taken weghalen', 'connector': 'connector herstarten', 'hervatten': 'printer hervatten'}[actie]
        j = _datto_job(srv['uid'], f"Printserver herstellen: {uitleg}{' - ' + str(b.get('printer')) if b.get('printer') else ''}", r'^printserver\s*herstel', 'Printserver herstellen',
                       {'Actie': actie, **({'Printer': str(b['printer'])} if b.get('printer') else {})})   # nooit een lege variabele naar Datto
        c.L(f"Printserver {srv.get('name')}: {uitleg}{' (' + str(b.get('printer')) + ')' if b.get('printer') else ''} gestart via Datto.")
        return {'job': j['uid'], 'device': srv['uid']}
    raise ApiFout('Onbekende actie.')


@api('prt.job')
def prt_job(c: Ctx, b: dict) -> dict:
    r = _datto_resultaat(str(b['job']), str(b['device']))
    regels = [x.strip() for x in (r.get('output') or '').splitlines() if x.strip().startswith(('OK', 'FOUT', 'LET OP'))]
    klaar = _job_klaar(r)
    onbekend = klaar and r.get('ok') is None and not regels
    if onbekend:
        from .h_omgevingen import ONBEKEND
        return {'done': True, 'ok': False, 'unknown': True, 'text': ONBEKEND}
    goed = r.get('ok') is not False if regels else bool(r.get('ok'))
    return {'done': klaar, 'ok': goed and not any(x.startswith('FOUT') for x in regels), 'text': '; '.join(regels) or (r.get('output') or '')[-300:]}


# ================================================================ groepen en uitrol
@api('prt.kandidaten')
def prt_kandidaten(c: Ctx, b: dict) -> dict:
    return {'items': sorted(_kandidaten(c, 'devices' if b.get('kind') == 'devices' else 'users'), key=lambda x: x['name'].lower())}


@api('prt.groep.leden')
def prt_groep_leden(c: Ctx, b: dict) -> dict:
    gid = str(b.get('id') or '')
    if not GUID.match(gid):
        raise ApiFout('Onbekende groep; vernieuw het overzicht.')
    erbij = [str(x) for x in b.get('add') or []]
    eraf = [str(x) for x in b.get('remove') or []]
    if erbij or eraf:
        ok = _bestaande_ids(c, erbij + [gid])
        if gid not in ok:
            raise ApiFout('Deze groep bestaat niet meer in Entra ID; vernieuw het overzicht.')
        weg = [x for x in erbij if x not in ok]
        if weg:
            raise ApiFout(f'{len(weg)} gekozen lid/leden bestaan niet (meer) in Entra ID. Vernieuw de lijst en kies opnieuw; er is niets gewijzigd.')
        for oid in erbij:
            _lid_zeker(c, gid, oid, False)
        for oid in eraf:
            try:
                _lid(c, gid, oid, False)
            except ApiFout as e:
                if not bestaat_niet(e):   # was al geen lid (meer): niets aan de hand
                    raise
        c.L(f"Printergroep {b.get('name') or gid}: {len(erbij)} erbij, {len(eraf)} eraf.")
    return {'members': _groep_leden(c, gid)}


@api('prt.groep.nieuw')
def prt_groep_nieuw(c: Ctx, b: dict) -> dict:
    """Entra-groep 'Printers - ...' (voor de uitrol per printer via Intune). Sinds v2.161 maakt het scherm groepen in de app zelf
    (prt.pg.*); deze blijft voor bestaande koppelingen, nu met controle vooraf, opnieuw proberen en opruimen bij een fout."""
    naam = str(b.get('name') or '').strip()
    if not naam:
        raise ApiFout('Geef de groep een naam (bijv. Receptie of Magazijn).')
    if not naam.startswith(GROEP):
        naam = GROEP + naam
    soort = 'devices' if b.get('kind') == 'devices' else 'users'
    if _groep_op_naam(c, naam[:120]):
        raise ApiFout(f"Er bestaat al een Entra-groep '{naam[:120]}'. Kies een andere naam of bewerk de bestaande groep.")
    leden = [str(x) for x in dict.fromkeys(b.get('members') or [])]
    if leden:
        ok = _bestaande_ids(c, leden)
        weg = [x for x in leden if x not in ok]
        if weg:
            raise ApiFout(f'{len(weg)} gekozen lid/leden bestaan niet (meer) in Entra ID. Vernieuw de lijst en kies opnieuw; er is niets aangemaakt.')
    g = _groep_maken(c, naam[:120], soort)
    try:
        for oid in leden:
            _lid_zeker(c, g['id'], oid, True)
    except Exception as e:  # noqa: BLE001
        try:
            _groep_weg(c, g['id'])   # niets half laten staan
        except Exception as e2:  # noqa: BLE001
            log.info('Lege printergroep %s opruimen: %s', g['id'], e2)
        raise ApiFout(f'De groep is niet aangemaakt: leden toevoegen lukte niet ({str(e)[:160]}). Er is niets blijven staan; probeer het over een minuut opnieuw.') from e
    c.L(f"Printergroep '{naam}' ({'apparaten' if soort == 'devices' else 'gebruikers'}) aangemaakt met {len(leden)} lid/leden.")
    return {'group': {**g, 'count': len(leden)}}


def script_apparaat(pad: str) -> str:
    return ("$ErrorActionPreference = 'Continue'\n"
            "# Justdata beheer: printer van de printserver voor iedereen op deze computer\n"
            f"$pad = '{pad}'\n"
            "Start-Process -FilePath rundll32.exe -ArgumentList \"printui.dll,PrintUIEntry /ga /n`\"$pad`\" /q\" -Wait -NoNewWindow\n"
            "Restart-Service -Name Spooler -Force\n")


def script_gebruiker(pad: str) -> str:
    return ("$ErrorActionPreference = 'Continue'\n"
            "# Justdata beheer: printer van de printserver voor deze gebruiker\n"
            f"$pad = '{pad}'\n"
            "if (-not (Get-Printer -Name $pad -ErrorAction SilentlyContinue)) { Add-Printer -ConnectionName $pad }\n")


@api('prt.uitrol.zet')
def prt_uitrol_zet(c: Ctx, b: dict) -> dict:
    """{printerKey, groups: [{id, kind}]}: de printer gaat naar precies deze groepen (lege lijst = nergens meer naartoe)."""
    st = prt_status(c, {})
    p = next((x for x in st['printers'] if x['key'] == b.get('printerKey')), None)
    if not p:
        raise ApiFout('Printer niet gevonden; vernieuw het overzicht.')
    groepen = [g for g in b.get('groups') or [] if g.get('id')]
    gebr = [g['id'] for g in groepen if g.get('kind') != 'devices']
    app = [g['id'] for g in groepen if g.get('kind') == 'devices']
    pol, scr = _uitrol_lezen(c)
    gedaan = []
    if p.get('up'):
        u = p['up']
        sh = (u.get('shares') or [None])[0]
        if not sh:
            raise ApiFout(f"{p['name']} is nog niet gedeeld in Universal Print; deel hem eerst (Universal Print > Delen).")
        if app and not p.get('path'):
            raise ApiFout('Universal Print-printers kan Intune alleen per gebruiker uitrollen (zo werkt het bij Microsoft). Kies een gebruikersgroep, '
                          'of rol hem via de printserver uit als hij daar ook op staat.')
        bestaand = next((x['id'] for x in pol if x['name'] == VOOR + p['name']), None)
        if gebr or bestaand:
            _beleid_zet(c, VOOR + p['name'], {'clouddeviceid': u['id'], 'printersharedid': sh['id'], 'printersharedname': sh['name']}, gebr, bestaand)
            if gebr and not sh.get('allowAll'):
                bekend = {g.get('id') for g in (_toegang(c, sh['id']).get('groups') or [])}
                nieuw = [g for g in gebr if g not in bekend]
                if nieuw:
                    API['print.share.access.add'](c, {'id': sh['id'], 'name': sh['name'], 'groups': nieuw})
            gedaan.append(f"Universal Print-beleid voor {len(gebr)} gebruikersgroep(en)")
    if p.get('path') and (app or (not p.get('up') and gebr) or any(x['name'].startswith(f"{VOOR}{p['name']} (") for x in scr)):
        sd = next((x['id'] for x in scr if x['name'] == f"{VOOR}{p['name']} (apparaten)"), None)
        if app or sd:
            _script_zet(c, f"{VOOR}{p['name']} (apparaten)", script_apparaat(p['path']), 'system', app, sd)
            gedaan.append(f'printserver-script voor {len(app)} apparaatgroep(en)')
        if not p.get('up'):
            su = next((x['id'] for x in scr if x['name'] == f"{VOOR}{p['name']} (gebruikers)"), None)
            if gebr or su:
                _script_zet(c, f"{VOOR}{p['name']} (gebruikers)", script_gebruiker(p['path']), 'user', gebr, su)
                gedaan.append(f'printserver-script voor {len(gebr)} gebruikersgroep(en)')
    if not gedaan:
        raise ApiFout('Er is niets uit te rollen: kies minstens één groep.')
    c.L(f"Printer {p['name']} uitgerold: {', '.join(gedaan)}. Intune zet hem bij de volgende synchronisatie op de computers.")
    return {'text': '; '.join(gedaan)}


@api('prt.computer')
def prt_computer(c: Ctx, b: dict) -> dict:
    """{printerKey, device}: printer nu op één computer zetten."""
    st = prt_status(c, {})
    p = next((x for x in st['printers'] if x['key'] == b.get('printerKey')), None)
    naam = str(b.get('device') or '').strip()
    if not p or not naam:
        raise ApiFout('Kies een printer en een computer.')
    if p.get('path'):
        d = next((d for d in _datto_apparaten() if _kort(d['name']) == _kort(naam)), None)
        if not d:
            raise ApiFout(f'{naam} staat niet in Datto RMM; zet de printer via een apparaatgroep (Intune).')
        j = _datto_job(d['uid'], f"Printer toevoegen: {p['name']} op {d['name']}", r'^printer\s*toevoegen', 'Printer toevoegen', {'Pad': p['path'], 'Actie': 'toevoegen'})
        c.L(f"Printer {p['name']} wordt op {d['name']} gezet (Datto).")
        return {'job': j['uid'], 'device': d['uid'], 'text': f"{p['name']} wordt op {d['name']} gezet; zichtbaar na opnieuw aanmelden."}
    m = _intune_apparaat(c, naam)
    if not m:
        raise ApiFout(f'{naam} staat niet in Intune.')
    if not m.get('userId'):
        raise ApiFout(f'{naam} heeft geen hoofdgebruiker in Intune; Universal Print-printers gaan per gebruiker. Zet de gebruiker in een printergroep.')
    gnaam = f"{GROEP}{p['name']}"
    bestaand = next((x for x in st['groups'] if x['name'] == gnaam), None)
    g = bestaand or _groep_maken(c, gnaam, 'users')
    _lid_zeker(c, g['id'], m['userId'], not bestaand)   # v2.170: een net gemaakte groep kent Entra de eerste seconden nog niet
    huidig = [{'id': x['id'], 'kind': x['kind']} for x in p.get('rollout') or []]
    if g['id'] not in {x['id'] for x in huidig}:
        prt_uitrol_zet(c, {'printerKey': p['key'], 'groups': huidig + [{'id': g['id'], 'kind': 'users'}]})
    _sync(c, m['id'])
    c.L(f"Printer {p['name']}: {m.get('userDisplayName') or m.get('userPrincipalName')} (hoofdgebruiker van {naam}) in groep '{gnaam}', computer gesynchroniseerd.")
    return {'text': f"{m.get('userDisplayName') or 'De gebruiker'} krijgt {p['name']} via Intune (meestal binnen een kwartier, na opnieuw aanmelden)."}


# ================================================================ printers bij de computers (Datto, ook zonder Universal Print)
INV_KIJK = 20
INV_TTL = 900   # een uitleesjob telt na 15 min als mislukt


def _site(c: Ctx) -> dict | None:
    """Datto-site van deze klant: gekozen (gedeeld 'printer-sites'), anders op naam van de klant."""
    gekozen = _gedeeld('printer-sites').get(_tid(c))
    if gekozen:
        return gekozen
    from . import h_rmm as R
    # v2.146.4: eerst via Autotask: het Autotask-bedrijf van deze tenant = het bedrijf dat in Datto aan de site hangt
    try:
        s = _site_via_autotask(c, R)
        if s:
            return s
    except Exception as e:  # noqa: BLE001
        log.info('Datto-site via Autotask niet gelukt: %s', str(e)[:150])
    namen = [n for n in {str(getattr(c.t, 'naam', '') or ''), str(getattr(c.t, 'name', '') or '')} if n]
    try:
        from .h_koppel import klant
        k = klant(c.staat, tid=_tid(c))
        if k.get('company'):
            namen.append(k['company'])
    except Exception:  # noqa: BLE001
        pass
    for naam in namen:
        sites = {}
        for d in _datto_apparaten():
            if d.get('siteUid') and R.zelfde_naam(naam, d.get('site') or ''):
                sites[d['siteUid']] = d.get('site') or ''
        if len(sites) == 1:
            uid, n = next(iter(sites.items()))
            return {'uid': uid, 'name': n, 'auto': True}
    return None


def _site_via_autotask(c: Ctx, R) -> dict | None:
    from .h_koppel import klant
    cid = klant(c.staat, tid=_tid(c)).get('companyId')
    eigen = _tid(c) == str(getattr(c.staat.auth, 'home_tenant', '') or '')
    met_apparaten = {d.get('siteUid') for d in _datto_apparaten() if d.get('siteUid')}
    treffers = []
    for uid, st in (R._sites() or {}).items():
        sc = st.get('autotaskCompanyId', st.get('psaCompanyId'))
        if sc in (None, ''):
            continue
        if (cid is not None and int(sc) == int(cid)) or (eigen and int(sc) == 0):   # 0 = intern bedrijf (Justdata zelf)
            treffers.append((uid, st.get('name') or ''))
    if len(treffers) > 1:   # meerdere sites bij hetzelfde bedrijf: alleen die met apparaten
        treffers = [t for t in treffers if t[0] in met_apparaten]
    if len(treffers) == 1:
        return {'uid': treffers[0][0], 'name': treffers[0][1], 'auto': True}
    return None


def _site_apparaten(site: dict) -> list[dict]:
    return sorted([d for d in _datto_apparaten() if d.get('siteUid') == site['uid'] and 'windows' in str(d.get('os') or '').lower()
                   and not re.search(r'server', str(d.get('os') or '') + str(d.get('type') or ''), re.I)], key=lambda d: d['name'].lower())


def parse_inventaris(tekst: str) -> dict:
    uit = {'printers': [], 'computer': {}}
    for r in str(tekst or '').splitlines():
        soort, _, rest = r.strip().partition('|')
        if soort not in ('PINV', 'PCMP') or not rest:
            continue
        try:
            d = json.loads(rest)
        except ValueError:
            continue
        if soort == 'PINV':
            uit['printers'].append(d)
        else:
            uit['computer'] = d
    return uit


def printer_sleutel(p: dict, pc: str) -> str:
    if p.get('kind') == 'share' and p.get('path'):
        return 'share:' + str(p['path']).lower()
    if p.get('ip'):
        return 'ip:' + str(p['ip'])
    return f"lokaal:{pc.lower()}:{str(p.get('name') or '').lower()}"


# v2.148: software-printers (PDF, OneNote, Evernote, fax, Snagit ...) zijn geen echte printers en worden nooit uitgerold
VIRTUEEL = re.compile(r'pdf|xps|onenote|evernote|\bfax\b|send to|snagit|nitro|bullzip|novapdf|dopdf|cutepdf|pdfcreator|print to|image writer|paperport|'
                      r'anydesk|teamviewer|easy print|redirected|root print|docuworks|kofax|zoom|webex|camtasia|microsoft shared fax|document writer', re.I)
POORT_VIRTUEEL = re.compile(r'^(portprompt:|nul:?|file:|xpsport|shrfax|ts\d{3}|tsx\d|onenote|evernote|pdf)', re.I)
INBOX = re.compile(r'^(microsoft (ipp class driver|pcl6 class driver|ps class driver|print to pdf|xps document writer.*|enhanced point and print.*|software printer driver|mopria.*)'
                   r'|generic / text only|remote desktop easy print)$', re.I)


def is_virtueel(p: dict) -> bool:
    """Pure functie: software-printer (naam, driver of poort)."""
    if p.get('kind') == 'share':
        return False
    return bool(VIRTUEEL.search(str(p.get('name') or '')) or VIRTUEEL.search(str(p.get('driver') or '')) or POORT_VIRTUEEL.match(str(p.get('port') or '')))


def is_installeerbaar(x: dict) -> bool:
    """Pure functie: printer van een printserver, of een netwerkprinter (IP, WSD of IPP) met adres en driver."""
    if x.get('kind') == 'share':
        return bool(x.get('path'))
    return x.get('kind') in ('ip', 'wsd', 'ipp') and bool(x.get('ip')) and bool(x.get('drivers') or x.get('driver'))


def virtueel_namen(computers: dict) -> list[str]:
    return sorted({str(p.get('name') or '') for i in computers.values() for p in i.get('printers') or [] if is_virtueel(p)})


def samenvoegen(computers: dict, links: dict) -> list[dict]:
    """Pure functie: unieke echte printers over alle computers (zelfde share-pad of zelfde IP = dezelfde printer); software-printers vallen weg."""
    per: dict = {}
    for pc, info in computers.items():
        for p in info.get('printers') or []:
            if is_virtueel(p):
                continue
            k = printer_sleutel(p, pc)
            x = per.setdefault(k, {'key': k, 'kind': p.get('kind'), 'names': {}, 'ip': p.get('ip') or '', 'path': p.get('path') or '', 'drivers': {}, 'computers': [], 'users': set(), 'defaultOn': 0, 'location': '', 'port': ''})
            x['names'][p.get('name') or k] = x['names'].get(p.get('name') or k, 0) + 1
            if p.get('driver'):
                d = x['drivers'].setdefault(p['driver'], {'name': p['driver'], 'versions': set(), 'count': 0, 'manufacturer': p.get('manufacturer') or ''})
                d['count'] += 1
                if p.get('driverVersion'):
                    d['versions'].add(p['driverVersion'])
            if pc not in x['computers']:
                x['computers'].append(pc)
            if p.get('user'):
                x['users'].add(p['user'])
            x['defaultOn'] += 1 if p.get('default') else 0
            x['location'] = x['location'] or p.get('location') or ''
            if p.get('kind') == 'ip' and POORT.match(str(p.get('port') or '')):
                x['port'] = x['port'] or str(p['port'])
            if p.get('kind') in ('ip', 'wsd', 'ipp') and x['kind'] != p.get('kind') and x['kind'] in ('ip', 'wsd', 'ipp'):
                x['kind'] = 'ip' if 'ip' in (x['kind'], p.get('kind')) else x['kind']   # dezelfde printer via TCP/IP en WSD: TCP/IP gaat voor
    uit = []
    for x in per.values():
        naam = max(x['names'].items(), key=lambda i: i[1])[0]
        drivers = sorted(({**d, 'versions': sorted(d['versions']), 'url': links.get(d['name'], '')} for d in x['drivers'].values()), key=lambda d: -d['count'])
        uit.append({**x, 'name': naam, 'names': list(x['names']), 'drivers': drivers, 'driver': drivers[0]['name'] if drivers else '', 'users': sorted(x['users']),
                    'count': len(x['computers'])})
        uit[-1]['installable'] = is_installeerbaar(uit[-1])
        uit[-1]['wsdNoIp'] = uit[-1]['kind'] == 'wsd' and not uit[-1]['ip']
    return sorted(uit, key=lambda x: (not x['installable'], -x['count'], x['name'].lower()))


def _inv_verwerken(tid: str) -> dict:
    """Lopende uitleesjobs nalopen; klaar = in de gedeelde inventaris. tid = tenant-ID, of 'site:<uid>' voor een klant zonder Microsoft 365."""
    st = _gedeeld('printer-inventaris').get(tid) or {'computers': {}}
    jobs = dict((_JOBS.get(tid) or {}).get('inv') or {})
    if not jobs:
        return {**st, 'running': 0, 'total': 0}
    if len(jobs) > INV_KIJK:   # Datto staat 600 opvragingen per minuut toe: om de beurt kijken
        for uid in sorted(jobs, key=lambda u: jobs[u].get('kijk', 0))[INV_KIJK:]:
            jobs.pop(uid)
    for j in jobs.values():
        j['kijk'] = time.time()
    res = parallel({uid: (lambda j=j, uid=uid: _datto_resultaat(j['job'], uid)) for uid, j in jobs.items()})
    klaar, fouten = {}, dict(st.get('errors') or {})
    for uid, j in jobs.items():
        r = res.get(uid)
        if isinstance(r, Exception):
            continue
        if _job_klaar(r):
            d = parse_inventaris(r.get('output') or '')
            if 'KLAAR' in (r.get('output') or '') or d['printers'] or d['computer']:
                klaar[j['name']] = {'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'uid': uid, 'printers': d['printers'], **{k: d['computer'].get(k) for k in ('user', 'os', 'build')}}
                fouten.pop(j['name'], None)
            else:
                fouten[j['name']] = (r.get('output') or 'geen uitvoer')[-200:]
        elif time.time() - j['start'] > INV_TTL:
            fouten[j['name']] = 'geen antwoord binnen 15 minuten (computer uit of offline?)'
        else:
            continue
        with _lock:
            ((_JOBS.get(tid) or {}).get('inv') or {}).pop(uid, None)
    if klaar or fouten != (st.get('errors') or {}):
        st = {**st, 'computers': {**(st.get('computers') or {}), **klaar}, 'errors': fouten, 'at': datetime.now().strftime('%d-%m-%Y %H:%M')}
        try:
            _gedeeld_zet('printer-inventaris', tid, st)
        except Exception as e:  # noqa: BLE001
            log.info('Printerinventaris bewaren: %s', e)
        if klaar:
            from .clients import achtergrond_fn
            threading.Thread(target=achtergrond_fn(lambda: _drivers_bewaren(tid)), daemon=True).start()
    over = len((_JOBS.get(tid) or {}).get('inv') or {})
    return {**st, 'running': over, 'total': (_JOBS.get(tid) or {}).get('invTotal', 0) if over else 0}


@api('prt.inventaris')
def prt_inventaris(c: Ctx, b: dict) -> dict:
    site = None
    try:
        site = _site(c)
    except Exception as e:  # noqa: BLE001
        log.info('Datto-site voor printers: %s', e)
    if not site:
        return {'site': None, 'printers': [], 'computers': [], 'devices': []}
    r = _inventaris(_tid(c), site)
    try:   # v2.161: met of zonder Intune (badge per printer, keuze 'Uitrollen via')
        from .h_printgroepen import intune_stand, kies_methode
        st = intune_stand(c, _tid(c))
        r['intune'] = st
        for p in r['printers']:
            p['via'] = kies_methode(p.get('method') or 'auto', p.get('conn') or 'tcp', st['ok'], True)[0]
    except Exception as e:  # noqa: BLE001
        log.info('Intune-stand voor printers: %s', str(e)[:160])
    return r


def _inventaris(tid: str, site: dict) -> dict:
    st = _inv_verwerken(tid)
    links = {k: v for k, v in _gedeeld('printer-drivers').items() if v}
    comps = st.get('computers') or {}
    try:
        _drv_verwerken(tid)
    except Exception as e:  # noqa: BLE001
        log.info('Printerdrivers bewaren (stand): %s', e)
    devs = []
    for d in _site_apparaten(site):
        i = comps.get(d['name']) or {}
        devs.append({'uid': d['uid'], 'name': d['name'], 'online': d.get('online'), 'read': i.get('at') or '', 'user': i.get('user') or '',
                     'printers': len(i.get('printers') or []), 'error': (st.get('errors') or {}).get(d['name'], '')})
    return {'site': site, 'at': st.get('at') or '', 'running': st.get('running', 0), 'total': st.get('total', 0),
            'printers': klant_overlay(samenvoegen(comps, links), _kp(tid)), 'devices': devs, 'rules': lokale_uitrol(tid), 'hidden': virtueel_namen(comps), 'stored': _drv_stand(tid),
            'computers': [{'name': n, 'at': i.get('at'), 'user': i.get('user') or '', 'printers': [printer_sleutel(p, n) for p in i.get('printers') or []]} for n, i in sorted(comps.items())]}


@api('prt.inventaris.start')
def prt_inventaris_start(c: Ctx, b: dict) -> dict:
    site = _site(c)
    if not site:
        raise ApiFout('Kies eerst de Datto-site van deze klant.')
    gestart, rest, fouten = _inv_start(_tid(c), site, b.get('devices'))
    c.L(f"Printers uitlezen op {gestart} computer(s) van {site.get('name')} (Datto, alleen lezen)" + (f'; {len(fouten)} niet gestart' if fouten else '') + '.')
    return {'started': gestart, 'rest': rest, 'errors': fouten, 'offline': len(_site_apparaten(site)) - len([d for d in _site_apparaten(site) if d.get('online')])}


INV_MAX = 150   # per keer


def _inv_start(tid: str, site: dict, alleen: list | None = None) -> tuple[int, int, list[str]]:
    """(gestart, nog te doen, fouten). Bij meer dan INV_MAX computers eerst wat het langst niet is uitgelezen; nog een keer klikken doet de rest."""
    devs = [d for d in _site_apparaten(site) if d.get('online') and (not alleen or d['uid'] in alleen)]
    if not devs:
        raise ApiFout('Er staat nu geen enkele computer van deze klant online in Datto RMM.')
    lopend = (_JOBS.get(tid) or {}).get('inv') or {}
    devs = [d for d in devs if d['uid'] not in lopend]
    if len(devs) > INV_MAX:
        gelezen = (_gedeeld('printer-inventaris').get(tid) or {}).get('computers') or {}

        def wanneer(d: dict) -> datetime:
            try:
                return datetime.strptime(str((gelezen.get(d['name']) or {}).get('at') or ''), '%d-%m-%Y %H:%M')
            except ValueError:
                return datetime.min
        devs.sort(key=wanneer)

    def start(d: dict) -> str:
        j = _datto_job(d['uid'], f"Printers inventaris (alleen lezen) - {d['name']}", r'^printers?\s*inventaris', 'Printers inventaris', {})
        with _lock:
            t = _JOBS.setdefault(tid, {})
            t.setdefault('inv', {})[d['uid']] = {'job': j['uid'], 'name': d['name'], 'start': time.time()}
            t['invTotal'] = len(t['inv'])
        return d['uid']
    from .h_omgevingen import reeks
    gestart, fouten = reeks(devs[:INV_MAX], start, lambda d: d['name'])
    if fouten and not gestart:
        raise ApiFout('Uitlezen is niet gestart. ' + '; '.join(fouten[:3]))
    return len(gestart), len(devs[INV_MAX:]), fouten


@api('prt.site.kies')
def prt_site_kies(c: Ctx, b: dict) -> dict:
    _gedeeld_zet('printer-sites', _tid(c), {'uid': str(b['uid']), 'name': str(b.get('name') or '')} if b.get('uid') else None)
    c.L(f"Datto-site voor printers: {b.get('name') or 'automatisch'}.")
    return {}


@api('prt.sites')
def prt_sites(c: Ctx, b: dict) -> dict:
    sites = {}
    for d in _datto_apparaten():
        if d.get('siteUid'):
            s = sites.setdefault(d['siteUid'], {'uid': d['siteUid'], 'name': d.get('site') or '', 'devices': 0})
            s['devices'] += 1
    return {'sites': sorted(sites.values(), key=lambda s: s['name'].lower())}


@api('prt.driverlink')
def prt_driverlink(c: Ctx, b: dict) -> dict:
    url = str(b.get('url') or '').strip()
    if url and not re.match(r'^https://', url, re.I):
        raise ApiFout('Gebruik een https-link naar het driverpakket (zip) van de fabrikant.')
    _gedeeld_zet('printer-drivers', str(b['driver']), url or None)   # sleutel = drivernaam (geldt voor alle klanten)
    c.L(f"Downloadlink voor driver {b['driver']} {'ingesteld' if url else 'weggehaald'}.")
    return {}


@api('prt.installeer')
def prt_installeer(c: Ctx, b: dict) -> dict:
    """{device: uid, printers: [key]}: printers zoals ze bij andere computers van de klant staan op deze computer zetten (Datto)."""
    inv = prt_inventaris(c, {})
    dev = next((d for d in inv['devices'] if d['uid'] == b.get('device')), None)
    if not dev:
        raise ApiFout('Kies een computer van deze klant.')
    keys = [str(k) for k in b.get('printers') or []]
    std = str(b.get('default') or '')
    return _installeer(c, dev, inv, keys, std if std in keys else '')


def installatie_item(p: dict, url: str, standaard: bool = False) -> dict:
    """Pure functie: één printer zoals het script 'Printer installeren' hem verwacht (ook voor het Intune-script)."""
    d = p['drivers'][0] if p.get('drivers') else {}
    item = {'name': p['name'], 'kind': p['kind'], 'ip': p.get('ip') or '', 'path': p.get('path') or '', 'driver': d.get('name') or '', 'driverUrl': url}
    if p['kind'] in ('ip', 'wsd', 'ipp'):
        poort = str(p.get('port') or '')
        item.update(port=poort if POORT.match(poort) else '', protocol=p.get('protocol') if p.get('protocol') in PROTOCOL else 'raw',
                    rawPort=int(p.get('rawPort') or 9100), lprQueue=str(p.get('lprQueue') or ''), model=str(p.get('model') or ''))
        if p.get('prefs'):
            item['prefs'] = p['prefs']
    if standaard:
        item['default'] = True
    return item


def _te_installeren(inv: dict, keys: list, standaard: str = '') -> list[dict]:
    per = {p['key']: p for p in inv['printers']}
    lijst = []
    for k in keys:
        p = per.get(k)
        if not p or not p['installable']:
            continue
        d = p['drivers'][0] if p['drivers'] else {}
        url = d.get('url') or ''
        if not url and p['kind'] != 'share' and d.get('name') and not INBOX.match(d['name']):
            try:
                url = _drv_downloadlink(d['name'])
            except Exception as e:  # noqa: BLE001
                log.info('Bewaarde printerdriver %s ophalen: %s', d['name'], e)
        lijst.append(installatie_item(p, url, k == standaard))
    return lijst


def _installeer_job(dev: dict, inv: dict, keys: list, standaard: str = '') -> tuple[dict, list]:
    """Datto-job 'Printer installeren' starten (zonder Ctx, ook voor de planner)."""
    lijst = _te_installeren(inv, keys, standaard)
    if not lijst:
        raise ApiFout('Kies minstens een printer die te installeren is (netwerkprinter of printer van een printserver).')
    var = base64.b64encode(json.dumps(lijst).encode('utf-8')).decode()
    j = _datto_job(dev['uid'], f"Printer installeren: {len(lijst)} printer(s) op {dev['name']}", r'^printer\s*installeren', 'Printer installeren', {'Printers': var})
    return j, lijst


def _installeer(c: Ctx, dev: dict, inv: dict, keys: list, standaard: str = '') -> dict:
    j, lijst = _installeer_job(dev, inv, keys, standaard)
    std = next((x['name'] for x in lijst if x.get('default')), '')
    c.L(f"Printers op {dev['name']} zetten via Datto: {', '.join(x['name'] for x in lijst)}" + (f' (standaard: {std})' if std else '') + '.')
    return {'job': j['uid'], 'device': dev['uid'], 'text': f"{len(lijst)} printer(s) worden op {dev['name']} gezet" + (f'; {std} wordt de standaardprinter' if std else '') + '.'}


def massa_plan(inv: dict, keys: list, alleen: list | None) -> dict:
    """Pure functie: per computer welke van de gekozen printers er nog niet op staan. {doen: [(dev, [keys])], offline: [naam], al: n}"""
    heeft = {x['name']: set(x['printers']) for x in inv.get('computers') or []}
    doen, offline, al = [], [], 0
    for d in inv.get('devices') or []:
        if alleen and d['uid'] not in alleen:
            continue
        mist = [k for k in keys if k not in heeft.get(d['name'], set())]
        if not mist:
            al += 1
            continue
        if not d.get('online'):
            offline.append(d['name'])
            continue
        doen.append((d, mist))
    return {'doen': doen, 'offline': offline, 'al': al}


@api('prt.installeer.massa')
def prt_installeer_massa(c: Ctx, b: dict) -> dict:
    """{printers: [key], devices?: [uid]}: printers op alle (of de gekozen) computers van de klant zetten waar ze nog niet staan (Datto)."""
    inv = prt_inventaris(c, {})
    if not inv.get('site'):
        raise ApiFout('Kies eerst de Datto-site van deze klant.')
    keys = [p['key'] for p in inv['printers'] if p['key'] in set(b.get('printers') or []) and p['installable']]
    if not keys:
        raise ApiFout('Kies minstens een printer die te installeren is.')
    plan = massa_plan(inv, keys, b.get('devices'))
    if len(plan['doen']) > INV_MAX:
        raise ApiFout(f"Kies hooguit {INV_MAX} computers per keer (nu {len(plan['doen'])}). Er is nog niets gestart.")

    def start(t: tuple) -> dict:
        d, mist = t
        lijst = _te_installeren(inv, mist)
        var = base64.b64encode(json.dumps(lijst).encode('utf-8')).decode()
        j = _datto_job(d['uid'], f"Printer installeren: {len(lijst)} printer(s) op {d['name']}", r'^printer\s*installeren', 'Printer installeren', {'Printers': var})
        return {'job': j['uid'], 'device': d['uid'], 'name': d['name']}
    from .h_omgevingen import reeks
    jobs, fouten = reeks(plan['doen'], start, lambda t: t[0]['name'])
    namen = ', '.join(p['name'] for p in inv['printers'] if p['key'] in keys)
    c.L(f"Printers massaal uitrollen via Datto ({namen}): {len(jobs)} computer(s) gestart, {len(plan['offline'])} offline, {plan['al']} hadden ze al.")
    return {'jobs': jobs, 'offline': plan['offline'], 'already': plan['al'], 'errors': fouten}


# ================================================================ printers vanuit Servicedesk > Apparaten (zonder gekozen klant)
def _sleutel_van_site(c: Ctx, site_uid: str, site_naam: str) -> str:
    """Welke klant hoort bij deze Datto-site: zelf gekozen site, anders via het Autotask-bedrijf; zonder Microsoft 365 'site:<uid>'."""
    for tid, s in (_gedeeld('printer-sites') or {}).items():
        if isinstance(s, dict) and s.get('uid') == site_uid:
            return tid
    try:
        from . import h_rmm as R
        from .h_koppel import klant
        bedr = R._bedrijf(site_uid, site_naam)
        if bedr:
            if int(bedr['id']) == 0:
                return str(c.staat.auth.home_tenant or f'site:{site_uid}')
            tid = klant(c.staat, companyId=bedr['id']).get('tid')
            if tid:
                return tid
    except Exception as e:  # noqa: BLE001
        log.info('Klant bij Datto-site %s: %s', site_naam, str(e)[:150])
    return f'site:{site_uid}'


def _apparaat_ctx(c: Ctx, uid: str) -> tuple[dict, dict, str]:
    d = next((x for x in _datto_apparaten() if x['uid'] == str(uid)), None)
    if not d or not d.get('siteUid'):
        raise ApiFout('Dit apparaat staat niet (meer) in Datto RMM.')
    site = {'uid': d['siteUid'], 'name': d.get('site') or ''}
    return d, site, _sleutel_van_site(c, site['uid'], site['name'])


def _reden_niet(p: dict) -> str:
    if p['installable']:
        return ''
    if p['kind'] == 'up':
        return 'Universal Print: gaat via Intune, per gebruiker'
    if p.get('wsdNoIp'):
        return 'adres onbekend (lees de computers opnieuw uit)'
    if p['kind'] in ('ip', 'wsd', 'ipp') and not p.get('ip'):
        return 'geen IP-adres bekend'
    return 'geen driver bekend: stel de driver van het merk in (Microsoft 365 > Printers)'


@api('rmm.printers')
def rmm_printers(c: Ctx, b: dict) -> dict:
    """v2.161: de centrale printerlijst van het bedrijf van dit apparaat (uitgelezen + zelf toegevoegd; standaardprinter bovenaan, met
    driver en downloadlink), welke er al op dit apparaat staan en wat de printergroepen van dit apparaat voorstellen."""
    d, site, tid = _apparaat_ctx(c, b['uid'])
    inv = _inventaris(tid, site)
    heeft = set(next((x['printers'] for x in inv['computers'] if x['name'] == d['name']), []))
    gelezen = next((x['at'] for x in inv['computers'] if x['name'] == d['name']), '')
    bewaard = inv.get('stored') or {}
    printers = []
    for p in inv['printers']:
        if p.get('status') == 'vervangen' or p['kind'] in ('usb', 'overig'):
            continue   # vervangen of lokaal aangesloten bij een andere computer: niet aanbieden
        drv = p['drivers'][0] if p['drivers'] else {}
        printers.append({'key': p['key'], 'name': p['name'], 'kind': p['kind'], 'conn': p.get('conn') or 'tcp', 'ip': p['ip'], 'path': p['path'], 'port': p.get('port') or '',
                         'count': p['count'], 'has': p['key'] in heeft, 'status': p.get('status') or '', 'isDefault': p.get('status') == 'standaard',
                         'installable': p['installable'], 'reason': _reden_niet(p), 'brand': p.get('brand') or '', 'model': p.get('model') or '',
                         'driver': drv.get('name') or '', 'driverUrl': drv.get('url') or '', 'stored': bewaard.get(drv.get('name') or '') == 'bewaard',
                         'manual': bool(p.get('manual')), 'prefs': bool(p.get('prefs')),
                         'noLink': p['kind'] not in ('share', 'up') and bool(drv) and not drv.get('url') and (drv.get('name') or '') not in bewaard and not INBOX.match(drv.get('name') or '')})
    voorstel = {'groups': [], 'keys': [], 'default': ''}
    try:
        from .h_printgroepen import voorstel_voor_apparaat
        voorstel = voorstel_voor_apparaat(tid, d)
    except Exception as e:  # noqa: BLE001
        log.info('Printergroepen voor %s: %s', d.get('name'), str(e)[:160])
    std_org = next((p['key'] for p in printers if p['isDefault']), '')
    return {'site': site, 'at': inv.get('at') or '', 'running': inv.get('running', 0), 'total': inv.get('total', 0), 'read': gelezen,
            'computers': len([x for x in inv['computers'] if x['printers']]), 'online': bool(d.get('online')), 'windows': 'windows' in str(d.get('os') or '').lower(),
            'printers': printers, 'suggest': voorstel, 'orgDefault': std_org}


@api('rmm.printers.uitlezen')
def rmm_printers_uitlezen(c: Ctx, b: dict) -> dict:
    """Alle online computers van dit bedrijf uitlezen (alleen lezen), zodat de app weet welke printers er zijn."""
    d, site, tid = _apparaat_ctx(c, b['uid'])
    n, rest, fouten = _inv_start(tid, site, None)
    c.L(f"Printers uitlezen op {n} computer(s) van {site['name']} (Datto, alleen lezen), vanuit apparaat {d['name']}.")
    return {'started': n, 'rest': rest, 'errors': fouten}


@api('rmm.printers.installeer')
def rmm_printers_installeer(c: Ctx, b: dict) -> dict:
    """{uid, printers: [key], default?: key}: stil installeren via Datto (SYSTEM): driver, poort, printer, voorkeuren en eventueel standaard."""
    d, site, tid = _apparaat_ctx(c, b['uid'])
    if 'windows' not in str(d.get('os') or 'windows').lower():
        raise ApiFout('Printers installeren werkt alleen op Windows-computers.')
    if not d.get('online'):
        raise ApiFout(f"{d['name']} staat offline in Datto RMM.")
    keys = [str(k) for k in dict.fromkeys(b.get('printers') or [])]
    if not keys:
        raise ApiFout('Kies minstens een printer.')
    inv = _inventaris(tid, site)
    per = {p['key']: p for p in inv['printers']}
    if any(k not in per for k in keys):
        raise ApiFout('Een of meer gekozen printers staan niet (meer) in de lijst van dit bedrijf. Vernieuw en kies opnieuw; er is niets gestart.')
    niet = [per[k]['name'] for k in keys if not per[k]['installable']]
    if niet:
        raise ApiFout(f"Niet op afstand te installeren: {', '.join(niet)}.")
    std = str(b.get('default') or '')
    if std and std not in keys:
        raise ApiFout('De standaardprinter moet een van de gekozen printers zijn.')
    return _installeer(c, {'uid': d['uid'], 'name': d['name']}, inv, keys, std)


# ================================================================ v2.148 drivers centraal bewaren (ook later nog uit te rollen)
# Na het uitlezen pakt de app per driver van een echte netwerkprinter (geen Windows-standaarddriver) het driverpakket in op een
# computer die hem heeft (Datto-component 'Printerdriver bewaren') en zet het als zip in de SharePoint van Justdata
# (rootsite > Documenten > Justdata beheer/Printerdrivers). De computer uploadt via een upload-sessie van Graph (geen sleutels op de
# computer). Bij installeren krijgt de computer een tijdelijke downloadlink (1 uur). Gedeeld: 'printer-driverpakketten'
# {drivernaam: {item, size, at, pc, version}}. NIET getest met echte Datto/SharePoint: lengte van de upload-URL als Datto-variabele.
DRV = 'printer-driverpakketten'
DRV_TTL = 1800


def _drv_graph():
    from .h_backup import GEDEELD, _root_site
    g = GEDEELD._g()
    return g, f"/sites/{_root_site(g)}/drive"


def _veilig(naam: str) -> str:
    return re.sub(r'[^\w\-. ]', '_', str(naam))[:100].strip() or 'driver'


def _drv_downloadlink(naam: str) -> str:
    x = _gedeeld(DRV).get(naam)
    if not x or not x.get('item'):
        return ''
    g, drive = _drv_graph()
    return str(g.get(f"{drive}/items/{x['item']}").get('@microsoft.graph.downloadUrl') or '')


def _drv_stand(tid: str) -> dict:
    """{drivernaam: 'bewaard' | 'bezig' | foutmelding} voor het scherm."""
    uit = {n: 'bewaard' for n, x in _gedeeld(DRV).items() if x and x.get('item')}
    for n in ((_JOBS.get(tid) or {}).get('drv') or {}):
        uit.setdefault(n, 'bezig')
    for n, f in ((_JOBS.get(tid) or {}).get('drvErr') or {}).items():
        uit.setdefault(n, f)
    return uit


def drivers_nodig(computers: dict, bewaard: set, links: dict) -> dict:
    """Pure functie: per driver van een echte netwerkprinter (niet ingebouwd, niet bewaard, geen eigen downloadlink) de computers die hem hebben."""
    nodig: dict = {}
    for pc, i in computers.items():
        for p in i.get('printers') or []:
            n = str(p.get('driver') or '')
            if not n or p.get('kind') == 'share' or is_virtueel(p) or INBOX.match(n) or n in bewaard or links.get(n):
                continue
            if p.get('kind') not in ('ip', 'wsd', 'ipp', 'usb'):
                continue
            nodig.setdefault(n, []).append({'pc': pc, 'uid': i.get('uid'), 'version': p.get('driverVersion') or ''})
    return nodig


def _drivers_bewaren(tid: str, alleen: str = '') -> list[str]:
    st = _gedeeld('printer-inventaris').get(tid) or {}
    bewaard = {n for n, x in _gedeeld(DRV).items() if x and x.get('item')}
    links = {k: v for k, v in _gedeeld('printer-drivers').items() if v}
    nodig = drivers_nodig(st.get('computers') or {}, bewaard, links)
    lopend = set()
    for t in list(_JOBS.values()):
        if isinstance(t, dict):
            lopend |= set((t.get('drv') or {}).keys())
    online = {d['uid'] for d in _datto_apparaten() if d.get('online')}
    gestart = []
    for n, pcs in nodig.items():
        if (alleen and n != alleen) or n in lopend or len(gestart) >= 10:
            continue
        bron = next((x for x in pcs if x['uid'] in online), None)
        if not bron:
            continue
        try:
            g, drive = _drv_graph()
            pad = f"{drive}/root:/Justdata beheer/Printerdrivers/{_veilig(n)}.zip"
            s = g.post(f'{pad}:/createUploadSession', {'item': {'@microsoft.graph.conflictBehavior': 'replace'}})
            j = _datto_job(bron['uid'], f"Printerdriver bewaren: {n} ({bron['pc']})", r'^printerdriver\s*bewaren', 'Printerdriver bewaren', {'Driver': n, 'UploadUrl': s['uploadUrl']})
        except ApiFout as e:
            with _lock:
                _JOBS.setdefault(tid, {}).setdefault('drvErr', {})[n] = str(e)[:200]
            log.info('Printerdriver %s bewaren niet gestart: %s', n, e)
            continue
        with _lock:
            _JOBS.setdefault(tid, {}).setdefault('drv', {})[n] = {'job': j['uid'], 'uid': bron['uid'], 'pc': bron['pc'], 'start': time.time(), 'pad': pad, 'version': bron['version']}
            ((_JOBS.get(tid) or {}).get('drvErr') or {}).pop(n, None)
        gestart.append(n)
        log.info('Printerdriver %s wordt bewaard vanaf %s', n, bron['pc'])
    return gestart


def _drv_verwerken(tid: str) -> None:
    jobs = dict((_JOBS.get(tid) or {}).get('drv') or {})
    for n, j in jobs.items():
        r = _datto_resultaat(j['job'], j['uid'])
        if not _job_klaar(r) and time.time() - j['start'] < DRV_TTL:
            continue
        fout = ''
        if not _job_klaar(r):
            fout = 'geen antwoord binnen 30 minuten'
        elif 'OK' not in (r.get('output') or ''):
            fout = (r.get('output') or 'geen uitvoer').strip()[-200:]
        else:
            try:
                g, _drive = _drv_graph()
                it = g.get(j['pad'])
                _gedeeld_zet(DRV, n, {'item': it['id'], 'size': it.get('size'), 'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'pc': j['pc'], 'version': j['version']})
                log.info('Printerdriver %s bewaard (%s kB, van %s)', n, round((it.get('size') or 0) / 1024), j['pc'])
            except ApiFout as e:
                fout = f'opslaan in SharePoint: {e}'
        with _lock:
            ((_JOBS.get(tid) or {}).get('drv') or {}).pop(n, None)
            if fout:
                _JOBS.setdefault(tid, {}).setdefault('drvErr', {})[n] = fout


@api('prt.driver.bewaren')
def prt_driver_bewaren(c: Ctx, b: dict) -> dict:
    """{driver?}: driverpakket(ten) nu bewaren (gebeurt ook vanzelf na het uitlezen)."""
    naam = str(b.get('driver') or '')
    with _lock:
        fouten = (_JOBS.get(_tid(c)) or {}).get('drvErr') or {}
        for k in ([naam] if naam else list(fouten)):   # alleen fouten van deze poging melden
            fouten.pop(k, None)
    n = _drivers_bewaren(_tid(c), naam)
    fouten = (_JOBS.get(_tid(c)) or {}).get('drvErr') or {}
    if not n and fouten:
        raise ApiFout('Bewaren is niet gestart. ' + '; '.join(f'{k}: {v}' for k, v in list(fouten.items())[:3]))
    if not n:
        raise ApiFout('Niets te bewaren: de driver is al bewaard, het is een Windows-driver, of geen computer met deze driver staat online.')
    c.L(f"Printerdriver(s) bewaren: {', '.join(n)} (Datto, daarna in SharePoint van Justdata).")
    return {'text': f"{len(n)} driver(s) worden ingepakt en bewaard; dat duurt een paar minuten."}


# ================================================================ v2.148 uitgelezen printers per groep uitrollen (Datto)
# Echte printers uit de uitlezing (netwerk/IP, WSD, IPP, printserver) gaan naar de computers van de gekozen groepen: apparaatgroep =
# die computers, gebruikersgroep = de computers van die gebruikers in Intune. Installeren via Datto ('Printer installeren', met de
# bewaarde driver). Offline computers en nieuwe leden van de groep krijgen hem later vanzelf (planner, elk uur, alleen met een
# Justdata-login). Gedeeld 'printer-uitrol' {tid: {printerKey: {name, groups: [{id, kind, name}], site, started: {pc: ts}, at, by}}}.
UITROL = 'printer-uitrol'
OPNIEUW_SEC = 7 * 86400


def _groep_computers(g, groepen: list[dict]) -> set:
    g = g() if callable(g) else g   # Graph pas ophalen als het nodig is
    namen = set()
    for x in groepen:
        if x.get('kind') == 'devices':
            for m in g.all(f"/groups/{x['id']}/members/microsoft.graph.device?$select=displayName"):
                namen.add(_kort(m.get('displayName') or ''))
        else:
            for u in g.all(f"/groups/{x['id']}/members/microsoft.graph.user?$select=id"):
                try:
                    for d in g.all(f"/users/{u['id']}/managedDevices?$select=deviceName"):
                        namen.add(_kort(d.get('deviceName') or ''))
                except ApiFout:
                    pass
    namen.discard('')
    return namen


def uitrol_plan(doelen: set, devices: list[dict], heeft: set, gestart: dict, nu: float) -> dict:
    """Pure functie: {doen: [device], al: [naam], offline: [naam], weg: [naam]} voor één printer.
    doelen = verkorte computernamen uit de groepen, devices = Datto-apparaten van de site, heeft = computers die hem al hebben (uitlezing)."""
    per = {_kort(d['name']): d for d in devices}
    uit = {'doen': [], 'al': [], 'offline': [], 'weg': sorted(n for n in doelen if n not in per)}
    for n in sorted(doelen):
        d = per.get(n)
        if not d:
            continue
        if d['name'] in heeft or nu - float(gestart.get(d['name']) or 0) < OPNIEUW_SEC:
            uit['al'].append(d['name'])
        elif d.get('online'):
            uit['doen'].append(d)
        else:
            uit['offline'].append(d['name'])
    return uit


def _uitrol_toepassen(g, tid: str, key: str) -> dict:
    regel = (_gedeeld(UITROL).get(tid) or {}).get(key) or {}
    site = regel.get('site')
    if not site or not regel.get('groups'):
        return {'started': [], 'already': [], 'offline': [], 'missing': []}
    inv = _inventaris(tid, site)
    p = next((x for x in inv['printers'] if x['key'] == key), None)
    if not p or not p['installable']:
        raise ApiFout('Deze printer staat niet (meer) in de uitlezing of is niet op afstand te installeren.')
    heeft = {c['name'] for c in inv['computers'] if key in c['printers']}
    plan = uitrol_plan(_groep_computers(g, regel['groups']), _site_apparaten(site), heeft, regel.get('started') or {}, time.time())
    from .h_omgevingen import reeks
    var = base64.b64encode(json.dumps(_te_installeren(inv, [key])).encode('utf-8')).decode()

    def start(d: dict) -> str:
        _datto_job(d['uid'], f"Printer installeren: {p['name']} op {d['name']} (uitrol per groep)", r'^printer\s*installeren', 'Printer installeren', {'Printers': var})
        return d['name']
    try:
        gestart, fouten = reeks(plan['doen'][:100], start, lambda d: d['name'])
    except ApiFout as e:   # het component ontbreekt
        gestart, fouten = [], [str(e)]
    if gestart:
        alles = _gedeeld(UITROL)
        t = dict(alles.get(tid) or {})
        r = dict(t.get(key) or regel)
        r['started'] = {**(r.get('started') or {}), **{n: time.time() for n in gestart}}
        t[key] = r
        _gedeeld_zet(UITROL, tid, t)
    return {'started': gestart, 'already': plan['al'], 'offline': plan['offline'], 'missing': plan['weg'], 'errors': fouten,
            'rest': max(0, len(plan['doen']) - 100)}


@api('prt.uitrol.lokaal')
def prt_uitrol_lokaal(c: Ctx, b: dict) -> dict:
    """{printerKey, groups: [{id, kind, name}]}: uitgelezen printer naar deze groepen (lege lijst = niet meer automatisch)."""
    tid, key = _tid(c), str(b['printerKey'])
    site = _site(c)
    if not site:
        raise ApiFout('Kies eerst de Datto-site van deze klant (tabblad Bij de computers).')
    inv = _inventaris(tid, site)
    p = next((x for x in inv['printers'] if x['key'] == key), None)
    if not p or not p['installable']:
        raise ApiFout('Deze printer is niet op afstand te installeren.')
    groepen = [{'id': x['id'], 'kind': 'devices' if x.get('kind') == 'devices' else 'users', 'name': str(x.get('name') or '')} for x in b.get('groups') or [] if x.get('id')]
    from .h_mail import afzender
    alles = _gedeeld(UITROL)
    t = dict(alles.get(tid) or {})
    if groepen:
        t[key] = {**(t.get(key) or {}), 'name': p['name'], 'groups': groepen, 'site': {'uid': site['uid'], 'name': site.get('name')}, 'at': time.time(), 'by': afzender(c.staat)}
    else:
        t.pop(key, None)
    _gedeeld_zet(UITROL, tid, t)
    if not groepen:
        c.L(f"Printer {p['name']}: automatische uitrol per groep gestopt (geïnstalleerde printers blijven staan).")
        return {'text': 'Niet meer automatisch uitrollen'}
    r = _uitrol_toepassen(lambda: c.g, tid, key)
    delen = [f"op {len(r['started'])} computer(s) gestart"] if r['started'] else []
    if r['already']:
        delen.append(f"{len(r['already'])} hebben hem al")
    if r['offline']:
        delen.append(f"{len(r['offline'])} offline (komt later vanzelf)")
    if r.get('rest'):
        delen.append(f"{r['rest']} volgen vanzelf (elk uur hooguit 100)")
    if r['missing']:
        delen.append(f"{len(r['missing'])} niet in Datto: {', '.join(r['missing'][:5])}")
    if r.get('errors'):
        delen.append('niet gelukt: ' + '; '.join(r['errors'][:3]))
    c.L(f"Printer {p['name']} uitgerold naar {', '.join(g['name'] for g in groepen)}: {'; '.join(delen) or 'geen computers in de groepen'}.")
    return {'text': '; '.join(delen) or 'Er zitten (nog) geen computers in deze groepen; nieuwe leden krijgen hem vanzelf', **r}


def lokale_uitrol(tid: str) -> dict:
    return _gedeeld(UITROL).get(tid) or {}


_PLANNER: dict = {}


def planner(staat) -> None:
    """Elk uur: uitgelezen printers naar nieuwe leden van de groepen en naar computers die eerder offline waren."""
    _PLANNER['staat'] = staat
    if _PLANNER.get('gestart'):
        return
    _PLANNER['gestart'] = True
    from .clients import achtergrond_fn
    from .rechten import is_justdata

    def ronde():
        from .h_omgevingen import graph_stil
        st = _PLANNER['staat']
        try:   # v2.161: printergroepen via Datto (offline computers en nieuwe leden)
            from .h_printgroepen import planner_ronde
            planner_ronde(st)
        except Exception as e:  # noqa: BLE001
            log.info('Printergroepen planner: %s', str(e)[:160])
        for tid, regels in (_gedeeld(UITROL) or {}).items():
            if tid.startswith('site:') or not regels:
                continue
            for key in list(regels):
                try:
                    r = _uitrol_toepassen(graph_stil(st, tid), tid, key)
                    if r['started']:
                        log.info('Printeruitrol %s: gestart op %s', regels[key].get('name'), ', '.join(r['started']))
                except Exception as e:  # noqa: BLE001
                    log.info('Printeruitrol %s: %s', (regels.get(key) or {}).get('name'), str(e)[:160])

    def loop():
        while True:
            time.sleep(3600)
            st = _PLANNER['staat']
            try:
                if st.auth.ingelogd and is_justdata(st):
                    ronde()
            except Exception as e:  # noqa: BLE001
                log.info('Printeruitrol planner: %s', str(e)[:160])
    threading.Thread(target=achtergrond_fn(loop), daemon=True, name='printeruitrol').start()


# ================================================================ v2.148 printers van de klant: standaard, actief, vervangen, nieuw
# Per klant legt de servicedesk vast welke printers gelden: 'standaard' (de printer van de klant, staat bovenaan en is voorgeselecteerd),
# 'actief', of 'vervangen' (niet meer uitrollen; eventueel door welke printer). Nieuwe printers (bijv. net geleverd) voeg je toe met
# adres, merk, model en de driver van het merk; daarna centraal uitrollen. Per printer kun je de driver van het merk instellen (naam
# zoals in het driverpakket + downloadlink of bewaarde driver): de app raadt dat aan als er nu een algemene Windows-driver op staat.
# Gedeeld 'printer-klant' {tid: {key: {status, note, replacedBy, brand, model, driver, driverUrl, manual, name, ip, at, by}}}.
KLANT = 'printer-klant'
MERKEN = {
    'ricoh': ('Ricoh', 'https://support.ricoh.com/'), 'hp': ('HP', 'https://support.hp.com/nl-nl/drivers'), 'hewlett': ('HP', 'https://support.hp.com/nl-nl/drivers'),
    'canon': ('Canon', 'https://www.canon.nl/support/'), 'kyocera': ('Kyocera', 'https://www.kyoceradocumentsolutions.eu/nl/support/downloads.html'),
    'konica': ('Konica Minolta', 'https://www.konicaminolta.nl/nl-nl/support/download-centre'), 'brother': ('Brother', 'https://support.brother.com/'),
    'xerox': ('Xerox', 'https://www.support.xerox.com/'), 'epson': ('Epson', 'https://www.epson.nl/nl_NL/support'), 'sharp': ('Sharp', 'https://www.sharp.nl/support'),
    'lexmark': ('Lexmark', 'https://support.lexmark.com/'), 'zebra': ('Zebra', 'https://www.zebra.com/nl/nl/support-downloads.html'),
    'oki': ('OKI', 'https://www.oki.com/eu/printing/support/'), 'toshiba': ('Toshiba', 'https://www.toshibatec.eu/support/drivers/'), 'samsung': ('HP', 'https://support.hp.com/nl-nl/drivers'),
    'dymo': ('DYMO', 'https://www.dymo.com/support'), 'brady': ('Brady', 'https://www.bradyid.com/support'),
}
ALGEMEEN = re.compile(r'class driver|universal|generic|mopria|\bwsd\b|ms publisher|ipp', re.I)


def merk_model(p: dict) -> tuple[str, str, str]:
    """Pure functie: (merk, model, downloadpagina) uit printernaam, driver en fabrikant. 'RICOH IM C3000 [5838...]' -> ('Ricoh', 'IM C3000', ...)."""
    bronnen = [str(p.get('name') or ''), str(p.get('driver') or ''), str((p.get('drivers') or [{}])[0].get('manufacturer') or '')]
    gevonden = None
    for tekst in bronnen:
        t = re.sub(r'\[[^\]]*\]|\([^)]*\)|^\\\\[^\\]+\\', ' ', tekst)
        for sleutel, (merk, url) in MERKEN.items():
            m = re.search(rf'\b{sleutel}\w*\b\s*(.*)', t, re.I)
            if m and (not gevonden or gevonden[0] == merk):
                model = re.sub(r'\b(pcl ?6?|pcl5e?|ps|postscript|xl|driver|series|printer|class|universal|printing)\b', ' ', m.group(1), flags=re.I)
                model = re.sub(r'\s+', ' ', model).strip(' -_')
                if re.search(r'\d', model):   # een model heeft (bijna) altijd een cijfer; 'HP Kantoor' heeft geen model
                    return merk, model, url
                gevonden = gevonden or (merk, url)
                break
    return (gevonden[0], '', gevonden[1]) if gevonden else ('', '', '')


def is_algemene_driver(naam: str) -> bool:
    return bool(INBOX.match(naam or '') or ALGEMEEN.search(naam or ''))


def klant_overlay(printers: list[dict], kp: dict) -> list[dict]:
    """Pure functie: status, eigen driver en handmatig toegevoegde printers over de uitlezing heen; standaard bovenaan, vervangen onderaan."""
    uit = []
    gezien = set()
    for p in printers:
        x = dict(p)
        i = kp.get(p['key']) or {}
        gezien.add(p['key'])
        uit.append(_overlay_een(x, i))
    for k, i in kp.items():
        if k in gezien or not i.get('manual'):
            continue
        soort = {'unc': 'share', 'up': 'up'}.get(i.get('conn') or 'tcp', 'ip')
        x = {'key': k, 'name': i.get('name') or k, 'kind': soort, 'ip': (i.get('ip') or '') if soort == 'ip' else '', 'path': (i.get('path') or '') if soort == 'share' else '',
             'names': [i.get('name') or k], 'drivers': [], 'driver': '', 'computers': [], 'users': [], 'defaultOn': 0, 'location': i.get('location') or '', 'count': 0,
             'manual': True, 'port': ''}
        uit.append(_overlay_een(x, i))
    volg = {'standaard': 0, 'actief': 1, '': 2, 'vervangen': 3}
    return sorted(uit, key=lambda x: (volg.get(x['status'], 2), not x['installable'], -x['count'], x['name'].lower()))


def _overlay_een(x: dict, i: dict) -> dict:
    x['status'] = i.get('status') or ''
    x['note'] = i.get('note') or ''
    x['replacedBy'] = i.get('replacedBy') or ''
    if i.get('driver') or (i.get('driverUrl') and x.get('kind') in ('ip', 'wsd', 'ipp')):
        # eigen driver; alleen een downloadlink = de bekende drivernaam (of zonder naam: het script kiest het model uit het pakket)
        naam = i.get('driver') or ((x.get('drivers') or [{}])[0].get('name') or '')
        eigen = {'name': naam, 'versions': [], 'count': 0, 'manufacturer': i.get('brand') or '', 'url': i.get('driverUrl') or '', 'own': True}
        x['drivers'] = [eigen] + [d for d in x.get('drivers') or [] if d['name'] != naam]
        x['driver'] = naam
    soort = x.get('kind')
    if soort in ('ip', 'wsd', 'ipp') and i.get('ip'):
        x['ip'] = i['ip']   # v2.161: adres aangepast (ook bij een uitgelezen printer)
    for k in ('port', 'protocol', 'rawPort', 'lprQueue', 'upShare', 'location'):
        if i.get(k) not in (None, ''):
            x[k] = i[k]
    x['conn'] = 'unc' if soort == 'share' else 'up' if soort == 'up' else 'tcp'
    if x['conn'] == 'tcp':
        x['port'] = x.get('port') or (f"IP_{x['ip']}" if x.get('ip') else '')
        x['protocol'] = x.get('protocol') if x.get('protocol') in PROTOCOL else 'raw'
        x['rawPort'] = int(x.get('rawPort') or 9100)
    x['prefs'] = i.get('prefs') or None
    x['method'] = i.get('method') if i.get('method') in METHODE else 'auto'
    merk, model, url = merk_model(x)
    x['brand'] = i.get('brand') or merk
    x['model'] = i.get('model') or model
    x['vendorUrl'] = url or next((u for k, (m, u) in MERKEN.items() if m.lower() == str(x['brand']).lower()), '')
    x['genericDriver'] = bool(x.get('driver')) and is_algemene_driver(x['driver']) and x['kind'] != 'share'
    x['installable'] = is_installeerbaar(x) and x['status'] != 'vervangen'
    return x


def _kp(tid: str) -> dict:
    return _gedeeld(KLANT).get(tid) or {}


# ---- v2.161: invoer van het printerformulier (nieuwe printer en bewerken), streng gecontroleerd vóór er iets wordt opgeslagen
VERBINDING = {'tcp': 'TCP/IP', 'unc': 'Printserver', 'up': 'Universal Print'}
PROTOCOL = ('raw', 'lpr')
METHODE = ('auto', 'intune', 'datto')
POORT = re.compile(r'^[A-Za-z0-9_.:\-]{1,64}$')
WACHTRIJ = re.compile(r'^[A-Za-z0-9_.\-]{1,64}$')
UNC = re.compile(r'^\\\\[A-Za-z0-9][A-Za-z0-9.\-]{0,62}\\[^\\/:*?"<>|\x00-\x1f]{1,80}$')
VOORKEUR = {'duplex': ('Dubbelzijdig', ('', 'OneSided', 'TwoSidedLongEdge', 'TwoSidedShortEdge')), 'color': ('Kleurmodus', ('', 'mono', 'color')),
            'paper': ('Papierformaat', ('', 'A4', 'A3', 'A5', 'Letter', 'Legal')), 'tray': ('Papierlade', ('', 'AutoSelect', 'Manual'))}


def adres(waarde) -> str:
    """Pure functie: IP-adres of hostnaam (geen http://, geen poort)."""
    a = str(waarde or '').strip()
    if not a:
        raise ApiFout('Vul het IP-adres of de hostnaam van de printer in.')
    if not re.match(r'^[A-Za-z0-9](?:[A-Za-z0-9.\-]{0,251}[A-Za-z0-9])?$', a):
        raise ApiFout('Ongeldig adres: alleen een IP-adres of hostnaam (geen http://, spaties of poortnummer).')
    if re.match(r'^[\d.]+$', a):
        delen = a.split('.')
        if len(delen) != 4 or any(not d.isdigit() or int(d) > 255 for d in delen):
            raise ApiFout(f'{a} is geen geldig IP-adres (vier getallen van 0 tot 255, bijv. 192.168.1.50).')
    return a


def voorkeuren(prefs) -> dict | None:
    """Pure functie: standaard afdrukvoorkeuren (Set-PrintConfiguration). Leeg = None."""
    if prefs in (None, '', {}):
        return None
    if not isinstance(prefs, dict):
        raise ApiFout('Onleesbare afdrukvoorkeuren.')
    uit = {}
    for k, (label, toegestaan) in VOORKEUR.items():
        v = str(prefs.get(k) or '')
        if v not in toegestaan:
            raise ApiFout(f'Onbekende keuze bij {label}: {v}.')
        if v:
            uit[k] = v
    xml = str(prefs.get('ticketXml') or '').strip()
    if xml:
        if len(xml) > 8000:
            raise ApiFout('De PrintTicket-XML is te lang (maximaal 8000 tekens).')
        if re.search(r'<!(DOCTYPE|ENTITY)', xml, re.I):
            raise ApiFout('De PrintTicket-XML mag geen DOCTYPE of ENTITY bevatten.')
        try:
            wortel = ET.fromstring(xml)
        except ET.ParseError as e:
            raise ApiFout(f'De PrintTicket-XML is geen geldige XML ({e}).') from e
        if wortel.tag.rsplit('}', 1)[-1] != 'PrintTicket':
            raise ApiFout('De XML moet een PrintTicket zijn (<psf:PrintTicket ...>), bijvoorbeeld uit Get-PrintConfiguration.')
        uit['ticketXml'] = xml
    return uit or None


def controleer_printer(b: dict, nieuw: bool, oud: dict | None = None) -> dict:
    """Pure functie: invoer van het printerformulier controleren en opschonen. nieuw = zelf toegevoegde printer (alle verplichte velden);
    anders bewerken: alleen wat meekomt, het verbindingstype ligt vast (oud = de printer zoals hij nu in de lijst staat)."""
    oud = oud or {}
    conn = str(b.get('conn') or '') if nieuw else (oud.get('conn') or 'tcp')
    if conn not in VERBINDING:
        raise ApiFout('Kies het verbindingstype: TCP/IP, printserver of Universal Print.')
    uit: dict = {'conn': conn} if nieuw else {}
    if nieuw:
        naam = str(b.get('name') or '').strip()
        if not naam:
            raise ApiFout('Vul de printernaam in (zoals medewerkers hem zien).')
        if len(naam) > 100 or re.search(r'[\\,\x00-\x1f]', naam):
            raise ApiFout('De printernaam mag geen \\ of komma bevatten en hooguit 100 tekens hebben.')
        uit['name'] = naam
    for k, n in (('brand', 60), ('model', 60), ('location', 100), ('driver', 200)):
        if k in b:
            uit[k] = str(b.get(k) or '').strip()[:n]
    if 'driverUrl' in b:
        uit['driverUrl'] = _url_ok(b.get('driverUrl'))
    if conn == 'tcp':
        ip = adres(b.get('ip')) if (nieuw or 'ip' in b) else str(oud.get('ip') or '')
        if nieuw or 'ip' in b:
            uit['ip'] = ip
        if nieuw or any(k in b for k in ('port', 'protocol', 'rawPort', 'lprQueue', 'ip')):
            proto = str(b.get('protocol') or oud.get('protocol') or 'raw')
            if proto not in PROTOCOL:
                raise ApiFout('Kies het protocol: RAW (poort 9100) of LPR.')
            poort = str((b.get('port') if 'port' in b else oud.get('port')) or '').strip()
            if not poort or (oud.get('ip') and ip != oud.get('ip') and poort == f"IP_{oud.get('ip')}"):
                poort = f'IP_{ip}'   # standaard IP_<adres>; bij een nieuw adres meeveranderen
            if not POORT.match(poort):
                raise ApiFout('Ongeldige poortnaam: alleen letters, cijfers, _ . : en - (maximaal 64 tekens).')
            uit.update(protocol=proto, port=poort)
            if proto == 'raw':
                try:
                    nr = int(b.get('rawPort') or oud.get('rawPort') or 9100)
                except (TypeError, ValueError):
                    nr = 0
                if not 1 <= nr <= 65535:
                    raise ApiFout('Het RAW-poortnummer moet tussen 1 en 65535 liggen (meestal 9100).')
                uit.update(rawPort=nr, lprQueue='')
            else:
                wr = str(b.get('lprQueue') or '').strip()
                if not WACHTRIJ.match(wr):
                    raise ApiFout('Vul bij LPR de naam van de wachtrij in (bijv. lp of PASSTHRU).')
                uit.update(lprQueue=wr, rawPort=None)
        if nieuw and not uit.get('driver') and not uit.get('driverUrl'):
            raise ApiFout('Vul de drivernaam (zoals in het driverpakket van het merk) of de downloadlink van het driverpakket in.')
    elif conn == 'unc' and (nieuw or 'path' in b):
        pad = str(b.get('path') or '').strip()
        if not UNC.match(pad):
            raise ApiFout('Vul het pad van de printserver in als \\\\SERVER\\Printernaam (bijv. \\\\SERVER01\\Receptie-Ricoh).')
        uit['path'] = pad
    elif conn == 'up' and (nieuw or 'upShare' in b):
        sh = str(b.get('upShare') or '').strip()
        if not sh or len(sh) > 300 or re.search(r'[\x00-\x1f]', sh):
            raise ApiFout('Vul de share-link of de sharenaam van de Universal Print-printer in.')
        if '://' in sh and not re.match(r'^https://', sh, re.I):
            raise ApiFout('Gebruik een https-link voor de Universal Print-share.')
        uit['upShare'] = sh
    if 'prefs' in b:
        uit['prefs'] = voorkeuren(b.get('prefs')) if conn == 'tcp' else None
    if 'method' in b:
        m = str(b.get('method') or 'auto')
        if m not in METHODE:
            raise ApiFout('Kies hoe de printer wordt uitgerold: automatisch, Intune of Datto RMM.')
        uit['method'] = m
    return uit


def sleutel_handmatig(v: dict) -> str:
    """Pure functie: sleutel van een zelf toegevoegde printer (zelfde als bij uitgelezen printers, zodat dubbel opvalt)."""
    if v['conn'] == 'unc':
        return 'share:' + v['path'].lower()
    if v['conn'] == 'up':
        return 'upl:' + re.sub(r'[^a-z0-9]', '', v['upShare'].lower().rstrip('/').rsplit('/', 1)[-1])[:80]
    return 'ip:' + v['ip']


def _printers_klant(c: Ctx) -> list[dict]:
    """Catalogus van deze klant (uitgelezen + zelf toegevoegd); zonder Datto-site alleen de zelf toegevoegde."""
    site = None
    try:
        site = _site(c)
    except Exception as e:  # noqa: BLE001
        log.info('Datto-site voor printers: %s', e)
    if site:
        return _inventaris(_tid(c), site)['printers']
    return klant_overlay([], _kp(_tid(c)))


def _std_eruit(t: dict, behalve: str) -> None:
    for k, i in t.items():
        if k != behalve and i.get('status') == 'standaard':
            t[k] = {**i, 'status': 'actief'}   # één standaardprinter per klant


def _url_ok(url: str) -> str:
    url = str(url or '').strip()
    if url and not re.match(r'^https://', url, re.I):
        raise ApiFout('Gebruik een https-link naar het driverpakket (zip met .inf) van de fabrikant.')
    return url


@api('prt.klant.zet')
def prt_klant_zet(c: Ctx, b: dict) -> dict:
    """{key, status?: standaard|actief|vervangen|'', note?, replacedBy?, brand?, model?, driver?, driverUrl?,
    v2.161: ip?, port?, protocol?, rawPort?, lprQueue?, path?, upShare?, prefs?, method?, location?}. Alles in één schrijfactie."""
    from .h_mail import afzender
    key = str(b.get('key') or '')
    if not key:
        raise ApiFout('Onbekende printer; vernieuw het overzicht.')
    st = b.get('status')
    if st is not None and st not in ('standaard', 'actief', 'vervangen', ''):
        raise ApiFout('Onbekende status.')
    velden = {}
    if any(k in b for k in ('ip', 'port', 'protocol', 'rawPort', 'lprQueue', 'path', 'upShare', 'prefs', 'method', 'location', 'brand', 'model', 'driver', 'driverUrl')):
        huidig = next((p for p in _printers_klant(c) if p['key'] == key), None)
        if not huidig:
            raise ApiFout('Deze printer staat niet (meer) in de lijst; vernieuw het overzicht.')
        velden = controleer_printer(b, False, huidig)   # fout = niets opgeslagen
        if velden.get('method') == 'intune':
            from .h_printgroepen import intune_stand
            if not intune_stand(c, _tid(c))['ok']:
                raise ApiFout('Deze klant heeft geen Intune; kies Datto RMM of Automatisch.')
    door = afzender(c.staat)

    def wijzig(t):
        t = t or {}
        i = dict(t.get(key) or {})
        for k in ('note', 'replacedBy'):
            if k in b:
                i[k] = str(b[k] or '').strip()[:200]
        for k, v in velden.items():
            if v is None:
                i.pop(k, None)
            else:
                i[k] = v
        if st is not None:
            i['status'] = st
            if st == 'standaard':
                _std_eruit(t, key)
        i.update(at=time.time(), by=door)
        t[key] = i
        return t
    i = _gedeeld_wijzig(KLANT, _tid(c), wijzig)[key]
    tekst = {'standaard': 'standaardprinter van de klant', 'actief': 'actief', 'vervangen': 'vervangen (wordt niet meer uitgerold)', '': 'zonder status'}
    c.L(f"Printer {b.get('name') or key}: " + (tekst[st] if st is not None else 'gegevens bijgewerkt') + (f" door {i.get('replacedBy')}" if st == 'vervangen' and i.get('replacedBy') else '') + '.')
    if st == 'vervangen':   # v2.161: ook uit de printergroepen halen
        try:
            from .h_printgroepen import printer_uit_groepen
            printer_uit_groepen(_tid(c), key)
        except Exception as e:  # noqa: BLE001
            log.info('Vervangen printer uit groepen halen: %s', e)
    if st == 'vervangen':   # niet meer automatisch uitrollen
        t = dict(lokale_uitrol(_tid(c)))
        if t.pop(key, None) is not None:
            _gedeeld_zet(UITROL, _tid(c), t)
    return {}


@api('prt.klant.nieuw')
def prt_klant_nieuw(c: Ctx, b: dict) -> dict:
    """{name, conn: tcp|unc|up, brand, model, driver, driverUrl, location, status,
    tcp: ip, port (standaard IP_<ip>), protocol raw|lpr, rawPort (9100), lprQueue; unc: path; up: upShare; prefs?, method?}:
    nieuwe printer (bijv. net geleverd) in de printerlijst van de klant, voor centrale uitrol. Eerst alles controleren, dan één schrijfactie."""
    from .h_mail import afzender
    v = controleer_printer(b, True)
    st = b.get('status') or 'actief'
    if st not in ('actief', 'standaard'):
        raise ApiFout('Kies de status: actief of standaard.')
    if v.get('method') == 'intune' or v['conn'] == 'up':
        from .h_printgroepen import intune_stand
        if not intune_stand(c, _tid(c))['ok']:
            raise ApiFout('Universal Print en uitrol via Intune kunnen alleen bij een klant met Intune (bijv. Business Premium). Kies TCP/IP of printserver met Datto RMM.'
                          if v['conn'] == 'up' else 'Deze klant heeft geen Intune; kies Datto RMM of Automatisch.')
    key = sleutel_handmatig(v)
    dubbel = next((p for p in _printers_klant(c) if p['key'] == key), None)
    if dubbel:
        raise ApiFout(f"Er staat al een printer met dit {'pad' if v['conn'] == 'unc' else 'adres' if v['conn'] == 'tcp' else 'share'} in de lijst: {dubbel['name']}. "
                      'Pas die aan (bewerken) in plaats van een nieuwe te maken.')
    door = afzender(c.staat)

    def wijzig(t):
        t = t or {}
        if (t.get(key) or {}).get('manual'):
            raise ApiFout('Deze printer is net door een collega toegevoegd; vernieuw het overzicht.')
        if st == 'standaard':
            _std_eruit(t, key)
        t[key] = {**(t.get(key) or {}), **{k: x for k, x in v.items() if x is not None}, 'manual': True, 'status': st, 'at': time.time(), 'by': door}
        return t
    _gedeeld_wijzig(KLANT, _tid(c), wijzig)
    doel = {'tcp': v.get('ip'), 'unc': v.get('path'), 'up': v.get('upShare')}[v['conn']]
    c.L(f"Nieuwe printer {v['name']} ({VERBINDING[v['conn']]}: {doel}) vastgelegd in de printerlijst van de klant" + (' als standaardprinter' if st == 'standaard' else '') + '.')
    return {'key': key}


@api('prt.klant.weg')
def prt_klant_weg(c: Ctx, b: dict) -> dict:
    tid, key = _tid(c), str(b['key'])
    def wijzig(t):
        t = t or {}
        if not (t.get(key) or {}).get('manual'):
            raise ApiFout('Alleen zelf toegevoegde printers kunnen weg; zet een uitgelezen printer op Vervangen.')
        t.pop(key)
        return t
    _gedeeld_wijzig(KLANT, tid, wijzig)
    try:   # v2.161: ook uit de printergroepen
        from .h_printgroepen import printer_uit_groepen
        printer_uit_groepen(tid, key)
    except Exception as e:  # noqa: BLE001
        log.info('Weggehaalde printer uit groepen halen: %s', e)
    c.L(f"Printer {b.get('name') or key} uit de printerlijst van de klant gehaald.")
    return {}
