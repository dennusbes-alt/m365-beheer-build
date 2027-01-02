"""Klantenportaal: inrichten en beheren vanuit de app (v2.174, 'po.').

Het portaal zelf is PHP (server/portaal) en praat zelf met Autotask. De app beheert wie erin mag en wat te zien is, zet één keer per dag
de stand van de ICT klaar (h_portaal_data), en haalt aanvragen voor in en uit dienst en beoordelingen op. Alles gaat naar api.php,
versleuteld met een gedeeld geheim (AES-256-GCM; GEDEELD 'portaal-geheim'). Dat geheim, de Autotask-sleutel, de doorgeefsleutel en de
links uit uitnodigingen komen nooit in het logboek en nooit op het scherm.

Gedeeld: 'portaal-geheim', 'portaal-instellingen' {adres, client, contact, status, project, nieuw, sync}, 'portaal-werk' {aanvraag: claim}.
Inrichten mag alleen de app-beheerder en de directie; klanten en gebruikers beheren mag iedereen bij Justdata (Beheer > Klantenportaal).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import requests
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import UPDATE_BASIS
from . import h_portaal_data as D
from .clients import ApiFout, achtergrond_fn
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import is_beheerder, is_directie, is_justdata

log = logging.getLogger('m365beheer')
SERVER = UPDATE_BASIS.rsplit('/updates', 1)[0] + '/portaal/'
GEHEIM, INST = 'portaal-geheim', 'portaal-instellingen'
RECHTEN = [('tickets_alle', 'Alle tickets van de organisatie', ''), ('ticket_nieuw', 'Een ticket aanmaken', ''), ('ticket_reactie', 'Reageren op tickets', ''), ('projecten', 'Projecten', 'projecten'),
           ('afspraken', 'Afspraken', 'afspraken'), ('dienst', 'Medewerkers in en uit dienst melden', 'dienst'), ('cijfers', 'Hoe doen wij het', 'cijfers'), ('werkplekken', 'Werkplekken', 'werkplekken'),
           ('backup', 'Back-up', 'backup'), ('beveiliging', 'Beveiliging', 'beveiliging'), ('m365', 'Microsoft 365', 'm365'), ('training', 'Training', 'training'), ('contract', 'Contract en uren', 'contract'),
           ('documenten', 'Documenten', 'documenten'), ('toegang', 'Zien wie toegang heeft en wijzigingen doorgeven', '')]
ALLE = [k for k, _, _ in RECHTEN]
ROLLEN = [('directie', 'Directie', 'Alles, ook contract en uren', ALLE), ('contact', 'Contactpersoon', 'Alle tickets, projecten en cijfers', [k for k in ALLE if k not in ('contract', 'dienst')]),
          ('hr', 'Personeelszaken', 'Eigen tickets, en medewerkers in en uit dienst', ['ticket_nieuw', 'ticket_reactie', 'dienst']),
          ('medewerker', 'Medewerker', 'Alleen eigen tickets', ['ticket_nieuw', 'ticket_reactie'])]
BERICHT = {'storing': 'Storing', 'onderhoud': 'Onderhoud', 'nieuws': 'Nieuws'}
_lk = threading.Lock()


# ---------------------------------------------------------------- verbinding met het portaal
def _geheim() -> str:
    g = GEDEELD.lees_raw(GEHEIM, 300) or ''
    return g if re.fullmatch(r'[0-9a-f]{64}', g) else ''


def _sleutel(g: str, doel: str) -> bytes:
    return hmac.new(bytes.fromhex(g), f'portaal-{doel}'.encode(), hashlib.sha256).digest()


def _stuur(data: bytes) -> requests.Response:
    try:
        return requests.post(SERVER + 'api.php', data=data, headers={'Content-Type': 'application/octet-stream', 'Cache-Control': 'no-cache'}, timeout=90)
    except requests.RequestException as e:
        log.info('Klantenportaal niet bereikbaar: %s', type(e).__name__)
        raise ApiFout('Het klantenportaal is nu niet bereikbaar. Controleer de VPN of internetverbinding en probeer het opnieuw.') from None


FOUT = {'gegevens': 'Het portaal neemt deze gegevens niet aan. Controleer de velden.', 'onbekend': 'Dit bestaat niet (meer) in het portaal. Vernieuw de pagina.', 'opslag': 'Het portaal kon het bestand niet bewaren.'}


def _vreemd_geheim(r: requests.Response) -> bool:
    """403 van het portaal zelf (andere sleutel), niet van Cloudflare of een firewall ervoor."""
    try:
        return r.status_code == 403 and r.json().get('fout') == 'geheim'
    except (ValueError, AttributeError):
        return False


def vraag(actie: str, door: str = '', **d) -> dict:
    """Eén verzoek aan het portaal; gooit een ApiFout in gewone taal als het niet lukt."""
    g = _geheim()
    if not g:
        raise ApiFout('Het klantenportaal is nog niet ingericht.')
    n = secrets.token_bytes(12)
    c = AESGCM(_sleutel(g, 'vraag')).encrypt(n, json.dumps({'actie': actie, 'ts': int(time.time()), 'door': door, **d}, ensure_ascii=False).encode('utf-8'), None)
    r = _stuur(n + c[-16:] + c[:-16])
    if r.status_code != 200:
        log.info('Klantenportaal %s: HTTP %s', actie, r.status_code)
        raise ApiFout({403: 'Het portaal weigert de app: de sleutel klopt niet meer. Meld dit bij de app-beheerder.' if _vreemd_geheim(r) else 'De server weigert dit netwerk. Zet de VPN aan en probeer het opnieuw.',
                       404: 'Het klantenportaal staat nog niet op de server.', 400: 'De klok van deze computer loopt niet gelijk. Zet de tijd goed en probeer het opnieuw.',
                       413: 'Dit is te groot voor het portaal.'}.get(r.status_code, f'Het klantenportaal geeft een fout (code {r.status_code}). Probeer het later opnieuw.'))
    b = r.content
    try:
        uit = json.loads(AESGCM(_sleutel(g, 'antwoord')).decrypt(b[:12], b[28:] + b[12:28], n))
    except (InvalidTag, ValueError):   # geen antwoord van het portaal zelf (bijv. een inlogpagina ertussen)
        raise ApiFout('Het antwoord komt niet van het klantenportaal. Controleer de VPN of internetverbinding.') from None
    if not uit.get('ok'):
        f, wie = str(uit.get('fout') or ''), str(uit.get('naam') or '')
        raise ApiFout({'overlap': f'Deze organisatie (of een onderliggende) hoort in het portaal al bij {wie}.', 'bestaat': f'Dit e-mailadres heeft al toegang, bij {wie}.'}.get(f) or FOUT.get(f) or f'Het portaal meldt: {f[:160]}')
    return uit


def _inst(vers: bool = False) -> dict:
    from .h_afwijkingen import lees
    return lees(INST, ttl=0 if vers else 60)


def _wie(c: Ctx) -> str:
    from .h_klantrapportage import _wie as w
    return w(c) or 'Justdata'


def _mag(c: Ctx) -> bool:
    return is_beheerder(c.staat) or is_directie(c.staat)


def _eis(c: Ctx) -> None:
    if not _mag(c):
        raise ApiFout('Het klantenportaal inrichten kan alleen de app-beheerder of de directie.')


def _adres(s) -> str:
    a = str(s or '').strip().rstrip('/')
    a = re.sub(r'^(?!https?://)', 'https://', a) if a else ''
    if not re.fullmatch(r'https://[a-z0-9-]+(\.[a-z0-9-]+)+(/[a-z0-9/_-]*)?', a, re.I) and not (os.environ.get('M365_TESTPORTAAL') and a.startswith('http://localhost:')):
        raise ApiFout('Vul het webadres van het portaal in, bijvoorbeeld portaal.voorbeeld.nl.')
    return a.lower() + '/'


# ---------------------------------------------------------------- stand en inrichten
@api('po.stand')
def po_stand(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    mag, inst = _mag(c), _inst()
    uit = {'mag': mag, 'klaar': False, 'stappen': [], 'fout': '', 'server': None, 'job': dict(_JOB, steps=list(_JOB['steps'])) if mag else None,
           'onderdelen': [{'key': k, 'label': n, 'uitleg': u} for k, n, u in D.ONDERDELEN], 'rechten': [{'key': k, 'label': n, 'nodig': o} for k, n, o in RECHTEN],
           'rollen': [{'key': k, 'label': n, 'uitleg': u, 'rechten': r} for k, n, u, r in ROLLEN]}
    s = None
    if _geheim():
        try:
            s = vraag('stand')
        except ApiFout as e:
            uit['fout'] = str(e)
    con = inst.get('contact') or {}
    stap = lambda k, t, ok, u: uit['stappen'].append({'key': k, 'titel': t, 'ok': bool(ok), 'uitleg': u})  # noqa: E731
    stap('koppel', 'App en portaal aan elkaar koppelen', s, 'De app maakt één keer een geheime sleutel. Daarna kan alleen deze app het portaal beheren.')
    stap('adres', 'Webadres en contactgegevens', s and s['adres'] and con.get('tel'), 'Het adres dat klanten intypen, en hoe zij Justdata bereiken.')
    stap('autotask', 'Eigen Autotask-sleutel voor het portaal', s and s['autotask'], 'Een aparte API-gebruiker, zodat het portaal alleen kan wat het nodig heeft.')
    stap('woorden', 'Wat de klant ziet bij een status', s and s['woorden'] and inst.get('nagekeken'), 'De app stelt dit voor uit de statussen in Autotask. Kijk het één keer na.')
    stap('microsoft', 'Inloggen met Microsoft', s and s['client'], 'Klanten loggen in met hun werkaccount. Zonder deze stap kiezen zij een eigen wachtwoord.')
    if s:
        uit['server'] = {k: s.get(k) for k in ('versie', 'adres', 'autotask', 'doorgeef', 'bedrijven', 'gebruikers', 'aanvragen', 'beoordelingen', 'upload')} | {'microsoft': bool(s.get('client'))}
    uit['klaar'] = bool(s and all(x['ok'] for x in uit['stappen'] if x['key'] != 'microsoft'))
    if mag:
        uit['inst'] = {k: inst.get(k) for k in ('adres', 'contact', 'nagekeken', 'getest')}
        if not con:
            uit['inst']['contact'] = _contact_voorstel()
    return uit


def _contact_voorstel() -> dict:
    from .h_projectklant import _justdata
    j = _justdata()
    return {'tel': j.get('servicedeskTel') or '', 'mail': j.get('servicedeskMail') or '', 'uren': str(j.get('openingstijden') or '').capitalize(), 'spoed': 'Ligt alles stil of denkt u aan een hack? Bel ons dan direct. Stuur geen e-mail, want bellen gaat sneller.' + (f" Buiten kantooruren belt u {j['calamiteitTel']}." if j.get('calamiteitTel') else '')}


@api('po.koppelen')
def po_koppelen(c: Ctx, b: dict) -> dict:
    """Het geheim één keer maken en op de server zetten. Eerst bewaren, dan pas instellen: zo raakt het nooit kwijt."""
    _zet_auth(c)
    _eis(c)
    with _lk:
        if GEDEELD.lees_raw(GEHEIM, 0):
            vraag('stand', _wie(c))
            return {'al': True}
        g = secrets.token_hex(32)
        GEDEELD.schrijf_raw(GEHEIM, g)
        fout = ''
        try:
            r = _stuur(json.dumps({'actie': 'init', 'geheim': g}).encode())
            fout = {200: '', 404: 'Het klantenportaal staat nog niet op de server.', 403: 'De server weigert dit netwerk. Zet de VPN aan en probeer het opnieuw.'}.get(r.status_code, f'Koppelen lukte niet (code {r.status_code}).')
            if r.status_code == 409 or _vreemd_geheim(r):
                fout = 'Het portaal is al gekoppeld met een andere sleutel. Laat de app-beheerder het bestand geheim.txt op de server weghalen.'
            if not fout:
                vraag('stand', _wie(c))
        except ApiFout as e:
            fout = str(e)
        if fout:
            if GEDEELD.lees_raw(GEHEIM, 0) == g and not _werkt():   # alleen weghalen als deze sleutel echt niet is ingesteld
                GEDEELD.schrijf_raw(GEHEIM, None)
            raise ApiFout(fout)
    c.L('Klantenportaal gekoppeld aan de app.')
    return {'al': False}


def _werkt() -> bool:
    try:
        vraag('stand')
        return True
    except ApiFout:
        return False


@api('po.woorden')
def po_woorden(c: Ctx, b: dict) -> dict:
    """Voorstel uit Autotask plus wat er al is gekozen."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis(c)
    v, inst = D.voorstel(A._at()), _inst(True)
    for k in ('status', 'project'):
        for x in v[k]:
            x['voorstel'], x['groep'] = x['groep'], (inst.get(k) or {}).get(x['id']) or x['groep']
    v['nieuw'] = {**v['nieuw'], **{k: x for k, x in (inst.get('nieuw') or {}).items() if x}}
    return {**v, 'groepen': [{'key': k, 'label': n} for k, n in D.GROEPEN], 'projectgroepen': [{'key': k, 'label': n} for k, n in D.PGROEPEN]}


def _bewaar(**nieuw) -> None:
    from .h_afwijkingen import muteer
    muteer(INST, lambda d: d.update(nieuw))


@api('po.inrichten')
def po_inrichten(c: Ctx, b: dict) -> dict:
    """{adres?, contact?} | {status{id: groep}, project{id: groep}, nieuw{}} | {autotask{user, secret, code}}: alleen wat er meekomt wordt gewijzigd."""
    from . import h_autotask as A
    _zet_auth(c)
    _eis(c)
    v, keep = {}, {}
    if 'adres' in b:
        v['adres'] = keep['adres'] = _adres(b['adres'])
        oud = _inst(True).get('adres')
        if oud and oud != v['adres'] and vraag('stand').get('client'):
            keep['msAdres'] = ''   # de app-registratie kent het nieuwe adres nog niet
    if 'contact' in b:
        x = {k: str((b['contact'] or {}).get(k) or '').strip()[:300] for k in ('tel', 'mail', 'uren', 'spoed')}
        if not x['tel'] or not re.fullmatch(r'[^@\s]+@[^@\s]+\.[a-z]{2,}', x['mail'], re.I):
            raise ApiFout('Vul het telefoonnummer en het e-mailadres van de servicedesk in.')
        v['contact'] = keep['contact'] = x
    if 'status' in b or 'nieuw' in b:
        groepen = {'status': dict(D.GROEPEN), 'project': dict(D.PGROEPEN)}
        for k, g in groepen.items():
            keep[k] = {str(i): x for i, x in (b.get(k) or {}).items() if x in g}
        keep['nieuw'] = {str(k): str(x)[:20] for k, x in (b.get('nieuw') or {}).items() if str(x or '').lstrip('-').isdigit()}
        v['woorden'], v['nieuw'] = D.woorden(A._at(), {**_inst(True), **keep})
        keep['nagekeken'] = datetime.now().isoformat(timespec='minutes')
    if 'autotask' in b:
        x = {k: str((b['autotask'] or {}).get(k) or '').strip() for k in ('user', 'secret', 'code')}
        if not all(x.values()):
            raise ApiFout('Vul de gebruikersnaam, het geheim en de integratiecode van de API-gebruiker in.')
        if x['user'].lower() == str(A._at().h.get('Username') or '').lower():
            raise ApiFout('Dit is de API-gebruiker van de app zelf. Maak voor het portaal een eigen API-gebruiker in Autotask: die kan dan ook niet meer dan nodig is.')
        v['autotask'] = {**x, 'url': _zone(x)}
    if not v:
        raise ApiFout('Er is niets om te bewaren.')
    vraag('instel', _wie(c), v=v)
    if keep:
        _bewaar(**keep)
    c.L('Klantenportaal ingesteld: ' + ', '.join({'adres': 'webadres', 'contact': 'contactgegevens', 'woorden': 'wat de klant bij een status ziet', 'autotask': 'Autotask-sleutel'}[k] for k in v if k != 'nieuw') + '.')
    return {}


def _zone(x: dict) -> str:
    """Adres van de Autotask-zone, en meteen de controle of de sleutel klopt."""
    from .h_autotask import ZONE
    try:
        r = requests.get(ZONE, params={'user': x['user']}, headers={'Accept': 'application/json'}, timeout=30)
        url = str((r.json() if r.ok else {}).get('url') or '').rstrip('/')
        t = requests.get(url + '/v1.0/Companies/entityInformation', headers={'Username': x['user'], 'Secret': x['secret'], 'APIIntegrationcode': x['code'], 'Accept': 'application/json'}, timeout=30) if url else None
    except (requests.RequestException, ValueError):
        raise ApiFout('Autotask is nu niet bereikbaar. Probeer het later opnieuw; er is niets gewijzigd.') from None
    if not url or not url.startswith('https://') or t is None or not t.ok:
        raise ApiFout('Autotask kent deze API-gebruiker niet, of het geheim klopt niet. Er is niets gewijzigd.')
    return url


@api('po.proef')
def po_proef(c: Ctx, b: dict) -> dict:
    """Kan het portaal met de eigen sleutel alles lezen wat het nodig heeft?"""
    _zet_auth(c)
    _eis(c)
    r = vraag('proef', _wie(c))['delen']
    if all(x['ok'] for x in r):
        _bewaar(getest=datetime.now().isoformat(timespec='minutes'))
    return {'delen': r}


@api('po.doorgeef')
def po_doorgeef(c: Ctx, b: dict) -> dict:
    """{aan: bool}: alleen verkeer via het eigen doorgeefadres toelaten. De sleutel gaat direct naar het klembord, niet naar het scherm."""
    from .context import API
    _zet_auth(c)
    _eis(c)
    k = secrets.token_hex(32) if b.get('aan') else ''
    if k:
        API['app.klembord'](c, {'text': k})
    vraag('instel', _wie(c), v={'doorgeef': k})
    c.L('Klantenportaal: eigen adres via doorgeefluik ' + ('aangezet; de sleutel staat op het klembord.' if k else 'uitgezet.'))
    return {}


# ---------------------------------------------------------------- app-registratie voor inloggen met Microsoft
MS_NAAM = 'Justdata klantenportaal'
MS_SCOPES = ('openid', 'profile', 'email')
_JOB: dict = {'busy': False, 'steps': [], 'error': '', 'done': False}


@api('po.ms.start')
def po_ms_start(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    _eis(c)
    adres = _inst(True).get('adres')
    if not adres:
        raise ApiFout('Vul eerst het webadres van het portaal in.')
    with _lk:
        if _JOB['busy']:
            return {'started': False}
        _JOB.update(busy=True, steps=[], error='', done=False)
    wie = _wie(c)

    def doe():
        try:
            _registreren(adres, wie)
            _JOB['done'] = True
        except Exception as e:  # noqa: BLE001
            _JOB['error'] = str(e)[:400]
            log.info('Klantenportaal, app-registratie mislukt: %s', str(e)[:300])
        finally:
            _JOB['busy'] = False
    threading.Thread(target=doe, daemon=True, name='portaal-registratie').start()
    c.L('Inloggen met Microsoft voor het klantenportaal inrichten gestart.')
    return {'started': True}


def _stap(t: str) -> None:
    _JOB['steps'].append(t)
    log.info('Klantenportaal, app-registratie: %s', t)


def _registreren(adres: str, door: str) -> None:
    """Eigen app-registratie, alleen om te zien wie er inlogt: geen geheim en geen rechten op gegevens van de klant."""
    import msal
    from . import appid
    from .h_appinrichting import GB, GRAPH_CLI, GRAPH_ID
    _stap('Browser geopend: log in als beheerder van Justdata.')
    app = msal.PublicClientApplication(GRAPH_CLI, authority=f'https://login.microsoftonline.com/{appid.PARTNER_TENANT}')
    res = app.acquire_token_interactive(['https://graph.microsoft.com/Application.ReadWrite.All'], prompt='select_account', timeout=300)
    if 'access_token' not in res:
        raise ApiFout('Inloggen mislukt of geannuleerd: ' + str(res.get('error_description') or res.get('error') or '')[:200])
    if (res.get('id_token_claims') or {}).get('tid') != appid.PARTNER_TENANT:
        raise ApiFout('Log in met een account van Justdata.')
    s = requests.Session()
    s.headers['Authorization'] = 'Bearer ' + res['access_token']

    def g(m, pad, body=None):
        r = s.request(m, GB + pad, json=body, timeout=60)
        if r.status_code >= 400:
            t = (r.json().get('error') or {}).get('message', '') if r.content else ''
            raise ApiFout(f'Microsoft weigert ({t[:200]}).' + (' Dit moet een beheerder met de rol Cloud Application Administrator of Global Administrator doen.' if r.status_code == 403 else ''))
        return r.json() if r.content else {}
    _stap('Ingelogd. De registratie wordt gemaakt.')
    vraag('instel', door, v={'client': registratie(g, GRAPH_ID, adres)})
    _bewaar(msAdres=adres)
    _stap('Klaar. Klanten kunnen nu inloggen met Microsoft.')


def registratie(g, graph_id: str, adres: str) -> str:
    """Maakt de registratie of werkt haar bij; geeft de client-ID. g(methode, pad, body) praat met Graph."""
    graph = g('GET', f"/servicePrincipals?$filter=appId eq '{graph_id}'&$select=id,oauth2PermissionScopes")['value'][0]
    scopes = [{'id': x['id'], 'type': 'Scope'} for x in graph.get('oauth2PermissionScopes') or [] if x.get('value') in MS_SCOPES]
    if len(scopes) != len(MS_SCOPES):
        raise ApiFout('De rechten voor inloggen zijn niet gevonden bij Microsoft. Er is niets gemaakt.')
    body = {'displayName': MS_NAAM, 'signInAudience': 'AzureADMultipleOrgs', 'requiredResourceAccess': [{'resourceAppId': graph_id, 'resourceAccess': scopes}],
            'web': {'redirectUris': [adres + 'terug.php'], 'homePageUrl': adres, 'implicitGrantSettings': {'enableIdTokenIssuance': True, 'enableAccessTokenIssuance': False}}}
    al = g('GET', f"/applications?$filter=displayName eq '{MS_NAAM}'&$select=id,appId")['value']
    if len(al) > 1:
        raise ApiFout(f'Er zijn {len(al)} registraties met de naam {MS_NAAM}. Haal de overbodige weg in Entra en probeer het opnieuw.')
    if al:
        g('PATCH', f"/applications/{al[0]['id']}", body)
        client = al[0]['appId']
    else:
        client = g('POST', '/applications', body)['appId']
    if not g('GET', f"/servicePrincipals?$filter=appId eq '{client}'&$select=id")['value']:
        g('POST', '/servicePrincipals', {'appId': client})
    return client


# ---------------------------------------------------------------- klanten
def _klant(d: dict, cid: int) -> dict:
    k = next((x for x in d['bedrijven'] if x['id'] == cid), None)
    if not k:
        raise ApiFout('Deze klant heeft nog geen klantenportaal.')
    return k


def _gebruiker(d: dict, gid: int) -> tuple[dict, dict]:
    for k in d['bedrijven']:
        for g in k['gebruikers']:
            if g['id'] == gid:
                return k, g
    raise ApiFout('Deze gebruiker bestaat niet meer. Vernieuw de pagina.')


def _vorm_gebruiker(g: dict) -> dict:
    g = dict(g)
    g['rechten'] = json.loads(g['rechten']) if isinstance(g['rechten'], str) else g['rechten']
    nu = time.time()
    g['stand'] = ('uit' if not g['actief'] else 'actief' if g['laatst'] else 'klaar' if g['ms'] or g['ww'] else 'uitgenodigd' if g['open'] and g['uitn_tot'] > nu else 'verlopen' if g['uitgenodigd'] else 'nieuw')
    return g


def _lijst(door: str = '') -> dict:
    d = vraag('lijst', door)
    for k in d['bedrijven']:
        k['gebruikers'] = [_vorm_gebruiker(g) for g in k['gebruikers']]
        k['opties'] = k['opties'] if isinstance(k['opties'], dict) else {}
    return d


@api('po.lijst')
def po_lijst(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    return {k: v for k, v in _lijst().items() if k != 'ok'}


def _tid(cid: int) -> str:
    """De gekoppelde Microsoft 365-omgeving van dit Autotask-bedrijf ('' = niet gekoppeld)."""
    from . import h_autotask as A
    return next((t for t, k in A._klanten().items() if str((k or {}).get('companyId')) == str(cid)), '')


@api('po.klant.opties')
def po_klant_opties(c: Ctx, b: dict) -> dict:
    """{companyId, company}: voorstel voor de onderdelen, de onderliggende organisaties en de Microsoft 365-koppeling."""
    from . import h_autotask as A
    from .h_tevredenheid import organisatie
    _zet_auth(c)
    cid, naam = int(b['companyId']), str(b.get('company') or '')
    org = organisatie(cid)
    return {'geldt': D.geldt(c, cid, naam), 'kids': org['kids'], 'kidsAan': org['on'], 'm365': bool(_tid(cid)), 'mensen': sorted({str(m['name']).split(' (')[0] for m in A.medewerkers(A._at())})}


@api('po.klant')
def po_klant(c: Ctx, b: dict) -> dict:
    """{companyId, company, actief, onderdelen[], ids[], opties{}}"""
    from . import h_autotask as A
    _zet_auth(c)
    cid, naam = int(b['companyId']), str(b.get('company') or '').strip()[:120]
    o = b.get('opties') or {}
    onderdelen = [k for k, _, _ in D.ONDERDELEN if k in (b.get('onderdelen') or [])]
    kids = [int(x) for x in b.get('ids') or []]
    if kids:   # alleen echte onderdelen van deze klant: nooit per ongeluk de tickets van een ander bedrijf
        echt = {x['id'] for x in A._at().query('Companies', [{'op': 'eq', 'field': 'parentCompanyID', 'value': cid}], ['id'], 500)}
        from .h_tevredenheid import organisatie
        echt |= {x['id'] for x in organisatie(cid)['kids']}
        if set(kids) - echt:
            raise ApiFout('Een van de gekozen organisaties hoort in Autotask niet bij deze klant.')
    vanaf = str(o.get('vanaf') or '')
    opties = {'meldingen': bool(o.get('meldingen')), 'werk': o.get('werk') is not False, 'uren': bool(o.get('uren')), 'notities': 'alles' if o.get('notities') == 'alles' else 'klant',
              'taken': o.get('taken') if o.get('taken') in ('alles', 'gemarkeerd', 'fasen') else 'alles', 'aanspreek': str(o.get('aanspreek') or '').strip()[:80], **({'vanaf': vanaf} if re.fullmatch(r'\d{4}-\d\d-\d\d', vanaf) else {})}
    vraag('bedrijf.zet', _wie(c), id=cid, naam=naam, actief=1 if b.get('actief') is not False else 0, tid=_tid(cid), ids=kids, onderdelen=onderdelen, opties=opties)
    c.L(f"Klantenportaal van {naam} {'bewaard' if b.get('actief') is not False else 'uitgezet'}.")
    _start_bijwerken(c, cid)
    return {}


@api('po.klant.weg')
def po_klant_weg(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    k = _klant(_lijst(), int(b['companyId']))
    vraag('bedrijf.weg', _wie(c), id=k['id'])
    c.L(f"Klantenportaal van {k['naam']} verwijderd, met alle gebruikers.")
    return {}


# ---------------------------------------------------------------- gebruikers
@api('po.mensen')
def po_mensen(c: Ctx, b: dict) -> dict:
    """{companyId, company, ids[], bron: autotask | m365}: wie er kan worden toegevoegd (wie al toegang heeft is gemarkeerd)."""
    from . import h_autotask as A
    _zet_auth(c)
    cid = int(b['companyId'])
    uit: dict = {}
    at = A._at()
    for x in at.query('Contacts', [{'op': 'in', 'field': 'companyID', 'value': [cid, *[int(i) for i in b.get('ids') or []]]}, {'op': 'eq', 'field': 'isActive', 'value': 1}],
                      ['id', 'firstName', 'lastName', 'emailAddress', 'title', 'companyID', 'primaryContact'], 1000):
        m = str(x.get('emailAddress') or '').strip().lower()
        if m:
            uit.setdefault(m, {'email': m, 'naam': f"{x.get('firstName') or ''} {x.get('lastName') or ''}".strip() or m, 'functie': x.get('title') or '', 'contact': x['id'], 'at_bedrijf': x.get('companyID'), 'hoofd': bool(x.get('primaryContact')), 'upn': ''})
    fout = ''
    if b.get('bron') == 'm365':
        try:
            cx = D._tenant(c, cid, str(b.get('company') or ''), _tid(cid))
            if not cx:
                raise ApiFout('deze klant is niet gekoppeld of niet toegankelijk')
            for u in cx.g.all('/users?$filter=accountEnabled eq true&$select=displayName,mail,userPrincipalName,jobTitle,assignedLicenses,userType&$top=999'):
                m = str(u.get('mail') or '').lower()
                if not m or u.get('userType') == 'Guest' or not u.get('assignedLicenses'):
                    continue
                r = uit.setdefault(m, {'email': m, 'naam': u.get('displayName') or m, 'functie': '', 'contact': None, 'at_bedrijf': cid, 'hoofd': False, 'upn': ''})
                r['upn'], r['functie'] = str(u.get('userPrincipalName') or '').lower(), r['functie'] or u.get('jobTitle') or ''
        except ApiFout as e:
            fout = f'De medewerkers uit Microsoft 365 zijn niet opgehaald: {str(e)[:200]}'
    al = {g['email'] for k in _lijst()['bedrijven'] for g in k['gebruikers']}
    return {'mensen': sorted(({**x, 'al': m in al} for m, x in uit.items()), key=lambda x: (not x['hoofd'], x['naam'].lower())), 'fout': fout}


@api('po.gebruiker')
def po_gebruiker(c: Ctx, b: dict) -> dict:
    """{companyId, items: [{id?, email, naam, upn?, contact?, at_bedrijf?, rol, rechten[], actief}]}"""
    _zet_auth(c)
    cid = int(b['companyId'])
    k = _klant(_lijst(), cid)
    uit, fouten = [], []
    for x in b.get('items') or []:
        naam, mail = ' '.join(str(x.get('naam') or '').split())[:120], str(x.get('email') or '').strip().lower()[:160]
        rol = x.get('rol') if x.get('rol') in {r[0] for r in ROLLEN} else 'medewerker'
        rechten = [r for r in ALLE if r in (x.get('rechten') if x.get('rechten') is not None else next(r[3] for r in ROLLEN if r[0] == rol))]
        d = {'bedrijf': cid, 'naam': naam, 'email': mail, 'upn': str(x.get('upn') or '').strip().lower(), 'rol': rol, 'rechten': rechten, 'actief': 1 if x.get('actief') is not False else 0}
        if x.get('id'):
            d['id'] = int(x['id'])
        try:
            if not x.get('contact'):
                x['contact'], x['at_bedrijf'] = _contact(c, mail, naam, cid, [int(i) for i in k['ids']])
            d['contact'], d['at_bedrijf'] = int(x['contact']), int(x['at_bedrijf'] if x.get('at_bedrijf') is not None else cid)
            uit.append({'id': vraag('gebruiker.zet', _wie(c), **d)['id'], 'naam': naam, 'email': mail})
        except ApiFout as e:
            fouten.append(f'{naam or mail}: {e}')
    if fouten and not uit:
        raise ApiFout(' '.join(fouten))
    if uit:
        c.L(f"Klantenportaal {k['naam']}: {', '.join(x['naam'] for x in uit)} bewaard.")
    return {'klaar': uit, 'fouten': fouten}


def _contact(c: Ctx, mail: str, naam: str, cid: int, ids: list[int]) -> tuple[int, int]:
    """Het portaal maakt tickets namens de contactpersoon: bestaat die nog niet in Autotask, dan maakt de app hem aan."""
    from . import h_autotask as A
    from .context import API
    if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[a-z]{2,}', mail, re.I) or not naam:
        raise ApiFout('Vul een naam en een geldig e-mailadres in.')
    at = A._at()
    r = at.query('Contacts', [{'op': 'in', 'field': 'companyID', 'value': [cid, *ids]}, {'op': 'eq', 'field': 'emailAddress', 'value': mail}], ['id', 'companyID', 'isActive'], 20)
    r = [x for x in r if x.get('isActive') not in (0, False)]
    if r:
        return int(r[0]['id']), int(r[0]['companyID'])
    voor, _, achter = naam.partition(' ')
    n = API['at.contact.nieuw'](c, {'companyId': cid, 'firstName': voor, 'lastName': achter or voor, 'email': mail})
    nr = (n.get('contact') or n).get('id')
    if not nr:
        raise ApiFout('De contactpersoon kon niet in Autotask worden aangemaakt.')
    return int(nr), cid


@api('po.gebruiker.weg')
def po_gebruiker_weg(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    k, g = _gebruiker(_lijst(), int(b['id']))
    vraag('gebruiker.weg', _wie(c), id=g['id'])
    c.L(f"{g['naam']} heeft geen toegang meer tot het klantenportaal van {k['naam']}.")
    return {}


@api('po.inkijk')
def po_inkijk(c: Ctx, b: dict) -> dict:
    """Meekijken zoals deze gebruiker het ziet (alleen lezen, twee minuten geldig, staat in het logboek van het portaal)."""
    _zet_auth(c)
    k, g = _gebruiker(_lijst(), int(b['id']))
    link = vraag('inkijk', _wie(c), id=g['id'])['link']
    _openen(link)
    c.L(f"Meegekeken in het klantenportaal van {k['naam']} zoals {g['naam']} het ziet.")
    return {}


def _openen(link: str) -> None:
    import webbrowser
    if not link.startswith(_inst().get('adres') or '-') or webbrowser.open(link) is False:
        raise ApiFout('De browser kon niet worden geopend.')


# ---------------------------------------------------------------- uitnodigen
def _uitleg(k: dict, g: dict, inst: dict, ms: bool) -> dict:
    """Alles wat de mail en de handleiding nodig hebben; recht = mag én staat aan bij deze klant."""
    nodig = {r: o for r, _, o in RECHTEN}
    return {'bedrijf': k['naam'], 'naam': g['naam'], 'email': g['email'], 'login': g['upn'] or g['email'], 'rol': next((r[1] for r in ROLLEN if r[0] == g['rol']), 'Medewerker'),
            'rechten': [r for r in ALLE if r in g['rechten'] and (not nodig[r] or nodig[r] in k['onderdelen'])], 'ms': ms, 'adres': inst.get('adres') or '', 'contact': inst.get('contact') or {},
            'aanspreek': (k['opties'] or {}).get('aanspreek') or '', 'dagen': 14}


@api('po.handleiding')
def po_handleiding(c: Ctx, b: dict) -> dict:
    """{id} (een gebruiker) of {companyId, rol}: de handleiding als pdf openen."""
    from .h_portaal_pdf import maak_pdf
    from .h_macapple import _opslaan
    from .h_rapport import _openen as tonen
    _zet_auth(c)
    d = _lijst()
    if b.get('id'):
        k, g = _gebruiker(d, int(b['id']))
    else:
        k = _klant(d, int(b['companyId']))
        r = next((r for r in ROLLEN if r[0] == b.get('rol')), ROLLEN[1])
        g = {'naam': '', 'email': 'naam@uwbedrijf.nl', 'upn': '', 'rol': r[0], 'rechten': r[3]}
    pad = _opslaan(re.sub(r'[^\w .()-]', '', f"Handleiding klantenportaal {g['naam'] or k['naam']}").strip() + '.pdf', maak_pdf(_uitleg(k, g, _inst(), bool(vraag('stand')['client'] and k['tid']))))
    tonen(Path(pad))
    return {'path': pad}


@api('po.uitnodigen')
def po_uitnodigen(c: Ctx, b: dict) -> dict:
    """{ids[], tekst?, opnieuw?: bool, proef?: bool}: nette e-mail met een persoonlijke link en de handleiding die bij deze persoon past.
    proef: naar jezelf, zonder echte link. opnieuw: de oude manier van inloggen vervalt."""
    from . import h_mail as M
    from .h_portaal_pdf import mail, maak_pdf
    _zet_auth(c)
    d, inst, s = _lijst(), _inst(), vraag('stand')
    if not s['adres']:
        raise ApiFout('Het webadres van het portaal is nog niet ingevuld (Klantenportaal > Inrichten).')
    proef, ik, mi = bool(b.get('proef')), M.afzender(c.staat), M.instellingen()
    if not ik:
        raise ApiFout('Je e-mailadres is onbekend; log opnieuw in.')
    van, antw = mi.get('klantCc') or ik, mi.get('klantCc') or (inst.get('contact') or {}).get('mail') or ik
    uit, fouten = [], []
    for gid in (b.get('ids') or [])[:1 if proef else 200]:
        k, g = _gebruiker(d, int(gid))
        try:
            if not k['actief'] or not g['actief']:
                raise ApiFout('staat uit; zet de toegang eerst aan')
            u = _uitleg(k, g, inst, bool(s['client'] and k['tid']))
            pdf = maak_pdf(u)
            link = s['adres'] if proef else vraag('gebruiker.uitnodigen', _wie(c), id=g['id'], opnieuw=1 if b.get('opnieuw') else 0)['link']
            M.verstuur(van, [ik] if proef else [g['email']], ('[PROEF] ' if proef else '') + 'Uw klantenportaal van Justdata staat klaar', mail(u, link, str(b.get('tekst') or '').strip()[:1500], _wie(c)),
                       antwoord=antw, bijlagen=[{'name': 'Handleiding klantenportaal.pdf', 'type': 'application/pdf', 'data': base64.b64encode(pdf).decode()}])
            uit.append(g['naam'])
        except ApiFout as e:
            fouten.append(f"{g['naam']}: {e}")
    if fouten and not uit:
        raise ApiFout(' '.join(fouten))
    c.L('Proef van de uitnodiging naar jezelf gestuurd.' if proef else f"Uitnodiging voor het klantenportaal verstuurd aan {', '.join(uit)}.")
    return {'klaar': uit, 'fouten': fouten, 'aan': ik if proef else ''}


@api('po.toestemming')
def po_toestemming(c: Ctx, b: dict) -> dict:
    """De link waarmee de beheerder van de klant één keer akkoord geeft op inloggen met Microsoft."""
    from urllib.parse import urlencode
    _zet_auth(c)
    k, s = _klant(_lijst(), int(b['companyId'])), vraag('stand')
    if not s['client'] or not k['tid']:
        raise ApiFout('Inloggen met Microsoft staat voor deze klant niet aan.')
    return {'link': f"https://login.microsoftonline.com/{k['tid']}/adminconsent?" + urlencode({'client_id': s['client'], 'redirect_uri': s['adres'] + 'terug.php'})}


def _ms_client(c: Ctx, b: dict):
    """(klant, client-ID, tenant van de klant via GDAP). Alleen voor een klant met een vaste koppeling aan Microsoft 365."""
    from .appid import PARTNER_TENANT
    k, s = _klant(_lijst(), int(b['companyId'])), vraag('stand')
    if not s['client'] or not k['tid']:
        raise ApiFout('Inloggen met Microsoft staat voor deze klant niet aan.')
    if k['tid'].lower() == PARTNER_TENANT.lower():
        raise ApiFout('Dit is de omgeving van Justdata zelf. Log in op het portaal als beheerder en zet bij de vraag van Microsoft een vinkje bij Toestemming namens uw organisatie.')
    cx = D._tenant(c, k['id'], k['naam'], k['tid'])
    if not cx:
        raise ApiFout('Justdata heeft nu geen toegang tot Microsoft 365 van deze klant.')
    return k, s['client'], cx


def ms_stand(g, client: str) -> tuple[str, str]:
    """(stand, id van de app bij de klant). ja = iedereen kan inloggen; nee = nog toestaan; dicht = de klant heeft de app zelf uitgezet of beperkt."""
    sp = (g.all(f"/servicePrincipals?$filter=appId eq '{client}'&$select=id,accountEnabled,appRoleAssignmentRequired") or [None])[0]
    if not sp:
        return 'nee', ''
    if sp.get('accountEnabled') is False or sp.get('appRoleAssignmentRequired'):
        return 'dicht', sp['id']
    heeft = {s for x in g.all(f"/oauth2PermissionGrants?$filter=clientId eq '{sp['id']}'") if x.get('consentType') == 'AllPrincipals' for s in (x.get('scope') or '').split()}
    return ('ja' if set(MS_SCOPES) <= heeft else 'nee'), sp['id']


def ms_toestaan(g, client: str, graph_id: str) -> None:
    """Zet het portaal bij de klant klaar voor iedereen, met alleen de drie rechten om te zien wie er inlogt (naam en e-mailadres)."""
    from .h_migapp import na_aanmaak, sp_maak
    sp = sp_maak(g, client)
    res = g.all(f"/servicePrincipals?$filter=appId eq '{graph_id}'&$select=id")[0]['id']
    al = next((x for x in g.all(f"/oauth2PermissionGrants?$filter=clientId eq '{sp}'") if x.get('resourceId') == res and x.get('consentType') == 'AllPrincipals'), None)
    if al:
        nu = (al.get('scope') or '').split()
        if not set(MS_SCOPES) <= set(nu):
            g.patch(f"/oauth2PermissionGrants/{al['id']}", {'scope': ' '.join([*nu, *(s for s in MS_SCOPES if s not in nu)])})
    else:
        na_aanmaak(lambda: g.post('/oauth2PermissionGrants', {'clientId': sp, 'consentType': 'AllPrincipals', 'resourceId': res, 'scope': ' '.join(MS_SCOPES)}))


@api('po.ms.klant')
def po_ms_klant(c: Ctx, b: dict) -> dict:
    """{companyId}: mogen de medewerkers van deze klant met Microsoft inloggen op het portaal? Alleen lezen. stand: ja | nee | dicht | onbekend"""
    from .auth import LoginFout
    _zet_auth(c)
    try:
        _, client, cx = _ms_client(c, b)
        return {'stand': ms_stand(cx.g, client)[0], 'fout': ''}
    except (ApiFout, LoginFout) as e:
        return {'stand': 'onbekend', 'fout': str(e)[:300]}


@api('po.ms.toestaan')
def po_ms_toestaan(c: Ctx, b: dict) -> dict:
    """{companyId}: het portaal één keer toestaan bij de klant, via onze eigen toegang (GDAP). Medewerkers krijgen de vraag van Microsoft dan niet."""
    from .auth import LoginFout
    from .h_appinrichting import GRAPH_ID
    _zet_auth(c)
    try:
        k, client, cx = _ms_client(c, b)
        st, _ = ms_stand(cx.g, client)
        if st == 'dicht':
            raise ApiFout('De klant heeft het klantenportaal zelf uitgezet of beperkt in Microsoft 365 (Entra > Bedrijfstoepassingen). Overleg eerst met de klant; er is niets gewijzigd.')
        if st == 'nee':
            ms_toestaan(cx.g, client, GRAPH_ID)
            for i in range(6):   # Microsoft toont een nieuwe toestemming soms pas na een paar seconden
                st = ms_stand(cx.g, client)[0]
                if st == 'ja':
                    break
                time.sleep(2 + i)
    except LoginFout as e:
        raise ApiFout(f'Microsoft 365 van deze klant is niet te openen: {str(e)[:250]}') from e
    except ApiFout as e:
        if e.status in (401, 403):
            raise ApiFout('Microsoft staat dit niet toe met onze toegang bij deze klant. Kopieer de link en laat een beheerder van de klant die één keer openen.', e.status) from e
        raise
    c.L(f"Inloggen met Microsoft op het klantenportaal toegestaan bij {k['naam'].rstrip('.')}." if st == 'ja' else f"Inloggen met Microsoft op het klantenportaal aangezet bij {k['naam']}; Microsoft heeft het nog niet bevestigd.")
    return {'stand': st if st == 'ja' else 'bezig'}


# ---------------------------------------------------------------- mededelingen, documenten en logboek
@api('po.bericht')
def po_bericht(c: Ctx, b: dict) -> dict:
    """{companyId | null (alle klanten), soort, titel, tekst, van?, tot} (datum met tijd, plaatselijke tijd)"""
    _zet_auth(c)
    titel = str(b.get('titel') or '').strip()[:160]
    if b.get('soort') not in BERICHT or not titel:
        raise ApiFout('Kies een soort en vul een titel in.')

    def sec(v, anders):
        try:
            return int(datetime.fromisoformat(str(v)).timestamp()) if v else anders
        except ValueError:
            raise ApiFout('De datum klopt niet.') from None
    van = sec(b.get('van'), int(time.time()))
    tot = sec(b.get('tot'), 0)
    if tot <= max(van, time.time()):
        raise ApiFout('Kies tot wanneer de mededeling zichtbaar is (in de toekomst, na het begin).')
    vraag('bericht.zet', _wie(c), bedrijf=-1 if b.get('companyId') in (None, '') else int(b['companyId']), soort=b['soort'], titel=titel, tekst=str(b.get('tekst') or '').strip()[:3000], van=van, tot=tot)
    c.L(f"Mededeling in het klantenportaal gezet: {titel}.")
    return {}


@api('po.bericht.weg')
def po_bericht_weg(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    vraag('bericht.weg', _wie(c), id=int(b['id']))
    c.L('Mededeling uit het klantenportaal gehaald.')
    return {}


@api('po.bestanden')
def po_bestanden(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    from .h_klantrapportage import ONDERDELEN, periodes
    return {'bestanden': vraag('bestand.lijst', bedrijf=int(b['companyId']))['bestanden'], 'periodes': [{'key': p['key'], 'label': p['label']} for s in ('K', 'M', 'H', 'J') for p in periodes()[s]],
            'delen': [{'key': o['key'], 'label': o['label']} for o in ONDERDELEN]}


@api('po.bestand')
def po_bestand(c: Ctx, b: dict) -> dict:
    """{companyId, soort, titel, naam, data (base64), contract?: bool}: contract = alleen wie contract en uren mag zien."""
    _zet_auth(c)
    titel, data = str(b.get('titel') or '').strip()[:160], str(b.get('data') or '').split(',', 1)[-1]
    try:
        ruw = base64.b64decode(data, validate=True)
    except ValueError:
        ruw = b''
    if not titel or not ruw.startswith(b'%PDF-'):
        raise ApiFout('Kies een pdf-bestand en geef het een titel.')
    if len(ruw) > 7_000_000:
        raise ApiFout('Het bestand is groter dan 7 MB. Kies een kleiner bestand.')
    vraag('bestand.zet', _wie(c), bedrijf=int(b['companyId']), soort='handleiding' if b.get('soort') == 'handleiding' else 'overig', titel=titel, recht='contract' if b.get('contract') else 'documenten',
          naam=re.sub(r'[^\w .()-]', '', str(b.get('naam') or ''))[:150] or 'document.pdf', data=data)
    c.L(f'Document in het klantenportaal gezet: {titel}.')
    return {}


@api('po.rapport')
def po_rapport(c: Ctx, b: dict) -> dict:
    """{companyId, company, period, parts[]}: het klantrapport (zelfde pdf als per e-mail) in het portaal zetten; dezelfde periode vervangt de vorige."""
    from .h_klantrapportage import maak
    from .h_tevredenheid import zonder_uitgezet
    _zet_auth(c)
    cid = int(b['companyId'])
    delen = zonder_uitgezet(cid, [str(x) for x in b.get('parts') or []])
    if not delen:
        raise ApiFout('Kies minstens één onderdeel voor het rapport.')
    d, pdf, basis = maak(c, cid, str(b.get('period') or ''), delen, '', str(b.get('company') or ''), 'Team Justdata', True)
    vraag('bestand.zet', _wie(c), bedrijf=cid, soort='rapport', titel=f"{d['title']} {d['period']['label']}", recht='contract' if 'blokuren' in d['order'] else 'documenten', naam=f'{basis}.pdf',
          sleutel=f"rapport-{d['period']['key']}-{'-'.join(sorted(delen))}"[:120], data=base64.b64encode(pdf).decode())
    c.L(f"{d['title']} {d['period']['label']} in het klantenportaal gezet.")
    return {'overgeslagen': [x['label'] for x in d.get('skipped') or []]}


@api('po.bestand.weg')
def po_bestand_weg(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    vraag('bestand.weg', _wie(c), id=int(b['id']))
    c.L('Document uit het klantenportaal gehaald.')
    return {}


@api('po.logboek')
def po_logboek(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    return {'regels': vraag('logboek', bedrijf=int(b['companyId']))['regels']}


@api('po.beoordelingen')
def po_beoordelingen(c: Ctx, b: dict) -> dict:
    from .h_tevredenheid import klant
    _zet_auth(c)
    return {'lijst': (klant(int(b['companyId'])).get('ratings') or [])[:100]}


# ---------------------------------------------------------------- gegevens klaarzetten
_BEZIG: dict = {}


def bijwerken(c: Ctx, k: dict) -> list[str]:
    """De stand van één klant ophalen en naar het portaal sturen; geeft wat niet lukte. Lukt niets, dan blijft 'ververst' staan zoals het was."""
    delen, fout = D.klantgegevens(c, k['id'], k['naam'], k.get('tid') or '', k['onderdelen'])
    vraag('gegevens.zet', bedrijf=k['id'], delen=delen, klaar=1 if not fout or any(delen.values()) else 0)
    return fout


def _start_bijwerken(c: Ctx, cid: int) -> bool:
    with _lk:
        if (_BEZIG.get(cid) or {}).get('bezig'):
            return False
        _BEZIG[cid] = {'bezig': True, 'fout': '', 'mist': []}
    ctx = Ctx(c.staat, 'po.auto')

    def doe():
        try:
            k = _klant(_lijst(), cid)
            _BEZIG[cid] = {'bezig': False, 'fout': '', 'mist': bijwerken(ctx, k) if k['actief'] else []}
        except Exception as e:  # noqa: BLE001
            log.info('Klantenportaal, bedrijf %s bijwerken: %s', cid, str(e)[:200])
            _BEZIG[cid] = {'bezig': False, 'fout': str(e)[:300], 'mist': []}
    threading.Thread(target=achtergrond_fn(doe), daemon=True, name='portaal-bijwerken').start()
    return True


@api('po.bijwerken')
def po_bijwerken(c: Ctx, b: dict) -> dict:
    """{companyId, alleenStand?}: nu bijwerken, of alleen vragen hoe ver het is."""
    _zet_auth(c)
    cid = int(b['companyId'])
    if not b.get('alleenStand'):
        _start_bijwerken(c, cid)
    return _BEZIG.get(cid) or {'bezig': False, 'fout': '', 'mist': []}


# ---------------------------------------------------------------- aanvragen en beoordelingen ophalen
def _nette(v) -> str:
    return ', '.join(str(x) for x in v if x) if isinstance(v, list) else str(v or '').strip()


def aanvraag_velden(soort: str, v: dict, door: str) -> dict:
    """Het formulier van het portaal -> de velden van de aanvraag in de app (h_inuit.VELDEN)."""
    w = {k: _nette(x) for k, x in (v.get('velden') or {}).items()}
    bij = lambda *ks: '; '.join(f'{k}: {w[k]}' for k in ks if w.get(k))  # noqa: E731
    if soort == 'nieuw':
        return {'functie': ', '.join(x for x in (w.get('Functie'), w.get('Afdeling')) if x), 'referentie': w.get('Zelfde rechten als') or 'n.v.t.', 'licenties': w.get('Licentie') or '',
                'rechten': bij('Gedeelde postvakken', 'Teams', 'Groepen', 'SharePoint', 'Aanvulling op de toegang') or ('zelfde als collega' if w.get('Zelfde rechten als') else ''),
                'hardware': '; '.join(x for x in (w.get('Apparatuur'), bij('Telefonie')) if x) or 'n.v.t.', 'aanvrager': door,
                'ht_afdeling': w.get('Afdeling') or '', 'ht_mobiel': w.get('Zakelijk 06-nummer') or '', 'ht_vast': w.get('Vast nummer') or ''}
    return {'postvak': '; '.join(x for x in (w.get('Postvak'), bij('Postvak voor', 'Automatisch antwoord')) if x), 'bestanden': w.get('Bestanden naar') or 'bewaren', 'licenties': w.get('Licentie') or '',
            'hardware': w.get('Apparatuur terug') or 'n.v.t.', 'aanvrager': door}


def _claim(sleutels: list[str]) -> list[str]:
    """Elke aanvraag door één app tegelijk; een claim vervalt na een kwartier (dan probeert een volgende app het)."""
    from .h_afwijkingen import muteer
    mijn: list[str] = []
    merk, nu = uuid.uuid4().hex[:8], time.time()

    def doe(d):
        mijn.clear()
        for k in [k for k, x in d.items() if nu - x['t'] > 86400]:
            del d[k]
        for k in sleutels:
            if k not in d or nu - d[k]['t'] > 900:
                d[k] = {'t': nu, 'wie': merk}
                mijn.append(k)
    muteer('portaal-werk', doe)
    return mijn


def ophalen(c: Ctx) -> int:
    """Aanvragen in en uit dienst -> afvinklijst op het ticket; beoordelingen -> klanttevredenheid. Pas daarna 'verwerkt' melden."""
    r = vraag('aanvragen')
    if not r['aanvragen'] and not r['beoordelingen']:
        return 0
    mijn = set(_claim([f"a{x['id']}" for x in r['aanvragen']] + [f"b{x['ticket']}-{x['gebruiker']}" for x in r['beoordelingen']]))
    klaar_a, klaar_b = [], []
    for x in r['aanvragen']:
        if f"a{x['id']}" in mijn and _stil('aanvraag', lambda x=x: _aanvraag(c, x)):
            klaar_a.append(x['id'])
    for x in r['beoordelingen']:
        if f"b{x['ticket']}-{x['gebruiker']}" in mijn and _stil('beoordeling', lambda x=x: _beoordeling(x)):
            klaar_b.append([x['ticket'], x['gebruiker']])
    if klaar_a or klaar_b:
        vraag('verwerkt', aanvragen=klaar_a, beoordelingen=klaar_b)
        log.info('Klantenportaal: %d aanvragen en %d beoordelingen verwerkt', len(klaar_a), len(klaar_b))
    return len(klaar_a) + len(klaar_b)


def _stil(wat: str, fn) -> bool:
    try:
        fn()
        return True
    except Exception as e:  # noqa: BLE001 - blijft staan en gaat bij een volgende ronde opnieuw
        log.info('Klantenportaal, %s niet verwerkt: %s', wat, str(e)[:200])
        return False


def _aanvraag(c: Ctx, x: dict) -> None:
    from . import h_afvinklijst as L
    from . import h_autotask as A
    from .h_inuit import HT, _ht, _nummer, _tenant_van, velden
    v, soort = x['v'] or {}, x['soort']
    if soort not in ('nieuw', 'uit') or not v.get('naam'):
        return
    at = A._at()
    t = at.req('GET', f"Tickets/{int(x['ticket'])}").get('item') or {}
    if not t.get('id'):
        raise ApiFout('het ticket is niet gevonden')
    tid, in_, ht = _tenant_van(t.get('companyID')), aanvraag_velden(soort, v, x.get('door') or ''), None
    if soort == 'nieuw':
        h, _ = _ht(c.staat, tid, '')
        ht = h['velden'] if h else None
        in_.update({k: _nummer(in_[k], (h or {}).get('tel') or 'int') for k in ('ht_mobiel', 'ht_vast') if in_.get(k)})
        if ht is not None:   # functie en afdeling hebben dan elk een eigen veld
            in_['functie'] = _nette((v.get('velden') or {}).get('Functie'))
            in_.update({HT[k][0]: in_.get(HT[k][0]) or '' for k in ht if k in HT})
    zet = {'datum': str(v.get('datum') or '')[:10], 'tijd': str(v.get('tijd') or '')[:5], 'wie': {},
           'aanvraag': {k: str(in_.get(k) or '').strip()[:500] for k, _, _ in velden(soort, ht)}, **({'ht': ht} if ht is not None else {})}
    L.van_aanvraag(c, at, t, soort, str(v['naam'])[:120], str(v.get('email') or '')[:160], zet, '', tid)


def _beoordeling(x: dict) -> None:
    from .h_tevredenheid import _wijzig
    r = {'ticket': int(x['ticket']), 'gebruiker': int(x['gebruiker']), 'nummer': x.get('nummer') or '', 'cijfer': int(x['cijfer']), 'tekst': str(x.get('tekst') or '')[:1000], 'door': x.get('door') or '',
         'at': datetime.fromtimestamp(int(x['tijd'])).isoformat(timespec='minutes')}
    _wijzig(int(x['bedrijf']), '', lambda d: d.update(ratings=([r] + [y for y in d.get('ratings') or [] if (y['ticket'], y['gebruiker']) != (r['ticket'], r['gebruiker'])])[:300]))


# ---------------------------------------------------------------- vanzelf
_PLANNER = {'gestart': False, 'staat': None}
ELKE = 300


def planner(staat) -> None:
    """Gestart na het inloggen (h_backup.opwarmen). Elke app doet mee; het portaal geeft elke klant aan hooguit één app tegelijk."""
    _PLANNER['staat'] = staat
    with _lk:
        if _PLANNER['gestart']:
            return
        _PLANNER['gestart'] = True
    threading.Thread(target=achtergrond_fn(_lus), daemon=True, name='klantenportaal').start()


def _lus() -> None:
    time.sleep(120)
    while True:
        try:
            ronde(_PLANNER['staat'])
        except Exception as e:  # noqa: BLE001
            log.info('Klantenportaal, ronde: %s', str(e)[:200])
        time.sleep(ELKE)


def ronde(staat) -> int:
    """Aanvragen ophalen, en hooguit twee klanten bijwerken (de rest komt bij een volgende ronde of een andere app)."""
    if not staat or not is_justdata(staat) or not _geheim():
        return 0
    c = Ctx(staat, 'po.auto')
    n = ophalen(c)
    _woorden_dag()
    for _ in range(2):
        k = vraag('aandebeurt').get('bedrijf')
        if not k:
            break
        bijwerken(c, {**k, 'id': int(k['id'])})
        n += 1
    return n


def _woorden_dag() -> None:
    """Eén keer per dag: nieuwe collega's en nieuwe statussen uit Autotask."""
    from . import h_autotask as A
    inst = _inst()
    grens = (datetime.now() - timedelta(hours=20)).isoformat()
    if not inst.get('nagekeken') or str(inst.get('sync') or '') > grens:
        return
    _bewaar(sync=datetime.now().isoformat(timespec='minutes'))
    w, n = D.woorden(A._at(), inst)
    vraag('instel', v={'woorden': w, 'nieuw': n})
