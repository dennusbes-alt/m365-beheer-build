"""Opmaak van de automatische documenten uit de app voor IT Glue (v2.116.3).

Elk document: kopblok (wat, bron, bijgewerkt), samenvatting in tegels, per onderdeel een kop met een tabel, en een toelichting.
Alleen eenvoudige HTML (tabellen met border-attributen + inline stijl): IT Glue laat stijlen soms weg, de tabellen blijven dan staan.
"""
from __future__ import annotations

import html
import re
from datetime import datetime

from .skus import sku_info

_RAND = '#d7e3ec'
_KOP = '#eef5fa'
_GROEN, _ORANJE, _ROOD, _GRIJS = '#1e8449', '#b9770e', '#c0392b', '#6b7a88'


def e(x) -> str:
    return html.escape(str(x if x is not None else ''))


def kopblok(titel: str, bron: str, uitleg: str) -> str:
    nu = datetime.now().strftime('%d-%m-%Y %H:%M')
    return (f'<table style="border-collapse:collapse;width:100%;margin-bottom:10px" border="0" cellpadding="10"><tbody><tr>'
            f'<td style="background:#003f6b;color:#ffffff;padding:12px 16px">'
            f'<strong style="font-size:16px">{e(titel)}</strong><br>'
            f'<span style="font-size:12px">Automatisch bijgewerkt op {nu} uit {e(bron)} (Justdata beheer)</span></td></tr></tbody></table>'
            f'<p style="font-size:12px;color:{_GRIJS}"><em>{e(uitleg)} Dit document wordt bij elk bijwerken overschreven; '
            f'eigen aanvullingen horen in een apart document in dezelfde map.</em></p>')


def tegels(items: list[tuple[str, object, str]]) -> str:
    """Samenvatting: [(label, waarde, kleur of '')] naast elkaar."""
    cellen = ''.join(
        f'<td style="border:1px solid {_RAND};padding:8px 12px;text-align:center;vertical-align:top">'
        f'<strong style="font-size:20px;color:{k or "#003f6b"}">{e(w)}</strong><br><span style="font-size:11px;color:{_GRIJS}">{e(l)}</span></td>'
        for l, w, k in items)
    return f'<table style="border-collapse:collapse;width:100%;margin:6px 0 12px" border="1" cellpadding="8"><tbody><tr>{cellen}</tr></tbody></table>'


def kop(t: str) -> str:
    return f'<h2 style="color:#003f6b;border-bottom:2px solid #e6f2f8;padding-bottom:3px">{e(t)}</h2>'


def tabel(kolommen: list[str], rijen: list[list], leeg: str = 'Niets gevonden.') -> str:
    if not rijen:
        return f'<p style="color:{_GRIJS}"><em>{e(leeg)}</em></p>'
    th = ''.join(f'<th style="text-align:left;padding:6px 10px;background:{_KOP};border:1px solid {_RAND}">{e(k)}</th>' for k in kolommen)
    tr = ''.join('<tr>' + ''.join(f'<td style="padding:6px 10px;border:1px solid {_RAND};vertical-align:top">{c if isinstance(c, Html) else e(c)}</td>'
                                  for c in r) + '</tr>' for r in rijen)
    return f'<table style="border-collapse:collapse;width:100%" border="1" cellpadding="6"><thead><tr>{th}</tr></thead><tbody>{tr}</tbody></table>'


def gegevens(rijen: list[tuple[str, object]]) -> str:
    """Twee kolommen: label | waarde (lege waarden vallen weg)."""
    rijen = [(k, v) for k, v in rijen if v not in (None, '')]
    th = f'style="text-align:left;width:34%;padding:6px 10px;background:{_KOP};border:1px solid {_RAND};vertical-align:top"'
    td = f'style="padding:6px 10px;border:1px solid {_RAND};vertical-align:top"'
    return ('<table style="border-collapse:collapse;width:100%" border="1" cellpadding="6"><tbody>'
            + ''.join(f'<tr><th {th}>{e(k)}</th><td {td}>{v if isinstance(v, Html) else e(v)}</td></tr>' for k, v in rijen) + '</tbody></table>')


def noot(t: str) -> str:
    return f'<p style="font-size:12px;color:{_GRIJS}">{e(t)}</p>'


class Html(str):
    """Al opgemaakte HTML (niet opnieuw escapen)."""


def status(tekst: str, k: str) -> Html:
    kleur = {'g': _GROEN, 'o': _ORANJE, 'r': _ROOD}.get(k, _GRIJS)
    return Html(f'<strong style="color:{kleur}">{e(tekst)}</strong>')


# ---------------------------------------------------------------- Microsoft 365-omgeving
_STAAT = {'enabled': ('aan', 'g'), 'disabled': ('uit', ''), 'enabledForReportingButNotEnforced': ('alleen rapporteren', 'o')}


def m365(f: dict, klant: str) -> str:
    lic = []
    for x in sorted(f.get('licenses') or [], key=lambda x: str(x.get('sku'))):
        info = sku_info(str(x.get('sku') or ''), int(x.get('total') or 0))
        if info['kind'] == 'gratis':
            continue
        vrij = (x.get('total') or 0) - (x.get('used') or 0)
        lic.append([info['name'], x.get('used'), x.get('total'), status(str(vrij), 'o' if vrij > 0 else 'g'), info['desc']])
    betaald = sum(int(r[2] or 0) for r in lic)
    ca = f.get('ca')
    ca_aan = sum(1 for p in ca or [] if p.get('state') == 'enabled')
    ga = f.get('globalAdmins')
    mfa = ('Security Defaults (MFA voor iedereen)' if f.get('securityDefaults') else
           f'Voorwaardelijke toegang ({ca_aan} actieve regel(s))' if ca_aan else 'Niet afgedwongen' if ca is not None or f.get('securityDefaults') is False else 'Onbekend')
    h = kopblok(f"Microsoft 365-omgeving - {klant}", 'Microsoft 365 (Graph, via GDAP)',
                'Overzicht van de Microsoft 365-tenant: domeinen, licenties en beveiliging.')
    h += tegels([('actieve gebruikers', f.get('users') if f.get('users') is not None else '?', ''), ('betaalde licenties', betaald, ''),
                 ('domeinen', len(f.get('domains') or []), ''), ('apparaten in Intune', f.get('intune') if f.get('intune') is not None else '?', ''),
                 ('Global Administrators', ga if ga is not None else '?', _ROOD if (ga or 0) > 4 else _ORANJE if ga == 1 else '')])
    h += kop('Tenant')
    h += gegevens([('Naam', f.get('tenant')), ('Tenant-ID', f.get('tenantId')), ('Aangemaakt', f.get('created')),
                   ('Standaarddomein', next((d['name'] for d in f.get('domains') or [] if d.get('default')), '')),
                   ('Beheerd door', 'Justdata via GDAP (Granular Delegated Admin Privileges)')])
    h += kop('Domeinen')
    h += tabel(['Domein', 'Standaard', 'Geverifieerd', 'Type'],
               [[d['name'], 'ja' if d.get('default') else '', status('ja', 'g') if d.get('verified') else status('nee', 'r'),
                 'federatief' if str(d.get('auth') or '').lower() == 'federated' else 'beheerd'] for d in sorted(f.get('domains') or [], key=lambda d: (not d.get('default'), d['name']))])
    h += kop('Licenties')
    h += tabel(['Licentie', 'In gebruik', 'Totaal', 'Vrij', 'Wat zit erin'], lic, 'Geen betaalde licenties gevonden.')
    h += kop('Beveiliging')
    h += gegevens([('MFA (tweestapsverificatie)', status(mfa, 'r' if mfa == 'Niet afgedwongen' else 'g' if mfa != 'Onbekend' else '')),
                   ('Security Defaults', None if f.get('securityDefaults') is None else ('aan' if f['securityDefaults'] else 'uit')),
                   ('Global Administrators', None if ga is None else status(f'{ga}' + (' (advies: 2 tot 4)' if ga > 4 or ga < 2 else ''), 'o' if ga > 4 or ga < 2 else 'g')),
                   ('Voorwaardelijke toegang', None if ca is None else f'{len(ca)} regel(s), waarvan {ca_aan} actief')])
    if ca:
        h += '<h3>Regels voor voorwaardelijke toegang</h3>'
        h += tabel(['Regel', 'Status'], [[p.get('name'), status(*_STAAT.get(p.get('state'), (p.get('state') or '', '')))] for p in sorted(ca, key=lambda p: str(p.get('name')))])
    h += noot('Wijzigingen in de tenant (gebruikers, licenties, beveiliging) via de servicedesk van Justdata.')
    return h


# ---------------------------------------------------------------- Werkplekken en servers
def _server(d: dict) -> bool:
    return bool(re.search(r'server', f"{d.get('type')} {d.get('os')}", re.I))


def werkplekken(devs: list[dict], klant: str) -> str:
    srv = sorted([d for d in devs if _server(d)], key=lambda d: d['name'].lower())
    wp = sorted([d for d in devs if not _server(d)], key=lambda d: d['name'].lower())
    online = sum(1 for d in devs if d.get('online'))
    av_fout = [d for d in devs if d.get('avStatus') and not re.search(r'running|ok|protected|actief|aan', str(d.get('avStatus')), re.I)]
    patch_fout = [d for d in devs if d.get('patch') and not re.search(r'fully|approvedpending|nopolicy|nodata|ok', str(d.get('patch')).replace(' ', ''), re.I)]
    oud = [d for d in devs if re.search(r'windows (7|8)|windows 10 (?!.*(22h2|enterprise ltsc))|server 20(08|12)', str(d.get('os') or ''), re.I)]
    h = kopblok(f'Werkplekken en servers - {klant}', 'Datto RMM',
                'Alle apparaten met de Datto RMM-agent: servers en werkplekken met besturingssysteem, gebruiker, netwerk en status.')
    h += tegels([('servers', len(srv), ''), ('werkplekken en overige', len(wp), ''), ('nu online', online, _GROEN),
                 ('antivirus aandacht', len(av_fout), _ROOD if av_fout else _GROEN), ('updates achter', len(patch_fout), _ORANJE if patch_fout else _GROEN)])
    rij = lambda d, met_gebruiker: ([d['name']] + ([d.get('user') or ''] if met_gebruiker else []) + [  # noqa: E731
        d.get('os') or '', d.get('ip') or '', status('online', 'g') if d.get('online') else status(d.get('lastSeen') or 'offline', ''),
        d.get('avStatus') or d.get('av') or '', d.get('patch') or '', d.get('description') or ''])
    h += kop('Servers')
    h += tabel(['Naam', 'Besturingssysteem', 'IP-adres', 'Online / laatst gezien', 'Antivirus', 'Updates', 'Omschrijving'], [rij(d, False) for d in srv], 'Geen servers.')
    h += kop('Werkplekken')
    h += tabel(['Naam', 'Laatste gebruiker', 'Besturingssysteem', 'IP-adres', 'Online / laatst gezien', 'Antivirus', 'Updates', 'Omschrijving'],
               [rij(d, True) for d in wp], 'Geen werkplekken.')
    if oud:
        h += kop('Let op')
        h += tabel(['Apparaat', 'Besturingssysteem'], [[d['name'], status(d.get('os') or '', 'o')] for d in oud])
        h += noot('Deze apparaten draaien een besturingssysteem dat (bijna) geen beveiligingsupdates meer krijgt.')
    return h


# ---------------------------------------------------------------- Back-up en herstel
_BK = {'ok': ('in orde', 'g'), 'warn': ('aandacht', 'o'), 'err': ('mislukt', 'r'), 'unknown': ('onbekend', ''), 'paused': ('gepauzeerd', 'o')}


def backup(items: list[dict], klant: str) -> str:
    per: dict = {}
    for it in items:
        per.setdefault(it.get('source') or 'Back-up', []).append(it)
    ok = sum(1 for x in items if x.get('status') == 'ok')
    slecht = sum(1 for x in items if x.get('status') in ('warn', 'err'))
    h = kopblok(f'Back-up en herstel - {klant}', 'Datto (BCDR, Endpoint, SaaS Protection) en Unitrends',
                'Wat er van deze klant wordt geback-upt, met de laatste status. De status wordt elke werkdag door de servicedesk gecontroleerd.')
    h += tegels([('onderdelen met back-up', len(items), ''), ('in orde', ok, _GROEN), ('aandacht of mislukt', slecht, _ROOD if slecht else _GROEN),
                 ('soorten back-up', len(per), '')])
    for bron, lijst in sorted(per.items()):
        h += kop(bron)
        h += tabel(['Onderdeel', 'Status', 'Laatste back-up', 'Toelichting'],
                   [[x.get('name') or 'onbekend', status(*_BK.get(x.get('status'), (x.get('status') or '', ''))),
                     str(x.get('last') or '')[:16].replace('T', ' '), x.get('message') or ''] for x in sorted(lijst, key=lambda x: str(x.get('name') or '').lower())])
    h += kop('Herstel')
    h += gegevens([('Herstel aanvragen', 'Via de servicedesk van Justdata (ticket), met wat er hersteld moet worden en van welk moment.'),
                   ('Controle', 'Elke werkdag controleert de servicedesk de back-ups; afwijkingen worden als ticket opgepakt.'),
                   ('Testherstel', 'Periodiek volgens de afspraken met de klant.')])
    return h


# ---------------------------------------------------------------- Contactpersonen
def contacten(lijst: list[dict], klant: str) -> str:
    h = kopblok(f'Contactpersonen en escalatie - {klant}', 'Autotask',
                'Actieve contactpersonen van de klant zoals ze in Autotask staan. Wijzigingen doe je in Autotask; dit document volgt vanzelf.')
    h += tegels([('actieve contactpersonen', len(lijst), ''), ('met e-mailadres', sum(1 for x in lijst if x.get('email')), ''),
                 ('met telefoonnummer', sum(1 for x in lijst if x.get('phone')), '')])
    h += kop('Contactpersonen')
    h += tabel(['Naam', 'Functie', 'E-mail', 'Telefoon'], [[x['name'], x.get('title') or '', x.get('email') or '', x.get('phone') or ''] for x in lijst])
    h += kop('Escalatie')
    h += gegevens([('Eerste aanspreekpunt', 'Servicedesk Justdata (ticket of telefoon)'),
                   ('Spoed (storing voor de hele organisatie)', 'Telefonisch melden bij de servicedesk, daarna volgt een ticket'),
                   ('Beslissingsbevoegd bij de klant', 'Vul aan in een eigen document in deze map (bijv. directie of IT-contactpersoon)')])
    return h
