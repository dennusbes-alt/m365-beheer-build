"""App-beheer: wie mag de gedeelde koppelingen (API-sleutels van Datto, Unitrends en Autotask) en de Autotask-instellingen wijzigen.

Alleen de app-beheerder. Het e-mailadres staat hier niet leesbaar (de code gaat ook naar de openbare bouwrepository),
alleen de SHA-256 van het adres in kleine letters. Een beheerder toevoegen: hashlib.sha256(b'naam@justdata.nl').hexdigest().
"""
from __future__ import annotations

import hashlib
from types import SimpleNamespace

from .clients import ApiFout
from .context import Ctx, api

try:
    from .appid import PARTNER_TENANT
except ImportError:   # pragma: no cover
    PARTNER_TENANT = ''

# Koppelingen die alleen voor Justdata zijn (Datto, Unitrends/UniView, Autotask, EasyDMARC en de afvinklijst):
# alleen bruikbaar als de ingelogde Microsoft-account thuishoort in de Justdata-tenant.
JUSTDATA_ACTIES = ('lt.', 'tv.', 'afw.', 'ctl.', 'kwc.', 'dc.', 'bk.', 'at.', 'dm.', 'mg.', 'sd.', 'ig.', 'adv.', 'fa.', 'ts.', 'sa.', 'pr.', 'rmm.', 'vr.', 'sc.', 'kennis.', 'doc.', 'lijst.', 'mail.', 'lic.', 'meld.', 'omg.', 'tl.', 'app.mail.', 'bd.', 'dash.', 'kd.', 'edr.', 'un.', 'siem.', 'dw.', 'bp.', 'px.', 'ks.', 'sla.', 'ik.', 'con.', 'tel.', 'tg.', 'mark.', 'toegang.', 'abo.', 'cap.', 'oa.', 'koppel.', 'zk.', 'pf.', 'wu.', 'dt.', 'ob.', 'ak.', 'wm.', 'bl.', 'po.')
JUSTDATA_MELDING = ('Back-up, e-mailbeveiliging en Autotask zijn alleen beschikbaar als je inlogt met een Justdata-account.')


def is_justdata(staat) -> bool:
    """Ingelogd met een account uit de Justdata-tenant. De tenant komt uit het door Microsoft ondertekende
    id-token (claim tid, gecontroleerd door MSAL); gasten van andere organisaties hebben een andere tid."""
    try:
        a = staat.auth
        return bool(PARTNER_TENANT) and bool(a.ingelogd) and str(a.home_tenant or '').lower() == PARTNER_TENANT.lower()
    except Exception:  # noqa: BLE001
        return False


def eis_justdata(staat) -> None:
    if not is_justdata(staat):
        raise ApiFout(JUSTDATA_MELDING, 403)

BEHEERDERS = {
    '62b36bcb8a45b1bbb8bcadef2283a06babcbfd2d59a13b83648aa503bbdef002',
}


def is_beheerder(staat) -> bool:
    """Instellingen en alle koppelingen (startscherm > Instellingen): sinds v2.48 de vier van DIRECTIE (DIRECTIE staat hieronder)."""
    if not is_justdata(staat):
        return False
    try:
        mail = str((staat.auth.account or {}).get('username') or '').strip().lower()
    except Exception:  # noqa: BLE001
        return False
    return bool(mail) and hashlib.sha256(mail.encode('utf-8')).hexdigest() in DIRECTIE


# Directie: alleen deze logins zien het tabblad Management (alle mg.-acties). Ook hier alleen SHA-256 van het adres.
DIRECTIE = BEHEERDERS | {
    'c36616a4d9ecec6997ff24c28829bfa31fc5518ceec0960e8904f75ac4a2fdba',
    'ae1f674dd99920105154e4c37a53c88cc35f639ab53d7f0c263396afab0e49a7',
    'b9ffabb8f0405dc58fb97ac8528e221baa343b85c169fcd9572ac620609c7be6',
    '796b8f3e48074401fe6382decd222a1b6a525d60893408a1561e33c30b2bf417',   # v2.93.8: overal toegang (uitwerking schoolopdracht)
}
DIRECTIE_MELDING = 'Management is alleen beschikbaar voor de directie.'


def is_directie(staat) -> bool:
    if not is_justdata(staat):
        return False
    try:
        mail = str((staat.auth.account or {}).get('username') or '').strip().lower()
    except Exception:  # noqa: BLE001
        return False
    return bool(mail) and hashlib.sha256(mail.encode('utf-8')).hexdigest() in DIRECTIE


def _mail_hash(staat) -> str:
    try:
        mail = str((staat.auth.account or {}).get('username') or '').strip().lower()
    except Exception:  # noqa: BLE001
        return ''
    return hashlib.sha256(mail.encode('utf-8')).hexdigest() if mail else ''


# v2.129.0: account voor het scherm in de zaak (tv): ziet alleen het schermdashboard (h_scherm) en kan verder niets, ook niet via de API.
SCHERM = {'c7a204bd4b7cd1619a54d80ad77bbf4f237ce30f406f46535d9ef192e7a1a9d8'}
SCHERM_ACTIES = ('tv.', 'auth.', 'update.')
SCHERM_MELDING = 'Dit account toont alleen het dashboard op het scherm.'


def is_scherm(staat) -> bool:
    return _mail_hash(staat) in SCHERM


# Facturatie (uren buiten full-service-contracten goedkeuren, factuurspecificatie, verwerkt in Exact): app-beheerder + één directielid.
FACTURATIE = DIRECTIE   # v2.45: de vier van DIRECTIE hebben Sales, Management, Facturatie en Autotask; de rest alle andere onderdelen
FACTURATIE_MELDING = 'Facturatie is alleen beschikbaar voor de mensen die de facturen goedkeuren.'
ROL_ONZEKER_MELDING = 'Je rechten konden nog niet worden opgehaald (de verbinding met SharePoint hapert). Probeer het over een halve minuut opnieuw.'


def is_administratie(staat) -> bool:
    """De administratie (declaraties afhandelen, Facturatie); e-mailadres(sen) in GEDEELD 'declaratie-instellingen'."""
    try:
        from .h_declaratie import is_administratie as _adm
        return _adm(staat)
    except Exception:  # noqa: BLE001
        return False


def rol_onzeker(staat) -> bool:
    """v2.169.3: Justdata-login buiten de directie, en de gedeelde instelling (wie is de administratie) is nog niet gelezen: de rol is dan
    onbekend, niet 'geen toegang'. De interface vraagt app.rol opnieuw tot dit False is."""
    if not is_justdata(staat) or is_directie(staat) or is_scherm(staat) or is_administratie(staat):
        return False
    try:
        from .h_declaratie import administratie_bekend
        return not administratie_bekend()
    except Exception:  # noqa: BLE001
        return True


def alleen_administratie(staat) -> bool:
    """v2.125.1: de administratie zonder eigen Autotask-account (en geen directie): geen tijdregistratie, Autotask-handelingen namens
    de directie (`h_autotask.ik_namens`), in de app altijd op haar eigen naam."""
    return is_justdata(staat) and is_administratie(staat) and not is_directie(staat)


def is_voorraadbeheer(staat) -> bool:
    """Producten, prijzen, pakbonnen en bestellingen beheren: sales/directie en de administratie."""
    return is_sales(staat) or (is_justdata(staat) and is_administratie(staat))


def is_facturatie(staat) -> bool:
    return is_justdata(staat) and (_mail_hash(staat) in FACTURATIE or is_administratie(staat))


# Sales: kansen invoeren en definitief maken (één directielid); inzien ook voor de app-beheerder, die er een project van maakt.
SALES_INVOEREN = {'c36616a4d9ecec6997ff24c28829bfa31fc5518ceec0960e8904f75ac4a2fdba'}
SALES_INZIEN = DIRECTIE
BESTELLERS = SALES_INVOEREN | BEHEERDERS   # krijgen de melding dat er iets besteld moet worden
SALES_MELDING = 'Sales is alleen beschikbaar voor wie kansen invoert of er projecten van maakt.'


def is_sales(staat) -> bool:
    return is_justdata(staat) and _mail_hash(staat) in SALES_INZIEN


def is_verkoper(staat) -> bool:
    """v2.123.10: de verkoper zelf (SALES_INVOEREN). Offertes en sales-stappen staan altijd op zijn naam ('aan jou', meldingen, Mijn dag);
    de rest van de directie mag wel ingrijpen (is_sales), maar krijgt die stappen niet als eigen actie."""
    return is_justdata(staat) and _mail_hash(staat) in SALES_INVOEREN


def mag_sales_invoeren(staat) -> bool:
    return is_sales(staat)


def is_besteller(staat) -> bool:
    return is_justdata(staat) and _mail_hash(staat) in BESTELLERS


# Pax8-inkoop (v2.122): bestellen, wijzigen en opzeggen in Pax8 vanuit de app. Vier vaste personen (geen namen in de code).
PAX8_INKOOP = {
    '62b36bcb8a45b1bbb8bcadef2283a06babcbfd2d59a13b83648aa503bbdef002',
    'c36616a4d9ecec6997ff24c28829bfa31fc5518ceec0960e8904f75ac4a2fdba',
    'b9ffabb8f0405dc58fb97ac8528e221baa343b85c169fcd9572ac620609c7be6',
    'ae1f674dd99920105154e4c37a53c88cc35f639ab53d7f0c263396afab0e49a7',
}
PAX8_INKOOP_MELDING = 'Bestellen in Pax8 is alleen voor de mensen die de inkoop doen.'


def is_pax8_inkoop(staat) -> bool:
    return is_justdata(staat) and _mail_hash(staat) in PAX8_INKOOP


# v2.170: de Microsoft 365-omgeving van Justdata zelf is alleen voor de vier globale beheerders. Alle andere klanten blijven voor iedereen.
# De afdwinging zit in context.Tenant (elke opening van een klant) en Ctx.t (elk gebruik ervan), dus geldt ook voor bulk, automatisering en baselines.
EIGEN_M365 = PAX8_INKOOP
EIGEN_M365_MELDING = 'De Microsoft 365-omgeving van Justdata zelf is alleen voor de vier beheerders. Bij alle andere klanten kun je gewoon werken.'


def mag_klant(auth, tid) -> bool:
    """Mag deze login Microsoft 365 van deze klant beheren? Alleen de eigen Justdata-tenant is beperkt."""
    if not PARTNER_TENANT or str(tid or '').strip().lower() != PARTNER_TENANT.lower():
        return True
    s = SimpleNamespace(auth=auth)
    return is_justdata(s) and _mail_hash(s) in EIGEN_M365


def mag_eigen_m365(staat) -> bool:
    return bool(PARTNER_TENANT) and mag_klant(staat.auth, PARTNER_TENANT)


def eis_autotask(c: Ctx) -> None:
    """Tabblad Autotask (instellingen, medewerkers, sleutels): de vier van DIRECTIE. Andere koppelingen blijven van de app-beheerder."""
    if not is_directie(c.staat):
        raise ApiFout('Het onderdeel Autotask is alleen beschikbaar voor de directie.')


def eis_beheerder(c: Ctx) -> None:
    if not is_beheerder(c.staat):
        raise ApiFout('Instellingen en koppelingen zijn alleen voor de directie.')


@api('app.rol')
def app_rol(c: Ctx, b: dict) -> dict:
    adm = is_administratie(c.staat)
    return {'onzeker': rol_onzeker(c.staat), 'scherm': is_scherm(c.staat), 'admin': is_beheerder(c.staat), 'justdata': is_justdata(c.staat), 'directie': is_directie(c.staat), 'billing': is_facturatie(c.staat),
            'administratie': adm, 'alleenAdministratie': bool(adm and not is_directie(c.staat)),
            'sales': is_sales(c.staat), 'salesEdit': mag_sales_invoeren(c.staat), 'pax8Inkoop': is_pax8_inkoop(c.staat), 'eigenM365': mag_eigen_m365(c.staat)}
