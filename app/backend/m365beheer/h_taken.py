"""Taakbeheer, opdrachten als de aangemelde gebruiker en certificaten in het consolevenster (v2.172).

Zelfde versleutelde kanaal als de verkenner (h_verkenner, console/verkenner.ps1); in Datto RMM hoeft niets te veranderen.
- Taakbeheer: programma's, prestaties, opstartprogramma's en aangemelde gebruikers. Wat Windows of de Datto-agent nodig heeft, is niet te stoppen.
- Als de gebruiker: de console is SYSTEM. Een eenmalige Windows-taak start de opdracht in de sessie van de gebruiker, met zijn eigen rechten (nooit als
  beheerder). De taak is direct weer weg, de hulpmap na afloop ook. Elke opdracht is een los proces; alleen de map waarin je staat blijft bewaard.
- Certificaat (PFX): de gebruiker moet aangemeld zijn, want alleen in zijn eigen sessie kan Windows de sleutel voor hem bewaren. Bestand en wachtwoord gaan
  versleuteld naar de computer en daar via een pijp die alleen deze gebruiker kan openen: nooit op schijf, nooit in een logboek of verslag.
"""
from __future__ import annotations

import base64
import datetime as dt
import os
import re
import time

from . import h_verkenner as V
from .clients import ApiFout
from .context import Ctx, api

PRIO = {'Idle': 'laag', 'BelowNormal': 'lager dan normaal', 'Normal': 'normaal', 'AboveNormal': 'hoger dan normaal', 'High': 'hoog'}
SESSIE = {'bericht': 'bericht gestuurd', 'verbreek': 'sessie verbroken', 'afmelden': 'afgemeld'}
PFX_MAX = 2_000_000


def _sid(b: dict) -> str:
    s = str(b.get('sid') or '')
    if not re.fullmatch(r'S-1-(5-21|12-1)(-\d{1,10}){4}', s):
        raise ApiFout('Kies een aangemelde gebruiker.')
    return s


def _getal(b: dict, k: str) -> int:
    try:
        return int(b.get(k))
    except (TypeError, ValueError) as e:
        raise ApiFout('Kies een regel uit de lijst.') from e


# ---------------------------------------------------------------- taakbeheer
@api('con.sessies')
def con_sessies(c: Ctx, b: dict) -> dict:
    """{id}: wie is er aangemeld op deze computer."""
    s, v = V._v(c, b)
    return {'l': V._doe(v, {'a': 'sessies'}, 60).get('l') or []}


@api('con.taken')
def con_taken(c: Ctx, b: dict) -> dict:
    """{id}: alle programma's en de stand van processor, geheugen, schijf en netwerk. Processorgebruik per programma = verschil met de vorige keer."""
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'taken'}, 90)
    l, pc, nu = r.get('l') or [], r.get('pc') or {}, int(r.get('nu') or 0)
    was, kern = s.get('taken') or {}, max(1, int(pc.get('kern') or 1))
    duur = nu - int(was.get('nu') or 0)
    vers = was and 500 <= duur <= 60_000
    for x in l:
        k = f"{x['i']}-{x['s']}"
        o = (was.get('l') or {}).get(k) if vers else None
        x['cpu'] = round(min(100.0, max(0.0, (x['c'] - o[0]) * 100 / duur / kern)), 1) if o else (0.0 if vers else None)
        x['ios'] = max(0, int((x['io'] - o[1]) * 1000 / duur)) if o else None
    s['taken'] = {'nu': nu, 'l': {f"{x['i']}-{x['s']}": (x['c'], x['io']) for x in l}}
    if not s.get('taakgezien'):
        s['taakgezien'] = True
        V._verslag(v, 'taakbeheer bekeken')
    return {'l': l, 'pc': pc, 'zelf': r.get('zelf')}


@api('con.taak.eind')
def con_taak_eind(c: Ctx, b: dict) -> dict:
    """{id, pid, start, boom}: een programma stoppen (boom = ook alles wat het zelf startte)."""
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'taakeind', 'p': _getal(b, 'pid'), 's': _getal(b, 'start'), 'boom': bool(b.get('boom'))}, 60)
    f = r.get('f') or []
    V._verslag(v, f"programma gestopt: {r.get('naam')}" + (f" en {r['n'] - 1} onderliggende" if (r.get('n') or 0) > 1 else '') + (f" ({len(f)} niet gelukt)" if f else ''))
    return {'n': r.get('n') or 0, 'fouten': f}


@api('con.taak.prio')
def con_taak_prio(c: Ctx, b: dict) -> dict:
    """{id, pid, start, naam, prio}"""
    p = str(b.get('prio') or '')
    if p not in PRIO:
        raise ApiFout('Kies een prioriteit.')
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'taakprio', 'p': _getal(b, 'pid'), 's': _getal(b, 'start'), 'naam': p}, 30)
    V._verslag(v, f"prioriteit van {str(b.get('naam') or 'programma')[:80]}: {PRIO[p]}")
    return {'pr': r.get('pr')}


@api('con.sessie.doe')
def con_sessie_doe(c: Ctx, b: dict) -> dict:
    """{id, sessie, actie: bericht|verbreek|afmelden, tekst}"""
    a, t = str(b.get('actie') or ''), str(b.get('tekst') or '').strip()
    if a not in SESSIE:
        raise ApiFout('Onbekende actie.')
    if a == 'bericht' and not 1 <= len(t) <= 1000:
        raise ApiFout('Typ een bericht van hooguit 1000 tekens.')
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'sessiedoe', 'p': _getal(b, 'sessie'), 'naam': a, 'q': t}, 60)
    V._verslag(v, f"{r.get('u')}: {SESSIE[a]}" + (f" ({t[:200]})" if a == 'bericht' else ''))
    return {}


@api('con.opstart')
def con_opstart(c: Ctx, b: dict) -> dict:
    """{id}: wat start er mee met Windows (voor iedereen en voor wie nu is aangemeld)."""
    s, v = V._v(c, b)
    return {'l': V._doe(v, {'a': 'opstart'}, 60).get('l') or []}


@api('con.opstart.zet')
def con_opstart_zet(c: Ctx, b: dict) -> dict:
    """{id, item, aan}: zelfde schakelaar als in Taakbeheer van Windows; het programma zelf blijft staan."""
    s, v = V._v(c, b)
    x = V._doe(v, {'a': 'opstartzet', 'p': str(b.get('item') or '')[:600], 'aan': bool(b.get('aan'))}, 60).get('x') or {}
    V._verslag(v, f"opstartprogramma {x.get('n')} ({x.get('u') or 'alle gebruikers'}): {'aan' if x.get('aan') else 'uit'}")
    return {'x': x}


# ---------------------------------------------------------------- opdrachten als de gebruiker
@api('con.als.start')
def con_als_start(c: Ctx, b: dict) -> dict:
    """{id, sid, wie, shell: ps|cmd, text, map, open}: open = een programma zichtbaar starten bij de gebruiker."""
    sid, t, shell = _sid(b), str(b.get('text') or '').replace('\x00', ''), 'cmd' if b.get('shell') == 'cmd' else 'ps'
    if not t.strip():
        raise ApiFout('Typ een opdracht.')
    if len(t) > 60_000:
        raise ApiFout('De opdracht is te lang (maximaal 60.000 tekens).')
    if b.get('open'):   # zoals Uitvoeren in Windows
        t, shell = t.strip().split('\n')[0].strip(), 'cmd'
        if not t.startswith('"') and re.match(r'^[A-Za-z]:\\[^"]* [^"]*\.(exe|lnk|msc|bat|cmd)$', t, re.I):
            t = f'"{t}"'
        t = f'start "" {t}'
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'alsstart', 'sid': sid, 'shell': shell, 'x': t, 'cwd': str(b.get('map') or '')[:1000]}, 60)
    s['opdrachten'].append((time.time(), 'g' + shell, f"als {str(b.get('wie') or 'de gebruiker')[:120]}: {t.strip()[:4000]}"))
    return {'run': r.get('id')}


@api('con.als.lees')
def con_als_lees(c: Ctx, b: dict) -> dict:
    """{id, run, van}: nieuwe uitvoer; done zodra de opdracht klaar is en alles is gelezen."""
    s, v = V._v(c, b)
    r = V._doe(v, {'a': 'alslees', 'p': str(b.get('run') or ''), 'van': max(0, int(b.get('van') or 0))}, 45)
    return {'x': r.get('x') or '', 'van': r.get('van') or 0, 'done': bool(r.get('klaar')), 'code': r.get('code'), 'map': r.get('cwd') or '',
            'weg': ('gestopt' if r.get('start') else 'nietgestart') if r.get('weg') else ''}


@api('con.als.stop')
def con_als_stop(c: Ctx, b: dict) -> dict:
    s, v = V._v(c, b)
    V._doe(v, {'a': 'alsstop', 'p': str(b.get('run') or '')}, 45)
    return {}


# ---------------------------------------------------------------- certificaat (PFX)
def _naam(n) -> str:
    from cryptography.x509.oid import NameOID
    for o in (NameOID.COMMON_NAME, NameOID.EMAIL_ADDRESS, NameOID.ORGANIZATION_NAME):
        x = n.get_attributes_for_oid(o)
        if x:
            return str(x[0].value)
    return n.rfc4514_string()


def pfx(b: dict) -> dict:
    """Bestand en wachtwoord controleren. {data, w (het wachtwoord dat past), cert, roots[], other, anders (zelfde inhoud, ouder slot) }"""
    from cryptography.exceptions import UnsupportedAlgorithm
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.serialization import pkcs12
    try:
        data = base64.b64decode(str(b.get('data') or ''), validate=True)
    except ValueError as e:
        raise ApiFout('Dit bestand is niet te lezen.') from e
    if not data:
        raise ApiFout('Kies eerst het certificaatbestand.')
    if len(data) > PFX_MAX:
        raise ApiFout('Dit bestand is te groot voor een certificaat.')
    if data[:1] != b'\x30':
        raise ApiFout('Dit is geen PFX-bestand. Een certificaat met persoonlijke sleutel eindigt op .pfx of .p12.')
    w = str(b.get('password') or '')
    uit = {'data': data, 'w': w, 'cert': None, 'roots': [], 'other': 0, 'anders': None}
    p = None
    for poging in dict.fromkeys((w, w.strip())):   # bij plakken komt er vaak een spatie of regeleinde mee
        for ww in ((poging.encode(),) if poging else (None, b'')):
            try:
                p = pkcs12.load_pkcs12(data, ww)
                uit['w'] = poging
                break
            except UnsupportedAlgorithm:   # oud slot dat de app niet kent; Windows zelf kan het wel openen
                return uit
            except ValueError:
                continue
        if p:
            break
    if not p:
        raise ApiFout('Het wachtwoord hoort niet bij dit bestand.' if w else 'Dit bestand heeft een wachtwoord. Plak het wachtwoord.')
    if not p.key or not p.cert:
        raise ApiFout('In dit bestand zit geen certificaat met een persoonlijke sleutel.')
    x = p.cert.certificate
    tot, nu = x.not_valid_after_utc, dt.datetime.now(dt.timezone.utc)
    uit['cert'] = {'name': _naam(x.subject), 'issuer': _naam(x.issuer), 'from': x.not_valid_before_utc.date().isoformat(), 'to': tot.date().isoformat(), 'expired': tot < nu, 'days': (tot - nu).days,
                   'thumb': x.fingerprint(hashes.SHA1()).hex().upper()}   # noqa: S303 - de vingerafdruk die Windows toont
    for y in p.additional_certs:
        z = y.certificate
        if z.subject == z.issuer:
            uit['roots'].append({'name': _naam(z.subject), 'thumb': z.fingerprint(hashes.SHA1()).hex().upper()})   # noqa: S303
        else:
            uit['other'] += 1
    try:   # Windows ouder dan 2019 kent het nieuwe slot (AES) niet en zegt dan 'verkeerd wachtwoord'; zelfde inhoud met het oude slot als tweede poging
        slot = serialization.PrivateFormat.PKCS12.encryption_builder().kdf_rounds(2000).key_cert_algorithm(pkcs12.PBES.PBESv1SHA1And3KeyTripleDESCBC).hmac_hash(hashes.SHA1())
        ww = base64.b32encode(os.urandom(20)).decode()
        uit['anders'] = {'w': ww, 'd': base64.b64encode(pkcs12.serialize_key_and_certificates(p.cert.friendly_name, p.key, x, [y.certificate for y in p.additional_certs] or None, slot.build(ww.encode()))).decode()}
    except (ValueError, TypeError, UnsupportedAlgorithm):
        pass
    return uit


@api('con.pfx.lees')
def con_pfx_lees(c: Ctx, b: dict) -> dict:
    """{id, data (base64), password}: laat zien wat erin zit. Alleen in de app, er gaat niets naar de computer."""
    V._v(c, b)
    x = pfx(b)
    return {'cert': x['cert'], 'roots': x['roots'], 'other': x['other']}


@api('con.pfx')
def con_pfx(c: Ctx, b: dict) -> dict:
    """{id, sid, wie, data, password, exportable, root}: bij de gebruiker zetten (Persoonlijk). root = meegeleverde uitgever op de computer vertrouwen."""
    sid, x = _sid(b), pfx(b)
    s, v = V._v(c, b)
    l = [{'d': base64.b64encode(x['data']).decode(), 'w': x['w']}] + ([x['anders']] if x['anders'] else [])
    r = V._doe(v, {'a': 'pfx', 'sid': sid, 'l': l, 'exp': bool(b.get('exportable')), 'wortel': bool(b.get('root')), 'wortels': [y['thumb'] for y in x['roots']]}, 150)
    naam = (x['cert'] or {}).get('name') or 'certificaat'
    wie = str(b.get('wie') or 'de gebruiker')[:120]
    wortel = r.get('wortel') or []
    V._verslag(v, f"certificaat {naam}" + (f" (geldig tot {x['cert']['to']})" if x['cert'] else '') + f" gezet bij {wie}" + (', sleutel mag worden geexporteerd' if b.get('exportable') else '')
               + (f"; uitgever vertrouwd op deze computer: {', '.join(y['n'] for y in wortel if y['er'])}" if b.get('root') and any(y['er'] for y in wortel) else ''))
    c.L(f"Certificaat gezet bij {wie} op {s.get('device') or 'de computer'}.")
    return {'n': len(r.get('l') or []), 'name': naam, 'untrusted': [y['n'] for y in wortel if not y['er']]}


@api('con.certs')
def con_certs(c: Ctx, b: dict) -> dict:
    """{id, sid}: de persoonlijke certificaten van deze gebruiker (alleen lezen)."""
    s, v = V._v(c, b)
    vandaag = dt.date.today().isoformat()
    l = [{'thumb': x['t'], 'name': x['n'], 'issuer': x['u'], 'from': x['van'], 'to': x['tot'], 'label': x.get('v') or '', 'expired': x['tot'] < vandaag} for x in V._doe(v, {'a': 'certs', 'sid': _sid(b)}, 60).get('l') or []]
    return {'l': sorted(l, key=lambda x: (x['expired'], x['name'].lower()))}
