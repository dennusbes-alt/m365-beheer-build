"""E-mailbeveiliging > INKY > Handtekeningen (v2.170): per klant een handtekening ontwerpen, de gegevens van de gebruikers in Microsoft 365
controleren en aanvullen, en alles klaarzetten in de volgorde van de INKY-schermen.

INKY heeft GEEN openbare koppeling voor handtekeningen (External API 1.16.0, openapi.json nagelopen op 1-1-2027). Sinds v2.170.1 zet de app ze er toch zelf in
via het beheerscherm van INKY (h_inkyvenster.py). Lukt dat niet, dan blijft de lijst bruikbaar: `stappen()` geeft daarom precies wat je in Admin Center > Email Signatures invult, met de Engelse namen uit de INKY-handleiding
(help.inky.com, gelezen op 1-1-2027). INKY laat een veld zonder gegevens vanzelf weg.

- Mooiere ontwerpen gebruiken wat de editor van INKY kan (handleiding, gelezen op 1-1-2027): stijl per veld, twee kolommen, ronde foto uit Microsoft 365, footerafbeelding
  met link (de app tekent hem: HandtekeningBanner.jsx) en social icoontjes in een eigen kleur. Meer kan INKY niet: geen twee velden op een regel, geen eigen HTML-opmaak.
- Opslag: GEDEELD 'ik-ht:<teamId>' = {design, logo, banner, tid, versie, at, by, stand, akkoord, klaar}; het logo en de banner zelf staan als bestand op de
  Justdata-site (map MAP), niet in de gedeelde lijst (die leest elke app in zijn geheel).
- `_schoon`, `tel_net`, `stappen` en `voorbeeld_pdf` zijn pure functies (test: test_handtekening.py).
NIET met een echte INKY-omgeving bewezen: of Mobile Phone en Work Phone vanzelf uit Microsoft 365 meekomen. De handleiding spreekt zichzelf
daarover tegen ('Getting Started' noemt alleen naam, e-mail, afdeling en functie; 'Update End-User ...' ook de telefoonnummers).
Werkdagen (optioneel, per medewerker): Microsoft 365 heeft daar geen veld voor. De app zet de tekst in een vrij extensionAttribute (= Custom Attribute 1-15 van Exchange); INKY kan die
lezen ('Microsoft Exchange Custom Attributes', handleiding Getting Started stap 5) en noemt het veld 'Custom Attribute N' (gezien in het scherm op 2-1-2027).
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import logging
import re
import time
from datetime import datetime
from pathlib import Path

from . import h_inky as IK
from .clients import ApiFout, Draden, achtergrond_fn
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth, wijzig_vers

log = logging.getLogger('m365beheer')
MAP = 'Justdata beheer/Handtekeningen'

# sleutel -> (naam in INKY bij 'Add field', gewone naam, naam bij User Field Configuration of '' als het van het bedrijf is)
VELDEN = {
    'naam': ('Employee Name', 'Naam', 'Name'),
    'functie': ('Job Title', 'Functie', 'Job Title'),
    'afdeling': ('Department', 'Afdeling', 'Department'),
    'werkdagen': ('Custom Attribute', 'Werkdagen', ''),   # eigen veld in Microsoft 365, zie dagen_veld
    'email': ('Primary Email', 'E-mailadres', 'Primary Email'),
    'vast': ('Work Phone', 'Vast nummer', 'Work Phone'),
    'mobiel': ('Mobile Phone', '06-nummer', 'Mobile Phone'),
    'linkedin': ('User LinkedIn Link', 'LinkedIn van de medewerker', 'LinkedIn Link'),
    'adres': ('Company Address', 'Bedrijf en adres', ''),
    'website': ('Company Website Link', 'Website', ''),
    'social': ('Social Media Links', 'Social media van het bedrijf', ''),
    'cta': ('Company Call-To-Action Link', 'Actielink', ''),
    'wit': ('(Add new line)', 'Witregel', ''),
}
LETTERS = ['Arial', 'Verdana', 'Helvetica', 'Calibri', 'Segoe UI', 'Aptos', 'Century Gothic']
PLATFORMS = ['LinkedIn', 'Facebook', 'Instagram', 'YouTube', 'Twitter (X)', 'TikTok']
SOCIAL_VORM = {'icoon': 'Icon Only', 'naam': 'Platform Name (Text Only)'}
STANDEN = ('ontwerp', 'voorgelegd', 'akkoord', 'ingesteld')
STANDAARD = {
    'bedrijf': '', 'adres': '', 'websiteTekst': '', 'websiteUrl': '', 'ctaTekst': '', 'ctaUrl': '',
    'logoPlek': 'links', 'logoHoogte': 60, 'lijn': True, 'lijnKleur': '#cccccc',
    'letter': 'Arial', 'grootte': 10, 'kleur': '#333333', 'linkKleur': '#1b7ea9', 'naamKleur': '#003f6b', 'naamGrootte': 12, 'naamVet': True, 'linkStreep': False,
    'breedte': 450, 'vastLabel': 'T:', 'mobielLabel': 'M:',
    'nieuw': ['naam', 'functie', 'wit', 'vast', 'mobiel', 'email', 'wit', 'adres', 'website'], 'antwoord': ['naam', 'functie', 'vast', 'mobiel'],
    'logoAntwoord': False, 'socials': [], 'socialVorm': 'icoon', 'voettekst': '', 'voetAntwoord': False, 'disclaimer': '', 'tel': 'int',
    'lijnDikte': 1, 'stijl': {}, 'kolom2': [], 'foto': '', 'fotoHoogte': 80, 'socialKleur': '', 'banner': None, 'bannerAntwoord': False,
}
STIJL_LETTERS = ('Georgia',)   # alleen per veld: een schreefletter voor de naam
BANNERS = ('balk', 'verloop', 'schuin', 'golf', 'blokken', 'knop', 'lijnen', 'ringen', 'punten', 'pijlen', 'kader', 'eigen')
FOTO = {'tegenover': 'Opposite logo', 'plaats': 'Override logo'}


def heel(d: dict | None) -> dict:
    """Opgeslagen ontwerp aangevuld met onderdelen die er later bij zijn gekomen."""
    return {**STANDAARD, **(d or {})}


_LINK = re.compile(r'\[([^\[\]\n]{1,200})\]\((https?://[^\s()]+)\)')   # [tekst](https://adres) in de tekst onderaan


def zonder_links(t: str) -> str:
    return _LINK.sub(r'\1', t or '')


def voet_html(t: str) -> str:
    """Tekst onderaan zoals INKY hem wil: gewone tekst, en alleen als er links in staan eenvoudige HTML (a en br, zoals in de handleiding)."""
    if not _LINK.search(t or ''):
        return t or ''
    uit, eind = '', 0
    for m in _LINK.finditer(t):
        uit += html.escape(t[eind:m.start()], quote=False) + f'<a href="{html.escape(m[2])}">{html.escape(m[1], quote=False)}</a>'
        eind = m.end()
    return (uit + html.escape(t[eind:], quote=False)).replace('\n', '<br>')


# ---------------------------------------------------------------- ontwerp nakijken
def _url(w, wat: str) -> str:
    w = str(w or '').strip()
    if not w:
        return ''
    if not re.match(r'(?i)^[a-z][a-z0-9+.-]*:', w):
        w = 'https://' + w
    if not re.fullmatch(r'(?i)https?://[a-z0-9-]+(\.[a-z0-9-]+)+(:\d+)?([/?#]\S*)?', w) or len(w) > 400:
        raise ApiFout(f'{wat}: dit is geen geldig webadres. Voorbeeld: https://www.voorbeeld.nl')
    return re.sub(r'(?i)^http://', 'https://', w)


def _schoon(d: dict) -> dict:
    """Ontwerp uit het scherm controleren: alleen bekende onderdelen, geldige kleuren, maten die INKY aankan en volledige webadressen."""
    if not isinstance(d, dict):
        raise ApiFout('Het ontwerp is niet leesbaar.')
    uit = dict(STANDAARD)
    for k, lengte in (('bedrijf', 120), ('adres', 300), ('websiteTekst', 80), ('ctaTekst', 80), ('vastLabel', 6), ('mobielLabel', 6)):
        uit[k] = re.sub(r'[ \t\r\n]+', ' ', str(d.get(k, STANDAARD[k]) or '')).strip()[:lengte]   # vaste spaties blijven: die houden een nummer bij elkaar
    for k, lengte in (('voettekst', 2000), ('disclaimer', 4000)):
        uit[k] = str(d.get(k) or '').replace('\r', '').strip()[:lengte]
    uit['websiteUrl'] = _url(d.get('websiteUrl'), 'Website')
    uit['ctaUrl'] = _url(d.get('ctaUrl'), 'Actielink')
    if uit['websiteUrl'] and not uit['websiteTekst']:
        uit['websiteTekst'] = re.sub(r'^https://|/$', '', uit['websiteUrl'])
    if bool(uit['ctaTekst']) != bool(uit['ctaUrl']):
        raise ApiFout('Actielink: vul de tekst en het webadres allebei in, of laat ze allebei leeg.')
    for k in ('lijnKleur', 'kleur', 'linkKleur', 'naamKleur'):
        w = str(d.get(k) or STANDAARD[k]).strip().lower()
        if not re.fullmatch(r'#[0-9a-f]{6}', w):
            raise ApiFout(f"'{w[:20]}' is geen geldige kleur. Gebruik een kleurcode zoals #003f6b.")
        uit[k] = w
    for k, laag, hoog in (('logoHoogte', 20, 150), ('grootte', 7, 14), ('naamGrootte', 7, 14), ('breedte', 320, 600)):
        try:
            uit[k] = min(hoog, max(laag, int(float(d.get(k) or STANDAARD[k]))))
        except (TypeError, ValueError):
            uit[k] = STANDAARD[k]
    for k in ('lijn', 'naamVet', 'linkStreep', 'logoAntwoord', 'voetAntwoord'):
        uit[k] = bool(d.get(k, STANDAARD[k]))
    for k, mag in (('letter', LETTERS), ('logoPlek', ('links', 'rechts')), ('socialVorm', SOCIAL_VORM), ('tel', ('int', 'nat'))):
        uit[k] = d.get(k) if d.get(k) in mag else STANDAARD[k]
    for k in ('nieuw', 'antwoord'):
        lijst: list = []
        for v in d.get(k) if isinstance(d.get(k), list) else STANDAARD[k]:
            if v in VELDEN and (v == 'wit' or v not in lijst):   # elk veld een keer; witregels mogen vaker
                lijst.append(v)
        if 'naam' not in lijst:
            raise ApiFout('De naam van de medewerker hoort altijd in de handtekening.')
        uit[k] = lijst[:20]
    stijl = {}
    for v, x in (d.get('stijl') if isinstance(d.get('stijl'), dict) else {}).items():   # eigen opmaak per veld; de naam heeft zijn eigen instellingen
        if v not in VELDEN or v == 'wit' or not isinstance(x, dict):
            continue
        y: dict = {}
        if re.fullmatch(r'(?i)#[0-9a-f]{6}', str(x.get('kleur') or '')) and v != 'naam':
            y['kleur'] = str(x['kleur']).lower()
        if x.get('vet') and v != 'naam':
            y['vet'] = True
        if x.get('pt') and v != 'naam' and re.fullmatch(r'\d+', str(x['pt'])):
            y['pt'] = min(14, max(7, int(x['pt'])))
        if x.get('letter') in STIJL_LETTERS:
            y['letter'] = x['letter']
        if y:
            stijl[v] = y
    uit['stijl'] = stijl
    uit['kolom2'] = [v for n, v in enumerate(d.get('kolom2') if isinstance(d.get('kolom2'), list) else []) if v in VELDEN and v != 'naam' and (v == 'wit' or v not in d['kolom2'][:n])][:12]
    if not any(v != 'wit' for v in uit['kolom2']):
        uit['kolom2'] = []
    uit['nieuw'] = [v for v in uit['nieuw'] if v == 'wit' or v not in uit['kolom2']]   # een veld staat in een van de twee kolommen
    uit['foto'] = d.get('foto') if d.get('foto') in FOTO else ''
    uit['bannerAntwoord'] = bool(d.get('bannerAntwoord'))
    uit['lijnDikte'] = 2 if str(d.get('lijnDikte')) == '2' else 1
    try:
        uit['fotoHoogte'] = min(120, max(40, int(float(d.get('fotoHoogte') or 80))))
    except (TypeError, ValueError):
        uit['fotoHoogte'] = 80
    w = str(d.get('socialKleur') or '').lower()
    uit['socialKleur'] = w if re.fullmatch(r'#[0-9a-f]{6}', w) else ''
    b = d.get('banner')
    if isinstance(b, dict) and b.get('vorm') in BANNERS:
        kl = {k: str(b.get(k) or '').lower() for k in ('k1', 'k2')}
        try:
            hoog = min(250 if b['vorm'] == 'eigen' else 150, max(24, int(float(b.get('hoogte') or 60))))
        except (TypeError, ValueError):
            hoog = 60
        uit['banner'] = {'vorm': b['vorm'], **{k: ' '.join(str(b.get(k) or '').split())[:70] for k in ('tekst', 'sub')}, 'hoogte': hoog, 'url': _url(b.get('url'), 'Link van de banner'),
                         **{k: w if re.fullmatch(r'#[0-9a-f]{6}', w) else STANDAARD['naamKleur'] for k, w in kl.items()}}
    socials = []
    for s in d.get('socials') or []:
        if isinstance(s, dict) and s.get('p') in PLATFORMS and str(s.get('url') or '').strip():
            socials.append({'p': s['p'], 'url': _url(s['url'], s['p'])})
    uit['socials'] = socials[:6]
    return uit


def _vinger(design: dict, logo: dict | None, banner: dict | None = None) -> str:
    return hashlib.sha256(json.dumps([design, (logo or {}).get('hash') or '', *([banner['hash']] if banner else [])], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


# ---------------------------------------------------------------- telefoonnummers
_KORT = {'10', '13', '15', '20', '23', '24', '26', '30', '33', '35', '36', '38', '40', '43', '45', '46', '50', '53', '55', '58', '70', '71', '72', '73',
         '74', '75', '76', '77', '78', '79', '85', '88'}   # netnummers met twee cijfers (zonder de 0); de rest heeft er drie


def tel_net(s, vorm: str = 'int') -> tuple[str, str]:
    """Nederlands nummer netjes schrijven -> (nummer, soort: mobiel|vast). Onbekend of buitenlands: ('', '') = niets voorstellen."""
    w = re.sub(r'\(0\)', '', str(s or ''))
    if re.search(r'[a-z]', w, re.I):   # 'toestel 12' en dergelijke: niet aankomen
        return '', ''
    c = re.sub(r'[^\d+]', '', w)
    c = re.sub(r'^(\+31|0031)0?', '0', c)
    if not re.fullmatch(r'0[1-9]\d{8}', c):
        return '', ''
    r = c[1:]
    net = r[0] if r[0] == '6' else r[:2] if r[:2] in _KORT else r[:3]
    if r[0] in '89' and net not in ('85', '88'):   # 0800/0900 en dergelijke
        return '', ''
    rest = r[len(net):]
    return (f'+31 {net} {rest}' if vorm != 'nat' else f'0{net} {rest}' if net != '6' else f'06 {rest}'), ('mobiel' if net == '6' else 'vast')


# ---------------------------------------------------------------- werkdagen
_DAGEN = ('maandag', 'dinsdag', 'woensdag', 'donderdag', 'vrijdag', 'zaterdag', 'zondag')
_DAG = re.compile(r'\b(ma|di|wo|do|vr|za|zo)(?:\.|(?:an|ns|ens|nder|ij|ter|n)?dag(?:en)?)?(?![a-z])', re.I)
_GEEN = {'', 'nvt', 'n v t', 'geen', '-', 'alle', 'alle dagen', 'elke dag', 'hele week', 'de hele week', 'fulltime', 'full time', 'voltijd'}


def dagen_tekst(w) -> str:
    """Werkdagen zoals ze in de handtekening komen: 'ma, di en do' -> 'Aanwezig op maandag, dinsdag en donderdag'. Andere tekst blijft staan; 'n.v.t.' of 'hele week' = leeg."""
    w = ' '.join(str(w or '').split()).strip(' ()[]')[:200]
    if re.sub(r'[.\s/]+', ' ', w.lower()).strip() in _GEEN or re.fullmatch(r'(?i)n\.?\s?v\.?\s?t\.?', w):
        return ''
    kaal = re.sub(r'(?i)^(aanwezig|(mijn )?werkdagen( zijn)?|werkzaam|ik werk|bereikbaar)\s*(op|van)?\s*:?\s*', '', w)
    namen = [next(d for d in _DAGEN if d.startswith(m[1].lower())) for m in _DAG.finditer(kaal)]
    tussen = [x.strip(' .').lower() for x in re.split(_DAG.pattern, kaal, flags=re.I)[::2]]   # wat er voor, tussen en na de dagen staat
    tot = [x in ('t/m', 'tm', 'tot en met') or (x in ('-', '\u2013', 'tot') and len(namen) == 2) for x in tussen]
    if not namen or tussen[0] or tussen[-1] or any(not t and x not in ('', ',', 'en', ', en', '&', '+', '|', '/', '-', '\u2013', ';', '\u2022', '\u00b7') for t, x in zip(tot[1:-1], tussen[1:-1])):
        return w if not namen or kaal != w else ('Aanwezig: ' if tussen[0] else 'Aanwezig op ') + w   # 'ma (ochtend) en di'
    groepen: list = []
    for n, d in enumerate(namen):
        if n and tot[n]:
            groepen[-1] += f' t/m {d}'
        elif d not in groepen:
            groepen.append(d)
    return 'Aanwezig op ' + (', '.join(groepen[:-1]) + ' en ' if len(groepen) > 1 else '') + groepen[-1]


def _eigen(u: dict, n) -> str:
    return str((u.get('onPremisesExtensionAttributes') or {}).get(f'extensionAttribute{n}') or '').strip()


def _nr(w) -> int:
    return int(w) if str(w or '').isdigit() and 1 <= int(w) <= 15 else 0


def dagen_veld(users: list[dict], bekend=0) -> int:
    """Nummer van het eigen veld (1-15) voor de werkdagen: het veld dat de app al gebruikt, anders het hoogste dat bij niemand gevuld is. 0 = alles is in gebruik."""
    if _nr(bekend):
        return _nr(bekend)
    gevuld = {n: [w for w in (_eigen(u, n) for u in users) if w] for n in range(15, 0, -1)}
    return next((n for n, w in gevuld.items() if w and all(x.startswith('Aanwezig op ') for x in w)), 0) or next((n for n, w in gevuld.items() if not w), 0)


def _merk(item: dict) -> str:
    """Waarde waarbij is afgevinkt: verandert het ontwerp daarna, dan staat deze stap vanzelf weer open."""
    return hashlib.sha256(f"{item['label']}|{item['nl']}|{item['waarde']}".encode()).hexdigest()[:8]


def _veldstijl(d: dict, gebruikt: set, i) -> list[dict]:
    """Eigen opmaak per veld: 'Customize field style' bij dat veld."""
    uit = []
    for v, x in d['stijl'].items():
        if v not in gebruikt:
            continue
        naam, nl = VELDEN[v][0], VELDEN[v][1].lower()
        los = [t for t in ('Serif: ' + x['letter'] if x.get('letter') else '', 'Bold' if x.get('vet') else '', f"{x['pt']} pt" if x.get('pt') else '') if t]
        if los:
            uit.append(i('stijl.' + v, f'{naam} > Customize field style > Font, Weight, Size (pt)', f'Letters van: {nl}', ', '.join(los), 'kies', 'Staat deze letter er niet tussen? Kies dan een andere uit de groep Serif.' if x.get('letter') else ''))
        if x.get('kleur'):
            uit.append(i('stijlkleur.' + v, f'{naam} > Customize field style > Color', f'Kleur van: {nl}', x['kleur']))
    return uit


# ---------------------------------------------------------------- wat vul je in INKY in (volgorde en namen uit de INKY-handleiding)
def stappen(d: dict, klant: str, logo: dict | None, banner: dict | None = None, veld=0) -> list[dict]:
    """[{tab, titel, uitleg, items: [{key, label, nl, waarde, soort}]}]; soort: aan|uit|kies|tekst|bestand|veld|doe. Tekst is te kopiëren."""
    def i(key, label, nl, waarde='', soort='tekst', tip=''):
        x = {'key': key, 'label': label, 'nl': nl, 'waarde': str(waarde), 'soort': soort, 'tip': tip}
        return {**x, 'merk': _merk(x)}

    d = heel(d)
    veld = _nr(veld) or 15
    bn = d['banner'] if banner and d['banner'] else None
    leeg = {v for v, k in (('adres', d['adres']), ('website', d['websiteUrl']), ('cta', d['ctaUrl']), ('social', d['socials'])) if not k}   # niet ingevuld: ook niet toevoegen
    kol2 = [v for v in d['kolom2'] if v not in leeg]
    gebruikt = {v for v in d['nieuw'] + kol2 + d['antwoord'] if v != 'wit'} - leeg
    uit = [{'tab': 'Settings', 'titel': 'Aanzetten', 'uitleg': f'Open in INKY het Admin Center en kies de klant {klant}. Ga naar Email Signatures.', 'items': [
        i('aan', 'Enable Signatures', 'Handtekeningen aanzetten', 'ON', 'aan'),
        i('proef', 'Deployment Mode', 'Eerst op proef: nog niemand krijgt hem vanzelf', 'Opt-In', 'kies', 'Bij de laatste stap zet je dit voor iedereen aan.')]}]
    team = [i('bedrijf', 'Company Name', 'Bedrijfsnaam', d['bedrijf'])]
    for key, label, nl in (('adres', 'Company Location', 'Bedrijf en adres'), ('websiteTekst', 'Website Link Text', 'Tekst van de websitelink'), ('websiteUrl', 'Website URL', 'Webadres'),
                           ('ctaTekst', 'CTA Link Text', 'Tekst van de actielink'), ('ctaUrl', 'CTA URL', 'Webadres van de actielink')):
        if d[key]:
            team.append(i(key, label, nl, d[key]))
    if logo:
        team += [i('logoAan', 'Include Logo Image', 'Logo tonen', 'ON', 'aan'),
                 i('logo', 'Upload Image', 'Logo uploaden (eerst hier opslaan)', logo.get('naam') or 'logo.png', 'bestand'),
                 i('logoPlek', 'Image Placement', 'Plek van het logo', 'Left of company and user details' if d['logoPlek'] == 'links' else 'Right of company and user details', 'kies'),
                 i('logoHoogte', 'Maximum image height', 'Hoogte van het logo (px)', d['logoHoogte'])]
    if bn:
        team += [i('banner', 'Footer Image', 'Banner uploaden (eerst hier opslaan)', banner.get('naam') or 'banner.png', 'bestand'),
                 i('bannerHoogte', 'Footer Image: Maximum image height', 'Hoogte van de banner (px)', bn['hoogte'])]
        if bn['url']:
            team.append(i('bannerUrl', 'Link the footer image to the following URL', 'Waar de banner naartoe gaat als je erop klikt', bn['url']))
    if d['voettekst']:
        team.append(i('voettekst', 'Footer Text', 'Tekst onder de handtekening', voet_html(d['voettekst'])))
    if d['disclaimer']:
        team.append(i('disclaimer', 'Mandatory Disclaimer', 'Disclaimer onder elke e-mail', d['disclaimer'], tip='Komt onder alle uitgaande mail, ook zonder handtekening.'))
    uit.append({'tab': 'Team Data', 'titel': 'Gegevens van het bedrijf', 'uitleg': 'Klik onderaan op Save Changes als alles erin staat.', 'items': team})
    pers = [i('persoon', 'Enable user-specific signatures for outbound mail', 'Gegevens per medewerker gebruiken', 'ON', 'aan'),
            i('api', 'Use Directory API Access', 'Gegevens uit Microsoft 365 halen', 'ON', 'aan')]
    if d['foto']:
        pers += [i('foto', "Use Directory API Access to include a user's profile photo", 'Foto van de medewerker tonen (uit Microsoft 365)', 'ON', 'aan', 'Wie geen foto heeft, krijgt een handtekening zonder foto.'),
                 i('fotoPlek', 'Image Placement: User Photo Position', 'Plek van de foto', FOTO[d['foto']], 'kies'), i('fotoRond', 'Crop user photo to a circle', 'Foto rond maken', 'ON', 'aan'),
                 i('fotoHoogte', 'Maximum user photo height', 'Hoogte van de foto (px)', d['fotoHoogte'])]
    for v, (_, nl, config) in VELDEN.items():
        if config and v in gebruikt:
            pers.append(i('cfg.' + v, config, nl, 'User Modifiable' if v == 'linkedin' else 'Read-Only', 'kies',
                          'Dit staat niet in Microsoft 365: de medewerker vult het zelf in bij INKY.' if v == 'linkedin' else ''))
    if 'werkdagen' in gebruikt:
        pers.append(i('eigenveld', 'Microsoft Exchange Custom Attributes', 'Werkdagen uit Microsoft 365 halen', 'ON', 'aan',
                      f"De werkdagen staan per medewerker in Custom Attribute {veld}; die vul je hier in bij 'Gegevens van medewerkers'. Wie daar niets heeft staan, krijgt geen regel met werkdagen."))
    rest = [x[2] for v, x in VELDEN.items() if x[2] and v not in gebruikt] + ['Fax Number', 'Pronouns', 'User Licenses', 'Employee Address', 'Custom Link']
    pers.append(i('cfg.rest', ', '.join(rest), 'Deze velden gebruiken we niet', 'Unused', 'kies'))
    uit.append({'tab': 'Users', 'titel': 'Gegevens van de medewerkers', 'uitleg': "Bij User Field Configuration. 'Read-Only' betekent: het komt uit Microsoft 365 en de medewerker kan het niet wijzigen.",
                'items': pers})
    for key, naam, nl in (('nieuw', 'New mail', 'Nieuwe e-mail'), ('antwoord', 'Replies', 'Antwoorden')):
        items = [i(key + '.eigen', 'Use custom arrangement of data fields', 'Zelf de volgorde bepalen', 'ON', 'aan')]
        twee = key == 'nieuw' and bool(kol2)
        if twee:
            items.append(i(key + '.twee', 'Use two columns for custom field configurations', 'Twee kolommen gebruiken', 'ON', 'aan'))
        for kol, velden in (('', [v for v in d[key] if v not in leeg]), *([('r', kol2)] if twee else [])):
            waar = '' if not twee else ' (rechterkolom)' if kol else ' (linkerkolom)'
            for n, v in enumerate(velden):
                items.append(i(f'{key}.{kol}{n}', 'Add new line' if v == 'wit' else 'Add field', f'{n + 1}. {VELDEN[v][1]}{waar}', '' if v == 'wit' else f'Custom Attribute {veld}' if v == 'werkdagen' else VELDEN[v][0], 'doe' if v == 'wit' else 'veld',
                               'Staat dit veld er niet tussen? Zet dan eerst op het tabblad Users de Microsoft Exchange Custom Attributes aan.' if v == 'werkdagen' else ''))
        met_logo, met_voet = bool(logo) and (key == 'nieuw' or d['logoAntwoord']), bool(d['voettekst']) and (key == 'nieuw' or d['voetAntwoord'])
        items += [i(key + '.logo', 'Logo image/photo', 'Logo tonen', 'ON' if met_logo else 'OFF', 'aan' if met_logo else 'uit'),
                  i(key + '.voet', 'Footer text', 'Tekst onderaan tonen', 'ON' if met_voet else 'OFF', 'aan' if met_voet else 'uit')]
        if bn:
            met_banner = key == 'nieuw' or d['bannerAntwoord']
            items.append(i(key + '.banner', 'Footer image', 'Banner tonen', 'ON' if met_banner else 'OFF', 'aan' if met_banner else 'uit'))
        uit.append({'tab': 'Layout', 'titel': f'{nl} ({naam})', 'items': items,
                    'uitleg': 'Zet de velden in deze volgorde. Een veld zonder gegevens laat INKY vanzelf weg.' if key == 'nieuw' else 'Doe daarna precies hetzelfde bij Forwards (doorsturen).'})
    if 'social' in gebruikt:
        uit.append({'tab': 'Layout', 'titel': 'Social media', 'uitleg': '', 'items': [
            i('soc.aan', 'Include block of social media links', 'Social media tonen', 'ON', 'aan'),
            *[i('soc.' + s['p'], f"Add new platform: {s['p']}", s['p'], s['url']) for s in d['socials']],
            i('soc.vorm', 'Display', 'Hoe ze eruitzien', SOCIAL_VORM[d['socialVorm']], 'kies'),
            *([i('soc.kleur', 'Render social media icons in a single, custom color', 'Icoontjes in één kleur', d['socialKleur'])] if d['socialKleur'] and d['socialVorm'] == 'icoon' else [])]})
    uit.append({'tab': 'Layout', 'titel': 'Uiterlijk (Styling & Formatting)', 'uitleg': '', 'items': [
        i('letter', 'Font Family', 'Lettertype', d['letter'], 'kies'), i('grootte', 'Font Size', 'Lettergrootte (pt)', d['grootte'], 'kies'),
        i('kleur', 'Text Color', 'Kleur van de tekst', d['kleur']), i('linkKleur', 'Link Color', 'Kleur van links', d['linkKleur']),
        i('linkStreep', 'Link Underlining', 'Links onderstrepen', 'ON' if d['linkStreep'] else 'OFF', 'aan' if d['linkStreep'] else 'uit'),
        i('naamVet', 'Name Bolding', 'Naam vetgedrukt', 'ON' if d['naamVet'] else 'OFF', 'aan' if d['naamVet'] else 'uit'),
        i('naamGrootte', 'Employee Name > Customize field style > Size (pt)', 'Grootte van de naam', d['naamGrootte'], 'kies'),
        i('naamKleur', 'Employee Name > Customize field style > Color', 'Kleur van de naam', d['naamKleur']),
        *_veldstijl(d, gebruikt, i),
        *([i('lijn', 'Vertical Separator', f"Lijn tussen logo en tekst ({d['lijnDikte']} px breed)", d['lijnKleur'])] if logo and d['lijn'] and d['logoPlek'] == 'links' else []),
        i('achter', 'Background', 'Geen achtergrond (goed leesbaar in donkere modus)', 'No background (better for dark mode)', 'kies'),
        i('breedte', 'Maximum Signature Width', 'Breedte (px)', d['breedte'], 'kies'),
        *([i('vastLabel', 'Phone Number Prefixes: Work phone', 'Letter voor het vaste nummer', d['vastLabel'])] if 'vast' in gebruikt else []),
        *([i('mobielLabel', 'Phone Number Prefixes: Mobile phone', 'Letter voor het 06-nummer', d['mobielLabel'])] if 'mobiel' in gebruikt else [])]})
    uit.append({'tab': 'Settings', 'titel': 'Proberen en daarna voor iedereen', 'uitleg': '', 'items': [
        i('bekijk', 'Show preview', 'Bekijk het voorbeeld, ook met Mail app theme op Dark', '', 'doe'),
        i('proefmail', 'Save Changes', 'Opslaan en een proefmail sturen vanaf één medewerker, naar een adres buiten het bedrijf', '', 'doe', 'Staan het 06-nummer en het vaste nummer erin?'),
        i('iedereen', 'Deployment Mode', 'Klopt alles: aanzetten voor iedereen', 'Required', 'kies')]})
    return uit


# ---------------------------------------------------------------- opslag
def _sleutel(tid) -> str:
    return 'ik-ht:' + str(tid)


def _team(b: dict) -> dict:
    t = next((t for t in IK._klantteams() if t['id'] == str(b.get('teamId') or '')), None)
    if not t:
        raise ApiFout('Kies eerst een klant van INKY.')
    return t


def _lees(tid: str, vers: bool = False) -> dict:
    w = GEDEELD.lees_raw(_sleutel(tid), 0) if vers else GEDEELD.lees_raw(_sleutel(tid))
    try:
        d = json.loads(w) if isinstance(w, str) else (w or {})
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


def _wijzig(tid: str, fn) -> dict:
    def doe(r):
        fn(r)
        return dict(r)
    return wijzig_vers(_sleutel(tid), doe, g=GEDEELD)


def _wie(c: Ctx) -> str:
    from .h_declaratie import mijn_naam
    try:
        return mijn_naam(c.staat)
    except Exception:  # noqa: BLE001 - alleen voor 'aangepast door'
        return ''


def _nu() -> str:
    return datetime.now().strftime('%Y-%m-%dT%H:%M')


_LOGO: dict = {}   # inhoud van het logo per hash (alleen in het geheugen)


def _logo_bewaar(tid: str, data: bytes, h: str) -> dict:
    from .h_declaratie import _graph, _upload
    g, site = _graph()
    naam = re.sub(r'[^\w-]+', '-', tid).strip('-') or 'klant'
    f = _upload(g, site, f'{MAP}/{naam}-{h}.png', data)
    return {'drive': (f.get('parentReference') or {}).get('driveId') or '', 'item': f.get('id') or ''}


def _logo_haal(logo: dict) -> bytes:
    from .clients import GB
    from .h_declaratie import _graph, _graph_vraag
    g, _ = _graph()
    r = _graph_vraag(g.s, 'get', f"{GB}/drives/{logo['drive']}/items/{logo['item']}/content", headers={'Authorization': 'Bearer ' + g._token()}, timeout=60)
    if r.status_code >= 400:
        raise ApiFout(f'Het logo kon niet worden opgehaald ({r.status_code}).', r.status_code)
    return r.content


def _logo(logo: dict | None) -> bytes | None:
    if not logo:
        return None
    if logo['hash'] not in _LOGO:
        data = _logo_haal(logo)
        if not data.startswith(b'\x89PNG'):
            raise ApiFout('Het bewaarde logo is beschadigd. Kies het logo opnieuw.')
        _LOGO[logo['hash']] = data
    return _LOGO[logo['hash']]


def _logo_uit(data_url: str, wat: str = 'logo') -> tuple[bytes, int, int]:
    """PNG uit het scherm controleren -> (inhoud, breedte, hoogte)."""
    m = re.fullmatch(r'data:image/png;base64,([A-Za-z0-9+/=\s]+)', str(data_url or ''))
    try:
        data = base64.b64decode(m.group(1)) if m else b''
    except ValueError:
        data = b''
    if not data.startswith(b'\x89PNG\r\n\x1a\n') or len(data) < 33:
        raise ApiFout(f"{'Dit logo' if wat == 'logo' else 'Deze banner'} is niet leesbaar. Kies een PNG- of JPG-bestand.")
    if len(data) > 400 * 1024:
        raise ApiFout(f"{'Het logo' if wat == 'logo' else 'De banner'} is te groot. Kies een kleiner bestand.")
    return data, int.from_bytes(data[16:20], 'big'), int.from_bytes(data[20:24], 'big')


def _klant_van(staat, team: dict, rec: dict) -> dict | None:
    """Microsoft 365-klant bij dit INKY-team: eigen keuze, anders op naam, anders op een van de domeinen."""
    from .h_omgevingen import tenant_van
    if rec.get('tid'):
        k = tenant_van(staat, tid=rec['tid'])
        if k:
            return k
    k = tenant_van(staat, naam=team['name'])
    for dom in [] if k else team.get('domains') or []:
        k = tenant_van(staat, email='x@' + dom)
        if k:
            break
    return k


def gevraagd_bij(staat, tid: str = '', company: str = '') -> dict | None:
    """Heeft deze klant een beheerde handtekening (klant is akkoord, of hij staat al in INKY)? Dan welke gegevens van een medewerker erin staan:
    {team, velden: [functie, afdeling, vast, mobiel, werkdagen, linkedin, foto], tel, dagenVeld}. None = geen beheerde handtekening. Gebruikt bij een nieuwe medewerker."""
    from .h_rmm import zelfde_naam
    if not IK._sleutels():
        return None
    for t in IK._klantteams():
        r = _lees(t['id'])
        if r.get('stand') not in ('akkoord', 'ingesteld'):
            continue
        k = _klant_van(staat, t, r) if tid else None
        if not (k['id'] == tid if k else zelfde_naam(t['name'], company) if company else False):
            continue
        if not r.get('design'):   # stond al in INKY en is niet overgenomen: de app weet niet welke velden erin staan
            return {'team': t['name'], 'velden': ['functie', 'vast', 'mobiel'], 'tel': 'int', 'zeker': False}
        d = heel(r['design'])
        erin = {*d['nieuw'], *(d.get('kolom2') or []), *d['antwoord'], *(['foto'] if d.get('foto') else [])}
        return {'team': t['name'], 'velden': [v for v in ('functie', 'afdeling', 'vast', 'mobiel', 'werkdagen', 'linkedin', 'foto') if v in erin], 'tel': d.get('tel') or 'int', 'zeker': True,
                **({'dagenVeld': _nr(r.get('dagenVeld')) or 15} if 'werkdagen' in erin else {})}
    return None


def _open(c: Ctx, team: dict):
    """Ctx van de Microsoft 365-klant bij dit INKY-team (opent de klant zo nodig)."""
    from .h_automatisering import _klant_openen
    k = _klant_van(c.staat, team, _lees(team['id']))
    if not k:
        raise ApiFout(f"Ik kan niet vinden welke Microsoft 365-klant bij {team['name']} hoort. Kies hem hieronder zelf.")
    if k.get('access') is False:
        raise ApiFout(f"De app heeft nog geen toegang tot Microsoft 365 van {k.get('name')}. Regel dat eerst bij Microsoft 365 beheer.")
    return Ctx(c.staat, 'ik.ht', _klant_openen(c.staat, k['id'], k.get('name') or team['name']).id)


def _antwoord(c: Ctx, team: dict, rec: dict, met_logo: bool = True) -> dict:
    d, logo, fout, beeld = heel(rec['design']) if rec.get('design') else None, rec.get('logo'), '', ''
    bn, bbeeld = rec.get('banner'), ''
    if met_logo and logo:
        try:
            beeld = 'data:image/png;base64,' + base64.b64encode(_logo(logo)).decode()
        except ApiFout as e:
            fout = str(e)
    if met_logo and bn:
        try:
            bbeeld = 'data:image/png;base64,' + base64.b64encode(_logo(bn)).decode()
        except ApiFout:   # de app tekent hem opnieuw; een eigen afbeelding kies je dan opnieuw
            bn = None
    k = _klant_van(c.staat, team, rec)
    ak = rec.get('akkoord') or {}
    gewijzigd = bool(d and ak and ak.get('vinger') != _vinger(rec['design'], logo, rec.get('banner')))
    return {'team': {'id': team['id'], 'name': team['name'], 'domains': team.get('domains') or []}, 'design': d, 'standaard': {**STANDAARD, 'bedrijf': team['name']},
            'logo': {**{x: logo.get(x) for x in ('w', 'h', 'naam', 'hash')}, 'url': beeld} if logo else None, 'logoFout': fout,
            'banner': {**{x: bn.get(x) for x in ('w', 'h', 'naam', 'hash')}, 'url': bbeeld} if bn else None,
            'versie': int(rec.get('versie') or 0), 'at': rec.get('at') or '', 'by': rec.get('by') or '', 'stand': rec.get('stand') or ('ontwerp' if d else ''),
            'akkoord': {**{x: ak.get(x) for x in ('naam', 'at', 'by')}, 'gewijzigd': gewijzigd} if ak else None,
            'klaar': rec.get('klaar') or {}, 'bestaand': rec.get('bestaand') or None, 'inky': rec.get('inky') or None, 'stappen': stappen(d, team['name'], logo, rec.get('banner'), rec.get('dagenVeld')) if d else [],
            'klant': {'id': k['id'], 'name': k.get('name'), 'access': k.get('access') is not False} if k else None,
            'klanten': sorted(({'id': x['id'], 'name': x.get('name') or ''} for x in (getattr(c.staat, 'klanten', None) or [])), key=lambda x: x['name'].lower()),
            'velden': [{'key': s, 'naam': v[1], 'inky': v[0], 'persoon': bool(v[2]) or s == 'werkdagen'} for s, v in VELDEN.items()], 'letters': LETTERS, 'platforms': PLATFORMS,
            'console': IK.CONSOLE.get((IK._sleutels() or {}).get('region', 'eu'), '')}


# ---------------------------------------------------------------- acties
@api('ik.ht.lijst')
def ht_lijst(c: Ctx, b: dict) -> dict:
    """Alle INKY-klanten met de stand van hun handtekening."""
    _zet_auth(c)
    uit = []
    for t in IK._klantteams():
        r = _lees(t['id'])
        ak, d = r.get('akkoord') or {}, r.get('design')
        n = [x for s in (stappen(d, t['name'], r.get('logo'), r.get('banner'), r.get('dagenVeld')) if d else []) for x in s['items']]
        uit.append({'id': t['id'], 'name': t['name'], 'stand': r.get('stand') or ('ontwerp' if d else ''), 'at': r.get('at') or '', 'by': r.get('by') or '',
                    'akkoord': ak.get('naam') or '', 'gewijzigd': bool(d and ak and ak.get('vinger') != _vinger(d, r.get('logo'), r.get('banner'))),
                    'klaar': sum((r.get('klaar') or {}).get(x['key']) == x['merk'] for x in n), 'totaal': len(n)})
    return {'teams': uit}


@api('ik.uitleg')
def ik_uitleg(c: Ctx, b: dict) -> dict:
    """Uitleg over de gekleurde balken per INKY-klant: de Microsoft 365-klant erbij en wanneer de e-mail met handleiding (w:inky) is verstuurd."""
    from .h_aankondiging import _lees as ak
    _zet_auth(c)
    keer: dict = {}
    for x in ak(bool(b.get('fresh'))).values():
        if x.get('product') == 'w:inky' and x.get('status') in ('verstuurd', 'gepland', 'bezig') and float(x.get('when') or x.get('at') or 0) > float((keer.get(x.get('tid')) or {}).get('when') or 0):
            keer[x['tid']] = {'when': x.get('when') or x.get('at'), 'status': x['status'], 'by': x.get('by') or '', 'n': len(x.get('aan') or [])}
    uit = []
    for t in IK._klantteams():
        k = _klant_van(c.staat, t, _lees(t['id']))
        uit.append({'id': t['id'], 'name': t['name'], 'tid': k['id'] if k else '', 'klant': (k.get('name') or '') if k else '', 'access': bool(k) and k.get('access') is not False, 'sent': keer.get(k['id']) if k else None})
    return {'teams': sorted(uit, key=lambda x: (bool(x['sent']), x['name'].lower()))}


@api('ik.ht.get')
def ht_get(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    t = _team(b)
    return _antwoord(c, t, _lees(t['id'], bool(b.get('fresh'))))


@api('ik.ht.bedrijf')
def ht_bedrijf(c: Ctx, b: dict) -> dict:
    """Bedrijfsgegevens uit Microsoft 365 als begin: naam, adres en website (het standaarddomein)."""
    _zet_auth(c)
    t = _team(b)
    cx = _open(c, t)
    o = (cx.g.get('/organization?$select=displayName,street,postalCode,city,verifiedDomains').get('value') or [{}])[0]
    naam = o.get('displayName') or t['name']
    plaats = ' '.join(x for x in (o.get('postalCode'), o.get('city')) if x)
    adres = ', '.join(x for x in (o.get('street'), plaats) if x)
    dom = next((x['name'] for x in o.get('verifiedDomains') or [] if x.get('isDefault') and not x['name'].endswith('.onmicrosoft.com')), '') or next(iter(t.get('domains') or []), '')
    return {'bedrijf': naam, 'adres': f'{naam}, {adres}' if adres else '', 'websiteTekst': f'www.{dom}' if dom else '', 'websiteUrl': f'https://www.{dom}' if dom else ''}


_SITE: dict = {}   # webadres -> (tijd, uitkomst): tien minuten, zodat een website niet steeds opnieuw bezocht wordt


@api('ik.ht.website')
def ht_website(c: Ctx, b: dict) -> dict:
    """{teamId, url?, beeld?}: openbare website van de klant uitlezen voor een voorstel. Zonder url: het eerste domein van de klant."""
    _zet_auth(c)
    from .h_handtekening_site import lees_website
    t = _team(b)
    if b.get('beeld'):   # het logo uit een geplakte handtekening: alleen een openbaar adres, net als bij een website
        from .h_handtekening_site import _beeld
        return {'logo': _beeld(_url(b['beeld'], 'Logo'))}
    url = _url(b.get('url'), 'Website') or next((f'https://www.{d}' for d in t.get('domains') or []), '')
    if not url:
        raise ApiFout('Vul eerst het webadres van de klant in.')
    oud = _SITE.get(url)
    if oud and time.time() - oud[0] < 600 and not b.get('fresh'):
        r = oud[1]
    else:
        try:
            r = lees_website(url, genoeg=bool(b.get('genoeg')))
        except ApiFout as e:
            if e.status == 429:   # de website vraagt om geduld: het scherm telt af en probeert het vanzelf opnieuw
                return {'wacht': 60}
            raise
        if len(_SITE) > 20:
            _SITE.clear()
        _SITE[url] = (time.time(), r)
    net, soort = tel_net(r['telefoon'])
    goed = []
    for s in r['socials']:
        try:
            goed.append({'p': s['p'], 'url': _url(s['url'], s['p'])})
        except ApiFout:
            continue
    return {**r, 'socials': goed, 'telefoon': net if soort == 'vast' else ''}


@api('ik.ht.opslaan')
def ht_opslaan(c: Ctx, b: dict) -> dict:
    """{teamId, design, versie, logo?, banner?: data-url (nieuw) | '' (weghalen); weggelaten = zo laten; staatZo: dit ontwerp is wat er nu al in INKY staat}"""
    _zet_auth(c)
    t = _team(b)
    d = _schoon(b.get('design') or {})
    oud_rec = _lees(t['id']) if b.get('logo') or b.get('banner') else {}

    def beeld(wat):
        if not b.get(wat):
            return None
        data, w, h = _logo_uit(b[wat], wat)
        hs = hashlib.sha256(data).hexdigest()[:16]
        oud = oud_rec.get(wat) or {}
        plek = {x: oud[x] for x in ('drive', 'item')} if oud.get('hash') == hs and oud.get('item') else _logo_bewaar(t['id'], data, hs)
        veilig = re.sub(r'[^\w-]+', '-', t['name']).strip('-') or 'klant'
        _LOGO[hs] = data
        return {**plek, 'hash': hs, 'w': w, 'h': h, 'naam': f'{wat}-{veilig}.png'}
    nieuw, nieuwb = beeld('logo'), beeld('banner') if d['banner'] else None

    def zet(r):
        if int(r.get('versie') or 0) != int(b.get('versie') or 0):
            raise ApiFout(f"{r.get('by') or 'Een collega'} heeft dit ontwerp net aangepast. Open de klant opnieuw om die versie te zien; jouw wijziging is niet opgeslagen.")
        r.update(design=d, versie=int(r.get('versie') or 0) + 1, at=_nu(), by=_wie(c))
        r.setdefault('stand', 'ontwerp')
        if _nr(b.get('dagenVeld')) and not r.get('dagenVeld') and 'werkdagen' in {*d['nieuw'], *d['kolom2'], *d['antwoord']}:
            r['dagenVeld'] = _nr(b['dagenVeld'])
        if nieuw:
            r['logo'] = nieuw
        elif b.get('logo') == '':
            r.pop('logo', None)
        if nieuwb:
            r['banner'] = nieuwb
        elif b.get('banner') == '' or not d['banner']:
            r.pop('banner', None)
        if not r.get('banner'):
            r['design'] = {**d, 'banner': None}
        if b.get('staatZo') and r.get('bestaand'):   # overgenomen uit INKY: niets meer in te voeren; een latere wijziging zet alleen die stappen weer open
            r['klaar'] = {x['key']: x['merk'] for s in stappen(r['design'], t['name'], r.get('logo'), r.get('banner'), r.get('dagenVeld')) for x in s['items']}
            r['stand'] = 'ingesteld'
    rec = _wijzig(t['id'], zet)
    c.L(f"Handtekening van {t['name']} opgeslagen.")
    return _antwoord(c, t, rec)


@api('ik.ht.klant')
def ht_klant(c: Ctx, b: dict) -> dict:
    """{teamId, tid}: welke Microsoft 365-klant hoort bij dit INKY-team ('' = weer zelf laten zoeken)."""
    _zet_auth(c)
    t = _team(b)
    tid = str(b.get('tid') or '')
    if tid and not any(k['id'] == tid for k in getattr(c.staat, 'klanten', None) or []):
        raise ApiFout('Deze klant staat niet in Microsoft 365 beheer.')
    return _antwoord(c, t, _wijzig(t['id'], lambda r: r.update(tid=tid)))


@api('ik.ht.stand')
def ht_stand(c: Ctx, b: dict) -> dict:
    """{teamId, stand, naam?, bestaand?: true|false = de handtekening staat al in INKY, zonder ontwerp in de app}: voorgelegd aan de klant, akkoord (door wie), ingesteld in INKY, of terug naar ontwerp."""
    _zet_auth(c)
    t = _team(b)
    stand, naam = b.get('stand'), ' '.join(str(b.get('naam') or '').split())[:80]
    if stand not in STANDEN:
        raise ApiFout('Onbekende stand.')
    if stand == 'akkoord' and len(naam) < 2:
        raise ApiFout('Vul in wie van de klant akkoord is.')

    def zet(r):
        if b.get('bestaand') is not None and not r.get('design'):   # alleen vastleggen wat er al is: bij de klant verandert niets
            r.pop('bestaand', None)
            r.pop('stand', None)
            if b['bestaand']:
                r.update(bestaand={'at': _nu(), 'by': _wie(c)}, stand='ingesteld', at=_nu(), by=_wie(c))
            return
        if not r.get('design'):
            raise ApiFout('Maak en bewaar eerst een ontwerp.')
        if stand == 'ingesteld':   # staat zo in INKY: alle stappen zijn gedaan; een latere wijziging zet alleen die stap weer open
            r['klaar'] = {x['key']: x['merk'] for s in stappen(r['design'], t['name'], r.get('logo'), r.get('banner'), r.get('dagenVeld')) for x in s['items']}
        if not (stand == 'akkoord' and r.get('stand') == 'ingesteld'):
            r['stand'] = stand
        if stand == 'akkoord':
            r['akkoord'] = {'naam': naam, 'at': _nu(), 'by': _wie(c), 'vinger': _vinger(r['design'], r.get('logo'), r.get('banner'))}
        elif stand in ('ontwerp', 'voorgelegd'):
            r.pop('akkoord', None)
    return _antwoord(c, t, _wijzig(t['id'], zet))


@api('ik.ht.vink')
def ht_vink(c: Ctx, b: dict) -> dict:
    """{teamId, keys: [...], aan}: stappen afvinken die in INKY staan."""
    _zet_auth(c)
    t = _team(b)
    keys = {str(k) for k in b.get('keys') or []}

    def zet(r):
        alle = {x['key']: x['merk'] for s in stappen(r.get('design') or dict(STANDAARD), t['name'], r.get('logo'), r.get('banner'), r.get('dagenVeld')) for x in s['items']}
        klaar = {k: v for k, v in (r.get('klaar') or {}).items() if k in alle}
        for k in keys & set(alle):
            if b.get('aan'):
                klaar[k] = alle[k]
            else:
                klaar.pop(k, None)
        r['klaar'] = klaar
    return {'klaar': _wijzig(t['id'], zet).get('klaar') or {}}


# ---------------------------------------------------------------- gegevens van de gebruikers
_NET: dict = {}   # (tenant, gebruiker) -> tijd: net gewijzigd; de lijst van Microsoft loopt dan nog achter, een losse opvraging niet
_U = 'id,displayName,mail,userPrincipalName,jobTitle,department,mobilePhone,businessPhones,assignedLicenses,userType,onPremisesSyncEnabled,accountEnabled,onPremisesExtensionAttributes'


def _persoon(u: dict, vorm: str, veld: int = 15) -> dict:
    mob, vast = str(u.get('mobilePhone') or '').strip(), str(next(iter(u.get('businessPhones') or []), '') or '').strip()
    mn, ms = tel_net(mob, vorm)
    vn, vs = tel_net(vast, vorm)
    return {'id': u['id'], 'name': u.get('displayName') or '', 'mail': u.get('mail') or '', 'title': u.get('jobTitle') or '', 'dept': u.get('department') or '',
            'days': _eigen(u, veld), 'mobile': mob, 'phone': vast, 'mobileNet': mn, 'phoneNet': vn, 'mobileSoort': ms, 'phoneSoort': vs, 'sync': bool(u.get('onPremisesSyncEnabled'))}


@api('ik.ht.gebruikers')
def ht_gebruikers(c: Ctx, b: dict) -> dict:
    """{teamId, tel: int|nat}: medewerkers met een licentie en een postvak, met hun contactgegevens en een nette schrijfwijze van de nummers."""
    _zet_auth(c)
    t = _team(b)
    cx = _open(c, t)
    rij = cx.g.all(f'/users?$filter=accountEnabled eq true&$select={_U}&$top=999')
    nu = time.time()
    vers = [i for (tid, i), w in list(_NET.items()) if tid == cx.tid and nu - w < 900]
    if vers:
        def een(i):
            try:
                return cx.g.get(f'/users/{i}?$select={_U}')
            except ApiFout:
                return None
        with Draden(max_workers=6) as ex:
            los = {u['id']: u for u in ex.map(achtergrond_fn(een), vers) if u}
        rij = [los.get(u['id'], u) for u in rij]
    vorm = 'nat' if b.get('tel') == 'nat' else 'int'
    rec = _lees(t['id'])
    veld = dagen_veld(rij, rec.get('dagenVeld'))
    d = rec.get('design') or {}
    if veld and not rec.get('dagenVeld') and 'werkdagen' in [*(d.get('nieuw') or []), *(d.get('kolom2') or []), *(d.get('antwoord') or [])]:
        _wijzig(t['id'], lambda r: r.setdefault('dagenVeld', veld))   # vanaf nu vast, ook voor nieuwe medewerkers
    uit = [_persoon(u, vorm, veld) for u in rij if u.get('userType') != 'Guest' and u.get('mail') and u.get('assignedLicenses')]
    return {'users': sorted(uit, key=lambda u: u['name'].lower()), 'klant': cx.t.naam, 'dagenVeld': veld}


def _tel_goed(w, wat: str) -> str:
    w = ' '.join(str(w or '').split())
    if w and (not re.fullmatch(r'[+()\d .\-/]{6,40}', w) or len(re.sub(r'\D', '', w)) < 6):
        raise ApiFout(f"{wat}: '{w[:40]}' is geen telefoonnummer.")
    return w


@api('ik.ht.gebruikers.opslaan')
def ht_gebruikers_opslaan(c: Ctx, b: dict) -> dict:
    """{teamId, tel, dagenVeld?, items: [{id, name, title?, dept?, mobile?, phone?, days?}]}: alleen de meegestuurde velden wijzigen in Microsoft 365 van de klant."""
    _zet_auth(c)
    t = _team(b)
    items = [x for x in b.get('items') or [] if isinstance(x, dict) and re.fullmatch(r'[\w.@-]+', str(x.get('id') or ''))]
    if not items:
        raise ApiFout('Er is niets gewijzigd.')
    if len(items) > 500:
        raise ApiFout('Sla maximaal 500 medewerkers tegelijk op.')
    veld = 0
    if any('days' in x for x in items):
        veld = _nr(_lees(t['id']).get('dagenVeld')) or _nr(b.get('dagenVeld'))
        if not veld:
            raise ApiFout('Alle 15 eigen velden in Microsoft 365 van deze klant zijn al in gebruik. De werkdagen kunnen er niet bij.')
    werk = []
    for x in items:   # eerst alles nakijken, dan pas schrijven
        p: dict = {}
        for k, v, n in (('title', 'jobTitle', 128), ('dept', 'department', 64)):
            if k in x:
                p[v] = ' '.join(str(x[k] or '').split())[:n] or None
        wie = str(x.get('name') or 'medewerker')
        if 'mobile' in x:
            p['mobilePhone'] = _tel_goed(x['mobile'], f'{wie}, 06-nummer') or None
        if 'phone' in x:
            w = _tel_goed(x['phone'], f'{wie}, vast nummer')
            p['businessPhones'] = [w] if w else []
        if 'days' in x:
            p['onPremisesExtensionAttributes'] = {f'extensionAttribute{veld}': dagen_tekst(x['days']) or None}
        if p:
            werk.append((str(x['id']), wie, p))
    cx = _open(c, t)
    if veld:
        _wijzig(t['id'], lambda r: r.setdefault('dagenVeld', veld))
    from . import common as C

    def een(w):
        uid, wie, p = w
        try:
            cx.g.patch(f'/users/{uid}', p)
            return uid, ''
        except ApiFout as e:
            if e.status == 403:
                return uid, f'{wie}: Microsoft staat dit niet toe. Vaak is dit een account met beheerrechten; pas het dan aan met een beheerder van de klant zelf.'
            return uid, f'{wie}: {C.uitleg_ad(e)}'
    with Draden(max_workers=4) as ex:
        uitkomst = list(ex.map(een, werk))
    goed = [u for u, f in uitkomst if not f]
    for u in goed:
        _NET[(cx.tid, u)] = time.time()
    if goed:
        C.gebruiker_gewijzigd(cx.tid, *goed)
        cx.t.weg('users')
        c.L(f"Contactgegevens van {len(goed)} medewerker(s) van {t['name']} aangepast in Microsoft 365.")
    return {'ok': goed, 'errors': [f for _, f in uitkomst if f]}


# ---------------------------------------------------------------- bestanden
def _naar_downloads(naam: str, data: bytes) -> Path:
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    stam, ext = naam.rsplit('.', 1)
    for n in range(1, 30):   # bestaat hij al (of staat hij nog open), dan met een volgnummer: nooit iets overschrijven
        pad = map_ / (naam if n == 1 else f'{stam} ({n}).{ext}')
        try:
            with open(pad, 'xb') as f:
                f.write(data)
            return pad
        except FileExistsError:
            if pad.read_bytes() == data:
                return pad
        except OSError as e:
            raise ApiFout(f'Opslaan in {map_} lukt niet: {e.strerror or e}') from e
    raise ApiFout(f'Er staan al te veel bestanden met de naam {stam} in {map_}. Ruim die eerst op.')


@api('ik.ht.klantlijst')
def ht_klantlijst(c: Ctx, b: dict) -> dict:
    """{teamId, velden, items: [{name, mail, title, dept, phone, mobile, days}]}: invullijst voor de klant (Excel) in Downloads."""
    from .h_handtekening_lijst import maak
    _zet_auth(c)
    t = _team(b)
    items = [{k: ' '.join(str(x.get(k) or '').split())[:200] for k in ('name', 'mail', 'title', 'dept', 'phone', 'mobile', 'days')} for x in (b.get('items') or [])[:2000] if isinstance(x, dict)]
    if not items:
        raise ApiFout('Er staan geen medewerkers in de lijst.')
    naam = re.sub(r'[^\w-]+', '-', t['name']).strip('-') or 'klant'
    return {'name': _naar_downloads(f'Gegevens-handtekening-{naam}.xlsx', maak(t['name'], items, [str(v) for v in b.get('velden') or []])).name}


@api('ik.ht.klantlijst.lees')
def ht_klantlijst_lees(c: Ctx, b: dict) -> dict:
    """{name, data (base64)}: de ingevulde lijst als tabtekst; het scherm koppelt de regels aan de medewerkers. Er wordt niets opgeslagen."""
    import zipfile
    from xml.etree.ElementTree import ParseError
    from .h_productimport import _xlsx_tekst
    _zet_auth(c)
    if len(str(b.get('data') or '')) > 7_000_000:
        raise ApiFout('Dit bestand is te groot voor een ingevulde lijst.')
    try:
        ruw = base64.b64decode(str(b.get('data') or ''), validate=True)
        if ruw[:2] == b'PK':
            return {'tekst': _xlsx_tekst(ruw)}
    except (ValueError, KeyError, zipfile.BadZipFile, ParseError):
        raise ApiFout('Dit bestand is niet te lezen. Open het in Excel, sla het op als .xlsx en probeer het opnieuw.') from None
    if not str(b.get('name') or '').lower().endswith(('.csv', '.txt')):
        raise ApiFout('Kies het ingevulde Excel-bestand (.xlsx).')
    try:
        return {'tekst': ruw.decode('utf-8-sig')}
    except UnicodeDecodeError:
        return {'tekst': ruw.decode('cp1252', 'replace')}


@api('ik.ht.logo')
def ht_logo(c: Ctx, b: dict) -> dict:
    """{teamId, wat: logo|banner}: afbeelding op de juiste maat in Downloads zetten, om in INKY te uploaden."""
    _zet_auth(c)
    t = _team(b)
    wat = 'banner' if b.get('wat') == 'banner' else 'logo'
    logo = _lees(t['id']).get(wat)
    if not logo:
        raise ApiFout(f'Er is nog geen {wat} opgeslagen voor deze klant.')
    return {'name': _naar_downloads(logo['naam'], _logo(logo)).name}


@api('ik.ht.pdf')
def ht_pdf(c: Ctx, b: dict) -> dict:
    """{teamId, personen: [{name, title, dept, mail, mobile, phone}]}: voorbeeld voor de klant als PDF in Downloads, en openen."""
    _zet_auth(c)
    from .h_handtekening_pdf import voorbeeld_pdf
    from .h_rapport import _openen
    t = _team(b)
    r = _lees(t['id'])
    if not r.get('design'):
        raise ApiFout('Maak en bewaar eerst een ontwerp.')
    wie = [{**{k: str(x.get(k) or '')[:120] for k in ('name', 'title', 'dept', 'mail', 'mobile', 'phone', 'days')}, 'nep': bool(x.get('nep'))} for x in (b.get('personen') or [])[:3] if isinstance(x, dict) and x.get('name')]
    veilig = re.sub(r'[^\w-]+', '-', t['name']).strip('-') or 'klant'
    pad = _naar_downloads(f'Handtekening-{veilig}-{datetime.now():%Y-%m-%d}.pdf', voorbeeld_pdf(t['name'], heel(r['design']), _logo(r.get('logo')), wie, _logo(r.get('banner'))))
    if not b.get('geenOpen'):
        _openen(pad)
    return {'name': pad.name}
