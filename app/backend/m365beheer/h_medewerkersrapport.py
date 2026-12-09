"""Rapport 'Actieve medewerkers' voor de klant (Gebruikers beheren > Rapport actieve medewerkers).

Actieve accounts (aan, geen gast) met een betaalde licentie. Accounts die waarschijnlijk geen medewerker zijn
(scanner, servicepostvak, beheerder, gedeeld postvak met licentie, lang niet aangemeld) worden voorgesteld om weg te laten;
de beheerder past de lijst aan voordat het rapport (PDF) of de Excel/CSV naar de klant gaat. De keuze wordt per klant
gedeeld bewaard ('medewerkersrapport' in GEDEELD), zodat het volgende rapport dezelfde accounts weglaat.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone

from . import common as C
from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger(__name__)

# Woorden in naam of adres die op een functie-/systeemaccount wijzen (geen persoon)
_SYSTEEM = re.compile(r'(?i)\b(scan(ner)?s?|scan2mail|printer|print|copier|mfp|kopieer|noreply|no-reply|donotreply|service|svc|admin(istrator)?|beheer|'
                      r'test|demo|info|algemeen|receptie|balie|mailbox|catchall|catch-all|postmaster|helpdesk|support|sales|inkoop|verkoop|'
                      r'administratie|boekhouding|crediteuren|debiteuren|facturen|factuur|betalingen|secretariaat|planning|vacatures?|bureau\w*|'
                      r'personeelszaken|teams?room|vergader(ruimte|zaal)?|room|ruimte|kantoor|sync|backup|api|bot|alert|monitor|shared)\b')
ONGEBRUIKT_DAGEN = 90


def _datum(s) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace('Z', '+00:00'))
    except ValueError:
        return None


def _ophalen(c: Ctx) -> tuple[list[dict], bool]:
    basis = ('/users?$filter=accountEnabled eq true&$count=true&$top=999'
             '&$select=id,displayName,givenName,surname,userPrincipalName,mail,jobTitle,department,officeLocation,assignedLicenses,userType,createdDateTime')
    try:
        return c.g.all(basis + ',signInActivity'), True
    except ApiFout as e:
        if e.status not in (400, 403):
            raise
        return c.g.all(basis), False   # zonder Entra ID P1 of aanmeldrechten: zonder laatste aanmelding


def _opslag_lezen(vers: bool = False) -> dict:
    try:
        from .h_backup import GEDEELD
        w = GEDEELD.lees_raw('medewerkersrapport', 0 if vers else 60)
        return json.loads(w) if w else {}
    except Exception as e:  # noqa: BLE001 - zonder Justdata-login of SharePoint: dan alleen de voorstellen
        if vers:
            raise
        log.info('Medewerkersrapport: keuze niet te lezen (%s)', e)
        return {}


def _skus(c: Ctx) -> list[dict]:
    return C.licenties(c)


def _gedeeld(c: Ctx) -> list[dict]:
    return C.gedeeld_lijst(c)


@api('mw.rapport')
def mw_rapport(c: Ctx, b: dict) -> dict:
    """Kandidaten voor het rapport met voorstel (in/uit) en de bewaarde keuze van deze klant."""
    skus = {s['id']: s for s in _skus(c)}
    gebruikers, aanmeld = _ophalen(c)
    gedeeld = set()
    try:
        gedeeld = {m['mail'].lower() for m in _gedeeld(c) if m.get('mail')}
    except Exception as e:  # noqa: BLE001 - Exchange niet beschikbaar: alleen de naamcontrole
        log.info('Medewerkersrapport: gedeelde postvakken niet op te halen (%s)', e)
    keuze = _opslag_lezen().get(c.t.id) or {}
    uit, aan = set(keuze.get('uit') or []), set(keuze.get('aan') or [])
    nu = datetime.now(timezone.utc)
    rijen = []
    for u in gebruikers:
        if u.get('userType') == 'Guest' or not u.get('userPrincipalName') or u.get('accountEnabled') is False:
            continue
        lic = [skus[x['skuId']] for x in u.get('assignedLicenses') or [] if x.get('skuId') in skus]
        betaald = [s['name'] for s in lic if s.get('kind') != 'gratis']
        if not betaald:
            continue
        mail = (u.get('mail') or u['userPrincipalName']).lower()
        sa = u.get('signInActivity') or {}
        data = [d for d in (_datum(sa.get(k)) for k in ('lastSignInDateTime', 'lastNonInteractiveSignInDateTime', 'lastSuccessfulSignInDateTime')) if d]
        laatst = max(data) if data else None
        aangemaakt = _datum(u.get('createdDateTime'))
        redenen = []
        if mail in gedeeld:
            redenen.append('gedeeld postvak met licentie')
        naam = u.get('displayName') or ''
        if _SYSTEEM.search(naam) or _SYSTEEM.search(mail.split('@')[0].replace('.', ' ').replace('_', ' ')):
            redenen.append('naam lijkt op een functie- of systeemaccount')
        if '#EXT#' in u['userPrincipalName'] or '.onmicrosoft.com' in mail and not u.get('givenName') and not u.get('surname'):
            redenen.append('geen voor- en achternaam, alleen onmicrosoft-adres')
        if aanmeld and not (aangemaakt and (nu - aangemaakt).days < ONGEBRUIKT_DAGEN):
            if not laatst:
                redenen.append('nooit aangemeld')
            elif (nu - laatst).days > ONGEBRUIKT_DAGEN:
                redenen.append(f'{(nu - laatst).days} dagen niet aangemeld')
        voorstel = not redenen
        mee = False if u['id'] in uit else True if u['id'] in aan else voorstel
        rijen.append({'id': u['id'], 'name': naam, 'given': u.get('givenName') or '', 'surname': u.get('surname') or '', 'upn': u['userPrincipalName'],
                      'mail': u.get('mail') or '', 'title': u.get('jobTitle') or '', 'dept': u.get('department') or '',
                      'office': u.get('officeLocation') or '', 'licenses': betaald,
                      'lastSignIn': laatst.isoformat() if laatst else None, 'reasons': redenen, 'suggest': voorstel,
                      'include': mee, 'saved': u['id'] in uit or u['id'] in aan})
    rijen.sort(key=lambda r: r['name'].lower())
    return {'rows': rijen, 'signIn': aanmeld, 'company': c.t.naam, 'domain': getattr(c.t, 'standaard_domein', '') or ''}


@api('mw.keuze')
def mw_keuze(c: Ctx, b: dict) -> dict:
    """Bewaar per klant welke accounts afwijkend van het voorstel wel/niet meegaan (gedeeld met collega's)."""
    from .h_backup import GEDEELD
    try:
        alles = _opslag_lezen(vers=True)
    except Exception as e:  # noqa: BLE001
        raise ApiFout(f'De keuze kon niet gedeeld bewaard worden ({e}); het rapport werkt wel.') from e
    alles[c.t.id] = {'uit': sorted(set(b.get('exclude') or [])), 'aan': sorted(set(b.get('include') or [])),
                     'at': datetime.now().isoformat(timespec='seconds')}
    GEDEELD.schrijf_raw('medewerkersrapport', json.dumps(alles))
    return {'ok': True}


@api('mw.pdf')
def mw_pdf(c: Ctx, b: dict) -> dict:
    from .h_medewerkersrapport_pdf import maak_pdf
    from .h_rapport import _openen
    from pathlib import Path
    rijen = [r for r in (b.get('rows') or []) if isinstance(r, dict)]
    if not rijen:
        raise ApiFout('Er staan geen medewerkers in het rapport.')
    kol = b.get('columns') or {}
    klant = str(b.get('company') or c.t.naam)
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    veilig = re.sub(r'[^\w\- ]+', '', klant).strip().replace(' ', '-') or 'klant'
    pad = map_ / f'Actieve-medewerkers-{veilig}-{datetime.now():%Y-%m-%d}.pdf'
    n = 2
    while pad.exists():
        pad = map_ / f'Actieve-medewerkers-{veilig}-{datetime.now():%Y-%m-%d}-{n}.pdf'
        n += 1
    pad.write_bytes(maak_pdf(klant, rijen, kol, str(b.get('note') or '').strip()))
    c.L(f'Rapport actieve medewerkers opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad)}
