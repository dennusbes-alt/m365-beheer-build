"""E-mail vanuit de app (v2.44, 'mail.'): nette Justdata-mails via Microsoft Graph met het app-token van de eigen app-registratie
in de Justdata-tenant (toepassingsrecht Mail.Send, gezet door opzetten_app.py; zelfde clientgeheim als de agenda).

- Verzonden namens de medewerker die de actie doet (zijn eigen postvak, komt in zijn Verzonden items); intern en zonder
  afbeeldingen of externe links behalve de ticketlink, zodat spamfilters er geen moeite mee hebben.
- Instellingen (gedeeld 'mail-instellingen', alleen app-beheerder): adres voor bestelmeldingen (sales) en het servicedesk-
  postvak dat bij berichten aan klanten in kopie gaat en als antwoordadres dient (zo komen antwoorden via de Autotask
  e-mailverwerking terug in het ticket). Geen adressen in de code.
"""
from __future__ import annotations

import html
import json
import logging
import re

from .clients import ApiFout
from .context import Ctx, api
from .h_backup import GEDEELD, _zet_auth
from .rechten import eis_beheerder, is_beheerder

log = logging.getLogger('m365beheer')
KLEUR, DONKER, LEI = '#1b7ea9', '#003f6b', '#323841'
ADRES = re.compile(r'^[^@\s]+@[^@\s]+\.[a-z]{2,}$', re.I)


def instellingen() -> dict:
    w = GEDEELD.lees_raw('mail-instellingen', 300)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return {'bestelTo': d.get('bestelTo') or '', 'klantCc': d.get('klantCc') or '', 'antwoordBox': d.get('antwoordBox') or '',
            'pakbonBox': d.get('pakbonBox') or ''}


def afzender(staat) -> str:
    try:
        return str((staat.auth.account or {}).get('username') or '').strip().lower()
    except Exception:  # noqa: BLE001
        return ''


def opmaak(titel: str, inleiding: str, regels: list[tuple[str, str]] | None = None, tekst: str = '', link: tuple[str, str] | None = None,
           voet: str = '') -> str:
    """Eenvoudige, robuuste HTML (tabellen, inline stijl, geen afbeeldingen): Justdata-kleuren, leest goed in Outlook en webmail."""
    e = html.escape
    rij = ''.join(f'<tr><td style="padding:6px 12px 6px 0;color:#6b7785;font-size:13px;vertical-align:top;white-space:nowrap">{e(k)}</td>'
                  f'<td style="padding:6px 0;color:{LEI};font-size:14px;vertical-align:top"><b>{e(str(v))}</b></td></tr>' for k, v in (regels or []) if v)
    blok = (f'<p style="margin:16px 0 0;padding:12px 14px;background:#f2f6f9;border-left:3px solid {KLEUR};color:{LEI};font-size:14px;line-height:1.5">'
            f"{'<br>'.join(e(x) for x in tekst.splitlines())}</p>") if tekst else ''
    knop = (f'<p style="margin:20px 0 0"><a href="{e(link[1])}" style="background:{KLEUR};color:#ffffff;text-decoration:none;padding:10px 18px;'
            f'border-radius:6px;font-weight:bold;font-size:14px;display:inline-block">{e(link[0])}</a></p>') if link and link[1] else ''
    # geen 'verstuurd vanuit ...'-regel: alleen een voettekst als de aanroeper er zelf een meegeeft
    voetrij = (f'<tr><td style="padding:14px 24px;background:#f7f9fb;color:#8a96a3;font-size:12px">{e(voet)}</td></tr>' if voet else '')
    return (f'<!DOCTYPE html><html lang="nl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>{e(titel)}</title></head>'
            f'<body style="margin:0;padding:0;background:#eef2f5"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#eef2f5">'
            f'<tr><td align="center" style="padding:24px 12px"><table role="presentation" width="600" cellpadding="0" cellspacing="0" '
            f'style="max-width:600px;width:100%;background:#ffffff;border-radius:10px;overflow:hidden;font-family:Lato,Segoe UI,Arial,sans-serif">'
            f'<tr><td style="background:{KLEUR};padding:18px 24px;color:#ffffff;font-size:20px;font-weight:bold;letter-spacing:.3px">Justdata</td></tr>'
            f'<tr><td style="padding:24px"><h1 style="margin:0 0 8px;font-size:19px;color:{DONKER}">{e(titel)}</h1>'
            f'<p style="margin:0 0 12px;color:{LEI};font-size:14px;line-height:1.5">{e(inleiding)}</p>'
            f'<table role="presentation" cellpadding="0" cellspacing="0">{rij}</table>{blok}{knop}</td></tr>'
            f'{voetrij}</table></td></tr></table></body></html>')


def verstuur(van: str, aan: list[str], onderwerp: str, inhoud_html: str, cc: list[str] | None = None, antwoord: str = '',
             bijlagen: list[dict] | None = None) -> None:
    """bijlagen: [{name, type, data (base64)}], samen max. ~3 MB (grens van sendMail)."""
    from .h_servicecall import _graph
    aan = [a for a in aan if a and ADRES.match(a)]
    if not van or not aan:
        raise ApiFout('Geen geldige afzender of ontvanger.')
    bericht = {'subject': onderwerp[:250], 'body': {'contentType': 'HTML', 'content': inhoud_html},
               'toRecipients': [{'emailAddress': {'address': a}} for a in aan]}
    if cc:
        bericht['ccRecipients'] = [{'emailAddress': {'address': a}} for a in cc if a and ADRES.match(a) and a.lower() not in {x.lower() for x in aan}]
    if antwoord and ADRES.match(antwoord):
        bericht['replyTo'] = [{'emailAddress': {'address': antwoord}}]
    if bijlagen:
        bericht['attachments'] = [{'@odata.type': '#microsoft.graph.fileAttachment', 'name': x['name'], 'contentType': x.get('type') or 'application/octet-stream',
                                   'contentBytes': x['data']} for x in bijlagen]
    try:
        _graph('POST', f'/users/{van}/sendMail', {'message': bericht, 'saveToSentItems': True})
    except ApiFout as e:
        if e.status in (401, 403):
            raise ApiFout('E-mail versturen mag de app nog niet: laat de directie e-mail inrichten (Instellingen > E-mail > Nu inrichten). ' + str(e)[:120]) from None
        raise
    log.info('E-mail verstuurd: %s (aan %d ontvanger(s))', onderwerp[:80], len(aan))


@api('mail.instellingen')
def mail_instellingen(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    from .h_servicecall import _geheim
    return {**instellingen(), 'configured': bool(_geheim()), 'me': afzender(c.staat)}


@api('mail.instellingen.set')
def mail_instellingen_set(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    eis_beheerder(c)
    d = {}
    for k in ('bestelTo', 'klantCc', 'antwoordBox', 'pakbonBox'):
        v = str(b.get(k) or '').strip().lower()
        if v and not ADRES.match(v):
            raise ApiFout(f'Ongeldig e-mailadres: {v}')
        d[k] = v
    if d['antwoordBox'] and d['antwoordBox'] == d['klantCc']:
        raise ApiFout('Het antwoordpostvak moet een ander postvak zijn dan het servicedeskpostvak (dat leest Autotask zelf).')
    if d['pakbonBox'] and d['pakbonBox'] in (d['klantCc'], d['antwoordBox']):
        raise ApiFout('Gebruik voor pakbonnen en facturen een eigen postvak (niet het servicedesk- of antwoordpostvak).')
    GEDEELD.schrijf_raw('mail-instellingen', json.dumps(d))
    c.L('E-mailinstellingen opgeslagen.')
    return d


@api('mail.test')
def mail_test(c: Ctx, b: dict) -> dict:
    """Proefmail naar jezelf (controleert recht en opmaak)."""
    _zet_auth(c)
    if not is_beheerder(c.staat):
        raise ApiFout('Alleen de app-beheerder.')
    ik = afzender(c.staat)
    verstuur(ik, [ik], 'Proefmail Justdata beheer', opmaak('Proefmail', 'Zo zien meldingen uit Justdata beheer eruit.',
                                                             [('Afzender', ik), ('Soort', 'Proef')], 'Deze mail is alleen een test.'))
    c.L(f'Proefmail verstuurd naar {ik}.')
    return {}
