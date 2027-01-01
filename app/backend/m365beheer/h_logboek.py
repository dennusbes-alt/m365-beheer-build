"""Logboek van besluiten (v2.170, adviesrapport 5.7.6 en 5.7.8): wie keurde wat goed of af, draaide iets terug of wijzigde een tarief,
contract of recht. Eigen SharePoint-lijst `M365BeheerLogboek` op de Justdata-rootsite: elke regel is een eigen item (nooit overschreven,
SharePoint zet er zelf bij wie en wanneer). Wegschrijven gebeurt op de achtergrond; lukt dat niet, dan bewaart de app de regel lokaal en
probeert hij het later opnieuw. Mag een actie nooit vertragen of laten mislukken."""
from __future__ import annotations

import logging
import queue
import threading
import time
from datetime import datetime, timedelta, timezone

from . import lokaal
from .clients import ApiFout, Graph
from .context import Ctx, api
from .rechten import eis_justdata, is_directie, is_facturatie

log = logging.getLogger('m365beheer')
LIJST = 'M365BeheerLogboek'
WACHT = 'logboek-wachtrij.json'
SOORTEN = {'tijd': 'Tijdgoedkeuring', 'factuur': 'Facturatie', 'contract': 'Contracten en licenties', 'rechten': 'Rechten en instellingen', 'controle': 'Controle',
           'zonderticket': 'Zonder ticket'}
# actie -> (soort, korte naam). De tekst zelf komt uit de activiteitregels (c.L) van de actie.
ACTIES = {
    'tg.goedkeuren': ('tijd', 'Week goedgekeurd'), 'tg.afkeuren': ('tijd', 'Week afgekeurd'), 'tg.terugzetten': ('tijd', 'Besluit ingetrokken'),
    'tg.intrekken': ('tijd', 'Indiening ingetrokken'), 'tg.instellingen.set': ('rechten', 'Goedkeurders gewijzigd'), 'tg.herstel': ('tijd', 'Goedkeuring hersteld'),
    'fa.goedkeuren': ('factuur', 'Factuur goedgekeurd of ingetrokken'), 'fa.verwerkt': ('factuur', 'Verwerkt in Exact'), 'fa.terug': ('factuur', 'Verwerkt teruggezet'),
    'fa.nul': ('factuur', 'Niet factureren'), 'fa.nul.terug': ('factuur', 'Niet factureren teruggedraaid'), 'fa.afkeuren': ('factuur', 'Regel afgekeurd'),
    'fa.afkeuren.terug': ('factuur', 'Afkeuren ingetrokken'), 'fa.maand.afsluiten': ('factuur', 'Maand afgesloten'), 'fa.maand.open': ('factuur', 'Maand heropend'),
    'bd.contract.aantal': ('contract', 'Aantal op contract'), 'bd.contract.opslaan': ('contract', 'Contract gewijzigd'), 'bd.contracten.opruimen': ('contract', 'Contracten opgeruimd'),
    'bd.contract.toevoegen': ('contract', 'Dienst op contract'), 'bd.contract.kopie': ('contract', 'Contract gekopieerd'), 'bd.contract.opmaat': ('contract', 'Contract op maat'),
    'px.instellingen': ('contract', 'Pax8-instellingen'), 'px.koppel': ('contract', 'Pax8-dienst gekoppeld'), 'px.inkoop.bestel': ('contract', 'Besteld in Pax8'),
    'px.inkoop.wijzig': ('contract', 'Gewijzigd in Pax8'), 'px.inkoop.opzeggen': ('contract', 'Opgezegd in Pax8'), 'px.inkoop.opzeg.uitvoeren': ('contract', 'Opgezegd in Pax8'),
    'lic.regelen': ('contract', 'Licentie geregeld'), 'lic.mw.exact': ('factuur', 'Abonnementswijziging verwerkt in Exact'), 'lic.mw.weg': ('factuur', 'Abonnementswijziging verwijderd'),
    'bd.fullservice.nieuw': ('contract', 'Nieuw contract'), 'sa.contract.samenstellen': ('contract', 'Contract samengesteld'), 'sa.contract.vast': ('contract', 'Vaste prijs'),
    'sa.vasteprijs': ('contract', 'Vaste prijs-ticket'), 'lic.afronden': ('contract', 'Licentieaanvraag afgerond'), 'px.gelijkzetten': ('contract', 'Gelijkgezet met Pax8'),
    'px.bijwerken': ('contract', 'Prijzen bijgewerkt'), 'ks.contract': ('contract', 'Kaseya-dienst op contract'), 'ks.opslaan': ('contract', 'Kaseya-prijzen'),
    'dc.instellingen': ('rechten', 'Administratie gewijzigd'), 'dc.afhandelen': ('factuur', 'Declaratie afgehandeld'), 'dc.afwijzen': ('factuur', 'Declaratie afgewezen'),
    'at.medewerker.set': ('rechten', 'Medewerkerkoppeling'), 'sd.inrichting.set': ('rechten', 'Inrichting servicedesk'), 'sd.tweedelijn.set': ('rechten', 'Tweede lijn'),
    'kwc.beoordeel': ('controle', 'Kwaliteitscontrole'), 'afw.controle': ('controle', 'Hercontrole afwijking'), 'ctl.vink': ('controle', 'Periodieke controle'),
    'sd.heropenen': ('controle', 'Ticket heropend'),
}
# een koppeling gemaakt, vervangen of weggehaald (nooit de sleutel zelf: alleen de activiteitregel van de actie)
for _k, _n in {'adv': 'AI', 'at': 'Autotask', 'bk': 'back-up', 'dm': 'EasyDMARC', 'edr': 'Datto EDR', 'ig': 'IT Glue', 'ik': 'INKY', 'px': 'Pax8', 'rmm': 'Datto RMM', 'sa.sign': 'Signify',
               'siem': 'Kaseya SIEM en SaaS Alerts', 'un': 'UniFi'}.items():
    ACTIES[f'{_k}.keys.set'], ACTIES[f'{_k}.keys.delete'] = ('rechten', f'Koppeling {_n} ingesteld'), ('rechten', f'Koppeling {_n} verwijderd')
ACTIES['at.settings.save'] = ('rechten', 'Autotask-instellingen')
# v2.170: Datto RMM-werk mag iedereen ook zonder ticket doen; de directie ziet hier wie dat deed en hoe vaak
ZONDER_TICKET = {'rmm.sessie.start': 'Meegekeken', 'con.start': 'Console geopend', 'rmm.job.start': 'Component uitgevoerd', 'rmm.hernoemen': 'Computer hernoemd',
                 'rmm.justdata': 'Lokaal account justdata'}
_rij: queue.Queue = queue.Queue()
_loopt = threading.Lock()
_SP: dict = {}
_CACHE: dict = {}


def _graph(staat) -> Graph:
    eis_justdata(staat)
    a = staat.auth
    return Graph(lambda: a.token(a.home_tenant, 'partner'))


def _lijst(staat) -> tuple[Graph, str, str]:
    from .h_backup import _root_site
    g = _graph(staat)
    if not _SP.get('id'):
        site = _root_site(g)
        l = g.get(f"/sites/{site}/lists?$filter=displayName eq '{LIJST}'&$select=id").get('value') or []
        lid = l[0]['id'] if l else g.post(f'/sites/{site}/lists', {
            'displayName': LIJST, 'description': 'Logboek van besluiten in de Justdata beheer app',
            'columns': [{'name': 'Soort', 'text': {}}, {'name': 'Actie', 'text': {}}, {'name': 'Wie', 'text': {}},
                        {'name': 'Tekst', 'text': {'allowMultipleLines': True, 'textType': 'plain'}},
                        {'name': 'Reden', 'text': {'allowMultipleLines': True, 'textType': 'plain'}}],
            'list': {'template': 'genericList', 'hidden': False}})['id']
        _SP.update(site=site, id=lid)
    return g, _SP['site'], _SP['id']


def _schrijf(staat, r: dict) -> None:
    g, site, lid = _lijst(staat)
    g.post(f'/sites/{site}/lists/{lid}/items', {'fields': {'Title': r['at'], 'Soort': r['soort'], 'Actie': r['actie'], 'Wie': r['wie'],
                                                          'Tekst': r['tekst'], 'Reden': r['reden']}})


def _lees(staat, dagen: int) -> list[dict]:
    g, site, lid = _lijst(staat)
    grens = (datetime.now(timezone.utc) - timedelta(days=dagen)).strftime('%Y-%m-%dT%H:%M:%SZ')
    uit = []
    for it in g.all(f'/sites/{site}/lists/{lid}/items?$expand=fields($select=Title,Soort,Actie,Wie,Tekst,Reden)&$top=500'):
        if str(it.get('createdDateTime') or '') < grens:
            continue
        f = it.get('fields') or {}
        uit.append({'id': it['id'], 'at': f.get('Title') or '', 'soort': f.get('Soort') or '', 'actie': f.get('Actie') or '',
                    'wie': f.get('Wie') or ((it.get('createdBy') or {}).get('user') or {}).get('displayName') or '', 'tekst': f.get('Tekst') or '', 'reden': f.get('Reden') or ''})
    return uit


def _werker(staat) -> None:
    """Een wachtrij tegelijk; wat niet lukt blijft lokaal staan tot de volgende keer."""
    if not _loopt.acquire(blocking=False):
        return
    try:
        rest = lokaal.lees(WACHT, []) or []
        while True:
            try:
                rest.append(_rij.get(timeout=0.5))
                continue
            except queue.Empty:
                pass
            if not rest:
                return
            lokaal.schrijf(WACHT, rest[-500:])   # eerst op schijf: gaat de app nu dicht, dan volgen ze de volgende keer
            over = []
            for r in rest:
                try:
                    _schrijf(staat, r)
                except Exception as e:  # noqa: BLE001
                    log.info('Logboek bewaren niet gelukt, later opnieuw: %s', str(e)[:160])
                    over.append(r)
            lokaal.schrijf(WACHT, over[-500:])
            _CACHE.clear()
            if over or _rij.empty():
                return
            rest = []
    finally:
        _loopt.release()
    if not _rij.empty():   # kwam er net nog een regel bij terwijl deze ronde stopte
        _werker(staat)


def toevoegen(staat, soort: str, actie: str, tekst: str, reden: str = '') -> None:
    from .h_declaratie import mijn_naam
    try:
        _rij.put({'at': datetime.now().strftime('%Y-%m-%d %H:%M'), 'soort': soort, 'actie': actie[:120], 'wie': mijn_naam(staat)[:120],
                  'tekst': str(tekst or '')[:1500], 'reden': str(reden or '')[:600]})
        from .clients import achtergrond_fn
        threading.Thread(target=achtergrond_fn(_werker), args=(staat,), daemon=True, name='logboek').start()
    except Exception as e:  # noqa: BLE001
        log.info('Logboek: %s', e)


def na_actie(staat, naam: str, body: dict, regels: list[str]) -> None:
    """Vanuit de server na elke geslaagde actie uit ACTIES."""
    soort, kort = ACTIES[naam]
    tekst = ' '.join(r for r in regels if r) or f'{kort}.'   # niet elke actie schrijft zelf een activiteitregel; het besluit hoort er dan toch in
    toevoegen(staat, soort, kort, tekst, body.get('reden') or body.get('reason') or '')


def zonder_ticket(staat, naam: str, body: dict) -> None:
    """Vanuit de server na een geslaagde Datto RMM-actie waar geen ticket bij is gekozen. De tekst bevat alleen computernamen en de klant."""
    if naam not in ZONDER_TICKET or body.get('ticketId'):
        return
    from .h_rmm import _APP_CACHE
    rij = [d for d in (body.get('devices') or body.get('items') or []) if isinstance(d, dict)] or [body]
    pcs = [str(d['name']) for d in rij if d.get('name')]
    bekend = {d['uid']: d.get('site') or '' for d in (_APP_CACHE.get('dev') or (0, []))[1]}   # de klant: al opgehaalde lijst, geen extra verzoek
    klant = str(body.get('company') or '') or ', '.join(sorted({bekend[d['uid']] for d in rij if bekend.get(d.get('uid'))})[:3])
    tekst = (', '.join(pcs[:5]) + (f' en {len(pcs) - 5} andere' if len(pcs) > 5 else '')) or 'onbekende computer'
    wat = ', '.join(str(k.get('name') or '') for k in (body.get('components') or []) if isinstance(k, dict))
    toevoegen(staat, 'zonderticket', ZONDER_TICKET[naam], f"{wat + ' op ' if wat else ''}{tekst}" + (f' ({klant})' if klant else ''))


@api('ctl.logboek')
def ctl_logboek(c: Ctx, b: dict) -> dict:
    """{dagen?, fresh?}: de regels die je mag zien. Directie alles, de administratie alleen facturatie en contracten."""
    if not is_facturatie(c.staat):
        raise ApiFout('Het logboek is alleen voor de directie en de administratie.', 403)
    dagen = max(1, min(int(b.get('dagen') or 90), 730))
    k = _CACHE.get(dagen)
    if not k or b.get('fresh') or time.time() - k[0] > 60:
        try:
            k = (time.time(), sorted(_lees(c.staat, dagen), key=lambda r: r['at'], reverse=True))
        except ApiFout as e:
            raise ApiFout(f'Het logboek kon niet worden opgehaald uit SharePoint: {e}') from None
        _CACHE[dagen] = k
    mag = set(SOORTEN) if is_directie(c.staat) else {'factuur', 'contract'}
    return {'items': [r for r in k[1] if r['soort'] in mag][:2000], 'soorten': {s: l for s, l in SOORTEN.items() if s in mag}, 'wacht': len(lokaal.lees(WACHT, []) or [])}
