"""Datto RMM: open monitormeldingen, geinstalleerde software en Patch Now.

Paden en velden komen uit de openbare OpenAPI-beschrijving (https://concord-api.centrastage.net/api/v3/api-docs/Datto-RMM, 01-2027):
- GET /v2/account/alerts/open en /v2/device/{uid}/alerts/open -> {pageDetails, alerts}. Meldingen hebben een eigen, lager paginamaximum
  ('except alerts pagination'), dus pagina's van 100 en nextPageUrl volgen.
- POST /v2/alert/{uid}/resolve zonder body; daarna GET /v2/alert/{uid} om na te lezen: alleen wat Datto als opgelost teruggeeft, heet opgelost.
- GET /v2/audit/device/{uid}/software -> {software: [{name, version}]}; 400 = geen gewone computer (printer, ESXi).
- PUT /v2/device/{uid}/patch-now {policyUid}; 422 = geen Windows, of het beleid hoort niet bij dit apparaat, staat uit of controleert alleen.
  Datto zegt alleen dat de opdracht is aangenomen, niet dat er iets is geinstalleerd.
alertContext verschilt per soort monitor en de waarden van '@class' staan niet in de beschrijving: herkennen aan de eigenschappen.
NIET getest met een echte Datto RMM.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import datetime, timezone

from . import h_rmm as R
from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth
from .rechten import alleen_administratie, is_directie

log = logging.getLogger('m365beheer')
PAGINA, MAX_PAG = 100, 50
BULK = 50                 # per aanroep; het scherm stuurt meer meldingen in porties
VERS = 60                 # seconden dat de lijst over alle klanten wordt hergebruikt
_LIJST: dict = {}         # 't', 'rijen', 'afgekapt'
_LIJST_SLOT = threading.Lock()
_SOFT: dict = {}          # uid -> (tijd, lijst)
ERNST = {'critical': ('Kritiek', 0), 'high': ('Hoog', 1), 'moderate': ('Gemiddeld', 2), 'low': ('Laag', 3), 'information': ('Informatie', 4)}


def vergeet() -> None:
    _LIJST.clear()
    _SOFT.clear()


def _uid(w, wat: str = 'apparaat') -> str:
    w = str(w or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9-]{0,63}', w):
        raise ApiFout(f'Geen geldig kenmerk van dit {wat}. Ververs het scherm en probeer het opnieuw.')
    return w


def _geen_administratie(c: Ctx) -> None:
    if alleen_administratie(c.staat):
        raise ApiFout('Dit kan alleen met een account van een medewerker van de servicedesk.', 403)


# ---------------------------------------------------------------- een melding in gewone taal
def _datum(w) -> datetime | None:
    """Datum van Datto: tekst (ISO) of een getal in seconden of milliseconden."""
    try:
        if isinstance(w, (int, float)) or str(w or '').isdigit():
            n = float(w)
            return datetime.fromtimestamp(n / 1000 if n > 1e11 else n, timezone.utc)
        if not w:
            return None
        t = re.sub(r'([+-]\d\d)(\d\d)$', r'\1:\2', str(w).strip().replace('Z', '+00:00'))
        d = datetime.fromisoformat(t)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (ValueError, OSError, OverflowError):
        return None


def _nl(d: datetime | None) -> str:
    return d.astimezone().strftime('%d-%m-%Y %H:%M') if d else ''


def _getal(w) -> str:
    try:
        return f'{float(w):.1f}'.rstrip('0').rstrip('.').replace('.', ',')
    except (TypeError, ValueError):
        return str(w)


def _plat(w, n: int = 300) -> str:
    t = ' '.join(str(w or '').split())
    return t if len(t) <= n else t[:n].rsplit(' ', 1)[0] + ' ...'


STATUS = {'STOPPED': 'is gestopt', 'STARTPENDING': 'is aan het starten', 'STOPPENDING': 'is aan het stoppen', 'RUNNING': 'draait',
          'CONTINUEPENDING': 'gaat verder', 'PAUSEPENDING': 'is aan het pauzeren', 'PAUSED': 'staat op pauze'}
AV = {'NOTDETECTED': 'geen antivirus gevonden', 'NOTRUNNING': 'de antivirus draait niet', 'RUNNINGNOTUPTODATE': 'de antivirus is niet bijgewerkt'}
BRON = {'CPU': ('Processor', '%'), 'MEMORY': ('Geheugen', '%'), 'TEMPERATURE': ('Temperatuur', ' graden'), 'FAN': ('Ventilator', ''),
        'DISKHEALTH': ('Gezondheid van de schijf', ''), 'PSU': ('Voeding', ''), 'SNMP_THROUGHPUT': ('Netwerkverkeer', '')}
BESTAND = {'ABOVE_THRESHOLD': 'is groter dan de grens', 'BELOW_THRESHOLD': 'is kleiner dan de grens', 'REMOVED': 'is verwijderd', 'CREATED': 'is aangemaakt'}
# naam van de soort als de eigenschappen niet genoeg zeggen (stuk van '@class' -> tekst)
SOORT = (('onlineoffline', 'Online of offline'), ('diskusage', 'Schijfruimte'), ('diskhealth', 'Gezondheid van de schijf'), ('eventlog', 'Windows-logboek'),
         ('resourceusage', 'Belasting'), ('ransom', 'Ransomware'), ('antivirus', 'Antivirus'), ('defender', 'Windows Defender'), ('endpointsecurity', 'Beveiliging'),
         ('securitymanagement', 'Beveiliging'), ('seccenter', 'Windows-beveiliging'), ('backup', 'Back-up'), ('patch', 'Updates'), ('script', 'Eigen controle'), ('comp', 'Eigen controle'),
         ('printer', 'Printer'), ('ping', 'Netwerk (ping)'), ('network', 'Netwerk'), ('snmp', 'Netwerkapparaat'), ('filesystem', 'Bestand of map'), ('temperature', 'Temperatuur'),
         ('fan', 'Ventilator'), ('psu', 'Voeding'), ('windowsperformance', 'Prestaties'), ('wmi', 'Windows-gegevens'), ('action', 'Software'), ('status', 'Service of proces'))


def soortnaam(ctx: dict) -> str:
    ruw = str(ctx.get('@class') or '')
    plat = re.sub(r'[^a-z]', '', ruw.lower())
    return next((nl for en, nl in SOORT if en in plat), ruw or 'Melding')


def zin(ctx: dict) -> tuple[str, str]:
    """(soort, leesbare zin) bij een alertContext. Zin is leeg als er niets leesbaars in staat."""
    x = {str(k): w for k, w in (ctx or {}).items()}
    g = lambda *n: next((x[k] for k in n if x.get(k) not in (None, '', [], {})), None)   # noqa: E731
    soort = soortnaam(x)
    st = str(g('status') or '').upper().replace('_', '').replace(' ', '')
    if g('diskName') is not None or 'freeSpace' in x:
        naam = _plat(f"{g('diskName') or ''} {('(' + str(g('diskNameDesignation')) + ')') if g('diskNameDesignation') else ''}", 80)
        vrij, totaal, een = g('freeSpace'), g('totalVolume'), str(g('unitOfMeasure') or '').upper()
        tekst = f'Schijf {naam} raakt vol' if naam else 'Een schijf raakt vol'
        if vrij is not None:
            deel = ''
            try:
                if totaal and float(totaal) > 0 and 0 <= float(vrij) <= float(totaal):
                    deel = f' ({_getal(float(vrij) / float(totaal) * 100)}% van het geheel)'
            except (TypeError, ValueError):
                pass
            tekst += f": {_getal(vrij)}{'%' if een == 'PERCENT' and not totaal else ''} vrij{deel}"   # eenheid staat niet in de beschrijving: getal zoals Datto het geeft
        return 'Schijfruimte', tekst + '.'
    if st in ('ONLINE', 'OFFLINE'):
        return 'Online of offline', f"De computer is {'weer online' if st == 'ONLINE' else 'offline'}."
    if st in AV:
        return 'Antivirus', f"{AV[st][:1].upper()}{AV[st][1:]}{(' (' + _plat(g('productName'), 80) + ')') if g('productName') else ''}."
    if g('processName') is not None and st in STATUS:
        return 'Service of proces', f"{_plat(g('processName'), 120)} {STATUS[st]}."
    if g('packageName') is not None:
        act = str(g('actionType') or '').upper()
        v0, v1 = g('prevVersion'), g('version')
        wat = {'INSTALLED': 'is geïnstalleerd', 'UNINSTALLED': 'is verwijderd', 'VERSION_CHANGED': 'heeft een andere versie'}.get(act, 'is gewijzigd')
        return 'Software', f"{_plat(g('packageName'), 140)} {wat}{f' ({v0} naar {v1})' if v0 and v1 else f' (versie {v1})' if v1 else ''}."
    if g('confidenceFactor', 'affectedDirectories', 'watchPaths', 'rwextension') is not None:
        mappen = g('affectedDirectories') or []
        mappen = mappen if isinstance(mappen, list) else [mappen]
        return 'Ransomware', f"Mogelijk ransomware gevonden{(' in ' + _plat(', '.join(map(str, mappen[:3])), 200)) if mappen else ''}{(' (bestanden met ' + str(g('rwextension')) + ')') if g('rwextension') else ''}. Kijk hier meteen naar."
    if g('logName') is not None or 'triggerCount' in x:
        n = g('triggerCount')
        kop = ' '.join(str(w) for w in (g('logName'), g('source')) if w)
        return 'Windows-logboek', _plat(f"{kop}{f' (gebeurtenis ' + str(g('code')) + ')' if g('code') else ''}{f', {n} keer' if n not in (None, 0, 1) else ''}: {g('description') or 'geen omschrijving'}", 400)
    if g('samples') is not None:
        s = g('samples')
        tekst = '; '.join(f'{k}: {w}' if str(k).strip().lower() not in ('status', 'result', 'output') else str(w) for k, w in s.items()) if isinstance(s, dict) else str(s)
        return 'Eigen controle', _plat(tekst, 400)
    if str(g('type') or '').upper() in BRON and ('sample' in x or 'processName' in x):
        naam, een = BRON[str(g('type')).upper()]
        return 'Belasting', f"{naam}: {_getal(g('sample')) + een if g('sample') is not None else 'boven de grens'}{(' door ' + _plat(g('processName'), 80)) if g('processName') else ''}."
    if g('path') is not None:
        ding = 'Map' if str(g('objectType') or '').upper() == 'DIRECTORY' else 'Bestand'
        maat = f" ({_getal(g('sample'))})" if g('sample') is not None else ''
        return 'Bestand of map', f"{ding} {_plat(g('path'), 200)} {BESTAND.get(str(g('condition') or '').upper(), 'is gewijzigd')}{maat}."
    if g('patchUid', 'policyUid') is not None and ('result' in x or 'info' in x):
        return 'Updates', _plat(f"Installeren van een update: {g('result') or 'niet gelukt'}{(' - ' + str(g('info'))) if g('info') else ''}", 300)
    if g('markerSupplyIndex', 'currentLevel') is not None:
        return 'Printer', f"Printer{(' ' + str(g('ipAddress'))) if g('ipAddress') else ''}: voorraad (toner of inkt) op {_getal(g('currentLevel')) if g('currentLevel') is not None else 'onbekend'}."
    if g('roundtripTime', 'reasons') is not None:
        r = g('reasons')
        return 'Netwerk (ping)', _plat(f"{g('instanceName') or 'Het adres'} reageert niet goed{(': ' + ', '.join(map(str, r))) if isinstance(r, list) else ''}{f' (antwoordtijd ' + str(g('roundtripTime')) + ' ms)' if g('roundtripTime') else ''}.", 300)
    at = str(g('alertType') or '').upper()
    if at in ('DISABLED', 'NOT_UPTODATE'):
        return 'Windows-beveiliging', f"{_plat(g('productName'), 100) or 'De beveiliging'} {'staat uit' if at == 'DISABLED' else 'is niet bijgewerkt'}."
    if g('virusName', 'infectedFiles', 'productNotUpdatedForDays', 'systemRemainsInfectedForHours', 'expiryLicenseForDays') is not None:
        delen = [f"virus gevonden: {g('virusName')}" if g('virusName') else '', f"{g('productNotUpdatedForDays')} dagen niet bijgewerkt" if g('productNotUpdatedForDays') else '',
                 f"al {g('systemRemainsInfectedForHours')} uur besmet" if g('systemRemainsInfectedForHours') else '', f"licentie verloopt over {g('expiryLicenseForDays')} dagen" if g('expiryLicenseForDays') else '']
        return 'Beveiliging', _plat(f"{g('productName') or 'Beveiliging'}: {', '.join(d for d in delen if d) or 'probleem met de beveiliging'}.", 300)
    if g('errorMessage') is not None:
        return ('Back-up' if soort == 'Back-up' else soort), _plat(g('errorMessage'), 300)
    if g('degree') is not None:
        return 'Temperatuur', f"Temperatuur: {_getal(g('degree'))} graden{(' (' + str(g('type')) + ')') if g('type') else ''}."
    if g('reason') is not None:
        return soort, _plat(f"{(str(g('type')) + ': ') if g('type') else ''}{g('reason')}", 300)
    if g('responseValue', 'OID', 'oid', 'monitorInstance', 'displayName') is not None:
        return 'Netwerkapparaat', _plat(f"{g('ruleName', 'monitorName', 'displayName', 'monitorInstance') or 'Waarde'}{(' op ' + str(g('deviceName', 'ipAddress'))) if g('deviceName', 'ipAddress') else ''}: {g('responseValue', 'currentValue') if g('responseValue', 'currentValue') is not None else 'afwijkende waarde'}", 300)
    if g('description') is not None:
        return soort, _plat(g('description'), 400)
    if g('value') is not None:
        return soort, f"Gemeten waarde: {_getal(g('value'))}."
    return soort, ''


def vorm(a: dict) -> dict:
    """Een melding van Datto zoals het scherm hem toont."""
    bron = a.get('alertSourceInfo') if isinstance(a.get('alertSourceInfo'), dict) else {}
    ctx = a.get('alertContext') if isinstance(a.get('alertContext'), dict) else {}
    soort, tekst = zin(ctx)
    d = _datum(a.get('timestamp'))
    naam, orde = ERNST.get(str(a.get('priority') or '').lower(), ('Onbekend', 5))
    reacties = [str(r.get('actionType') or '').upper() for r in a.get('responseActions') or [] if isinstance(r, dict)]
    ticket = str(a.get('ticketNumber') or '').strip()
    return {'uid': str(a.get('alertUid') or ''), 'priority': naam, 'order': orde, 'kind': soort, 'text': tekst or f'{soort}. Datto geeft hier geen uitleg bij.',
            'detail': _plat(a.get('diagnostics'), 1500), 'since': _nl(d), 'ts': d.timestamp() if d else 0, 'muted': a.get('muted') is True,
            'device': str(bron.get('deviceName') or ''), 'deviceUid': str(bron.get('deviceUid') or ''), 'site': str(bron.get('siteName') or ''), 'siteUid': str(bron.get('siteUid') or ''),
            'ticket': ticket, 'ticketNote': '' if ticket else 'ticket wordt gemaakt' if 'TICKET_PENDING' in reacties else 'ticket maken is mislukt' if 'TICKET_CREATION_ERROR' in reacties else '',
            'autoMin': a.get('autoresolveMins') or 0}


def _open(pad: str) -> tuple[list[dict], bool]:
    """Alle open meldingen op dit pad; True als er meer zijn dan we ophalen."""
    uit, gezien = [], set()
    for pagina in range(MAX_PAG):
        j = R._req('GET', pad, params={'max': PAGINA, 'page': pagina})
        if not isinstance(j, dict) or not isinstance(j.get('alerts'), list):
            raise ApiFout('Datto RMM gaf een onverwacht antwoord op de vraag om meldingen. Probeer het opnieuw.', R.WEG)
        for a in j['alerts']:
            if isinstance(a, dict) and a.get('alertUid') and a['alertUid'] not in gezien and a.get('resolved') is not True:
                gezien.add(a['alertUid'])
                if a.get('alertContext'):
                    R._log_velden(f"melding {(a['alertContext'] or {}).get('@class') or '?'}", a['alertContext'])
                uit.append(vorm(a))
        if not (j.get('pageDetails') or {}).get('nextPageUrl'):
            return uit, False
    return uit, True


def _sorteer(rijen: list[dict]) -> list[dict]:
    return sorted(rijen, key=lambda x: (x['order'], -x['ts']))


def _lees_fout(e: ApiFout, wat: str) -> ApiFout:
    if e.status == 403:
        return ApiFout(f'Datto RMM laat deze koppeling {wat} niet lezen. Controleer de rechten van de API-gebruiker in Datto RMM (of wacht even: bij te veel aanvragen blokkeert Datto tijdelijk).', 403)
    return e


@api('rmm.alerts')
def rmm_alerts(c: Ctx, b: dict) -> dict:
    """{fresh}: open monitormeldingen over alle klanten."""
    _zet_auth(c)
    if not R._sleutels():
        return {'configured': False, 'alerts': []}
    with _LIJST_SLOT:
        if b.get('fresh') or time.time() - _LIJST.get('t', 0) > VERS:
            try:
                rijen, af = _open('/api/v2/account/alerts/open')
            except ApiFout as e:
                raise _lees_fout(e, 'de meldingen') from None
            _LIJST.update(t=time.time(), rijen=_sorteer(rijen), afgekapt=af)
        return {'configured': True, 'alerts': list(_LIJST['rijen']), 'more': _LIJST['afgekapt'], 'at': datetime.fromtimestamp(_LIJST['t']).strftime('%H:%M'),
                'mayResolve': not alleen_administratie(c.staat), 'bulk': BULK}


@api('rmm.alerts.apparaat')
def rmm_alerts_apparaat(c: Ctx, b: dict) -> dict:
    """{uid}: open monitormeldingen van een apparaat (altijd vers)."""
    _zet_auth(c)
    if not R._sleutels():
        return {'configured': False, 'alerts': []}
    try:
        rijen, af = _open(f"/api/v2/device/{_uid(b.get('uid'))}/alerts/open")
    except ApiFout as e:
        if e.status == 404:
            raise ApiFout('Dit apparaat staat niet meer in Datto RMM. Ververs de lijst.', 404) from None
        raise _lees_fout(e, 'de meldingen') from None
    return {'configured': True, 'alerts': _sorteer(rijen), 'more': af, 'mayResolve': not alleen_administratie(c.staat), 'bulk': BULK}


@api('rmm.alerts.ticket')
def rmm_alerts_ticket(c: Ctx, b: dict) -> dict:
    """{number}: het ticket in Autotask bij een ticketnummer uit Datto."""
    from . import h_autotask as A
    _zet_auth(c)
    nr = str(b.get('number') or '').strip()
    if not re.fullmatch(r'T\d{8}\.\d+', nr, re.I):
        raise ApiFout(f'{nr or "Dit"} is geen ticketnummer van Autotask.')
    r = A._at().query('Tickets', [{'op': 'eq', 'field': 'ticketNumber', 'value': nr.upper()}], ['id', 'ticketNumber'], 2)
    if not r:
        raise ApiFout(f'Ticket {nr} is niet gevonden in Autotask.', 404)
    return {'id': r[0]['id'], 'number': r[0].get('ticketNumber') or nr}


# ---------------------------------------------------------------- oplossen
def _nalezen(uid: str) -> bool | None:
    """Staat de melding in Datto op opgelost? None = niet na te kijken."""
    try:
        w = R._req('GET', f'/api/v2/alert/{uid}').get('resolved')
    except ApiFout as e:
        log.info('Melding nalezen: %s', str(e)[:120])
        return None
    return w if isinstance(w, bool) else None


def _los_op(uid: str) -> tuple[str, str]:
    """(stand, tekst). stand: ok, al, onzeker of fout. Een blokkade (403/429) of geen verbinding gaat door als ApiFout."""
    try:
        R._req('POST', f'/api/v2/alert/{uid}/resolve')
    except ApiFout as e:
        if e.status in (403, 429, R.WEG):
            raise
        if e.status in (404, 409) and _nalezen(uid):
            return 'al', 'was al opgelost'
        if e.status == 404:
            return 'fout', 'deze melding bestaat niet meer in Datto'
        if e.status == 409:
            return 'fout', 'Datto kan deze melding nu niet oplossen'
        return 'fout', _plat(e, 200)
    stand = _nalezen(uid)
    if stand:
        return 'ok', 'opgelost'
    return 'onzeker', 'Datto nam het aan, maar de melding staat nog open' if stand is False else 'Datto nam het aan; nakijken lukte niet'


@api('rmm.alerts.oplossen')
def rmm_alerts_oplossen(c: Ctx, b: dict) -> dict:
    """{items: [{uid, device, kind}]}: meldingen oplossen, met per melding wat eruit kwam."""
    _zet_auth(c)
    _geen_administratie(c)
    items = list({_uid(x.get('uid'), 'item'): x for x in b.get('items') or [] if isinstance(x, dict)}.items())
    if not items:
        raise ApiFout('Kies eerst een of meer meldingen.')
    if len(items) > BULK:
        raise ApiFout(f'Kies hooguit {BULK} meldingen tegelijk.')
    uit, stop = [], ''
    for uid, x in items:
        rij = {'uid': uid, 'device': _plat(x.get('device'), 80), 'kind': _plat(x.get('kind'), 80)}
        if stop:
            uit.append({**rij, 'state': 'niet', 'text': 'niet gedaan: gestopt na een fout van Datto'})
            continue
        try:
            stand, tekst = _los_op(uid)
        except ApiFout as e:
            stop = ('Datto RMM weigert het oplossen van meldingen. Controleer de rechten van de API-gebruiker, of wacht even als er net veel aanvragen waren.' if e.status == 403
                    else str(e))
            uit.append({**rij, 'state': 'onzeker' if e.status == R.WEG else 'fout', 'text': _plat(stop, 250)})   # geen antwoord: kan toch aangekomen zijn
            continue
        uit.append({**rij, 'state': stand, 'text': tekst})
    weg = {r['uid'] for r in uit if r['state'] in ('ok', 'al')}
    with _LIJST_SLOT:
        if _LIJST.get('rijen'):
            _LIJST['rijen'] = [r for r in _LIJST['rijen'] if r['uid'] not in weg]
    ok = [r for r in uit if r['state'] == 'ok']
    if ok:
        c.L(f"{len(ok)} melding(en) opgelost in Datto RMM: {', '.join(dict.fromkeys(' - '.join(w for w in (r['device'], r['kind']) if w) or r['uid'] for r in ok))[:600]}.")
    for r in [r for r in uit if r['state'] in ('fout', 'onzeker')][:5]:
        c.L(f"FOUT melding {r['device'] or r['uid']}: {r['text']}")
    return {'results': uit, 'done': len(ok), 'already': sum(r['state'] == 'al' for r in uit), 'failed': sum(r['state'] in ('fout', 'niet', 'onzeker') for r in uit), 'stopped': stop}


# ---------------------------------------------------------------- software
@api('rmm.software')
def rmm_software(c: Ctx, b: dict) -> dict:
    """{uid, fresh}: geinstalleerde software volgens de laatste audit van Datto."""
    _zet_auth(c)
    uid = _uid(b.get('uid'))
    item = _SOFT.get(uid)
    if item and not b.get('fresh') and time.time() - item[0] < 600:
        return {'software': item[1]}
    try:
        ruw = R._alles(f'/api/v2/audit/device/{uid}/software', 'software')
    except ApiFout as e:
        if e.status == 400:
            return {'software': [], 'note': 'Datto houdt voor dit soort apparaat geen software bij (alleen voor computers en servers).'}
        if e.status == 404:
            return {'software': [], 'note': 'Datto heeft nog geen softwarelijst van dit apparaat. Die komt na de eerste controle (audit) door de agent.'}
        raise _lees_fout(e, 'de software') from None
    lijst = sorted({(str(s.get('name') or '').strip(), str(s.get('version') or '').strip()) for s in ruw if isinstance(s, dict) and str(s.get('name') or '').strip()}, key=lambda s: (s[0].lower(), s[1]))
    uit = [{'name': n, 'version': v} for n, v in lijst]
    if len(_SOFT) > 200:
        _SOFT.clear()
    _SOFT[uid] = (time.time(), uit)
    return {'software': uit, **({} if uit else {'note': 'Datto heeft geen software gevonden op dit apparaat.'})}


# ---------------------------------------------------------------- Patch Now
MAG_TEKST = 'Alleen de directie kan updates nu laten installeren.'


def _kan(p: dict) -> str:
    """Waarom dit beleid nu niet kan draaien ('' = kan wel)."""
    if not p.get('uid'):
        return 'Datto geeft geen kenmerk van dit beleid'
    if not p.get('on'):
        return 'dit beleid staat uit'
    return 'dit beleid controleert alleen en installeert niets' if p.get('audit') else ''


def _toestel(uid: str) -> dict:
    try:
        d = R._vorm(R._req('GET', f'/api/v2/device/{uid}') or {})
    except ApiFout as e:
        if e.status == 404:
            raise ApiFout('Dit apparaat staat niet meer in Datto RMM. Ververs de lijst.', 404) from None
        raise
    if not d.get('uid'):
        raise ApiFout('Datto RMM gaf geen gegevens van dit apparaat. Probeer het opnieuw.', R.WEG)
    return d


@api('rmm.patch.beleid')
def rmm_patch_beleid(c: Ctx, b: dict) -> dict:
    """{uid}: het patchbeleid dat op dit apparaat geldt, en of je het nu kunt laten draaien."""
    from . import h_wupatch as P
    _zet_auth(c)
    uid = _uid(b.get('uid'))
    d = _toestel(uid)
    mag = is_directie(c.staat)
    uit = {'windows': 'windows' in d['os'].lower(), 'online': d['online'], 'name': d['name'], 'may': mag, 'mayText': '' if mag else MAG_TEKST, 'policies': []}
    if not uit['windows']:
        return uit
    try:
        uit['policies'] = [{**p, 'no': _kan(p)} for p in P._ophalen(uid)]
    except ApiFout as e:
        raise _lees_fout(e, 'het patchbeleid') from None
    return uit


@api('rmm.patch.nu')
def rmm_patch_nu(c: Ctx, b: dict) -> dict:
    """{uid, policyUid}: het patchbeleid nu laten draaien. Zelfde regel als Updates forceren: alleen de directie."""
    from . import h_wupatch as P
    _zet_auth(c)
    if not is_directie(c.staat):
        raise ApiFout(MAG_TEKST, 403)
    uid, pol = _uid(b.get('uid')), _uid(b.get('policyUid'), 'beleid')
    d = _toestel(uid)
    if 'windows' not in d['os'].lower():
        raise ApiFout('Updates nu installeren kan alleen op Windows-computers.')
    if not d['online']:
        raise ApiFout(f"{d['name']} is offline. Probeer het opnieuw als de computer online is.")
    p = next((x for x in P._ophalen(uid) if x.get('uid') == pol), None)   # vers: het beleid kan intussen gewijzigd zijn
    if not p:
        raise ApiFout('Dit patchbeleid geldt niet (meer) voor deze computer. Open het venster opnieuw.')
    if _kan(p):
        raise ApiFout(f"Dat kan niet: {_kan(p)}.")
    try:
        R._req('PUT', f'/api/v2/device/{uid}/patch-now', json={'policyUid': pol})
    except ApiFout as e:
        tekst = {422: 'Datto voert dit niet uit: het is geen Windows-computer, of het beleid geldt hier niet, staat uit of controleert alleen.',
                 404: 'Datto kent deze computer niet (meer). Ververs de lijst.', 409: 'Datto is al bezig met updates op deze computer, of kan de opdracht nu niet aannemen. Probeer het later opnieuw.',
                 403: 'Datto RMM weigert deze opdracht. Controleer de rechten van de API-gebruiker, of wacht even als er net veel aanvragen waren.'}.get(e.status)
        raise ApiFout(tekst, e.status) if tekst else e from None
    c.L(f"Opdracht aan Datto gegeven: updates nu installeren op {d['name']} volgens het beleid {p['name']}.")
    return {'requested': True, 'name': d['name'], 'policy': p['name'], 'reboot': p['reboot']}
