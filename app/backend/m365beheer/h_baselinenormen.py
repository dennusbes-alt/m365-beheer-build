"""Normenkaders als baseline (v2.162 fase 2): NIS2 (Cyberbeveiligingswet), NEN 7510 (zorg) en het IBP-normenkader (onderwijs).

Elk normenkader = de technische regels uit h_baselineregels met een normverwijzing per regel, plus organisatorische maatregelen die
niet in Microsoft 365 te meten zijn (per klant af te vinken in de app, tellen niet mee in de technische score).
Verwijzingen:
- NIS2: artikel 21 lid 2 (a t/m j) van de richtlijn; in Nederland uitgewerkt in de Cyberbeveiligingswet.
- NEN 7510-2:2024: de nummering volgt ISO/IEC 27002:2022 (zelfde verwijzingen als de NEN 7510-meting, h_readiness).
- IBP-normenkader (onderwijs): volgt de opbouw van ISO/IEC 27002; verwijzingen daarom als ISO 27002-nummer.
Gewichten komen uit de pakketten (h_baselines); hier alleen welke regels erbij horen en waarom.
"""
from __future__ import annotations

import re

# ISO/IEC 27002:2022-maatregel per regel (gebruikt voor NEN 7510 en IBP)
ISO = {
    'sd': '8.5', 'ca_mfa': '8.5', 'ca_admin': '8.2 / 8.5', 'ca_legacy': '8.5', 'ca_apparaat': '8.1', 'ca_beheersessie': '8.2',
    'authenticator': '8.5', 'sms_uit': '8.5', 'nood': '5.29 / 8.2', 'ga_aantal': '8.2', 'consent': '5.23', 'apps_maken': '8.2',
    'tenants_maken': '8.2', 'gast_uitnodigen': '5.15', 'gast_rechten': '5.15 / 5.18', 'bitlocker_zelf': '5.15', 'wachtwoord': '5.17',
    'ual': '8.15', 'postvakaudit': '8.15', 'doorsturen': '5.14', 'bijlagen': '8.7', 'extern_label': '5.14', 'dkim': '5.14', 'mailtips': '5.14',
    'modern_auth': '8.5', 'opslag_owa': '5.14', 'zap_spam': '8.7', 'zap_phish': '8.7', 'hc_spam': '8.7', 'hc_phish': '8.7', 'phish_actie': '8.7',
    'bulk': '8.7', 'spoof': '8.7', 'uitgaand': '8.16', 'smtp_auth': '8.5', 'phish_drempel': '8.7', 'postvakintel': '8.7', 'imitatie': '8.7',
    'safelinks': '8.23', 'safeattach': '8.7', 'atp_bestanden': '8.7', 'spf': '5.14', 'dmarc': '5.14',
    'sp_anoniem_verloop': '5.14', 'sp_anoniem': '5.14', 'od_anoniem': '5.14', 'sp_linktype': '5.10', 'sp_doordelen': '5.14',
    'sp_gast_verloop': '5.18', 'groepen_prive': '5.15',
    'in_office': '8.19', 'in_edge': '8.19', 'in_onedrive': '8.13', 'in_officebeleid': '8.9', 'in_edgebeleid': '8.9', 'in_hello': '8.5',
    'in_bitlocker': '8.24', 'naleving': '8.1', 'asr': '8.7', 'asr_streng': '8.7', 'antivirus': '8.7',
}

# NIS2 art. 21 lid 2: a risicoanalyse en beleid, b incidentbehandeling, c bedrijfscontinuïteit en back-up, d toeleveringsketen,
# e beveiliging bij aanschaf/ontwikkeling/onderhoud (kwetsbaarheden), f effectiviteit beoordelen, g cyberhygiëne en training,
# h cryptografie en versleuteling, i personeel, toegangsbeleid en beheer van bedrijfsmiddelen, j MFA en beveiligde communicatie
NIS2_LID = {
    'sd': 'j', 'ca_mfa': 'j', 'ca_admin': 'j', 'ca_legacy': 'i', 'ca_apparaat': 'i', 'ca_beheersessie': 'i', 'authenticator': 'j',
    'sms_uit': 'j', 'nood': 'c', 'ga_aantal': 'i', 'consent': 'i', 'apps_maken': 'i', 'tenants_maken': 'i', 'gast_uitnodigen': 'i',
    'gast_rechten': 'i', 'bitlocker_zelf': 'i', 'wachtwoord': 'i',
    'ual': 'b', 'postvakaudit': 'b', 'doorsturen': 'i', 'bijlagen': 'g', 'extern_label': 'g', 'dkim': 'j', 'mailtips': 'g', 'modern_auth': 'j',
    'opslag_owa': 'i', 'zap_spam': 'g', 'zap_phish': 'g', 'hc_spam': 'g', 'hc_phish': 'g', 'phish_actie': 'g', 'bulk': 'g', 'spoof': 'g',
    'uitgaand': 'b', 'smtp_auth': 'j', 'phish_drempel': 'g', 'postvakintel': 'g', 'imitatie': 'g', 'safelinks': 'g', 'safeattach': 'g',
    'atp_bestanden': 'g', 'spf': 'j', 'dmarc': 'j',
    'sp_anoniem_verloop': 'i', 'sp_anoniem': 'i', 'od_anoniem': 'i', 'sp_linktype': 'i', 'sp_doordelen': 'i', 'sp_gast_verloop': 'i',
    'groepen_prive': 'i',
    'in_office': 'e', 'in_edge': 'e', 'in_onedrive': 'c', 'in_officebeleid': 'e', 'in_edgebeleid': 'e', 'in_hello': 'j', 'in_bitlocker': 'h',
    'naleving': 'i', 'asr': 'g', 'asr_streng': 'g', 'antivirus': 'g',
}

# Welke regels horen bij welk normenkader (gewicht: 0 = gewicht van het pakket, anders vast)
_ALLE_IDENTITEIT = ['sd', 'ca_mfa', 'ca_admin', 'ca_legacy', 'ca_beheersessie', 'authenticator', 'sms_uit', 'nood', 'ga_aantal', 'consent',
                    'apps_maken', 'tenants_maken', 'gast_uitnodigen', 'gast_rechten', 'bitlocker_zelf', 'wachtwoord']
_ALLE_MAIL = ['ual', 'postvakaudit', 'doorsturen', 'bijlagen', 'extern_label', 'dkim', 'mailtips', 'modern_auth', 'opslag_owa', 'zap_spam',
              'zap_phish', 'hc_spam', 'hc_phish', 'phish_actie', 'bulk', 'spoof', 'uitgaand', 'smtp_auth', 'phish_drempel', 'postvakintel',
              'imitatie', 'safelinks', 'safeattach', 'atp_bestanden', 'spf', 'dmarc']
_ALLE_SP = ['sp_anoniem_verloop', 'sp_anoniem', 'od_anoniem', 'sp_linktype', 'sp_doordelen', 'sp_gast_verloop', 'groepen_prive']
_ALLE_INTUNE = ['in_office', 'in_edge', 'in_onedrive', 'in_officebeleid', 'in_edgebeleid', 'in_hello', 'in_bitlocker', 'naleving', 'asr', 'antivirus']

REGELS = {
    'nis2': {k: 0 for k in _ALLE_IDENTITEIT + _ALLE_MAIL + _ALLE_SP + _ALLE_INTUNE + ['ca_apparaat']} | {
        'ual': 3, 'postvakaudit': 3, 'dmarc': 3, 'in_bitlocker': 3, 'ca_mfa': 3, 'ca_admin': 3, 'nood': 3},
    'nen7510': {k: 0 for k in _ALLE_IDENTITEIT + _ALLE_MAIL + _ALLE_SP + _ALLE_INTUNE + ['ca_apparaat']} | {
        'ca_apparaat': 3, 'sp_anoniem': 3, 'od_anoniem': 3, 'in_bitlocker': 3, 'ual': 3, 'doorsturen': 3},
    'ibp': {k: 0 for k in ['sd', 'ca_mfa', 'ca_admin', 'ca_legacy', 'authenticator', 'nood', 'ga_aantal', 'consent', 'apps_maken', 'tenants_maken',
                           'gast_uitnodigen', 'gast_rechten', 'wachtwoord', 'ual', 'postvakaudit', 'doorsturen', 'bijlagen', 'extern_label', 'dkim',
                           'modern_auth', 'zap_spam', 'zap_phish', 'hc_spam', 'hc_phish', 'phish_actie', 'spoof', 'uitgaand', 'safelinks',
                           'safeattach', 'atp_bestanden', 'spf', 'dmarc'] + _ALLE_SP + ['in_office', 'in_edge', 'in_onedrive', 'in_bitlocker',
                                                                                         'in_hello', 'naleving', 'antivirus']} | {
        'sp_anoniem': 3, 'od_anoniem': 3, 'gast_rechten': 2, 'groepen_prive': 2},
}

# Organisatorische maatregelen: (categorie, titel, verwijzing). Per klant af te vinken; niet in de technische score.
HANDMATIG = {
    'nis2': [
        ('Bestuur', 'Het bestuur keurt de cybersecuritymaatregelen goed, ziet toe op de uitvoering en volgt zelf een training', 'art. 20'),
        ('Organisatie', 'Risicoanalyse gedaan en informatiebeveiligingsbeleid vastgesteld', 'art. 21 a'),
        ('Organisatie', 'Incidentprocedure met meldplicht: vroege waarschuwing binnen 24 uur, melding binnen 72 uur, eindverslag binnen een maand',
         'art. 21 b / art. 23'),
        ('Continuïteit', 'Back-up van Microsoft 365 en werkplekken, met een geslaagde hersteltest', 'art. 21 c'),
        ('Continuïteit', 'Bedrijfscontinuïteits- en crisisplan (wat doen we bij uitval of een aanval)', 'art. 21 c'),
        ('Keten', 'Beveiligingseisen aan leveranciers en dienstverleners vastgelegd en gecontroleerd', 'art. 21 d'),
        ('Techniek', 'Kwetsbaarhedenbeheer: patchbeleid en periodieke kwetsbaarheidsscan of penetratietest', 'art. 21 e'),
        ('Organisatie', 'Jaarlijks beoordelen of de maatregelen werken (evaluatie en verbeterplan)', 'art. 21 f'),
        ('Mensen', 'Security awareness-training en phishingsimulatie voor alle medewerkers', 'art. 21 g'),
        ('Techniek', 'Beleid voor versleuteling (schijven, mail, verbindingen, sleutelbeheer)', 'art. 21 h'),
        ('Mensen', 'In en uit dienst, autorisatiebeheer en een overzicht van de bedrijfsmiddelen', 'art. 21 i'),
        ('Techniek', 'Beveiligde communicatie voor noodsituaties (een apart kanaal als e-mail of Teams uitvalt)', 'art. 21 j'),
        ('Organisatie', 'Registratie volgens de Cyberbeveiligingswet (als de organisatie onder de wet valt)', 'Cbw'),
    ],
    'nen7510': [
        ('Organisatie', 'Risicoanalyse informatiebeveiliging (patiënt- en persoonsgegevens geïnventariseerd)', '6.1 / 5.12'),
        ('Organisatie', 'Informatiebeveiligingsbeleid vastgesteld door de directie', '5.1'),
        ('Organisatie', 'Rollen en verantwoordelijkheden vastgelegd (wie is eigenaar van informatiebeveiliging)', '5.2'),
        ('Organisatie', 'Acceptabel-gebruikbeleid, ondertekend door medewerkers', '5.10'),
        ('Organisatie', 'Autorisatieprocedure (wie krijgt welke toegang, periodieke controle)', '5.15 / 5.18'),
        ('Organisatie', 'Procedure in en uit dienst (onboarding en offboarding)', '6.1 / 6.5'),
        ('Organisatie', 'Incident- en datalekprocedure (inclusief meldplicht Autoriteit Persoonsgegevens)', '5.24 - 5.26'),
        ('Organisatie', 'Verwerkersovereenkomsten met leveranciers (Microsoft, back-up, EDR en dergelijke)', '5.19 - 5.21'),
        ('Mensen', 'Security awareness-training en phishingsimulatie', '6.3'),
        ('Techniek', 'Back-up van Microsoft 365 (mail, OneDrive, SharePoint, Teams) met hersteltest', '8.13'),
        ('Techniek', 'EDR of antivirus op alle werkplekken actief en bewaakt', '8.7'),
        ('Techniek', 'Geen lokale beheerdersrechten voor gebruikers (LAPS of accountbescherming)', '8.2'),
        ('Techniek', 'Monitoring en meldingen op aanmeldingen en activiteiten', '8.16'),
        ('Techniek', 'Bewaartermijnen en retentie vastgelegd; bewaartermijn van de auditlog bekend', '5.33 / 8.15'),
        ('Organisatie', 'Maandelijkse security review en jaarlijkse evaluatie (managementreview)', '5.35 / 5.36'),
    ],
    'ibp': [
        ('Organisatie', 'IBP-beleid (informatiebeveiliging en privacy) vastgesteld door het bestuur', '5.1'),
        ('Organisatie', 'Rollen belegd: functionaris gegevensbescherming (FG) en verantwoordelijke voor informatiebeveiliging', '5.2'),
        ('Privacy', 'Register van verwerkingen bijgewerkt', 'AVG art. 30'),
        ('Privacy', 'Verwerkersovereenkomsten met leveranciers (bijvoorbeeld volgens het Privacyconvenant onderwijs)', '5.19 - 5.21'),
        ('Privacy', 'DPIA uitgevoerd voor verwerkingen met een hoog risico', 'AVG art. 35'),
        ('Organisatie', 'Procedure voor beveiligingsincidenten en datalekken (melding binnen 72 uur)', '5.24 - 5.26'),
        ('Mensen', 'Bewustwording bij medewerkers (training en phishingsimulatie)', '6.3'),
        ('Organisatie', 'Autorisatiebeheer: wie heeft toegang tot welke leerling- en personeelsgegevens, periodiek gecontroleerd', '5.15 / 5.18'),
        ('Organisatie', 'In en uit dienst, ook voor stagiairs, invallers en externen', '6.1 / 6.5'),
        ('Techniek', 'Back-up van Microsoft 365 met hersteltest', '8.13'),
        ('Organisatie', 'Jaarlijkse evaluatie en verbeterplan', '5.35'),
    ],
}

INFO = {
    'nis2': ('NIS2', 'NIS2 (Cyberbeveiligingswet): de technische maatregelen uit artikel 21 die in Microsoft 365 en op de werkplek te regelen '
                     'zijn, plus de organisatorische punten (bestuur, meldplicht, keten) om af te vinken.', lambda k: f'art. 21 {NIS2_LID[k]}'),
    'nen7510': ('NEN 7510', 'NEN 7510 voor de zorg: toegang alleen met MFA en vanaf beheerde apparaten, versleuteling, logging en veilig delen '
                            'van patiëntgegevens, plus de organisatorische punten voor de audit.', lambda k: f'NEN 7510-2 {ISO[k]}'),
    'ibp': ('IBP-normenkader', 'Informatiebeveiliging en privacy voor het onderwijs: veilig aanmelden, leerling- en personeelsgegevens niet '
                               'openbaar delen, gasten beperken en werkplekken beheren, plus de privacypunten (FG, register, DPIA).',
            lambda k: f'ISO 27002 {ISO[k]}'),
}


def _sleutel(titel: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', titel.lower())[:40].strip('-')


def handmatig(nid: str) -> list[dict]:
    return [{'key': _sleutel(t), 'category': cat, 'title': t, 'ref': ref} for cat, t, ref in HANDMATIG.get(nid, [])]


def normen(gewicht) -> list[dict]:
    """De normenkaders als baselines. gewicht(key) = standaardgewicht van een regel (uit de pakketten)."""
    uit = []
    for nid, (naam, desc, ref) in INFO.items():
        regels = {k: (v or gewicht(k)) for k, v in REGELS[nid].items()}
        uit.append({'id': nid, 'name': naam, 'kind': 'norm', 'builtin': True, 'desc': desc, 'rules': regels,
                    'refs': {k: ref(k) for k in regels if k in ISO}, 'manual': handmatig(nid)})
    return uit
