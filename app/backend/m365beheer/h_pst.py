"""PST-import naar Exchange Online (v2.90): PST-bestanden van deze computer rechtstreeks in het juiste postvak, zonder Outlook.

Lezen: libpff (pypff), direct vanaf schijf (geen upload of kopie; ook grote PST's). Schrijven: Graph met de tijdelijke migratie-app
(h_migapp, Mail.ReadWrite/Calendars.ReadWrite/Contacts.ReadWrite; toestemming door een globale beheerder van de klant).
Mappen: Postvak IN -> Postvak IN (Inbox), Verzonden items -> Verzonden items, enz. (Nederlandse, Engelse en Duitse/Franse namen en het soort map);
submappen blijven onder hun ouder; andere mappen komen op dezelfde plek in het postvak. Agenda -> agenda, Contactpersonen -> contactpersonen.
Berichten komen als gewone ontvangen/verzonden mail binnen (geen concept): met de oorspronkelijke datums (PR_MESSAGE_DELIVERY_TIME,
PR_CLIENT_SUBMIT_TIME), gelezen/ongelezen, vlag, prioriteit, afzender, ontvangers, internet-message-ID en bijlagen (grote via upload-sessie;
ingesloten berichten als .eml). Opnieuw starten slaat al geïmporteerde berichten over (zelfde internet-message-ID of onderwerp+datum).
Niet mee: Postvak UIT, taken, notities, journaal, zoekmappen, RSS en synchronisatieproblemen; terugkerende afspraken (staan in het verslag).
NIET getest met een echte PST of tenant.
"""
from __future__ import annotations

import base64
import email.utils
import logging
import os
import queue
import re
import threading
from collections import Counter
from datetime import datetime, timezone
from email.message import EmailMessage
from email.parser import HeaderParser

import requests

from . import h_migapp as M
from .clients import ApiFout
from .context import Ctx, api

log = logging.getLogger('m365beheer')
_JOBS: dict = {}

# bekende mappen (bovenste niveau van de PST) -> bekende map in Exchange
BEKEND = {
    'inbox': ('inbox', 'postvak in', 'posteingang', 'boîte de réception', 'boite de reception', 'bandeja de entrada', 'posta in arrivo'),
    'sentitems': ('sent items', 'verzonden items', 'sent', 'gesendete elemente', 'gesendete objekte', 'éléments envoyés', 'elementos enviados', 'verzonden'),
    'deleteditems': ('deleted items', 'verwijderde items', 'gelöschte elemente', 'gelöschte objekte', 'éléments supprimés', 'elementos eliminados', 'prullenbak', 'trash'),
    'drafts': ('drafts', 'concepten', 'entwürfe', 'brouillons', 'borradores'),
    'junkemail': ('junk email', 'junk e-mail', 'ongewenste e-mail', 'ongewenste mail', 'junk-e-mail', 'spam', 'courrier indésirable', 'correo no deseado'),
    'archive': ('archive', 'archief', 'archiv', 'archives'),
}
OVERSLAAN = ('outbox', 'postvak uit', 'postausgang', 'boîte d\'envoi', 'search root', 'spam search folder', 'zoekmappen', 'search folders', 'sync issues', 'synchronisatieproblemen',
             'conversation action settings', 'instellingen voor gespreksacties', 'quick step settings', 'instellingen voor snelle stappen', 'rss feeds', 'rss-feeds',
             'yammer root', 'externalcontacts', 'personmetadata', 'files', 'social activity notifications', 'freebusy data', 'reminders', 'herinneringen', 'tracked mail processing',
             'recoverable items', 'te herstellen items', 'conflicts', 'conflicten', 'local failures', 'lokale fouten', 'server failures', 'serverfouten', 'calendar logging')
SOORT_KLASSE = {'IPF.Note': 'mail', 'IPF.Imap': 'mail', 'IPF.Appointment': 'agenda', 'IPF.Contact': 'contacten', 'IPF.Task': 'taken', 'IPF.StickyNote': 'notities', 'IPF.Journal': 'journaal'}
SOORT_NAAM = {'agenda': ('calendar', 'agenda', 'kalender', 'calendrier', 'calendario'), 'contacten': ('contacts', 'contactpersonen', 'kontakte', 'contacts', 'contactos'),
              'taken': ('tasks', 'taken', 'aufgaben', 'tâches'), 'notities': ('notes', 'notities', 'notizen'), 'journaal': ('journal', 'journaal')}
TAG = {'naam': 0x3001, 'klasse': 0x3613, 'msgklasse': 0x001A, 'vlaggen': 0x0E07, 'msgid': 0x1035, 'prio': 0x0017, 'zender_naam': 0x0C1A, 'zender_mail': 0x0C1F,
       'zender_smtp': 0x5D01, 'namens_naam': 0x0042, 'namens_mail': 0x0065, 'namens_smtp': 0x5D02, 'cpid': 0x3FDE, 'vlag': 0x1090, 'start': 0x0060, 'eind': 0x0061,
       'r_naam': 0x3001, 'r_mail': 0x3003, 'r_type': 0x0C15, 'r_smtp': 0x39FE, 'r_addrtype': 0x3002, 'a_lang': 0x3707, 'a_kort': 0x3704, 'a_mime': 0x370E, 'a_cid': 0x3712,
       'a_methode': 0x3705, 'a_verborgen': 0x7FFE, 'voornaam': 0x3A06, 'achternaam': 0x3A11, 'bedrijf': 0x3A16, 'functie': 0x3A17, 'afdeling': 0x3A18, 'tel_werk': 0x3A08,
       'tel_mobiel': 0x3A1C, 'tel_thuis': 0x3A09, 'straat': 0x3A29, 'plaats': 0x3A27, 'postcode': 0x3A2A, 'land': 0x3A26, 'provincie': 0x3A28, 'mail_contact': 0x3003}


def _pypff():
    try:
        import pypff
    except ImportError as e:   # pragma: no cover
        raise ApiFout('De PST-lezer ontbreekt in deze versie van de app.') from e
    return pypff


# ---------------------------------------------------------------- eigenschappen lezen
def _props(item) -> dict:
    uit = {}
    try:
        for rs in item.record_sets:
            for e in rs.entries:
                if e.entry_type not in uit:
                    uit[e.entry_type] = e
    except Exception:  # noqa: BLE001 - beschadigde eigenschap: overslaan
        pass
    return uit


def _tekst(p: dict, tag: int) -> str:
    e = p.get(tag)
    if e is None:
        return ''
    try:
        return (e.data_as_string or '').strip('\x00').strip()
    except Exception:  # noqa: BLE001
        try:
            return (e.data or b'').decode('utf-16-le', 'ignore').strip('\x00').strip()
        except Exception:  # noqa: BLE001
            return ''


def _getal(p: dict, tag: int) -> int | None:
    e = p.get(tag)
    if e is None:
        return None
    try:
        return int(e.data_as_integer)
    except Exception:  # noqa: BLE001
        return None


def _datum(p: dict, tag: int) -> datetime | None:
    e = p.get(tag)
    if e is None:
        return None
    try:
        d = e.data_as_datetime
        return d if d and d.year > 1601 else None
    except Exception:  # noqa: BLE001
        return None


def _iso(d) -> str | None:
    if not d:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _norm(n: str) -> str:
    return re.sub(r'\s+', ' ', (n or '').strip().lower())


def soort_map(naam: str, klasse: str) -> str:
    k = (klasse or '').split('.')
    sleutel = '.'.join(k[:2]) if len(k) >= 2 else klasse
    if sleutel in SOORT_KLASSE:
        return SOORT_KLASSE[sleutel]
    if klasse and klasse.startswith('IPF.'):
        return 'overig'
    n = _norm(naam)
    for s, namen in SOORT_NAAM.items():
        if n in namen:
            return s
    return 'mail'


def bekend(naam: str) -> str:
    n = _norm(naam)
    return next((k for k, namen in BEKEND.items() if n in namen), '')


def overslaan(naam: str) -> bool:
    return _norm(naam) in OVERSLAAN


# ---------------------------------------------------------------- PST openen en de mappen
def _open(pad: str):
    pypff = _pypff()
    pad = os.path.abspath(os.path.normpath(str(pad).strip().strip('"')))   # libpff kan op Windows niet met / in een pad
    if not os.path.isfile(pad):
        raise ApiFout(f'Het bestand {pad} bestaat niet (meer).')
    if not pad.lower().endswith(('.pst', '.ost')):
        raise ApiFout('Kies een PST-bestand (Outlook-gegevensbestand).')
    f = pypff.file()
    try:
        f.open(pad)
    except Exception as e:  # noqa: BLE001
        if any(w in str(e).lower() for w in ('vergrendeld', 'locked', 'being used', 'gebruikt door')):
            raise ApiFout(f'{os.path.basename(pad)} is nog geopend in Outlook. Sluit Outlook (of koppel het bestand daar los) en probeer het opnieuw.') from e
        raise ApiFout(f'Dit PST-bestand kan niet worden gelezen ({str(e)[:120]}). Is het beschadigd of nog geopend in Outlook? Sluit Outlook en probeer het opnieuw.') from e
    return f


def _ipm(f):
    """De map 'Bovenste map van het Outlook-gegevensbestand' (IPM-substructuur), anders de hoofdmap."""
    root = f.root_folder
    kinderen = [root.get_sub_folder(i) for i in range(root.number_of_sub_folders)]
    kandidaten = [k for k in kinderen if not overslaan(k.name or '') and 'search' not in _norm(k.name or '') and 'zoek' not in _norm(k.name or '')]
    if any(bekend(k.name or '') for k in kinderen):
        return root
    if kandidaten:
        return max(kandidaten, key=lambda k: k.number_of_sub_folders * 1000 + k.number_of_sub_messages)
    return root


def _boom(f) -> list[dict]:
    """Platte lijst van de mappen (in volgorde: ouder voor kind) met pad, soort, aantal en doel."""
    uit = []

    def loop(map_, pad: list[str], soort_ouder: str, doel_ouder: str, top: bool):
        for i in range(map_.number_of_sub_folders):
            sub = map_.get_sub_folder(i)
            naam = (sub.name or '').strip() or '(zonder naam)'
            p = _props(sub)
            soort = soort_map(naam, _tekst(p, TAG['klasse'])) if top or soort_ouder in ('', 'mail') else soort_ouder
            doel = bekend(naam) if top and soort == 'mail' else ''
            if top and soort == 'agenda':
                doel = 'calendar'
            if top and soort == 'contacten':
                doel = 'contacts'
            skip = overslaan(naam) or soort in ('taken', 'notities', 'journaal', 'overig')
            x = {'path': '/'.join(pad + [naam]), 'name': naam, 'depth': len(pad), 'kind': soort, 'count': sub.number_of_sub_messages, 'target': doel,
                 'skip': skip, 'reason': ('wordt niet geïmporteerd: ' + ({'taken': 'taken', 'notities': 'notities', 'journaal': 'journaal'}.get(soort) or 'systeemmap')) if skip else '',
                 'parentPath': '/'.join(pad), '_map': sub}
            uit.append(x)
            if not skip:
                loop(sub, pad + [naam], soort, doel, False)
    loop(_ipm(f), [], '', '', True)
    return uit


def _eigenaar(f, boom: list[dict]) -> str:
    """Raad van wie de PST is: meest voorkomende ontvanger in Postvak IN, anders de afzender in Verzonden items."""
    teller: Counter = Counter()
    for m in boom:
        if m['target'] not in ('inbox', 'sentitems'):
            continue
        map_ = m['_map']
        for i in range(min(map_.number_of_sub_messages, 60)):
            try:
                msg = map_.get_sub_message(i)
                p = _props(msg)
                if m['target'] == 'inbox':
                    for r in _ontvangers(msg):
                        if r['type'] == 'to' and '@' in r['address']:
                            teller[r['address'].lower()] += 1
                else:
                    a = _tekst(p, TAG['zender_smtp']) or _tekst(p, TAG['zender_mail'])
                    if '@' in a:
                        teller[a.lower()] += 3
            except Exception:  # noqa: BLE001
                continue
    return teller.most_common(1)[0][0] if teller else ''


@api('pst.kies')
def pst_kies(c: Ctx, b: dict) -> dict:
    """Venster van Windows/macOS om PST-bestanden te kiezen (worden direct vanaf schijf gelezen)."""
    try:
        import webview
        w = webview.windows[0] if webview.windows else None
    except Exception:  # noqa: BLE001
        w = None
    if not w:
        raise ApiFout('Kiezen kan hier niet; vul het pad van het PST-bestand in.')
    soort = getattr(getattr(webview, 'FileDialog', None), 'OPEN', None) or webview.OPEN_DIALOG
    paden = w.create_file_dialog(soort, allow_multiple=True, file_types=('Outlook gegevensbestand (*.pst)', 'Alle bestanden (*.*)')) or []
    return {'files': [{'path': p, 'name': os.path.basename(p), 'size': os.path.getsize(p)} for p in paden if os.path.isfile(p)]}


@api('pst.scan')
def pst_scan(c: Ctx, b: dict) -> dict:
    """{path}: mappen van de PST met waar ze terechtkomen, aantallen en een voorstel voor het postvak."""
    pad = str(b.get('path') or '').strip().strip('"')
    f = _open(pad)
    try:
        boom = _boom(f)
        eig = _eigenaar(f, boom)
    finally:
        f.close()
    voorstel = ''
    gebruikers = c.g.all('/users?$select=id,displayName,userPrincipalName,mail,proxyAddresses&$top=999')
    if eig:
        voorstel = next((u['userPrincipalName'] for u in gebruikers if eig in [str(u.get('mail') or '').lower(), str(u.get('userPrincipalName') or '').lower()]
                         + [str(x).lower()[5:] for x in u.get('proxyAddresses') or [] if str(x).lower().startswith('smtp:')]), '')
    if not voorstel:   # bestandsnaam: jan.pst / jan.devries.pst / jan@bedrijf.nl.pst
        stam = re.sub(r'(?i)\.pst$', '', os.path.basename(pad)).lower().split('@')[0]
        voorstel = next((u['userPrincipalName'] for u in gebruikers if stam and str(u.get('userPrincipalName') or '').lower().split('@')[0] == stam), '')
    mappen = [{k: v for k, v in m.items() if not k.startswith('_')} for m in boom]
    return {'path': pad, 'name': os.path.basename(pad), 'size': os.path.getsize(pad), 'folders': mappen, 'owner': eig, 'user': voorstel,
            'total': sum(m['count'] for m in mappen if not m['skip']), 'users': sorted(u['userPrincipalName'] for u in gebruikers if '#EXT#' not in u['userPrincipalName'])}


# ---------------------------------------------------------------- een bericht omzetten
def _adres(naam: str, mail: str) -> dict | None:
    naam, mail = (naam or '').strip(), (mail or '').strip()
    if '@' not in mail and '@' in naam:
        mail = naam
    if '@' not in mail:
        return {'emailAddress': {'name': naam or mail}} if (naam or mail) else None
    return {'emailAddress': {'name': naam or mail, 'address': mail}}


def _ontvangers(msg) -> list[dict]:
    uit = []
    try:
        rc = msg.recipients
        sets = list(rc.record_sets) if rc is not None else []
    except Exception:  # noqa: BLE001
        sets = []
    for rs in sets:
        p = {}
        for e in rs.entries:
            p.setdefault(e.entry_type, e)
        soort = {1: 'to', 2: 'cc', 3: 'bcc'}.get(_getal(p, TAG['r_type']) or 1, 'to')
        mail = _tekst(p, TAG['r_smtp'])
        if not mail and _tekst(p, TAG['r_addrtype']).upper() != 'EX':
            mail = _tekst(p, TAG['r_mail'])
        naam = _tekst(p, TAG['r_naam'])
        if '@' not in mail and re.fullmatch(r'[^@\s<>"]+@[^@\s<>"]+\.[A-Za-z]{2,}', naam.strip("'\" ")):
            mail = naam.strip("'\" ")   # niet-opgezochte ontvanger: het adres staat alleen in de weergavenaam
        uit.append({'type': soort, 'name': naam, 'address': mail if '@' in mail else ''})
    return uit


def _uit_kop(koppen: str) -> dict:
    """Afzender en ontvangers uit de internetkoppen (bij ontvangen mail het nauwkeurigst)."""
    if not koppen:
        return {}
    try:
        h = HeaderParser().parsestr(koppen)
    except Exception:  # noqa: BLE001
        return {}
    uit = {}
    for veld, sleutel in (('From', 'from'), ('To', 'to'), ('Cc', 'cc'), ('Reply-To', 'replyTo')):
        waarden = h.get_all(veld) or []
        l = [_adres(n, a) for n, a in email.utils.getaddresses([str(v) for v in waarden])]
        l = [x for x in l if x]
        if l:
            uit[sleutel] = l
    if h.get('Message-ID'):
        uit['msgid'] = str(h.get('Message-ID')).strip()
    return uit


def _body(msg, p: dict) -> tuple[str, str]:
    cp = _getal(p, TAG['cpid']) or 0
    enc = {65001: 'utf-8', 1252: 'cp1252', 28591: 'latin-1', 20127: 'ascii', 1200: 'utf-16-le', 28605: 'iso-8859-15'}.get(cp, 'utf-8')
    for soort, ruw in (('html', lambda: msg.html_body), ('text', lambda: msg.plain_text_body)):
        try:
            data = ruw()
        except Exception:  # noqa: BLE001
            data = None
        if data:
            if isinstance(data, bytes):
                try:
                    tekst = data.decode(enc)
                except (UnicodeDecodeError, LookupError):
                    tekst = data.decode('cp1252', 'replace')
            else:
                tekst = str(data)
            return soort, tekst.strip('\x00')
    try:
        rtf = msg.rtf_body
    except Exception:  # noqa: BLE001
        rtf = None
    if rtf:
        t = rtf.decode('cp1252', 'replace') if isinstance(rtf, bytes) else str(rtf)   # alleen RTF (zeldzaam): als platte tekst
        t = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes([int(m.group(1), 16)]).decode('cp1252', 'replace'), t)
        t = re.sub(r'\\par[d]?', '\n', t)
        t = re.sub(r'\{\\\*[^{}]*\}|\\[a-z]+-?\d* ?|[{}]', '', t)
        return 'text', t.strip()
    return 'text', ''


def _bijlagen(msg) -> list[dict]:
    uit = []
    for i in range(getattr(msg, 'number_of_attachments', 0) or 0):
        try:
            a = msg.get_attachment(i)
            p = _props(a)
            methode = _getal(p, TAG['a_methode']) or 1
            naam = _tekst(p, TAG['a_lang']) or _tekst(p, TAG['a_kort']) or (a.long_filename if hasattr(a, 'long_filename') else '') or f'bijlage{i + 1}'
            if methode == 5:   # ingesloten bericht (doorgestuurd als bijlage) -> .eml
                titel = _tekst(p, TAG['naam']) or naam or 'Bericht'
                data = None
                if a.number_of_sub_items:
                    sub = a.get_sub_item(0)
                    titel = getattr(sub, 'subject', '') or titel
                    data = _eml(sub)
                elif a.size:
                    data = _eml_uit_pc(a.read_buffer(a.size), titel)   # pypff geeft hier de ruwe eigenschappen: zelf lezen
                if data:
                    uit.append({'name': re.sub(r'[\\/:*?"<>|]', '_', titel)[:120] + '.eml', 'type': 'message/rfc822', 'data': data, 'inline': False, 'cid': ''})
                continue
            grootte = a.size or 0
            data = a.read_buffer(grootte) if grootte else b''
            uit.append({'name': naam, 'type': _tekst(p, TAG['a_mime']) or 'application/octet-stream', 'data': data,
                        'inline': bool(_tekst(p, TAG['a_cid'])), 'cid': _tekst(p, TAG['a_cid'])})
        except Exception as e:  # noqa: BLE001
            log.info('PST-bijlage overgeslagen: %s', str(e)[:120])
    return uit


def _eml(msg) -> bytes:
    """Ingesloten bericht als .eml (onderwerp, afzender, ontvangers, datum, tekst en bijlagen)."""
    p = _props(msg)
    m = EmailMessage()
    m['Subject'] = (getattr(msg, 'subject', '') or '').replace('\n', ' ')
    afz = _tekst(p, TAG['zender_smtp']) or _tekst(p, TAG['zender_mail'])
    m['From'] = email.utils.formataddr((getattr(msg, 'sender_name', '') or '', afz)) if afz else (getattr(msg, 'sender_name', '') or '')
    for soort, veld in (('to', 'To'), ('cc', 'Cc')):
        l = [email.utils.formataddr((r['name'], r['address'])) for r in _ontvangers(msg) if r['type'] == soort and r['address']]
        if l:
            m[veld] = ', '.join(l)
    d = getattr(msg, 'delivery_time', None) or getattr(msg, 'client_submit_time', None)
    if d:
        m['Date'] = email.utils.format_datetime(d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d)
    soort, tekst = _body(msg, p)
    m.set_content(tekst or '', subtype='html' if soort == 'html' else 'plain')
    for x in _bijlagen(msg):
        if x['type'] == 'message/rfc822':
            m.add_attachment(x['data'], maintype='application', subtype='octet-stream', filename=x['name'])
        else:
            hoofd, _, sub = (x['type'] or 'application/octet-stream').partition('/')
            m.add_attachment(x['data'], maintype=hoofd or 'application', subtype=sub or 'octet-stream', filename=x['name'])
    return bytes(m)


def bericht(msg, in_concepten: bool = False) -> dict:
    """PST-bericht -> Graph-bericht (dict) + bijlagen + sleutel om dubbelingen te herkennen."""
    p = _props(msg)
    koppen = ''
    try:
        koppen = msg.transport_headers or ''
    except Exception:  # noqa: BLE001
        pass
    kop = _uit_kop(koppen)
    soort, tekst = _body(msg, p)
    ontv = _ontvangers(msg)
    ontvangen = msg.delivery_time if getattr(msg, 'delivery_time', None) else _datum(p, 0x0E06)
    verzonden = msg.client_submit_time if getattr(msg, 'client_submit_time', None) else _datum(p, 0x0039)
    vlaggen = _getal(p, TAG['vlaggen'])
    vlaggen = 1 if vlaggen is None else vlaggen   # 0 = ongelezen: niet vervangen
    if not in_concepten:
        vlaggen &= ~0x8   # MSGFLAG_UNSENT eraf: geen concept
    afz_naam = _tekst(p, TAG['zender_naam']) or (getattr(msg, 'sender_name', '') or '')
    afz = _adres(afz_naam, _tekst(p, TAG['zender_smtp']) or (_tekst(p, TAG['zender_mail']) if '@' in _tekst(p, TAG['zender_mail']) else ''))
    namens = _adres(_tekst(p, TAG['namens_naam']), _tekst(p, TAG['namens_smtp']) or (_tekst(p, TAG['namens_mail']) if '@' in _tekst(p, TAG['namens_mail']) else ''))
    g: dict = {'subject': (getattr(msg, 'subject', '') or '')[:255], 'body': {'contentType': 'html' if soort == 'html' else 'text', 'content': tekst or ''},
               'importance': {0: 'low', 2: 'high'}.get(_getal(p, TAG['prio']), 'normal')}
    van = (kop.get('from') or [None])[0] or namens or afz
    if van and van['emailAddress'].get('address'):
        g['from'] = van
        if afz and afz['emailAddress'].get('address'):
            g['sender'] = afz
    for sleutel, veld in (('to', 'toRecipients'), ('cc', 'ccRecipients')):
        l = kop.get(sleutel) or [_adres(r['name'], r['address']) for r in ontv if r['type'] == sleutel]
        l = [x for x in l if x and x['emailAddress'].get('address')]
        if l:
            g[veld] = l[:500]
    bcc = [_adres(r['name'], r['address']) for r in ontv if r['type'] == 'bcc']
    bcc = [x for x in bcc if x and x['emailAddress'].get('address')]
    if bcc:
        g['bccRecipients'] = bcc[:500]
    if kop.get('replyTo'):
        g['replyTo'] = kop['replyTo'][:20]
    vlag = _getal(p, TAG['vlag'])
    if vlag in (1, 2):
        g['flag'] = {'flagStatus': 'complete' if vlag == 1 else 'flagged'}
    ext = [{'id': 'Integer 0x0E07', 'value': str(vlaggen)}]
    if ontvangen:
        ext.append({'id': 'SystemTime 0x0E06', 'value': _iso(ontvangen)})
    if verzonden:
        ext.append({'id': 'SystemTime 0x0039', 'value': _iso(verzonden)})
    msgid = _tekst(p, TAG['msgid']) or kop.get('msgid') or ''
    if msgid:
        ext.append({'id': 'String 0x1035', 'value': msgid[:500]})
    g['singleValueExtendedProperties'] = ext
    sleutel = msgid.lower() if msgid else f"{g['subject'].lower()}|{_iso(ontvangen or verzonden) or ''}"
    return {'graph': g, 'attachments': _bijlagen(msg), 'key': sleutel}


def _nl(d: datetime) -> datetime:
    """UTC -> Nederlandse tijd zonder tijdzonedatabase (Windows heeft die niet): EU-zomertijd van de laatste zondag van maart
    01:00 UTC tot de laatste zondag van oktober 01:00 UTC."""
    from datetime import timedelta

    def laatste_zondag(jaar: int, maand: int) -> datetime:
        x = datetime(jaar, maand, 31, 1, 0)
        return x - timedelta(days=(x.weekday() + 1) % 7)
    d = d.replace(tzinfo=None)
    zomer = laatste_zondag(d.year, 3) <= d < laatste_zondag(d.year, 10)
    return d + timedelta(hours=2 if zomer else 1)


def afspraak(msg) -> dict | None:
    """PST-afspraak -> Graph-event (zonder deelnemers: dan gaan er geen uitnodigingen uit). None = terugkerend of zonder tijd."""
    p = _props(msg)
    begin, eind = _datum(p, TAG['start']), _datum(p, TAG['eind'])
    if not begin or not eind:
        return None
    klasse = _tekst(p, TAG['msgklasse'])
    if 'Recurrence' in klasse or 'Exception' in klasse:
        return None
    soort, tekst = _body(msg, p)
    duur = (eind - begin).total_seconds()
    hele_dag = duur >= 86400 and duur % 86400 == 0 and begin.hour in (0, 22, 23) and begin.minute == 0
    ev = {'subject': (getattr(msg, 'subject', '') or '')[:255], 'body': {'contentType': 'html' if soort == 'html' else 'text', 'content': tekst or ''},
          'isReminderOn': False, 'showAs': 'busy'}
    if hele_dag:
        b, e = _nl(begin).date(), _nl(eind).date()
        ev.update(isAllDay=True, start={'dateTime': f'{b}T00:00:00', 'timeZone': 'W. Europe Standard Time'}, end={'dateTime': f'{e}T00:00:00', 'timeZone': 'W. Europe Standard Time'})
    else:
        ev.update(start={'dateTime': begin.strftime('%Y-%m-%dT%H:%M:%S'), 'timeZone': 'UTC'}, end={'dateTime': eind.strftime('%Y-%m-%dT%H:%M:%S'), 'timeZone': 'UTC'})
    herh = _herhaling(p, begin, eind)
    if herh:   # terugkerend: in Nederlandse tijd, zodat het tijdstip na de zomertijdwissel klopt
        if not hele_dag:
            ev['start'] = {'dateTime': _nl(begin).strftime('%Y-%m-%dT%H:%M:%S'), 'timeZone': 'W. Europe Standard Time'}
            ev['end'] = {'dateTime': _nl(eind).strftime('%Y-%m-%dT%H:%M:%S'), 'timeZone': 'W. Europe Standard Time'}
        ev['recurrence'] = herh
    elif (_getal(p, 0x1080) or 0) in (0x401, 0x403):   # wel terugkerend, maar het patroon is onleesbaar
        return None
    # Graph geeft de begintijd in UTC terug: ook de sleutel van een terugkerende afspraak in UTC, anders komt die bij opnieuw starten dubbel in de agenda
    return {'graph': ev, 'key': f"{ev['subject'].lower()}|{ev['start']['dateTime'][:16] if hele_dag else begin.strftime('%Y-%m-%dT%H:%M')}"}


def contact(msg) -> dict:
    p = _props(msg)
    naam = _tekst(p, TAG['naam']) or (getattr(msg, 'subject', '') or '')
    c = {'displayName': naam, 'givenName': _tekst(p, TAG['voornaam']), 'surname': _tekst(p, TAG['achternaam']), 'companyName': _tekst(p, TAG['bedrijf']),
         'jobTitle': _tekst(p, TAG['functie']), 'department': _tekst(p, TAG['afdeling'])}
    c = {k: v for k, v in c.items() if v}
    if _tekst(p, TAG['tel_mobiel']):
        c['mobilePhone'] = _tekst(p, TAG['tel_mobiel'])
    if _tekst(p, TAG['tel_werk']):
        c['businessPhones'] = [_tekst(p, TAG['tel_werk'])]
    if _tekst(p, TAG['tel_thuis']):
        c['homePhones'] = [_tekst(p, TAG['tel_thuis'])]
    adres = {k: _tekst(p, TAG[t]) for k, t in (('street', 'straat'), ('city', 'plaats'), ('postalCode', 'postcode'), ('countryOrRegion', 'land'), ('state', 'provincie'))}
    if any(adres.values()):
        c['businessAddress'] = {k: v for k, v in adres.items() if v}
    mails = set()
    for e in p.values():   # e-mailadressen staan in 'benoemde' eigenschappen: alle tekstwaarden met een @ die op een adres lijken
        try:
            t = e.data_as_string or ''
        except Exception:  # noqa: BLE001
            continue
        if t and len(t) < 200 and re.fullmatch(r'[^@\s<>"]+@[^@\s<>"]+\.[A-Za-z]{2,}', t.strip()):
            mails.add(t.strip().lower())
    if mails:
        c['emailAddresses'] = [{'address': m, 'name': naam} for m in sorted(mails)[:3]]
    soort, tekst = _body(msg, p)
    if tekst:
        c['personalNotes'] = re.sub(r'<[^>]+>', ' ', tekst)[:4000] if soort == 'html' else tekst[:4000]
    return {'graph': c, 'key': f"{naam.lower()}|{(c.get('emailAddresses') or [{}])[0].get('address', '')}"}


# ---------------------------------------------------------------- doelmappen in het postvak
def _json(r, wat: str) -> dict:
    if r.status_code >= 400:
        raise ApiFout(f'{wat}: {r.status_code} {r.text[:200]}', r.status_code)
    return r.json() if r.content else {}


def _kindmap(tok, basis: str, ouder_id: str, naam: str, soort: str) -> str:
    """Bestaande submap met deze naam, anders aanmaken. soort: mail|contacten."""
    pad = 'mailFolders' if soort == 'mail' else 'contactFolders'
    naam_q = naam.replace("'", "''")
    lijst = f'{basis}/{pad}/{ouder_id}/childFolders' if ouder_id else f'{basis}/{pad}'   # contacten: '' = de standaardmap Contactpersonen
    l = M.alle(tok, f"{lijst}?$filter=displayName eq '{naam_q}'&$select=id,displayName")
    if l:
        return l[0]['id']
    r = M.graph(tok, 'POST', lijst, json={'displayName': naam[:255]})
    if r.status_code == 409:   # tegelijk aangemaakt
        l = M.alle(tok, f"{lijst}?$filter=displayName eq '{naam_q}'&$select=id")
        if l:
            return l[0]['id']
    return _json(r, f"Map '{naam}' maken")['id']


def contact_url(basis: str, fid: str) -> str:
    """Contactpersonen in een map; fid '' = de standaardmap Contactpersonen."""
    return f'{basis}/contactFolders/{fid}/contacts' if fid else f'{basis}/contacts'


def _agenda(tok, basis: str, naam: str) -> str:
    l = [x for x in M.alle(tok, f'{basis}/calendars?$select=id,name') if _norm(x.get('name')) == _norm(naam)]
    if l:
        return l[0]['id']
    return _json(M.graph(tok, 'POST', f'{basis}/calendars', json={'name': naam[:255]}), f"Agenda '{naam}' maken")['id']


def _bestaand(tok, basis: str, soort: str, fid: str) -> set:
    """Sleutels van wat er al in de doelmap staat (voor opnieuw starten zonder dubbelingen)."""
    uit = set()
    if soort == 'mail':
        url = (f"{basis}/mailFolders/{fid}/messages?$top=999&$select=subject,receivedDateTime,sentDateTime"
               "&$expand=singleValueExtendedProperties($filter=id eq 'String 0x1035')")
        for m in M.alle(tok, url):
            mid = next((x.get('value') for x in m.get('singleValueExtendedProperties') or []), '')
            if mid:   # Exchange geeft een geïmporteerd bericht zonder eigen ID er zelf een: beide sleutels bewaren
                uit.add(mid.lower())
            uit.add(f"{(m.get('subject') or '').lower()}|{(m.get('receivedDateTime') or '')[:19]}Z")
    elif soort == 'agenda':
        for e in M.alle(tok, f'{basis}/calendars/{fid}/events?$top=999&$select=subject,start'):
            uit.add(f"{(e.get('subject') or '').lower()}|{((e.get('start') or {}).get('dateTime') or '')[:16]}")
    elif soort == 'contacten':
        for x in M.alle(tok, f'{contact_url(basis, fid)}?$top=999&$select=displayName,emailAddresses'):
            uit.add(f"{(x.get('displayName') or '').lower()}|{((x.get('emailAddresses') or [{}])[0] or {}).get('address', '').lower()}")
    return uit


# ---------------------------------------------------------------- de import
def _uit(job: dict) -> dict:
    with job['lk']:
        tot = {k: sum(x[k] for x in job['items']) for k in ('total', 'done', 'skipped', 'failed', 'bytes')}
        return {k: job[k] for k in ('state', 'started', 'ended', 'items', 'errors', 'current')} | {'totals': tot}


def _fout(job: dict, it: dict, map_: str, onderwerp: str, tekst: str) -> None:
    with job['lk']:
        it['failed'] += 1
        if len(job['errors']) < 1000:
            job['errors'].append({'source': it['label'], 'folder': map_, 'item': onderwerp[:120], 'error': tekst[:250]})


def _zet_bericht(job: dict, it: dict, basis: str, fid: str, mpad: str, b: dict) -> None:
    tok = job['tok']
    g = dict(b['graph'])
    bijl = b['attachments']
    klein = [a for a in bijl if len(a['data']) < 2 * 1024 * 1024]
    if sum(len(a['data']) for a in klein) < 2_500_000 and len(klein) == len(bijl):
        if bijl:
            g['attachments'] = [_bijlage_json(a) for a in bijl]
        bijl = []
    m = {}
    try:
        r = M.graph(tok, 'POST', f'{basis}/mailFolders/{fid}/messages', json=g)
        m = _json(r, 'Bericht maken')
        for a in bijl:
            if len(a['data']) < 3 * 1024 * 1024:
                _json(M.graph(tok, 'POST', f"{basis}/messages/{m['id']}/attachments", json=_bijlage_json(a)), 'Bijlage')
            else:
                s = _json(M.graph(tok, 'POST', f"{basis}/messages/{m['id']}/attachments/createUploadSession",
                                  json={'AttachmentItem': {'attachmentType': 'file', 'name': a['name'][:255], 'size': len(a['data']), 'isInline': a['inline'], 'contentId': a['cid'] or None}}), 'Grote bijlage')
                url, n = s['uploadUrl'], 0
                while n < len(a['data']):
                    deel = a['data'][n:n + 4 * 1024 * 1024]
                    u = M.S.put(url, data=deel, headers={'Content-Range': f'bytes {n}-{n + len(deel) - 1}/{len(a["data"])}', 'Content-Length': str(len(deel))}, timeout=(20, 300))
                    if u.status_code not in (200, 201):
                        raise ApiFout(f'Grote bijlage {a["name"]}: {u.status_code}')
                    n += len(deel)
        with job['lk']:
            it['done'] += 1
            it['bytes'] += len(str(g.get('body', {}).get('content', ''))) + sum(len(a['data']) for a in b['attachments'])
    except (ApiFout, requests.RequestException, KeyError) as e:
        tekst = str(e) if isinstance(e, ApiFout) else 'de verbinding viel weg'
        if m.get('id'):   # bericht stond er al, maar zonder (alle) bijlagen: weghalen, anders slaat opnieuw starten hem over en blijven ze weg
            try:
                r = M.graph(tok, 'DELETE', f"{basis}/messages/{m['id']}")
                if r.status_code >= 400:
                    tekst += ' (het bericht staat er zonder alle bijlagen)'
            except ApiFout:
                tekst += ' (het bericht staat er zonder alle bijlagen)'
        _fout(job, it, mpad, g.get('subject') or '', tekst)


def _bijlage_json(a: dict) -> dict:
    x = {'@odata.type': '#microsoft.graph.fileAttachment', 'name': a['name'][:255], 'contentType': a['type'] or 'application/octet-stream',
         'contentBytes': base64.b64encode(a['data']).decode()}
    if a['inline'] and a['cid']:
        x.update(isInline=True, contentId=a['cid'])
    return x


def _pst(job: dict, it: dict) -> None:
    tok = job['tok']
    basis = f"/users/{it['user']}"
    r = M.graph(tok, 'GET', f'{basis}/mailFolders/inbox?$select=id')
    if r.status_code == 404:
        raise ApiFout(f"{it['user']} heeft (nog) geen postvak. Geef eerst een licentie met Exchange Online.")
    _json(r, 'Postvak openen')
    f = _open(it['path'])
    try:
        boom = [m for m in _boom(f) if not m['skip']]
        opties = it.get('options') or {}
        top = {m['path']: m['target'] for m in boom if m['depth'] == 0}
        weg = ({'deleteditems'} if not opties.get('deleted', True) else set()) | ({'junkemail'} if not opties.get('junk') else set())
        boom = [m for m in boom if top.get(m['path'].split('/')[0]) not in weg]
        with job['lk']:
            it['total'] = sum(m['count'] for m in boom)
        doel: dict = {}   # pst-pad -> (soort, map-id)
        for m in boom:
            if job['stop']:
                return
            with job['lk']:
                it['folder'] = m['path']
            soort = m['kind']
            ouder = doel.get(m['parentPath'])   # None: bovenste map, of het maken van de bovenliggende map is mislukt
            try:
                if soort == 'agenda':
                    if m['depth'] == 0 and m['target'] == 'calendar':
                        fid = _json(M.graph(tok, 'GET', f'{basis}/calendar?$select=id'), 'Agenda')['id']
                    else:
                        fid = _agenda(tok, basis, m['path'].replace('/', ' - '))
                elif soort == 'contacten':
                    if m['depth'] == 0:
                        fid = ''   # standaardmap Contactpersonen (Graph kent geen vaste naam 'contacts' voor contactmappen; getest)
                        if m['target'] != 'contacts':
                            fid = _kindmap(tok, basis, '', m['name'], 'contacten')
                    else:
                        fid = _kindmap(tok, basis, ouder[1] if ouder and ouder[0] == 'contacten' else '', m['name'], 'contacten')   # contactmap onder een mailmap: onder Contactpersonen
                else:
                    if m['depth'] == 0:
                        fid = _json(M.graph(tok, 'GET', f"{basis}/mailFolders/{m['target']}?$select=id"), m['name'])['id'] if m['target'] else \
                            _kindmap(tok, basis, _json(M.graph(tok, 'GET', f'{basis}/mailFolders/msgfolderroot?$select=id'), 'Postvak')['id'], m['name'], 'mail')
                    else:
                        if not ouder:
                            raise ApiFout('de bovenliggende map kon niet worden gemaakt, daarom is deze map overgeslagen')
                        fid = _kindmap(tok, basis, ouder[1], m['name'], 'mail')
                doel[m['path']] = (soort, fid)
                al = _bestaand(tok, basis, soort, fid) if m['count'] else set()
            except ApiFout as e:
                _fout(job, it, m['path'], '', f'map: {e}')
                continue
            if not m['count']:
                continue
            map_ = m['_map']
            werk: queue.Queue = queue.Queue(maxsize=16)

            def werker():
                while True:
                    taak = werk.get()
                    if taak is None:
                        return
                    try:
                        taak()
                    except Exception as e:  # noqa: BLE001
                        _fout(job, it, m['path'], '', str(e))
            draden = [threading.Thread(target=werker, daemon=True) for _ in range(4)]   # Exchange: max 4 tegelijk per postvak
            for d in draden:
                d.start()
            for i in range(m['count']):
                if job['stop']:
                    break
                try:
                    msg = map_.get_sub_message(i)
                    if soort == 'agenda':
                        x = afspraak(msg)
                        if x is None:
                            with job['lk']:
                                it['skipped'] += 1
                                it['recurring'] = it.get('recurring', 0) + 1
                            continue
                    elif soort == 'contacten':
                        x = contact(msg)
                    else:
                        x = bericht(msg, in_concepten=m['target'] == 'drafts')
                    if x['key'] in al:
                        with job['lk']:
                            it['skipped'] += 1
                        continue
                    al.add(x['key'])
                    if soort == 'mail':
                        werk.put(lambda x=x, fid=fid, p=m['path']: _zet_bericht(job, it, basis, fid, p, x))
                    else:
                        url = f'{basis}/calendars/{fid}/events' if soort == 'agenda' else contact_url(basis, fid)

                        def zet(x=x, url=url, p=m['path']):
                            try:
                                _json(M.graph(tok, 'POST', url, json=x['graph']), 'Opslaan')
                                with job['lk']:
                                    it['done'] += 1
                            except ApiFout as e:
                                _fout(job, it, p, x['graph'].get('subject') or x['graph'].get('displayName') or '', str(e))
                        werk.put(zet)
                except Exception as e:  # noqa: BLE001 - één kapot bericht stopt de rest niet
                    _fout(job, it, m['path'], f'bericht {i + 1}', f'kon niet worden gelezen: {str(e)[:150]}')
            for _ in draden:
                werk.put(None)
            for d in draden:
                d.join()
    finally:
        f.close()


def _draai(job: dict) -> None:
    from .clients import achtergrond
    try:
        with achtergrond():
            for it in job['items']:
                if job['stop']:
                    break
                with job['lk']:
                    job['current'] = it['label']
                    it['state'] = 'bezig'
                try:
                    _pst(job, it)
                    it['state'] = 'gestopt' if job['stop'] else ('klaar' if not it['failed'] else 'klaar met fouten')
                except Exception as e:  # noqa: BLE001
                    with job['lk']:
                        it['state'] = 'fout'
                        job['errors'].append({'source': it['label'], 'folder': '', 'item': '', 'error': str(e)[:300]})
                with job['lk']:
                    it['folder'] = ''
    finally:
        with job['lk']:
            job['state'] = 'gestopt' if job['stop'] else 'klaar'
            job['ended'] = datetime.now().strftime('%d-%m %H:%M')
            job['current'] = ''
        M.geheim_weg(job['g'], job['app'], job['keyId'])
        job['tok'].wis()


@api('pst.start')
def pst_start(c: Ctx, b: dict) -> dict:
    """{items: [{path, user, options: {deleted, junk}}]}: PST's importeren (achtergrond, één voor één, 4 berichten tegelijk per postvak)."""
    oud = _JOBS.get(c.t.id)
    if oud and oud['state'] == 'bezig':
        raise ApiFout('Er loopt al een PST-import bij deze klant. Wacht tot die klaar is of stop hem.')
    items = []
    for x in b.get('items') or []:
        pad, user = str(x.get('path') or '').strip(), str(x.get('user') or '').strip()
        if not pad or '@' not in user:
            continue
        if not os.path.isfile(pad):
            raise ApiFout(f'{pad} bestaat niet (meer).')
        items.append({'path': pad, 'user': user, 'label': f'{os.path.basename(pad)} -> {user}', 'options': x.get('options') or {}, 'state': 'wacht', 'folder': '',
                      'total': 0, 'done': 0, 'skipped': 0, 'failed': 0, 'bytes': 0, 'size': os.path.getsize(pad)})
    if not items:
        raise ApiFout('Kies minimaal één PST met een postvak.')
    _pypff()
    app = M.app_zoek(c)
    if not app:
        raise ApiFout('Maak eerst de tijdelijke migratie-app aan (stap 1).')
    geheim, key = M.geheim_maak(c, app)
    try:
        tok = M.token_klaar(c.t.id, app['appId'], geheim, ('Mail.ReadWrite',))
    except Exception:
        M.geheim_weg(c.g, app, key)
        raise
    job = {'tok': tok, 'app': app, 'keyId': key, 'g': c.g, 'items': items, 'errors': [], 'state': 'bezig', 'stop': False,
           'started': datetime.now().strftime('%d-%m %H:%M'), 'ended': '', 'current': '', 'lk': threading.Lock()}
    _JOBS[c.t.id] = job
    threading.Thread(target=_draai, args=(job,), daemon=True, name='pst-import').start()
    c.L(f'PST-import gestart: {len(items)} bestand(en).')
    return {'job': _uit(job)}


@api('pst.job')
def pst_job(c: Ctx, b: dict) -> dict:
    job = _JOBS.get(c.t.id)
    return {'job': _uit(job) if job else None}


@api('pst.stop')
def pst_stop(c: Ctx, b: dict) -> dict:
    job = _JOBS.get(c.t.id)
    if job and job['state'] == 'bezig':
        job['stop'] = True
        c.L('PST-import wordt gestopt.')
    return {}


@api('mig.app')
def mig_app(c: Ctx, b: dict) -> dict:
    """{remove?}: gedeelde tijdelijke migratie-app (status, aanmaken of verwijderen)."""
    if b.get('remove'):
        M.app_weg(c)
    elif b.get('create'):
        M.app_maak(c)
    return M.status(c)


# ---------------------------------------------------------------- ingesloten berichten en terugkerende afspraken (MS-PST, eigen lezer)
def _pc(buf: bytes) -> dict:
    """Property context (heap-on-node met BTH, MS-PST 2.3) uit één blok: {tag: (type, bytes)}. Waarden in een subnode (groot) ontbreken."""
    import struct
    uit: dict = {}
    if len(buf) < 12 or buf[2] != 0xEC or buf[3] != 0xBC:
        return uit
    ib = struct.unpack_from('<H', buf, 0)[0]
    c_alloc = struct.unpack_from('<H', buf, ib)[0]
    offs = struct.unpack_from(f'<{c_alloc + 1}H', buf, ib + 4)

    def hid(h: int) -> bytes:
        if h & 0x1F or not h:
            return b''
        i = (h >> 5) & 0x7FF
        if (h >> 16) or not 1 <= i <= c_alloc:
            return b''
        return buf[offs[i - 1]:offs[i]]
    kop = hid(struct.unpack_from('<I', buf, 4)[0])
    if len(kop) < 8 or kop[0] != 0xB5 or kop[1] != 2 or kop[2] != 6 or kop[3] != 0:
        return uit
    rec = hid(struct.unpack_from('<I', kop, 4)[0])
    for i in range(0, len(rec) - 7, 8):
        tag, soort, w = struct.unpack_from('<HHI', rec, i)
        if soort in (0x0002, 0x0003, 0x000B, 0x000A):
            uit[tag] = (soort, struct.pack('<I', w))
        else:
            uit[tag] = (soort, hid(w))
    return uit


def _pc_tekst(pc: dict, tag: int) -> str:
    soort, d = pc.get(tag, (0, b''))
    if not d:
        return ''
    if soort == 0x001F:
        return d.decode('utf-16-le', 'ignore').strip('\x00')
    if soort == 0x001E:
        return d.decode('cp1252', 'ignore').strip('\x00')
    if soort == 0x0102:
        return d.decode('utf-8', 'ignore')
    return ''


def _pc_tijd(pc: dict, tag: int) -> datetime | None:
    import struct
    soort, d = pc.get(tag, (0, b''))
    if soort != 0x0040 or len(d) < 8:
        return None
    try:
        from datetime import timedelta
        return datetime(1601, 1, 1) + timedelta(microseconds=struct.unpack('<Q', d[:8])[0] // 10)
    except (OverflowError, ValueError):
        return None


def _eml_uit_pc(buf: bytes, naam: str) -> bytes | None:
    """Ingesloten bericht (ruwe property context) als .eml: onderwerp, afzender, ontvangers, datum en tekst."""
    pc = _pc(buf)
    if not pc:
        return None
    m = EmailMessage()
    m['Subject'] = (_pc_tekst(pc, 0x0037) or naam or 'Bericht').replace('\n', ' ')
    afz = _pc_tekst(pc, 0x5D01) or _pc_tekst(pc, 0x0C1F)
    afz_naam = _pc_tekst(pc, 0x0C1A)
    if afz_naam or afz:
        m['From'] = email.utils.formataddr((afz_naam, afz)) if '@' in afz else afz_naam
    for tag, veld in ((0x0E04, 'To'), (0x0E03, 'Cc')):
        t = _pc_tekst(pc, tag)
        if t:
            m[veld] = t.replace(';', ',')
    d = _pc_tijd(pc, 0x0E06) or _pc_tijd(pc, 0x0039)
    if d:
        m['Date'] = email.utils.format_datetime(d.replace(tzinfo=timezone.utc))
    html, tekst = _pc_tekst(pc, 0x1013), _pc_tekst(pc, 0x1000)
    if html:
        m.set_content(html, subtype='html')
    else:
        m.set_content(tekst or '(De inhoud van dit doorgestuurde bericht stond niet in het PST-bestand.)')
    return bytes(m)


def _herhaling(p: dict, begin: datetime, eind: datetime) -> dict | None:
    """Terugkerende afspraak: het herhalingspatroon (PidLidAppointmentRecur, herkend aan de kop 0x3004 0x3004) -> Graph-recurrence."""
    import struct
    blob = None
    for tag, e in p.items():
        if tag >= 0x8000:
            try:
                d = e.data or b''
            except Exception:  # noqa: BLE001
                continue
            if len(d) >= 50 and d[:4] == b'\x04\x30\x04\x30':
                blob = d
                break
    if blob is None:
        return None
    try:
        freq, soort = struct.unpack_from('<HH', blob, 4)
        periode = struct.unpack_from('<I', blob, 14)[0]
        pos = 22
        dagen_mask = dag = nummer = 0
        if soort == 1:   # week
            dagen_mask = struct.unpack_from('<I', blob, pos)[0]
            pos += 4
        elif soort in (2, 4, 0xA, 0xC):   # dag van de maand
            dag = struct.unpack_from('<I', blob, pos)[0]
            pos += 4
        elif soort in (3, 0xB):   # n-de weekdag van de maand
            dagen_mask, nummer = struct.unpack_from('<II', blob, pos)
            pos += 8
        eind_type, aantal = struct.unpack_from('<II', blob, pos)
        pos += 12   # + FirstDOW
        verwijderd = struct.unpack_from('<I', blob, pos)[0]
        pos += 4 + 4 * verwijderd
        gewijzigd = struct.unpack_from('<I', blob, pos)[0]
        pos += 4 + 4 * gewijzigd
        _start_min, eind_min = struct.unpack_from('<II', blob, pos)
    except struct.error:
        return None
    from datetime import timedelta
    namen = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday']
    dagen = [namen[i] for i in range(7) if dagen_mask & (1 << i)]
    lokaal = _nl(begin)
    if freq == 0x200A:
        patroon = {'type': 'daily', 'interval': max(1, periode // 1440)} if soort == 0 else {'type': 'weekly', 'interval': 1, 'daysOfWeek': dagen or [namen[(lokaal.weekday() + 1) % 7]]}
    elif freq == 0x200B:
        patroon = {'type': 'weekly', 'interval': max(1, periode), 'daysOfWeek': dagen or [namen[(lokaal.weekday() + 1) % 7]], 'firstDayOfWeek': 'monday'}
    elif freq == 0x200C:
        patroon = {'type': 'absoluteMonthly', 'interval': max(1, periode), 'dayOfMonth': dag or lokaal.day} if soort in (2, 4) else \
            {'type': 'relativeMonthly', 'interval': max(1, periode), 'daysOfWeek': dagen, 'index': {1: 'first', 2: 'second', 3: 'third', 4: 'fourth', 5: 'last'}.get(nummer, 'first')}
    elif freq == 0x200D:
        patroon = {'type': 'absoluteYearly', 'interval': max(1, periode // 12), 'dayOfMonth': dag or lokaal.day, 'month': lokaal.month} if soort in (2, 4) else \
            {'type': 'relativeYearly', 'interval': max(1, periode // 12), 'daysOfWeek': dagen, 'index': {1: 'first', 2: 'second', 3: 'third', 4: 'fourth', 5: 'last'}.get(nummer, 'first'), 'month': lokaal.month}
    else:
        return None
    bereik: dict = {'startDate': lokaal.date().isoformat(), 'recurrenceTimeZone': 'W. Europe Standard Time'}
    if eind_type == 0x2022 and aantal:
        bereik.update(type='numbered', numberOfOccurrences=int(aantal))
    elif eind_type == 0x2021:
        einddatum = datetime(1601, 1, 1) + timedelta(minutes=eind_min)
        bereik.update(type='endDate', endDate=einddatum.date().isoformat())
    else:
        bereik['type'] = 'noEnd'
    return {'pattern': patroon, 'range': bereik}
