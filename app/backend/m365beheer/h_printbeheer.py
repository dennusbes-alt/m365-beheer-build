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
import json
import logging
import re
import threading
import time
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


def _component(naam_re: str) -> str:
    from .h_omgevingen import _componentenlijst
    for x in _componentenlijst():
        if re.search(naam_re, x['name'], re.I):
            return x['uid']
    return ''


def _datto_job(device_uid: str, naam: str, comp_re: str, comp_naam: str, var: dict) -> dict:
    from .h_omgevingen import _quickjob
    comp = _component(comp_re)
    if not comp:
        raise ApiFout(f"Het Datto-component '{comp_naam}' staat nog niet in de Datto ComStore. Maak het eenmalig aan met het script "
                      f"server/datto/{comp_naam.replace(' ', '-')}.ps1 (Components > New Component > PowerShell, naam precies '{comp_naam}').")
    return _quickjob(device_uid, naam, comp, var)


def _datto_resultaat(job_uid: str, device_uid: str) -> dict:
    from .h_omgevingen import _resultaat
    return _resultaat(job_uid, device_uid)


def _gedeeld(sleutel: str) -> dict:
    from .h_backup import GEDEELD
    try:
        return json.loads(GEDEELD.lees_raw(sleutel) or '{}')
    except Exception:  # noqa: BLE001
        return {}


def _gedeeld_zet(sleutel: str, tid: str, waarde) -> None:
    from .h_backup import GEDEELD
    alles = json.loads(GEDEELD.lees_raw(sleutel, 0) or '{}')   # vers lezen vóór schrijven
    alles[tid] = waarde
    GEDEELD.schrijf_raw(sleutel, json.dumps(alles))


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
        if r.get('ok') is not None or time.time() - job['start'] > 900:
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
                st = {**st, 'error': ('De controle gaf geen bruikbare uitvoer: ' + (r.get('output') or 'leeg')[-300:]) if r.get('ok') is not None else 'De controle duurde te lang (de server reageerde niet binnen 15 minuten).'}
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
    return {'upError': up_fout, 'printers': printers, 'problems': probl, 'server': server, 'serverState': srv, 'groups': groepen, 'license': ov.get('license'),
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
        srv = _server(c, _connectors(c))
        if not srv:
            raise ApiFout('Kies eerst de printserver.')
        uitleg = {'spooler': 'spooler herstarten', 'taken': 'vastgelopen taken weghalen', 'alletaken': 'alle taken weghalen', 'connector': 'connector herstarten', 'hervatten': 'printer hervatten'}[actie]
        j = _datto_job(srv['uid'], f"Printserver herstellen: {uitleg}{' - ' + str(b.get('printer')) if b.get('printer') else ''}", r'^printserver\s*herstel', 'Printserver herstellen',
                       {'Actie': actie, 'Printer': str(b.get('printer') or '')})
        c.L(f"Printserver {srv.get('name')}: {uitleg}{' (' + str(b.get('printer')) + ')' if b.get('printer') else ''} gestart via Datto.")
        return {'job': j['uid'], 'device': srv['uid']}
    raise ApiFout('Onbekende actie.')


@api('prt.job')
def prt_job(c: Ctx, b: dict) -> dict:
    r = _datto_resultaat(str(b['job']), str(b['device']))
    regels = [x.strip() for x in (r.get('output') or '').splitlines() if x.strip().startswith(('OK', 'FOUT'))]
    return {'done': r.get('ok') is not None, 'ok': r.get('ok') and not any(x.startswith('FOUT') for x in regels), 'text': '; '.join(regels) or (r.get('output') or '')[-300:]}


# ================================================================ groepen en uitrol
@api('prt.kandidaten')
def prt_kandidaten(c: Ctx, b: dict) -> dict:
    return {'items': sorted(_kandidaten(c, 'devices' if b.get('kind') == 'devices' else 'users'), key=lambda x: x['name'].lower())}


@api('prt.groep.leden')
def prt_groep_leden(c: Ctx, b: dict) -> dict:
    if b.get('add') or b.get('remove'):
        for oid in b.get('add') or []:
            _lid(c, str(b['id']), str(oid), True)
        for oid in b.get('remove') or []:
            _lid(c, str(b['id']), str(oid), False)
        c.L(f"Printergroep {b.get('name') or b['id']}: {len(b.get('add') or [])} erbij, {len(b.get('remove') or [])} eraf.")
    return {'members': _groep_leden(c, str(b['id']))}


@api('prt.groep.nieuw')
def prt_groep_nieuw(c: Ctx, b: dict) -> dict:
    naam = str(b.get('name') or '').strip()
    if not naam:
        raise ApiFout('Geef de groep een naam (bijv. Receptie of Magazijn).')
    if not naam.startswith(GROEP):
        naam = GROEP + naam
    soort = 'devices' if b.get('kind') == 'devices' else 'users'
    g = _groep_maken(c, naam[:120], soort)
    for oid in b.get('members') or []:
        _lid(c, g['id'], str(oid), True)
    c.L(f"Printergroep '{naam}' ({'apparaten' if soort == 'devices' else 'gebruikers'}) aangemaakt met {len(b.get('members') or [])} lid/leden.")
    return {'group': {**g, 'count': len(b.get('members') or [])}}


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
    g = next((x for x in st['groups'] if x['name'] == gnaam), None) or _groep_maken(c, gnaam, 'users')
    _lid(c, g['id'], m['userId'], True)
    huidig = [{'id': x['id'], 'kind': x['kind']} for x in p.get('rollout') or []]
    if g['id'] not in {x['id'] for x in huidig}:
        prt_uitrol_zet(c, {'printerKey': p['key'], 'groups': huidig + [{'id': g['id'], 'kind': 'users'}]})
    _sync(c, m['id'])
    c.L(f"Printer {p['name']}: {m.get('userDisplayName') or m.get('userPrincipalName')} (hoofdgebruiker van {naam}) in groep '{gnaam}', computer gesynchroniseerd.")
    return {'text': f"{m.get('userDisplayName') or 'De gebruiker'} krijgt {p['name']} via Intune (meestal binnen een kwartier, na opnieuw aanmelden)."}


# ================================================================ printers bij de computers (Datto, ook zonder Universal Print)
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


def samenvoegen(computers: dict, links: dict) -> list[dict]:
    """Pure functie: unieke printers over alle computers (zelfde share-pad of zelfde IP = dezelfde printer)."""
    per: dict = {}
    for pc, info in computers.items():
        for p in info.get('printers') or []:
            k = printer_sleutel(p, pc)
            x = per.setdefault(k, {'key': k, 'kind': p.get('kind'), 'names': {}, 'ip': p.get('ip') or '', 'path': p.get('path') or '', 'drivers': {}, 'computers': [], 'users': set(), 'defaultOn': 0, 'location': ''})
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
    uit = []
    for x in per.values():
        naam = max(x['names'].items(), key=lambda i: i[1])[0]
        drivers = sorted(({**d, 'versions': sorted(d['versions']), 'url': links.get(d['name'], '')} for d in x['drivers'].values()), key=lambda d: -d['count'])
        uit.append({**x, 'name': naam, 'names': list(x['names']), 'drivers': drivers, 'driver': drivers[0]['name'] if drivers else '', 'users': sorted(x['users']),
                    'installable': x['kind'] in ('ip', 'share') and (x['kind'] == 'share' or bool(drivers)), 'count': len(x['computers'])})
    return sorted(uit, key=lambda x: (not x['installable'], -x['count'], x['name'].lower()))


def _inv_verwerken(tid: str) -> dict:
    """Lopende uitleesjobs nalopen; klaar = in de gedeelde inventaris. tid = tenant-ID, of 'site:<uid>' voor een klant zonder Microsoft 365."""
    st = _gedeeld('printer-inventaris').get(tid) or {'computers': {}}
    jobs = dict((_JOBS.get(tid) or {}).get('inv') or {})
    if not jobs:
        return {**st, 'running': 0, 'total': 0}
    res = parallel({uid: (lambda j=j, uid=uid: _datto_resultaat(j['job'], uid)) for uid, j in jobs.items()})
    klaar, fouten = {}, dict(st.get('errors') or {})
    for uid, j in jobs.items():
        r = res.get(uid)
        if isinstance(r, Exception):
            continue
        if r.get('ok') is not None:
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
    return _inventaris(_tid(c), site)


def _inventaris(tid: str, site: dict) -> dict:
    st = _inv_verwerken(tid)
    links = {k: v for k, v in _gedeeld('printer-drivers').items() if v}
    comps = st.get('computers') or {}
    devs = []
    for d in _site_apparaten(site):
        i = comps.get(d['name']) or {}
        devs.append({'uid': d['uid'], 'name': d['name'], 'online': d.get('online'), 'read': i.get('at') or '', 'user': i.get('user') or '',
                     'printers': len(i.get('printers') or []), 'error': (st.get('errors') or {}).get(d['name'], '')})
    return {'site': site, 'at': st.get('at') or '', 'running': st.get('running', 0), 'total': st.get('total', 0),
            'printers': samenvoegen(comps, links), 'devices': devs,
            'computers': [{'name': n, 'at': i.get('at'), 'user': i.get('user') or '', 'printers': [printer_sleutel(p, n) for p in i.get('printers') or []]} for n, i in sorted(comps.items())]}


@api('prt.inventaris.start')
def prt_inventaris_start(c: Ctx, b: dict) -> dict:
    site = _site(c)
    if not site:
        raise ApiFout('Kies eerst de Datto-site van deze klant.')
    gestart = _inv_start(_tid(c), site, b.get('devices'))
    c.L(f"Printers uitlezen op {gestart} computer(s) van {site.get('name')} (Datto, alleen lezen).")
    return {'started': gestart, 'offline': len(_site_apparaten(site)) - len([d for d in _site_apparaten(site) if d.get('online')])}


def _inv_start(tid: str, site: dict, alleen: list | None = None) -> int:
    devs = [d for d in _site_apparaten(site) if d.get('online') and (not alleen or d['uid'] in alleen)]
    if not devs:
        raise ApiFout('Er staat nu geen enkele computer van deze klant online in Datto RMM.')
    gestart = 0
    for d in devs[:150]:
        if d['uid'] in ((_JOBS.get(tid) or {}).get('inv') or {}):
            continue
        j = _datto_job(d['uid'], f"Printers inventaris (alleen lezen) - {d['name']}", r'^printers?\s*inventaris', 'Printers inventaris', {})
        with _lock:
            t = _JOBS.setdefault(tid, {})
            t.setdefault('inv', {})[d['uid']] = {'job': j['uid'], 'name': d['name'], 'start': time.time()}
            t['invTotal'] = len(t['inv'])
        gestart += 1
    return gestart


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
    return _installeer(c, dev, inv, b.get('printers') or [])


def _te_installeren(inv: dict, keys: list) -> list[dict]:
    per = {p['key']: p for p in inv['printers']}
    lijst = []
    for k in keys:
        p = per.get(k)
        if not p or not p['installable']:
            continue
        d = p['drivers'][0] if p['drivers'] else {}
        lijst.append({'name': p['name'], 'kind': p['kind'], 'ip': p['ip'], 'path': p['path'], 'driver': d.get('name') or '', 'driverUrl': d.get('url') or ''})
    return lijst


def _installeer(c: Ctx, dev: dict, inv: dict, keys: list) -> dict:
    lijst = _te_installeren(inv, keys)
    if not lijst:
        raise ApiFout('Kies minstens een printer die te installeren is (netwerkprinter of printer van een printserver).')
    var = base64.b64encode(json.dumps(lijst).encode('utf-8')).decode()
    j = _datto_job(dev['uid'], f"Printer installeren: {len(lijst)} printer(s) op {dev['name']}", r'^printer\s*installeren', 'Printer installeren', {'Printers': var})
    c.L(f"Printers op {dev['name']} zetten via Datto: {', '.join(x['name'] for x in lijst)}.")
    return {'job': j['uid'], 'device': dev['uid'], 'text': f"{len(lijst)} printer(s) worden op {dev['name']} gezet."}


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
    jobs, fouten = [], []
    for d, mist in plan['doen'][:150]:
        lijst = _te_installeren(inv, mist)
        try:
            var = base64.b64encode(json.dumps(lijst).encode('utf-8')).decode()
            j = _datto_job(d['uid'], f"Printer installeren: {len(lijst)} printer(s) op {d['name']}", r'^printer\s*installeren', 'Printer installeren', {'Printers': var})
            jobs.append({'job': j['uid'], 'device': d['uid'], 'name': d['name']})
        except ApiFout as e:
            if not jobs and 'ComStore' in str(e):
                raise
            fouten.append(f"{d['name']}: {e}")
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


@api('rmm.printers')
def rmm_printers(c: Ctx, b: dict) -> dict:
    """Printers van het bedrijf van dit apparaat (uit de uitgelezen computers) en welke er al op dit apparaat staan."""
    d, site, tid = _apparaat_ctx(c, b['uid'])
    inv = _inventaris(tid, site)
    heeft = set(next((x['printers'] for x in inv['computers'] if x['name'] == d['name']), []))
    gelezen = next((x['at'] for x in inv['computers'] if x['name'] == d['name']), '')
    printers = [{'key': p['key'], 'name': p['name'], 'kind': p['kind'], 'ip': p['ip'], 'path': p['path'], 'count': p['count'], 'has': p['key'] in heeft,
                 'noLink': p['kind'] == 'ip' and bool(p['drivers']) and not p['drivers'][0].get('url')} for p in inv['printers'] if p['installable']]
    return {'site': site, 'at': inv.get('at') or '', 'running': inv.get('running', 0), 'total': inv.get('total', 0), 'read': gelezen,
            'computers': len([x for x in inv['computers'] if x['printers']]), 'online': bool(d.get('online')), 'windows': 'windows' in str(d.get('os') or '').lower(),
            'printers': printers}


@api('rmm.printers.uitlezen')
def rmm_printers_uitlezen(c: Ctx, b: dict) -> dict:
    """Alle online computers van dit bedrijf uitlezen (alleen lezen), zodat de app weet welke printers er zijn."""
    d, site, tid = _apparaat_ctx(c, b['uid'])
    n = _inv_start(tid, site, None)
    c.L(f"Printers uitlezen op {n} computer(s) van {site['name']} (Datto, alleen lezen), vanuit apparaat {d['name']}.")
    return {'started': n}


@api('rmm.printers.installeer')
def rmm_printers_installeer(c: Ctx, b: dict) -> dict:
    d, site, tid = _apparaat_ctx(c, b['uid'])
    if not d.get('online'):
        raise ApiFout(f"{d['name']} staat offline in Datto RMM.")
    return _installeer(c, {'uid': d['uid'], 'name': d['name']}, _inventaris(tid, site), b.get('printers') or [])
