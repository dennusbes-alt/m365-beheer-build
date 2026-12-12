"""Uitleg en handleiding over gevoeligheidslabels op basis van het labelplan van de klant (v2.154).

De algemene uitleg 'u:labels' noemde vaste labels. Nu komen de labels die echt zijn ingesteld erin: naam, kleur, wanneer gebruiken,
voorbeelden, wat je ziet (markering), wat er gebeurt (versleuteling, alleen binnen de organisatie), het standaardlabel, verplicht labelen
en de reden bij een lager label. Met nagetekende schermen van Word en Outlook met precies die labels.

- Het toegepaste plan wordt per tenant bewaard (GEDEELD 'labelplan-tenant' {tid: {plan, at}}) door lab.toepassen; ak.voorbereiden geeft
  het mee, en het venster zet het in de velden ('labelplan'), zodat voorbeeld, handleiding en verzenden het gebruiken.
- `aankondiging(pl)` en `handleiding(pl)` zijn pure functies (testbaar).
"""
from __future__ import annotations

import logging
from datetime import datetime

log = logging.getLogger('m365beheer')
SLEUTEL = 'labelplan-tenant'


def bewaar(tid: str, pl: dict) -> None:
    from .h_backup import GEDEELD
    try:
        d = GEDEELD.lees_raw(SLEUTEL, 0)
        d = d if isinstance(d, dict) else {}
        d[str(tid)] = {'plan': {k: pl.get(k) for k in ('labels', 'settings', 'rollout', 'profile') if pl.get(k) is not None},
                       'at': datetime.now().strftime('%Y-%m-%d %H:%M')}
        GEDEELD.schrijf_raw(SLEUTEL, d)
    except Exception as e:  # noqa: BLE001 - bewaren is extra
        log.info('Labelplan per tenant bewaren: %s', e)


def van(tid: str) -> dict | None:
    from .h_backup import GEDEELD
    try:
        d = GEDEELD.lees_raw(SLEUTEL, 300)
        x = (d or {}).get(str(tid)) if isinstance(d, dict) else None
        return (x or {}).get('plan') or None
    except Exception:  # noqa: BLE001
        return None


def _labels(pl: dict) -> list[dict]:
    return [x for x in (pl or {}).get('labels') or [] if str(x.get('name') or '').strip()]


def _effect(x: dict) -> str:
    """Wat er gebeurt met een document of mail met dit label, in gewone taal."""
    d = []
    if x.get('marking'):
        d.append(f"je ziet {x['marking'][0].lower() + x['marking'][1:]}" if x['marking'][:1].isupper() else f"je ziet {x['marking']}")
    if x.get('internalOnly'):
        d.append('alleen collega\'s binnen de organisatie kunnen het openen')
    elif x.get('encrypt'):
        d.append('het wordt versleuteld: alleen wie aangemeld is en rechten heeft kan het openen')
    if x.get('external') and not x.get('internalOnly'):
        d.append(f"delen met externen: {x['external']}")
    return '; '.join(d) or 'geen markering of versleuteling: het label laat alleen zien hoe gevoelig het is'


def _voorbeeld(x: dict) -> str:
    v = str(x.get('examples') or '').strip().rstrip('.')
    return v


def aankondiging(pl: dict) -> dict:
    """Tekstdelen voor de aankondigingsmail (overschrijven die van 'u:labels')."""
    ls = _labels(pl)
    s = (pl or {}).get('settings') or {}
    namen = ', '.join(x['name'] for x in ls)
    datum = ((pl or {}).get('rollout') or {}).get('date') or ''
    try:
        datum_nl = datetime.strptime(datum, '%Y-%m-%d').strftime('%d-%m-%Y') if datum else ''
    except ValueError:
        datum_nl = datum
    merk = ['In Word, Excel, PowerPoint en Outlook staat de knop "Gevoeligheid". Daarmee kies je het label.']
    if s.get('defaultDoc'):
        merk.append(f"Een nieuw document krijgt vanzelf het label {s['defaultDoc']}; pas het aan als de inhoud gevoeliger is.")
    if s.get('mandatory'):
        merk.append('Je moet een label kiezen voordat je een document opslaat of een mail verstuurt.')
    if s.get('justify'):
        merk.append('Zet je een label lager, dan vraagt Office om een korte reden.')
    if any(x.get('encrypt') or x.get('internalOnly') for x in ls):
        merk.append('Bij versleutelde labels kunnen alleen bevoegden het bestand of de mail openen, ook als het wordt doorgestuurd.')
    doe = [f"{x['name']}: {x.get('when') or 'zie de handleiding'}" + (f" Bijvoorbeeld: {_voorbeeld(x)}." if _voorbeeld(x) else '') for x in ls]
    doe.append('Twijfel je tussen twee labels? Kies het zwaardere. Te zwaar is geen probleem, te licht wel.')
    return {'onderwerp': 'Nieuw: gevoeligheidslabels op documenten en e-mail' + (f' (vanaf {datum_nl})' if datum_nl else ''),
            'inleiding': '{klant} gaat werken met gevoeligheidslabels' + (f' vanaf {datum_nl}' if datum_nl else '') + f'. Je geeft documenten en e-mails een label: {namen}.',
            'wat': f'Een label laat zien hoe gevoelig de inhoud is. Er zijn {len(ls)} labels: {namen}. Sommige labels zetten een tekst op het document of versleutelen het.',
            'merk': ' '.join(merk), 'doe': doe}


def handleiding(pl: dict) -> dict:
    """Handleiding in het formaat van h_handleiding (stappen met schermen), met de echte labels van de klant."""
    ls = _labels(pl)
    s = (pl or {}).get('settings') or {}
    if not ls:
        return {}
    midden = ls[min(2, len(ls) - 1)]
    stappen = [
        {'t': 'Vind de knop Gevoeligheid', 'x': 'Open een document in Word, Excel of PowerPoint. Op het tabblad Start staat rechts de knop "Gevoeligheid" (een schildje). '
         'Zie je hem niet? Klik dan bovenaan op de drie puntjes of maak het venster breder.',
         's': {'app': 'Word - Offerte nieuwe website.docx', 'r': [('k', 'Plakken'), ('k', 'Lettertype'), ('k', 'Alinea'), ('K', 'Gevoeligheid')]}},
        {'t': 'Kies het label', 'x': f'Klik op Gevoeligheid. Je ziet de {len(ls)} labels van {{klant}}. Klik op het label dat past bij de inhoud. Het label staat daarna in de balk bovenaan het document.',
         's': {'app': 'Word - Gevoeligheid', 'r': [('K' if x is midden else 't', x['name']) for x in ls]}},
    ]
    for x in ls:
        rijen = [('h', x['name'])]
        if x.get('when'):
            rijen.append(('t', x['when']))
        if _voorbeeld(x):
            rijen.append(('t', 'Bijvoorbeeld: ' + _voorbeeld(x)))
        if x.get('marking'):
            rijen.append(('m', x['marking'], 'b'))
        if x.get('internalOnly'):
            rijen.append(('m', 'Alleen te openen door collega\'s van {klant}', 'o'))
        elif x.get('encrypt'):
            rijen.append(('m', 'Versleuteld: alleen bevoegden kunnen openen', 'o'))
        stappen.append({'t': f"Label {x['name']}", 'x': f"{x.get('when') or ''} Wat er gebeurt: {_effect(x)}.".strip(),
                        's': {'app': f"Word - label {x['name']}", 'r': rijen}})
    stappen.append({'t': 'Een label op een e-mail', 'x': 'Maak in Outlook een nieuw bericht. Klik bovenaan op "Gevoeligheid" (in het lint, of bij de drie puntjes) en kies het label. '
                    + ('Het standaardlabel voor mail is ' + s['defaultMail'] + '.' if s.get('defaultMail') else 'Een gewone mail aan een collega of klant heeft meestal het lichtste label nodig.'),
                    's': {'app': 'Outlook - Nieuw bericht', 'r': [('v', 'Aan', 'klant@voorbeeld.nl'), ('v', 'Onderwerp', 'Offerte en contract'), ('K', f"Gevoeligheid: {midden['name']}")]
                          + ([('m', 'Dit bericht is versleuteld', 'o')] if midden.get('encrypt') or midden.get('internalOnly') else [])}})
    if s.get('defaultDoc'):
        stappen.append({'t': 'Nieuwe documenten krijgen al een label', 'x': f"Maak je een nieuw document, dan staat het label al op {s['defaultDoc']}. "
                        'Controleer of dat past. Is de inhoud gevoeliger? Kies dan een zwaarder label.',
                        's': {'app': 'Word - Nieuw document', 'r': [('m', f"Gevoeligheid: {s['defaultDoc']}", 'b'), ('t', 'Dit label is automatisch gekozen.')]}})
    if s.get('mandatory'):
        stappen.append({'t': 'Kiezen is verplicht', 'x': 'Heeft een document of mail nog geen label, dan vraagt Office er een te kiezen voordat je opslaat of verstuurt. Kies het label dat past en ga verder.',
                        's': {'app': 'Word - Opslaan', 'r': [('m', 'Kies een gevoeligheidslabel voordat je dit document opslaat', 'o'), ('K', 'Label kiezen')]}})
    if s.get('justify'):
        hoog, laag = ls[-1], ls[0]
        stappen.append({'t': 'Een label lager zetten? Geef een reden', 'x': f"Verander je bijvoorbeeld {hoog['name']} in {laag['name']}, dan vraagt Office waarom. "
                        'Kies een reden. Dit wordt bijgehouden, zodat er later duidelijkheid is.',
                        's': {'app': 'Reden voor wijziging', 'r': [('t', 'Waarom verander je het label?'), ('x', 'Vorig label is niet meer van toepassing', True),
                                                                  ('x', 'Vorig label was onjuist', False), ('x', 'Andere reden', False), ('K', 'Wijzigen')]}})
    vers = [x for x in ls if x.get('encrypt') or x.get('internalOnly')]
    if vers:
        stappen.append({'t': 'Versleuteld document delen', 'x': f"Bij {', '.join(x['name'] for x in vers)} kan niet iedereen het bestand openen. "
                        'Iemand zonder rechten ziet een melding in plaats van de inhoud. Moet een externe partij het lezen? Kies dan een lichter label als dat mag, of vraag de servicedesk.',
                        's': {'app': 'Word (bij de ontvanger)', 'r': [('m', 'Je hebt geen toestemming om dit document te openen', 'r'), ('t', 'Vraag de eigenaar om toegang.')]}})
    if s.get('containers'):
        stappen.append({'t': 'Labels op Teams en sites', 'x': 'Bij een nieuw team of een nieuwe SharePoint-site kies je ook een label. Dat bepaalt of het team privé is en of gasten erbij mogen.'})
    goed = [f"{_voorbeeld(x).split(',')[0].strip()}: {x['name']}" for x in ls if _voorbeeld(x)][:6]
    licht = ls[0]['name']
    zwaar = ls[-1]['name']
    fout = [f'Een klantenlijst met adressen als {licht}', f'Salarisgegevens of een medisch dossier zonder label of als {licht}',
            f'Een nieuwsbrief voor iedereen als {zwaar} (dan kan niemand buiten de organisatie hem lezen)']
    vragen = [('Ik weet niet welk label ik moet kiezen.', 'Kies het zwaardere van de twee. Te zwaar is geen probleem; te licht wel. Vraag het je leidinggevende of de servicedesk bij twijfel.'),
              ('Kan ik een label achteraf veranderen?', 'Ja, met dezelfde knop Gevoeligheid.' + (' Zet je het lager, dan vraagt Office om een reden.' if s.get('justify') else '')),
              ('Ik zie de knop Gevoeligheid niet.', 'Microsoft zet de labels binnen 24 uur klaar. Sluit Office helemaal af en open het opnieuw. Nog steeds niet? Neem contact op met de servicedesk: {servicedesk}.')]
    if vers:
        vragen.append(('Een klant kan mijn bestand niet openen.', f"Bij {', '.join(x['name'] for x in vers)} kunnen alleen bevoegden het openen. Kies een lichter label als dat mag, of neem contact op met de servicedesk: {{servicedesk}}."))
    return {'doel': 'Je kiest bij elk document en elke e-mail het juiste gevoeligheidslabel en weet wat elk label doet.',
            'duur': '10 minuten lezen', 'nodig': ['Word, Excel, PowerPoint of Outlook op je werkcomputer'],
            'stappen': stappen, 'voorbeeld': {'t': 'Welk label hoort erbij?', 'goed': goed or [f"Gewone werkinformatie: {ls[min(1, len(ls) - 1)]['name']}"], 'fout': fout},
            'vragen': vragen}
