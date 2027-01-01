"""Datto EDR-meldingen in gewone taal (v2.155): wat is er gevonden, wat heeft Datto al gedaan, wat betekent de plek van het bestand en
wat moet de medewerker nu doen. Los van de API (h_edr levert de gevormde melding, de agent, de acties en de quarantaine).

Dreigingsnamen van Datto AV volgen de naamgeving van de onderliggende scanner (Avira): <soort>/<platform>.<familie>, bijv.
'TR/W32.Agent' = trojaans paard voor Windows, familie 'Agent' (een algemene naam: de scanner herkent kwaadaardig gedrag maar geen
bekende familie). 'HEUR/' en 'Generic' zijn gedragsherkenning: vaker vals alarm dan een concrete familienaam.
"""
from __future__ import annotations

import json
import re

# voorvoegsel -> (korte soort, uitleg)
SOORT = [
    (r'^HEUR/|^HEUR\b|HEURISTIC', 'verdacht gedrag (heuristiek)',
     'De scanner herkent geen bekende dreiging, maar het bestand gedraagt zich verdacht. Dit is vaker vals alarm, bijvoorbeeld bij eigen of zelden gebruikte software.'),
    (r'^TR/|TROJAN', 'trojaans paard',
     'Kwaadaardige software die zich voordoet als iets onschuldigs en de aanvaller toegang of controle geeft.'),
    (r'^BDS/|BACKDOOR', 'achterdeur (backdoor)', 'Software die een aanvaller op afstand toegang geeft tot de computer. Altijd serieus nemen.'),
    (r'^DR/|DROPPER', 'dropper', 'Een bestand dat andere kwaadaardige software op de computer zet.'),
    (r'^RANSOM|RANSOM', 'ransomware', 'Software die bestanden versleutelt en losgeld vraagt. Direct handelen.'),
    (r'^WORM/|WORM', 'worm', 'Kwaadaardige software die zichzelf via het netwerk verspreidt.'),
    (r'^EXP/|EXPLOIT', 'exploit', 'Code die een lek in software misbruikt om binnen te komen.'),
    (r'^PHISH/|PHISH', 'phishing', 'Een nep-pagina of -bestand om inloggegevens te stelen.'),
    (r'^SPR/', 'privacy- of beveiligingsrisico', 'Software die niet kwaadaardig hoeft te zijn maar wel een risico is (bijv. een tool om wachtwoorden uit te lezen).'),
    (r'^PUA/|^APPL/|^ADWARE/|^ADSPY/|PUP|POTENTIALLY', 'ongewenste software (PUA)',
     'Geen virus, maar ongewenste software (reclame, toolbars, bundels). Vaak door de gebruiker zelf geïnstalleerd.'),
    (r'^HTML/|^JS/|^VBS/|^PS/|^BAT/|SCRIPT', 'kwaadaardig script', 'Een script (web, JavaScript, VBScript, PowerShell) met kwaadaardige code.'),
    (r'^W97M/|^X97M/|^O97M/|MACRO', 'kwaadaardige macro', 'Een Office-document met een kwaadaardige macro.'),
    (r'^HACKTOOL|HACKTOOL', 'hacktool', 'Een hulpmiddel dat aanvallers (en soms beheerders) gebruiken, bijv. om wachtwoorden of netwerken te onderzoeken.'),
    (r'^EICAR|EICAR', 'testbestand', 'Het onschuldige EICAR-testbestand waarmee antivirus wordt getest.'),
]
PLATFORM = {'W32': 'Windows', 'W64': 'Windows (64-bit)', 'WIN32': 'Windows', 'WIN64': 'Windows (64-bit)', 'MSIL': 'Windows (.NET)', 'LINUX': 'Linux',
            'OSX': 'macOS', 'MACOS': 'macOS', 'ANDROID': 'Android', 'PS': 'PowerShell', 'JS': 'JavaScript', 'HTML': 'webpagina'}
ALGEMEEN = {'AGENT', 'GENERIC', 'GEN', 'MALWARE', 'CRYPT', 'DROPPER', 'KRYPTIK', 'ATRAPS', 'SMALL', 'DOWNLOADER', 'SUSPICIOUS'}

# plek van het bestand -> wat dat zegt (eerste treffer telt)
PLEK = [
    (r'temporary asp\.net files|\\app_web_[^\\]*\.dll$', 'webserver (door IIS gecompileerde webpagina)',
     'Dit is een door de webserver (IIS) zelf gecompileerde webpagina (bijv. RD Gateway, RD Web of een eigen website). Een detectie hier kan '
     'betekenen dat er een kwaadaardige pagina (webshell) op de webserver staat. Controleer de .aspx-pagina\'s in de websitemap op onbekende of '
     'recent gewijzigde bestanden. Komt het steeds terug na quarantaine, dan staat de bron (de .aspx) er nog.'),
    (r'\\inetpub\\|\\wwwroot\\', 'websitemap', 'Het bestand staat in de map van een website. Een kwaadaardig bestand hier kan een webshell zijn: serieus nemen.'),
    (r'\\downloads\\', 'map Downloads', 'Waarschijnlijk door de gebruiker gedownload (mail-bijlage of website). Vraag de gebruiker waar het vandaan komt.'),
    (r'\\appdata\\local\\temp\\|\\windows\\temp\\|\\temp\\', 'tijdelijke map',
     'Tijdelijke bestanden: vaak van een installatie, een geopende bijlage of een download. Ook een plek waar kwaadaardige software zich graag uitpakt.'),
    (r'\\start menu\\programs\\startup\\|\\opstarten\\', 'opstartmap', 'Bestanden hier starten automatisch bij het aanmelden: een bekende plek voor kwaadaardige software om te blijven.'),
    (r'\\appdata\\roaming\\', 'AppData (gebruikersprofiel)', 'Programma\'s die zonder beheerdersrechten zijn geïnstalleerd staan hier. Kwaadaardige software gebruikt dit ook vaak.'),
    (r'\\outlook\\|\\content\.outlook\\|\\inetcache\\', 'bijlage of browsercache', 'Het bestand komt uit een e-mailbijlage of de browser.'),
    (r'\\windows\\system32\\|\\windows\\syswow64\\', 'Windows-systeemmap',
     'Een systeembestand van Windows. Niet zomaar verwijderen: overleg met L2. Kan vals alarm zijn of juist een vervangen systeembestand.'),
    (r'\\program files', 'programmamap', 'Onderdeel van geïnstalleerde software. Vaak een bekend programma van de klant: controleer of het past bij wat de klant gebruikt.'),
    (r'^[d-z]:\\', 'andere schijf (bijv. USB-stick of netwerkschijf)', 'Het bestand staat op een andere schijf: mogelijk een USB-stick of netwerkschijf. Ook andere computers kunnen het bestand dan zien.'),
    (r'^\\\\', 'netwerkshare', 'Het bestand staat op een netwerkshare: andere computers kunnen het ook openen. Controleer de share.'),
]

MITRE = {
    'initial access': 'eerste toegang (binnenkomen)', 'execution': 'uitvoeren van code', 'persistence': 'zich vastzetten (blijven na herstart)',
    'privilege escalation': 'meer rechten krijgen', 'defense evasion': 'beveiliging omzeilen', 'credential access': 'wachtwoorden of sleutels stelen',
    'discovery': 'rondkijken in het netwerk', 'lateral movement': 'naar andere computers gaan', 'collection': 'gegevens verzamelen',
    'command and control': 'contact met de aanvaller', 'exfiltration': 'gegevens wegsturen', 'impact': 'schade aanrichten (bijv. versleutelen of wissen)',
    'reconnaissance': 'verkenning', 'resource development': 'voorbereiding door de aanvaller',
}

BRON = [
    (r'datto ?av|antivirus|\bav\b|epp', 'Datto AV (antivirus)', 'De antivirus van Datto heeft een bestand als kwaadaardig herkend.'),
    (r'ransom|rwd', 'Ransomware-detectie', 'De ransomware-bewaking zag gedrag dat lijkt op het versleutelen van bestanden.'),
    (r'defender', 'Microsoft Defender', 'Microsoft Defender (via Datto EDR beheerd) heeft iets gevonden.'),
    (r'rule|edr|hunt|detection|behav|yara|sigma', 'Datto EDR (gedragsregel)', 'Een detectieregel van Datto EDR zag verdacht gedrag of een verdacht bestand op de computer.'),
]

# wat Datto (automatisch) heeft gedaan, afgeleid uit responseData/data/extensionSuccess (vorm niet gedocumenteerd: tekst doorzoeken)
UITKOMST = [
    ('quarantaine', r'quarant', 'In quarantaine gezet', 'g'),
    ('verwijderd', r'\b(delet|remov|clean)', 'Bestand verwijderd', 'g'),
    ('gestopt', r'\b(kill|terminat|stopp?ed)', 'Proces gestopt', 'g'),
    ('geblokkeerd', r'\b(block|prevent|denied|deny)', 'Geblokkeerd', 'g'),
    ('geisoleerd', r'isolat', 'Apparaat geïsoleerd', 'o'),
]


def _tekst(w) -> str:
    if w in (None, '', [], {}):
        return ''
    if isinstance(w, (dict, list)):
        try:
            return json.dumps(w, ensure_ascii=False).lower()
        except (TypeError, ValueError):
            return str(w).lower()
    return str(w).lower()


def dreiging(naam: str) -> dict | None:
    """'TR/W32.Agent' -> {naam, soort, platform, familie, algemeen, uitleg}; None als het geen dreigingsnaam lijkt."""
    n = str(naam or '').strip()
    if not n or len(n) > 120 or (' ' in n.strip() and '/' not in n):
        return None
    u = n.upper()
    soort = next(((s, x) for p, s, x in SOORT if re.search(p, u)), None)
    if not soort and '/' not in n and '.' not in n:
        return None
    deel = re.split(r'[/.:!]', n)
    platform = next((PLATFORM[d.upper()] for d in deel if d.upper() in PLATFORM), '')
    familie = deel[-1] if len(deel) > 1 else ''
    algemeen = familie.upper() in ALGEMEEN or bool(re.fullmatch(r'gen\w*|[a-z]?\d+', familie, re.I))
    uit = (soort[1] if soort else 'Een door de antivirus herkende dreiging.')
    if familie and not algemeen:
        uit += f" Familie '{familie}'."
    elif familie:
        uit += f" '{familie}' is een algemene naam: de scanner ziet kwaadaardige kenmerken maar herkent geen bekende familie."
    return {'naam': n, 'soort': soort[0] if soort else 'dreiging', 'platform': platform, 'familie': familie, 'algemeen': algemeen, 'uitleg': uit}


def plek(pad: str) -> dict | None:
    p = str(pad or '').strip().lower()
    if not p:
        return None
    for patroon, naam, uitleg in PLEK:
        if re.search(patroon, p):
            return {'naam': naam, 'uitleg': uitleg}
    return None


def bron(naam: str, soort: str = '') -> dict:
    t = f'{naam} {soort}'.lower()
    for patroon, n, uitleg in BRON:
        if re.search(patroon, t):
            return {'naam': n, 'uitleg': uitleg}
    return {'naam': naam or 'Datto EDR', 'uitleg': 'Datto EDR heeft iets verdachts gezien op deze computer.'}


def mitre(tactiek: str, mid: str = '') -> str:
    t = str(tactiek or '').strip()
    if not t:
        return ''
    nl = MITRE.get(t.lower().replace('-', ' ').replace('_', ' '), '')
    return f"{t}{f' ({nl})' if nl else ''}{f' · {mid}' if mid else ''}"


# 'data' beschrijft vooral wat er GEBEURDE (opdracht, paden, ontcijferde tekst, analyse): daarin staat 'remove' of 'error' zonder dat Datto iets deed.
# Alleen velden die over een ingreep gaan, tellen mee.
INGREEP = re.compile(r'^(?!rule)(action|.*(quarantin|remediat|disposition)|respon|result$|status$|(is|was)?(deleted|removed|blocked|killed|terminated|isolated|prevented)$)', re.I)


def _gedaan(w, zonder_inhoud: bool = False) -> str:
    """Tekst over wat er gedaan is. Ja/nee-velden tellen alleen bij ja ({'quarantined': false} is juist niets gedaan)."""
    if isinstance(w, str) and w[:1] in '{[':
        try:
            w = json.loads(w)
        except ValueError:
            pass
    if not isinstance(w, (dict, list)):
        return '' if zonder_inhoud else _tekst(w)
    uit: list[str] = []

    def loop(x, sleutel: str, diep: int, telt: bool) -> None:
        telt = telt or bool(INGREEP.search(sleutel))
        if diep > 6 or len(uit) > 300 or (not telt and not isinstance(x, (dict, list))):
            return
        if isinstance(x, dict):
            for k, v in x.items():
                loop(v, str(k), diep + 1, telt)
        elif isinstance(x, list):
            for v in x[:40]:
                loop(v, sleutel, diep + 1, telt)
        elif x in (None, '', False, 0) or str(x).strip().lower() in ('false', 'no', 'none', 'null'):
            return
        else:
            uit.append(f'{sleutel} {x}'.lower())
    loop(w, '', 0, not zonder_inhoud)
    return ' '.join(uit)


def uitkomst(ruw: dict) -> dict:
    """Wat Datto zelf al met de melding deed: {code, label, kleur, bron, mislukt}. code '' = niets gedaan (alleen gemeld) of onbekend."""
    rd = ruw.get('responseData')
    tekst = ' '.join([_gedaan(rd), _gedaan(ruw.get('data'), True), *(_tekst(ruw.get(k)) for k in ('action', 'actionTaken', 'status', 'result', 'disposition'))])
    ok = ruw.get('extensionSuccess')
    for code, patroon, label, kleur in UITKOMST:
        if re.search(patroon, tekst):
            mislukt = ok is False or bool(re.search(r'fail|error|mislukt|unable|could not', tekst))
            return {'code': code, 'label': label + (' (mislukt)' if mislukt else ''), 'kleur': 'r' if mislukt else kleur, 'bron': 'Datto', 'mislukt': mislukt}
    if rd not in (None, '', [], {}) or ok is not None:
        mislukt = ok is False
        return {'code': 'respons', 'label': 'Automatische respons ' + ('mislukt' if mislukt else 'uitgevoerd'), 'kleur': 'r' if mislukt else 'g', 'bron': 'Datto', 'mislukt': mislukt}
    return {'code': '', 'label': 'Alleen gemeld, nog niets gedaan', 'kleur': 'o', 'bron': '', 'mislukt': False}


def advies(a: dict, agent: dict | None, acties: list[dict], quarantaine: list[dict], zelfde_host: int) -> list[dict]:
    """Volgende stappen in gewone taal: [{t: titel, x: uitleg, actie?: code voor een knop}]."""
    uit: list[dict] = []
    u = a.get('uitkomst') or {}
    g = agent or {}
    d = a.get('dreiging') or {}
    loopt = [x for x in acties if x.get('state') == 'bezig']
    gedaan = [x for x in acties if x.get('state') == 'klaar' and x.get('extension') not in ('Host Isolation Restore',)]
    in_q = u.get('code') == 'quarantaine' or (any(q.get('alertMatch') for q in quarantaine) and u.get('code') not in ('teruggezet', 'verwijderd'))
    if g.get('isolated'):
        uit.append({'t': 'Het apparaat is geïsoleerd', 'x': 'De gebruiker kan niet bij internet, mail of de server. Hef de isolatie op zodra het apparaat schoon is '
                    '(na onderzoek en een schone scan).', 'actie': 'herstel'})
    if loopt:
        uit.append({'t': 'Er loopt nog een actie', 'x': ', '.join(x.get('extension', 'actie') for x in loopt) + ' is gestart en nog niet klaar. '
                    'De status wordt hieronder bijgewerkt; wacht de uitkomst af voordat je afhandelt.'})
    if a.get('archived'):
        uit.append({'t': 'Deze melding is afgehandeld', 'x': 'Zet hem weer open als het probleem terugkomt of als er nog iets moet gebeuren.'})
        return uit
    if u.get('code') == 'teruggezet':
        uit.append({'t': 'Het bestand is (of wordt) teruggezet uit quarantaine', 'x': 'Maak een exclusion voor dit bestand of deze map, anders meldt Datto AV het opnieuw. '
                    'Handel de melding daarna af als vals alarm, met een korte toelichting waarom het onschuldig is.'})
    elif u.get('code') == 'verwijderd' and a.get('uitkomstDatto'):
        uit.append({'t': 'Het bestand is (of wordt) definitief verwijderd', 'x': 'Controleer of de melding niet terugkomt en handel hem af met een korte toelichting.'})
    elif u.get('mislukt'):
        uit.append({'t': 'De automatische actie van Datto is mislukt', 'x': 'Het bestand of proces is mogelijk nog actief. Zet het bestand in quarantaine of verwijder het '
                    'met een respons-actie, en isoleer het apparaat bij twijfel.', 'actie': 'respons'})
    elif in_q:
        uit.append({'t': 'Het bestand staat al in quarantaine' if u.get('bron') == 'Justdata beheer' else 'Datto heeft het bestand al in quarantaine gezet', 'x': 'Het bestand kan niets meer doen. Beoordeel of het een bekend programma van de klant is. '
                    'Bekend en nodig (vals alarm): zet het terug uit quarantaine en maak een exclusion. Onbekend: laat het in quarantaine en handel de melding af.',
                    'actie': 'quarantaine'})
    elif u.get('code') in ('verwijderd', 'gestopt', 'geblokkeerd'):
        uit.append({'t': f"Datto heeft al ingegrepen: {u.get('label', '').lower()}", 'x': 'Controleer of het niet terugkomt (zelfde melding opnieuw = de bron staat er nog) en handel de melding af.'})
    elif gedaan:
        uit.append({'t': 'Er is al ingegrepen', 'x': '; '.join(f"{x.get('extension', 'actie')} door {x.get('by', 'iemand')}" for x in gedaan[:3]) + '. '
                    'Controleer de uitkomst in de tijdlijn hieronder. Is de dreiging weg (en komt de melding niet terug), handel de melding dan af; '
                    'anders kies je nog een respons-actie.', 'actie': 'respons'})
    else:
        uit.append({'t': 'Er is nog niets gedaan met deze melding', 'x': 'Weet je niet zeker dat het onschuldig is? Zet de melding door naar de tweede lijn en isoleer het apparaat als het gevaarlijk lijkt. '
                    'Ga niet zelf op de computer processen stoppen of bestanden weggooien. Zeker onschuldig en bekend bij de klant: markeer als vals alarm.'})
    if d.get('soort') == 'verdacht gedrag (heuristiek)' or d.get('soort') == 'ongewenste software (PUA)':
        uit.append({'t': 'Kans op vals alarm', 'x': 'Dit soort detectie is vaker onterecht. Vraag de gebruiker of klant of het programma bekend en nodig is.'})
    if d.get('soort') in ('ransomware', 'achterdeur (backdoor)', 'worm') or a.get('severity') == 'critical':
        uit.append({'t': 'Ernstige dreiging: overweeg isoleren', 'x': 'Isoleer het apparaat als je niet zeker weet dat de dreiging weg is, en schakel L2 in.', 'actie': 'isoleer'})
    if zelfde_host > 1:
        uit.append({'t': f'{zelfde_host} open meldingen op dit apparaat', 'x': 'Waarschijnlijk hetzelfde voorval. Bekijk ze samen (Per apparaat) en handel ze in één keer af.',
                    'actie': 'apparaat'})
    p = a.get('plek') or {}
    if p.get('naam', '').startswith('webserver') or p.get('naam') == 'websitemap':
        uit.append({'t': 'Webserver: zoek de bron', 'x': 'Zolang de kwaadaardige webpagina op de server staat, maakt IIS het bestand steeds opnieuw aan. Laat L2 de websitemap '
                    'controleren en eventueel de Evidence Collector draaien voor onderzoek.'})
    uit.append({'t': 'Afronden', 'x': 'Klaar? Handel de melding af met een korte toelichting (wat je hebt beoordeeld of gedaan). Bij vals alarm: kies "Vals alarm"' + (
                    ', dan kan het bestand ook terug uit quarantaine en kun je een exclusion maken.' if a.get('kind', 'av') == 'av' else
                    '. Een exclusion helpt bij deze soort melding niet: komt hij vaker terug, dan maakt de tweede lijn een onderdrukkingsregel in Datto EDR.')})
    return uit
