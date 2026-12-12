"""Aankondigingen aan de medewerkers van een klant per product (v2.148).

Phishingsimulatie, BullPhish ID-training, de wachtwoordmanager (MyGlue) en de onderdelen uit de uitleg (h_uitleg: MFA, labels,
EDR ...): een professionele e-mail in gewone taal, persoonlijk aan elke medewerker ("Beste Anna,"), verstuurd vanuit de mailbox van
wie het stuurt (Graph sendMail met het app-token, h_mail), antwoorden gaan naar de servicedesk. De contactpersoon van de klant krijgt
één kopie met de lijst van ontvangers.

- Nu versturen, of gepland (datum en tijd): geplande aankondigingen staan in de gedeelde gegevens en worden verstuurd door de app van
  de eerste Justdata-medewerker die op dat moment ingelogd is (planner, elke 5 minuten). Dubbel versturen kan niet: de app claimt een
  aankondiging eerst (vers lezen, status 'bezig').
- Opslag (GEDEELD): 'aankondigingen' = {id: metadata zonder inhoud}; de inhoud (HTML) van een geplande aankondiging staat apart in
  'ak:<id>' en wordt na het versturen weggehaald.
- Vanuit een projecttaak (taaktitel past bij het product), vanuit Microsoft 365 > Aankondigingen (losse knop per product) en
  vanuit de inrichting van MyGlue.

`tekst_van()`, `html_van()` en `aan_de_beurt()` zijn pure functies (testbaar).
"""
from __future__ import annotations

import html
import json
import logging
import re
import threading
import time
import uuid
from datetime import datetime

from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger('m365beheer')

# key, titel, onderwerp, inleiding, wat, waarom, merk, doe (lijst), hulp, taak (regex op taaktitels), velden (invulbaar in het venster)
PRODUCTEN = [
    {'key': 'phishing', 'title': 'Phishingsimulatie: oefenmails',
     'onderwerp': 'Oefenen met nep-mails: zo herken je phishing',
     'inleiding': '{klant} laat de komende tijd af en toe oefenmails versturen die lijken op echte phishingmails. Zo oefenen we samen met het herkennen van nep-mails.',
     'wat': 'Een oefenmail ziet eruit als een gewone mail, bijvoorbeeld een pakketje dat niet bezorgd kon worden of een wachtwoord dat verloopt. De mail is ongevaarlijk.',
     'waarom': 'Bijna elke aanval begint met een mail. Hoe beter we nep-mails herkennen, hoe kleiner de kans dat een echte aanval lukt. Het gaat om leren, niet om controleren.',
     'merk': 'Je weet niet wanneer een oefenmail komt; dat is de bedoeling. Klik je op een link in een oefenmail, dan zie je direct een korte uitleg waaraan je de mail had kunnen herkennen.',
     'doe': ['Lees mails met aandacht: klopt de afzender, verwacht je deze mail, wordt er druk gezet?',
             'Twijfel je? Klik niet, maar meld de mail met de knop "Phishing melden" in Outlook of stuur hem door naar de servicedesk.',
             'Heb je toch geklikt op een oefenmail? Geen probleem: lees de uitleg. Niemand krijgt hier last van.'],
     'hulp': 'Twijfel je over een mail, ook een echte? Neem contact op met de servicedesk: {servicedesk}.',
     'taak': r'phishing|simulatie|nulmeting', 'velden': [{'k': 'start', 'l': 'Vanaf (optioneel, bijv. "januari")'}]},
    {'key': 'training', 'title': 'Security awareness-training (BullPhish ID)',
     'onderwerp': 'Korte online trainingen over veilig werken',
     'inleiding': '{klant} start met korte online trainingen over veilig werken: herkennen van phishing, sterke wachtwoorden en veilig omgaan met gegevens.',
     'wat': 'Je krijgt per e-mail een uitnodiging van BullPhish ID met een persoonlijke link naar een korte training (een video met een paar vragen). Een account aanmaken of een wachtwoord is niet nodig.',
     'waarom': 'De meeste beveiligingsincidenten beginnen bij een mens die op het verkeerde moment op de verkeerde link klikt. Een paar minuten per keer maakt een groot verschil.',
     'merk': 'Ongeveer eens per maand een uitnodiging voor een training van 5 tot 10 minuten. Je krijgt een herinnering als je hem nog niet hebt gedaan.',
     'doe': ['Let op de mail van BullPhish ID (afzender met "BullPhish" of "Security Awareness"); die is echt en komt namens {klant}.',
             'Klik op de link en rond de training af{deadline_tekst}.', 'Lukt het niet of is de link verlopen? Laat het de servicedesk weten.'],
     'hulp': 'Vragen over de training? Neem contact op met de servicedesk: {servicedesk}.',
     'taak': r'awareness|bullphish|training|trainingsplan|campagne', 'velden': [{'k': 'deadline', 'l': 'Afronden voor (optioneel, bijv. 31 januari)'}]},
    {'key': 'myglue', 'title': 'Wachtwoordmanager (MyGlue)',
     'onderwerp': 'Je nieuwe wachtwoordmanager: MyGlue',
     'inleiding': '{klant} gaat werken met de wachtwoordmanager MyGlue. Daarin bewaar je wachtwoorden veilig, en deel je wachtwoorden van het team zonder ze rond te mailen.',
     'wat': 'MyGlue is een beveiligde kluis voor wachtwoorden. Er zijn gedeelde mappen voor je team of afdeling, en persoonlijke wachtwoorden die alleen jij kunt zien.',
     'waarom': 'Wachtwoorden in de browser, in een Excel-bestand of op een briefje zijn makkelijk te stelen. In MyGlue zijn ze versleuteld, beveiligd met een tweede stap, en alleen zichtbaar voor wie ze nodig heeft.',
     'merk': 'Je krijgt een uitnodiging per e-mail van MyGlue (IT Glue). Daarna log je in met je werkadres en stel je een tweede stap in. Met de browserextensie vul je wachtwoorden met één klik in op websites; op je iPhone of iPad gebruik je de MyGlue-app.',
     'doe': ['Open de uitnodiging van MyGlue en maak je account aan (gebruik een nieuw, sterk wachtwoord dat je nergens anders gebruikt).',
             'Stel de tweede stap in met de Authenticator-app op je telefoon.',
             '{extensie_stap}',
             'Klik op het puzzelstukje rechtsboven in de browser en zet MyGlue vast (punaise), zodat het pictogram altijd zichtbaar is. Klik erop en log in met je MyGlue-account{adres_tekst}.',
             'Op je iPhone of iPad: installeer de app MyGlue uit de App Store (link hieronder) en log in. Op Android is er geen MyGlue-app: open MyGlue in de browser van je telefoon{adres_tekst}.',
             'Zet wachtwoorden die je nu in de browser of in een bestand bewaart over naar MyGlue (daar sturen we een aparte handleiding over), en verwijder ze daarna uit de browser.'],
     'hulp': 'Hulp bij het instellen of overzetten? Neem contact op met de servicedesk: {servicedesk}.',
     'links': [('MyGlue-extensie voor Microsoft Edge', 'https://microsoftedge.microsoft.com/addons/detail/cmlcidhhlakmcjlleagkjefaolnggpgh'),
               ('MyGlue-extensie voor Google Chrome', 'https://chromewebstore.google.com/detail/myglue-chrome-extension/bfcdaalpeodhimbiipneeaoeogkkminc'),
               ('MyGlue-add-on voor Firefox', 'https://addons.mozilla.org/firefox/addon/myglue-add-on-for-firefox/'),
               ('MyGlue-app voor iPhone en iPad (App Store)', 'https://apps.apple.com/nl/app/myglue/id1334883072')],
     'taak': r'wachtwoordmanager|myglue|kluis|kluizen|wachtwoorden migreren',
     'velden': [{'k': 'extensie', 'l': 'Extensie en app worden via Intune geïnstalleerd', 'opties': ['nee', 'ja']},
                {'k': 'adres', 'l': 'MyGlue-adres van de klant (optioneel, bijv. https://klant.myglue.com)'}]},
    {'key': 'myglue-import', 'title': 'Wachtwoorden importeren in MyGlue',
     'onderwerp': 'Handleiding: je wachtwoorden overzetten naar MyGlue',
     'inleiding': 'Met deze handleiding zet je bestaande wachtwoorden (uit je browser of een Excel-bestand) in één keer over naar MyGlue, de wachtwoordmanager van {klant}.',
     'wat': 'Je maakt een bestand (CSV) met je wachtwoorden en leest dat in MyGlue in. Daarna staan ze in de juiste map: {voor_wat}',
     'waarom': 'Zo hoef je niet alles over te typen, en staan de wachtwoorden daarna niet meer onbeveiligd in je browser of in een bestand.',
     'merk': 'Na het inlezen krijg je een e-mail van IT Glue met de uitkomst. Inlezen kan als je in MyGlue mag bewerken; lukt het niet, dan doet de servicedesk het voor je.',
     'doe': ['Wachtwoorden uit Microsoft Edge: open edge://wallet/passwords, klik op de drie puntjes bij Wachtwoorden en kies "Wachtwoorden exporteren". Uit Google Chrome: open chrome://password-manager/settings en kies "Wachtwoorden exporteren". Uit Excel: zet de kolommen naam, gebruikersnaam, wachtwoord, website en notities naast elkaar en sla op als "CSV UTF-8".',
             'Open MyGlue, ga naar {klant} en klik links op Passwords (Wachtwoorden). Klik op Import en kies je bestand.',
             'Zet "Allow partial import" aan (dan gaan de goede regels door als er één niet klopt). Koppel de kolommen: name = naam, username = gebruikersnaam, password = wachtwoord, url = website, notes = notities. Kolommen die er niet bij horen zet je op Ignore. Klik op Run Import.',
             '{voor_stap}',
             'Verwijder het CSV-bestand meteen (ook uit Downloads en de prullenbak): er staan je wachtwoorden leesbaar in.',
             'Verwijder de wachtwoorden daarna uit je browser en zet "Aanbieden om wachtwoorden op te slaan" uit. Vanaf nu vult de MyGlue-extensie ze in.'],
     'hulp': 'Liever dat wij het doen, of gaat er iets mis? Neem contact op met de servicedesk: {servicedesk}.',
     'links': [('Uitleg van IT Glue over het importeren', 'https://help.itglue.kaseya.com/help/Content/1-admin/import-and-export/importing-passwords.html')],
     'taak': r'wachtwoorden (importeren|overzetten|migreren)|import.*myglue',
     'velden': [{'k': 'voor', 'l': 'Voor wie zijn de wachtwoorden?', 'opties': ['organisatie', 'afdeling', 'persoon']},
                {'k': 'map', 'l': 'Naam van de map (bij afdeling of team, bijv. Administratie)'}]},
]


def _uitleg_producten() -> list[dict]:
    """De onderdelen uit de uitleg (h_uitleg) als product, met key 'u:<key>' (phishing zit er hierboven al uitgebreider in)."""
    try:
        from .h_uitleg import ONDERDELEN
    except Exception:  # noqa: BLE001
        return []
    return [{'key': 'u:' + o['key'], 'title': o['title'], 'onderwerp': o['title'], 'inleiding': '{klant} voert een verandering door die je merkt: ' + o['title'][0].lower() + o['title'][1:] + '.',
             'wat': o['wat'], 'waarom': o['waarom'], 'merk': o['merk'], 'doe': list(o['doe']), 'hulp': o.get('hulp') or 'Vragen? Neem contact op met de servicedesk: {servicedesk}.',
             'taak': o.get('taak') or '', 'velden': []} for o in ONDERDELEN if o['key'] != 'phishing']


def producten() -> list[dict]:
    return PRODUCTEN + _uitleg_producten()


def product(key: str) -> dict:
    p = next((x for x in producten() if x['key'] == key), None)
    if not p:
        raise ApiFout('Onbekend onderwerp voor de aankondiging.')
    return p


def _vul(t: str, w: dict) -> str:
    return re.sub(r'\{(\w+)\}', lambda m: str(w.get(m.group(1), m.group(0))), t)


def tekst_van(p: dict, waarden: dict, extra: str = '') -> dict:
    """Pure functie: de teksten met ingevulde waarden. waarden: klant, servicedesk, deadline, start, extensie."""
    w = dict(waarden)
    w['deadline_tekst'] = f" vóór {w['deadline']}" if w.get('deadline') else ''
    auto = str(w.get('extensie') or '').lower().startswith('j')
    w['extensie_tekst'] = '; dat doet de servicedesk automatisch op je werkplek' if auto else ''
    w['extensie_stap'] = ('De MyGlue-extensie komt vanzelf in Edge en Chrome op je werkcomputer (dat regelt de servicedesk). Zie je hem na een dag nog niet? Installeer hem dan zelf via de link hieronder.'
                          if auto else 'Installeer de MyGlue-extensie in je browser via de link hieronder: Microsoft Edge, Google Chrome of Firefox. Klik op "Toevoegen" of "Downloaden".')
    w['adres_tekst'] = f" ({w['adres']})" if str(w.get('adres') or '').startswith('http') else ''
    voor = str(w.get('voor') or 'organisatie')
    m = str(w.get('map') or '').strip() or 'je afdeling of team'
    w['voor_wat'] = {'organisatie': 'de map Algemeen, voor iedereen in de organisatie.', 'afdeling': f'de map {m}, alleen voor die afdeling of dat team.',
                     'persoon': 'je persoonlijke wachtwoorden, die alleen jij ziet.'}.get(voor, '')
    w['voor_stap'] = {'organisatie': 'Selecteer de nieuwe wachtwoorden en zet ze in de map Algemeen (voor iedereen in de organisatie). Controleer of er geen persoonlijke wachtwoorden tussen zitten.',
                      'afdeling': f'Selecteer de nieuwe wachtwoorden en zet ze in de map {m}: dan zien alleen collega\'s van {m} ze. Maak per afdeling of team een eigen bestand.',
                      'persoon': 'Let op: persoonlijke wachtwoorden kun je niet importeren. Voeg ze toe met de MyGlue-extensie (bij het opslaan "Personal Password" op Yes) of in MyGlue met "Only me" bij de beveiliging. Importeer alleen wachtwoorden die je met collega\'s deelt.'}.get(voor, '')
    inl = _vul(p['inleiding'], w) + (f" Dat begint {w['start']}." if w.get('start') and p['key'] == 'phishing' else '')
    return {'onderwerp': _vul(p['onderwerp'], w), 'inleiding': inl, 'wat': _vul(p['wat'], w), 'waarom': _vul(p['waarom'], w), 'merk': _vul(p['merk'], w),
            'doe': [y for y in (_vul(x, w) for x in p['doe']) if y.strip()], 'hulp': _vul(p['hulp'], w), 'extra': extra.strip(),
            'links': [{'label': a, 'url': b} for a, b in p.get('links') or []]}


def html_van(t: dict, klant: str, afzender: str) -> str:
    """Pure functie: nette HTML-mail (tabellen en inline stijl, leest goed in Outlook). {voornaam} wordt per ontvanger ingevuld."""
    from .h_mail import DONKER, KLEUR, LEI
    e = html.escape

    def blok(kop, tekst):
        return (f'<tr><td style="padding:14px 0 0"><div style="font-size:13px;font-weight:bold;color:{KLEUR};text-transform:uppercase;letter-spacing:.4px">{e(kop)}</div>'
                f'<div style="margin-top:4px;color:{LEI};font-size:14px;line-height:1.55">{tekst}</div></td></tr>')
    doe = ''.join(f'<li style="margin:0 0 6px">{e(x)}</li>' for x in t['doe'])
    extra = (f'<tr><td style="padding:14px 0 0"><div style="padding:12px 14px;background:#f2f6f9;border-left:3px solid {KLEUR};color:{LEI};font-size:14px;line-height:1.5">'
             f"{'<br>'.join(e(x) for x in t['extra'].splitlines())}</div></td></tr>") if t.get('extra') else ''
    links = blok('Downloaden en meer informatie', ''.join(
        f'<div style="margin:6px 0"><a href="{e(x["url"])}" style="color:{KLEUR};font-weight:bold;text-decoration:underline">{e(x["label"])}</a></div>' for x in t['links'])) if t.get('links') else ''
    return (f'<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{e(t["onderwerp"])}</title></head>'
            f'<body style="margin:0;padding:0;background:#eef2f5"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef2f5">'
            f'<tr><td align="center" style="padding:24px 12px"><table role="presentation" width="600" cellpadding="0" cellspacing="0" '
            f'style="max-width:600px;width:100%;background:#ffffff;border-radius:10px;overflow:hidden;font-family:Lato,Segoe UI,Arial,sans-serif">'
            f'<tr><td style="background:{KLEUR};padding:16px 24px;color:#ffffff;font-size:13px">Namens <b>{e(klant)}</b> &middot; Justdata ICT</td></tr>'
            f'<tr><td style="padding:24px"><h1 style="margin:0 0 12px;font-size:20px;color:{DONKER}">{e(t["onderwerp"])}</h1>'
            f'<p style="margin:0 0 4px;color:{LEI};font-size:14px">Beste {{voornaam}},</p>'
            f'<p style="margin:8px 0 0;color:{LEI};font-size:14px;line-height:1.55">{e(t["inleiding"])}</p>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">'
            f'{blok("Wat is het?", e(t["wat"]))}{blok("Waarom?", e(t["waarom"]))}{blok("Wat merk je?", e(t["merk"]))}'
            f'{blok("Wat moet je doen?", f"<ol style=\'margin:4px 0 0;padding-left:20px\'>{doe}</ol>")}{links}{extra}{blok("Hulp nodig?", e(t["hulp"]))}</table>'
            f'<p style="margin:22px 0 0;color:{LEI};font-size:14px">Met vriendelijke groet,<br><b>{e(afzender)}</b><br>Justdata ICT, namens {e(klant)}</p></td></tr>'
            f'</table></td></tr></table></body></html>')


def _voornaam(naam: str, mail: str) -> str:
    n = str(naam or '').strip().split()
    if n and not re.search(r'[@\d]', n[0]):
        return n[0]
    return 'collega'


def aan_de_beurt(lijst: dict, nu: float, ik: str) -> list[str]:
    """Pure functie: geplande aankondigingen waarvan het moment voorbij is (oudste eerst)."""
    uit = []
    for i, x in lijst.items():
        if x.get('status') == 'gepland' and float(x.get('when') or 0) <= nu:
            uit.append((float(x.get('when') or 0), i))
    return [i for _, i in sorted(uit)]


# ---------------------------------------------------------------- opslag
SLEUTEL = 'aankondigingen'


def _lees(vers: bool = False) -> dict:
    from .h_backup import GEDEELD
    try:
        return json.loads(GEDEELD.lees_raw(SLEUTEL, 0 if vers else 60) or '{}')
    except ApiFout:
        raise
    except Exception:  # noqa: BLE001
        return {}


def _zet(ak_id: str, waarde: dict | None) -> None:
    from .h_backup import GEDEELD
    alles = json.loads(GEDEELD.lees_raw(SLEUTEL, 0) or '{}')   # vers lezen vóór schrijven
    if waarde is None:
        alles.pop(ak_id, None)
    else:
        alles[ak_id] = waarde
    # alleen het laatste jaar bewaren
    grens = time.time() - 365 * 86400
    alles = {k: v for k, v in alles.items() if float(v.get('when') or v.get('at') or 0) > grens or v.get('status') == 'gepland'}
    GEDEELD.schrijf_raw(SLEUTEL, json.dumps(alles, ensure_ascii=False))


def _inhoud_zet(ak_id: str, inhoud: dict | None) -> None:
    from .h_backup import GEDEELD
    GEDEELD.schrijf_raw('ak:' + ak_id, json.dumps(inhoud, ensure_ascii=False) if inhoud is not None else None)


def _inhoud(ak_id: str) -> dict:
    from .h_backup import GEDEELD
    return json.loads(GEDEELD.lees_raw('ak:' + ak_id, 0) or '{}')


# ---------------------------------------------------------------- klant, ontvangers en versturen
def _klant(c: Ctx, b: dict):
    """(tenant-context, klantnaam, companyId): de geopende klant, of de klant van het project (companyId)."""
    from .context import Ctx as _Ctx
    if b.get('companyId') not in (None, '') or b.get('company') or b.get('tid'):
        from .h_automatisering import _klant_openen
        from .h_omgevingen import tenant_van
        k = tenant_van(c.staat, b.get('companyId') if b.get('companyId') not in (None, '') else None, str(b.get('company') or ''), tid=str(b.get('tid') or ''))
        if not k and b.get('tid'):
            k = tenant_van(c.staat, None, str(b.get('company') or ''))
        if not k:
            raise ApiFout(f"{b.get('company') or 'Deze klant'} staat niet in Microsoft 365 beheer (geen GDAP-relatie of niet gekoppeld).")
        if k.get('access') is False:
            raise ApiFout(f"Geen toegang tot Microsoft 365 van {k.get('name') or b.get('company')} (GDAP). Regel eerst de toegang in het klantenoverzicht.")
        t = _klant_openen(c.staat, k['id'], k.get('name') or b.get('company') or '')
        return _Ctx(c.staat, 'ak', t.id), str(b.get('company') or k.get('name') or ''), b.get('companyId')
    t = c.t
    cid = None
    try:
        from .h_koppel import klant
        cid = klant(c.staat, tid=t.id).get('companyId')
    except Exception:  # noqa: BLE001
        pass
    return c, str(getattr(t, 'naam', '') or ''), cid


def _medewerkers(cx: Ctx) -> list[dict]:
    rij = cx.g.all("/users?$filter=accountEnabled eq true&$select=id,displayName,mail,userPrincipalName,department,jobTitle,assignedLicenses,userType&$top=999")
    uit = []
    for u in rij:
        mail = u.get('mail') or ''
        if u.get('userType') == 'Guest' or not mail or not u.get('assignedLicenses'):
            continue
        uit.append({'id': u['id'], 'name': u.get('displayName') or mail, 'mail': mail, 'department': u.get('department') or '', 'job': u.get('jobTitle') or ''})
    return sorted(uit, key=lambda x: x['name'].lower())


def _contact(cid) -> dict | None:
    """Hoofdcontactpersoon van het Autotask-bedrijf (voor de kopie)."""
    if cid in (None, ''):
        return None
    try:
        from . import h_autotask as A
        at = A._at()
        r = at.query('Contacts', [{'op': 'eq', 'field': 'companyID', 'value': int(cid)}, {'op': 'eq', 'field': 'isActive', 'value': 1}], max_=200)
        r = [x for x in r if x.get('emailAddress')]
        best = next((x for x in r if x.get('primaryContact')), None) or (r[0] if len(r) == 1 else None)
        return {'name': f"{best.get('firstName') or ''} {best.get('lastName') or ''}".strip(), 'mail': best['emailAddress']} if best else None
    except Exception as e:  # noqa: BLE001
        log.info('Contactpersoon voor aankondiging: %s', str(e)[:120])
        return None


def _servicedesk() -> str:
    try:
        from .h_projectklant import _justdata
        j = _justdata()
        return ' of '.join(x for x in (j.get('servicedeskTel'), j.get('servicedeskMail')) if x)
    except Exception:  # noqa: BLE001
        return 'support@justdata.nl'


def _antwoordadres() -> str:
    try:
        from .h_projectklant import _justdata
        return _justdata().get('servicedeskMail') or ''
    except Exception:  # noqa: BLE001
        return ''


def _versturen(van: str, inhoud: dict, aan: list[dict], cc: list[str]) -> tuple[int, list[str]]:
    """Per ontvanger een persoonlijke mail; de kopie-ontvangers krijgen één mail met de lijst. (aantal gelukt, fouten)"""
    from .h_mail import verstuur
    antw = _antwoordadres()
    goed, fout = 0, []
    for o in aan:
        try:
            verstuur(van, [o['mail']], inhoud['onderwerp'], inhoud['html'].replace('{voornaam}', html.escape(_voornaam(o.get('name'), o['mail']))), antwoord=antw)
            goed += 1
        except ApiFout as e:
            if not goed and e.status in (401, 403) or 'mag de app nog niet' in str(e):
                raise
            fout.append(f"{o['mail']}: {str(e)[:120]}")
    if cc and goed:
        lijst = '<br>'.join(html.escape(f"{o.get('name') or ''} <{o['mail']}>") for o in aan)
        kopie = inhoud['html'].replace('{voornaam}', 'collega').replace(
            '<body style="margin:0;padding:0;background:#eef2f5">',
            f'<body style="margin:0;padding:0;background:#eef2f5"><div style="max-width:600px;margin:16px auto 0;padding:12px 16px;background:#fff8e6;'
            f'border:1px solid #f0d58a;border-radius:8px;font-family:Segoe UI,Arial,sans-serif;font-size:13px;color:#323841">Ter informatie: deze aankondiging is '
            f'persoonlijk verstuurd aan {goed} medewerker(s):<br>{lijst}</div>', 1)
        try:
            verstuur(van, cc, 'Kopie: ' + inhoud['onderwerp'], kopie, antwoord=antw)
        except ApiFout as e:
            fout.append(f"kopie: {str(e)[:120]}")
    return goed, fout


def _ik_naam(c: Ctx) -> tuple[str, str]:
    from .h_projectklant import _ik
    d = _ik(c)
    return d.get('name') or '', d.get('mail') or ''


# ---------------------------------------------------------------- API
@api('ak.producten')
def ak_producten(c: Ctx, b: dict) -> dict:
    return {'items': [{'key': p['key'], 'title': p['title'], 'taak': p['taak'], 'velden': p['velden'], 'eigen': not p['key'].startswith('u:')} for p in producten()]}


@api('ak.voorbereiden')
def ak_voorbereiden(c: Ctx, b: dict) -> dict:
    """{product, companyId?, company?}: medewerkers, contactpersoon en de tekst (voorbeeld)."""
    p = product(str(b.get('product') or ''))
    cx, klant, cid = _klant(c, b)
    mw = _medewerkers(cx)
    con = _contact(cid)
    t = tekst_van(p, {'klant': klant, 'servicedesk': _servicedesk()})
    eerder = [x for x in _lees().values() if x.get('tid') == cx.t.id and x.get('product') == p['key']]
    return {'product': {'key': p['key'], 'title': p['title'], 'velden': p['velden']}, 'klant': klant, 'tid': cx.t.id, 'medewerkers': mw, 'contact': con,
            'tekst': t, 'eerder': sorted(eerder, key=lambda x: -float(x.get('when') or 0))[:5]}


@api('ak.voorbeeld')
def ak_voorbeeld(c: Ctx, b: dict) -> dict:
    p = product(str(b.get('product') or ''))
    naam, _ = _ik_naam(c)
    t = tekst_van(p, {**(b.get('velden') or {}), 'klant': str(b.get('klant') or ''), 'servicedesk': _servicedesk()}, str(b.get('extra') or ''))
    return {'html': html_van(t, str(b.get('klant') or ''), naam or 'Justdata').replace('{voornaam}', 'Anna'), 'onderwerp': t['onderwerp']}


@api('ak.versturen')
def ak_versturen(c: Ctx, b: dict) -> dict:
    """{product, companyId?|geopende klant, aan: [{mail, name}], cc: [mail], velden, extra, when?: epoch-seconden, projectId?, taskId?}"""
    p = product(str(b.get('product') or ''))
    cx, klant, cid = _klant(c, b)
    aan = [{'mail': str(x['mail']).strip(), 'name': str(x.get('name') or '')} for x in b.get('aan') or [] if str(x.get('mail') or '').strip()]
    if not aan:
        raise ApiFout('Kies minstens één medewerker.')
    if len(aan) > 500:
        raise ApiFout('Maximaal 500 ontvangers per aankondiging.')
    cc = [str(x).strip() for x in b.get('cc') or [] if str(x).strip()]
    naam, van = _ik_naam(c)
    if not van:
        raise ApiFout('Je e-mailadres is niet bekend; log opnieuw in.')
    t = tekst_van(p, {**(b.get('velden') or {}), 'klant': klant, 'servicedesk': _servicedesk()}, str(b.get('extra') or ''))
    inhoud = {'onderwerp': t['onderwerp'], 'html': html_van(t, klant, naam or 'Justdata')}
    when = float(b.get('when') or 0)
    ak_id = uuid.uuid4().hex[:12]
    meta = {'id': ak_id, 'tid': cx.t.id, 'klant': klant, 'companyId': cid, 'product': p['key'], 'title': p['title'], 'onderwerp': t['onderwerp'],
            'aan': aan, 'cc': cc, 'van': van, 'by': naam or van, 'at': time.time(), 'projectId': b.get('projectId'), 'taskId': b.get('taskId')}
    if when > time.time() + 120:
        _inhoud_zet(ak_id, inhoud)
        _zet(ak_id, {**meta, 'when': when, 'status': 'gepland'})
        moment = datetime.fromtimestamp(when).strftime('%d-%m-%Y %H:%M')
        c.L(f"Aankondiging '{p['title']}' gepland op {moment} voor {len(aan)} medewerker(s) van {klant.rstrip('.')}.")
        return {'text': f'Gepland op {moment} voor {len(aan)} medewerker(s). De app van een ingelogde collega verstuurt hem op dat moment.', 'id': ak_id}
    goed, fout = _versturen(van, inhoud, aan, cc)
    _zet(ak_id, {**meta, 'when': time.time(), 'status': 'verstuurd' if goed else 'fout', 'sent': goed, 'errors': fout[:20]})
    c.L(f"Aankondiging '{p['title']}' verstuurd aan {goed} medewerker(s) van {klant.rstrip('.')}" + (f'; {len(fout)} niet gelukt' if fout else '') + '.')
    return {'text': f'Verstuurd aan {goed} medewerker(s)' + (f'; niet gelukt: {"; ".join(fout[:3])}' if fout else '.'), 'sent': goed, 'errors': fout}


@api('ak.lijst')
def ak_lijst(c: Ctx, b: dict) -> dict:
    """Aankondigingen van de geopende klant (of van alle klanten met alle=True)."""
    alles = _lees(bool(b.get('vers')))
    tid = None if b.get('alle') else c.t.id
    lijst = [{k: v for k, v in x.items() if k not in ('aan',)} | {'aantal': len(x.get('aan') or [])} for x in alles.values() if tid is None or x.get('tid') == tid]
    return {'items': sorted(lijst, key=lambda x: -float(x.get('when') or 0))}


@api('ak.annuleren')
def ak_annuleren(c: Ctx, b: dict) -> dict:
    alles = _lees(True)
    x = alles.get(str(b['id']))
    if not x or x.get('status') != 'gepland':
        raise ApiFout('Deze aankondiging is niet (meer) gepland.')
    _zet(x['id'], {**x, 'status': 'geannuleerd', 'cancelledBy': _ik_naam(c)[0]})
    _inhoud_zet(x['id'], None)
    c.L(f"Geplande aankondiging '{x.get('title')}' voor {x.get('klant')} geannuleerd.")
    return {}


# ---------------------------------------------------------------- planner
_PLANNER: dict = {}
PLAN_SEC = 300


def _ronde(staat) -> None:
    from .h_mail import afzender
    ik = afzender(staat)
    for ak_id in aan_de_beurt(_lees(True), time.time(), ik):
        alles = _lees(True)
        x = alles.get(ak_id)
        if not x or x.get('status') != 'gepland':
            continue
        _zet(ak_id, {**x, 'status': 'bezig', 'claimedBy': ik, 'claimedAt': time.time()})   # claimen: niemand anders pakt hem nog
        try:
            inhoud = _inhoud(ak_id)
            if not inhoud.get('html'):
                raise ApiFout('De inhoud van de aankondiging is niet meer te vinden.')
            goed, fout = _versturen(x['van'], inhoud, x.get('aan') or [], x.get('cc') or [])
            _zet(ak_id, {**x, 'status': 'verstuurd' if goed else 'fout', 'sent': goed, 'errors': fout[:20], 'sentAt': time.time(), 'claimedBy': ik})
            _inhoud_zet(ak_id, None)
            log.info('Geplande aankondiging %s verstuurd aan %d medewerker(s) van %s', x.get('title'), goed, x.get('klant'))
        except Exception as e:  # noqa: BLE001
            _zet(ak_id, {**x, 'status': 'fout', 'errors': [str(e)[:200]], 'claimedBy': ik})
            log.info('Geplande aankondiging %s niet verstuurd: %s', x.get('title'), str(e)[:200])


def planner(staat) -> None:
    """Elke 5 minuten kijken of er een geplande aankondiging aan de beurt is (alleen met een Justdata-login)."""
    _PLANNER['staat'] = staat
    if _PLANNER.get('gestart'):
        return
    _PLANNER['gestart'] = True
    from .clients import achtergrond_fn
    from .rechten import is_justdata

    def loop():
        while True:
            time.sleep(PLAN_SEC)
            st = _PLANNER['staat']
            try:
                if st.auth.ingelogd and is_justdata(st):
                    _ronde(st)
            except Exception as e:  # noqa: BLE001
                log.info('Aankondigingen, planner: %s', str(e)[:160])
    threading.Thread(target=achtergrond_fn(loop), daemon=True, name='aankondigingen').start()
