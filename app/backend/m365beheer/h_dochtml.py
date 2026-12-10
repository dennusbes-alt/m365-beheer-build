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
    gebruikers = f.get('userList')
    gasten = f.get('guests')
    groepen = f.get('groups')
    sc = f.get('secureScore') or {}
    h = kopblok(f"Microsoft 365-omgeving - {klant}", 'Microsoft 365 (Graph en Exchange Online, via GDAP)',
                'Volledige beschrijving van de Microsoft 365-tenant: tenantgegevens, domeinen, licenties, gebruikers, gasten, gedeelde postvakken, '
                'groepen en Teams, SharePoint, beveiliging, apparaatbeheer (Intune) en Exchange Online.')
    h += inhoud(['Tenant', 'Domeinen', 'Licenties', 'Gebruikers', 'Gastgebruikers', 'Gedeelde postvakken', 'Groepen en Teams', 'SharePoint-sites',
                 'Beveiliging', 'Apparaatbeheer (Intune)', 'Exchange Online', 'Beheer en wijzigingen'])
    h += tegels([('actieve gebruikers', f.get('users') if f.get('users') is not None else '?', ''), ('betaalde licenties', betaald, ''),
                 ('gasten', len(gasten) if gasten is not None else '?', ''), ('Teams en groepen', len(groepen) if groepen is not None else '?', ''),
                 ('apparaten in Intune', f.get('intune') if f.get('intune') is not None else '?', ''),
                 ('Global Administrators', ga if ga is not None else '?', _ROOD if (ga or 0) > 4 else _ORANJE if ga == 1 else ''),
                 ('Secure Score', f"{round(sc['current'])} / {round(sc['max'])}" if sc.get('current') is not None and sc.get('max') else '?', '')])
    h += kop('Tenant')
    gd = f.get('gdap') or {}
    h += gegevens([('Naam', f.get('tenant')), ('Tenant-ID', f.get('tenantId')), ('Aangemaakt', f.get('created')),
                   ('Land / plaats', ' / '.join(x for x in (f.get('country'), f.get('city')) if x)), ('Taal', f.get('language')),
                   ('Standaarddomein', next((d['name'] for d in f.get('domains') or [] if d.get('default')), '')),
                   ('Technische meldingen naar', ', '.join(f.get('techMails') or [])),
                   ('Synchronisatie met lokale AD', None if f.get('sync') is None else (f"aan (Entra Connect), laatste synchronisatie {f.get('lastSync') or 'onbekend'}"
                                                                                        if f.get('sync') else 'uit (alleen cloudaccounts)')),
                   ('Beheerd door', 'Justdata via GDAP (Granular Delegated Admin Privileges)'),
                   ('GDAP-rollen van Justdata', ', '.join(gd.get('roles') or []) if isinstance(gd.get('roles'), list) else ''),
                   ('GDAP-relatie loopt tot', gd.get('end'))])
    h += kop('Domeinen')
    h += tabel(['Domein', 'Standaard', 'Geverifieerd', 'Type', 'Gebruikt voor'],
               [[d['name'], 'ja' if d.get('default') else '', status('ja', 'g') if d.get('verified') else status('nee', 'r'),
                 'federatief' if str(d.get('auth') or '').lower() == 'federated' else 'beheerd', ', '.join(_DIENST.get(s, s) for s in d.get('services') or [])]
                for d in sorted(f.get('domains') or [], key=lambda d: (not d.get('default'), d['name']))])
    h += kop('Licenties')
    h += tabel(['Licentie', 'In gebruik', 'Totaal', 'Vrij', 'Wat zit erin'], lic, 'Geen betaalde licenties gevonden.')
    h += kop('Gebruikers')
    if gebruikers is None:
        h += noot('Gebruikers konden niet worden opgehaald.')
    else:
        aan = [u for u in gebruikers if u['enabled']]
        uit = [u for u in gebruikers if not u['enabled']]
        h += noot(f"{len(aan)} actieve en {len(uit)} uitgeschakelde accounts. Laatste aanmelding alleen met Entra ID P1 (anders leeg)."
                  + (' Accounts gesynchroniseerd uit de lokale AD zijn gemarkeerd.' if any(u['synced'] for u in gebruikers) else ''))
        h += tabel(['Naam', 'Gebruikersnaam', 'Functie / afdeling', 'Licenties', 'Laatst aangemeld', 'Aangemaakt'],
                   [[u['name'] + (' (AD)' if u['synced'] else ''), u['upn'], ' / '.join(x for x in (u['title'], u['department']) if x),
                     ', '.join(u['licenses']) or status('geen licentie', ''), u['lastSignIn'], u['created']] for u in sorted(aan, key=lambda u: u['name'].lower())],
                   'Geen actieve gebruikers.')
        if uit:
            h += '<h3>Uitgeschakelde accounts</h3>'
            h += tabel(['Naam', 'Gebruikersnaam', 'Licenties', 'Laatst aangemeld'],
                       [[u['name'], u['upn'], ', '.join(u['licenses']) or '', u['lastSignIn']] for u in sorted(uit, key=lambda u: u['name'].lower())])
            if any(u['licenses'] for u in uit):
                h += noot('Let op: uitgeschakelde accounts met een licentie kosten geld; zet ze om naar een gedeeld postvak of haal de licentie weg.')
    h += kop('Gastgebruikers')
    if gasten is None:
        h += noot('Gastgebruikers konden niet worden opgehaald.')
    else:
        h += tabel(['Naam', 'E-mailadres', 'Uitgenodigd', 'Laatst aangemeld'],
                   [[x['name'], x['mail'], x['created'], x['lastSignIn'] or ''] for x in sorted(gasten, key=lambda x: x['name'].lower())], 'Geen gastgebruikers.')
    h += kop('Gedeelde postvakken')
    sh = f.get('shared')
    h += noot('Gedeelde postvakken konden niet worden opgehaald (Exchange Online).') if sh is None else tabel(
        ['Naam', 'E-mailadres'], [[x.get('name') or '', x.get('mail') or ''] for x in sh], 'Geen gedeelde postvakken.')
    h += kop('Groepen en Teams')
    if groepen is None:
        h += noot('Groepen konden niet worden opgehaald.')
    else:
        per: dict = {}
        for x in groepen:
            per.setdefault(x['kind'], []).append(x)
        h += tegels([(k, len(v), '') for k, v in sorted(per.items())] or [('groepen', 0, '')])
        for soort in ('Team', 'Microsoft 365-groep', 'Distributielijst', 'E-mailbeveiligingsgroep', 'Beveiligingsgroep', 'Dynamische groep'):
            if per.get(soort):
                h += f'<h3>{e(soort)}</h3>'
                h += tabel(['Naam', 'E-mailadres', 'Zichtbaarheid', 'Omschrijving'],
                           [[x['name'], x['mail'], {'Private': 'privé', 'Public': 'openbaar'}.get(x['visibility'], x['visibility']), x['description']]
                            for x in sorted(per[soort], key=lambda x: x['name'].lower())])
    h += kop('SharePoint-sites')
    sites = f.get('sites')
    h += noot('SharePoint-sites konden niet worden opgehaald (rol SharePoint Administrator nodig).') if sites is None else tabel(
        ['Site', 'Adres', 'Opslag', 'Extern delen', 'Laatst gewijzigd'],
        [[s['title'], s['url'], f"{round((s['storageMb'] or 0) / 1024, 1)} GB" if s.get('storageMb') else '', _DELEN.get(s.get('sharing'), s.get('sharing') or ''),
          s['modified']] for s in sorted(sites, key=lambda s: s['title'].lower())], 'Geen sites.')
    h += kop('Beveiliging')
    h += gegevens([('MFA (tweestapsverificatie)', status(mfa, 'r' if mfa == 'Niet afgedwongen' else 'g' if mfa != 'Onbekend' else '')),
                   ('Security Defaults', None if f.get('securityDefaults') is None else ('aan' if f['securityDefaults'] else 'uit')),
                   ('Global Administrators', None if ga is None else status(f'{ga}' + (' (advies: 2 tot 4)' if ga > 4 or ga < 2 else ''), 'o' if ga > 4 or ga < 2 else 'g')),
                   ('Voorwaardelijke toegang', None if ca is None else f'{len(ca)} regel(s), waarvan {ca_aan} actief'),
                   ('Microsoft Secure Score', f"{round(sc['current'])} van {round(sc['max'])} ({round(100 * sc['current'] / sc['max'])}%)" if sc.get('current') is not None and sc.get('max') else None),
                   ('Doorsturen naar buiten', {'Off': 'geblokkeerd', 'On': 'toegestaan', 'Automatic': 'automatisch (standaard: geblokkeerd)'}.get(
                       ((f.get('exchange') or {}).get('forwarding')) or '', (f.get('exchange') or {}).get('forwarding') or None))])
    if ca:
        h += '<h3>Regels voor voorwaardelijke toegang</h3>'
        h += tabel(['Regel', 'Status', 'Voor wie', 'Welke apps', 'Wat er moet', 'Voorwaarden'],
                   [[p.get('name'), status(*_STAAT.get(p.get('state'), (p.get('state') or '', ''))), p.get('who') or '', p.get('apps') or '',
                     p.get('action') or '', p.get('conditions') or ''] for p in sorted(ca, key=lambda p: str(p.get('name')))])
    if f.get('authMethods'):
        h += '<h3>Toegestane aanmeldmethoden</h3>'
        h += tabel(['Methode', 'Status'], [[_METHODE.get(m['name'], m['name']), status('aan', 'g') if m['state'] == 'enabled' else 'uit']
                                           for m in sorted(f['authMethods'], key=lambda m: (m['state'] != 'enabled', str(m['name'])))])
    h += kop('Apparaatbeheer (Intune)')
    dl = f.get('deviceList')
    if dl is None:
        h += noot('Intune-gegevens konden niet worden opgehaald (geen Intune-licentie of geen rechten).')
    else:
        nv = sum(1 for d in dl if d['compliance'] == 'compliant')
        ver = sum(1 for d in dl if d.get('encrypted'))
        h += tegels([('apparaten', len(dl), ''), ('voldoen aan beleid', nv, _GROEN if nv == len(dl) else _ORANJE), ('versleuteld', ver, ''),
                     ('configuratieprofielen', len(f.get('profiles') or []), ''), ('nalevingsbeleid', len(f.get('compliancePolicies') or []), ''),
                     ('toegewezen apps', len(f.get('apps') or []), '')])
        h += tabel(['Apparaat', 'Gebruiker', 'Besturingssysteem', 'Merk en model', 'Serienummer', 'Voldoet', 'Versleuteld', 'Laatste sync'],
                   [[d['name'], d['user'], d['os'], d['model'], d['serial'], status(*_NALEVING.get(d['compliance'], (d['compliance'], ''))),
                     'ja' if d.get('encrypted') else 'nee' if d.get('encrypted') is False else '', d['sync']] for d in sorted(dl, key=lambda d: d['name'].lower())],
                   'Geen apparaten in Intune.')
        for titel, sleutel in (('Configuratieprofielen', 'profiles'), ('Nalevingsbeleid', 'compliancePolicies'), ('Toegewezen apps', 'apps')):
            if f.get(sleutel):
                h += f'<h3>{titel}</h3>' + lijst(sorted(x for x in f[sleutel] if x))
    h += kop('Exchange Online')
    ex = f.get('exchange')
    if not ex:
        h += noot('Exchange Online-gegevens konden niet worden opgehaald.')
    else:
        h += '<h3>DKIM (ondertekening van uitgaande mail)</h3>'
        h += tabel(['Domein', 'DKIM'], [[d['domain'], status('aan', 'g') if d.get('enabled') else status('uit', 'o')] for d in ex.get('dkim') or []], 'Geen DKIM-configuratie.')
        h += '<h3>Transportregels</h3>'
        h += tabel(['Regel', 'Status', 'Prioriteit'], [[r['name'], 'aan' if r.get('state') == 'Enabled' else 'uit', r.get('priority')] for r in ex.get('rules') or []],
                   'Geen transportregels.')
        h += '<h3>Connectors</h3>'
        h += tabel(['Connector', 'Richting', 'Aan', 'Details'], [[x['name'], 'inkomend', 'ja' if x.get('enabled') else 'nee', x.get('type') or ''] for x in ex.get('inbound') or []]
                   + [[x['name'], 'uitgaand', 'ja' if x.get('enabled') else 'nee', x.get('hosts') or ''] for x in ex.get('outbound') or []], 'Geen connectors (mail loopt direct via Microsoft).')
    h += kop('Beheer en wijzigingen')
    h += gegevens([('Nieuwe medewerker / uit dienst', 'Via de servicedesk van Justdata; de afvinklijst staat in map 7. Afspraken en procedures.'),
                   ('Licenties bestellen of opzeggen', 'Via de servicedesk; licenties lopen via het contract (Pax8).'),
                   ('Beheeraccounts', 'Zie map 6. Beheeraccounts en toegang.'),
                   ('Bijwerken', 'Dit document wordt automatisch bijgewerkt vanuit Justdata beheer.')])
    return h


_DIENST = {'Email': 'e-mail', 'OfficeCommunicationsOnline': 'Teams', 'Intune': 'Intune', 'SharePoint': 'SharePoint', 'OrgIdAuthentication': 'aanmelden',
           'Yammer': 'Viva Engage', 'EmailInternalRelayOnly': 'interne relay', 'MoeraDomain': 'onmicrosoft'}
_DELEN = {0: 'uit', 1: 'alleen bestaande gasten', 2: 'iedereen met de link', 3: 'nieuwe en bestaande gasten'}
_METHODE = {'Fido2': 'Beveiligingssleutel (FIDO2)', 'MicrosoftAuthenticator': 'Microsoft Authenticator', 'Sms': 'Sms', 'Voice': 'Telefoongesprek',
            'TemporaryAccessPass': 'Tijdelijke toegangspas', 'SoftwareOath': 'Andere authenticator-app (OATH)', 'HardwareOath': 'Hardwaretoken (OATH)',
            'Email': 'E-mail (alleen wachtwoord herstellen)', 'X509Certificate': 'Certificaat', 'QRCodePin': 'QR-code'}
_NALEVING = {'compliant': ('ja', 'g'), 'noncompliant': ('nee', 'r'), 'inGracePeriod': ('respijt', 'o'), 'unknown': ('onbekend', ''), 'notApplicable': ('n.v.t.', '')}


def inhoud(onderdelen: list[str]) -> str:
    """Korte inhoudsopgave bovenaan (IT Glue heeft geen ankers die altijd werken: alleen de namen)."""
    return (f'<p style="font-size:12px;color:{_GRIJS}"><strong>In dit document:</strong> ' + ' · '.join(e(x) for x in onderdelen) + '</p>')


def lijst(items: list[str]) -> str:
    return '<ul>' + ''.join(f'<li>{e(x)}</li>' for x in items) + '</ul>' if items else f'<p style="color:{_GRIJS}"><em>Geen.</em></p>'


# ---------------------------------------------------------------- Werkplekken en servers
def _server(d: dict) -> bool:
    return bool(re.search(r'server', f"{d.get('type')} {d.get('os')}", re.I))


def _oud_os(d: dict) -> bool:
    return bool(re.search(r'windows (7|8)\b|windows 10(?!.*ltsc)|server 20(08|12)', str(d.get('os') or ''), re.I))


def werkplekken(devs: list[dict], klant: str, intune: list[dict] | None = None) -> str:
    srv = sorted([d for d in devs if _server(d)], key=lambda d: d['name'].lower())
    wp = sorted([d for d in devs if not _server(d)], key=lambda d: d['name'].lower())
    online = sum(1 for d in devs if d.get('online'))
    av_fout = [d for d in devs if d.get('avStatus') and not re.search(r'running|ok|protected|actief|aan', str(d.get('avStatus')), re.I)]
    patch_fout = [d for d in devs if d.get('patch') and not re.search(r'fully|approvedpending|nopolicy|nodata|ok', str(d.get('patch')).replace(' ', ''), re.I)]
    herstart = [d for d in devs if d.get('reboot')]
    oud = [d for d in devs if _oud_os(d)]
    h = kopblok(f'Werkplekken en servers - {klant}', 'Datto RMM' + (' en Microsoft Intune' if intune else ''),
                'Alle apparaten met de Datto RMM-agent: servers en werkplekken met besturingssysteem, gebruiker, netwerk, beveiliging en updates.')
    h += inhoud(['Samenvatting', 'Besturingssystemen', 'Servers', 'Werkplekken', 'Aandachtspunten', 'Beheer'])
    h += tegels([('servers', len(srv), ''), ('werkplekken en overige', len(wp), ''), ('nu online', online, _GROEN),
                 ('antivirus aandacht', len(av_fout), _ROOD if av_fout else _GROEN), ('updates achter', len(patch_fout), _ORANJE if patch_fout else _GROEN),
                 ('herstart nodig', len(herstart), _ORANJE if herstart else _GROEN), ('verouderd besturingssysteem', len(oud), _ROOD if oud else _GROEN)])
    h += kop('Besturingssystemen')
    tel: dict = {}
    for d in devs:
        tel[d.get('os') or 'onbekend'] = tel.get(d.get('os') or 'onbekend', 0) + 1
    h += tabel(['Besturingssysteem', 'Aantal', 'Ondersteund'], [[k, v, status('verouderd', 'r') if _oud_os({'os': k}) else status('ja', 'g')]
                                                           for k, v in sorted(tel.items(), key=lambda x: -x[1])])

    def rij(d, met_gebruiker):
        return ([d['name']] + ([d.get('user') or ''] if met_gebruiker else []) + [
            d.get('os') or '', d.get('ip') or '', d.get('domain') or '', status('online', 'g') if d.get('online') else status(d.get('lastSeen') or 'offline', ''),
            d.get('av') or d.get('avStatus') or '', d.get('patch') or '', d.get('description') or ''])
    h += kop('Servers')
    h += tabel(['Naam', 'Besturingssysteem', 'IP-adres', 'Domein', 'Online / laatst gezien', 'Antivirus', 'Updates', 'Omschrijving'], [rij(d, False) for d in srv], 'Geen servers.')
    if srv:
        h += noot('Rollen van servers (domeincontroller, bestanden, applicaties) en afhankelijkheden vul je aan in een eigen document in deze map.')
    h += kop('Werkplekken')
    h += tabel(['Naam', 'Laatste gebruiker', 'Besturingssysteem', 'IP-adres', 'Domein', 'Online / laatst gezien', 'Antivirus', 'Updates', 'Omschrijving'],
               [rij(d, True) for d in wp], 'Geen werkplekken.')
    if intune:
        namen = {d['name'].lower() for d in devs}
        los = [x for x in intune if str(x.get('name') or '').lower() not in namen]
        if los:
            h += '<h3>In Intune, maar zonder Datto RMM-agent</h3>'
            h += tabel(['Apparaat', 'Gebruiker', 'Besturingssysteem', 'Merk en model', 'Serienummer'],
                       [[x.get('name'), x.get('user'), x.get('os'), x.get('model'), x.get('serial')] for x in los])
            h += noot('Deze apparaten worden niet gemonitord en krijgen geen patches via Datto RMM: installeer de agent of verwijder ze uit Intune.')
    h += kop('Aandachtspunten')
    punten = ([[d['name'], status('antivirus: ' + str(d.get('avStatus')), 'r')] for d in av_fout] + [[d['name'], status('updates: ' + str(d.get('patch')), 'o')] for d in patch_fout]
              + [[d['name'], status('herstart nodig', 'o')] for d in herstart] + [[d['name'], status(f"verouderd: {d.get('os')}", 'r')] for d in oud])
    h += tabel(['Apparaat', 'Wat'], punten, 'Geen aandachtspunten: alle apparaten zijn beschermd en bijgewerkt.')
    h += kop('Beheer')
    h += gegevens([('Monitoring en updates', 'Datto RMM: Windows- en programma-updates volgens het patchbeleid, meldingen naar de servicedesk.'),
                   ('Beveiliging', 'Antivirus/EDR volgens het afgesproken pakket (Datto EDR / Microsoft Defender).'),
                   ('Nieuw apparaat', 'Via de servicedesk: inschrijven in Intune/Autopilot en de Datto RMM-agent installeren.'),
                   ('Apparaat uit gebruik', 'Via de servicedesk: wissen, uit Intune, Entra ID en Datto RMM halen en de configuratie in IT Glue archiveren.')])
    return h


# ---------------------------------------------------------------- Back-up en herstel
_BK = {'ok': ('in orde', 'g'), 'warn': ('aandacht', 'o'), 'err': ('mislukt', 'r'), 'unknown': ('onbekend', ''), 'paused': ('gepauzeerd', 'o')}
_BRON_UITLEG = {'uniview': 'Back-up van servers en pc\'s rechtstreeks naar de cloud via UniView (Unitrends).',
                'bcdr': 'Lokaal back-uptoestel met kopie in de Datto-cloud: volledige servers (image), herstel van bestanden of de hele server, ook virtueel opstarten bij uitval.',
                'endpoint': 'Back-up van losse pc\'s en servers naar de Datto-cloud (image), herstel van bestanden of het hele apparaat.',
                'saas': 'Back-up van Microsoft 365: postvakken, OneDrive, SharePoint en Teams, meerdere keren per dag.',
                'unitrends': 'Back-up van servers en virtuele machines via Unitrends.'}


def _bron_uitleg(bron: str) -> str:
    return next((v for k, v in _BRON_UITLEG.items() if k in bron.lower()), '')


def backup(items: list[dict], klant: str) -> str:
    per: dict = {}
    for it in items:
        per.setdefault(it.get('source') or 'Back-up', []).append(it)
    ok = sum(1 for x in items if x.get('status') == 'ok')
    slecht = [x for x in items if x.get('status') in ('warn', 'err')]
    h = kopblok(f'Back-up en herstel - {klant}', 'Datto (BCDR, Endpoint, SaaS Protection) en Unitrends',
                'Wat er van deze klant wordt geback-upt, hoe, met de laatste status, en hoe herstel werkt.')
    h += inhoud(['Samenvatting', 'Per soort back-up', 'Aandachtspunten', 'Herstel', 'Controle en testen'])
    h += tegels([('onderdelen met back-up', len(items), ''), ('in orde', ok, _GROEN), ('aandacht of mislukt', len(slecht), _ROOD if slecht else _GROEN),
                 ('soorten back-up', len(per), '')])
    h += kop('Per soort back-up')
    h += tabel(['Soort', 'Wat het doet', 'Onderdelen', 'In orde'], [[bron, _bron_uitleg(bron), len(l), sum(1 for x in l if x.get('status') == 'ok')]
                                                                    for bron, l in sorted(per.items())])
    for bron, l in sorted(per.items()):
        h += f'<h3>{e(bron)}</h3>'
        h += tabel(['Onderdeel', 'Status', 'Laatste back-up', 'Toelichting'],
                   [[x.get('name') or 'onbekend', status(*_BK.get(x.get('status'), (x.get('status') or '', ''))),
                     str(x.get('last') or '')[:16].replace('T', ' '), x.get('message') or ''] for x in sorted(l, key=lambda x: str(x.get('name') or '').lower())])
    h += kop('Aandachtspunten')
    h += tabel(['Onderdeel', 'Soort', 'Status', 'Toelichting'], [[x.get('name') or '', x.get('source') or '', status(*_BK.get(x.get('status'), ('', ''))), x.get('message') or '']
                                                              for x in slecht], 'Geen: alle back-ups zijn in orde.')
    h += kop('Herstel')
    h += gegevens([('Herstel aanvragen', 'Via de servicedesk van Justdata (ticket): wat moet er hersteld worden (bestand, map, postvak, server) en van welk moment.'),
                   ('Bestanden en mail', 'Herstel van losse bestanden, mappen of mail uit Microsoft 365 kan meestal dezelfde dag.'),
                   ('Server of pc', 'Herstel van een heel apparaat vanaf de laatste image; bij een BCDR-toestel kan de server tijdelijk virtueel draaien.'),
                   ('Wie mag herstel aanvragen', 'Contactpersonen van de klant (zie Contactpersonen en escalatie); herstel van andermans gegevens alleen met akkoord van de klant.')])
    h += kop('Controle en testen')
    h += gegevens([('Dagelijkse controle', 'Elke werkdag controleert de servicedesk de back-ups (Justdata beheer > Back-up); afwijkingen worden als ticket opgepakt.'),
                   ('Testherstel', 'Periodiek volgens de afspraken met de klant; de uitkomst komt als notitie in het ticket.')])
    return h


# ---------------------------------------------------------------- Contactpersonen
def _mail(x: dict) -> str:
    return x.get('emailAddress') or x.get('email') or ''


def _tel(x: dict) -> str:
    t = x.get('phone') or ''
    return f"{t} (toestel {x['extension']})" if t and x.get('extension') else t


def contacten(lijst: list[dict], klant: str, bedrijf: dict | None = None) -> str:
    bd = bedrijf or {}
    lijst = [x for x in lijst if x.get('active', True)]
    prim = [x for x in lijst if x.get('primary')]
    h = kopblok(f'Contactpersonen en escalatie - {klant}', 'Autotask',
                'Organisatiegegevens en alle actieve contactpersonen van de klant zoals ze in Autotask staan. Wijzigingen doe je in Autotask; dit document volgt vanzelf.')
    h += inhoud(['Organisatie', 'Primaire contactpersoon', 'Contactpersonen', 'Escalatie'])
    h += tegels([('actieve contactpersonen', len(lijst), ''), ('met e-mailadres', sum(1 for x in lijst if _mail(x)), ''),
                 ('met telefoonnummer', sum(1 for x in lijst if x.get('phone') or x.get('mobilePhone')), ''),
                 ('primair', len(prim), _ORANJE if not prim else '')])
    if bd:
        h += kop('Organisatie')
        h += gegevens([('Naam', bd.get('companyName')), ('Adres', ' '.join(x for x in (bd.get('address1'), bd.get('address2')) if x)),
                       ('Postcode en plaats', ' '.join(x for x in (bd.get('postalCode'), bd.get('city')) if x)), ('Telefoon', bd.get('phone')),
                       ('Website', bd.get('webAddress')), ('KvK / klantnummer', bd.get('companyNumber')), ('Btw-nummer', bd.get('taxID')),
                       ('Aanvullende adresinformatie', bd.get('additionalAddressInformation'))])
    h += kop('Primaire contactpersoon')
    h += tabel(['Naam', 'Functie', 'E-mail', 'Telefoon', 'Mobiel'], [[x['name'], x.get('title') or '', _mail(x), _tel(x), x.get('mobilePhone') or ''] for x in prim],
               'Geen primaire contactpersoon ingesteld in Autotask.')
    h += kop('Contactpersonen')
    h += tabel(['Naam', 'Functie', 'E-mail', 'Telefoon', 'Mobiel', 'Kamer / locatie'],
               [[x['name'] + (' (primair)' if x.get('primary') else ''), x.get('title') or '', _mail(x), _tel(x), x.get('mobilePhone') or '', x.get('roomNumber') or '']
                for x in sorted(lijst, key=lambda x: (not x.get('primary'), x['name'].lower()))])
    h += kop('Escalatie')
    h += gegevens([('Eerste aanspreekpunt', 'Servicedesk Justdata (ticket of telefoon)'),
                   ('Spoed (storing voor de hele organisatie)', 'Telefonisch melden bij de servicedesk, daarna volgt een ticket'),
                   ('Beslissingsbevoegd bij de klant', prim[0]['name'] if prim else 'Vul aan in een eigen document in deze map (bijv. directie of IT-contactpersoon)'),
                   ('Escalatie binnen Justdata', 'Servicedesk (eerste lijn) > tweede lijn > directie')])
    return h


# ---------------------------------------------------------------- Netwerk
def netwerk(klant: str, devs: list[dict], dns: list[dict], configs: list[dict], unifi: list[dict] | None = None, pfsense: list[dict] | None = None) -> str:
    unifi = unifi or []
    pfsense = pfsense or []
    extern: dict = {}
    intern: dict = {}
    for d in devs:
        if d.get('extIp'):
            extern.setdefault(d['extIp'], []).append(d['name'])
        for ip in str(d.get('ip') or '').replace(';', ',').split(','):
            ip = ip.strip()
            m = re.match(r'^(\d+\.\d+\.\d+)\.\d+$', ip)
            if m and not ip.startswith(('169.254', '127.')):
                intern.setdefault(m.group(1) + '.0/24', []).append(d['name'])
    net_cfg = [x for x in configs if re.search(r'firewall|router|switch|access ?point|wifi|wlan|modem|nas\b|printer|ups\b', f"{x.get('type')} {x.get('name')}", re.I)]
    h = kopblok(f'Netwerk - {klant}', ('UniFi, ' if unifi else '') + ('pfSense, ' if pfsense else '') + 'Datto RMM, DNS (live opgevraagd) en IT Glue',
                'Internetverbindingen (openbare IP-adressen), interne netwerken, domeinen en DNS (mail), en netwerkapparatuur.'
                + (' Netwerkapparatuur, VLAN\'s, DHCP en wifi komen rechtstreeks uit UniFi.' if unifi else ''))
    h += inhoud(['Samenvatting'] + (['UniFi-netwerk per locatie'] if unifi else []) + (['Servernetwerk (pfSense)'] if pfsense else []) + ['Internet en openbare IP-adressen', 'Interne netwerken', 'Domeinen en DNS', 'Netwerkapparatuur', 'Nog vast te leggen'])
    zwak = sum(1 for d in dns if not d.get('spf') or not d.get('dmarc'))
    h += tegels([('openbare IP-adressen', len(extern), ''), ('interne netwerken', len(intern), ''), ('domeinen', len(dns), ''),
                 ('domeinen zonder SPF of DMARC', zwak, _ROOD if zwak else _GROEN), ('netwerkapparaten in IT Glue', len(net_cfg), '')]
                + ([('UniFi-locaties', len(unifi), ''), ('UniFi-apparaten', sum(len(u.get('devices') or []) for u in unifi), '')] if unifi else []))
    if unifi:
        h += _unifi(unifi)
    if pfsense:
        h += _pfsense(pfsense)
    h += kop('Internet en openbare IP-adressen')
    h += tabel(['Openbaar IP-adres', 'Apparaten erachter', 'Voorbeelden'],
               [[ip, len(n), ', '.join(sorted(n)[:6]) + (' ...' if len(n) > 6 else '')] for ip, n in sorted(extern.items(), key=lambda x: -len(x[1]))],
               'Geen openbare IP-adressen bekend (geen apparaten met Datto RMM).')
    if len(extern) > 1:
        h += noot('Meerdere openbare IP-adressen: meerdere locaties, thuiswerkers of een tweede internetverbinding. Het adres met de meeste apparaten is meestal het kantoor.')
    h += kop('Interne netwerken')
    h += tabel(['Netwerk (afgeleid)', 'Apparaten', 'Voorbeelden'], [[n, len(x), ', '.join(sorted(x)[:6]) + (' ...' if len(x) > 6 else '')]
                                                                for n, x in sorted(intern.items(), key=lambda x: -len(x[1]))], 'Geen interne IP-adressen bekend.')
    h += noot('Afgeleid uit de IP-adressen van de apparaten (per /24). VLAN\'s, DHCP-bereiken en vaste adressen vul je aan in een eigen document in deze map.')
    h += kop('Domeinen en DNS')
    for d in dns:
        h += f"<h3>{e(d['domain'])}</h3>"
        dm = d.get('dmarc') or ''
        h += gegevens([('Nameservers (waar de DNS wordt beheerd)', ', '.join(d.get('ns') or []) or status('niet gevonden', 'o')),
                       ('Mail (MX)', ', '.join(d.get('mx') or []) or status('geen MX-record', 'o')),
                       ('SPF', status(d['spf'], 'g') if d.get('spf') else status('ontbreekt', 'r')),
                       ('DMARC', status(dm, 'o' if 'p=none' in dm.replace(' ', '').lower() else 'g') if dm else status('ontbreekt', 'r')),
                       ('Autodiscover', d.get('autodiscover') or '')])
    if not dns:
        h += noot('Geen domeinen bekend.')
    h += kop('Netwerkapparatuur')
    h += tabel(['Naam', 'Soort', 'Besturingssysteem / firmware', 'Status in IT Glue'], [[x.get('name') or '', x.get('type') or '', x.get('os') or '', x.get('status') or '']
                                                                                     for x in sorted(net_cfg, key=lambda x: str(x.get('name')).lower())],
               'Geen netwerkapparatuur in IT Glue (firewall, switches, access points).')
    h += kop('Nog vast te leggen')
    if unifi:
        h += noot('Wat de app niet kan uitlezen en in een eigen document in deze map hoort: abonnement bij de internetprovider, firewall-beheer (wie, hoe), '
                  'externe toegang en een netwerktekening. Wifi-wachtwoorden staan alleen in IT Glue Passwords (en in UniFi).')
    else:
        h += noot('Wat de app niet kan uitlezen en in een eigen document in deze map hoort: internetprovider en abonnement, firewall-beheer (wie, hoe), '
                  'VLAN\'s, wifi-netwerken (namen; wachtwoorden staan alleen in IT Glue Passwords), VPN en externe toegang, en een netwerktekening.')
    return h


_UN_BEV = {'WPA2_PERSONAL': 'WPA2', 'WPA3_PERSONAL': 'WPA3', 'WPA2_WPA3_PERSONAL': 'WPA2/WPA3', 'WPA2_ENTERPRISE': 'WPA2 Enterprise',
           'WPA3_ENTERPRISE': 'WPA3 Enterprise', 'WPA2_WPA3_ENTERPRISE': 'WPA2/WPA3 Enterprise', 'OPEN': 'Open (geen wachtwoord)'}
_UN_SOORT = {'gateway': 'Router/gateway', 'switch': 'Switch', 'ap': 'Wifi-punt', 'overig': 'Overig'}


def _unifi(unifi: list[dict]) -> str:
    """Hoofdstuk UniFi per locatie (v2.127.1): internet, apparatuur, netwerken/VLAN's met DHCP, wifi en VPN."""
    h = kop('UniFi-netwerk per locatie')
    for u in unifi:
        s = u.get('site') or {}
        m7 = u.get('isp7d') or {}
        h += f"<h3>{e(s.get('name') or 'Locatie')}</h3>"
        h += gegevens([('Console', f"{s.get('host') or ''}{(' (' + s['hostIp'] + ')') if s.get('hostIp') else ''}{(' - UniFi OS ' + s['hostVersion']) if s.get('hostVersion') else ''}"),
                       ('Gateway', (s.get('gateway') or {}).get('model') or ''), ('Internetprovider', s.get('isp') or m7.get('isp') or ''),
                       ('Internetlijnen', ', '.join(w.get('name') or '' for w in u.get('wans') or []) or ''),
                       ('Beschikbaarheid internet (7 dagen)', f"{str(m7['uptime']).replace('.', ',')}%" if m7.get('uptime') is not None else ''),
                       ('Inbraakdetectie (IPS)', 'aan' if (s.get('gateway') or {}).get('ips') not in (None, '', 'disabled') else 'uit'),
                       ('Firewallregels', u.get('firewall') if u.get('firewall') is not None else ''),
                       ('Status', ', '.join(s.get('reasons') or []) or 'in orde')])
        if not u.get('connector'):
            h += noot('Van deze console zijn alleen de basisgegevens beschikbaar (geen details via de UniFi-cloud).')
        devs = sorted(u.get('devices') or [], key=lambda d: (['gateway', 'switch', 'ap', 'overig'].index(d.get('kind') or 'overig') if (d.get('kind') or 'overig') in _UN_SOORT else 3, str(d.get('name')).lower()))
        h += tabel(['Naam', 'Soort', 'Model', 'IP-adres', 'MAC-adres', 'Firmware', 'Status'],
                   [[d.get('name') or '', _UN_SOORT.get(d.get('kind') or 'overig', ''), d.get('model') or '', d.get('ip') or '', d.get('mac') or '',
                     (d.get('version') or '') + (' (update beschikbaar)' if d.get('updatable') else ''),
                     status('online', 'g') if d.get('state') == 'ONLINE' else status(str(d.get('state') or 'onbekend').lower(), 'r')] for d in devs],
                   'Geen netwerkapparatuur gevonden in UniFi.')
        for d in devs:   # v2.127.2: VLAN per switchpoort (alleen poorten in gebruik of met een afwijkende VLAN)
            pts = [p for p in d.get('ports') or [] if 'native' in p and (p.get('state') == 'UP' or p.get('tagged') not in ('geen', '', None) or (p.get('native') not in (None, 1)))]
            if pts:
                h += f"<p><b>{e(d.get('name') or '')}</b> - VLAN per poort</p>"
                h += tabel(['Poort', 'VLAN (untagged)', 'Tagged', 'Profiel', 'Aangesloten'],
                           [[f"{p.get('idx')}{(' (' + p['label'] + ')') if p.get('label') else ''}", f"VLAN {p.get('native')} {p.get('nativeName') or ''}".strip() if p.get('native') is not None else '',
                             "alle VLAN's (trunk)" if p.get('tagged') == 'alle' else ', '.join(f'VLAN {v}' for v in p['tagged']) if isinstance(p.get('tagged'), list) and p['tagged'] else 'geen',
                             p.get('profile') or '', ', '.join(p.get('clients') or [])] for p in pts])
        nets = u.get('networks') or []
        if nets:
            h += tabel(['Netwerk', 'VLAN', 'Adresbereik', 'Gateway', 'DHCP', 'DNS', 'Bijzonderheden'],
                       [[n.get('name') or '', n.get('vlan') if n.get('vlan') is not None else '', n.get('subnet') or '', n.get('gatewayIp') or '',
                         f"{n.get('dhcpStart')} - {n.get('dhcpStop')}" if n.get('dhcp') == 'SERVER' else ('relay naar ' + ', '.join(n.get('relay') or [])) if n.get('dhcp') == 'RELAY' else ('uit' if n.get('detail') else ''),
                         ', '.join(n.get('dns') or []) or ('automatisch' if n.get('detail') else ''),
                         ', '.join(x for x in ['standaardnetwerk' if n.get('default') else '', 'geisoleerd' if n.get('isolation') else '',
                                               'geen internet' if n.get('internet') is False else '', 'uit' if not n.get('enabled', True) else ''] if x)] for n in nets])
        wifi = u.get('wifi') or []
        if wifi:
            h += tabel(['Wifi-netwerk', 'Beveiliging', 'Netwerk (VLAN)', 'Frequenties', 'Bijzonderheden'],
                       [[w.get('name') or '', _UN_BEV.get(str(w.get('security') or '').upper(), w.get('security') or ''), w.get('network') or '',
                         ' + '.join(f"{str(b).replace('.', ',')} GHz" for b in w.get('bands') or []),
                         ', '.join(x for x in ['verborgen' if w.get('hidden') else '', 'gastnetwerk' if w.get('guest') else '', 'uit' if not w.get('enabled', True) else ''] if x)] for w in wifi])
        vpn = [f"{v.get('name')} ({str(v.get('type') or '').lower()})" for v in u.get('vpn') or []] + [f"{v.get('name')} (site-to-site)" for v in u.get('tunnels') or []]
        if vpn:
            h += gegevens([('VPN', ', '.join(vpn))])
    h += noot('Bijgewerkt uit UniFi bij elke automatische update van de documentatie. Wifi-wachtwoorden staan niet in dit document.')
    return h


def _pfsense(lijst: list[dict]) -> str:
    """Hoofdstuk pfSense (v2.128.0): laatste stand per firewall, zonder wachtwoorden of sleutels."""
    h = kop('Servernetwerk (pfSense)')
    for x in lijst:
        fw, st = x.get('firewall') or {}, x.get('stand') or {}
        ifn = {i.get('id'): i.get('name') for i in st.get('interfaces') or []}
        h += f"<h3>{e(fw.get('name') or 'pfSense')}</h3>"
        h += gegevens([('Beheeradres (LAN)', f"{fw.get('scheme') or 'https'}://{fw.get('address')}:{fw.get('port')}"), ('Versie', st.get('version') or ''),
                       ('Platform', st.get('platform') or ''), ('Beheer via', f"Datto RMM op {fw.get('deviceName') or ''} (REST API)"),
                       ('Laatste configuratieback-up', fw.get('lastBackup') or 'nog geen'), ('Stand van', st.get('at') or '')])
        h += tabel(['Interface', 'Poort', 'Adres', 'VLAN', 'Status'],
                   [[f"{i.get('name')} ({i.get('id')})", i.get('if') or '', f"{i['ip']}/{i.get('subnet')}" if i.get('ip') else (i.get('type') or ''), i.get('vlan') or '', i.get('status') or '']
                    for i in st.get('interfaces') or []], 'Geen interfaces gelezen.')
        if st.get('gateways'):
            h += tabel(['Gateway', 'Adres', 'Controle-IP', 'Status'], [[g.get('name') or '', g.get('ip') or '', g.get('monitor') or '', 'in gebruik, controle-IP antwoordt niet' if g.get('check') == 'info' else g.get('status') or ''] for g in st['gateways']])
        dh = [d for d in st.get('dhcp') or [] if d.get('enable')]
        if dh:
            h += tabel(['DHCP op', 'Reeks', 'Vaste adressen'], [[ifn.get(d.get('iface'), d.get('iface')), f"{d.get('from')} - {d.get('to')}", len(d.get('static') or [])] for d in dh])
            vast = [(ifn.get(d.get('iface'), d.get('iface')), m) for d in dh for m in d.get('static') or []]
            if vast:
                h += tabel(['Naam', 'IP-adres', 'MAC-adres', 'Netwerk', 'Omschrijving'], [[m.get('hostname') or '', m.get('ip') or '', m.get('mac') or '', n, m.get('descr') or ''] for n, m in vast])
        if st.get('nat'):
            h += tabel(['Port forward', 'Interface', 'Extern', 'Naar', 'Bron', 'Status'],
                       [[r.get('descr') or '', ifn.get(r.get('iface'), r.get('iface')), f"{r.get('proto')} {r.get('port')}", f"{r.get('target')}:{r.get('localPort')}", r.get('src') or '',
                         'uit' if r.get('disabled') else 'aan'] for r in st['nat']])
        ovpn = st.get('ovpnServers') or []
        if ovpn:
            h += tabel(['OpenVPN-server', 'Protocol en poort', 'Modus', 'Status'],
                       [[v.get('name') or '', f"{str(v.get('proto') or '').upper()} {v.get('port') or ''}", v.get('mode') or '', 'uit' if v.get('disabled') else 'aan'] for v in ovpn])
        us = [u for u in st.get('users') or [] if u.get('name') != 'admin']
        if us:
            def cert(u):
                c = sorted(u.get('certs') or [], key=lambda c: -(c.get('days') if c.get('days') is not None else -99999))
                return (status(f"verlopen {c[0]['notAfter']}", 'r') if (c[0].get('days') or 0) < 0 else f"geldig tot {c[0].get('notAfter')}") if c and c[0].get('notAfter') else ''
            h += tabel(['VPN-gebruiker', 'Omschrijving', 'Certificaat', 'Status'], [[u.get('name') or '', u.get('descr') or '', cert(u), 'uit' if u.get('disabled') else 'aan'] for u in us])
        tun = [f"IPsec {t.get('name')} ({t.get('remote')})" for t in (st.get('vpn') or {}).get('ipsec') or []] + [f"WireGuard {t.get('name')}" for t in (st.get('vpn') or {}).get('wireguard') or []]
        if tun:
            h += gegevens([('Site-to-site VPN', ', '.join(tun))])
        h += noot(f"{len(st.get('rules') or [])} firewallregels. Wachtwoorden, VPN-sleutels en de API-sleutel staan niet in dit document.")
    return h


# ---------------------------------------------------------------- Beheeraccounts en toegang
def toegang(klant: str, f: dict | None, wachtwoorden: int | None, site: str = '') -> str:
    f = f or {}
    rollen = f.get('roles') or []
    gd = f.get('gdap') or {}
    ga = next((r for r in rollen if r.get('role') in ('Global Administrator', 'Globale beheerder')), None)
    beheerders = {m for r in rollen for m in r.get('members') or []}
    h = kopblok(f'Beheeraccounts en toegang - {klant}', 'Microsoft 365 (Graph), GDAP, IT Glue en Datto RMM',
                'Wie beheerrechten heeft in de omgeving van de klant, hoe Justdata toegang heeft, en waar de wachtwoorden staan. Er staan hier nooit wachtwoorden in.')
    h += inhoud(['Samenvatting', 'Toegang van Justdata', 'Beheerrollen in Microsoft 365', 'Gasten', 'Uitzonderingen op voorwaardelijke toegang', 'Wachtwoorden'])
    h += tegels([('accounts met een beheerrol', len(beheerders) if f else '?', ''),
                 ('Global Administrators', len(ga['members']) if ga else '?', _ROOD if ga and len(ga['members']) > 4 else ''),
                 ('beheerrollen in gebruik', len(rollen) if f else '?', ''), ('gasten', len(f['guests']) if f.get('guests') is not None else '?', ''),
                 ('wachtwoorden in IT Glue', wachtwoorden if wachtwoorden is not None else '?', '')])
    h += kop('Toegang van Justdata')
    groles = gd.get('roles')
    h += gegevens([('Microsoft 365', 'Via GDAP (Granular Delegated Admin Privileges) vanuit de Justdata-partnertenant: geen eigen account bij de klant nodig.'),
                   ('GDAP-rollen', ', '.join(groles) if isinstance(groles, list) and groles else 'onbekend'),
                   ('GDAP-relatie loopt tot', gd.get('end') or 'onbekend'),
                   ('Werkplekken en servers', f"Datto RMM (site {site})" if site else 'Datto RMM'),
                   ('Documentatie en wachtwoorden', 'IT Glue (alleen Justdata-medewerkers)')])
    h += kop('Beheerrollen in Microsoft 365')
    h += tabel(['Rol', 'Aantal', 'Accounts'], [[r['role'], len(r.get('members') or []), ', '.join(sorted(r.get('members') or []))] for r in rollen],
               'Geen beheerrollen gevonden (of niet op te halen).')
    if ga:
        h += noot('Advies: 2 tot 4 Global Administrators, waarvan één noodaccount (break-glass) dat is uitgesloten van voorwaardelijke toegang, '
                  'met een lang wachtwoord in IT Glue. Dagelijks werken gebeurt met een gewoon account.')
    h += kop('Gasten')
    g = f.get('guests')
    h += noot('Onbekend (Microsoft 365 niet bereikbaar).') if g is None else tabel(
        ['Naam', 'E-mailadres', 'Uitgenodigd', 'Laatst aangemeld'], [[x.get('name'), x.get('mail'), x.get('created'), x.get('lastSignIn') or ''] for x in g], 'Geen gastgebruikers.')
    h += kop('Uitzonderingen op voorwaardelijke toegang')
    ca = [p for p in f.get('ca') or [] if 'uitgezonderd' in str(p.get('who') or '').lower()]
    h += tabel(['Regel', 'Voor wie (met uitzonderingen)', 'Status'], [[p['name'], p['who'], status(*_STAAT.get(p.get('state'), (p.get('state') or '', '')))] for p in ca],
               'Geen regels met uitzonderingen.')
    h += kop('Wachtwoorden')
    h += gegevens([('Waar', 'IT Glue > Passwords van deze organisatie (nooit in documenten, e-mail of tickets).'),
                   ('Aantal', str(wachtwoorden) if wachtwoorden is not None else 'onbekend'),
                   ('Wijzigen', 'Na uitdiensttreding van een medewerker met toegang en bij een vermoeden van misbruik; noodaccount jaarlijks controleren.')])
    return h


# ---------------------------------------------------------------- Afspraken en procedures
def _eur(v) -> str:
    try:
        return f"EUR {float(v):,.2f}".replace(',', 'X').replace('.', ',').replace('X', '.')
    except (TypeError, ValueError):
        return ''


def _contractafspraken(af: dict) -> str:
    """Wat er in de contractdocumenten van de klant staat (offerte, NDA, verwerkersovereenkomst, SLA): status, servicedesk, reactietijden,
    back-up, privacy en bijzondere afspraken. Wat in een document staat gaat voor op de algemene werkwijze verderop."""
    kleur = {'getekend': 'g', 'wacht': 'o', 'geweigerd': 'r'}
    h = kop('Contractdocumenten')
    h += noot('Wat hieronder staat komt uit de contractdocumenten van deze klant (Justdata beheer > Sales > Contractdocumenten). Bij verschil met de '
              'algemene werkwijze verderop in dit document gelden deze afspraken.')
    h += tabel(['Document', 'Stand'], [[d['name'], status(d['label'], kleur.get(d['state'], ''))] for d in af['docs']], 'Geen contractdocumenten.')
    alg = [(k, v) for k, v in (('Ingangsdatum', af.get('ingangsdatum')), ('Overeenkomst', af.get('overeenkomst')), ('Pakket', af.get('pakket')),
                                ('Omvang', af.get('omvang'))) if v]
    if alg:
        h += gegevens(alg)
    if af.get('contacten'):
        h += noot('Incidentcontacten van de klant (wie Justdata belt bij een storing of beveiligingsincident):')
        h += tabel(['Naam', 'Rol', 'Telefoon', 'E-mail'], [[x.get('naam'), x.get('rol') or '', x.get('tel') or '', x.get('email') or ''] for x in af['contacten']])
    s = af.get('sla')
    if s:
        h += kop('Servicedesk en reactietijden (SLA)')
        h += gegevens([(k, v) for k, v in (
            ('Servicedesk', ' / '.join(x for x in (s.get('servicedeskTel'), s.get('servicedeskMail')) if x)),
            ('Openingstijden', s.get('openingstijden')), ('Escalatie', s.get('escalatieTel')), ('Calamiteitenlijn (P1 buiten kantoortijd)', s.get('calamiteitTel')),
            ('P1 op locatie', f"binnen {s['p1LocatieUren']} kantooruren na vaststelling dat het nodig is" if s.get('p1LocatieUren') else ''),
            ('Tarief meerwerk', f"{_eur(s.get('tariefRegulier'))} per uur" if s.get('tariefRegulier') else ''),
            ('Tarief calamiteitendienst', f"{_eur(s.get('tariefCalamiteit'))} per uur" if s.get('tariefCalamiteit') else ''),
            ('SLA-versie', s.get('versie'))) if v])
        h += tabel(['Prioriteit', 'Impact en urgentie', 'Respons', 'Streefherstel', 'Voortgang'], s.get('prioriteiten') or [])
        h += noot('Streefherstel P4 geldt alleen voor incidenten; voor wijzigingen en verzoeken geldt de afgesproken uitvoerdatum.')
    b = af.get('backup')
    if b:
        h += kop('Back-up en herstel (SLA)')
        h += gegevens([(k, v) for k, v in (
            ('Microsoft 365-back-up', 'ja' if b.get('m365') else 'nee'), ('Bewaartermijn', f"{b['retentieDagen']} dagen" if b.get('retentieDagen') else ''),
            ('Maximaal dataverlies (RPO)', f"{b['rpoUren']} uur" if b.get('rpoUren') else ''), ('Hersteltijd (RTO)', f"{b['rtoUren']} uur" if b.get('rtoUren') else ''),
            ('Frequentie', b.get('frequentie')), ('Overig', b.get('overig'))) if v])
    v, n = af.get('vwo'), af.get('nda')
    if v or n:
        h += kop('Privacy en geheimhouding')
        rijen = []
        if v:
            rijen += [('Verwerkersovereenkomst', 'van toepassing'), ('Datalek melden aan de klant', f"binnen {v['meldtermijnUren']} uur na ontdekking" if v.get('meldtermijnUren') else ''),
                      ('Gegevens teruggeven na einde', f"binnen {v['exitDagen']} dagen" if v.get('exitDagen') else ''),
                      ('Subverwerkers', ', '.join(v.get('subverwerkers') or [])), ('Locatie van de gegevens', v.get('locaties'))]
            rijen += [('Betrokkenen', af.get('betrokkenen')), ('Bijzondere persoonsgegevens', af.get('bijzondereGegevens'))]
        if n:
            rijen += [('Geheimhouding (NDA)', f"{n['jaren']} jaar na einde van de samenwerking" if n.get('jaren') else 'van toepassing'),
                      ('Boete per schending', _eur(n.get('perSchending')) if n.get('perSchending') else ''),
                      ('Boete per dag', _eur(n.get('perDag')) if n.get('perDag') else ''), ('Maximum', _eur(n.get('maximum')) if n.get('maximum') else '')]
        h += gegevens([(k, w) for k, w in rijen if w])
    bij = [(k, w) for k, w in (('Afwijkingen op de standaard', af.get('afwijkingen')), ('Calamiteitenroute', af.get('calamiteitenroute')),
                               ('Vestigingen', af.get('vestigingen'))) if w]
    if bij:
        h += kop('Bijzondere afspraken')
        h += gegevens(bij)
    o = af.get('offerte')
    if o:
        h += kop('Afgenomen volgens de offerte')
        h += noot(f"{o['titel']}{(' ' + o['nummer']) if o.get('nummer') else ''}{(' · definitief ' + o['definitief']) if o.get('definitief') else ''}. "
                  'Wat hier staat hoort bij de afspraak; ander werk is meerwerk tegen de uurtarieven hieronder.')
        h += tabel(['Soort', 'Dienst of product', 'Omschrijving', 'Aantal', 'Periode'], o['regels'])
        if o.get('l1') or o.get('l2'):
            h += gegevens([('Level 1 support (eerste lijn)', f"{_eur(o.get('l1'))} per uur"), ('Level 2 support (tweede lijn)', f"{_eur(o.get('l2'))} per uur"),
                           ('Afronding', 'Werk buiten het pakket per kwartier')])
    secties = af.get('slaSecties') or []
    if secties:
        h += kop('Werkafspraken uit de SLA')
        h += noot('Letterlijk uit de SLA zoals die voor deze klant is opgesteld (de juridische hoofdstukken, zoals rangorde en aansprakelijkheid, '
                  'staan alleen in de SLA zelf). Klantspecifieke afspraken staan in bijlage A en B.')
        vorige = ''
        for s in secties:
            if s['h1'] != vorige:
                h += f'<h3 style="color:#1b7ea9;margin:16px 0 4px">{e(s["h1"])}</h3>'
                vorige = s['h1']
            if s['kop'] != s['h1']:
                h += f'<p style="margin:10px 0 2px"><strong>{e(s["kop"])}</strong></p>'
            for bl in s['blokken']:
                if bl[0] == 'p':
                    h += f'<p style="margin:2px 0 6px">{e(bl[1])}</p>'
                elif bl[0] == 'lijst':
                    h += lijst(bl[1])
                elif bl[0] == 'tabel':
                    h += tabel(bl[1], bl[2])
    return h


def procedures(klant: str, contracten: list[dict], nieuw: list[str], uit: list[str], af: dict | None = None) -> str:
    actief = [k for k in contracten if k.get('active')]
    h = kopblok(f'Afspraken en procedures - {klant}', 'Autotask (contracten), contractdocumenten (SLA, verwerkersovereenkomst, NDA) en Justdata beheer (werkwijze)',
                'Welke afspraken er met de klant zijn (contracten, diensten en de contractdocumenten) en hoe de vaste processen lopen: melden, nieuwe medewerker, uit dienst, wijzigingen.')
    delen = ['Contractdocumenten'] if af else []
    if af and af.get('sla'):
        delen += ['Servicedesk en reactietijden (SLA)']
    if af and af.get('backup'):
        delen += ['Back-up en herstel (SLA)']
    if af and (af.get('vwo') or af.get('nda')):
        delen += ['Privacy en geheimhouding']
    if af and (af.get('afwijkingen') or af.get('calamiteitenroute') or af.get('vestigingen')):
        delen += ['Bijzondere afspraken']
    if af and af.get('offerte'):
        delen += ['Afgenomen volgens de offerte']
    if af and af.get('slaSecties'):
        delen += ['Werkafspraken uit de SLA']
    h += inhoud(delen + ['Contracten', 'Diensten per contract', 'Melden en servicedesk', 'Nieuwe medewerker', 'Medewerker uit dienst', 'Wijzigingen', 'Facturatie'])
    h += tegels([('lopende contracten', len(actief), ''), ('diensten en pakketten', sum(len(k.get('services') or []) for k in actief), ''),
                 ('standaardcontract', next((k['name'] for k in actief if k.get('default')), 'geen'), '')])
    if af:
        h += _contractafspraken(af)
    h += kop('Contracten')
    h += tabel(['Contract', 'Soort', 'Status', 'Looptijd', 'Standaard voor tickets'],
               [[k['name'], k.get('type') or '', status(k.get('status') or '', 'g' if k.get('active') else ''), f"{k.get('start') or '?'} t/m {k.get('end') or '?'}",
                 'ja' if k.get('default') else ''] for k in contracten], 'Geen contracten in Autotask.')
    h += kop('Diensten per contract')
    rijen = [[k['name'], s.get('name') or '', 'pakket' if s.get('kind') == 'bundle' else 'dienst', s.get('units') if s.get('units') is not None else '']
             for k in actief for s in k.get('services') or []]
    h += tabel(['Contract', 'Dienst of pakket', 'Soort', 'Aantal'], rijen, 'Geen diensten op de lopende contracten.')
    h += kop('Melden en servicedesk')
    h += gegevens([('Hoe melden', 'Via de servicedesk van Justdata: e-mail of telefoon; elke melding wordt een ticket.'),
                   ('Spoed', 'Storing voor (een groot deel van) de organisatie: altijd telefonisch melden.'),
                   ('Behandeling', 'Eerste lijn pakt op en lost op; complexe zaken gaan naar de tweede lijn. De klant krijgt bericht per ticket.'),
                   ('Buiten kantoortijd', 'Volgens het contract (after hours wordt apart gefactureerd tenzij anders afgesproken).')])
    h += kop('Nieuwe medewerker')
    h += noot('Aanvraag via de servicedesk met naam, functie, startdatum, gewenste licentie, groepen/mappen en hardware. Justdata werkt deze afvinklijst af '
              '(staat ook als checklist op het ticket):')
    h += lijst(nieuw)
    h += kop('Medewerker uit dienst')
    h += noot('Aanvraag via de servicedesk met naam en laatste werkdag, en wat er met mail en bestanden moet gebeuren. Afvinklijst:')
    h += lijst(uit)
    h += kop('Wijzigingen')
    h += gegevens([('Standaardwijziging', 'Bijvoorbeeld een licentie, groep of mailbox: via een ticket, uitgevoerd door de servicedesk.'),
                   ('Grote wijziging (change)', 'Bijvoorbeeld beveiligingsbeleid of een migratie: als change request met akkoord vooraf; vastgelegd in Projectdocumentatie.'),
                   ('Licenties', 'Bestellen of opzeggen via de servicedesk; het contract wordt aangepast.')])
    h += kop('Facturatie')
    h += noot('Diensten en pakketten maandelijks volgens het contract; werk buiten het contract per kwartier, producten per stuk.')
    return h


# ---------------------------------------------------------------- Servicedesk
_STOP = {'voor', 'naar', 'niet', 'werkt', 'geen', 'aanvraag', 'vraag', 'over', 'probleem', 'melding', 'nieuwe', 'nieuw', 'graag', 'wordt', 'heeft',
         'deze', 'alert', 'ticket', 'from', 'with', 'this', 'that', 'kunnen', 'moet', 'mail', 'bij', 'van', 'een', 'het', 'met'}


def servicedesk(klant: str, tickets: list[dict], kennis: list[dict]) -> str:
    open_ = [t for t in tickets if not t.get('done')]
    per_maand: dict = {}
    soorten: dict = {}
    for t in tickets:
        m = str(t.get('created') or '')[:7]
        if m:
            per_maand[m] = per_maand.get(m, 0) + 1
        soorten[t.get('type') or 'onbekend'] = soorten.get(t.get('type') or 'onbekend', 0) + 1
    uren = round(sum(float(t.get('hours') or 0) for t in tickets), 1)
    h = kopblok(f'Servicedesk - {klant}', 'Autotask en IT Glue',
                'Tickets van de afgelopen 12 maanden, wat er openstaat, wat vaak terugkomt en de bekende oplossingen (werkinstructies) voor deze klant.')
    h += inhoud(['Samenvatting', 'Open tickets', 'Tickets per maand', 'Soorten', 'Terugkerende onderwerpen', 'Bekende oplossingen', 'Afgeronde tickets'])
    h += tegels([('tickets (12 maanden)', len(tickets), ''), ('open', len(open_), _ORANJE if open_ else _GROEN), ('uren geboekt', uren, ''),
                 ('werkinstructies', len(kennis), '')])
    h += kop('Open tickets')
    h += tabel(['Ticket', 'Onderwerp', 'Status', 'Prioriteit', 'Behandelaar', 'Contactpersoon', 'Aangemaakt'],
               [[t.get('number'), t.get('title'), t.get('status'), t.get('priority'), t.get('assigned'), t.get('contact'), str(t.get('created') or '')[:10]] for t in open_],
               'Geen open tickets.')
    h += kop('Tickets per maand')
    h += tabel(['Maand', 'Tickets'], [[m, n] for m, n in sorted(per_maand.items(), reverse=True)], 'Geen tickets.')
    h += kop('Soorten')
    h += tabel(['Soort', 'Tickets'], [[k, v] for k, v in sorted(soorten.items(), key=lambda x: -x[1])], 'Geen tickets.')
    h += kop('Terugkerende onderwerpen')
    woorden: dict = {}
    for t in tickets:
        for w in set(re.findall(r'[a-z0-9à-ü]{4,}', str(t.get('title') or '').lower())) - _STOP:
            woorden[w] = woorden.get(w, 0) + 1
    vaak = [(w, n) for w, n in sorted(woorden.items(), key=lambda x: -x[1]) if n >= 3][:15]
    h += tabel(['Onderwerp (woord in de titel)', 'Tickets'], [[w, n] for w, n in vaak], 'Geen onderwerpen die vaak terugkomen.')
    if vaak:
        h += noot('Komt iets vaak terug, overweeg dan een structurele oplossing of een werkinstructie zodat de eerste lijn het direct oplost.')
    h += kop('Bekende oplossingen')
    h += tabel(['Werkinstructie / document', 'Soort'], [[Html(f'<a href="{e(k["url"])}">{e(k["title"])}</a>') if k.get('url') else k.get('title'), k.get('type') or '']
                                                       for k in sorted(kennis, key=lambda k: str(k.get('title')).lower())], 'Nog geen werkinstructies voor deze klant.')
    klaar = sorted([t for t in tickets if t.get('done')], key=lambda t: str(t.get('completed') or t.get('created')), reverse=True)[:50]
    h += kop('Afgeronde tickets')
    h += tabel(['Ticket', 'Onderwerp', 'Soort', 'Afgerond', 'Uren', 'Behandelaar'],
               [[t.get('number'), t.get('title'), t.get('type'), str(t.get('completed') or '')[:10], t.get('hours') or '', t.get('assigned')] for t in klaar],
               'Geen afgeronde tickets in deze periode.')
    if len([t for t in tickets if t.get('done')]) > 50:
        h += noot('Alleen de laatste 50; de rest staat in Autotask (bedrijf > tickets).')
    return h
