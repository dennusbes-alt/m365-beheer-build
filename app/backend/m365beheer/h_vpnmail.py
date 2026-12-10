"""Thuiswerken regelen: VPN-gebruiker aanmaken (pfSense) en de verbinding mailen naar een contactpersoon, vanuit een ticket of vanuit Servernetwerken.

De mail bevat twee bestanden: het OpenVPN-bestand (.ovpn, met certificaat en sleutel) en een .rdp-bestand dat via die VPN meteen verbinding maakt
met de server van de klant. Daarbij gaat een handleiding als PDF voor de eindgebruiker mee (h_thuispdf), met de namen van deze bestanden erin.
Het serveradres hoort bij de firewall ('rdpHost', gedeeld) en staat nooit in de code. Gebruikersnaam en wachtwoord
staan NOOIT in deze mail: wie hem leest zou dan meteen volledige toegang hebben. Op een ticket komen ze als interne notitie 'Inloggegevens VPN'
(zoals bij Microsoft 365 en het serveraccount); de vaste procedure (h_svproc) mailt ze daarna apart.
"""
from __future__ import annotations

import base64
import logging
import re
import secrets
import threading
import time

from . import h_mail as M
from . import h_pfsense as P
from .clients import ApiFout
from .context import Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')
OPENVPN = 'https://openvpn.net/client/'


def _rdp_adres(a) -> str:
    """Servernaam of IP, eventueel met :poort."""
    a = str(a or '').strip().lower()
    m = re.fullmatch(r'(.+?)(?::(\d{1,5}))?', a)
    if not a or not m or (m[2] and not 0 < int(m[2]) < 65536):
        raise ApiFout('Vul het adres van de server in, bijvoorbeeld een IP-adres.')
    try:
        return P._check_adres(m[1]) + (f':{m[2]}' if m[2] else '')
    except ApiFout:
        raise ApiFout(f"'{a[:60]}' is geen geldig adres van een server.") from None


def rdp_bestand(adres: str, gebruiker: str = '') -> bytes:
    """Verbindingsbestand voor Extern bureaublad (Windows, en de Windows App op een Mac). Vraagt altijd zelf om het wachtwoord; schijven van de
    laptop worden bewust niet gedeeld met de server. Opent op alle beeldschermen (wens van de gebruiker, v2.136.0)."""
    regels = [f'full address:s:{adres}', 'prompt for credentials:i:1', 'screen mode id:i:2', 'use multimon:i:1', 'span monitors:i:0', 'smart sizing:i:0', 'dynamic resolution:i:1',
              'session bpp:i:32', 'compression:i:1', 'networkautodetect:i:1', 'bandwidthautodetect:i:1', 'autoreconnection enabled:i:1',
              'authentication level:i:2', 'enablecredsspsupport:i:1', 'negotiate security layer:i:1', 'redirectclipboard:i:1', 'redirectprinters:i:1',
              'redirectsmartcards:i:0', 'drivestoredirect:s:', 'audiomode:i:0', 'audiocapturemode:i:1', 'gatewayusagemethod:i:0']
    if gebruiker:
        regels.insert(1, f'username:s:{gebruiker}')
    return b'\xff\xfe' + ('\r\n'.join(regels) + '\r\n').encode('utf-16-le')


def _contact(at, cid) -> dict:
    ct = at.req('GET', f'Contacts/{int(cid)}').get('item') or {}
    adres = str(ct.get('emailAddress') or '').strip()
    naam = f"{ct.get('firstName') or ''} {ct.get('lastName') or ''}".strip()
    if not adres or not M.ADRES.match(adres):
        raise ApiFout(f"{naam or 'De contactpersoon'} heeft geen geldig e-mailadres in Autotask. Vul dat eerst in.")
    return {'adres': adres, 'naam': naam or adres, 'voor': str(ct.get('firstName') or '').strip() or naam or 'relatie', 'companyId': ct.get('companyID')}


def _voor_klant(company_id, naam: str) -> list[dict]:
    from .h_rmm import zelfde_naam
    fws = [f for f in P._instellingen().get('firewalls') or [] if f.get('state') == 'gekoppeld']
    return [f for f in fws if str(f.get('companyId')) == str(company_id)] or [f for f in fws if naam and f.get('companyName') and zelfde_naam(naam, f['companyName'])]


@api('pf.vpn.klant')
def pf_vpn_klant(c: Ctx, b: dict) -> dict:
    """{companyId, companyName}: gekoppelde firewalls van deze klant."""
    _zet_auth(c)
    return {'firewalls': [{'id': f['id'], 'name': f.get('name')} for f in _voor_klant(b.get('companyId'), str(b.get('companyName') or ''))]}


@api('pf.vpn.mail')
def pf_vpn_mail(c: Ctx, b: dict) -> dict:
    """{id, nieuw: {name, password, descr, serverId, caref, days} | userName, serverId, host, rdp, rdpHost, rdpUser, uitleg, contactId | ticketId, tekst,
    procRun}: uitleg = de handleiding als PDF (standaard aan); procRun = de procedure op het ticket waarvan dit een stap is."""
    from . import h_autotask as A
    _zet_auth(c)
    fw = P._fw(str(b.get('id') or ''), True)
    if fw.get('state') != 'gekoppeld':
        raise ApiFout('Deze firewall is nog niet gekoppeld.')
    # alles eerst controleren: pas daarna iets aanmaken op de pfSense
    at, inst, t = A._at(), A._instellingen(), {}
    if b.get('ticketId'):
        t = at.req('GET', f"Tickets/{int(b['ticketId'])}").get('item') or {}
        cid = b.get('contactId') or t.get('contactID')   # de persoon die op het scherm staat, ook als het ticket net is gewijzigd
        if not cid:
            raise ApiFout('Dit ticket heeft nog geen contactpersoon. Kies er een of maak hem aan.')
        bedrijf = at.req('GET', f"Companies/{int(t['companyID'])}").get('item') or {}
        if fw['id'] not in {f['id'] for f in _voor_klant(t['companyID'], str(bedrijf.get('companyName') or ''))}:
            raise ApiFout('Deze firewall hoort niet bij de klant van het ticket.')
        ct = _contact(at, cid)
        if str(cid) != str(t.get('contactID')) and str(ct['companyId']) != str(t['companyID']):
            raise ApiFout(f"{ct['naam']} is geen contactpersoon van deze klant.")
    else:
        if not b.get('contactId'):
            raise ApiFout('Kies naar welke contactpersoon de mail gaat.')
        ct = _contact(at, b['contactId'])
        if str(ct['companyId']) != str(fw.get('companyId')):
            raise ApiFout(f"{ct['naam']} is geen contactpersoon van {fw.get('companyName')}.")
    van = M.afzender(c.staat)
    host = P._check_adres(b.get('host') or fw.get('vpnHost') or '')
    rdp = _rdp_adres(b.get('rdpHost') or fw.get('rdpHost')) if b.get('rdp') else ''
    rdp_user = str(b.get('rdpUser') or '').strip()
    if rdp_user and not re.fullmatch(r'[^\x00-\x1f"/\[\]:;|=,+*?<>]{1,104}', rdp_user):
        raise ApiFout('De gebruikersnaam voor de server bevat tekens die Windows niet toestaat.')
    if rdp and rdp != fw.get('rdpHost'):
        P._zet_fw(fw['id'], rdpHost=rdp)
    tekst, uitleg = str(b.get('tekst') or '').strip()[:2000], b.get('uitleg') is not False
    nieuw = b.get('nieuw') if isinstance(b.get('nieuw'), dict) else None
    ik = A._ik(at) if t else {}
    naam = str((nieuw or {}).get('name') or b.get('userName') or '').strip()
    naam = naam.lower() if nieuw else naam
    medewerker = str((nieuw or {}).get('descr') or '').strip()[:80]
    if not nieuw:
        medewerker = str(next((u.get('descr') for u in (P._stand(fw['id']) or {}).get('users') or [] if u.get('name') == naam), '') or '').strip()[:80]
    rid = str(b.get('procRun') or '')
    if rid:
        from .h_telproc import _lees, _run
        medewerker = _run(_lees(True), rid, t.get('id') or -1)['naam']
    aanmaak = P.pf_actie(c, {**{k: nieuw.get(k) for k in ('name', 'password', 'descr', 'serverId', 'caref', 'days')}, 'id': fw['id'], 'soort': 'vpn.nieuw'})['job'] if nieuw else ''

    jid = secrets.token_hex(8)
    job = {'id': jid, 'fw': fw['id'], 'soort': 'vpn.mail', 'state': 'wacht', 'start': time.time(), 'by': P._wie(c), 'error': '', 'result': None, 'fase': 'aanmaken' if nieuw else 'bestand'}
    P._JOBS[jid] = job

    def mail(ovpn: str) -> None:
        job['fase'] = 'mailen'
        veilig = re.sub(r'[^A-Za-z0-9._-]+', '-', str(fw.get('companyName') or 'VPN'))[:50].strip('-')
        bijlagen = [{'name': f'{veilig}-VPN.ovpn', 'type': 'application/x-openvpn-profile', 'data': base64.b64encode(ovpn.encode()).decode()}]
        if rdp:
            bijlagen.append({'name': f'{veilig}-Server.rdp', 'type': 'application/x-rdp', 'data': base64.b64encode(rdp_bestand(rdp, rdp_user)).decode()})
        if uitleg:
            from .h_thuispdf import maak_pdf
            bijlagen.append({'name': 'Handleiding-thuiswerken.pdf', 'type': 'application/pdf',
                             'data': base64.b64encode(maak_pdf(str(fw.get('companyName') or 'uw organisatie'), bijlagen[0]['name'], bijlagen[1]['name'] if rdp else '', medewerker, bool(rdp_user))).decode()})
        stappen = ['Eenmalig instellen op de laptop:', '1. Installeer OpenVPN Connect via de knop onder dit bericht.',
                   f'2. Sla de bijlagen op, bijvoorbeeld op het bureaublad. Open {bijlagen[0]["name"]} en kies om het profiel toe te voegen (Import of OK).', '',
                   'Daarna, elke keer als er thuis wordt gewerkt:', '3. Zet de verbinding in OpenVPN Connect aan en log in met de VPN-gebruikersnaam en het VPN-wachtwoord.']
        if rdp:
            stappen += [f'4. Staat de verbinding op Connected? Open dan {bijlagen[1]["name"]}, kies Verbinden en log in met de gebruikersnaam en het wachtwoord van de server.']
        stappen += ['', 'De gebruikersnaam en het wachtwoord krijgt u apart van ons. De bijlagen zijn persoonlijk: geef ze alleen aan de medewerker voor wie ze zijn bedoeld.']
        if uitleg:   # alles staat stap voor stap in de handleiding
            stappen = ['In de bijlagen vindt u:', f'•  {bijlagen[0]["name"]}: de beveiligde verbinding met kantoor (VPN)'] + ([f'•  {bijlagen[1]["name"]}: opent de server'] if rdp else []) + [
                '•  Handleiding-thuiswerken.pdf: uitleg in gewone taal, stap voor stap. Begin hiermee.', '', 'Sla de bijlagen op op de laptop waarmee thuis wordt gewerkt.', '',
                'De gebruikersnaam en het wachtwoord krijgt u apart van ons. De bijlagen zijn persoonlijk: geef ze alleen aan de medewerker voor wie ze zijn bedoeld.']
        if tekst:
            stappen = [tekst, ''] + stappen
        regels = [('Klant', fw.get('companyName') or '')] + ([('Ticketnummer', t.get('ticketNumber') or '')] if t else [])
        inhoud = M.opmaak('Thuiswerken op de server' if rdp else 'VPN-verbinding', f"Beste {ct['voor']}, hierbij ontvangt u de bestanden om {'vanuit huis op de server te werken' if rdp else 'de VPN-verbinding in te stellen'}.",
                          regels, '\n'.join(stappen), ('OpenVPN Connect downloaden', OPENVPN), 'U kunt op deze e-mail antwoorden. Met vriendelijke groet, Justdata')
        onderwerp = 'Thuiswerken op de server' if rdp else 'VPN-verbinding'
        M.verstuur(van, [ct['adres']], f"{t['ticketNumber']} - {onderwerp}" if t else f"{onderwerp} {fw.get('companyName') or ''}".strip(), inhoud, None, M.instellingen().get('klantCc') or '', bijlagen)
        if t:
            try:
                A._notitie(at, t['id'], f"E-mail aan {ct['naam']} - {ik.get('name') or ''}".rstrip(' -'),
                           f"VPN-bestand{f', verbinding met de server ({rdp})' if rdp else ''}{' en handleiding (PDF)' if uitleg else ''} gemaild voor VPN-gebruiker {naam}. Gebruikersnaam en wachtwoord staan niet in de mail en worden apart doorgegeven.{chr(10) + chr(10) + tekst if tekst else ''}", inst)
            except ApiFout as e:
                log.info('Notitie bij VPN-mail: %s', e)

    def wacht(j: str) -> dict:
        while P._JOBS[j]['state'] == 'wacht':
            time.sleep(.5)
        if P._JOBS[j]['state'] == 'fout':
            raise ApiFout(P._JOBS[j]['error'])
        return P._JOBS[j].get('uitkomst') or {}

    def draai() -> None:
        gemaakt = ''
        try:
            if aanmaak:
                r = wacht(aanmaak)
                if r.get('failed'):
                    raise ApiFout(f"De VPN-gebruiker is niet goed aangemaakt: {'; '.join(r['failed'])}")
                gemaakt = f'De VPN-gebruiker {naam} is wel aangemaakt, maar er is niets gemaild. '
                if t:   # het wachtwoord staat nergens anders: bewaren zoals bij Microsoft 365 en het serveraccount
                    from .h_inlog import noteer
                    noteer('', f'Inloggegevens VPN: {medewerker or naam}', '\n'.join(['Inloggegevens VPN voor thuiswerken (intern; nooit samen met het VPN-bestand mailen):', '', f'Naam: {medewerker or naam}',
                                                                                  f'Gebruikersnaam: {naam}', f"Wachtwoord: {nieuw.get('password')}"]), {'id': int(t['id']), 'number': str(t.get('ticketNumber') or '')})
                job['fase'] = 'bestand'
            wacht(P.vpn_config(c, {'id': fw['id'], 'userName': naam, 'serverId': (nieuw or b).get('serverId'), 'host': host}, mail))
            job['uitkomst'] = {'to': ct['naam'], 'email': ct['adres'], 'user': naam, 'rdp': rdp}
            job['state'] = 'klaar'
            if rid:
                from .h_svproc import thuis_klaar
                thuis_klaar(c, rid, int(t['id']), naam, ct['naam'])
            log.info("pfSense '%s': VPN-bestand%s van %s gemaild door %s", fw['name'], ' en .rdp' if rdp else '', naam, job['by'] or '?')
        except Exception as e:  # noqa: BLE001
            job['state'], job['error'] = 'fout', gemaakt + str(e)[:400]
            log.info('VPN-mail: %s', str(e)[:300])
        finally:
            job['end'] = time.time()
    threading.Thread(target=draai, daemon=True, name=f'vpnmail-{jid}').start()
    c.L(f"{f'VPN-gebruiker {naam} aanmaken en de' if nieuw else f'De VPN van {naam}:'} bestanden voor thuiswerken{' (VPN en verbinding met de server)' if rdp else ' (VPN)'} mailen naar {ct['naam']}.")
    return {'job': jid, 'to': ct['naam'], 'email': ct['adres']}
