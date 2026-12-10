"""pfSense bijwerken vanuit de app: updates binnen de huidige versie en overstappen naar een nieuwe uitgave.

De REST API van pfSense kan dit zelf niet. Daarom zet de app (via dezelfde versleutelde Datto-opdrachten) een klein script op de firewall
(pfsense_update.php). Dat script doet het werk zelf: wachten tot het geplande moment, versie kiezen, 'pfSense-upgrade', herstarten en daarna
het REST API-pakket terugzetten (pfSense haalt dat bij elke update weg). De app hoeft dus niet open te blijven; hij kijkt alleen hoe het gaat.

Sloten: altijd eerst een verse configuratieback-up (mislukt die, dan geen update); alleen stabiele versies van dezelfde soort (CE of Plus) en nooit
terug; alleen als er voor de nieuwe versie een REST API-pakket is (anders is de firewall daarna onbereikbaar voor de app); niet bij een
dubbele uitvoering (HA/CARP); vlak voor de update controleert het script opnieuw of pfSense precies de gekozen versie aanbiedt.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import re
import secrets
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import requests

from . import h_pfsense as P
from .clients import ApiFout, achtergrond
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
CMD = '/api/v2/diagnostics/command_prompt'
RELEASES = 'https://api.github.com/repos/pfrest/pfSense-pkg-RESTAPI/releases?per_page=40'
DEEL = 820                  # een opdracht mag hooguit 1024 tekens zijn
KIJK_ELKE = 3 * 86400       # vanzelf controleren op een nieuwe versie
KIJK_GELDIG = 24 * 3600     # ouder: eerst opnieuw controleren voor een update
STAND_ELKE = 240
MAX_DUUR = 2.5 * 3600
NIET = re.compile(r'devel|snapshot|experiment|deprecat|beta|\brc\b|release candidate|legacy|end of life', re.I)
LOOPT = ('klaarzetten', 'gepland', 'bezig', 'herstart')
_CACHE: dict = {}
_LUS: dict = {}


# ---------------------------------------------------------------- versies
def _basis(v) -> str:
    m = re.search(r'\d+\.\d+(?:\.\d+)?', str(v or ''))
    return m[0] if m else ''


def _t(v) -> tuple:
    d = tuple(int(x) for x in _basis(v).split('.') if x)
    return d + (0,) * (3 - len(d)) if d else ()


def _plus(v) -> bool:
    """pfSense Plus telt in jaren (25.07), de gratis CE in losse nummers (2.8)."""
    return bool(_t(v)) and _t(v)[0] >= 20


def api_pakketten() -> dict:
    """{'2.8.1': {'url', 'sha'}}: per pfSense-versie het nieuwste stabiele REST API-pakket. Openbaar, er gaat niets van een klant mee."""
    item = _CACHE.get('api')
    if item and time.time() - item[0] < 6 * 3600:
        return item[1]
    try:
        r = requests.get(RELEASES, headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'Mozilla/5.0'}, timeout=30)
        r.raise_for_status()
        uit: dict = {}
        for rel in r.json():
            if rel.get('draft') or rel.get('prerelease'):
                continue
            for a in rel.get('assets') or []:
                m = re.fullmatch(r'pfSense-(\d+(?:\.\d+)+)-pkg-RESTAPI\.pkg', str(a.get('name') or ''))
                url = str(a.get('browser_download_url') or '')
                if m and url.startswith('https://github.com/pfrest/pfSense-pkg-RESTAPI/releases/download/'):
                    sha = str(a.get('digest') or '')
                    uit.setdefault(m[1], {'url': url, 'sha': sha[7:] if re.fullmatch(r'sha256:[0-9a-f]{64}', sha) else ''})
        if uit:
            _CACHE['api'] = (time.time(), uit)
        return uit
    except (requests.RequestException, ValueError) as e:
        log.info('REST API-pakketten voor pfSense: %s', str(e)[:150])
        return item[1] if item else {}


def opties(k: dict, pakketten: dict) -> list[dict]:
    """Wat deze firewall kan krijgen, nieuwste eerst: [{versie, repo, soort: 'update'|'uitgave', naam, ok, waarom}]."""
    nu, uit = k.get('versie') or '', {}
    if k.get('rc') == 2 and _basis(k.get('nieuw')):
        v = _basis(k['nieuw'])
        uit[v] = {'versie': v, 'repo': k['repo'], 'soort': 'update' if _t(v)[:2] == _t(nu)[:2] else 'uitgave', 'naam': k['nieuw']}
    for r in k.get('repos') or []:
        v = _basis(r.get('descr'))
        if not v or NIET.search(r['descr']) or r['name'] == k.get('repo') or _plus(v) != _plus(nu) or _t(v) <= _t(nu) or v in uit:
            continue
        if not _plus(nu) and re.search(r'\bplus\b', r['descr'], re.I):
            continue
        uit[v] = {'versie': v, 'repo': r['name'], 'soort': 'update' if _t(v)[:2] == _t(nu)[:2] else 'uitgave', 'naam': v}
    for o in uit.values():
        o['ok'] = o['versie'] in pakketten
        o['waarom'] = '' if o['ok'] else 'Voor deze versie bestaat nog geen REST API-pakket. Na de update zou de app de firewall niet meer kunnen beheren. Zodra het er is, kan hij hier.'
    return sorted(uit.values(), key=lambda o: _t(o['versie']), reverse=True)


def _blokkades(k: dict) -> list[str]:
    b = []
    if k.get('ha') or k.get('carp'):
        b.append('Deze firewall werkt samen met een tweede (HA/CARP). Die twee moeten in een vaste volgorde worden bijgewerkt: doe dat in pfSense zelf.')
    if k.get('vrij') is not None and int(k['vrij']) < 1500:
        b.append(f"Er is te weinig schijfruimte vrij ({int(k['vrij'])} MB, minstens 1500 nodig).")
    if k.get('bezig'):
        b.append('Er loopt nu al een update of installatie op deze firewall.')
    return b


def _letop(k: dict) -> list[str]:
    n = []
    pk = [str(x) for x in k.get('pakketten') or [] if not re.search('restapi', str(x), re.I)]
    if pk:
        n.append(f"Extra pakketten worden meegenomen: {', '.join(pk[:8])}{' en meer' if len(pk) > 8 else ''}. Controleer die na afloop.")
    if k.get('wg'):
        n.append('Er zijn WireGuard-tunnels. Controleer na afloop of die weer verbonden zijn.')
    return n


# ---------------------------------------------------------------- script naar de firewall
def _script() -> str:
    basis = Path(getattr(sys, '_MEIPASS', '')) / 'm365beheer' if getattr(sys, 'frozen', False) else Path(__file__).parent
    return (basis / 'pfsense_update.php').read_text(encoding='utf-8').replace('\r\n', '\n')


def _cmd(c: str) -> dict:
    if len(c) > 1000:
        raise ApiFout('Interne fout: de opdracht voor de pfSense is te lang.')
    return {'m': 'POST', 'p': CMD, 'b': {'command': c}}


def _zet_bestand(pad: str, data: bytes) -> list[dict]:
    """Bestand in stukjes (base64) op de firewall zetten; pas op zijn plek als de vingerafdruk klopt."""
    b64 = base64.b64encode(data).decode()
    sha = hashlib.sha256(data).hexdigest()
    uit = [_cmd(f"mkdir -p -m 700 {pad.rsplit('/', 1)[0]}; rm -f {pad}.b64")]
    uit += [_cmd(f"printf %s '{b64[i:i + DEEL]}' >> {pad}.b64") for i in range(0, len(b64), DEEL)]
    uit.append(_cmd(f"/usr/local/bin/php -r 'file_put_contents($argv[2], base64_decode(file_get_contents($argv[1])));' {pad}.b64 {pad}.nieuw; rm -f {pad}.b64; [ \"$(sha256 -q {pad}.nieuw)\" = {sha} ] && mv {pad}.nieuw {pad} && echo GEZET"))
    return uit


def _uitvoer(r: dict) -> str:
    d = P._data(r)
    if d == 404:
        raise ApiFout('De beheerkant (REST API) van deze pfSense antwoordt niet.')
    return str((d or {}).get('output') or '') if isinstance(d, dict) else ''


def _eis_gezet(uitkomsten: list) -> None:
    if not any('GEZET' in _uitvoer(r) for r in uitkomsten):
        raise ApiFout('Het updatescript kon niet op de firewall worden gezet. Er is niets gewijzigd.')


def _json(tekst: str) -> dict:
    m = re.search(r'\{.*\}', tekst, re.S)
    try:
        return json.loads(m[0]) if m else {}
    except ValueError:
        return {}


def _upd(fid: str, fn) -> dict:
    """Vers lezen, 'upd' van deze firewall aanpassen en opslaan."""
    def doe(d):
        fw = next((x for x in d['firewalls'] if x.get('id') == fid), None)
        if fw is None:
            raise ApiFout('Deze firewall staat niet (meer) in de app.')
        u = fw.setdefault('upd', {})
        uit = fn(u)
        return u if uit is None else uit
    return P._wijzig(doe)


def _gekoppeld(fid) -> dict:
    fw = P._fw(str(fid or ''), True)
    if fw.get('state') != 'gekoppeld':
        raise ApiFout('Deze firewall is nog niet gekoppeld.')
    return fw


# ---------------------------------------------------------------- controleren
def _kijk_job(fw: dict, wie: str = 'automatisch') -> str:
    def na(job):
        res = job['result'].get('results') or []
        _eis_gezet(res[:n])
        k = next((x for x in (_json(_uitvoer(r)) for r in res[n + 1:]) if x.get('versie')), None)
        if not k:
            raise ApiFout('De pfSense gaf geen antwoord op de vraag welke versies er zijn. Probeer het later opnieuw.')
        log.info("pfSense '%s': versie %s, aanbod rc=%s '%s', lijsten %s", fw.get('name'), k.get('versie'), k.get('rc'), k.get('nieuw'), [r.get('descr') for r in k.get('repos') or []])
        opt = opties(k, api_pakketten())
        c = {'ts': time.time(), 'at': datetime.now().strftime('%d-%m-%Y %H:%M'), 'versie': k['versie'], 'repo': k.get('repo'), 'opties': opt, 'blok': _blokkades(k), 'letop': _letop(k),
             'fout': '' if k.get('rc') in (0, 2) else f"pfSense kon niet controleren op updates: {str(k.get('uit') or '')[:200] or 'geen verbinding met de updateserver'}"}
        _upd(fw['id'], lambda u: u.update(check=c, kijkFout=''))
        job['uitkomst'] = {'check': c}
    zet = _zet_bestand('/tmp/jd/jd.php', _script().encode())
    n = len(zet)
    lees = "i=0; while [ $i -lt 45 ] && [ ! -f /tmp/jd-kijk.json ]; do sleep 1; i=$((i+1)); done; cat /tmp/jd-kijk.json"
    return P._job(fw, 'update.kijk', [*zet, _cmd('rm -f /tmp/jd-kijk.json; /usr/sbin/daemon -f /usr/local/bin/php /tmp/jd/jd.php kijk; echo gestart'), *[_cmd(lees)] * 4, _cmd('rm -rf /tmp/jd /tmp/jd-kijk.json')], wie=wie, na=na)


@api('pf.update.kijk')
def pf_update_kijk(c: Ctx, b: dict) -> dict:
    """{id}: welke versies kan deze firewall krijgen? Wijzigt niets."""
    _zet_auth(c)
    return {'job': _kijk_job(_gekoppeld(b.get('id')), P._wie(c))}


# ---------------------------------------------------------------- bijwerken
def _moment(t) -> float:
    """'2026-12-10T21:00' -> tijdstempel; leeg = nu."""
    if not t:
        return 0.0
    try:
        ts = datetime.strptime(str(t)[:16], '%Y-%m-%dT%H:%M').timestamp()
    except ValueError:
        raise ApiFout('Kies een geldige datum en tijd.') from None
    if ts < time.time() + 120:
        raise ApiFout('Kies een moment in de toekomst, of kies Nu bijwerken.')
    if ts > time.time() + 30 * 86400:
        raise ApiFout('Verder dan een maand vooruit plannen kan niet.')
    return ts


@api('pf.update.start')
def pf_update_start(c: Ctx, b: dict) -> dict:
    """{id, versie, at?}: back-up maken en daarna de update starten of klaarzetten. De firewall voert hem zelf uit."""
    _zet_auth(c)
    fw = _gekoppeld(b.get('id'))
    u = fw.get('upd') or {}
    k, oud = u.get('check') or {}, u.get('plan') or {}
    if oud.get('state') in LOOPT:
        raise ApiFout('Voor deze firewall staat al een update klaar of hij loopt al.')
    if time.time() - (k.get('ts') or 0) > KIJK_GELDIG:
        raise ApiFout('De controle is ouder dan een dag. Kies eerst Controleren op updates.')
    if k.get('blok'):
        raise ApiFout(k['blok'][0])
    o = next((x for x in k.get('opties') or [] if x['versie'] == str(b.get('versie') or '')), None)
    if not o:
        raise ApiFout('Deze versie wordt niet (meer) aangeboden. Controleer opnieuw op updates.')
    pk = api_pakketten()
    if o['versie'] not in pk:
        raise ApiFout(o['waarom'] or 'Het REST API-pakket voor deze versie is nu niet op te vragen. Probeer het later opnieuw.')
    at = _moment(b.get('at'))
    wie = P._wie(c)
    plan = {'id': secrets.token_hex(6), 'versie': o['versie'], 'repo': o['repo'], 'van': k['versie'], 'at': at, 'start': time.time(), 'by': wie, 'state': 'klaarzetten',
            'when': datetime.fromtimestamp(at).strftime('%d-%m-%Y %H:%M') if at else 'nu', 'tekst': 'Back-up maken en update klaarzetten', 'look': time.time()}

    def claim(x):
        if (x.get('plan') or {}).get('state') in LOOPT:
            raise ApiFout('Voor deze firewall staat al een update klaar of hij loopt al.')
        x['plan'] = plan
    _upd(fw['id'], claim)

    def mis(e):
        _zet_plan(fw['id'], plan['id'], state='fout', tekst=f'{e} Er is niets gewijzigd.' if 'niets gewijzigd' not in str(e) else str(e))

    def na(job):
        res = job['result'].get('results') or []
        _eis_gezet(res[:n1])
        _eis_gezet(res[n1:n1 + n2])
        s = _json(_uitvoer(res[-1]))
        if s.get('id') != plan['id']:
            raise ApiFout('De firewall heeft de update niet gestart.')
        _verwerk(fw, plan['id'], s)
        job['uitkomst'] = {'state': s['state']}
    # de huidige versie hoort er ook bij: wordt de update teruggedraaid, dan kan het pakket daarvoor terug
    opdracht = {'id': plan['id'], 'versie': o['versie'], 'repo': o['repo'], 'at': int(at), 'api': {v: pk[v] for v in (o['versie'], _basis(k['versie'])) if v in pk}}
    s1, s2 = _zet_bestand('/conf/jd/jd.php', _script().encode()), _zet_bestand('/conf/jd/plan.json', json.dumps(opdracht).encode())
    n1, n2 = len(s1), len(s2)
    vast = _cmd('rm -f /conf/jd/plan.json /conf/jd/stand.json')
    begin = _cmd('[ -f /conf/jd/plan.json ] && /usr/sbin/daemon -f /usr/local/bin/php /conf/jd/jd.php plan; i=0; while [ $i -lt 30 ] && [ ! -f /conf/jd/stand.json ]; do sleep 1; i=$((i+1)); done; cat /conf/jd/stand.json')
    reqs = [vast, *s1, *s2, begin]
    n1 += 1
    try:
        bk = P._backup_job(fw, wie)
        jid = P._job(fw, 'update.start', reqs, wie=wie, na=na, eerst=bk)
    except ApiFout as e:
        mis(e)
        raise

    def volg():   # mislukt de back-up of het klaarzetten, dan moet dat op het scherm komen
        while P._JOBS[jid]['state'] == 'wacht':
            time.sleep(1)
        if P._JOBS[jid]['state'] == 'fout':
            mis(P._JOBS[jid]['error'])
    threading.Thread(target=volg, daemon=True).start()
    _lus_start()
    c.L(f"pfSense '{fw['name']}' van {fw['companyName']}: update van {k['versie']} naar {o['versie']} {'gepland op ' + plan['when'] if at else 'gestart'}.")
    return {'job': jid}


@api('pf.update.weg')
def pf_update_weg(c: Ctx, b: dict) -> dict:
    """{id}: geplande update annuleren, of een afgeronde/mislukte melding van het scherm halen."""
    _zet_auth(c)
    fw = _gekoppeld(b.get('id'))
    p = (fw.get('upd') or {}).get('plan') or {}
    if p.get('state') not in LOOPT:
        _upd(fw['id'], lambda u: u.pop('plan', None) and None)
        return {}
    if p['state'] != 'gepland':
        raise ApiFout('De update is al begonnen en kan niet meer worden gestopt.')

    def na(job):
        s = _json(_uitvoer((job['result'].get('results') or [None])[0]))
        _verwerk(fw, p['id'], s)
        if s.get('state') not in ('weg', None):
            raise ApiFout('Annuleren lukte niet meer: de update is al begonnen.')
        job['uitkomst'] = {'state': 'weg'}
    c.L(f"pfSense '{fw['name']}' van {fw['companyName']}: geplande update geannuleerd.")
    return {'job': P._job(fw, 'update.weg', [_cmd('/usr/local/bin/php /conf/jd/jd.php weg')], wie=P._wie(c), na=na)}


# ---------------------------------------------------------------- volgen
def _zet_plan(fid: str, pid: str, **velden) -> None:
    def fn(u):
        if (u.get('plan') or {}).get('id') == pid:
            u['plan'].update(velden)
    _upd(fid, fn)


def _verwerk(fw: dict, pid: str, s: dict) -> None:
    """Stand van het script op de firewall overnemen."""
    if s.get('id') != pid or not s.get('state'):
        return
    _zet_plan(fw['id'], pid, state=s['state'], tekst=str(s.get('tekst') or '')[:400], eind=time.time() if s['state'] not in LOOPT else None)
    if s['state'] in LOOPT:
        return
    log.info("pfSense '%s': update %s: %s", fw.get('name'), s['state'], s.get('tekst'))
    if s['state'] in ('klaar', 'fout', 'gemist'):
        if s.get('nu'):
            P._zet_fw(fw['id'], version=s['nu'])
        _upd(fw['id'], lambda u: u.pop('check', None) and None)
        P._ververs(P._fw(fw['id'], True), 'automatisch')


def _volg(fw: dict) -> None:
    p = fw['upd']['plan']
    begin = p.get('at') or p['start']
    te_lang = time.time() > begin + MAX_DUUR

    def na(job):
        s = _json(_uitvoer((job['result'].get('results') or [None])[0]))
        _verwerk(fw, p['id'], s)
        if te_lang and s.get('state') in LOOPT:
            raise ApiFout('duurt te lang')
        job['uitkomst'] = {}
    jid = P._job(fw, 'update.stand', [_cmd('cat /conf/jd/stand.json')], wie='automatisch', na=na)
    while P._JOBS[jid]['state'] == 'wacht':
        time.sleep(2 if not P.UITVOER else .2)
    if P._JOBS[jid]['state'] == 'fout':
        if te_lang:
            _zet_plan(fw['id'], p['id'], state='fout', eind=time.time(), tekst='De firewall is na de update niet meer bereikbaar voor de app. Controleer hem ter plaatse of via de beheerpagina. Laatste stap: ' + (p.get('tekst') or ''))
        else:   # tijdens het herstarten en het terugzetten van de REST API is geen antwoord normaal
            _zet_plan(fw['id'], p['id'], state='herstart', tekst='De firewall wordt bijgewerkt en start opnieuw op. Dit duurt meestal 10 tot 40 minuten.')


def _ronde() -> None:
    for fw in P._instellingen(True).get('firewalls') or []:
        if fw.get('state') != 'gekoppeld':
            continue
        u = fw.get('upd') or {}
        p = u.get('plan') or {}
        nu = time.time()
        if p.get('state') == 'klaarzetten' and nu - p['start'] > 2700:   # de app die hem klaarzette is gesloten
            _zet_plan(fw['id'], p['id'], state='fout', tekst='Het klaarzetten is niet afgemaakt (de app werd gesloten). Controleer opnieuw op updates.')
        elif p.get('state') in ('gepland', 'bezig', 'herstart') and nu > (p.get('at') or 0) + 120 and nu - (p.get('look') or 0) > STAND_ELKE:
            _zet_plan(fw['id'], p['id'], look=nu)   # apps van collega's slaan hem dan over
            _volg(fw)
        elif p.get('state') not in LOOPT and nu - max((u.get('check') or {}).get('ts') or 0, u.get('kijkTry') or 0) > KIJK_ELKE and not P._BEZIG.get(fw['id']):
            _upd(fw['id'], lambda x: x.update(kijkTry=time.time()))
            _kijk_job(fw)
            time.sleep(20)


def _lus_start() -> None:
    if _LUS.get('t') or P.UITVOER:
        return

    def lus():
        time.sleep(120)
        while True:
            try:
                if P._STAAT.get('staat') is not None:
                    with achtergrond():
                        _ronde()
            except Exception as e:  # noqa: BLE001
                log.info('pfSense-updates: %s', str(e)[:200])
            time.sleep(60)
    _LUS['t'] = threading.Thread(target=lus, daemon=True, name='pf-update')
    _LUS['t'].start()


# ---------------------------------------------------------------- scherm en bel
def naar_buiten(fw: dict) -> dict:
    u = fw.get('upd') or {}
    k, p = u.get('check'), u.get('plan')
    beste = next((o for o in (k or {}).get('opties') or [] if o['ok']), None)
    return {'check': {x: k.get(x) for x in ('at', 'versie', 'opties', 'blok', 'letop', 'fout')} | {'oud': time.time() - k['ts'] > KIJK_GELDIG} if k else None,
            'plan': {x: p.get(x) for x in ('versie', 'van', 'when', 'by', 'state', 'tekst')} | {'loopt': p.get('state') in LOOPT} if p else None, 'beste': beste['versie'] if beste else ''}


def punten(fw: dict) -> list[dict]:
    x = naar_buiten(fw)
    p = x['plan']
    if p and p['state'] in ('fout', 'gemist'):
        return [{'level': 'err', 'text': f"Update naar {p['versie']} niet gelukt: {p['tekst']}", 'tab': 'update'}]
    if x['beste'] and not (p and p['loopt']):
        return [{'level': 'warn', 'text': f"Nieuwe versie beschikbaar: {x['beste']} (nu {fw.get('version') or x['check']['versie']})", 'tab': 'update'}]
    return []


def melding() -> list[dict]:
    uit, nieuw = [], []
    for fw in P._instellingen().get('firewalls') or []:
        if fw.get('state') != 'gekoppeld':
            continue
        naam = f"{fw.get('companyName')} - {fw.get('name')}"
        x = naar_buiten(fw)
        p = (fw.get('upd') or {}).get('plan') or {}
        if p.get('state') in ('fout', 'gemist', 'klaar') and time.time() - (p.get('eind') or p.get('start') or 0) < 3 * 86400:
            goed = p['state'] == 'klaar'
            uit.append({'id': f"pf-upd-{p['id']}-{p['state']}", 'kind': 'draytek', 'go': 'pfsense', 'urgent': not goed, 'at': '', 'title': f"pfSense {naam}: {'bijgewerkt' if goed else 'update niet gelukt'}", 'text': str(p.get('tekst') or '')[:160]})
        elif x['beste'] and p.get('state') not in LOOPT:
            nieuw.append((fw['id'], naam, x['beste']))
    if nieuw:
        uit.append({'id': 'pf-nieuw-' + '-'.join(sorted(f'{i[:4]}{v}' for i, _, v in nieuw))[:200], 'kind': 'draytek', 'go': 'pfsense', 'urgent': False, 'at': '',
                    'title': f"{len(nieuw)} pfSense-firewall{'s' if len(nieuw) > 1 else ''} met een nieuwe versie beschikbaar",
                    'text': f"{', '.join(n for _, n, _ in nieuw[:3])}{' en meer' if len(nieuw) > 3 else ''} · bijwerken of inplannen"})
    return uit
