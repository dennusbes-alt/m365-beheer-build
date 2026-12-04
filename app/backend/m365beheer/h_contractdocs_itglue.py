"""Contractdocumenten ook in IT Glue (wens Justdata, 04-12-2026).

Per klant (IT Glue-organisatie met dezelfde naam als het Autotask-bedrijf) staat in het menu een eigen onderdeel
'Contractdocumenten' (flexible asset type van de app, `TYPE`): een regel per document (NDA, verwerkersovereenkomst, SLA,
bewijs van ondertekening) met soort, status (gemaakt / getekend), datum en de PDF als bijlage. Zo staat alles bij de klant
in een logische map, los van de werkinstructies.

- Na het maken (`sa.docs.maken`, alleen definitieve PDF's, geen concepten) en na ondertekening via Signify (getekende PDF's en het
  bewijsrapport) op de achtergrond: `opslaan_achtergrond`. Een fout geeft nooit een melding aan de medewerker, alleen het logboek.
- Inhalen (`inhalen`, eens per sessie, vanuit de Signify-bewaker en het overzicht): getekende enveloppen en de laatste definitieve
  versie per klant die nog niet in IT Glue staan.
- Wat al in IT Glue staat: gedeeld 'contractdocs-itglue' {sleutel: {at, assets}}; sleutel 'v:<bedrijf>:<versie>' of 's:<envelop>'.
"""
from __future__ import annotations

import base64
import html
import json
import logging
import re
import threading
from datetime import datetime

from .clients import ApiFout
from .h_backup import GEDEELD

log = logging.getLogger('m365beheer')

TYPE = 'Contractdocumenten (Justdata beheer)'
STAND = 'contractdocs-itglue'
_lock = threading.Lock()
_TYPE_ID: dict = {}
_INGEHAALD = {'klaar': False}


def _ig():
    from . import h_itglue as IG
    return IG


def gekoppeld() -> bool:
    try:
        return bool(_ig()._sleutel())
    except Exception:  # noqa: BLE001
        return False


def _stand() -> dict:
    w = GEDEELD.lees_raw(STAND, 0)
    try:
        d = json.loads(w) if w else {}
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


def _markeer(sleutel: str, info: dict) -> None:
    with _lock:
        d = _stand()
        d[sleutel] = info
        GEDEELD.schrijf_raw(STAND, json.dumps(d, ensure_ascii=False, separators=(',', ':')))


def _type_id() -> str:
    if _TYPE_ID.get('id'):
        return _TYPE_ID['id']
    IG = _ig()
    for t in IG._alle('/flexible_asset_types'):
        if (t.get('attributes') or {}).get('name') == TYPE:
            _TYPE_ID['id'] = t['id']
            return t['id']
    velden = [('Document', 'Text', True, True), ('Soort', 'Text', False, True), ('Status', 'Text', False, True),
              ('Datum', 'Text', False, True), ('Toelichting', 'Textbox', False, False)]
    body = {'data': {'type': 'flexible_asset_types', 'attributes': {
        'name': TYPE, 'description': 'Contractdocumenten van de klant (NDA, verwerkersovereenkomst, SLA), gemaakt en ondertekend vanuit Justdata beheer.',
        'icon': 'file-text', 'show-in-menu': True, 'enabled': True},
        'relationships': {'flexible_asset_fields': {'data': [
            {'type': 'flexible_asset_fields', 'attributes': {'order': i + 1, 'name': n, 'kind': k, 'required': req, 'show-in-list': lijst, 'use-for-title': i == 0}}
            for i, (n, k, req, lijst) in enumerate(velden)]}}}}
    r = IG._req('POST', '/flexible_asset_types', body=body)
    _TYPE_ID['id'] = (r.get('data') or {}).get('id')
    log.info('IT Glue: type %s aangemaakt', TYPE)
    return _TYPE_ID['id']


def soort_van(naam: str) -> str:
    n = naam.lower()
    if 'bewijs' in n:
        return 'Bewijs van ondertekening'
    if 'verwerker' in n:
        return 'Verwerkersovereenkomst'
    if 'geheimhouding' in n or 'nda' in n:
        return 'Geheimhoudingsovereenkomst (NDA)'
    if 'sla' in n or 'service level' in n or 'dienstverlening' in n:
        return 'Service Level Agreement (SLA)'
    return 'Contractdocument'


def opslaan(sleutel: str, klant: str, bestanden: list[tuple[str, bytes]], status: str, toelichting: str = '') -> dict:
    """PDF's als regels in 'Contractdocumenten' bij de klant in IT Glue. Al gedaan (sleutel) = overslaan."""
    if not bestanden or not gekoppeld():
        return {}
    if sleutel in _stand():
        return _stand()[sleutel]
    IG = _ig()
    org = IG._organisatie(klant) if klant else None
    if not org:
        raise ApiFout(f"Geen IT Glue-organisatie met de naam '{klant}'.")
    tid = _type_id()
    datum = datetime.now().strftime('%d-%m-%Y')
    assets = []
    for naam, inhoud in bestanden:
        titel = re.sub(r'\.pdf$', '', naam, flags=re.I)[:250]
        body = {'data': {'type': 'flexible-assets', 'attributes': {'organization-id': org['id'], 'flexible-asset-type-id': tid, 'traits': {
            'document': titel, 'soort': soort_van(naam), 'status': status, 'datum': datum,
            'toelichting': html.escape(toelichting or '').replace('\n', '<br>')}}}}
        r = IG._req('POST', '/flexible_assets', body=body)
        aid = (r.get('data') or {}).get('id')
        if not aid:
            continue
        try:
            IG._req('POST', f'/flexible_assets/{aid}/relationships/attachments', body={'data': {'type': 'attachments', 'attributes': {
                'attachment': {'content': base64.b64encode(inhoud).decode(), 'file_name': naam}}}})
        except ApiFout as e:
            log.info('IT Glue: bijlage %s bij %s niet geplaatst: %s', naam, klant, e)
        assets.append(aid)
    info = {'at': datetime.now().isoformat(timespec='minutes'), 'org': org['name'], 'assets': assets}
    _markeer(sleutel, info)
    log.info('IT Glue: %d contractdocument(en) bij %s (%s)', len(assets), org['name'], status)
    return info


def opslaan_achtergrond(sleutel: str, klant: str, bestanden: list[tuple[str, bytes]], status: str, toelichting: str = '') -> None:
    def doe():
        try:
            opslaan(sleutel, klant, bestanden, status, toelichting)
        except Exception as e:  # noqa: BLE001 - IT Glue is een extra plek; de medewerker krijgt hier geen foutmelding van
            log.info('Contractdocumenten naar IT Glue (%s): %s', klant, e)
    if bestanden and gekoppeld():
        threading.Thread(target=doe, daemon=True, name='contractdocs-itglue').start()


def inhalen() -> None:
    """Eens per sessie: getekende enveloppen en de laatste definitieve versie per klant die nog niet in IT Glue staan."""
    with _lock:
        if _INGEHAALD['klaar'] or not gekoppeld():
            return
        _INGEHAALD['klaar'] = True
    threading.Thread(target=_inhalen, daemon=True, name='contractdocs-itglue-inhalen').start()


def _inhalen() -> None:
    from . import h_contractdocs as CD
    from . import h_signify as SG
    gedaan = _stand()
    # 1. getekend via Signify
    if SG.gekoppeld():
        for did, rec in SG._alle(vers=True).items():
            if rec.get('status') != 'FINISHED' or f's:{did}' in gedaan:
                continue
            try:
                opslaan(f's:{did}', str(rec.get('company') or ''), getekende_bestanden(int(did)), 'getekend', _getekend_door(rec))
            except Exception as e:  # noqa: BLE001
                log.info('IT Glue inhalen (Signify %s): %s', did, e)
    # 2. laatste definitieve versie per klant
    for cid in CD._json(CD.INDEX, vers=True):
        try:
            rec = CD._json(f'contractdocs:{int(cid)}', vers=True)
        except ValueError:
            continue
        h = next((h for h in rec.get('history') or [] if not h.get('concept') and CD._versie_uit(h)['kind'] == 'bestand' and 'pdf' in (h.get('formats') or ['pdf'])), None)
        if not h or f'v:{cid}:{CD.versie_id(h)}' in gedaan:
            continue
        try:
            klant = str((rec.get('data') or {}).get('naam') or (h.get('data') or {}).get('naam') or '')
            opslaan(f'v:{cid}:{CD.versie_id(h)}', klant, versie_pdfs(int(cid), h), 'gemaakt')
        except Exception as e:  # noqa: BLE001
            log.info('IT Glue inhalen (contractdocumenten %s): %s', cid, e)


def _getekend_door(rec: dict) -> str:
    wie = ', '.join(o.get('name') or '' for o in rec.get('recipients') or [] if o.get('status') == 'FINISHED' and o.get('name'))
    return f'Ondertekend via Signify{f" door {wie}" if wie else ""}.'


def getekende_bestanden(did: int) -> list[tuple[str, bytes]]:
    from . import h_signify as SG
    uit = []
    for x in SG._req('download-document', {'documentId': did}, timeout=180).get('documents') or []:
        if x.get('base64'):
            naam = str(x.get('fileName') or f'document {did}.pdf')
            naam = re.sub(r'(\.pdf)?$', ' (getekend).pdf', naam, count=1, flags=re.I)
            uit.append((naam, base64.b64decode(x['base64'])))
    bewijs = SG._req('download-evidence-report', {'documentId': did}, timeout=180)
    if bewijs.get('base64'):
        uit.append((f'Bewijs van ondertekening {did}.pdf', base64.b64decode(bewijs['base64'])))
    return uit


def versie_pdfs(cid: int, h: dict) -> list[tuple[str, bytes]]:
    """De PDF's van een versie: van deze computer, anders opnieuw uit de momentopname."""
    from pathlib import Path
    from . import h_contractdocs as CD
    from .h_contractdocs_pdf import maak_pdf
    uit = []
    if h.get('folder'):
        for n in h.get('files') or []:
            p = Path(h['folder']) / n
            if n.lower().endswith('.pdf') and p.is_file():
                uit.append((n, p.read_bytes()))
    if uit or not h.get('data'):
        return uit
    k, jj = dict(h['data']), CD.instellingen()
    for key in h.get('docs') or []:
        if key in CD.DOCUMENTEN:
            doc = CD.DOCUMENTEN[key][1](k, jj)
            uit.append((f"{doc['bestand']} {str(h.get('at') or '')[:10]}.pdf", maak_pdf(doc, jj)))
    return uit
