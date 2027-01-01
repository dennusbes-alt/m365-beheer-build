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
     'merk': 'MyGlue stuurt je een aparte uitnodiging per e-mail (afzender MyGlue of IT Glue). Daarmee maak je je account aan. Daarna log je altijd in via {adres} met je werkadres en een tweede stap. Met de browserextensie vul je wachtwoorden met één klik in op websites; op je iPhone of iPad gebruik je de MyGlue-app.',
     'knop': ('Naar MyGlue: inloggen', '{adres}', 'Nog geen account? Gebruik eerst de knop in de uitnodiging van MyGlue (zie stap 1).'),
     'doe': ['Nieuw bij MyGlue: zoek in je mailbox de uitnodiging van MyGlue (zoek op "MyGlue", kijk ook in Ongewenste e-mail). Klik in die mail op de knop om de uitnodiging te accepteren en maak je account aan met een nieuw, sterk wachtwoord dat je nergens anders gebruikt. Zonder die uitnodiging kun je geen account aanmaken; geen uitnodiging gekregen? Laat het de servicedesk weten, dan sturen we hem opnieuw.',
             'Heb je al een MyGlue-account (bijvoorbeeld van eerder of bij een andere organisatie)? Dan maak je niets nieuws aan: log in via de knop "Naar MyGlue: inloggen" met je werkadres. {klant} staat er dan vanzelf bij. Wachtwoord kwijt? Klik op de inlogpagina op "Forgot password".',
             'Stel de tweede stap in met de Authenticator-app op je telefoon.',
             '{extensie_stap}',
             'Klik op het puzzelstukje rechtsboven in de browser en zet MyGlue vast (punaise), zodat het pictogram altijd zichtbaar is. Klik erop en log in met je MyGlue-account{adres_tekst}.',
             'Op je iPhone of iPad: installeer de app MyGlue uit de App Store (link hieronder) en log in. Op Android is er geen MyGlue-app: open MyGlue in de browser van je telefoon{adres_tekst}.',
             'Zet wachtwoorden die je nu in de browser of in een bestand bewaart over naar MyGlue (daar sturen we een aparte handleiding over), en verwijder ze daarna uit de browser.'],
     'hulp': 'Hulp bij het instellen of overzetten? Neem contact op met de servicedesk: {servicedesk}.',
     'links': [('MyGlue openen (inloggen)', 'https://app.eu.myglue.com'),
               ('MyGlue-extensie voor Microsoft Edge', 'https://microsoftedge.microsoft.com/addons/detail/cmlcidhhlakmcjlleagkjefaolnggpgh'),
               ('MyGlue-extensie voor Google Chrome', 'https://chromewebstore.google.com/detail/myglue-chrome-extension/bfcdaalpeodhimbiipneeaoeogkkminc'),
               ('MyGlue-add-on voor Firefox', 'https://addons.mozilla.org/firefox/addon/myglue-add-on-for-firefox/'),
               ('MyGlue-app voor iPhone en iPad (App Store)', 'https://apps.apple.com/nl/app/myglue/id1334883072')],
     'taak': r'wachtwoordmanager|myglue|kluis|kluizen|wachtwoorden migreren',
     'velden': [{'k': 'extensie', 'l': 'Extensie en app worden via Intune geïnstalleerd', 'opties': ['nee', 'ja']}]},
    {'key': 'myglue-import', 'title': 'Wachtwoorden importeren in MyGlue',
     'onderwerp': 'Handleiding: je wachtwoorden overzetten naar MyGlue',
     'inleiding': 'Met deze handleiding zet je bestaande wachtwoorden (uit je browser of een Excel-bestand) in één keer over naar MyGlue, de wachtwoordmanager van {klant}.',
     'wat': 'Je maakt een bestand (CSV) met je wachtwoorden en leest dat in MyGlue in. Daarna staan ze in de juiste map: {voor_wat}',
     'waarom': 'Zo hoef je niet alles over te typen, en staan de wachtwoorden daarna niet meer onbeveiligd in je browser of in een bestand.',
     'merk': 'Na het inlezen krijg je een e-mail van IT Glue met de uitkomst. Inlezen kan als je in MyGlue mag bewerken; lukt het niet, dan doet de servicedesk het voor je.',
     'doe': ['Wachtwoorden uit Microsoft Edge: open edge://settings/autofill/passwords, klik op de drie puntjes bij Wachtwoorden en kies "Wachtwoorden exporteren". Uit Google Chrome: open chrome://password-manager/settings en kies "Wachtwoorden exporteren". Uit Excel: zet de kolommen naam, gebruikersnaam, wachtwoord, website en notities naast elkaar en sla op als "CSV UTF-8".',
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
    from .h_werkplek_uitleg import PRODUCTEN as WERKPLEK
    return PRODUCTEN + WERKPLEK + _uitleg_producten()


def groep_van(p: dict) -> str:
    from .h_werkplek_uitleg import GROEP_VAN
    return p.get('groep') or GROEP_VAN.get(p['key']) or 'overig'


def keys_van(b: dict) -> list[str]:
    """De gekozen onderwerpen: {products: [...]} of {product}; dubbele weg, volgorde zoals gekozen."""
    ks = [str(x) for x in (b.get('products') or []) if str(x)] or ([str(b['product'])] if b.get('product') else [])
    uit = list(dict.fromkeys(ks))
    if not uit:
        raise ApiFout('Kies minstens één onderwerp.')
    if len(uit) > 25:
        raise ApiFout('Maximaal 25 onderwerpen in één mail.')
    return uit


def velden_van(ps: list[dict]) -> list[dict]:
    """Invulvelden van alle gekozen onderwerpen samen (zelfde veld één keer)."""
    gezien, uit = set(), []
    for p in ps:
        for v in p.get('velden') or []:
            if v['k'] not in gezien:
                gezien.add(v['k'])
                uit.append(v)
    return uit


def product(key: str) -> dict:
    p = next((x for x in producten() if x['key'] == key), None)
    if not p:
        raise ApiFout('Onbekend onderwerp voor de aankondiging.')
    return p


def _vul(t: str, w: dict) -> str:
    return re.sub(r'\{(\w+)\}', lambda m: str(w.get(m.group(1), m.group(0))), t)


MYGLUE_ADRES = 'https://app.eu.myglue.com'


def waarden_van(waarden: dict) -> dict:
    """Pure functie: de invulwaarden (ook afgeleide zoals extensie_stap en voor_stap) voor aankondiging en handleiding."""
    w = dict(waarden)
    from .h_werkplek_uitleg import afgeleid
    afgeleid(w)
    w['deadline_tekst'] = f" vóór {w['deadline']}" if w.get('deadline') else ''
    auto = str(w.get('extensie') or '').lower().startswith('j')
    w['extensie_tekst'] = '; dat doet de servicedesk automatisch op je werkplek' if auto else ''
    w['extensie_stap'] = ('De MyGlue-extensie komt vanzelf in Edge en Chrome op je werkcomputer (dat regelt de servicedesk). Zie je hem na een dag nog niet? Installeer hem dan zelf via de link hieronder.'
                          if auto else 'Installeer de MyGlue-extensie in je browser via de link hieronder: Microsoft Edge, Google Chrome of Firefox. Klik in Edge op "Downloaden" en daarna op "Extensie toevoegen" (in Chrome: "Toevoegen aan Chrome").')
    # MyGlue heeft geen adres per klant: de inlogpagina is vast per regio (Justdata werkt in de EU-omgeving van IT Glue)
    w['adres'] = MYGLUE_ADRES
    w['adres_tekst'] = f' (via {MYGLUE_ADRES})'
    voor = str(w.get('voor') or 'organisatie')
    m = str(w.get('map') or '').strip() or 'je afdeling of team'
    w['voor_wat'] = {'organisatie': 'de map Algemeen, voor iedereen in de organisatie.', 'afdeling': f'de map {m}, alleen voor die afdeling of dat team.',
                     'persoon': 'je persoonlijke wachtwoorden, die alleen jij ziet.'}.get(voor, '')
    w['voor_stap'] = {'organisatie': 'Vink de nieuwe wachtwoorden aan, klik op het pijltje naast het vinkvak en kies Move; kies de map Algemeen (voor iedereen in de organisatie). Controleer of er geen persoonlijke wachtwoorden tussen zitten.',
                      'afdeling': f'Vink de nieuwe wachtwoorden aan, klik op het pijltje naast het vinkvak en kies Move; kies de map {m}: dan zien alleen collega\'s van {m} ze. Maak per afdeling of team een eigen bestand.',
                      'persoon': 'Let op: persoonlijke wachtwoorden kun je niet importeren. Voeg ze toe met de MyGlue-extensie (bij het opslaan "Personal Password" op Yes) of in MyGlue met "Only me" bij de beveiliging. Importeer alleen wachtwoorden die je met collega\'s deelt.'}.get(voor, '')
    return w


def tekst_van(p: dict, waarden: dict, extra: str = '', bijlage: bool = False) -> dict:
    """Pure functie: de teksten met ingevulde waarden. waarden: klant, servicedesk, deadline, start, extensie.
    bijlage = er gaat een handleiding (PDF) mee; de mail verwijst ernaar."""
    w = waarden_van(waarden)
    if p['key'] == 'u:labels' and isinstance(w.get('labelplan'), dict) and (w['labelplan'].get('labels')):   # v2.154: labels van de klant
        from .h_labeluitleg import aankondiging
        p = {**p, **aankondiging(w['labelplan'])}
    inl = _vul(p['inleiding'], w) + (f" Dat begint {w['start']}." if w.get('start') and p['key'] == 'phishing' else '')
    return {'onderwerp': _vul(p['onderwerp'], w), 'inleiding': inl, 'wat': _vul(p['wat'], w), 'waarom': _vul(p['waarom'], w), 'merk': _vul(p['merk'], w),
            'doe': [y for y in (_vul(x, w) for x in p['doe']) if y.strip()], 'hulp': _vul(p['hulp'], w), 'extra': extra.strip(),
            'links': [{'label': a, 'url': b} for a, b in p.get('links') or []], 'bijlage': bool(bijlage),
            'knop': {'label': _vul(p['knop'][0], w), 'url': _vul(p['knop'][1], w), 'onder': _vul(p['knop'][2], w) if len(p['knop']) > 2 else ''} if p.get('knop') else None}


def handleiding_pdf(p: dict, waarden: dict) -> tuple[str, bytes] | None:
    """(bestandsnaam, PDF) van de uitgebreide handleiding bij dit onderwerp, of None als er geen is."""
    from . import h_handleiding as H
    from .h_handleiding_pdf import maak_pdf
    w = waarden_van(waarden)
    h = H.inhoud(p['key'], w)
    if not h:
        return None
    t = tekst_van(p, waarden)
    naam = re.sub(r'[^A-Za-z0-9 -]+', '', t['onderwerp']).strip()[:70] or 'Handleiding'
    return f'Handleiding - {naam}.pdf', maak_pdf(h, t, str(waarden.get('klant') or ''))


def _stap(x: str) -> str:
    """Een stap als HTML: **vet** en regeleinden mogen, de rest wordt veilig gemaakt."""
    return re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', html.escape(x)).replace('\n', '<br>')


def html_van(t: dict, klant: str, afzender: str) -> str:
    """Pure functie: nette HTML-mail (tabellen en inline stijl, leest goed in Outlook). {voornaam} wordt per ontvanger ingevuld."""
    from .h_mail import DONKER, KLEUR, LEI
    e = html.escape

    def blok(kop, tekst):
        return (f'<tr><td style="padding:14px 0 0"><div style="font-size:13px;font-weight:bold;color:{KLEUR};text-transform:uppercase;letter-spacing:.4px">{e(kop)}</div>'
                f'<div style="margin-top:4px;color:{LEI};font-size:14px;line-height:1.55">{tekst}</div></td></tr>')
    doe = ''.join(f'<li style="margin:0 0 6px">{_stap(x)}</li>' for x in t['doe'])
    extra = (f'<tr><td style="padding:14px 0 0"><div style="padding:12px 14px;background:#f2f6f9;border-left:3px solid {KLEUR};color:{LEI};font-size:14px;line-height:1.5">'
             f"{'<br>'.join(e(x) for x in t['extra'].splitlines())}</div></td></tr>") if t.get('extra') else ''
    bijl = (f'<tr><td style="padding:16px 0 0"><div style="padding:12px 14px;background:#e6f5ec;border-left:3px solid #2e9e5b;color:{LEI};font-size:14px;line-height:1.5">'
            f'<b>In de bijlage: een handleiding stap voor stap.</b> Met plaatjes van wat je op je scherm ziet en voorbeelden. Open de PDF en volg de stappen in je eigen tempo.</div></td></tr>') if t.get('bijlage') else ''
    def knop(k):
        if not k:
            return ''
        return (f'<tr><td style="padding:16px 0 4px"><table role="presentation" cellpadding="0" cellspacing="0"><tr><td style="background:{KLEUR};border-radius:6px">'
                f'<a href="{e(k["url"])}" style="display:inline-block;padding:12px 22px;color:#ffffff;font-size:15px;font-weight:bold;text-decoration:none">{e(k["label"])}</a>'
                f'</td></tr></table>' + (f'<div style="margin-top:6px;color:{LEI};font-size:12.5px">{e(k["onder"])}</div>' if k.get('onder') else '') + '</td></tr>')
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
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{knop(t.get("knop"))}'
            f'{blok("Wat is het?", e(t["wat"]))}{blok("Waarom?", e(t["waarom"]))}{blok("Wat merk je?", e(t["merk"]))}'
            f'{bijl}{blok("Wat moet je doen?", f"<ol style=\'margin:4px 0 0;padding-left:20px\'>{doe}</ol>")}{knop(t.get("knop"))}{links}{extra}{blok("Hulp nodig?", e(t["hulp"]))}</table>'
            f'<p style="margin:22px 0 0;color:{LEI};font-size:14px">Met vriendelijke groet,<br><b>{e(afzender)}</b><br>Justdata ICT, namens {e(klant)}</p></td></tr>'
            f'</table></td></tr></table></body></html>')


def samen_html(ts: list[dict], klant: str, afzender: str, onderwerp: str, extra: str = '', bijlagen: int = 0) -> str:
    """Pure functie: één mail met meerdere onderwerpen, elk volledig uitgelegd (wat, waarom, wat merk je, wat doe je, links)."""
    from .h_mail import DONKER, KLEUR, LEI
    e = html.escape

    def blok(kop, tekst):
        return (f'<div style="margin-top:10px"><div style="font-size:12px;font-weight:bold;color:{KLEUR};text-transform:uppercase;letter-spacing:.4px">{e(kop)}</div>'
                f'<div style="margin-top:3px;color:{LEI};font-size:14px;line-height:1.55">{tekst}</div></div>')
    inhoud = ''.join(f'<li style="margin:0 0 4px">{e(t["onderwerp"])}</li>' for t in ts)
    delen = ''
    for i, t in enumerate(ts, 1):
        doe = ''.join(f'<li style="margin:0 0 6px">{_stap(x)}</li>' for x in t['doe'])
        links = ''.join(f'<div style="margin:4px 0"><a href="{e(x["url"])}" style="color:{KLEUR};font-weight:bold;text-decoration:underline">{e(x["label"])}</a></div>' for x in t.get('links') or [])
        delen += (f'<tr><td style="padding:22px 0 0"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>'
                  f'<td width="34" valign="top"><div style="width:28px;height:28px;border-radius:14px;background:{KLEUR};color:#fff;font-weight:bold;font-size:14px;line-height:28px;text-align:center">{i}</div></td>'
                  f'<td valign="top"><div style="font-size:17px;font-weight:bold;color:{DONKER};line-height:1.3;padding-top:3px">{e(t["onderwerp"])}</div>'
                  f'<div style="margin-top:6px;color:{LEI};font-size:14px;line-height:1.55">{e(t["inleiding"])}</div>'
                  f'{blok("Wat is het?", e(t["wat"]))}{blok("Waarom?", e(t["waarom"]))}{blok("Wat merk je?", e(t["merk"]))}'
                  f'{blok("Wat moet je doen?", f"<ol style=\'margin:4px 0 0;padding-left:20px\'>{doe}</ol>")}'
                  + (f'<div style="margin-top:12px"><a href="{e(t["knop"]["url"])}" style="display:inline-block;padding:10px 18px;background:{KLEUR};border-radius:6px;color:#ffffff;font-size:14px;font-weight:bold;text-decoration:none">{e(t["knop"]["label"])}</a></div>' if t.get('knop') else '')
                  + f'{blok("Links", links) if links else ""}'
                  f'{blok("Handleiding", "In de bijlage: <b>Handleiding - " + e(t["onderwerp"]) + "</b> (stap voor stap, met plaatjes).") if t.get("bijlage") else ""}'
                  f'</td></tr></table></td></tr>')
    bijl = (f'<tr><td style="padding:16px 0 0"><div style="padding:12px 14px;background:#e6f5ec;border-left:3px solid #2e9e5b;color:{LEI};font-size:14px;line-height:1.5">'
            f'<b>In de bijlage: {bijlagen} handleiding{"en" if bijlagen != 1 else ""} stap voor stap.</b> Eén per onderwerp, met plaatjes van wat je op je scherm ziet en voorbeelden. '
            f'Neem ze rustig door, in de volgorde hieronder.</div></td></tr>') if bijlagen else ''
    ext = (f'<tr><td style="padding:14px 0 0"><div style="padding:12px 14px;background:#f2f6f9;border-left:3px solid {KLEUR};color:{LEI};font-size:14px;line-height:1.5">'
           f"{'<br>'.join(e(x) for x in extra.splitlines())}</div></td></tr>") if extra.strip() else ''
    hulp = ts[0]['hulp'] if ts else ''
    return (f'<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{e(onderwerp)}</title></head>'
            f'<body style="margin:0;padding:0;background:#eef2f5"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef2f5">'
            f'<tr><td align="center" style="padding:24px 12px"><table role="presentation" width="600" cellpadding="0" cellspacing="0" '
            f'style="max-width:600px;width:100%;background:#ffffff;border-radius:10px;overflow:hidden;font-family:Lato,Segoe UI,Arial,sans-serif">'
            f'<tr><td style="background:{KLEUR};padding:16px 24px;color:#ffffff;font-size:13px">Namens <b>{e(klant)}</b> &middot; Justdata ICT</td></tr>'
            f'<tr><td style="padding:24px"><h1 style="margin:0 0 12px;font-size:20px;color:{DONKER}">{e(onderwerp)}</h1>'
            f'<p style="margin:0 0 4px;color:{LEI};font-size:14px">Beste {{voornaam}},</p>'
            f'<p style="margin:8px 0 0;color:{LEI};font-size:14px;line-height:1.55">Hieronder lees je per onderwerp wat het is, waarom het belangrijk is en wat je moet doen. Het gaat om:</p>'
            f'<ol style="margin:8px 0 0;padding-left:22px;color:{LEI};font-size:14px;line-height:1.5">{inhoud}</ol>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{bijl}{ext}{delen}'
            f'<tr><td style="padding:22px 0 0"><div style="font-size:13px;font-weight:bold;color:{KLEUR};text-transform:uppercase;letter-spacing:.4px">Hulp nodig?</div>'
            f'<div style="margin-top:4px;color:{LEI};font-size:14px;line-height:1.55">{e(hulp)}</div></td></tr></table>'
            f'<p style="margin:22px 0 0;color:{LEI};font-size:14px">Met vriendelijke groet,<br><b>{e(afzender)}</b><br>Justdata ICT, namens {e(klant)}</p></td></tr>'
            f'</table></td></tr></table></body></html>')


def opbouw(keys: list[str], waarden: dict, extra: str, afzender: str, met_handleiding: bool = True, onderwerp: str = '') -> dict:
    """De mail (onderwerp + html) voor één of meer onderwerpen, plus de handleidingen die meegaan."""
    from .h_handleiding import heeft
    ps = [product(k) for k in keys]
    klant = str(waarden.get('klant') or '')
    hl = [p['key'] for p in ps if met_handleiding and heeft(p['key'])]
    if len(ps) == 1:
        t = tekst_van(ps[0], waarden, extra, bijlage=bool(hl))
        ond, body = t['onderwerp'], html_van(t, klant, afzender)
    else:
        ts = [tekst_van(p, waarden, bijlage=p['key'] in hl) for p in ps]
        ond = onderwerp.strip() or (f'Welkom bij {klant}: alles om goed te starten ({len(ps)} onderwerpen)' if any(p['key'] == 'w:welkom' for p in ps)
                                    else f'Uitleg voor je werk bij {klant}: {len(ps)} onderwerpen')
        body = samen_html(ts, klant, afzender, ond, extra, len(hl))
    return {'onderwerp': ond, 'html': body, 'handleidingen': [{'product': k, 'waarden': waarden} for k in hl]}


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


def _zet(ak_id: str, waarde: dict | None, van_status: str = '') -> bool:
    """Vers lezen en met versiecontrole schrijven. van_status: alleen wijzigen als de aankondiging die status nog heeft (annuleren of
    oppakken); anders False, want een collega was eerder."""
    from .h_backup import GEDEELD, Botsing
    for poging in range(6):
        w, tag = GEDEELD.lees_vers_tag(SLEUTEL)
        alles = json.loads(w or '{}')
        if van_status and (alles.get(ak_id) or {}).get('status') != van_status:
            return False
        if waarde is None:
            alles.pop(ak_id, None)
        else:
            alles[ak_id] = waarde
        # alleen het laatste jaar bewaren
        grens = time.time() - 365 * 86400
        alles = {k: v for k, v in alles.items() if float(v.get('when') or v.get('at') or 0) > grens or v.get('status') == 'gepland'}
        try:
            GEDEELD.schrijf_als(SLEUTEL, json.dumps(alles, ensure_ascii=False), tag)
            return True
        except Botsing:
            time.sleep(0.4 * (poging + 1))
    raise ApiFout('Een collega wijzigde dit tegelijk; probeer het opnieuw.')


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
        cid = b.get('companyId')
        if cid in (None, ''):
            try:   # alleen de Microsoft 365-klant bekend: het Autotask-bedrijf erbij zoeken, voor de kopie aan de contactpersoon
                from .h_koppel import klant
                cid = klant(c.staat, tid=t.id).get('companyId')
            except Exception:  # noqa: BLE001
                cid = None
        return _Ctx(c.staat, 'ak', t.id), str(b.get('company') or k.get('name') or ''), cid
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


def _bijlagen(inhoud: dict) -> list[dict]:
    """De handleiding (PDF) als bijlage, op het moment van versturen gemaakt (ook bij geplande aankondigingen)."""
    import base64
    lijst = list(inhoud.get('handleidingen') or []) + ([inhoud['handleiding']] if inhoud.get('handleiding') else [])
    uit, totaal = [], 0
    for hl in lijst:
        try:
            r = handleiding_pdf(product(hl['product']), hl.get('waarden') or {})
        except Exception as e:  # noqa: BLE001
            log.warning('Handleiding bij aankondiging niet gemaakt: %s', e)
            continue
        if not r:
            continue
        totaal += len(r[1])
        if totaal > 2_700_000:   # grens van één mail via Graph (bijlagen inline)
            log.warning('Handleidingen bij aankondiging: te groot, %s niet meegestuurd', r[0])
            continue
        uit.append({'name': r[0], 'type': 'application/pdf', 'data': base64.b64encode(r[1]).decode()})
    return uit


def _versturen(van: str, inhoud: dict, aan: list[dict], cc: list[str]) -> tuple[int, list[str]]:
    """Per ontvanger een persoonlijke mail; de kopie-ontvangers krijgen één mail met de lijst. (aantal gelukt, fouten)"""
    from .h_mail import verstuur
    antw = _antwoordadres()
    bijl = _bijlagen(inhoud)
    goed, fout = 0, []
    for o in aan:
        try:
            verstuur(van, [o['mail']], inhoud['onderwerp'], inhoud['html'].replace('{voornaam}', html.escape(_voornaam(o.get('name'), o['mail']))), antwoord=antw, bijlagen=bijl)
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
            verstuur(van, cc, 'Kopie: ' + inhoud['onderwerp'], kopie, antwoord=antw, bijlagen=bijl)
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
    from .h_handleiding import heeft
    from .h_werkplek_uitleg import GROEPEN, NIEUW
    return {'items': [{'key': p['key'], 'title': p['title'], 'taak': p['taak'], 'velden': p['velden'], 'eigen': not p['key'].startswith('u:'), 'handleiding': heeft(p['key']),
                       'groep': groep_van(p)} for p in producten()],
            'groups': [{'k': k, 'l': l} for k, l in GROEPEN], 'nieuw': NIEUW}


@api('ak.voorbereiden')
def ak_voorbereiden(c: Ctx, b: dict) -> dict:
    """{product, companyId?, company?}: medewerkers, contactpersoon en de tekst (voorbeeld)."""
    ps = [product(k) for k in keys_van(b)]
    p = ps[0]
    cx, klant, cid = _klant(c, b)
    mw = _medewerkers(cx)
    con = _contact(cid)
    t = tekst_van(p, {'klant': klant, 'servicedesk': _servicedesk()})
    eerder = [x for x in _lees().values() if x.get('tid') == cx.t.id and x.get('product') == p['key']]
    from .h_handleiding import heeft
    return {'product': {'key': p['key'], 'title': p['title'] if len(ps) == 1 else f'{len(ps)} onderwerpen', 'velden': velden_van(ps), 'handleiding': any(heeft(x['key']) for x in ps)},
            'products': [{'key': x['key'], 'title': x['title'], 'handleiding': heeft(x['key'])} for x in ps],
            'klant': klant, 'tid': cx.t.id, 'medewerkers': mw, 'contact': con, 'labelplan': _labelplan(cx.t.id),
            'tekst': t, 'eerder': sorted(eerder, key=lambda x: -float(x.get('when') or 0))[:5]}


def _labelplan(tid: str) -> dict | None:
    from .h_labeluitleg import van
    return van(tid)


@api('ak.voorbeeld')
def ak_voorbeeld(c: Ctx, b: dict) -> dict:
    naam, _ = _ik_naam(c)
    o = opbouw(keys_van(b), {**(b.get('velden') or {}), 'klant': str(b.get('klant') or ''), 'servicedesk': _servicedesk()}, str(b.get('extra') or ''),
               naam or 'Justdata', b.get('handleiding', True) is not False, str(b.get('subject') or ''))
    return {'html': o['html'].replace('{voornaam}', 'Anna'), 'onderwerp': o['onderwerp'], 'attachments': len(o['handleidingen'])}


@api('ak.handleiding')
def ak_handleiding(c: Ctx, b: dict) -> dict:
    """{product(s), klant, velden, preview?, open?}: de handleiding(en) als PDF.
    preview: alleen de PDF's teruggeven (base64) voor het voorbeeldvenster in de app (v2.151.2: openen in Adobe liep vast/duurde minuten).
    Anders opslaan in Downloads; alleen met open ook openen in de PDF-lezer."""
    import base64
    from pathlib import Path
    from .h_rapport import _openen
    w = {**(b.get('velden') or {}), 'klant': str(b.get('klant') or ''), 'servicedesk': _servicedesk()}
    pdfs = [r for r in (handleiding_pdf(product(k), w) for k in keys_van(b)[:8]) if r]
    if not pdfs:
        raise ApiFout('Voor dit onderwerp is er nog geen handleiding.')
    if b.get('preview'):
        return {'files': [{'name': n, 'data': base64.b64encode(d).decode()} for n, d in pdfs]}
    map_ = Path.home() / 'Downloads'
    namen = []
    for n, d in pdfs:
        pad = map_ / n
        for i in range(1, 10):   # staat hetzelfde bestand nog open in Adobe, dan is het op slot: opslaan onder een volgnummer
            try:
                map_.mkdir(parents=True, exist_ok=True)
                pad.write_bytes(d)
                break
            except OSError as e:
                if i == 9:
                    raise ApiFout(f"Opslaan in {map_} lukt niet. Sluit '{n}' als die nog openstaat en probeer het opnieuw.") from e
                pad = map_ / f'{Path(n).stem} ({i}){Path(n).suffix}'
        namen.append(pad.name)
        if b.get('open'):
            _openen(pad)
    return {'names': namen, 'name': namen[0], 'folder': str(map_)}


@api('ak.versturen')
def ak_versturen(c: Ctx, b: dict) -> dict:
    """{product, companyId?|geopende klant, aan: [{mail, name}], cc: [mail], velden, extra, when?: epoch-seconden, projectId?, taskId?}"""
    keys = keys_van(b)
    p = product(keys[0])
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
    waarden = {**(b.get('velden') or {}), 'klant': klant, 'servicedesk': _servicedesk()}
    o = opbouw(keys, waarden, str(b.get('extra') or ''), naam or 'Justdata', b.get('handleiding', True) is not False, str(b.get('subject') or ''))
    inhoud = {'onderwerp': o['onderwerp'], 'html': o['html'], 'handleidingen': o['handleidingen']}
    t = {'onderwerp': o['onderwerp']}
    titel = p['title'] if len(keys) == 1 else f"{len(keys)} onderwerpen: " + ', '.join(product(k)['title'] for k in keys)
    when = float(b.get('when') or 0)
    ak_id = uuid.uuid4().hex[:12]
    meta = {'id': ak_id, 'tid': cx.t.id, 'klant': klant, 'companyId': cid, 'product': p['key'], 'products': keys, 'title': titel[:300], 'onderwerp': t['onderwerp'], 'ticketId': b.get('ticketId'),
            'aan': aan, 'cc': cc, 'van': van, 'by': naam or van, 'at': time.time(), 'projectId': b.get('projectId'), 'taskId': b.get('taskId')}
    if when > time.time() + 120:
        _inhoud_zet(ak_id, inhoud)
        _zet(ak_id, {**meta, 'when': when, 'status': 'gepland'})
        moment = datetime.fromtimestamp(when).strftime('%d-%m-%Y %H:%M')
        _ticket_notitie(b, f"Uitleg gepland op {moment} voor {', '.join(x['mail'] for x in aan[:10])}", titel, len(o['handleidingen']))
        c.L(f"Aankondiging '{titel[:120]}' gepland op {moment} voor {len(aan)} medewerker(s) van {klant.rstrip('.')}.")
        return {'text': f'Gepland op {moment} voor {len(aan)} medewerker(s). De app van een ingelogde collega verstuurt hem op dat moment.', 'id': ak_id}
    goed, fout = _versturen(van, inhoud, aan, cc)
    _zet(ak_id, {**meta, 'when': time.time(), 'status': 'verstuurd' if goed else 'fout', 'sent': goed, 'errors': fout[:20]})
    if goed:
        _ticket_notitie(b, f"Uitleg verstuurd aan {', '.join(x['mail'] for x in aan[:10])}", titel, len(o['handleidingen']))
    c.L(f"Aankondiging '{titel[:120]}' verstuurd aan {goed} medewerker(s) van {klant.rstrip('.')}" + (f'; {len(fout)} niet gelukt' if fout else '') + '.')
    return {'text': f'Verstuurd aan {goed} medewerker(s)' + (f'; niet gelukt: {"; ".join(fout[:3])}' if fout else '.'), 'sent': goed, 'errors': fout}


def _ticket_notitie(b: dict, kop: str, titel: str, n: int) -> None:
    """Vanuit een ticket: notitie met wat er verstuurd of gepland is (fout = alleen logboek)."""
    if not b.get('ticketId'):
        return
    try:
        from . import h_autotask as A
        tekst = f"{kop}.\nOnderwerp(en): {titel}." + (f"\nMet {n} handleiding(en) als bijlage (PDF)." if n else '')
        A._notitie(A._at(), int(b['ticketId']), 'Uitleg aan medewerker', tekst, A._instellingen())
    except Exception as e:  # noqa: BLE001
        log.info('Notitie uitleg op ticket niet gelukt: %s', str(e)[:150])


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
    if not _zet(x['id'], {**x, 'status': 'geannuleerd', 'cancelledBy': _ik_naam(c)[0]}, 'gepland'):
        raise ApiFout('Deze aankondiging wordt net verstuurd en is niet meer te annuleren.')
    try:
        _inhoud_zet(x['id'], None)
    except ApiFout as e:   # de aankondiging zelf staat al op geannuleerd
        log.info('Inhoud van geannuleerde aankondiging niet opgeruimd: %s', str(e)[:160])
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
        if not _zet(ak_id, {**x, 'status': 'bezig', 'claimedBy': ik, 'claimedAt': time.time()}, 'gepland'):   # claimen: niemand anders pakt hem nog
            continue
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
