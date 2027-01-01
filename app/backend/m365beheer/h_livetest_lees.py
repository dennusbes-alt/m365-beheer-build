"""Livetest, deel 1: de producten en alle stappen die alleen kijken. Elke stap roept dezelfde handler aan als het scherm (Run.roep weigert alles wat
de server niet als leesactie kent) en controleert de velden die de app gebruikt. Uitkomsten noemen alleen aantallen, nooit namen."""
from __future__ import annotations

import time
from datetime import datetime, timedelta

from .clients import ApiFout
from .h_livetest import LetOp, Overslaan, lees, lijst, product, rijen, velden

EIGEN = 'de eigen Justdata-omgeving (Microsoft 365), nooit bij een klant'
VERBINDING = 'verbinding'


def _eerste(r, sleutel: str, waar=lambda x: True) -> dict:
    for x in r.geheugen.get(sleutel) or []:
        if waar(x):
            return x
    raise Overslaan('er is niets om mee te kijken (de lijst hiervoor was leeg)')


def _postvak(r) -> str:
    """Postvak van de beheerder zelf; bij een gekozen klant het eerste postvak uit de lijst."""
    if r.eigen and not r.geheugen.get('_geen_eigen_postvak'):
        return str((r.staat.auth.account or {}).get('username') or '')
    return str(_eerste(r, 'cal.mailboxes').get('mail') or '')


def _wacht(r, actie: str, body: dict | None = None, sec: float = 200) -> dict:
    """Overzichten die op de achtergrond worden opgehaald: opnieuw vragen tot ze klaar zijn."""
    eind = time.time() + sec
    d = r.roep(actie, body)
    while d.get('busy') and time.time() < eind and not r.stop.is_set():
        klaar, tot = d.get('done'), d.get('total')
        r.meld('Ophalen...' + (f' {klaar} van {tot}' if tot else ''))
        time.sleep(1.5)
        d = r.roep(actie, body if not (body or {}).get('fresh') else {k: v for k, v in body.items() if k != 'fresh'})
    if d.get('busy'):
        raise LetOp('Het ophalen duurt langer dan drie minuten. Kijk in het scherm zelf of het daarna klaar komt.')
    return d


def _gekoppeld(d: dict, naam: str) -> None:
    if not d.get('configured'):
        if d.get('problem'):
            raise ApiFout(str(d['problem']))
        raise Overslaan(f'{naam} is niet gekoppeld in Instellingen')


def _verbinding(prod: str) -> None:
    @lees(prod, 'Verbinding met Microsoft 365', sleutel=VERBINDING, recht='een aanmelding met toegang tot deze omgeving')
    def _(r):
        t = r.tenant('lezen')
        n = len(getattr(t, 'domeinen', []) or [])
        if not n:
            raise LetOp('Verbonden, maar er zijn geen domeinen gevonden.')
        return f'Verbonden, {n} domein(en).'


# ================================================================ Microsoft 365
G365 = 'Microsoft 365'
product('m365-gebruikers', 'Gebruikers', G365, m365=True, dienst='Microsoft 365',
        maakt=['1 gebruiker: uitgeschakeld, zonder licentie, daarna ook definitief verwijderd'], waar=EIGEN,
        niet=[('Licentie toewijzen en kopen', 'Kost geld en kan een klant raken.', 'Geef een eigen testaccount een vrije licentie en haal hem weer weg.'),
              ('Wachtwoord en MFA van een bestaand account', 'Dat account kan dan niet meer inloggen.', 'Zet bij een eigen testaccount een tijdelijke toegangspas en kijk of je ermee kunt inloggen.'),
              ('Uit dienst', 'De hele reeks werkt op een account met postvak en licentie.', 'Loop het een keer door met een eigen testaccount dat een licentie heeft.')])
_verbinding('m365-gebruikers')
lijst('m365-gebruikers', 'Gebruikers ophalen', 'users', 'users', 'id name upn', 'lic', 'gebruikers', {'fresh': True}, leeg='fout', recht='User.Read.All', k='users')
lijst('m365-gebruikers', 'Licenties ophalen', 'skus', 'skus', 'id name total', 'part used', 'licentiesoorten', {'fresh': True}, leeg='let', recht='Organization.Read.All')


def _gebruiker(r) -> dict:
    mij = str((r.staat.auth.account or {}).get('username') or '').lower()
    l = r.geheugen.get('users') or []
    return next((u for u in l if r.eigen and str(u.get('upn') or '').lower() == mij), None) or _eerste(r, 'users', lambda u: u.get('on') is not False and '#EXT#' not in str(u.get('upn') or ''))


@lees('m365-gebruikers', 'Gegevens van een gebruiker', na='users', recht='User.Read.All')
def _(r):
    d = r.roep('user.get', {'id': _gebruiker(r)['id']})
    velden([d], 'id name upn')
    if 'on' not in d or not isinstance(d.get('licenses'), list):
        raise ApiFout('De stand (aan of uit) of de licenties van de gebruiker ontbreken in het antwoord.')
    return f"Gegevens compleet, {len(d['licenses'])} licentie(s), {len(d.get('aliases') or [])} adres(sen)."


@lees('m365-gebruikers', 'Aanmeldmethoden (MFA) van een gebruiker', na='users', recht='UserAuthenticationMethod.Read.All en de rol Verificatiebeheerder')
def _(r):
    l = rijen(r.roep('user.mfa', {'id': _gebruiker(r)['id']}), 'methods')
    velden(l, 'type') if l else None
    return f'{len(l)} aanmeldmethode(n).'


@lees('m365-gebruikers', 'Groepen van een gebruiker', na='users', recht='GroupMember.Read.All')
def _(r):
    l = rijen(r.roep('user.groups', {'id': _gebruiker(r)['id']}), 'groups')
    velden(l, 'id name type') if l else None
    return f'{len(l)} groep(en).'


@lees('m365-gebruikers', 'Aanmeldlogboek van een gebruiker', na='users', recht='AuditLog.Read.All en Entra ID P1')
def _(r):
    l = rijen(r.roep('user.signins', {'id': _gebruiker(r)['id']}), 'items')
    if not l:
        raise LetOp('Geen aanmeldingen gevonden. Zonder Entra ID P1 geeft Microsoft ze niet.')
    velden(l, 'at app')
    return f'{len(l)} aanmelding(en).'


lijst('m365-gebruikers', 'Verwijderde gebruikers', 'user.deleted', 'users', 'id name', 'deleted left', 'verwijderde gebruikers', recht='User.Read.All')


@lees('m365-gebruikers', 'Inactieve gebruikers', recht='AuditLog.Read.All en Entra ID P1')
def _(r):
    d = r.roep('inactive', {'days': 90})
    if d.get('error'):
        raise ApiFout(str(d['error']))
    return f"{len(rijen(d, 'licensed')) if isinstance(d.get('licensed'), list) else d.get('licensed', 0)} met licentie en lang niet aangemeld, {d.get('total', 0) if not isinstance(d.get('total'), list) else len(d['total'])} bekeken."


product('m365-groepen', 'Groepen', G365, m365=True, dienst='Microsoft 365', maakt=['1 beveiligingsgroep met alleen jou als lid'], waar=EIGEN,
        niet=[('Microsoft 365-groep of Team aanmaken', 'Microsoft maakt er een postvak, site en Team bij, die pas na 30 dagen echt weg zijn.', 'Maak bij Groepen een groep met de naam TEST, bekijk hem en verwijder hem.'),
              ('Groep met beheerdersrol', 'De test wijzigt nooit rollen.', 'Alleen doen als je zo\'n groep echt nodig hebt.')])
_verbinding('m365-groepen')
lijst('m365-groepen', 'Groepen ophalen', 'groups.list', 'groups', 'id name type', 'mail', 'groepen', {'fresh': True}, leeg='let', recht='Group.Read.All', k='groepen')


@lees('m365-groepen', 'Leden en eigenaren van een groep', na='groepen', recht='GroupMember.Read.All')
def _(r):
    g = _eerste(r, 'groups.list', lambda x: x.get('type') in ('M365', 'Beveiliging'))
    l = rijen(r.roep('group.members', {'type': g['type'], 'id': g['id'], 'mail': g.get('mail')}), 'members')
    velden(l, 'id name') if l else None
    e = rijen(r.roep('group.owners', {'type': g['type'], 'id': g['id']}), 'owners')
    return f'{len(l)} lid/leden en {len(e)} eigenaar/eigenaren.'


product('m365-exchange', 'E-mail (Exchange)', G365, m365=True, dienst='Exchange Online',
        maakt=['1 distributielijst met alleen jou als lid', '1 gedeeld postvak met alleen jou als gebruiker, inclusief agendarecht en automatisch antwoord'], waar=EIGEN,
        niet=[('Transportregels, connectors en DKIM wijzigen', 'Raakt alle e-mail van de organisatie.', 'Maak een regel die uit staat, kijk of hij in Exchange staat en verwijder hem.'),
              ('Spam- en phishingbeleid, Safe Links en Safe Attachments', 'Dit zijn beveiligingsinstellingen.', 'Wijzig een beleid eerst alleen bij de eigen omgeving en lees het terug in Defender.'),
              ('Doorsturen en archief', 'Een uitgebreid archief is niet terug te draaien.', 'Zet doorsturen aan op een eigen gedeeld postvak en haal het weer weg.'),
              ('Bericht uit quarantaine vrijgeven', 'Het bericht gaat dan echt naar de ontvanger.', 'Geef een bericht vrij dat aan jezelf gericht is.'),
              ('Migratie van postvakken', 'Vraagt een bronserver met wachtwoorden.', 'Begin bij een echte migratie met een postvak.')])
_verbinding('m365-exchange')


@lees('m365-exchange', 'Exchange en postvakken', sleutel='exo', recht='de rol Exchange-beheerder')
def _(r):
    l = rijen(r.roep('cal.mailboxes', {'fresh': True}), 'mailboxes')
    r.geheugen['cal.mailboxes'] = l
    if not l:
        raise ApiFout('Exchange gaf geen enkel postvak terug.')
    velden(l, 'mail name')
    return f'{len(l)} postvakken.'


lijst('m365-exchange', 'Gedeelde postvakken', 'shared.list', 'shared', 'name mail', '', 'gedeelde postvakken', na='exo')


@lees('m365-exchange', 'Agendarechten van een postvak', na='exo', sleutel='agenda')
def _(r):
    try:
        l = rijen(r.roep('cal.get', {'mailbox': _postvak(r)}), 'rights')
    except ApiFout:
        if not r.eigen:
            raise
        r.geheugen['_geen_eigen_postvak'] = True   # beheerder zonder eigen postvak: het eerste uit de lijst
        l = rijen(r.roep('cal.get', {'mailbox': _postvak(r)}), 'rights')
    velden(l, 'name role' if l and 'role' in l[0] else 'name')
    return f'{len(l)} regel(s) met rechten.'


@lees('m365-exchange', 'Automatisch antwoord en doorsturen', na='agenda')
def _(r):
    a = r.roep('ar.get', {'mailbox': _postvak(r)})
    velden([a], 'state')
    f = r.roep('fwd.get', {'mailbox': _postvak(r)})
    if 'on' not in f:
        raise ApiFout("Het antwoord over doorsturen mist 'on'.")
    return 'Beide instellingen zijn te lezen.'


@lees('m365-exchange', 'Postvakregels en telefoons van een postvak', na='agenda')
def _(r):
    n = rijen(r.roep('mbx.rules', {'mailbox': _postvak(r)}), 'rules')
    m = rijen(r.roep('mbx.mobile', {'mailbox': _postvak(r)}), 'devices')
    return f'{len(n)} regel(s), {len(m)} telefoon(s).'


lijst('m365-exchange', 'Transportregels', 'rules.list', 'rules', 'id name', 'state', 'transportregels', na='exo')
lijst('m365-exchange', 'Connectors', 'connectors.list', 'connectors', 'name', '', 'connectors', na='exo')
lijst('m365-exchange', 'Berichten zoeken (laatste 2 dagen)', 'trace.search', 'messages', 'received sender recipient status', '', 'berichten', leeg='let', na='exo')
lijst('m365-exchange', 'Quarantaine (laatste 7 dagen)', 'quar.list', 'messages', '', '', 'berichten in quarantaine', na='exo')
lijst('m365-exchange', 'Spambeleid', 'threat.list', 'policies', 'name', '', 'beleidsregels', {'kind': 'spam'}, leeg='fout', na='exo')
lijst('m365-exchange', 'Phishingbeleid', 'threat.list', 'policies', 'name', '', 'beleidsregels', {'kind': 'phish'}, leeg='fout', na='exo')
lijst('m365-exchange', 'DKIM', 'dkim.list', 'domains', 'domain', '', 'domeinen', leeg='let', na='exo')
lijst('m365-exchange', 'Geblokkeerde en toegestane adressen', 'tabl.lijst', 'items', '', '', 'regels', na='exo')
lijst('m365-exchange', 'Geblokkeerde verzenders', 'blok.afzenders', 'items', '', '', 'geblokkeerde verzenders', na='exo')
lijst('m365-exchange', 'Vergaderruimtes', 'ruimte.lijst', 'items', '', '', 'ruimtes', na='exo')
lijst('m365-exchange', 'Archief en retentie', 'ret.list', 'mailboxes', '', '', 'postvakken', leeg='let', na='exo')


@lees('m365-exchange', 'Auditlog doorzoeken (laatste dag)', na='exo', recht='de rol Auditlogboeken')
def _(r):
    nu = datetime.now()
    d = r.roep('audit.zoek', {'from': (nu - timedelta(hours=24)).isoformat(timespec='minutes'), 'to': nu.isoformat(timespec='minutes'), 'soort': 'aanmelden'})
    if d.get('uit'):
        raise LetOp('De auditlog staat uit in deze omgeving.')
    l = rijen(d, 'items')
    return f"{len(l)} gebeurtenis(sen){' (er zijn er meer)' if d.get('vol') else ''}."


product('m365-sharepoint', 'SharePoint en OneDrive', G365, m365=True, dienst='SharePoint',
        maakt=['1 lege map in Documenten van de hoofdsite, met rechten voor alleen jou'], waar=EIGEN,
        niet=[('Delen met externen aan- of uitzetten', 'Dit is een tenantinstelling.', 'Kijk of de stand in de app gelijk is aan het SharePoint-beheercentrum.'),
              ('OneDrive aanmaken', 'Vraagt een gebruiker met licentie en een aparte aanmelding.', 'Maak OneDrive aan bij een nieuwe medewerker en kijk na een paar minuten of hij er is.'),
              ('Mappen bij een klant', 'Microsoft laat een Justdata-account niet in sites van een klant.', 'Regel bij een klant eerst Toegang via de Justdata-app en blader dan door de mappen.')])
_verbinding('m365-sharepoint')
lijst('m365-sharepoint', 'Sites met opslag en delen', 'sp.sites', 'sites', 'url title', 'usedMb sharing', 'sites', {'fresh': True}, leeg='let', recht='AllSites.FullControl en de rol SharePoint-beheerder')
lijst('m365-sharepoint', 'Sites om mappen in te kiezen', 'spm.sites', 'sites', 'url title', '', 'sites', leeg='let', k='sites')


@lees('m365-sharepoint', 'Bibliotheken, mappen en wie erbij mag', na='sites', recht='toegang tot de inhoud van de site')
def _(r):
    l = [s for s in r.geheugen.get('spm.sites') or [] if '/personal/' not in str(s.get('url'))]
    if not l:
        raise Overslaan('er is geen site om in te kijken')
    site = sorted(l, key=lambda s: (str(s['url']).count('/'), len(str(s['url']))))[0]['url']   # de hoofdsite eerst
    libs = rijen(r.roep('spm.libs', {'site': site}), 'libs')
    if not libs:
        raise LetOp('De site is te openen, maar heeft geen bibliotheken.')
    velden(libs, 'id title path')
    m = rijen(r.roep('spm.folders', {'site': site, 'path': libs[0]['path'], 'listId': libs[0]['id']}), 'folders')
    p = rijen(r.roep('spm.perms', {'site': site, 'listId': libs[0]['id']}), 'perms')
    if not p:
        raise ApiFout('Er kwam niemand met toegang terug; dat kan niet kloppen.')
    velden(p, 'id name roles')
    return f'{len(libs)} bibliotheek/bibliotheken, {len(m)} map(pen), {len(p)} met toegang.'


@lees('m365-sharepoint', 'OneDrive van een gebruiker', recht='de rol SharePoint-beheerder')
def _(r):
    l = rijen(r.roep('users', {}), 'users')
    mij = str((r.staat.auth.account or {}).get('username') or '').lower()
    u = next((x for x in l if r.eigen and str(x.get('upn') or '').lower() == mij), None) or next((x for x in l if x.get('lic')), None)
    if not u:
        raise Overslaan('er is geen gebruiker met licentie')
    d = r.roep('user.onedrive', {'id': u['id'], 'upn': u['upn']})
    return 'OneDrive gevonden met opslaggegevens.' if d.get('exists') else 'Antwoord ontvangen: deze gebruiker heeft nog geen OneDrive.'


product('m365-intune', 'Intune en apparaten', G365, m365=True, dienst='Intune', maakt=['1 leeg beheersjabloon, aan niemand toegewezen'], waar=EIGEN,
        niet=[('Profiel of app toewijzen', 'Raakt echte computers.', 'Wijs een profiel eerst toe aan een groep met alleen je eigen computer.'),
              ('Apparaat wissen, herstarten of Autopilot Reset', 'Raakt een echte computer.', 'Herstart je eigen computer via Apparaten > Intune.'),
              ('Kiosk, Android-tablets, bewerkprinter en Mac-inrichting', 'Is alleen op het apparaat zelf te zien.', 'Probeer het op een apparaat voordat je het uitrolt.'),
              ('Feature-updates en driverbeleid', 'Start een upgrade op computers.', 'Probeer het op een eigen testcomputer.')])
_verbinding('m365-intune')
INTUNE = 'een Intune-licentie en DeviceManagementConfiguration.ReadWrite.All'
lijst('m365-intune', 'Apparaten ophalen', 'dev.list', 'devices', 'id name os', 'comp serial', 'apparaten', {'fresh': True}, leeg='let', recht='DeviceManagementManagedDevices.Read.All')


@lees('m365-intune', 'Configuratieprofielen', sleutel='profielen', recht=INTUNE)
def _(r):
    d = r.roep('in.profiles', {'fresh': True})
    l = rijen(d, 'profiles')
    r.geheugen['in.profiles'] = l
    if d.get('partial'):
        raise LetOp(f'{len(l)} profielen, maar een deel van de soorten is niet te lezen.')
    velden(l, 'id kind name') if l else None
    return f'{len(l)} profielen.'


@lees('m365-intune', 'Inhoud en status van een profiel', na='profielen', recht=INTUNE)
def _(r):
    p = _eerste(r, 'in.profiles')
    d = r.roep('in.profile.detail', {'kind': p['kind'], 'id': p['id']})
    velden([d], 'kind name')
    s = r.roep('in.profile.status', {'kind': p['kind'], 'id': p['id']})
    if s.get('error'):
        raise LetOp(f"De inhoud is te lezen, de status niet: {s['error']}")
    return 'Inhoud en status zijn te lezen.'


lijst('m365-intune', 'Apps in Intune', 'in.apps', 'apps', 'id name', '', 'apps', leeg='ok', recht='DeviceManagementApps.ReadWrite.All')


@lees('m365-intune', 'Inschrijving', recht=INTUNE)
def _(r):
    d = r.roep('in.enroll')
    if d.get('error'):
        raise ApiFout(str(d['error']))
    return f"{len(d.get('restrictions') or [])} platformbeperking(en), {len(d.get('limits') or [])} limiet(en)."


lijst('m365-intune', 'Android-tablets', 'tablet.stand', 'sets', 'id name', '', 'sets tablets', leeg='ok', recht='DeviceManagementConfiguration.ReadWrite.All')
lijst('m365-intune', 'Autopilot', 'ap.list', 'items', 'serial', '', 'Autopilot-apparaten', recht='DeviceManagementServiceConfig.ReadWrite.All')
lijst('m365-intune', 'Printers (Universal Print)', 'print.overzicht', 'printers', '', '', 'printers', recht='Printer.Read.All en de rol Printerbeheerder')

product('m365-beveiliging', 'Beveiliging en tenant', G365, m365=True, dienst='Microsoft 365',
        niet=[('Voorwaardelijke toegang, aanmeldmethoden en tenantinstellingen wijzigen', 'Kan iedereen buitensluiten. De test wijzigt dit nooit.', 'Maak een beleid op Alleen rapporteren, kijk in Entra of het klopt en verwijder het.'),
              ('Tenanthardening toepassen', 'Wijzigt echte beveiligingsinstellingen.', 'Doe eerst alleen de nulmeting en vergelijk die met Secure Score.'),
              ('Gevoeligheidslabels en AI-domeinen blokkeren', 'Gelden meteen voor iedereen.', 'Publiceer een label eerst alleen aan jezelf.'),
              ('Domein toevoegen of verwijderen', 'Raakt e-mail van het domein.', 'Kijk of de DNS-controle in de app klopt met je DNS-beheer.')])
_verbinding('m365-beveiliging')


@lees('m365-beveiliging', 'Secure Score', recht='SecurityEvents.Read.All')
def _(r):
    d = r.roep('ss.list', {'fresh': True})
    if d.get('error'):
        raise ApiFout(str(d['error']))
    velden([d], 'current max')
    velden(rijen(d, 'actions'), 'title') if d.get('actions') and 'title' in d['actions'][0] else None
    return f"Score {d.get('current')} van {d.get('max')}, {len(d.get('actions') or [])} acties."


lijst('m365-beveiliging', 'Gebruikers en MFA', 'cu.users', 'users', 'name', '', 'gebruikers', leeg='let', recht='UserAuthenticationMethod.Read.All en AuditLog.Read.All')
lijst('m365-beveiliging', 'Apparaten en versleuteling', 'cd.devices', 'devices', 'name', '', 'apparaten', recht='Device.Read.All')
lijst('m365-beveiliging', 'Voorwaardelijke toegang', 'ca.list', 'policies', '', '', 'beleidsregels', leeg='let', recht='Policy.Read.All en Entra ID P1')
lijst('m365-beveiliging', 'Aanmeldmethoden', 'auth.methods', 'methods', '', '', 'methoden', leeg='fout', recht='Policy.ReadWrite.AuthenticationMethod')
lijst('m365-beveiliging', 'Domeinen', 'dom.list', 'domains', '', '', 'domeinen', leeg='fout', recht='Domain.Read.All')
lijst('m365-beveiliging', 'Servicestatus', 'health.overview', 'services', '', '', 'diensten', leeg='fout', recht='ServiceHealth.Read.All')
lijst('m365-beveiliging', 'Berichtencentrum', 'health.messages', 'messages', '', '', 'berichten', leeg='let', recht='ServiceMessage.Read.All')


@lees('m365-beveiliging', 'App-registraties en bedrijfstoepassingen', recht='Application.Read.All')
def _(r):
    d = r.roep('apps.list')
    return f"{len(d.get('registrations') or [])} registratie(s), {len(rijen(d, 'enterprise'))} bedrijfstoepassing(en)."


@lees('m365-beveiliging', 'Huisstijl van de aanmeldpagina', recht='OrganizationalBranding.Read.All')
def _(r):
    d = r.roep('brand.get')
    if d.get('error'):
        raise ApiFout(str(d['error']))
    return 'De huisstijl is te lezen.'


@lees('m365-beveiliging', 'Klanten en toegang (GDAP)')
def _(r):
    l = r.staat.klanten or []
    if not l:
        raise LetOp('Het klantenoverzicht is nog niet geladen. Open Microsoft 365 beheer een keer.')
    zonder = [k for k in l if not k.get('access') and not k.get('own')]
    if zonder:
        raise LetOp(f'{len(l)} klanten, waarvan {len(zonder)} zonder werkende toegang.')
    return f'{len(l)} klanten, allemaal met toegang.'


# ================================================================ Autotask
product('autotask', 'Autotask', 'Servicedesk', waar='het interne testticket van de app bij het eigen bedrijf in Autotask',
        maakt=['tijdregels van 15 minuten, checklistregel, interne notitie en een geplande service call op het vaste interne testticket', 'na afloop is alles weg en staat het ticket weer op afgerond'],
        niet=[('Ticket van een klant, klantcontact informeren', 'De klant kan er een e-mail van krijgen.', 'Maak een ticket op het eigen bedrijf en loop het helemaal door.'),
              ('Contracten, diensten en aantallen', 'Contracten zijn niet te verwijderen via de API en tellen mee in de facturatie.', 'Stel een contract samen voor het eigen bedrijf, controleer het in Autotask en zet het op inactief.'),
              ('Projecten, fasen en taken', 'Zijn niet te verwijderen via de API.', 'Maak een intern project met een taak, boek tijd en sluit het project.'),
              ('Producten, bestellingen en voorraad', 'Boekt kosten op een ticket.', 'Zet een product op een intern ticket en haal het er weer af.'),
              ('Facturatie afronden', 'Approve & Post kan niet via de API.', 'Vergelijk de maand in Facturatie met Approve & Post in Autotask.'),
              ('Kansen en offertes', 'Zijn niet te verwijderen via de API.', 'Maak een kans op het eigen bedrijf en zet hem op verloren.')])


@lees('autotask', 'Koppeling', sleutel=VERBINDING)
def _(r):
    d = r.roep('at.status')
    if d.get('error'):
        raise ApiFout(str(d['error']))
    _gekoppeld(d, 'Autotask')
    return 'Gekoppeld.'


@lees('autotask', 'Mag de app alles wat hij nodig heeft', recht='een API-gebruiker met rechten op alle onderdelen')
def _(r):
    from . import h_zelftest as Z
    res: list = []
    Z._autotask_lees(res)
    slecht = [x for x in res if not x['ok']]
    if slecht:
        r.geheugen['at.slecht'] = slecht
        raise ApiFout(f"Bij {len(slecht)} van de {len(res)} onderdelen klopt iets niet: " + '; '.join(f"{x['naam']}: {x['detail']}" for x in slecht[:6]))
    return f'{len(res)} onderdelen gecontroleerd: aanmaken, wijzigen en opvragen mag, en de velden kloppen.'


@lees('autotask', 'Wie ben ik in Autotask', recht='je Microsoft-account gekoppeld aan een medewerker')
def _(r):
    d = r.roep('sd.opties')
    _gekoppeld(d, 'Autotask')
    if not d.get('me'):
        raise ApiFout('Je account is niet aan een Autotask-medewerker gekoppeld (Instellingen > Autotask > Medewerkers).')
    return 'Je account is gekoppeld aan een medewerker.'


lijst('autotask', 'Medewerkers', 'at.medewerkers', 'resources', 'id name', '', 'medewerkers', leeg='fout')
lijst('autotask', 'Statussen en prioriteiten', 'sd.statussen', 'statuses', '', '', 'statussen', leeg='fout')
lijst('autotask', 'Servicedesk (Level 1)', 'sd.queue', 'tickets', 'id number title company status', 'assigned', 'open tickets', {'level': 'l1'}, leeg='let', bewaar='l1', k='l1')
lijst('autotask', 'Escalaties (Level 2)', 'sd.queue', 'tickets', 'id number title status', '', 'open tickets', {'level': 'l2'}, bewaar='l2', k='l2')
lijst('autotask', 'Mijn tickets', 'sd.mijn', 'tickets', 'id number title', '', 'open tickets op jouw naam', bewaar='mijn', k='mijn')


@lees('autotask', 'Een ticket openen', na='l1')
def _(r):
    l = (r.geheugen.get('mijn') or []) + (r.geheugen.get('l1') or []) + (r.geheugen.get('l2') or [])
    if not l:
        raise Overslaan('er is geen open ticket')
    d = r.roep('sd.ticket.detail', {'id': l[0]['id']})
    t = d.get('ticket') if isinstance(d.get('ticket'), dict) else d
    velden([t], 'id number title')
    return 'Ticket met alle gegevens geopend.'


lijst('autotask', 'Bedrijven', 'bd.lijst', 'companies', 'id name', '', 'bedrijven', leeg='fout', k='bedrijven')


@lees('autotask', 'Een bedrijf met contactpersonen en contracten', na='bedrijven')
def _(r):
    from .h_autotask import _klanten
    ids = {int(v['companyId']) for v in (_klanten() or {}).values() if v.get('companyId')}
    b = _eerste(r, 'bd.lijst', lambda x: int(x['id']) in ids) if any(int(x['id']) in ids for x in r.geheugen['bd.lijst']) else _eerste(r, 'bd.lijst')
    d = r.roep('bd.detail', {'id': b['id']})
    n = {k: len(d.get(k) or []) for k in ('contacts', 'contracts', 'tickets') if isinstance(d.get(k), list)}
    if 'contacts' not in n or 'contracts' not in n:
        raise ApiFout('De contactpersonen of contracten ontbreken in het antwoord.')
    return f"{n['contacts']} contactperso(o)n(en), {n['contracts']} contract(en)."


lijst('autotask', 'Projecten', 'pr.overzicht', 'projects', 'id name', '', 'lopende projecten', leeg='let')


@lees('autotask', "To-do's")
def _(r):
    from . import h_todo
    h_todo._STAND['sync'] = time.time()   # de lijst verwerkt anders ook afhandelingen uit e-mail in Autotask: dat laat de test aan de app zelf over
    return f"{len(rijen(r.roep('sd.todo.lijst'), 'mine'))} open to-do's voor jou."



@lees('autotask', 'Mijn timesheet (vandaag)')
def _(r):
    nu = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    d = r.roep('ts.periode', {'from': nu.isoformat(), 'to': (nu + timedelta(days=1)).isoformat()})
    s = next((k for k in ('entries', 'items', 'blocks', 'rows') if isinstance(d.get(k), list)), None)
    if not s:
        raise ApiFout(f"Het antwoord heeft geen tijdregels (wel: {', '.join(sorted(d)[:8])}).")
    return f'{len(d[s])} tijdregel(s) vandaag.'


lijst('autotask', 'Planbare medewerkers (service calls)', 'sc.opties', 'people', 'name mail', '', 'medewerkers', leeg='let')

# ================================================================ IT Glue
product('itglue', 'IT Glue', 'Servicedesk', waar='de eigen Justdata-organisatie in IT Glue, in een map die al bestaat', maakt=['1 document met alleen testtekst'],
        niet=[('Document bij een klant', 'Hoort in het dossier van de klant.', 'Schrijf een document bij een klant, lees het na in IT Glue en archiveer het.'),
              ('Mappen en nieuwe soorten documenten', 'Zijn blijvend voor alle klanten.', 'Maak bij een klant de vaste mappen aan en kijk in IT Glue.'),
              ('Projectdocumentatie en werkinstructies door AI', 'Vraagt een echt project of ticket.', 'Kies een lopend project en druk op Nu bijwerken.')])


@lees('itglue', 'Koppeling', sleutel=VERBINDING)
def _(r):
    d = r.roep('ig.status')
    _gekoppeld(d, 'IT Glue')
    return f"Gekoppeld, {d.get('docs') if not isinstance(d.get('docs'), list) else len(d['docs'])} documenten in de zoekindex."


@lees('itglue', 'Klanten en documenten', sleutel='overzicht')
def _(r):
    d = r.roep('doc.overzicht')
    eind = time.time() + 150
    while d.get('loading') and time.time() < eind and not r.stop.is_set():
        r.meld('De zoekindex wordt opgebouwd...')
        time.sleep(2)
        d = r.roep('doc.overzicht')
    _gekoppeld(d, 'IT Glue')
    l = rijen(d, 'orgs')
    velden(l, 'name')
    r.geheugen['doc.orgs'] = l
    if not d.get('total'):
        raise LetOp(f"{len(l)} klanten, nog geen documenten{' (de index is nog niet klaar)' if d.get('loading') else ''}.")
    return f"{len(l)} klanten, {d.get('total')} documenten."


@lees('itglue', 'Mappen en documenten van de eigen organisatie', na='overzicht')
def _(r):
    from .h_livetest_schrijf import itglue_org
    o = itglue_org(r)
    d = r.roep('doc.klant', {'org': o['name']})
    if d.get('error'):
        raise ApiFout(str(d['error']))
    return f"Te openen, {len(d.get('folders') or d.get('tree') or [])} map(pen)."


# ================================================================ Datto RMM
product('rmm', 'Datto RMM', 'Bewaking', dienst='Datto RMM',
        niet=[('Component uitvoeren, patchen of hernoemen', 'Draait echt op een computer.', 'Voer een onschuldig component uit op je eigen computer en volg de uitkomst.'),
              ('Meekijken', 'Opent een sessie op een computer.', 'Kijk mee op je eigen computer en rond de sessie af op een intern ticket.'),
              ('Site aanmaken of verplaatsen', 'Datto kan sites en apparaten niet verwijderen via de API.', 'Doe dit bij de eerstvolgende nieuwe klant en controleer het in Datto.')])


@lees('rmm', 'Koppeling', sleutel=VERBINDING)
def _(r):
    _gekoppeld(r.roep('rmm.status'), 'Datto RMM')
    return 'Gekoppeld.'


lijst('rmm', 'Apparaten', 'rmm.apparaten', 'devices', 'uid name site', 'lastSeen av patch', 'apparaten', {'all': True, 'fresh': True}, leeg='let', k='apparaten')
lijst('rmm', 'Sites', 'rmm.sites', 'sites', 'uid name', '', 'sites', leeg='let')
lijst('rmm', 'Componenten', 'rmm.componenten.lijst', 'components', 'uid name', '', 'componenten', leeg='let')
lijst('rmm', 'Open meldingen', 'rmm.alerts', 'alerts', '', '', 'meldingen')


@lees('rmm', 'Software en patchbeleid van een computer', na='apparaten')
def _(r):
    x = _eerste(r, 'rmm.apparaten', lambda d: d.get('online')) if any(d.get('online') for d in r.geheugen['rmm.apparaten']) else _eerste(r, 'rmm.apparaten')
    s = rijen(r.roep('rmm.software', {'uid': x['uid']}), 'software')
    p = r.roep('rmm.patch.beleid', {'uid': x['uid']})
    if p.get('error'):
        raise LetOp(f"{len(s)} programma's, maar het patchbeleid is niet te lezen: {p['error']}")
    return f"{len(s)} programma's, {len(p.get('policies') or [])} patchbeleid."


# ================================================================ Datto EDR
product('edr', 'Datto EDR', 'Bewaking', dienst='Datto EDR',
        niet=[('Computer isoleren', 'Haalt een computer van het netwerk.', 'Isoleer een eigen testcomputer en hef het daarna op.'),
              ('Melding afhandelen', 'Verdwijnt ook voor collega\'s.', 'Handel een melding van je eigen computer af en kijk in Datto EDR.'),
              ('Agent of policy verwijderen', 'De computer is dan onbeschermd.', 'Doe dit alleen bij een computer die echt weg is.')])


@lees('edr', 'Koppeling', sleutel=VERBINDING)
def _(r):
    _gekoppeld(r.roep('edr.status'), 'Datto EDR')
    return 'Gekoppeld.'


lijst('edr', 'Meldingen', 'edr.alerts', 'alerts', 'id name severity', 'hostname', 'open meldingen')
lijst('edr', 'Computers', 'edr.apparaten', 'devices', 'id hostname', 'klant', 'computers', {'fresh': True}, leeg='let', k='apparaten')
lijst('edr', 'Policies', 'edr.beleid.lijst', 'policies', 'id name', '', 'policies', leeg='let')


@lees('edr', 'Een computer openen', na='apparaten')
def _(r):
    d = r.roep('edr.apparaat', {'hostname': _eerste(r, 'edr.apparaten')['hostname']})
    if d.get('error'):
        raise ApiFout(str(d['error']))
    return 'Gegevens en meldingen van de computer zijn te lezen.'


# ================================================================ Back-up en netwerk
product('backup', 'Back-up en UniFi', 'Bewaking', dienst='Datto back-up',
        niet=[('Herstellen van bestanden of servers', 'Overschrijft echte gegevens.', 'Herstel een bestand van jezelf naar een nieuwe map.'),
              ('SaaS-beleid en beveiliging aan- of uitzetten', 'Dan kan een klant zonder back-up zitten.', 'Bekijk het voorstel bij een klant en vergelijk het met het Datto-portaal.'),
              ('Afvinken', 'Telt als echte dagcontrole.', 'Vink morgen de echte controle af en kijk of een collega hem ziet.')])


@lees('backup', 'Koppelingen', sleutel=VERBINDING)
def _(r):
    l = rijen(r.roep('bk.keys.status'), 'sources')
    aan = [x for x in l if x.get('set')]
    if not aan:
        raise Overslaan('er is geen back-updienst gekoppeld in Instellingen')
    return f'{len(aan)} van de {len(l)} back-updiensten gekoppeld.'


@lees('backup', 'Overzicht (BCDR, Endpoint, SaaS, Unitrends)', sleutel='overzicht')
def _(r):
    d = _wacht(r, 'bk.overzicht', {'fresh': True})
    l = rijen(d, 'customers')
    r.geheugen['bk'] = [i for k in l for i in k.get('items') or []]
    bron = d.get('progress') or {}
    tekst = f"{len(l)} klanten, {len(r.geheugen['bk'])} back-ups uit {len(bron)} bron(nen)."
    if d.get('errors'):
        raise ApiFout(f"{tekst} Niet te lezen: " + '; '.join(f'{k}: {v}' for k, v in d['errors'].items()))
    velden(r.geheugen['bk'], 'name status source', 'last') if r.geheugen['bk'] else None
    return tekst


@lees('backup', 'SaaS-back-up per gebruiker', na='overzicht')
def _(r):
    x = next((i for i in r.geheugen.get('bk') or [] if i.get('saasId') or i.get('sid')), None)
    if not x:
        raise Overslaan('er is geen klant met Datto SaaS Protection in het overzicht')
    d = r.roep('bk.saas.seats', {'id': x.get('saasId') or x.get('sid')})
    s = next((k for k in ('seats', 'items') if isinstance(d.get(k), list)), None)
    if not s:
        raise ApiFout('Het antwoord heeft geen onderdelen.')
    return f'{len(d[s])} beveiligde onderdelen.'


@lees('backup', 'SaaS-beveiligingsbeleid')
def _(r):
    d = r.roep('bk.saasbeleid.overzicht')
    l = next((v for v in d.values() if isinstance(v, list)), None)
    if l is None:
        raise ApiFout('Het antwoord heeft geen klanten.')
    return f'{len(l)} klant(en) met SaaS-back-up.'


lijst('backup', 'Afgevinkte controles', 'bk.controles', 'checks', '', '', 'controles in 45 dagen')


@lees('backup', 'UniFi-netwerken')
def _(r):
    _gekoppeld(r.roep('un.status'), 'UniFi')
    l = rijen(r.roep('un.overzicht', {'fresh': True}), 'customers')
    return f'{len(l)} klant(en) met een netwerk.'


# ================================================================ INKY
product('inky', 'INKY', 'Bewaking', dienst='INKY',
        niet=[('Adres toestaan of blokkeren', 'Geldt meteen voor de e-mail van een klant.', 'Blokkeer een eigen privéadres bij de eigen omgeving en haal het weer weg.'),
              ('Gemelde e-mail afhandelen', 'De melder krijgt bericht.', 'Meld zelf een e-mail en handel die af.')])


@lees('inky', 'Koppeling en rechten', sleutel=VERBINDING)
def _(r):
    d = r.roep('ik.status', {'details': True, 'fresh': True})
    _gekoppeld(d, 'INKY')
    if d.get('error'):
        raise ApiFout(str(d['error']))
    if d.get('missing'):
        raise LetOp(f"Gekoppeld, maar de sleutel mist {len(d['missing'])} recht(en).")
    return 'Gekoppeld, de sleutel heeft alle rechten.'


lijst('inky', 'Klanten', 'ik.teams', 'teams', 'id name', '', 'klanten', leeg='let', k='teams')


@lees('inky', 'Overzicht per klant')
def _(r):
    d = _wacht(r, 'ik.overzicht')
    if d.get('error'):
        raise ApiFout(str(d['error']))
    return f"{len(d.get('teams') or [])} klant(en) met cijfers."


lijst('inky', 'Gemelde e-mails', 'ik.gemeld', 'records', '', '', 'gemelde e-mails')
lijst('inky', 'Berichten zoeken', 'ik.berichten', 'messages', '', '', 'berichten', lambda r: {'teamId': _eerste(r, 'ik.teams')['id']}, na='teams', leeg='let')
lijst('inky', 'Toegestaan en geblokkeerd', 'ik.lijst', 'entries', '', '', 'regels', {'list': 'block'})
lijst('inky', 'Beschermde namen', 'ik.vips', 'vips', '', '', 'beschermde namen')

# ================================================================ SIEM / SaaS Alerts / RocketCyber
product('siem', 'SIEM, SaaS Alerts en SOC', 'Bewaking', dienst='Kaseya SIEM',
        niet=[('Melding afhandelen of onderdrukken', 'Verbergt het ook voor collega\'s.', 'Log zelf in vanaf een ander land via OpenVPN en volg de melding.'),
              ('Automatische reactie (respons)', 'Kan een account van een klant blokkeren.', 'Probeer het alleen met een eigen testaccount.')])


@lees('siem', 'Koppeling', sleutel=VERBINDING)
def _(r):
    d = r.roep('siem.status')
    _gekoppeld(d, 'SIEM of SaaS Alerts')
    p = d.get('platforms') or {}
    return f"{sum(1 for x in p.values() if x.get('configured'))} van de {len(p)} platforms gekoppeld."


lijst('siem', 'Klanten', 'siem.klanten', 'customers', 'name', '', 'klanten', {'fresh': True}, leeg='let')
lijst('siem', 'Meldingen (7 dagen)', 'siem.meldingen', 'events', '', '', 'meldingen', {'days': 7, 'fresh': True})
lijst('siem', 'SOC-incidenten (RocketCyber)', 'siem.soc', 'incidents', '', '', 'open incidenten', {'fresh': True})
lijst('siem', 'SOC-agents', 'siem.soc.agents', 'agents', '', '', 'agents')
lijst('siem', 'Fortify per klant', 'siem.fortify.overzicht', 'customers', '', '', 'klanten')

# ================================================================ Dark Web ID en BullPhish
product('darkweb', 'Dark Web ID en BullPhish', 'Bewaking', dienst='Dark Web ID',
        niet=[('Lek opvolgen bij een klant', 'De gebruiker krijgt bericht.', 'Volg het eerstvolgende echte lek via de app op.'),
              ('Phishingcampagne', 'Stuurt e-mail aan medewerkers van een klant.', 'Start een campagne in BullPhish met alleen je eigen adres en lees daarna het rapport in.')])


@lees('darkweb', 'Koppeling Dark Web ID', sleutel=VERBINDING)
def _(r):
    d = r.roep('dw.status')
    if d.get('problem'):
        raise ApiFout(str(d['problem']))
    if d.get('autotask') is False:
        raise Overslaan('Autotask is niet gekoppeld (de lekken komen als ticket binnen)')
    return 'Gekoppeld via de tickets in Autotask.'


@lees('darkweb', 'Lekken herkennen in tickets (90 dagen)')
def _(r):
    d = r.roep('dw.test')
    if not d.get('found'):
        raise LetOp('Geen lekken gevonden in 90 dagen. Kijk of Dark Web ID tickets aanmaakt in Autotask.')
    if d.get('structured', 0) < d['found']:
        raise LetOp(f"{d['found']} gevonden, waarvan {d['found'] - d.get('structured', 0)} met een andere opbouw.")
    return f"{d['found']} gevonden bij {d.get('companies')} bedrijven, allemaal goed gelezen."


lijst('darkweb', 'Overzicht van lekken', 'dw.lijst', 'leaks', '', '', 'lekken')


@lees('darkweb', 'BullPhish-rapporten')
def _(r):
    d = r.roep('bp.status')
    _gekoppeld(d, 'BullPhish')
    t = r.roep('bp.test')
    if not t.get('reports'):
        raise LetOp('De mailbox is te lezen, maar er staan nog geen rapporten in.')
    return f"{t['reports']} rapport(en) van {t.get('customers')} klant(en)."


# ================================================================ EasyDMARC
product('dmarc', 'EasyDMARC', 'Bewaking', dienst='EasyDMARC',
        niet=[('Domein toevoegen of DNS wijzigen', 'Raakt de e-mail van een klant.', 'Vergelijk de stand van een domein in de app met EasyDMARC.')])


@lees('dmarc', 'Koppeling', sleutel=VERBINDING)
def _(r):
    _gekoppeld(r.roep('dm.status'), 'EasyDMARC')
    return 'Gekoppeld.'


@lees('dmarc', 'Domeinen met rapporten', sleutel='overzicht')
def _(r):
    d = _wacht(r, 'dm.overzicht', {'fresh': True})
    l = rijen(d, 'orgs')
    dom = [x for o in l for x in o.get('domains') or []]
    r.geheugen['dm'] = dom
    if not dom:
        raise LetOp('Verbonden, maar er zijn geen domeinen gevonden.')
    velden(dom, 'domain', 'volume')
    tekst = f'{len(l)} klanten, {len(dom)} domeinen.'
    if d.get('error'):
        raise LetOp(f"{tekst} De dienst meldde ook: {d['error']}")
    return tekst


@lees('dmarc', 'Afzenders van een domein', na='overzicht')
def _(r):
    x = max(r.geheugen.get('dm') or [], key=lambda d: d.get('volume') or 0, default=None)
    if not x:
        raise Overslaan('er is geen domein')
    d = r.roep('dm.afzenders', {'domain': x['domain']})
    if d.get('error'):
        raise ApiFout(str(d['error']))
    l = next((v for v in d.values() if isinstance(v, list)), None)
    if l is None:
        raise ApiFout('Het antwoord heeft geen afzenders.')
    return f'{len(l)} afzender(s).'


# ================================================================ Pax8
product('pax8', 'Pax8', 'Commercieel', dienst='Pax8',
        niet=[('Licentie bestellen, wijzigen of opzeggen', 'Kost geld en is vaak niet terug te draaien.', 'Bestel de eerstvolgende echte licentie via de app en controleer hem in Pax8.'),
              ('Prijzen en diensten naar Autotask', 'Werkt de prijzen van alle klanten bij.', 'Kijk bij een product of de prijs gelijk is aan Pax8 en werk alleen dat product bij.')])


@lees('pax8', 'Koppeling', sleutel=VERBINDING)
def _(r):
    _gekoppeld(r.roep('px.status'), 'Pax8')
    return 'Gekoppeld.'


lijst('pax8', 'Producten zoeken', 'px.producten', 'products', 'id name', 'vendor sku', 'producten', {'q': 'Microsoft 365 Business Premium'}, leeg='let')
lijst('pax8', 'Producten die we afnemen, met prijzen', 'px.licenties', 'products', 'name', '', 'producten', leeg='let')
lijst('pax8', 'Klanten', 'px.inkoop.klanten', 'customers', 'name', '', 'klanten', leeg='let', k='klanten')
lijst('pax8', 'Abonnementen van een klant', 'px.inkoop.abonnementen', 'subscriptions', '', '', 'abonnementen', lambda r: {'companyId': _pax8_klant(r)}, na='klanten')
lijst('pax8', 'Bestellingen via de app', 'px.inkoop.bestellingen', 'orders', '', '', 'bestellingen')


def _pax8_klant(r):
    k = _eerste(r, 'px.inkoop.klanten', lambda x: x.get('companyId') is not None) if any(x.get('companyId') is not None for x in r.geheugen['px.inkoop.klanten']) else _eerste(r, 'px.inkoop.klanten')
    return k.get('companyId') if k.get('companyId') is not None else k.get('id')


# ================================================================ E-mail, agenda en opslag
product('mail', 'E-mail en agenda van de app', 'App zelf', dienst='Microsoft (e-mail en agenda)', waar='je eigen postvak en je eigen agenda',
        maakt=['1 proefmail aan jezelf', '1 afspraak in je eigen agenda, morgen, die weer verdwijnt'],
        niet=[('E-mail aan klanten, offertes en herinneringen', 'De test mailt alleen jezelf.', 'Maak een ticket op het eigen bedrijf met jezelf als contactpersoon en informeer die.'),
              ('Afspraak bij een collega of met de klant als genodigde', 'De ander krijgt een uitnodiging.', 'Plan een service call bij een collega die ervan weet.')])


@lees('mail', 'Rechten voor e-mail en agenda', sleutel=VERBINDING, recht='Mail.Send en Calendars.ReadWrite op de app-registratie')
def _(r):
    d = r.roep('app.mail.status')
    if d.get('error'):
        raise ApiFout(str(d['error']))
    mist = [n for k, n in (('mail', 'e-mail versturen'), ('calendar', 'agenda')) if not d.get(k)]
    if len(mist) == 2:
        raise Overslaan('e-mail en agenda zijn nog niet ingericht (Instellingen > E-mail en agenda)')
    if mist:
        raise LetOp(f"Het recht voor {mist[0]} ontbreekt. Regel dit in Instellingen > E-mail en agenda.")
    return 'De app mag e-mail versturen en agenda\'s bijwerken' + ('.' if d.get('mailRead') else ', maar nog geen postvak lezen (nodig voor BullPhish).')


@lees('mail', 'Adressen voor meldingen')
def _(r):
    d = r.roep('mail.instellingen')
    mist = [n for k, n in (('bestelTo', 'bestelmeldingen'), ('klantCc', 'kopie aan de servicedesk')) if not d.get(k)]
    if mist:
        raise LetOp(f"Niet ingevuld: {' en '.join(mist)}.")
    return 'Alle adressen zijn ingevuld.'


@lees('mail', 'Agenda\'s van medewerkers')
def _(r):
    d = r.roep('sc.agenda')
    l = rijen(d, 'people')
    zonder = [x for x in l if not x.get('mail')]
    if zonder:
        raise LetOp(f'{len(zonder)} van de {len(l)} medewerkers hebben geen adres voor de agenda.')
    return f'{len(l)} medewerkers met een agenda-adres.'


product('opslag', 'Gedeelde opslag', 'App zelf', dienst='de gedeelde opslag (SharePoint)', waar='de verborgen lijst op de Justdata-site waar de app zijn instellingen bewaart',
        maakt=['1 proefregel in de gedeelde lijst'],
        niet=[('Toegang van een collega', 'De test werkt met jouw account.', 'Laat een collega inloggen en kijk of de tickets en back-ups verschijnen.')])


@lees('opslag', 'Lijsten en toegang voor collega\'s', sleutel=VERBINDING)
def _(r):
    d = r.roep('toegang.status')
    l = rijen(d, 'lists')
    if d.get('errors'):
        raise ApiFout(str(d['errors'])[:400])
    slecht = [x for x in l if not x.get('ok')]
    if slecht:
        raise LetOp(f"Bij {len(slecht)} van de {len(l)} lijsten klopt de toegang voor collega's niet. Regel dit in Instellingen > Autotask > Toegang voor collega's.")
    return f'{len(l)} lijsten, collega\'s hebben toegang.'


@lees('opslag', 'Gedeelde instellingen vers lezen')
def _(r):
    from .h_backup import GEDEELD
    GEDEELD.lees_raw('autotask-instellingen', 0)
    if GEDEELD.fout:
        raise ApiFout(GEDEELD.fout)
    return 'De gedeelde instellingen zijn te lezen.'


@lees('opslag', 'Automatiseringen')
def _(r):
    d = r.roep('auto.lijst')
    n = len(rijen(d, 'processes'))
    if 'sharepoint' not in str(d.get('storage') or '').lower():
        raise LetOp(f'{n} automatisering(en), maar ze staan alleen op deze computer en niet in SharePoint.')
    return f'{n} automatisering(en), gedeeld in SharePoint.'
