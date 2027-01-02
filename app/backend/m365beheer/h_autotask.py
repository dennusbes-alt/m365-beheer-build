"""Autotask PSA: automatische werkregistratie (tickets, notities en tijd) voor acties in de app.

Zo werkt het:
- Per klant kies je in de ticketbalk: een bestaand ticket koppelen, automatisch een nieuw ticket, of niet registreren.
- Alleen echte, geslaagde wijzigingen tellen (nooit opvragen/rondklikken). Elke actie krijgt een realistische tijd uit
  `MINUTEN` (niet de kloktijd), en de beschrijving komt uit de activiteitregels van de actie zelf.
- Boeken = één notitie met alle acties + één tijdregel (afgerond) op naam van de medewerker, bij de juiste klant.
  Dat gebeurt bij het wisselen van klant, na een tijd zonder activiteit, of direct met "Nu boeken".
- Back-upcontrole: per medewerker per dag één intern ticket met een notitie en tijd per afvinkronde.

Autotask REST: zone via webservices.autotask.net/atservicesrest/v1.0/zoneInformation?user=..., headers Username, Secret,
APIIntegrationcode. Koppeling en instellingen staan gedeeld (verborgen SharePoint-lijst Justdata, zie h_backup.GEDEELD).
"""
from __future__ import annotations

from .clients import Draden as ThreadPoolExecutor

import contextlib
import json
import logging
import math
import re
import threading
from types import SimpleNamespace
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .rechten import eis_autotask, is_directie, is_justdata
from .h_backup import GEDEELD, _zet_auth, _AUTH

log = logging.getLogger('m365beheer')
ZONE = 'https://webservices.autotask.net/atservicesrest/v1.0/zoneInformation'

# Realistische tijd per actie (minuten). Alleen wijzigingen; opvragen telt nooit. Onbekende wijzigingen: STANDAARD.
MINUTEN: dict[str, tuple[str, int]] = {
    'user.create': ('Nieuwe gebruiker aangemaakt', 10), 'users.bulkcreate': ('Gebruikers aangemaakt (bulk)', 15),
    'user.rollen.zet': ('Beheerdersrollen gewijzigd', 5), 'user.update': ('Gebruikersgegevens gewijzigd', 3), 'user.block': ('Aanmelden geblokkeerd/toegestaan', 2),
    'user.license': ('Licenties gewijzigd', 3), 'users.bulklicense': ('Licenties gewijzigd (bulk)', 5),
    'user.password': ('Wachtwoord opnieuw ingesteld', 3), 'users.bulkpassword': ('Wachtwoorden opnieuw ingesteld (bulk)', 5),
    'user.revoke': ('Sessies afgemeld', 2), 'user.mfareset': ('MFA opnieuw ingesteld', 5), 'user.alias': ('E-mailalias gewijzigd', 3),
    'user.restore': ('Verwijderde gebruiker teruggehaald', 5), 'user.guest': ('Gast uitgenodigd', 3), 'user.manager.set': ('Leidinggevende gewijzigd', 2),
    'user.tap': ('Tijdelijke toegangspas gemaakt', 3), 'mbx.mobile.actie': ('Mobiel apparaat van postvak afgehandeld', 3), 'blok.afzender.vrij': ('Geblokkeerde afzender vrijgegeven', 5),
    'tabl.nieuw': ('Afzender, webadres of bestand geblokkeerd/toegestaan', 3), 'tabl.weg': ('Regel Toestaan/blokkeren verwijderd', 2), 'dev.actie': ('Apparaatactie uitgevoerd (Intune)', 5),
    'dev.filevault': ('FileVault-herstelsleutel opgevraagd', 2), 'group.owner': ('Eigenaar van groep gewijzigd', 2), 'group.extern': ('E-mail van buiten naar distributielijst ingesteld', 2),
    'ruimte.nieuw': ('Vergaderruimte of apparatuur aangemaakt', 5), 'ruimte.zet': ('Instellingen vergaderruimte gewijzigd', 3),
    'user.delete': ('Gebruiker verwijderd', 3), 'users.bulkdelete': ('Gebruikers verwijderd (bulk)', 5), 'offboard': ('Medewerker uit dienst gemeld', 20),
    'inactive.delete': ('Inactieve gebruikers opgeruimd', 5), 'user.onedrive': ('OneDrive ingericht', 3), 'users.bulkonedrive': ('OneDrive ingericht (bulk)', 5),
    'group.add': ('Lid/rechten toegevoegd', 2), 'group.remove': ('Lid/rechten verwijderd', 2), 'group.create': ('Groep/postvak aangemaakt', 5), 'group.rename': ('Naam groep/postvak gewijzigd', 2),
    'group.delete': ('Groep/postvak verwijderd', 3), 'group.deletemany': ('Groepen verwijderd', 5), 'shared.member.set': ('Postvakrechten gewijzigd', 3),
    'cal.set': ('Agendarechten ingesteld', 3), 'cal.remove': ('Agendarechten verwijderd', 2),
    'ar.set': ('Automatisch antwoord ingesteld', 3), 'fwd.set': ('Doorsturen ingesteld', 3), 'cu.forward.off': ('Doorsturen uitgezet', 2),
    'ret.mailbox.set': ('Archief/retentie per postvak ingesteld', 3), 'ret.policy.save': ('Retentiebeleid aangepast', 5),
    'ret.policy.delete': ('Retentiebeleid verwijderd', 3), 'ret.tag.save': ('Retentietag aangepast', 5), 'ret.tag.delete': ('Retentietag verwijderd', 3),
    'dom.add': ('Domein toegevoegd', 10), 'dom.verify': ('Domein geverifieerd', 5), 'dom.default': ('Standaarddomein gewijzigd', 3),
    'dom.exotype': ('Exchange-domeintype gewijzigd', 3), 'dom.delete': ('Domein verwijderd', 5),
    'dkim.create': ('DKIM ingericht', 5), 'dkim.set': ('DKIM aan/uit gezet', 3), 'dkim.rotate': ('DKIM-sleutel vernieuwd', 3),
    'ss.apply': ('Beveiligingsmaatregel toegepast (Secure Score)', 5), 'rd.apply': ('Beveiligingsmaatregel toegepast (compliance)', 5), 'cstd.zet': ('Microsoft 365 ingericht volgens NEN 7510 / NIS2', 15), 'cstd.aanzetten': ('Voorwaardelijke toegang aangezet', 5),
    'rd.nen.pdf': ('NEN 7510-rapport opgesteld', 10), 'ir.nulmeting': ('Nulmeting vastgelegd (PDF)', 10), 'ir.rapport': ('Voortgangsrapport opgesteld (PDF)', 10), 'th.opslaan': ('Tenanthardening: keuzes vastgelegd', 2), 'th.nulmeting': ('Tenanthardening: nulmeting vastgelegd (PDF)', 10), 'th.ontwerp': ('Tenanthardening: ontwerp opgesteld (PDF)', 15), 'th.inrichten': ('Tenanthardening: ingericht', 30), 'th.ca.aan': ('Voorwaardelijke toegang aangezet', 5), 'th.hand': ('Tenanthardening: handmatige stap afgevinkt', 5), 'th.oplevering': ('Tenanthardening: opleverdocument opgesteld (PDF)', 15), 'th.eindrapport': ('Tenanthardening: eindrapport opgesteld (PDF)', 10), 'cd.cleanup': ('Apparaten opgeschoond', 5),
    'dev.sync': ('Apparaat gesynchroniseerd', 2), 'dev.restart': ('Apparaat herstart', 2), 'dev.wipe': ('Apparaat gewist', 5),
    'dev.retire': ('Apparaat buiten gebruik gesteld', 5), 'dev.delete': ('Apparaat verwijderd', 3), 'dev.deletemany': ('Apparaten verwijderd (meerdere)', 5), 'dev.restartmany': ('Apparaten herstart (meerdere)', 3), 'dev.apreset': ('Autopilot Reset gestart', 5),
    'dev.group': ('Apparaatgroep gewijzigd', 2), 'ap.sync': ('Autopilot gesynchroniseerd', 2), 'ap.delete': ('Autopilot-apparaat verwijderd', 3),
    'ap.tag': ('Autopilot group tag gewijzigd', 2),
    'ca.save': ('Beleid voor voorwaardelijke toegang ingesteld', 10), 'ca.state': ('Beleid voor voorwaardelijke toegang aan/uit gezet', 3),
    'ca.delete': ('Beleid voor voorwaardelijke toegang verwijderd', 3), 'ca.loc.save': ('Benoemde locatie ingesteld', 5), 'ca.loc.delete': ('Benoemde locatie verwijderd', 2),
    'in.profile.assign': ('Intune-configuratieprofiel toegewezen', 5), 'in.profile.delete': ('Intune-configuratieprofiel verwijderd', 3),
    'std.scherm': ('Inrichtingsscherm voor nieuwe computers ingesteld', 5), 'mstd.zet': ('Macs ingericht volgens de standaard', 15), 'mstd.cert.csr': ('Apple-certificaat aangevraagd', 5), 'mstd.cert.zet': ('Apple-certificaat ingesteld', 10),
    'mstd.ade.start': ('Koppeling met Apple Business klaargezet', 5), 'mstd.ade.token': ('Apple Business gekoppeld', 10), 'mstd.ade.sync': ('Macs opgehaald uit Apple Business', 2), 'mstd.serie': ('Macs aangemeld als zakelijk', 5), 'mstd.zakelijk': ('Macs zakelijk gemaakt', 5),
    'std.teams.zet': ('Teams-mappen in Verkenner ingericht', 20), 'std.zet': ('Intune ingericht volgens de standaard', 15), 'std.terug': ('Intune-onderdeel teruggezet', 5), 'std.hernoem': ('Computers een andere naam gegeven', 10), 'std.sleutels': ('BitLocker-sleutels opnieuw opgeslagen', 5),
    'in.app.add': ('App toegevoegd aan Intune', 10), 'in.app.assign': ('Intune-app toegewezen', 5), 'in.app.delete': ('Intune-app verwijderd', 3),
    'in.whfb.set': ('Windows Hello for Business ingesteld', 10), 'in.esp.set': ('Inschrijvingsstatuspagina ingesteld', 5),
    'in.restrict.set': ('Inschrijvingsbeperking gewijzigd', 5), 'in.limit.set': ('Apparaatlimiet gewijzigd', 2), 'in.mdm.set': ('Automatische Windows-inschrijving ingesteld', 5),
    'tablet.app.erbij': ('App uit Google Play toegevoegd aan Intune', 3), 'tablet.zet': ('Android-tablets ingericht', 15), 'tablet.beeld.zet': ('Achtergrond voor tablets geplaatst', 2), 'tablet.herstel': ('Android-tablets hersteld', 5), 'tablet.weg': ('Set Android-tablets verwijderd', 3),
    'in.android.create': ('Android-inschrijvingsprofiel aangemaakt', 10), 'in.android.token': ('Android-inschrijvingstoken vernieuwd/ingetrokken', 3),
    'in.android.delete': ('Android-inschrijvingsprofiel verwijderd', 3),
    'spm.grant': ('SharePoint-maptoegang gegeven', 3), 'spm.revoke': ('SharePoint-maptoegang weggehaald', 2),
    'spm.inherit': ('SharePoint-mapmachtigingen hersteld', 2), 'spm.zoals': ('SharePoint-maptoegang gekopieerd van collega', 10), 'spm.onboard': ('SharePoint-maptoegang nieuwe medewerker ingericht', 5), 'sp.sharing.set': ('SharePoint-deelinstelling gewijzigd', 3),
    'auth.methods.set': ('Authenticatiemethoden gewijzigd', 5), 'auth.sspr': ('Wachtwoordherstel ingesteld', 3),
    'brand.set': ('Huisstijl aanmeldpagina aangepast', 10), 'brand.image': ('Afbeelding aanmeldpagina geplaatst', 5),
    'auto.start': ('Automatiseringsproces uitgevoerd', 5),
}
STANDAARD = ('Wijziging uitgevoerd', 2)
# Nooit registreren: app-instellingen, inloggen, koppelingen, administratie, back-up en Autotask zelf
NIET = re.compile(r'^(po\.|lt\.|afw\.|ctl\.|kwc\.|bl\.|un\.|wu\.|pf\.|dt\.|ob\.|ik\.|mw\.|ak\.|wm\.|con\.|dc\.|sla\.|auth\.(login|logout|status)|tenant\.|prefs\.|open\.url|customers|gdap\.|adm\.|bk\.|at\.|dm\.|mg\.|sd\.|ig\.|adv\.|fa\.|ts\.|sa\.|pr\.|rmm\.|vr\.|sc\.|kennis\.|doc\.|lijst\.|mail\.|spm\.klant|spm\.app\.(status|start|stop)|lic\.|meld\.|omg\.|tl\.|app\.mail\.|bd\.|dash\.|kd\.|edr\.|siem\.|dw\.|bp\.|px\.|ks\.|abo\.|cap\.|oa\.|koppel\.|zk\.|tel\.|tg\.|mark\.|toegang\.|update\.|job\.|auto\.(opslaan|verwijderen)|ping)')

STANDAARD_INSTELLINGEN = {
    'modus': 'vragen',          # vragen | auto | skip: wat de ticketbalk standaard doet bij de eerste actie bij een klant
    'autoBoeken': True, 'inactiefMin': 20,
    'status': None, 'statusKlaar': None, 'sluitAuto': True, 'priority': None, 'queueID': None, 'issueType': None,
    'subIssueType': None, 'source': None, 'ticketCategory': None, 'billingCodeID': None, 'noteType': None, 'publish': None,
    'internCompanyID': 0, 'backupMinPerKlant': 2, 'backupBillingCodeID': None,
    'tweedeLijn': [],           # Autotask-resource-id's van de tweede lijn (Servicedesk > eerste lijn: suggesties om tickets over te nemen)
}


# ---------------------------------------------------------------- Autotask-client
# Autotask staat 3 gelijktijdige verzoeken toe PER soort gegeven (Tickets, Contacts, ...) en per integratiecode; collega's delen die code.
# De app gebruikt er hooguit 2 per soort (achtergrondwerk 1), en in totaal hooguit 12. Verschillende soorten wachten niet op elkaar.
AT_TOTAAL = threading.BoundedSemaphore(12)
_AT_SLOTEN: dict = {}
_at_sl = threading.Lock()


def _at_slot(pad: str, achter: bool) -> threading.BoundedSemaphore:
    p = pad.split('/v1.0/')[-1] if pad.startswith('http') else pad
    k = (p.strip('/').split('/')[0].split('?')[0].lower(), achter)
    with _at_sl:
        return _AT_SLOTEN.setdefault(k, threading.BoundedSemaphore(1 if achter else 2))


# Uurlimiet: 10.000 aanvragen per uur voor alle collega's samen; vanaf 50% vertraagt Autotask elke aanvraag met 0,5 s, vanaf 75% met 1 s.
DRUK = {'pct': 0.0, 't': 0.0, 'n': 0}


def druk_meten(at) -> float:
    """Hoeveel van de uurlimiet is gebruikt (0-100), hooguit eens per 5 minuten opgevraagd. Druk = de app ververst zelf minder vaak."""
    if time.time() - DRUK['t'] < 300:
        return DRUK['pct']
    DRUK['t'] = time.time()
    try:
        r = at.req('GET', 'ThresholdInformation')
        tot, nu = float(r.get('externalRequestThreshold') or 10000), float(r.get('currentTimeframeRequestCount') or 0)
        DRUK['pct'] = round(100 * nu / max(1, tot), 1)
        log.info('Autotask-verbruik: %.0f van %.0f aanvragen dit uur (%.0f%%); deze app sinds de vorige meting: %d', nu, tot, DRUK['pct'], DRUK['n'])
        DRUK['n'] = 0
    except Exception as e:  # noqa: BLE001
        log.info('Autotask-verbruik niet te meten: %s', str(e)[:120])
    return DRUK['pct']


TERUGKEREND = re.compile(r'recurring service contract', re.I)


class MogelijkVerwerkt(ApiFout):
    """Autotask gaf na een wijziging geen (bruikbaar) antwoord: die kan dus al zijn doorgevoerd. Nooit vanzelf opnieuw doen."""


def _nooit_verstuurd(e: Exception) -> bool:
    """De verbinding is niet eens tot stand gekomen: er is niets verwerkt, dus opnieuw proberen kan geen kwaad."""
    if isinstance(e, requests.exceptions.ConnectTimeout):
        return True
    oorzaak = getattr(e.args[0], 'reason', None) if e.args else None
    return type(oorzaak).__name__ in ('NewConnectionError', 'NameResolutionError', 'ConnectTimeoutError')


class Autotask:
    def __init__(self, gebruiker: str, geheim: str, code: str) -> None:
        self.h = {'Username': gebruiker, 'Secret': geheim, 'APIIntegrationcode': code, 'Content-Type': 'application/json', 'Accept': 'application/json'}
        self.s = requests.Session()
        self.s.mount('https://', requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=16))
        r = self.s.get(ZONE, params={'user': gebruiker}, timeout=30)
        if r.status_code >= 400 or not r.content:
            raise ApiFout(f'Autotask-zone niet gevonden voor deze API-gebruiker ({r.status_code}).')
        url = (r.json() or {}).get('url') or ''
        if not url:
            raise ApiFout('Autotask kent deze API-gebruiker niet (controleer de gebruikersnaam).')
        self.base = url.rstrip('/') + '/v1.0/'
        self.web = ((r.json() or {}).get('webUrl') or '').rstrip('/')   # voor links naar tickets in de webinterface
        self.picklist_cache: dict[str, dict] = {}
        self._pl_locks: dict[str, threading.Lock] = {}

    def req(self, methode: str, pad: str, body: Any = None) -> Any:
        if methode == 'POST' and VOOR_POST and isinstance(body, dict) and '/' not in pad.strip('/'):
            for haak in VOOR_POST:   # bijv. elk nieuw contract krijgt de standaard-SLA (h_sla)
                body = haak(self, pad.strip('/'), body)
        url = pad if pad.startswith('http') else self.base + pad.lstrip('/')
        lezen = methode == 'GET' or (methode == 'POST' and '/query' in url)
        for poging in range(5):
            try:
                from .clients import is_achtergrond
                achter_, t0 = is_achtergrond(), time.perf_counter()
                with (_at_slot(pad, True) if achter_ else contextlib.nullcontext()):
                    with _at_slot(pad, False):
                        with AT_TOTAAL:
                            t1 = time.perf_counter()
                            r = self.s.request(methode, url, json=body, headers=self.h, timeout=60)
                DRUK['n'] += 1
                t2 = time.perf_counter()
                if t2 - t0 > 1.5:
                    log.info('Traag: Autotask %s %s %d ms (waarvan %d ms gewacht)%s', methode, pad.split('/v1.0/')[-1][:50], (t2 - t0) * 1000, (t1 - t0) * 1000, ' [achtergrond]' if achter_ else '')
            except requests.exceptions.RequestException as e:
                if not lezen and not _nooit_verstuurd(e):   # een wijziging kan al verwerkt zijn: nooit herhalen
                    return self._geen_antwoord(methode, pad, body, type(e).__name__)
                if poging == 4:
                    raise ApiFout(f'Autotask niet bereikbaar: {type(e).__name__}') from None
                time.sleep(0.5 * (poging + 1))
                continue
            if poging < 4 and (r.status_code == 429 or (r.status_code >= 500 and 'threshold' in r.text[:500].lower())):
                time.sleep(0.4 * (poging + 1))   # drempel overschreden: even wachten en opnieuw
                continue
            # v2.110.4: tijdelijke storing van Autotask (bijv. 503 'Service Unavailable - Zero size object' van de voorkant van Autotask):
            # alleen bij lezen (GET of een query) opnieuw proberen; een wijziging nooit, die zou dubbel kunnen worden uitgevoerd
            if poging < 3 and r.status_code in (502, 503, 504) and lezen:
                log.info('Autotask %s %s gaf %s; opnieuw (poging %d)', methode, pad.split('/v1.0/')[-1][:50], r.status_code, poging + 2)
                time.sleep(1.0 * (poging + 1))
                continue
            break
        if r.status_code == 401:
            raise ApiFout('Autotask weigert de aanmelding (401). Controleer gebruikersnaam, secret en integratiecode.', 401)
        try:
            j = r.json() if r.content else {}
        except ValueError:
            j = {}
        if r.status_code in (502, 503, 504) and not lezen:
            return self._geen_antwoord(methode, pad, body, str(r.status_code), r.status_code)
        if r.status_code >= 400:
            fouten = j.get('errors') if isinstance(j, dict) else None
            tekst = '; '.join(dict.fromkeys(map(str, fouten))) if fouten else f'{r.status_code} {r.text[:200]}'
            if pad == 'TimeEntries' and methode in ('POST', 'PATCH') and isinstance(body, dict) and 'contractID' in body and TERUGKEREND.search(tekst):
                return self._tijd_zonder_contract(methode, body, tekst)
            raise ApiFout('Autotask: ' + tekst, r.status_code)
        if methode == 'PATCH' and pad == 'Tickets' and isinstance(body, dict) and body.get('status') is not None and body.get('id'):
            for haak in NA_STATUS:   # bijv. service calls afronden als het ticket is afgerond
                try:
                    haak(self, body['id'], body['status'], body)
                except Exception as e:  # noqa: BLE001
                    log.info('Na statuswijziging ticket %s: %s', body.get('id'), e)
        return j

    def _geen_antwoord(self, methode: str, pad: str, body: Any, wat: str, status: int = 0) -> Any:
        """Na een wijziging zonder antwoord: staat de tijdregel of het ticket er toch, dan is het gewoon gelukt. Anders een duidelijke melding."""
        log.info('Autotask %s %s: geen antwoord (%s)', methode, pad.split('/v1.0/')[-1][:50], wat)
        try:
            if methode == 'POST' and pad.strip('/') == 'TimeEntries' and body.get('startDateTime') and (body.get('ticketID') or body.get('taskID')):
                velden = ['ticketID' if body.get('ticketID') else 'taskID', 'resourceID', 'startDateTime', 'hoursWorked']
                al = self.query('TimeEntries', [{'op': 'eq', 'field': v, 'value': body.get(v)} for v in velden], ['id'], 5, 5)
            elif methode == 'POST' and pad.strip('/') == 'Tickets':
                al = self.query('Tickets', [{'op': 'eq', 'field': v, 'value': body.get(v)} for v in ('companyID', 'title')]
                                + [{'op': 'gte', 'field': 'createDate', 'value': _iso(datetime.now(timezone.utc) - timedelta(minutes=3))}], ['id'], 5, 5)
            else:
                al = []
        except ApiFout:
            al = []
        if len(al) == 1:
            log.info('Autotask %s %s: toch verwerkt (%s)', methode, pad, al[0]['id'])
            return {'itemId': al[0]['id']}
        raise MogelijkVerwerkt(f'Autotask gaf geen antwoord ({wat}). Misschien is het wel verwerkt: kijk dit eerst na in Autotask voordat je het opnieuw doet.', status)

    def _tijd_zonder_contract(self, methode: str, body: dict, tekst: str) -> Any:
        """Autotask weigert contractID op een tijdregel van een terugkerend servicecontract (Full Service) met 'This time entry is for a
        recurring Service Contract...'. Het ticket staat al op dat contract, dus Autotask zet het zelf: opnieuw zonder contractID.
        Eerst controleren of de regel toch is aangemaakt (nooit dubbel boeken)."""
        log.info('Tijdregel: Autotask weigert contractID %s (terugkerend servicecontract); opnieuw zonder contract', body.get('contractID'))
        if methode == 'POST' and body.get('startDateTime') and (body.get('ticketID') or body.get('taskID')):
            veld = 'ticketID' if body.get('ticketID') else 'taskID'
            try:
                al = self.query('TimeEntries', [{'op': 'eq', 'field': veld, 'value': body[veld]}, {'op': 'eq', 'field': 'resourceID', 'value': body.get('resourceID')},
                                               {'op': 'eq', 'field': 'startDateTime', 'value': body['startDateTime']}], ['id'], 5, 5)
            except ApiFout:
                al = []
            if al:
                return {'itemId': al[0]['id']}
        rest = {k: v for k, v in body.items() if k != 'contractID'}
        if methode == 'PATCH' and len(rest) <= 1:
            return {'itemId': body.get('id')}
        return self.req(methode, 'TimeEntries', rest)

    def query(self, entiteit: str, filters: list, velden: list | None = None, max_: int = 500, limiet: int = 2000) -> list[dict]:
        body: dict = {'filter': filters, 'MaxRecords': min(max_, 500)}
        if velden:
            body['IncludeFields'] = velden
        uit, url, gezien, dubbel = [], f'{entiteit}/query', set(), 0
        while url and len(uit) < limiet:
            j = self.req('POST', url, body)
            nieuw = 0
            for x in j.get('items') or []:   # een volgende pagina mag nooit regels dubbel opleveren (gaf o.a. 1000+ uur per week)
                i = x.get('id')
                if i is not None:
                    if i in gezien:
                        dubbel += 1
                        continue
                    gezien.add(i)
                uit.append(x)
                nieuw += 1
            url = (j.get('pageDetails') or {}).get('nextPageUrl')
            if len(uit) >= max_ or (j.get('items') and not nieuw):   # pagina met alleen bekende regels: stoppen (geen eindeloze lus)
                break
        if dubbel:
            log.warning('Autotask %s: %d dubbele regels uit de paginering weggelaten', entiteit, dubbel)
        return uit

    def picklists(self, entiteit: str) -> dict:
        if entiteit in self.picklist_cache:
            return self.picklist_cache[entiteit]
        with self._pl_locks.setdefault(entiteit, threading.Lock()):   # gelijktijdige verzoeken wachten op één opvraging
            return self._picklists(entiteit)

    def _picklists(self, entiteit: str) -> dict:
        if entiteit not in self.picklist_cache:
            velden = self.req('GET', f'{entiteit}/entityInformation/fields').get('fields') or []
            self.picklist_cache[entiteit] = {f['name']: [{'value': p.get('value'), 'label': p.get('label'), 'default': bool(p.get('isDefaultValue')),
                                                           'parent': p.get('parentValue')}
                                                          for p in (f.get('picklistValues') or []) if p.get('isActive', True)]
                                             for f in velden if f.get('isPickList')}
        return self.picklist_cache[entiteit]


_AT: dict = {}
_at_lock = threading.Lock()
NA_STATUS: list = []
VOOR_POST: list = []   # haken (at, entiteit, body) -> body vóór een POST op een hoofdentiteit (h_sla: standaard-SLA op nieuwe contracten)


def _heeft_bedrijf(b: dict) -> bool:
    """companyId 0 is het interne bedrijf (bijv. Justdata zelf) en dus wel een bedrijf; alleen leeg/None is geen bedrijf."""
    return b.get('companyId') not in (None, '')   # haken na PATCH Tickets met een status (h_servicecall)


def _sleutel() -> tuple[str, str, str] | None:
    w = GEDEELD.lees('autotask')
    if not w:
        return None
    try:
        d = json.loads(w[1])
        return w[0], d['secret'], d['code']
    except (ValueError, KeyError, TypeError):
        return None


def _at() -> Autotask:
    sl = _sleutel()
    if not sl:
        if GEDEELD.fout:   # de koppeling bestaat wel, maar dit account kan de gedeelde koppelingen niet lezen
            raise ApiFout(GEDEELD.fout)
        raise ApiFout('Autotask is nog niet gekoppeld (startscherm > Instellingen > Autotask).')
    with _at_lock:
        if _AT.get('sl') != sl:
            _AT.update(sl=sl, client=Autotask(*sl), me={})
        return _AT['client']


def _instellingen() -> dict:
    w = GEDEELD.lees_raw('autotask-instellingen')
    try:
        return {**STANDAARD_INSTELLINGEN, **(json.loads(w) if w else {})}
    except ValueError:
        return dict(STANDAARD_INSTELLINGEN)


def _klanten() -> dict:
    w = GEDEELD.lees_raw('autotask-klanten')
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def _l1_queue():
    """Nieuwe tickets uit de app landen in de servicedesk-queue (L1), tenzij in de instellingen een andere queue staat."""
    try:
        from .h_sdniveau import inrichting
        return inrichting().get('l1Queue')
    except (ValueError, ApiFout):
        return None


def _medewerkers() -> dict:
    w = GEDEELD.lees_raw('autotask-medewerkers', 120)
    try:
        return json.loads(w) if w else {}
    except ValueError:
        return {}


def _ik(at: Autotask) -> dict:
    """De Autotask-medewerker (resource) van wie de app gebruikt: eerst de koppeling uit het tabblad Autotask
    (bijv. meerdere logins op één gedeelde servicedesk-medewerker), anders op e-mailadres. Met zijn standaard servicedeskrol."""
    a = _AUTH.get('auth')
    mail = str(((a.account or {}) if a else {}).get('username') or '').lower()
    if _AT.get('me', {}).get('mail') == mail and _AT['me'].get('id') and time.time() - _AT['me'].get('t', 0) < 3600:
        return _AT['me']
    if not mail:
        raise ApiFout('Niet aangemeld.')
    # Snel starten (v2.108): wie je in Autotask bent verandert bijna nooit, maar uitzoeken kost 3-4 Autotask-vragen (5-7 s na het
    # inloggen, Mijn dag en Servicedesk wachtten daarop). Bekend van de vorige keer (max. 7 dagen) = direct, en op de achtergrond controleren.
    from . import lokaal
    bekend = (lokaal.lees(_IK_BESTAND, {}) or {}).get(mail)
    if isinstance(bekend, dict) and bekend.get('id') and bekend.get('v') == 3 and time.time() - float(bekend.get('t') or 0) < 7 * 86400:
        with _ik_lock:
            if not (_AT.get('me', {}).get('mail') == mail and _AT['me'].get('id')):
                _AT['me'] = {**bekend, 'mail': mail, 't': time.time()}
                threading.Thread(target=achtergrond_fn(_ik_controleren), args=(mail,), daemon=True, name='ik-controle').start()
        return _AT['me']
    with _ik_lock:   # nooit dubbel tegelijk uitzoeken (Mijn dag, Servicedesk en het opwarmen vragen het tegelijk)
        if _AT.get('me', {}).get('mail') == mail and _AT['me'].get('id') and time.time() - _AT['me'].get('t', 0) < 3600:
            return _AT['me']
        return _ik_ophalen(at, a, mail)


_IK_BESTAND = 'autotask-medewerker.json'
_NAMENS: dict = {}


def ik_namens(at: Autotask) -> dict:
    """v2.125.1: wie in Autotask een handeling doet (goedkeuren, leverancier/inkooporder, ticket hervatten). Eigen resource als die er
    is; heeft de ingelogde geen Autotask-account (de administratie), dan namens de directie: een actieve resource waarvan het
    e-mailadres in FACTURATIE staat (app-beheerder eerst). 'name' blijft altijd de naam van wie ingelogd is."""
    try:
        return _ik(at)
    except ApiFout:
        pass
    a = _AUTH.get('auth')
    acc = (a.account or {}) if a else {}
    naam = str(getattr(a, 'naam', '') or acc.get('name') or acc.get('username') or '').split('|')[0].strip()
    if not _NAMENS.get('id') or time.time() - _NAMENS.get('t', 0) > 3600:
        import hashlib
        from .rechten import BEHEERDERS, FACTURATIE
        res = at.query('Resources', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'firstName', 'lastName', 'email'], 500)
        h = {r['id']: hashlib.sha256(str(r.get('email') or '').strip().lower().encode('utf-8')).hexdigest() for r in res}
        kies = [r for r in res if h[r['id']] in BEHEERDERS] + [r for r in res if h[r['id']] in FACTURATIE]
        if not kies:
            raise ApiFout('Geen Autotask-medewerker gevonden om dit namens de directie te doen.')
        rol = None
        try:
            rollen = at.query('ResourceServiceDeskRoles', [{'op': 'eq', 'field': 'resourceID', 'value': kies[0]['id']}, {'op': 'eq', 'field': 'isActive', 'value': True}], None, 20)
            rol = next((x['roleID'] for x in rollen if x.get('isDefault')), rollen[0]['roleID'] if rollen else None)
        except ApiFout:
            pass
        _NAMENS.update(id=kies[0]['id'], role=rol, t=time.time())
        log.info('Autotask: handelingen zonder eigen account gaan namens resource %s', kies[0]['id'])
    return {'id': _NAMENS['id'], 'name': naam, 'role': _NAMENS.get('role'), 'shared': False, 'key': str(_NAMENS['id']), 'namens': True,
            'mail': str(acc.get('username') or '').lower()}
_ik_lock = threading.Lock()


def _ik_controleren(mail: str) -> None:
    """Achtergrond: de bekende medewerker opnieuw uitzoeken en bijwerken (koppeling of rol kan veranderd zijn)."""
    try:
        with _ik_lock:
            _ik_ophalen(_at(), _AUTH.get('auth'), mail)
    except Exception as e:  # noqa: BLE001 - het bekende blijft gelden
        log.info('Autotask-medewerker controleren niet gelukt: %s', e)


def _ik_ophalen(at: Autotask, a, mail: str) -> dict:
    naam = str(getattr(a, 'naam', '') or '')
    gekoppeld = _medewerkers().get(mail)
    if gekoppeld:
        r = [at.req('GET', f"Resources/{gekoppeld['id']}").get('item') or {}]
    else:
        r = at.query('Resources', [{'op': 'eq', 'field': 'email', 'value': mail}], ['id', 'firstName', 'lastName', 'email', 'isActive'], 5)
    vast_rol = (gekoppeld or {}).get('roleId')
    op_naam = False   # rol gevonden op naam van de medewerker = echt gedeelde servicedesk-resource
    if not r or not r[0].get('id'):
        # Geen eigen resource: een gedeelde servicedesk-resource met een rol op naam van deze medewerker (rolnaam = naam/voornaam)
        m = rol_op_naam(at, naam) if naam else None
        if not m:
            raise ApiFout(f'Er is geen Autotask-medewerker gekoppeld aan {mail}. Koppel je login op het startscherm > Autotask > Medewerkers, '
                          'of geef de gedeelde servicedeskmedewerker in Autotask een rol met jouw naam.')
        r, vast_rol, op_naam = [at.req('GET', f"Resources/{m['id']}").get('item') or {'id': m['id']}], m['roleId'], True
    res = r[0]
    rollen = at.query('ResourceServiceDeskRoles', [{'op': 'eq', 'field': 'resourceID', 'value': res['id']}, {'op': 'eq', 'field': 'isActive', 'value': True}],
                      None, 50)
    gedeeld = len(rollen) > 1
    if gedeeld and not vast_rol and naam:   # gekoppeld aan de gedeelde resource zonder rol: de rol met jouw naam
        m = rol_op_naam(at, naam, res['id'])
        vast_rol = m['roleId'] if m else None
        op_naam = bool(m)
    rol = vast_rol or next((x['roleID'] for x in rollen if x.get('isDefault')), rollen[0]['roleID'] if rollen else None)
    # v2.121.7: 'mijn' = resource + rol ALLEEN bij een echt gedeelde servicedesk-resource (rol op naam van de medewerker, of meerdere
    # logins gekoppeld aan deze resource). Een eigen resource met meerdere rollen (bijv. Level I en Level II Engineer) is niet gedeeld:
    # dan zijn al zijn tickets van hem, met welke rol ze ook zijn toegewezen (anders zag hij tickets met zijn andere rol niet).
    anderen = [m for m, v in _medewerkers().items() if m != mail and isinstance(v, dict) and str(v.get('id')) == str(res['id'])]
    if gedeeld and vast_rol and not op_naam and not anderen and naam:   # gekoppeld met een rol: is dat een rol met jouw naam?
        try:
            m = rol_op_naam(at, naam, res['id'])
            op_naam = bool(m and str(m['roleId']) == str(vast_rol))
        except ApiFout:
            pass
    gedeeld = bool(gedeeld and vast_rol and (op_naam or anderen))
    if gedeeld and str(res.get('email') or '').strip().lower() == mail:
        # v2.123.3: een resource met jouw eigen e-mailadres is nooit gedeeld: al zijn tickets zijn van jou, met elke rol
        # (bijv. Level II Engineer in de Level I-queue). Dit ging mis bij een collega met meerdere rollen.
        gedeeld = False
    resnaam = f"{res.get('firstName', '')} {res.get('lastName', '')}".strip()
    _AT['me'] = {'mail': mail, 'id': res['id'], 'name': (naam.split('|')[0].strip() or resnaam) if gedeeld else resnaam, 'role': rol,
                 'shared': gedeeld, 'key': f"{res['id']}:{rol}" if gedeeld else str(res['id']), 't': time.time()}
    if gedeeld:
        log.info('Autotask: %s werkt als gedeelde servicedeskmedewerker met eigen rol %s', mail, rol)
    from . import lokaal   # alleen id's, naam en rol (geen sleutels of klantgegevens)
    alle = lokaal.lees(_IK_BESTAND, {}) or {}
    alle[mail] = {**{k: _AT['me'][k] for k in ('id', 'name', 'role', 'shared', 'key', 't')}, 'v': 3}   # v2: 'shared' alleen bij echt gedeelde resource
    lokaal.schrijf(_IK_BESTAND, alle)
    return _AT['me']


def _woorden_naam(t: str) -> list[str]:
    t = re.split(r'[|(]', str(t or ''))[0]
    return [w for w in re.findall(r'[a-zà-ÿ]+', t.lower()) if len(w) > 1]


def rol_op_naam(at, naam: str, rid: int | None = None) -> dict | None:
    """Rol op een gedeelde servicedesk-resource (meerdere rollen) waarvan de naam bij deze medewerker hoort: volledige naam, anders
    alle woorden van de rolnaam in de naam (bijv. rol 'Sam' bij 'Sam de Boer'). Alleen bij één duidelijke treffer."""
    w = _woorden_naam(naam)
    if not w:
        return None
    kand = [m for m in medewerkers(at) if m.get('shared') and (rid is None or m['id'] == int(rid))]
    exact, deels = [], []
    for m in kand:
        rw = _woorden_naam(m.get('roleName') or '')
        if not rw:
            continue
        if rw == w:
            exact.append(m)
        elif all(x in w for x in rw) and rw[0] == w[0]:
            deels.append(m)
    keuze = exact or deels
    if not keuze:
        # kleine schrijfverschillen tussen rolnaam en Microsoft-naam (bijv. Marijke / Mariejke): voornaam bijna gelijk, maar alleen
        # bij één duidelijke kandidaat. Zo werkt een nieuwe stagiair vanzelf zodra de gedeelde servicedeskmedewerker een rol met zijn naam heeft.
        from difflib import SequenceMatcher
        for m in kand:
            rw = _woorden_naam(m.get('roleName') or '')
            if rw and len(rw[0]) >= 4 and SequenceMatcher(None, rw[0], w[0]).ratio() >= 0.8 and all(
                    any(SequenceMatcher(None, x, y).ratio() >= 0.8 for y in w) for x in rw):
                keuze.append(m)
    if len({(m['id'], m['roleId']) for m in keuze}) != 1:
        if kand:
            log.info('Autotask: geen eenduidige rol voor %s op de gedeelde servicedeskmedewerker (rollen: %s)', naam,
                     ', '.join(sorted({str(m.get('roleName')) for m in kand}))[:300])
        return None
    return keuze[0]


def mijn_filter(ik: dict, rol_veld: str = 'assignedResourceRoleID', res_veld: str = 'assignedResourceID') -> list[dict]:
    """Filter voor 'van mij': resource, en bij een gedeelde servicedesk-resource ook de eigen rol."""
    f = [{'op': 'eq', 'field': res_veld, 'value': ik['id']}]
    if ik.get('shared') and ik.get('role'):
        f.append({'op': 'eq', 'field': rol_veld, 'value': ik['role']})
    return f


_EIGEN: dict = {}


def eigen_resources(at, ik: dict) -> set:
    """Resource-id's die helemaal van deze medewerker zijn (alle rollen): de eigen resource op e-mailadres en de gekoppelde resource
    als die niet gedeeld is. Een echt gedeelde servicedesk-resource telt alleen met de eigen rol (zie mijn_varianten). 10 min onthouden."""
    mail = str(ik.get('mail') or '').lower()
    s = (mail, ik.get('key'))
    item = _EIGEN.get(s)
    if item and time.time() - item[0] < 600:
        return set(item[1])
    ids = set() if ik.get('shared') else {int(ik['id'])}
    if mail:
        try:
            for r in at.query('Resources', [{'op': 'eq', 'field': 'email', 'value': mail}, {'op': 'eq', 'field': 'isActive', 'value': True}], ['id'], 5):
                if r.get('id') is not None:   # eigen e-mailadres = altijd jouw resource, alle rollen
                    ids.add(int(r['id']))
        except ApiFout as e:
            log.info('Eigen Autotask-resource op e-mail: %s', str(e)[:160])
    _EIGEN[s] = (time.time(), sorted(ids))
    return ids


def mijn_varianten(at, ik: dict) -> list[list[dict]]:
    """v2.123.3: alle filters waarmee een ticket 'van mij' is. Een ticket op jouw eigen resource is altijd van jou, met welke rol ook
    (bijv. Level II Engineer in de Level I-queue); bij een gedeelde servicedesk-resource daarnaast resource + jouw rol."""
    uit = []
    eigen = sorted(eigen_resources(at, ik))
    if eigen:
        uit.append([{'op': 'in', 'field': 'assignedResourceID', 'value': eigen}] if len(eigen) > 1 else
                   [{'op': 'eq', 'field': 'assignedResourceID', 'value': eigen[0]}])
    if ik.get('shared'):
        uit.append(mijn_filter(ik))
    return uit or [mijn_filter(ik)]


def mijn_tickets(at, ik: dict, extra: list | None = None, velden: list | None = None, max_: int = 500, meewerken: bool = True) -> list[dict]:
    """Tickets op mijn naam (alle varianten samengevoegd) plus, met meewerken, tickets waar ik tweede behandelaar ben
    (TicketSecondaryResources). extra = aanvullende filters (status, datum). Tickets waar ik meewerk krijgen '_meewerken'."""
    extra = list(extra or [])
    if velden:   # titel en bedrijf zijn nodig om hardware- en projecttickets eruit te laten
        velden = list(dict.fromkeys(['id', 'title', 'companyID', *velden]))
    from .h_sdniveau import is_levering
    per: dict = {}
    for f in mijn_varianten(at, ik):
        for t in at.query('Tickets', f + extra, velden, max_, max_):
            per.setdefault(t.get('id'), t)
    if meewerken:
        try:
            eigen = sorted(eigen_resources(at, ik))
            sec = []
            if eigen:
                sec += at.query('TicketSecondaryResources', [{'op': 'in', 'field': 'resourceID', 'value': eigen}], ['ticketID'], 1000, 1000)
            if ik.get('shared') and ik.get('role'):
                sec += at.query('TicketSecondaryResources', [{'op': 'eq', 'field': 'resourceID', 'value': ik['id']},
                                                             {'op': 'eq', 'field': 'roleID', 'value': ik['role']}], ['ticketID'], 1000, 1000)
            los = sorted({int(x['ticketID']) for x in sec if x.get('ticketID') is not None} - {i for i in per if i is not None})
            for i in range(0, len(los), 400):
                for t in at.query('Tickets', [{'op': 'in', 'field': 'id', 'value': los[i:i + 400]}] + extra, velden, 500, 500):
                    if t.get('id') not in per:
                        per[t.get('id')] = {**t, '_meewerken': True}
        except ApiFout as e:
            log.info('Tickets waar ik meewerk: %s', str(e)[:160])
    return [t for t in per.values() if not is_levering(t)]


def tijd_filter(ik: dict) -> list[dict]:
    """Filter voor mijn tijdregels (TimeEntries)."""
    return mijn_filter(ik, 'roleID', 'resourceID')


# ---------------------------------------------------------------- rollen
_ROLLEN: dict = {}
ROLFOUT = re.compile(r'\brole(id)?\b|resourceroleid', re.I)   # 'Resource and Role combination', 'This roleID is not valid'
CODEFOUT = re.compile(r'billing\s*code|work\s*type|allocation\s*code', re.I)


def rol_van(obj: dict):
    """Rol op een ticket/taak. De schrijfwijze van het veld verschilt (assignedResourceroleID / assignedResourceRoleID)."""
    return obj.get('assignedResourceroleID') or obj.get('assignedResourceRoleID')


def rollen_voor(at, rid: int, soort: str, plek=None) -> list:
    """Rollen die deze medewerker mag hebben, beste eerst (10 min onthouden). Taken: rollen via een afdeling (ResourceRoles met
    departmentID, standaardafdeling eerst); tickets: de servicedeskrollen en rollen via een queue. plek = afdeling/queue."""
    sleutel = (id(at), int(rid))
    item = _ROLLEN.get(sleutel)
    if not item or time.time() - item[0] > 3600:
        def haal(ent):
            try:
                return at.query(ent, [{'op': 'eq', 'field': 'resourceID', 'value': int(rid)}], None, 200)
            except ApiFout as e:
                log.info('Rollen (%s) van medewerker %s: %s', ent, rid, str(e)[:120])
                return []
        with ThreadPoolExecutor(max_workers=3) as ex:
            rr, dep, sd = ex.map(haal, ('ResourceRoles', 'ResourceRoleDepartments', 'ResourceServiceDeskRoles'))
        actief = lambda l: [x for x in l if x.get('isActive', True) and x.get('roleID')]  # noqa: E731
        item = (time.time(), actief(rr), actief(dep), actief(sd))
        _ROLLEN[sleutel] = item
    _, rr, dep, sd = item
    std = lambda l: sorted(l, key=lambda x: not x.get('isDefault'))  # noqa: E731
    veld = 'departmentID' if soort == 'taak' else 'queueID'
    via = sorted([x for x in rr if x.get(veld)], key=lambda x: x.get(veld) != plek)
    volgorde = (std(dep) + via + std(sd)) if soort == 'taak' else (std(sd) + via)
    if plek:   # rollen op precies deze afdeling/queue eerst
        volgorde = [x for x in (dep + via if soort == 'taak' else via) if x.get(veld) == plek] + volgorde
    return list(dict.fromkeys(x['roleID'] for x in volgorde))


def met_rol(doe, rollen: list):
    """doe(rol) met de eerste rol die Autotask accepteert. Alleen bij een afkeuring vanwege de rol (er is dan niets opgeslagen) de volgende."""
    fout = None
    for rol in list(dict.fromkeys(r for r in rollen if r))[:8]:
        try:
            return doe(rol)
        except ApiFout as e:
            if not ROLFOUT.search(str(e)):
                raise
            fout = e
    raise ApiFout('Autotask accepteert geen enkele rol van deze medewerker hier. Controleer in Autotask bij de medewerker de rollen per afdeling '
                  '(projecttaken) en per queue (tickets).' + (f' Melding: {fout}' if fout else ''), getattr(fout, 'status', 0) or 0)


_MW: dict = {}


def medewerkers(at) -> list[dict]:
    """Echte medewerkers om te kiezen (10 min onthouden): actief, geen API-gebruikers. Een gedeelde resource met meerdere
    servicedeskrollen (bijv. 'Servicedesk' met een rol per collega) staat er per rol in: key 'resource:rol', naam 'Resource (rol)'."""
    item = _MW.get(id(at))
    if item and time.time() - item[0] < 600:
        return item[1]
    from .h_management import _in
    res = at.query('Resources', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'firstName', 'lastName', 'email', 'licenseType', 'resourceType', 'isActive'], 1000)
    pl = at.picklists('Resources')
    api_lic = {str(p['value']) for p in pl.get('licenseType', []) if re.search(r'\bapi\b', str(p.get('label') or ''), re.I)}
    api_typ = {str(p['value']) for p in pl.get('resourceType', []) if re.search(r'\bapi\b', str(p.get('label') or ''), re.I)}

    def echt(r):
        naam = f"{r.get('firstName') or ''} {r.get('lastName') or ''}"
        if r.get('isActive') is False or str(r.get('licenseType')) in api_lic or str(r.get('resourceType')) in api_typ:
            return False
        return not re.search(r'\b(api|integration|integratie|koppeling)\b', naam, re.I)
    res = [r for r in res if echt(r)]
    try:
        rr = at.query('ResourceServiceDeskRoles', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['resourceID', 'roleID', 'isDefault'], 3000)
    except ApiFout:
        rr = []
    rl = _in(at, 'Roles', {x.get('roleID') for x in rr}, ['id', 'name', 'isActive'])
    rollen = {x['id']: x.get('name') or '' for x in rl}
    uit_rol = {x['id'] for x in rl if x.get('isActive') is False}   # inactieve rol (bijv. oud-collega op de gedeelde resource)
    rr = [x for x in rr if x.get('roleID') not in uit_rol]
    uit = []
    for r in sorted(res, key=lambda x: f"{x.get('firstName') or ''} {x.get('lastName') or ''}".lower()):
        naam = f"{r.get('firstName') or ''} {r.get('lastName') or ''}".strip()
        eigen = [x for x in rr if x.get('resourceID') == r['id']]
        if len(eigen) > 1:
            for x in sorted(eigen, key=lambda x: rollen.get(x.get('roleID'), '')):
                uit.append({'key': f"{r['id']}:{x['roleID']}", 'id': r['id'], 'roleId': x['roleID'], 'name': f"{naam} ({rollen.get(x['roleID'], 'rol').strip()})",
                            'roleName': rollen.get(x['roleID'], '').strip(), 'email': (r.get('email') or '').lower(), 'shared': True})
        else:
            uit.append({'key': str(r['id']), 'id': r['id'], 'roleId': eigen[0]['roleID'] if eigen else None, 'name': naam, 'email': (r.get('email') or '').lower(), 'shared': False})
    _MW[id(at)] = (time.time(), uit)
    return uit


def echte_resources(at) -> list[dict]:
    """Unieke echte medewerkers (actief, geen API-gebruikers): [{id, name, email}]."""
    gezien, uit = set(), []
    for m in medewerkers(at):
        if m['id'] not in gezien:
            gezien.add(m['id'])
            uit.append({'id': m['id'], 'name': m['name'].split(' (')[0] if m['shared'] else m['name'], 'email': m['email']})
    return uit


def wijs_ticket_toe(at, tid: int, rid: int, extra: dict | None = None, rol=None) -> None:
    """Ticket toewijzen (met eventuele andere wijzigingen) met een geldige rol voor de queue van het ticket. rol = gekozen rol
    (bijv. de rol van een collega op een gedeelde servicedesk-resource); die gaat voor."""
    body = {'id': int(tid), 'assignedResourceID': int(rid), **(extra or {})}
    ik = _AT.get('me') or {}
    if not rol and ik.get('shared') and ik.get('id') == int(rid):   # zelf oppakken op een gedeelde servicedesk-resource: met je eigen rol
        rol = ik.get('role')

    def doe(rol):
        return at.req('PATCH', 'Tickets', {**body, 'assignedResourceroleID': rol})
    rollen = ([int(rol)] if rol else []) + [r for r in rollen_voor(at, rid, 'ticket', body.get('queueID')) if not rol or r != int(rol)]
    try:
        if not rollen:
            raise ApiFout('role')
        doe(rollen[0])
    except ApiFout as e:
        if not ROLFOUT.search(str(e)):
            raise
        t = at.req('GET', f'Tickets/{int(tid)}').get('item') or {}
        eigen = [rol_van(t)] if t.get('assignedResourceID') == int(rid) else []
        met_rol(doe, eigen + [r for r in rollen_voor(at, rid, 'ticket', body.get('queueID') or t.get('queueID'))])
    if ik.get('id') == int(rid):   # zelf opgepakt: geen melding 'staat op jouw naam' (audit T10)
        try:
            from .h_meldingen import zelf_opgepakt
            zelf_opgepakt(tid)
        except Exception as e:  # noqa: BLE001 - alleen voor de meldingen; het toewijzen zelf is gelukt
            log.info('Zelf opgepakt onthouden: %s', str(e)[:120])


# ---------------------------------------------------------------- Level 1 / Level 2 (twee petten voor Level 2-medewerkers)
_NIV: dict = {}


def niveau_rollen(at) -> dict:
    """{'l1': {id, name, hourlyRate}, 'l2': {...}}: de Autotask-rollen Level 1 en Level 2 (op naam, 1 uur onthouden)."""
    item = _NIV.get('rollen')
    if item and time.time() - item[0] < 3600:
        return item[1]
    from .h_prijzen import _rollen_l1_l2
    r = _rollen_l1_l2(at)
    # Geen afleiden uit de groepen (zelftest 01-12-2026): bij Justdata zijn de servicedeskrollen per persoon (ook op gedeelde
    # resources: de rol bepaalt wie het werk deed), dus een 'meest voorkomende rol' is de rol van één collega.
    _NIV['rollen'] = (time.time(), r)
    return r


def _niveau_uit_groepen(at, bekend: dict) -> dict:
    """Rol niet op naam te herkennen (bijv. een eigen naam voor Level 2): de standaard-servicedeskrol die de meeste mensen in die groep
    van de inrichting hebben (L2-groep -> Level 2, L1-groep -> Level 1), nooit de rol van het andere niveau."""
    from collections import Counter
    try:
        from .h_sdniveau import inrichting
        i = inrichting()
    except Exception:  # noqa: BLE001
        return {}
    uit = {}
    for niv, groep in (('l2', i.get('l2') or []), ('l1', (i.get('l1') or []) + (i.get('l1Leads') or []))):
        if bekend.get(niv):
            continue
        ids = [int(str(x).split(':')[0]) for x in groep if str(x).split(':')[0].isdigit()]
        if not ids:
            continue
        try:
            rr = at.query('ResourceServiceDeskRoles', [{'op': 'in', 'field': 'resourceID', 'value': ids[:200]}, {'op': 'eq', 'field': 'isDefault', 'value': True}],
                          ['resourceID', 'roleID', 'isDefault', 'isActive'], 500)
        except ApiFout as e:
            log.info('Niveaurol uit groep %s: %s', niv, e)
            continue
        ander = {(bekend.get('l1') or {}).get('id'), (uit.get('l2') or {}).get('id'), (bekend.get('l2') or {}).get('id')} - {None}
        telling = Counter(x['roleID'] for x in rr if x.get('roleID') and x.get('isActive', True) and x['roleID'] not in ander)
        if telling:
            rid = telling.most_common(1)[0][0]
            rol = (at.req('GET', f'Roles/{rid}') or {}).get('item') or {'id': rid}
            uit[niv] = {'id': rol.get('id'), 'name': rol.get('name') or f'Rol {rid}', 'hourlyRate': rol.get('hourlyRate')}
            log.info('Niveaurol %s afgeleid uit de groep in de inrichting: %s (%s)', niv, uit[niv]['name'], rid)
    return uit


def niveau_van(at, rid: int) -> dict:
    """Heeft deze medewerker de rol Level 2 (dan kan hij kiezen tussen Level 1- en Level 2-tarief) en mag hij als Level 1 boeken?"""
    nr = niveau_rollen(at)
    eigen = set(rollen_voor(at, int(rid), 'ticket'))
    l1, l2 = (nr.get('l1') or {}).get('id'), (nr.get('l2') or {}).get('id')
    return {'l2': bool(l2 and l2 in eigen), 'canL1': bool(l1 and l1 in eigen), 'l1Role': nr.get('l1'), 'l2Role': nr.get('l2')}


def mijn_niveau(at, ik: dict) -> dict:
    """{l2, canL1, l1Role, l2Role} voor een medewerker. Level 2 = de rol Level 2 in Autotask OF lid van de Level 2-groep in de
    inrichting (bij een gedeelde servicedesk-resource met een rol per collega ziet de app de rol niet altijd terug).
    Level 2 boekt standaard tegen het Level 2-tarief en kan per tijdregel Level 1 kiezen; Level 1 boekt altijd tegen Level 1."""
    n = niveau_van(at, int(ik['id']))
    try:
        from .h_sdniveau import inrichting
        i = inrichting()
    except Exception:  # noqa: BLE001
        i = {}
    in_l2 = int(ik['id']) in {int(str(x).split(':')[0]) for x in (i.get('l2') or []) if str(x).split(':')[0].isdigit()}
    keuze = not in_l2 and int(ik['id']) in {int(x) for x in (i.get('l2Keuze') or []) if str(x).isdigit()}
    return {**n, 'l2': bool(n['l2'] or in_l2), 'canL1': bool(n['canL1'] or (in_l2 and n['l1Role'])), 'inL2': in_l2, 'inrichting': i,
            'canL2': bool(keuze and n['l2Role'])}


def niveau_kies(at, ik: dict, niveau) -> tuple:
    """(niveau, rol, gekozen): niveau 'l1'/'l2' gekozen of None = standaard van de medewerker (Level 2 -> l2, anders l1).
    Een Level 1-medewerker boekt nooit tegen Level 2. 'eigen' = oude werking (gewone rol van de medewerker, geen niveau)."""
    if niveau == 'eigen':
        return None, None, False
    info = mijn_niveau(at, ik)
    gekozen = niveau in ('l1', 'l2')
    if not gekozen:
        # standaard: de eigen rol van de medewerker (bij Justdata per persoon: wie het werk deed + het tarief van die rol)
        return ('l2' if info['l2'] else 'l1'), None, False
    if niveau == 'l2':
        if info['l2']:            # Level 2: de eigen (persoons)rol is het Level 2-tarief
            return 'l2', None, False
        if info.get('canL2'):     # Level 1 die mag wisselen: de rol Level II Engineer (EUR 127,50)
            return 'l2', (niveau_rollen(at).get('l2') or {}).get('id'), True
        return 'l1', None, False  # alle anderen: nooit Level 2
    if info['l2']:                # Level 2 die Level 1-werk boekt: de rol Level I Engineer (EUR 75)
        return 'l1', _niveau_rol(at, ik, 'l1'), True
    return 'l1', None, False      # Level 1: de eigen rol is het Level 1-tarief


def _niveau_rol(at, ik: dict, niveau) -> int | None:
    """Rol bij het gekozen niveau, of None (= de gewone rol). Level 1 kiezen terwijl de medewerker die rol in Autotask niet heeft: duidelijke fout."""
    if niveau not in ('l1', 'l2'):
        return None
    nr = niveau_rollen(at)
    rol = (nr.get(niveau) or {}).get('id')
    if not rol:
        if niveau == 'l1':
            raise ApiFout('Boeken als Level 1 lukt niet: in Autotask is geen rol Level 1 gevonden (Admin > Rollen).')
        return None
    return rol   # of de medewerker de rol mag gebruiken, beslist Autotask; bij weigering volgt een duidelijke melding (_tijdregel)


def tijd_post(at, body: dict, obj: dict | None = None, niet: set | None = None) -> dict:
    """TimeEntry aanmaken; keurt Autotask de rol af, dan de rol van het ticket/de taak en de andere rollen van de medewerker.
    niet = rollen die nooit mogen (bijv. Level 2 voor een Level 1-medewerker: anders klopt het tarief niet)."""
    try:
        return at.req('POST', 'TimeEntries', body)
    except ApiFout as e:
        if not ROLFOUT.search(str(e)) or not (body.get('ticketID') or body.get('taskID')):
            raise
    soort = 'taak' if body.get('taskID') else 'ticket'
    if not rol_van(obj or {}):
        obj = at.req('GET', f"{'Tasks' if soort == 'taak' else 'Tickets'}/{body.get('taskID') or body.get('ticketID')}").get('item') or {}
    # de rol van het ticket alleen als jij de behandelaar bent (anders is het de rol van een collega, bijv. Level 1 bij een tweede behandelaar)
    eigen = [rol_van(obj)] if obj.get('assignedResourceID') in (None, body.get('resourceID')) else []
    rollen = eigen + rollen_voor(at, body['resourceID'], soort, obj.get('departmentID' if soort == 'taak' else 'queueID'))
    return met_rol(lambda rol: at.req('POST', 'TimeEntries', {**body, 'roleID': rol}), [r for r in rollen if r != body.get('roleID') and r not in (niet or set())])


def niveau_body(at, ik: dict, body: dict, niveau=None) -> set:
    """Tijdregel op een ticket: roleID = de rol van het niveau (standaard van de medewerker). Geeft de verboden rollen terug voor tijd_post."""
    if not body.get('ticketID'):
        return set()
    niv, rol, _ = niveau_kies(at, ik, niveau)
    if rol:
        body['roleID'] = rol
    l2 = (niveau_rollen(at).get('l2') or {}).get('id')
    return {l2} if niv == 'l1' and l2 and not mijn_niveau(at, ik)['l2'] else set()


# ---------------------------------------------------------------- Werkregistratie (in het geheugen, per klant)
_SESSIES: dict[str, dict] = {}
_GEBOEKT: list[dict] = []
_wl = threading.RLock()


def _sessie(tid: str, naam: str = '') -> dict:
    with _wl:
        s = _SESSIES.get(tid)
        if not s:
            s = _SESSIES[tid] = {'tid': tid, 'klant': naam, 'mode': None, 'ticket': None, 'items': [], 'laatst': time.time(), 'fout': ''}
        if naam:
            s['klant'] = naam
        return s


def registreer(staat, tid: str, actie: str, regels: list[str]) -> None:
    """Na elke geslaagde wijziging (aangeroepen door de server). Opvragen komt hier nooit."""
    if not tid or NIET.match(actie):
        return
    try:
        if not _sleutel():
            return
    except Exception:  # noqa: BLE001
        return
    t = staat.tenants.get(tid)
    s = _sessie(tid, t.naam if t else '')
    if s['mode'] is None:
        s['mode'] = _instellingen().get('modus') if _instellingen().get('modus') in ('auto', 'skip') else None
    if s['mode'] == 'skip':
        return
    label, minuten = MINUTEN.get(actie, STANDAARD)
    tekst = ' '.join(r for r in regels if not r.startswith('FOUT')) or label
    if s['mode'] is None:   # in de ticketbalk nog niets gekozen: het ticket van 'Koppel aan ticket' bovenin (als dat er is)
        from .h_ticketlog import actief as _actief_ticket
        g = _actief_ticket()
        if g:
            s['mode'], s['ticket'] = 'ticket', {'id': int(g['id']), 'number': g.get('number') or '', 'title': g.get('title') or '', **({'soort': 'taak'} if g.get('soort') == 'taak' else {})}
    tk = s.get('ticket')
    if LICENTIE.search(f'{actie} {label} {tekst}'):
        s['licentie'] = True   # licentiewijziging: ticket gaat naar 'Ready to Invoice' (validatie en factuur)
    if s['mode'] == 'ticket' and tk and tk.get('id'):
        # Gewerkt vanuit een ticket (bijv. Nieuwe gebruiker): de Microsoft 365-acties komen in de ticketregistratie van dat ticket
        # (één tijdregel per werksessie, per kwartier, met alle acties in gewone taal)
        try:
            from .h_ticketlog import activiteit_start, voeg
            taak_ = tk.get('soort') == 'taak'
            activiteit_start(tk['id'], nummer='' if taak_ else str(tk.get('number') or ''), soort='taak' if taak_ else 'ticket', titel=str(tk.get('title') or ''),
                             project=tk.get('projectId'))   # de tijd loopt via de timer van dit ticket
            voeg(tk['id'], f"Microsoft 365{(' (' + s['klant'] + ')') if s.get('klant') else ''} - {label}: {tekst}"[:1500], est=minuten,
                 nummer=str(tk.get('number') or ''), soort='taak' if taak_ else 'ticket')
            return
        except Exception as e:  # noqa: BLE001 - terugval: gewone werkregistratie
            log.info('Microsoft 365-actie naar ticketregistratie: %s', e)
    with _wl:
        if actie.startswith(('std.', 'mstd.')):   # Standaardinrichting: vaker klikken is een en dezelfde klus, dan telt de tijd die je er echt mee bezig bent
            eerder = [i for i in s['items'] if i['actie'].startswith(actie.split('.')[0] + '.') and not i['skip']]
            if eerder:
                sinds = (time.time() - datetime.fromisoformat(eerder[0]['ts']).timestamp()) / 60
                minuten = int(min(20.0, max(0.0, sinds - sum(float(i['minuten']) for i in eerder))))
        s['items'].append({'id': f'{time.time():.6f}', 'ts': datetime.now(timezone.utc).isoformat(), 'actie': actie, 'label': label,
                           'tekst': tekst[:600], 'minuten': minuten, 'skip': False})
        s['laatst'] = time.time()
    if s['mode'] == 'auto' and 'contact' in s:
        threading.Thread(target=_auto_ticket, args=(tid,), daemon=True, name='autoticket').start()


_auto_lock = threading.Lock()


def _auto_ticket(tid: str) -> None:
    """'Automatisch nieuw ticket': bij de eerste handeling het ticket maken; daarna loopt alles via de timer van dat ticket (nooit een
    aparte registratie naast de timer). Lukt het niet, dan blijven de handelingen in de werklog staan met de melding."""
    with _auto_lock:
        s = _SESSIES.get(tid)
        if not s or s['mode'] != 'auto' or s.get('ticket') or not [i for i in s['items'] if not i['skip']]:
            return
        try:
            kl = _klanten().get(tid)
            if not kl:
                raise ApiFout(f"Koppel {s['klant'] or 'deze klant'} eerst aan een Autotask-bedrijf (ticketbalk > Ticket).")
            at = _at()
            ik, inst = _ik(at), _instellingen()
            with _wl:
                items = [i for i in s['items'] if not i['skip']]
            t = _nieuw_ticket(at, kl['companyId'], _titel(items, s['klant']), _notitie_tekst(items, ik['name']), ik, inst, (s.get('contact') or {}).get('id'))
            from .h_ticketlog import activiteit_start, voeg
            eerste = datetime.fromisoformat(items[0]['ts']).timestamp()
            activiteit_start(t['id'], nummer=t.get('number') or '', titel=t.get('title') or '', vooraf=max(0.0, time.time() - eerste))
            for i in items:
                voeg(t['id'], f"Microsoft 365 ({s['klant']}) - {i['label']}: {i['tekst']}"[:1500], nummer=t.get('number') or '')
            with _wl:
                s.update(mode='ticket', ticket={**t, 'door_app': True, 'soort': 'ticket'}, fout='')
                from .h_inlog import lever
                lever(tid, s['ticket'])
                rest = [i for i in s['items'] if i not in items and not i['skip']]   # handelingen die er tijdens het aanmaken bij kwamen
                s['items'] = []
            for i in rest:
                voeg(t['id'], f"Microsoft 365 ({s['klant']}) - {i['label']}: {i['tekst']}"[:1500], nummer=t.get('number') or '')
        except Exception as e:  # noqa: BLE001
            log.info('Automatisch ticket: %s', e)
            with _wl:
                s['fout'] = str(e)[:300]


def sessie_los(soort: str, i: int) -> None:
    """Ticketbalk bij een klant loskoppelen van dit ticket/deze taak (timer weggegooid of ticket afgerond)."""
    with _wl:
        for s in _SESSIES.values():
            t = s.get('ticket')
            if t and int(t.get('id') or 0) == int(i) and ('taak' if t.get('soort') == 'taak' else 'ticket') == soort and not s['items']:
                s.update(mode=None, ticket=None, vorig=None, licentie=False)
                s.pop('contact', None)


def _afgerond(min_: float, inst: dict | None = None) -> int:
    """Tijd gaat altijd per 15 minuten naar boven, met minimaal 15 minuten (nooit per minuut)."""
    return int(max(1, math.ceil(max(float(min_), 1) / 15)) * 15)


def _titel(items: list[dict], klant: str) -> str:
    labels = []
    for i in items:
        if i['label'] not in labels:
            labels.append(i['label'])
    if len(items) == 1:
        t = items[0]['tekst']
        return (t if len(t) <= 90 else items[0]['label'])[:250]
    return f"Microsoft 365: {', '.join(labels[:3])}{' e.a.' if len(labels) > 3 else ''}"[:250]


def _notitie_tekst(items: list[dict], medewerker: str) -> str:
    regels = [f"Uitgevoerd door {medewerker}:", '']
    for i in items:
        t = datetime.fromisoformat(i['ts']).astimezone().strftime('%H:%M')
        regels.append(f"- {t} {i['label']}: {i['tekst']}" if i['tekst'] != i['label'] else f"- {t} {i['label']}")
    return '\n'.join(regels)[:31000]


def intern_publish(at: Autotask) -> int | None:
    """Zichtbaarheid 'Internal Only' van ticketnotities (op label uit de keuzelijst), anders None."""
    try:
        for p in at.picklists('TicketNotes').get('publish', []):
            if re.search(r'internal only|alleen intern|^internal$|^intern$', str(p.get('label') or ''), re.I):
                return int(p['value'])
    except (ApiFout, TypeError, ValueError):
        pass
    return None


def _notitie(at: Autotask, ticket_id: int, titel: str, tekst: str, inst: dict, bestaand: int | None = None, soort: str = 'ticket',
             publish: int | None = None) -> int | None:
    """Notitie maken (op een ticket of een projecttaak), of een eerder gemaakte notitie van deze werksessie bijwerken. Geeft het id terug.
    publish: zichtbaarheid (bijv. intern_publish); leeg = de standaard uit de instellingen."""
    ouder, veld, los = ('Tasks', 'taskID', 'TaskNotes') if soort == 'taak' else ('Tickets', 'ticketID', 'TicketNotes')
    if bestaand:
        try:
            at.req('PATCH', f'{ouder}/{ticket_id}/Notes', {'id': bestaand, 'title': titel[:250], 'description': tekst})
            return bestaand
        except MogelijkVerwerkt:   # de notitie is er al: geen tweede maken
            log.info('Notitie %s bijwerken: geen antwoord van Autotask', bestaand)
            return bestaand
        except ApiFout as e:
            log.info('Notitie bijwerken niet gelukt (%s), nieuwe notitie', e)
    body = {veld: ticket_id, 'title': titel[:250], 'description': tekst, 'publish': publish or inst.get('publish') or 1,
            'noteType': (inst.get('taakNoteType') if soort == 'taak' else inst.get('noteType')) or 1}
    try:
        r = at.req('POST', f'{ouder}/{ticket_id}/Notes', body)
    except ApiFout as e:
        if e.status not in (404, 405):
            if soort == 'taak' and 'notetype' in str(e).lower():   # notitiesoorten van taken wijken soms af: zonder soort opnieuw
                body.pop('noteType', None)
                r = at.req('POST', f'{ouder}/{ticket_id}/Notes', body)
                return r.get('itemId') if isinstance(r, dict) else None
            raise
        r = at.req('POST', los, body)
    return r.get('itemId') if isinstance(r, dict) else None


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def _tijdregel(at: Autotask, ticket: dict, ik: dict, minuten: int, samenvatting: str, inst: dict, billing=None,
               bestaand: dict | None = None, start: datetime | None = None, niveau: str | None = None, buiten=False, controle: bool = True) -> dict:
    """Tijdregel maken, of de tijdregel van deze werksessie bijwerken (zelfde start, nieuwe duur per kwartier). Geeft {id, start} terug.
    niveau 'l1' / 'l2': boeken met de rol (dus het tarief) Level 1 of Level 2; None = het standaardniveau van de medewerker
    (Level 2 -> Level 2, anders Level 1; nooit de rol van een collega op het ticket); 'eigen' = de gewone rol (oude werking).
    Weigert Autotask het bijwerken, dan komt alleen het verschil in minuten in een nieuwe regel ('elders' = wat al in eerdere regels staat).
    'let' in het antwoord: de tijd staat erin, maar iets daarna lukte niet (dus niet opnieuw boeken)."""
    if controle:   # audit B2: in elke boekroute (ook automatisch) geen tijd in een ingediende of goedgekeurde week
        from .h_tijdgoedkeuring import eis_open_voor
        eis_open_voor(ik, bestaand.get('start') if bestaand and bestaand.get('id') else (start or datetime.now(timezone.utc)))
    niveau, rol, gekozen = niveau_kies(at, ik, niveau)
    l2_rol = (niveau_rollen(at).get('l2') or {}).get('id')
    _m = mijn_niveau(at, ik)
    niet = {l2_rol} if l2_rol and niveau == 'l1' and not _m['l2'] else set()
    if bestaand and bestaand.get('id'):
        start = datetime.fromisoformat(bestaand['start'])
        elders = int(bestaand.get('elders') or 0)
        deze = max(1, minuten - elders)
        try:
            extra_ = {'contractID': None} if buiten and ticket.get('soort') != 'taak' else {}
            at.req('PATCH', 'TimeEntries', {'id': bestaand['id'], 'endDateTime': _iso(start + timedelta(minutes=deze)),
                                             'hoursWorked': round(deze / 60, 2), 'summaryNotes': samenvatting[:31000], **({'roleID': rol} if rol else {}), **extra_})
            return {**bestaand, 'niveau': niveau, 'min': deze}
        except MogelijkVerwerkt:   # geen antwoord: nooit daarnaast een nieuwe regel maken
            raise
        except ApiFout as e:
            staat, eind_ = _geboekte_minuten(at, bestaand, start)
            log.info('Tijdregel %s bijwerken niet gelukt (%s); er staan al %d minuten', bestaand['id'], e, staat)
            if staat + elders >= minuten:
                return {**bestaand, 'niveau': niveau}
            minuten, start = minuten - staat - elders, eind_   # alleen het verschil, aansluitend op de oude regel
            elders += staat
    else:
        elders = 0
    if start is not None:
        eind = start + timedelta(minutes=minuten)
    else:
        eind = datetime.now(timezone.utc).replace(microsecond=0)
        start = eind - timedelta(minutes=minuten)
    na_uren = buiten == 'after'
    if na_uren:   # after hours / emergency: eigen werktype (valt buiten het contract) en het after hours-tarief
        from .h_tarieven import na_uren_code, na_uren_tekst
        samenvatting, billing = na_uren_tekst(samenvatting), na_uren_code(at) or billing
    body = {('taskID' if ticket.get('soort') == 'taak' else 'ticketID'): ticket['id'], 'resourceID': ik['id'], 'roleID': rol or ik['role'], 'startDateTime': _iso(start),
            'endDateTime': _iso(eind), 'hoursWorked': round(minuten / 60, 2), 'summaryNotes': samenvatting[:31000]}
    if ticket.get('soort') != 'taak':
        try:
            from .h_tarieven import contract_voor_ticket
            cid_ = contract_voor_ticket(at, int(ticket['id']), ticket)   # het ticket staat altijd op zijn contract
            if buiten and not (na_uren and billing):
                body['contractID'] = None   # buiten het contract: tijdregel zonder contract = gefactureerd tegen het roltarief
            elif cid_:
                body['contractID'] = cid_
        except ApiFout as e:
            log.info('Contract voor tijdregel op ticket %s: %s', ticket.get('id'), e)
    if billing or inst.get('billingCodeID'):
        body['billingCodeID'] = billing or inst.get('billingCodeID')
    if na_uren:
        from .h_tarieven import na_uren_post
        r = na_uren_post(at, body, ik, lambda b_: tijd_post(at, b_, ticket))
    elif rol and not gekozen and ticket.get('soort') != 'taak':   # standaardniveau: die rol eerst; weigert Autotask hem hier, dan een andere eigen rol (nooit Level 2 voor Level 1)
        r = tijd_post(at, body, ticket, niet)
    elif rol:   # gekozen niveau: precies die rol, niet stil terugvallen op een andere (dan klopt het tarief niet)
        try:
            r = at.req('POST', 'TimeEntries', body)
        except ApiFout as e:
            if ROLFOUT.search(str(e)):
                raise ApiFout(f"Autotask accepteert de rol {'Level 1' if niveau == 'l1' else 'Level 2'} hier niet voor {ik.get('name') or 'deze medewerker'} "
                              f'(controleer de rollen per queue bij de medewerker). Melding: {str(e)[:160]}', e.status) from None
            raise
    else:
        r = tijd_post(at, body, ticket, niet)
    nieuw_id = r.get('itemId') if isinstance(r, dict) else None
    let = ''
    try:   # de tijd staat er al: een fout hierna is een waarschuwing, anders boekt iemand hem nog een keer
        if na_uren and nieuw_id:
            from .h_tarieven import na_uren_klaar
            na_uren_klaar(at, int(nieuw_id))
        elif buiten and nieuw_id and ticket.get('soort') != 'taak':
            from .h_tarieven import buiten_contract_klaar
            buiten_contract_klaar(at, int(nieuw_id))
    except ApiFout as e:
        let = f'de tijd is geboekt, maar buiten het contract zetten lukte niet: {str(e)[:200]}'
        log.info('Tijdregel %s: %s', nieuw_id, let)
    return {'id': nieuw_id, 'start': start.isoformat(), 'niveau': niveau, 'min': minuten, **({'elders': elders} if elders else {}), **({'let': let} if let else {})}


def _geboekte_minuten(at, bestaand: dict, start: datetime) -> tuple[int, datetime]:
    """Wat er nu op deze tijdregel staat: (minuten, einde). Is hij weg, dan (0, begin). Niet te lezen en niet bekend: melden, niet gokken."""
    try:
        e = (at.req('GET', f"TimeEntries/{bestaand['id']}") or {}).get('item')
    except ApiFout as f:
        if f.status == 404:
            return 0, start
        if bestaand.get('min') is None:
            raise ApiFout(f'De bestaande tijdregel in Autotask is niet bij te werken en niet te lezen; er is niets geboekt. Melding: {str(f)[:160]}', f.status) from None
        return int(bestaand['min']), start + timedelta(minutes=int(bestaand['min']))
    if not e:
        return 0, start
    m = round(float(e.get('hoursWorked') or 0) * 60)
    return m, start + timedelta(minutes=m)


_NIV_UIT: dict = {}


@api('at.niveau')
def at_niveau(c: Ctx, b: dict) -> dict:
    """Voor de interface: mag ik kiezen tussen Level 1- en Level 2-tarief? (5 min per medewerker onthouden: het venster moet het direct weten)"""
    _zet_auth(c)
    at = _at()
    ik = _ik(at)
    item = _NIV_UIT.get(ik['id'])
    if item and time.time() - item[0] < 300 and not b.get('fresh'):
        return item[1]
    uit = _at_niveau(at, ik)
    _NIV_UIT[ik['id']] = (time.time(), uit)
    return uit


def _at_niveau(at, ik: dict) -> dict:
    n = niveau_van(at, ik['id'])
    m = mijn_niveau(at, ik)
    i, in_l2 = m['inrichting'], m['inL2']
    if not n['l2'] or not n['canL1']:
        log.info('Niveau %s: rollen gevonden %s, Level 1-rol %s, Level 2-rol %s, in L2-groep %s', ik.get('name'), sorted(rollen_voor(at, int(ik['id']), 'ticket')),
                 (n['l1Role'] or {}).get('id'), (n['l2Role'] or {}).get('id'), in_l2)
    return {'l2': bool(n['l2'] or in_l2), 'canL1': bool(n['canL1'] or (in_l2 and n['l1Role'])), 'canL2': bool(m.get('canL2')), 'l1': (n['l1Role'] or {}).get('name') or 'Level 1', 'l2Name': (n['l2Role'] or {}).get('name') or 'Level 2',
            'rateAfter': i.get('tariefAfter') or 127.5, 'rateL1': i.get('tariefL1') or (n['l1Role'] or {}).get('hourlyRate'), 'rateL2': i.get('tariefL2') or (n['l2Role'] or {}).get('hourlyRate')}


def _nieuw_ticket(at: Autotask, company: int, titel: str, omschrijving: str, ik: dict, inst: dict, contact: int | None = None,
                 contract: int | None = None, zelf: bool = True, soort: str | None = None) -> dict:
    """contract: ticket op dat contract (bijv. vaste prijs). zelf=False: niet op jouw naam maar in de queue (L1).
    soort: incident / service / change / problem; gaat meteen mee (zonder soort maakt Autotask er een Service Request van)."""
    lijst_wissen(company, ('t',))
    pl = at.picklists('Tickets')
    def std(veld, verplicht: bool = False, voorkeur: tuple = ()):
        """Ingestelde waarde, anders de standaardwaarde uit Autotask; is een verplicht veld daar niet ingesteld,
        dan een passende waarde uit de lijst (bijv. prioriteit 'Normal'/'Medium'), anders de eerste."""
        if inst.get(veld) is not None:
            return inst.get(veld)
        lijst = pl.get(veld, [])
        # Werkwijze Justdata: eerst de voorkeur (prioriteit Low, status In Progress), dan de standaard van Autotask, dan de eerste
        w = next((p['value'] for p in lijst if str(p.get('label') or '').strip().lower() in voorkeur), None)
        if w is None:
            w = next((p['value'] for p in lijst if p['default']), None)
        if w is None and verplicht and lijst:
            w = lijst[0]['value']
        return w
    body = {'companyID': company, 'title': titel, 'description': omschrijving[:7900],
            # op jouw naam: In Progress; in de L1-queue (zelf=False, bijv. vaste prijs vanuit Sales): New, zodat L1 het oppakt
            'status': (next((p['value'] for p in pl.get('status', []) if str(p.get('label') or '').strip().lower() in ('new', 'nieuw')), None) if not zelf else None)
                      or std('status', True, ('in progress', 'in behandeling', 'bezig')) or 1,
            'priority': std('priority', True, ('low', 'laag', 'p4', 'p4 - low')),
            'queueID': inst.get('queueID') or _l1_queue(), 'issueType': inst.get('issueType'), 'subIssueType': inst.get('subIssueType'), 'source': std('source'),
            'ticketCategory': inst.get('ticketCategory'), 'dueDateTime': (datetime.now(timezone.utc) + timedelta(days=1)).replace(microsecond=0).isoformat().replace('+00:00', 'Z'),
            'assignedResourceID': ik['id'] if zelf else None, 'assignedResourceroleID': ik['role'] if zelf else None, 'contactID': contact,
            'contractID': contract}
    if soort:
        from .h_servicedesk import SOORTEN
        body['ticketType'] = next((p['value'] for p in pl.get('ticketType', []) if re.search(SOORTEN[soort], str(p.get('label') or ''), re.I)), None)
        if body['ticketType'] is None:
            log.info('Nieuw ticket: Autotask kent het tickettype voor %s niet', soort)
    body = {k: v for k, v in body.items() if v is not None}
    try:
        r = at.req('POST', 'Tickets', body)
    except ApiFout as e:
        if not zelf or not ROLFOUT.search(str(e)):
            raise
        r = met_rol(lambda rol: at.req('POST', 'Tickets', {**body, 'assignedResourceroleID': rol}),
                    [x for x in rollen_voor(at, ik['id'], 'ticket', body.get('queueID')) if x != body.get('assignedResourceroleID')])
    tid_ = r.get('itemId') or (r.get('item') or {}).get('id')
    try:
        t = at.req('GET', f'Tickets/{tid_}').get('item') or {'id': tid_}
    except ApiFout as e:   # het ticket is er al: nalezen mag niet als 'niet gelukt' tellen (dan volgt een tweede ticket)
        log.info('Nieuw ticket %s nalezen: %s', tid_, e)
        t = {'id': tid_}
    return {'id': t['id'], 'number': t.get('ticketNumber', ''), 'title': t.get('title', titel), 'assignedResourceroleID': t.get('assignedResourceroleID')}


SAMEN_SEC = 3600   # vervolgacties binnen een uur op hetzelfde ticket = dezelfde tijdregel (bijgewerkt, opnieuw per kwartier afgerond)


def _vorige(s: dict, ticket: dict | None) -> dict | None:
    v = s.get('vorig')
    if v and ticket and v.get('ticket_id') == ticket.get('id') and time.time() - v.get('t', 0) < SAMEN_SEC:
        return v
    return None


LICENTIE = re.compile(r'licen', re.I)


def eindstatussen(at: Autotask, inst: dict | None = None) -> dict:
    """De twee manieren om een ticket af te ronden bij Justdata: 'complete' (gewoon afgerond) en 'invoice' ('Ready to Invoice' = ook
    afgerond, maar met een licentie- of telefoniewijziging: de 'bak' met wijzigingen van de maand; er wordt niets extra gefactureerd). Waarden uit de picklist; None als die er niet is."""
    inst = inst if inst is not None else _instellingen()
    pl = at.picklists('Tickets').get('status', [])
    klaar = _klaar(at, 'Tickets')
    complete = inst.get('statusKlaar') or next((p['value'] for p in pl if re.fullmatch(r'\s*(complete|completed|voltooid|afgerond|gesloten|closed)\s*', str(p.get('label') or ''), re.I)), None) \
        or (min(klaar) if klaar else None)
    invoice = next((p['value'] for p in pl if re.search(r'ready\s*to\s*invoice', str(p.get('label') or ''), re.I)), None) \
        or next((p['value'] for p in pl if re.search(r'invoic|factur', str(p.get('label') or ''), re.I)), None)
    return {'complete': complete, 'invoice': invoice}


def _afsluiten(at: Autotask, s: dict, inst: dict) -> None:
    t = s.get('ticket')
    if not t:
        return
    from .h_afsluiten import lijst_open
    if lijst_open(t['id']):   # v2.170: nieuwe medewerker of uit dienst met open stappen: het ticket blijft open tot de afvinklijst klaar is
        log.info('Ticket %s blijft open: de afvinklijst is nog niet klaar', t.get('number') or t['id'])
        with _wl:
            s['ticket'], s['vorig'], s['licentie'] = None, None, False
        return
    status = inst['statusKlaar']
    if s.get('licentie'):
        status = eindstatussen(at, inst)['invoice'] or status
    try:
        at.req('PATCH', 'Tickets', {'id': t['id'], 'status': status})
    except ApiFout as e:
        log.info('Ticket afsluiten niet gelukt: %s', e)
    with _wl:
        s['ticket'] = None   # volgende acties krijgen een nieuw ticket
        s['vorig'] = None
        s['licentie'] = False


def boek(tid: str, wie: str = 'handmatig') -> dict:
    """Openstaande acties van een klant boeken: (zo nodig) ticket, notitie en tijdregel."""
    with _wl:
        s = _SESSIES.get(tid)
        if not s or not s['items']:
            return {'booked': 0}
        items = [i for i in s['items'] if not i['skip']]
        if s['mode'] == 'skip' or not items:
            s['items'] = []
            return {'booked': 0}
        if s['mode'] not in ('ticket', 'auto'):
            raise ApiFout('Kies eerst een ticket of "automatisch nieuw ticket" in de ticketbalk.')
        s['items'] = [i for i in s['items'] if i not in items and not i['skip']]   # meteen leeg: dubbel boeken kan niet
    inst = _instellingen()
    try:
        at = _at()
        ik = _ik(at)
        ticket = s['ticket']
        vorig = _vorige(s, ticket)
        alle = (vorig['items'] if vorig else []) + items          # alle acties van deze werksessie op dit ticket
        minuten = _afgerond(sum(float(i['minuten']) for i in alle), inst)
        tekst = _notitie_tekst(alle, ik['name'])
        if not ticket:
            kl = _klanten().get(tid)
            if not kl:
                raise ApiFout(f"Koppel {s['klant'] or 'deze klant'} eerst aan een Autotask-bedrijf (ticketbalk > Ticket).")
            ticket = _nieuw_ticket(at, kl['companyId'], _titel(alle, s['klant']), tekst, ik, inst, (s.get('contact') or {}).get('id'))
            ticket['door_app'] = True
            s['ticket'] = ticket
        elif ticket.get('door_app') and vorig and ticket.get('soort') != 'taak':
            # Automatisch ticket van de app: onderwerp en beschrijving bijwerken naar alle acties samen
            nieuw = _titel(alle, s['klant'])
            try:
                at.req('PATCH', 'Tickets', {'id': ticket['id'], 'title': nieuw, 'description': tekst[:7900]})
                ticket['title'] = nieuw
            except ApiFout as e:
                log.info('Ticketonderwerp bijwerken niet gelukt: %s', e)
        los_ = s.get('nootLos') or {}   # notitie van een eerdere poging waarbij de tijd niet lukte: bijwerken, geen tweede
        noot = _notitie(at, ticket['id'], 'Uitgevoerde acties', tekst, inst, vorig.get('noot') if vorig else los_.get('id') if los_.get('ticket') == ticket['id'] else None,
                        ticket.get('soort') or 'ticket')
        s['nootLos'] = {'ticket': ticket['id'], 'id': noot}
        tijd = _tijdregel(at, ticket, ik, minuten, tekst, inst, bestaand=vorig.get('tijd') if vorig else None)
        s.pop('nootLos', None)
        with _wl:
            s['vorig'] = {'ticket_id': ticket['id'], 'items': alle, 'noot': noot, 'tijd': tijd, 't': time.time(), 'minuten': minuten}
        if s['mode'] == 'auto' and inst.get('sluitAuto') and inst.get('statusKlaar') and wie.startswith('automatisch'):
            _afsluiten(at, s, inst)
        regel = {'at': datetime.now().strftime('%d-%m %H:%M'), 'klant': s['klant'], 'ticket': ticket.get('number') or ticket['id'],
                 'titel': ticket.get('title', ''), 'minuten': minuten, 'acties': len(alle), 'wie': wie + (' (bijgewerkt)' if vorig else '')}
        with _wl:   # dezelfde registratie bijgewerkt: oude regel in het overzicht vervangen
            _GEBOEKT[:] = [g for g in _GEBOEKT if not (vorig and g.get('ticket') == regel['ticket'] and g.get('sessie') == id(s))]
        regel['sessie'] = id(s)
        with _wl:
            _GEBOEKT.insert(0, regel)
            del _GEBOEKT[50:]
            s['fout'] = ''
        log.info('Autotask: %d actie(s) geboekt op %s (%d min, %s)', len(items), regel['ticket'], minuten, wie)
        return {'booked': len(items), 'minutes': minuten, 'ticket': regel['ticket'], **({'let': tijd['let']} if tijd.get('let') else {})}
    except Exception as e:
        with _wl:   # niets kwijt: terugzetten
            s['items'] = items + s['items']
            s['fout'] = str(e)[:300]
        raise


def _bewaker() -> None:
    """Boekt automatisch na een tijd zonder activiteit (als de klant een ticket of 'automatisch' heeft)."""
    while True:
        time.sleep(60)
        try:
            inst = _instellingen() if _AUTH.get('auth') else None
            if not inst or not inst.get('autoBoeken'):
                continue
            grens = time.time() - 60 * int(inst.get('inactiefMin') or 20)
            for tid, s in list(_SESSIES.items()):
                if s['items'] and s['mode'] in ('ticket', 'auto') and s['laatst'] < grens and not s['fout']:
                    try:
                        boek(tid, 'automatisch (geen activiteit)')
                    except Exception as e:  # noqa: BLE001
                        log.info('Automatisch boeken niet gelukt: %s', e)
                elif (not s['items'] and s['mode'] == 'auto' and s.get('ticket') and s['laatst'] < grens
                      and inst.get('sluitAuto') and inst.get('statusKlaar')):
                    try:
                        _afsluiten(_at(), s, inst)
                    except Exception as e:  # noqa: BLE001
                        log.info('Automatisch afsluiten niet gelukt: %s', e)
        except Exception:  # noqa: BLE001
            pass


threading.Thread(target=_bewaker, daemon=True, name='autotask').start()


# ---------------------------------------------------------------- Back-upcontrole
_BK: dict = {}          # lopende back-upcontrole van deze medewerker: {'ticket', 'start', 'items': [...]}
_bk_lock = threading.Lock()


def fout_melden(wat: str, fout: str) -> None:
    """Mislukte registratie zichtbaar maken in de werklog (tabblad Autotask)."""
    with _wl:
        _GEBOEKT.insert(0, {'at': datetime.now().strftime('%d-%m %H:%M'), 'klant': wat, 'ticket': 'MISLUKT', 'titel': fout[:200], 'minuten': 0, 'acties': 0,
                            'wie': 'fout'})
        del _GEBOEKT[50:]


def _datum_at(w) -> datetime | None:
    try:
        return datetime.fromisoformat(str(w).replace('Z', '+00:00'))
    except (TypeError, ValueError):
        return None


def bk_sessie() -> dict | None:
    with _bk_lock:
        return dict(_BK, items=list(_BK.get('items') or [])) if _BK else None


def bk_afgevinkt(klanten: list[str], uitkomst: str, opmerking: str = '') -> bool:
    """Afvinken tijdens een gestarte back-upcontrole: alleen verzamelen (niets naar Autotask, dat gebeurt bij afronden)."""
    with _bk_lock:
        if not _BK:
            return False
        nu = datetime.now().strftime('%H:%M')
        for k in klanten:
            _BK['items'] = [i for i in _BK['items'] if i['klant'] != k]   # opnieuw afvinken = laatste uitkomst telt
            _BK['items'].append({'klant': k, 'uitkomst': uitkomst, 'opmerking': opmerking, 'om': nu})
        return True


def _bk_uit(s: dict | None) -> dict | None:
    if not s:
        return None
    sec = time.time() - s['start']
    return {'ticket': s['ticket'].get('number') or s['ticket']['id'], 'titel': s['ticket'].get('title', ''), 'sinds': datetime.fromtimestamp(s['start']).strftime('%H:%M'),
            'minuten': int(sec // 60), 'afgerond': _afgerond(sec / 60), 'items': s['items']}


@api('at.bk.status')
def at_bk_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    return {'configured': _sleutel() is not None, 'session': _bk_uit(bk_sessie())}


@api('at.bk.start')
def at_bk_start(c: Ctx, b: dict) -> dict:
    """Back-upcontrole starten: intern ticket (intern bedrijf, op naam van de medewerker, In Progress)."""
    _zet_auth(c)
    with _bk_lock:
        if _BK:
            return {'session': _bk_uit(dict(_BK))}
    inst = _instellingen()
    at = _at()
    ik = _ik(at)
    titel = f"Back-upcontrole {datetime.now():%d-%m-%Y %H:%M} - {ik['name']}"
    ticket = _nieuw_ticket(at, int(inst.get('internCompanyID') or 0), titel,
                           f"Controle van de back-ups (Datto/Unitrends) door {ik['name']}. De afgevinkte klanten en de bestede tijd worden bij het afronden toegevoegd.",
                           ik, {**inst, 'issueType': inst.get('backupIssueType') or inst.get('issueType')})
    with _bk_lock:
        _BK.clear()
        _BK.update(ticket=ticket, start=time.time(), items=[], ik=ik)
    c.L(f"Back-upcontrole gestart: intern ticket {ticket.get('number') or ticket['id']}.")
    return {'session': _bk_uit(dict(_BK))}


def _bk_notitie(s: dict, ik: dict, eind: float) -> str:
    items = s['items']
    regels = [f"Back-upcontrole door {ik['name']}, {datetime.fromtimestamp(s['start']):%d-%m-%Y %H:%M} - {datetime.fromtimestamp(eind):%H:%M}.",
              f"{len(items)} klant(en) gecontroleerd: " + ', '.join(f"{n} {u.lower()}" for u in ('OK', 'Actie nodig', 'Opgelost')
                                                            if (n := len([i for i in items if i['uitkomst'] == u]))) + '.', '']
    for u in ('Actie nodig', 'Opgelost', 'OK'):
        groep = [i for i in items if i['uitkomst'] == u]
        if not groep:
            continue
        regels.append({'OK': 'In orde:', 'Actie nodig': 'Actie nodig:', 'Opgelost': 'Opgelost tijdens de controle:'}[u])
        for i in groep:
            regels.append(f"- {i['klant']} ({i['om']})" + (f": {i['opmerking']}" if i['opmerking'] else ''))
        regels.append('')
    return '\n'.join(regels).strip()[:31000]


@api('at.bk.stop')
def at_bk_stop(c: Ctx, b: dict) -> dict:
    """Back-upcontrole afronden: één notitie met alle afgevinkte klanten, één tijdregel met de totale tijd
    (start tot afronden, per kwartier naar boven) en het ticket afsluiten. Met cancel: alleen stoppen."""
    _zet_auth(c)
    with _bk_lock:
        s = dict(_BK) if _BK else None
    if not s:
        raise ApiFout('Er loopt geen back-upcontrole.')
    inst = _instellingen()
    at = _at()
    ik = s.get('ik') or _ik(at)
    ticket = s['ticket']
    eind = time.time()
    if b.get('cancel') or not s['items']:
        try:
            _notitie(at, ticket['id'], 'Back-upcontrole geannuleerd', 'Back-upcontrole gestopt zonder afgevinkte klanten.', inst)
            at.req('PATCH', 'Tickets', {'id': ticket['id'], 'status': inst.get('statusKlaar') or min(_klaar(at, 'Tickets'))})
        except ApiFout as e:
            log.info('Back-upcontrole annuleren: %s', e)
        with _bk_lock:
            _BK.clear()
        c.L('Back-upcontrole gestopt zonder registratie.')
        return {'booked': 0}
    tekst = _bk_notitie(s, ik, eind)
    minuten = _afgerond((eind - s['start']) / 60)
    noot = _notitie(at, ticket['id'], f"Back-upcontrole: {len(s['items'])} klant(en)", tekst, inst, s.get('noot'))
    with _bk_lock:
        if _BK:
            _BK['noot'] = noot   # lukt de tijd niet, dan werkt een tweede poging deze notitie bij
    _tijdregel(at, ticket, ik, minuten, tekst, inst, inst.get('backupBillingCodeID'), start=datetime.fromtimestamp(s['start'], timezone.utc).replace(microsecond=0))
    try:
        at.req('PATCH', 'Tickets', {'id': ticket['id'], 'description': tekst[:7900], 'status': inst.get('statusKlaar') or min(_klaar(at, 'Tickets'))})
    except ApiFout as e:
        log.info('Back-upticket afsluiten niet gelukt: %s', e)
    with _bk_lock:
        _BK.clear()
    nr = ticket.get('number') or ticket['id']
    with _wl:
        _GEBOEKT.insert(0, {'at': datetime.now().strftime('%d-%m %H:%M'), 'klant': 'Intern (back-upcontrole)', 'ticket': nr, 'titel': ticket.get('title', ''),
                            'minuten': minuten, 'acties': len(s['items']), 'wie': 'back-upcontrole'})
        del _GEBOEKT[50:]
    c.L(f"Back-upcontrole afgerond: {len(s['items'])} klant(en), {minuten} min geboekt op ticket {nr} (afgesloten).")
    return {'booked': len(s['items']), 'minutes': minuten, 'ticket': nr}


# ---------------------------------------------------------------- API voor de interface
def _sessie_uit(s: dict) -> dict:
    nieuw = sum(float(i['minuten']) for i in s['items'] if not i['skip'])
    vorig = _vorige(s, s.get('ticket'))
    eerder = sum(float(i['minuten']) for i in vorig['items']) if vorig else 0
    return {'mode': s['mode'], 'ticket': s['ticket'], 'klant': s['klant'], 'fout': s['fout'], 'items': s['items'], 'minuten': nieuw,
            'contact': s.get('contact'), 'contactGekozen': 'contact' in s, 'licentie': bool(s.get('licentie')),
            'afgerond': _afgerond(nieuw + eerder) if nieuw else 0,
            'eerder': {'minuten': eerder, 'geboekt': vorig['minuten'], 'om': datetime.fromtimestamp(vorig['t']).strftime('%H:%M'), 'acties': len(vorig['items'])} if vorig else None}


@api('at.status')
def at_status(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    gekoppeld = _sleutel() is not None
    uit = {'admin': is_directie(c.staat), 'configured': gekoppeld, 'settings': _instellingen(), 'customers': _klanten(), 'booked': _GEBOEKT[:20], 'me': None, 'error': ''}
    if gekoppeld and b.get('me'):
        try:
            uit['me'] = _ik(_at())
        except ApiFout as e:
            uit['error'] = str(e)
    if c.tid:
        s = _sessie(c.tid)
        uit['session'] = _sessie_uit(s)
        uit['company'] = _klanten().get(c.tid)
    uit['open'] = [{'tid': t, 'klant': s['klant'], 'aantal': len([i for i in s['items'] if not i['skip']]), 'mode': s['mode']}
                   for t, s in _SESSIES.items() if s['items']]
    return uit


@api('at.keys.set')
def at_keys_set(c: Ctx, b: dict) -> dict:
    eis_autotask(c)
    _zet_auth(c)
    g, geheim, code = (str(b.get(k) or '').strip() for k in ('user', 'secret', 'code'))
    if not (g and geheim and code):
        raise ApiFout('Vul gebruikersnaam, secret en integratiecode (Tracking Identifier) in.')
    at = Autotask(g, geheim, code)
    at.query('Resources', [{'op': 'eq', 'field': 'isActive', 'value': True}], ['id'], 1)   # test
    GEDEELD.schrijf_raw('backup-autotask', json.dumps({'a': g, 'b': json.dumps({'secret': geheim, 'code': code})}))
    GEDEELD.cache.pop('autotask', None)
    _AT.clear()
    c.L('Autotask gekoppeld (gedeeld met alle Justdata-collega\'s).')
    return {}


@api('at.keys.delete')
def at_keys_delete(c: Ctx, b: dict) -> dict:
    eis_autotask(c)
    _zet_auth(c)
    GEDEELD.schrijf_raw('backup-autotask', None)
    GEDEELD.cache.pop('autotask', None)
    _AT.clear()
    c.L('Autotask-koppeling verwijderd (voor iedereen).')
    return {}


@api('at.opties')
def at_opties(c: Ctx, b: dict) -> dict:
    """Keuzelijsten voor de instellingen (uit Autotask zelf)."""
    eis_autotask(c)
    _zet_auth(c)
    at = _at()
    t = at.picklists('Tickets')
    n = at.picklists('TicketNotes')
    werk = at.query('BillingCodes', [{'op': 'eq', 'field': 'useType', 'value': 1}, {'op': 'eq', 'field': 'isActive', 'value': True}], ['id', 'name'], 500)
    return {'status': t.get('status', []), 'priority': t.get('priority', []), 'queueID': t.get('queueID', []), 'issueType': t.get('issueType', []),
            'subIssueType': t.get('subIssueType', []), 'source': t.get('source', []), 'ticketCategory': t.get('ticketCategory', []),
            'noteType': n.get('noteType', []), 'publish': n.get('publish', []), 'billingCodes': [{'value': w['id'], 'label': w['name']} for w in werk]}


@api('at.settings.save')
def at_settings_save(c: Ctx, b: dict) -> dict:
    eis_autotask(c)
    _zet_auth(c)
    inst = {k: b['settings'].get(k) for k in STANDAARD_INSTELLINGEN if k in (b.get('settings') or {})}
    from .h_afwijkingen import muteer
    muteer('autotask-instellingen', lambda d: d.update(inst))   # wat het scherm niet meestuurt (bijv. de tweede lijn) blijft staan
    c.L('Autotask-instellingen opgeslagen (voor iedereen).')
    return {}


@api('at.bedrijven')
def at_bedrijven(c: Ctx, b: dict) -> dict:
    """Autotask-bedrijven zoeken op naam; zonder zoektekst voorstellen op basis van de domeinen/naam van de klant."""
    _zet_auth(c)
    at = _at()
    q = str(b.get('q') or '').strip()
    velden = ['id', 'companyName', 'webAddress', 'isActive']
    if q:
        r = at.query('Companies', [{'op': 'contains', 'field': 'companyName', 'value': q}, {'op': 'eq', 'field': 'isActive', 'value': True}], velden, 25)
    else:
        tid = str(b.get('tid') or c.tid or '')
        t = c.staat.tenants.get(tid) if tid else None
        doms = [d['id'] for d in (t.domeinen if t else []) if not d['id'].lower().endswith('.onmicrosoft.com')][:10]
        if not doms and b.get('domain') and not str(b['domain']).lower().endswith('.onmicrosoft.com'):
            doms = [str(b['domain'])]
        r = []
        if doms:
            r = at.query('Companies', [{'op': 'or', 'items': [{'op': 'contains', 'field': 'webAddress', 'value': d} for d in doms]},
                                       {'op': 'eq', 'field': 'isActive', 'value': True}], velden, 10)
        naam = (t.naam if t else '') or str(b.get('name') or '')
        if not r and naam:
            woord = max(re.split(r'[\s,.]+', naam.strip()), key=len)
            r = at.query('Companies', [{'op': 'contains', 'field': 'companyName', 'value': woord}, {'op': 'eq', 'field': 'isActive', 'value': True}], velden, 10)
    return {'companies': [{'id': x['id'], 'name': x.get('companyName', ''), 'web': x.get('webAddress') or ''} for x in r]}


@api('at.klantnamen')
def at_klantnamen(c: Ctx, b: dict) -> dict:
    """{tid: Autotask-naam} uit de klantkoppeling: zoeken op de Autotask-naam vindt ook de Microsoft-klant (bijv. een handelsnaam
    die in Microsoft anders heet). Alleen gekoppelde klanten."""
    from .rechten import is_justdata
    if not is_justdata(c.staat):
        return {'names': {}}
    return {'names': {t: str(k.get('name') or '') for t, k in _klanten().items() if k.get('name')}}


@api('at.klant.set')
def at_klant_set(c: Ctx, b: dict) -> dict:
    from .h_backup import wijzig_vers
    _zet_auth(c)
    tid = str(b.get('tid') or c.tid)
    if b.get('companyId') is None:
        wijzig_vers('autotask-klanten', lambda alle: alle.pop(tid, None), g=GEDEELD)   # vers: anders gaat de keuze van een collega verloren
    else:
        w = {'companyId': int(b['companyId']), 'name': str(b.get('name') or ''), 'tenant': str(b.get('tenantName') or '')}
        wijzig_vers('autotask-klanten', lambda alle: alle.__setitem__(tid, w), g=GEDEELD)
    c.L(f"Klant gekoppeld aan Autotask-bedrijf {b.get('name') or ''}." if b.get('companyId') is not None else 'Klantkoppeling verwijderd.')
    return {}



# ---------------------------------------------------------------- Lijstcache (tickets/projecttaken per bedrijf)
# Autotask is traag (1-3 s per opvraging). Bekende lijst direct tonen en op de achtergrond verversen ('stale': de
# interface vraagt dan meteen de verse lijst op). Na het aanmaken van een ticket wordt de cache van het bedrijf gewist.
_LIJST: dict = {}
_lijst_lock = threading.Lock()
LIJST_VERS = 45          # seconden: binnen deze tijd geldt de lijst als actueel
LIJST_MAX = 15 * 60      # tot deze leeftijd: direct tonen + verversen


def _lijst(sleutel: tuple, fn, vers: bool = False) -> tuple[dict, bool]:
    with _lijst_lock:
        item = _LIJST.get(sleutel)
    leeftijd = time.time() - item[0] if item else 1e9
    if item and not vers and leeftijd < LIJST_VERS:
        return item[1], False
    if item and not vers and leeftijd < LIJST_MAX:
        def ververs():
            try:
                _LIJST[sleutel] = (time.time(), fn())
            except Exception as e:  # noqa: BLE001
                log.info('Autotask-lijst verversen: %s', str(e)[:160])
        threading.Thread(target=achtergrond_fn(ververs), daemon=True).start()
        return item[1], True
    res = fn()
    with _lijst_lock:
        _LIJST[sleutel] = (time.time(), res)
    return res, False


def lijst_wissen(company=None, soorten: tuple | None = None) -> None:
    with _lijst_lock:
        for k in [k for k in _LIJST if (company is None or k[1] == company) and (soorten is None or k[0] in soorten)]:
            _LIJST.pop(k, None)


def opwarmen_klant(tid: str) -> None:
    """Bij het openen van een klant (achtergrond): open tickets en projecttaken alvast ophalen."""
    try:
        if not is_justdata(SimpleNamespace(auth=_AUTH.get('auth'))) or not _sleutel():
            return
        kl = _klanten().get(tid)
        if not kl:
            return
        at = _at()
        for soort, fn in (('t', lambda: _tickets_ophalen(at, kl['companyId'], '')), ('p', lambda: _taken_ophalen(at, kl['companyId'], '')),
                          ('c', lambda: _contacten_ophalen(at, kl['companyId']))):
            _lijst((soort, kl['companyId'], ''), fn)
    except Exception as e:  # noqa: BLE001
        log.info('Autotask vooraf laden: %s', str(e)[:160])


@api('at.tickets')
def at_tickets(c: Ctx, b: dict) -> dict:
    """Open tickets van de gekoppelde klant, of zoeken op ticketnummer."""
    _zet_auth(c)
    at = _at()
    q = str(b.get('q') or '').strip()
    if re.match(r'^T\d{8}\.\d+$', q, re.I):
        return _tickets_uit(at, at.query('Tickets', [{'op': 'eq', 'field': 'ticketNumber', 'value': q.upper()}], _TICKETVELDEN, 5))
    kl = {'companyId': int(b['companyId'])} if _heeft_bedrijf(b) else _klanten().get(c.tid)   # meekijken: elk bedrijf (ook 0 = intern)
    if not kl:
        return {'tickets': [], 'needCompany': True}
    res, oud = _lijst(('t', kl['companyId'], q), lambda: _tickets_ophalen(at, kl['companyId'], q), bool(b.get('fresh')))
    return {**res, 'stale': oud}


_TICKETVELDEN = ['id', 'ticketNumber', 'title', 'status', 'assignedResourceID', 'assignedResourceroleID', 'companyID', 'createDate', 'lastActivityDate']


def _tickets_ophalen(at: Autotask, company: int, q: str) -> dict:
    inst = _instellingen()
    f = [{'op': 'eq', 'field': 'companyID', 'value': company}]
    for w in _klaar(at, 'Tickets') | ({inst['statusKlaar']} if inst.get('statusKlaar') else set()):
        f.append({'op': 'noteq', 'field': 'status', 'value': w})
    if q:
        f.append({'op': 'contains', 'field': 'title', 'value': q})
    return _tickets_uit(at, at.query('Tickets', f, _TICKETVELDEN, 500))


def _tickets_uit(at: Autotask, r: list) -> dict:
    statussen = {str(p['value']): p['label'] for p in at.picklists('Tickets').get('status', [])}
    # Nieuwste eerst (aanmaakdatum, dan ticketnummer)
    r.sort(key=lambda x: (str(x.get('createDate') or ''), int(x.get('id') or 0)), reverse=True)
    mij = (_AT.get('me') or {}).get('id')
    return {'tickets': [{'id': x['id'], 'number': x.get('ticketNumber', ''), 'title': x.get('title', ''), 'status': statussen.get(str(x.get('status')), x.get('status')),
                         'created': str(x.get('createDate') or '')[:10], 'assignedResourceroleID': x.get('assignedResourceroleID'),
                         'mine': mij is not None and x.get('assignedResourceID') == mij}
                        for x in r[:100]]}


_KLAAR_WOORDEN = ('complete', 'completed', 'voltooid', 'afgerond', 'gesloten', 'closed', 'done')


def _klaar(at: Autotask, entiteit: str) -> set:
    """Statuswaarde(n) die 'afgerond' betekenen (Autotask: Complete = 5), uit de picklist."""
    w = {p['value'] for p in at.picklists(entiteit).get('status', []) if str(p.get('label') or '').strip().lower() in _KLAAR_WOORDEN}
    return w or {5}


@api('at.taken')
def at_taken(c: Ctx, b: dict) -> dict:
    """Open projecttaken van de gekoppelde klant (open projecten, nieuwste eerst), optioneel zoeken in taak/project."""
    _zet_auth(c)
    at = _at()
    kl = _klanten().get(c.tid)
    if not kl:
        return {'tasks': [], 'needCompany': True}
    q = str(b.get('q') or '').strip().lower()
    res, oud = _lijst(('p', kl['companyId'], q), lambda: _taken_ophalen(at, kl['companyId'], q), bool(b.get('fresh')))
    return {**res, 'stale': oud}


def _taken_ophalen(at: Autotask, company: int, q: str) -> dict:
    kl = {'companyId': company}
    pf = [{'op': 'eq', 'field': 'companyID', 'value': kl['companyId']}]
    for w in _klaar(at, 'Projects'):
        pf.append({'op': 'noteq', 'field': 'status', 'value': w})
    projecten = at.query('Projects', pf, ['id', 'projectName', 'projectNumber', 'status', 'createDateTime', 'startDateTime'], 500)
    if not projecten:
        return {'tasks': [], 'projects': []}
    pinfo = {p['id']: p for p in projecten}
    tf = [{'op': 'in', 'field': 'projectID', 'value': list(pinfo)[:500]}]
    for w in _klaar(at, 'Tasks'):
        tf.append({'op': 'noteq', 'field': 'status', 'value': w})
    taken = at.query('Tasks', tf, ['id', 'title', 'taskNumber', 'projectID', 'status', 'assignedResourceID', 'assignedResourceRoleID',
                                   'createDateTime', 'startDateTime', 'endDateTime'], 500, 2000)
    statussen = {str(p['value']): p['label'] for p in at.picklists('Tasks').get('status', [])}
    mij = (_AT.get('me') or {}).get('id')
    uit = []
    for t in taken:
        p = pinfo.get(t.get('projectID')) or {}
        naam = p.get('projectName') or ''
        if q and q not in f"{t.get('title', '')} {naam} {t.get('taskNumber', '')} {p.get('projectNumber', '')}".lower():
            continue
        uit.append({'id': t['id'], 'soort': 'taak', 'number': t.get('taskNumber') or p.get('projectNumber') or '', 'title': t.get('title', ''),
                    'projectId': t.get('projectID'), 'project': naam, 'projectNumber': p.get('projectNumber') or '', 'status': statussen.get(str(t.get('status')), t.get('status')),
                    'assignedResourceroleID': t.get('assignedResourceRoleID'), 'mine': mij is not None and t.get('assignedResourceID') == mij,
                    '_p': str(p.get('createDateTime') or p.get('startDateTime') or ''), '_t': str(t.get('createDateTime') or '')})
    # Nieuwste projecten eerst, binnen een project de nieuwste taken eerst
    uit.sort(key=lambda x: (x['_p'], x['_t'], x['id']), reverse=True)
    for x in uit:
        x.pop('_p'), x.pop('_t')
    # Alle open projecten (nieuwste eerst) met het aantal open taken: de interface toont eerst het project, dan de taken
    pstatus = {str(p['value']): p['label'] for p in at.picklists('Projects').get('status', [])}
    aantal: dict = {}
    for x in uit:
        aantal[x['projectId']] = aantal.get(x['projectId'], 0) + 1
    projecten.sort(key=lambda p: (str(p.get('createDateTime') or p.get('startDateTime') or ''), p['id']), reverse=True)
    plijst = [{'id': p['id'], 'name': p.get('projectName') or f"Project {p['id']}", 'number': p.get('projectNumber') or '',
               'status': pstatus.get(str(p.get('status')), p.get('status')), 'open': aantal.get(p['id'], 0)}
              for p in projecten if not q or aantal.get(p['id']) or q in f"{p.get('projectName', '')} {p.get('projectNumber', '')}".lower()]
    return {'tasks': uit[:1000], 'projects': plijst}


@api('at.sessie.set')
def at_sessie_set(c: Ctx, b: dict) -> dict:
    """Ticketbalk: modus (ticket/auto/skip) en eventueel het gekozen ticket voor de huidige klant."""
    if not c.tid:
        raise ApiFout('Kies eerst een klant.')
    s = _sessie(c.tid, c.t.naam if c.tid in c.staat.tenants else '')
    mode = b.get('mode')
    if mode not in ('ticket', 'auto', 'skip'):
        raise ApiFout('Onbekende keuze.')
    with _wl:
        s['mode'] = mode
        s['fout'] = ''
        if mode == 'ticket':
            t = b.get('ticket') or {}
            if not t.get('id'):
                raise ApiFout('Kies een ticket of projecttaak.')
            s['ticket'] = {'id': int(t['id']), 'number': t.get('number', ''), 'title': t.get('title', ''), 'assignedResourceroleID': t.get('assignedResourceroleID'),
                           'soort': 'taak' if t.get('soort') == 'taak' else 'ticket', 'project': t.get('project', ''), 'projectId': t.get('projectId')}
        elif mode == 'auto':
            s['ticket'] = None
            if 'contact' in b:
                s['contact'] = _contact_schoon(b.get('contact'))
        else:
            s['ticket'] = None
            s['items'] = []
        if mode != 'auto':
            s.pop('contact', None)
    if mode == 'ticket':
        from .h_inlog import lever
        lever(c.tid, s['ticket'])
    if mode == 'ticket' and is_justdata(c.staat):   # het gekozen ticket = waar je aan werkt: zelfde timer en koppeling als overal in de app
        from .h_ticketlog import tl_actief_set, voeg
        k_ = s['ticket']
        tl_actief_set(c, {'ticket': {'id': k_['id'], 'number': k_['number'], 'title': k_['title'], 'soort': k_['soort'], 'project': k_['project'],
                                     'projectId': k_.get('projectId'), 'company': s['klant']}})
        with _wl:
            wachtend = [i for i in s['items'] if not i['skip']]
            s['items'] = []
        for i in wachtend:   # wat al gedaan was voordat het ticket gekozen werd
            voeg(k_['id'], f"Microsoft 365 ({s['klant']}) - {i['label']}: {i['tekst']}"[:1500], nummer=k_['number'], soort=k_['soort'])
    elif mode == 'auto' and 'contact' in s and s['items']:
        threading.Thread(target=_auto_ticket, args=(c.tid,), daemon=True, name='autoticket').start()
    return _sessie_uit(s)


# ---------------------------------------------------------------- Contactpersonen (automatisch ticket)
# De app weet niet wie de aanvraag deed: bij een automatisch ticket kiest de medewerker de contactpersoon
# (of maakt die aan, of kiest bewust 'geen'). Niet gekozen = ticket zonder contactpersoon.
_CONTACTVELDEN = ['id', 'firstName', 'lastName', 'emailAddress', 'phone', 'mobilePhone', 'title', 'isActive']
_MAIL = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def _contact_schoon(c) -> dict | None:
    if not isinstance(c, dict) or not c.get('id'):
        return None
    return {'id': int(c['id']), 'name': str(c.get('name') or '')[:120], 'email': str(c.get('email') or '')[:200]}


def _contact_uit(x: dict) -> dict:
    return {'id': x['id'], 'name': f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip() or x.get('emailAddress') or f"Contact {x['id']}",
            'email': x.get('emailAddress') or '', 'phone': x.get('phone') or x.get('mobilePhone') or '', 'title': x.get('title') or ''}


def _contacten_ophalen(at: Autotask, company: int) -> dict:
    r = at.query('Contacts', [{'op': 'eq', 'field': 'companyID', 'value': company}, {'op': 'eq', 'field': 'isActive', 'value': 1}],
                 _CONTACTVELDEN, 500, 2000)
    uit = [_contact_uit(x) for x in r]
    uit.sort(key=lambda x: x['name'].lower())
    return {'contacts': uit}


@api('at.contacten')
def at_contacten(c: Ctx, b: dict) -> dict:
    """Actieve contactpersonen van het gekoppelde Autotask-bedrijf (lijstcache: direct tonen, op de achtergrond verversen)."""
    _zet_auth(c)
    kl = ({'companyId': int(b['companyId']), 'name': str(b.get('companyName') or '')} if _heeft_bedrijf(b) else _klanten().get(c.tid))   # Servicedesk: elk bedrijf
    if not kl:
        return {'contacts': [], 'needCompany': True}
    at = _at()
    res, oud = _lijst(('c', kl['companyId'], ''), lambda: _contacten_ophalen(at, kl['companyId']), bool(b.get('fresh')))
    return {**res, 'stale': oud}


@api('at.contact.nieuw')
def at_contact_nieuw(c: Ctx, b: dict) -> dict:
    """Nieuwe contactpersoon bij het Autotask-bedrijf: voornaam en achternaam verplicht; e-mail, telefoon en mobiel optioneel
    (niet iedereen die belt geeft een e-mailadres). Bestaat het e-mailadres al bij dit bedrijf, dan wordt die contactpersoon gebruikt."""
    _zet_auth(c)
    kl = ({'companyId': int(b['companyId']), 'name': str(b.get('companyName') or '')} if _heeft_bedrijf(b) else _klanten().get(c.tid))   # Servicedesk: elk bedrijf
    if not kl:
        raise ApiFout('Koppel deze klant eerst aan een Autotask-bedrijf.')
    voor, achter, mail, tel, mobiel = (str(b.get(k) or '').strip() for k in ('firstName', 'lastName', 'email', 'phone', 'mobile'))
    if not voor or not achter:
        raise ApiFout('Vul voornaam en achternaam in.')
    if mail and not _MAIL.match(mail):
        raise ApiFout('Het e-mailadres klopt niet (of laat het leeg).')
    if tel and not mobiel and re.match(r'^(\+?316|00316|06)', re.sub(r'[\s-]', '', tel)):   # 06-nummer = mobiel
        tel, mobiel = '', tel
    at = _at()
    if mail:
        bestaand = at.query('Contacts', [{'op': 'eq', 'field': 'companyID', 'value': kl['companyId']}, {'op': 'eq', 'field': 'emailAddress', 'value': mail}],
                            _CONTACTVELDEN, 5)
        if bestaand:
            x = _contact_uit(bestaand[0])
            c.L(f"Contactpersoon {x['name']} bestond al bij {kl.get('name') or 'dit bedrijf'}; die wordt gebruikt.")
            return {'contact': x, 'existed': True}
    body = {'companyID': kl['companyId'], 'firstName': voor[:50], 'lastName': achter[:50], 'isActive': 1}
    if mail:
        body['emailAddress'] = mail[:254]
    if tel:
        body['phone'] = tel[:25]
    if mobiel:
        body['mobilePhone'] = mobiel[:25]
    try:
        r = at.req('POST', f"Companies/{kl['companyId']}/Contacts", body)
    except ApiFout as e:
        if e.status in (404, 405):   # oudere zone zonder child-URL: terugval op het entiteit-eindpunt
            r = at.req('POST', 'Contacts', body)
        else:
            raise
    nid = r.get('itemId') or (r.get('item') or {}).get('id')
    lijst_wissen(kl['companyId'], ('c',))
    x = {'id': nid, 'name': f'{voor} {achter}', 'email': mail, 'phone': tel or mobiel, 'title': ''}
    c.L(f"Contactpersoon {x['name']} aangemaakt bij {kl.get('name') or 'het Autotask-bedrijf'}.")
    return {'contact': x, 'existed': False}


@api('at.sessie.contact')
def at_sessie_contact(c: Ctx, b: dict) -> dict:
    """Contactpersoon voor het automatische ticket kiezen of wijzigen (None = geen contactpersoon).
    Is het ticket al door de app aangemaakt, dan wordt de contactpersoon daar ook bijgewerkt."""
    if not c.tid:
        raise ApiFout('Kies eerst een klant.')
    s = _sessie(c.tid)
    contact = _contact_schoon(b.get('contact'))
    with _wl:
        s['contact'] = contact
        t = s.get('ticket')
    if s['mode'] == 'auto' and not t and s['items']:
        threading.Thread(target=_auto_ticket, args=(c.tid,), daemon=True, name='autoticket').start()
    if t and t.get('door_app') and t.get('soort') != 'taak':
        _zet_auth(c)
        try:
            _at().req('PATCH', 'Tickets', {'id': t['id'], 'contactID': contact['id'] if contact else None})
        except ApiFout as e:
            log.info('Contactpersoon op ticket bijwerken niet gelukt: %s', e)
            raise ApiFout(f'Contactpersoon kon niet op ticket {t.get("number") or t["id"]} gezet worden: {e}') from None
    return _sessie_uit(s)


@api('at.sessie.item')
def at_sessie_item(c: Ctx, b: dict) -> dict:
    s = _sessie(str(b.get('tid') or c.tid))
    with _wl:
        for i in s['items']:
            if i['id'] == b.get('id'):
                if b.get('remove'):
                    s['items'].remove(i)
                    break
                if 'minuten' in b:
                    i['minuten'] = max(0, min(480, float(b['minuten'] or 0)))
                if 'skip' in b:
                    i['skip'] = bool(b['skip'])
    return _sessie_uit(s)


@api('at.boek')
def at_boek(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    tid = str(b.get('tid') or c.tid)
    s = _SESSIES.get(tid)
    ticket = (s or {}).get('ticket')
    if b.get('wissel') and s and s['mode'] not in ('ticket', 'auto', 'skip'):   # nog geen ticket gekozen: de acties blijven in de werklog staan
        n = len([i for i in s['items'] if not i['skip']])
        return {'booked': 0, 'wacht': n, 'klant': s.get('klant') or ''}
    sluit, wijz = b.get('sluit'), None
    if sluit in ('complete', 'invoice') and ticket and ticket.get('soort') != 'taak':   # eerst controleren, dan pas boeken
        from .h_afsluiten import eis, heeft_tijd
        eis(_at(), ticket['id'], sluit, b.get('toch'))
        if not any(not i['skip'] for i in s['items']) and not heeft_tijd(_at(), ticket['id']):
            raise ApiFout("Op dit ticket staat nog geen tijd. Open het ticket en rond het daar af: boek de tijd of kies bij 'Geen tijd' waarom dat niet nodig is.")
        if sluit == 'invoice':
            from .h_licenties import afronden_controleren
            wijz = afronden_controleren(ticket['id'], b.get('changes'))
    r = boek(tid, 'handmatig' if not b.get('wissel') else 'bij wisselen van klant')
    if r.get('booked'):
        c.L(f"{r['booked']} actie(s) geboekt op Autotask-ticket {r['ticket']} ({r['minutes']} min).")
    if r.get('let'):
        c.L(f"Let op: {r['let']}")
    # Direct afronden: 'complete' (incident) of 'invoice' (Ready to Invoice, licentiewijziging) met oplossing
    if sluit in ('complete', 'invoice') and s and (s.get('ticket') or ticket) and (s.get('ticket') or ticket).get('soort') != 'taak':
        t = s.get('ticket') or ticket
        if not ticket:   # automatisch ticket: bestaat pas na het boeken
            from .h_afsluiten import eis
            eis(_at(), t['id'], sluit, True)
        at = _at()
        inst = _instellingen()
        status = eindstatussen(at, inst)[sluit]
        if status is None:
            raise ApiFout('Deze status bestaat niet in Autotask.' if sluit == 'complete' else "De status 'Ready to Invoice' bestaat niet in Autotask.")
        if sluit == 'invoice' and wijz is None:   # automatisch ticket: dat bestaat pas na het boeken
            from .h_licenties import afronden_controleren
            wijz = afronden_controleren(t['id'], b.get('changes'))
        body = {'id': t['id'], 'status': status}
        if str(b.get('resolution') or '').strip():
            body['resolution'] = str(b['resolution']).strip()[:7900]
        at.req('PATCH', 'Tickets', body)
        with _wl:
            s['ticket'] = None
            s['vorig'] = None
            s['licentie'] = False
            if s['mode'] == 'ticket':
                s['mode'] = None
        if wijz:
            from .h_licenties import afronden_vastleggen
            afronden_vastleggen(c, at, t['id'], wijz)
        c.L(f"Ticket {t.get('number') or t['id']} afgesloten ({'Ready to Invoice' if sluit == 'invoice' else 'Complete'}).")
        r['closed'] = sluit
    return r


@api('at.medewerkers')
def at_medewerkers(c: Ctx, b: dict) -> dict:
    """Actieve Autotask-medewerkers (voor de keuzelijst) en de huidige koppelingen login -> medewerker."""
    eis_autotask(c)
    _zet_auth(c)
    at = _at()
    return {'resources': medewerkers(at), 'mapping': _medewerkers()}


@api('at.medewerker.set')
def at_medewerker_set(c: Ctx, b: dict) -> dict:
    eis_autotask(c)
    _zet_auth(c)
    mail = str(b.get('email') or '').strip().lower()
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[a-z]{2,}', mail):
        raise ApiFout('Vul een geldig e-mailadres (Microsoft-login) in.')
    from .h_afwijkingen import muteer

    def doe(alle):
        if b.get('resourceId') is None:
            alle.pop(mail, None)
        else:
            alle[mail] = {'id': int(b['resourceId']), 'name': str(b.get('name') or '')}
            if b.get('roleId'):
                alle[mail]['roleId'] = int(b['roleId'])   # gedeelde servicedesk-resource: eigen rol
        return alle
    alle = muteer('autotask-medewerkers', doe)
    _AT.pop('me', None)
    from . import lokaal
    lokaal.wis(_IK_BESTAND)   # koppeling gewijzigd: niet de oude medewerker van schijf gebruiken
    c.L(f"{mail} boekt voortaan als {b.get('name')} in Autotask." if b.get('resourceId') is not None else f'Koppeling van {mail} verwijderd.')
    return {'mapping': alle}


def vergeet() -> None:
    """Afmelden: Autotask-client (sleutels), medewerker, lijsten, werklog en back-upsessie uit het geheugen."""
    with _at_lock:
        _AT.clear()
    lijst_wissen()
    with _bk_lock:
        _BK.clear()
    with _wl:
        _SESSIES.clear()
        _GEBOEKT.clear()
