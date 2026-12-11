"""Projectkompas (v2.143): per project in één oogopslag wat compleet is en wat de volgende stap is, plus het auditdossier per onderdeel.

- `pr.kompas {projectId}`: stappen (planning met de klant, taken, informatie, meting, inrichting bij de klant, labelplan, auditdossier,
  documentatie in IT Glue, communicatie, oplevering) met stand ok / bezig / open / later / nvt, uitleg in gewone taal en de knop voor de volgende stap.
  `bereken()` is puur rekenwerk (testbaar zonder Autotask).
- `pr.audit {projectId}`: NIS2 (zorgplicht art. 21 lid 2 a t/m j + meldplicht) of NEN 7510 (per domein): per onderdeel de antwoorden uit de lijsten,
  de controles uit de laatste meting, de taken en het vastgelegde bewijs; wat ontbreekt met de knop om het aan te vullen. `audit()` is puur rekenwerk.
- `pr.audit.pdf {projectId, open?}`: auditdossier als PDF (voor de klant of een auditor), in Downloads; ook als bijlage via Klant informeren
  (pr.bericht met report.phaseId 'audit') en in IT Glue via het feitendocument (h_projectwerk.feitendocument).
- Stand per taak (`taak_stand`): voor taken die iets inrichten (koppeling naar een onderdeel van de app) de controles uit de laatste meting
  en de bijbehorende vragen, bijvoorbeeld 'MFA: 2 van 3 in orde'.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

from .clients import ApiFout
from .context import API, Ctx, api
from .h_backup import _zet_auth

log = logging.getLogger('m365beheer')

# ---------------------------------------------------------------- koppeling taak -> controles en vragen
LINK_CONTROLES = {
    'mfa': ['mfa_reg', 'mfa_enf', 'admins_mfa'], 'auth': ['mfa_reg', 'legacy'], 'ca': ['mfa_enf', 'legacy', 'admins_mfa'],
    'bitlocker': ['bitlocker', 'os', 'patch'], 'intune': ['intune', 'cpol', 'stale'], 'istandaard': ['intune', 'cpol', 'bitlocker', 'patch'],
    'iprofielen': ['cpol', 'bitlocker'], 'iinschrijving': ['intune'], 'autopilot': ['intune'],
    'domeinen': ['spf', 'dkim', 'dmarc'], 'dmarc': ['spf', 'dkim', 'dmarc'], 'exchange': ['forward', 'extern'], 'bedreiging': ['bijlagen', 'extern'],
    'inky': ['extern', 'bijlagen'], 'sharepoint': ['sp', 'od', 'linktype', 'openbaar'], 'groepen': ['openbaar'], 'opruim': ['inactief', 'gasten'],
    'entapps': ['consent'], 'appreg': ['apps'], 'users': ['inactief', 'ga', 'admin_apart'], 'archief': ['labels'], 'nen7510': ['ual', 'mbaudit', 'labels'],
    'siem': ['ual', 'mbaudit'],
    'cstandaard': ['mfa_reg', 'mfa_enf', 'admins_mfa', 'legacy', 'consent', 'apps', 'dkim', 'extern', 'forward', 'bijlagen', 'sp', 'od', 'linktype', 'ual', 'mbaudit'],
}
LINK_VRAGEN = {
    'edr': [('endpoints', 'edr'), ('endpoints', 'aantal'), ('mdr', 'agents'), ('mdr', 'servers')],
    'siem': [('mail', 'saasalerts'), ('mdr', 'test'), ('logging', 'signalering')],
    'backup': [('nen-beleid', 'backup')], 'bullphish': [('awareness', 'gebruikers'), ('awareness', 'nulmeting'), ('nen-beleid', 'awareness')],
    'inky': [('mail', 'inky')], 'dmarc': [('mail', 'domeinen')], 'domeinen': [('mail', 'domeinen')], 'pax8': [('m365', 'licenties')],
    'rmm': [('endpoints', 'aantal'), ('m365', 'beheerd')], 'darkweb': [], 'lic': [('m365', 'licenties')],
}
STATUS_NL = {'ok': 'in orde', 'warn': 'aandacht', 'err': 'actie nodig', 'unknown': 'onbekend'}


def _veld(sets: dict, sk: str, k: str):
    from .h_projectwerk import SETS
    s = SETS.get(sk)
    return next((v for v in s['fields'] if v['k'] == k), None) if s else None


def _vraag_stand(info: dict, actief: list[str], sk: str, k: str) -> dict | None:
    """Een vraag uit een lijst: {title, status ok|warn|err|unknown, text}. None als de lijst niet in het project zit."""
    from .h_projectwerk import SETS, _gevuld, JN_NL
    if sk not in actief:
        return None
    v = _veld(SETS, sk, k)
    if not v:
        return None
    w = (info.get(sk) or {}).get(k)
    if not _gevuld(v, w):
        return {'title': v['l'], 'status': 'unknown', 'text': 'nog niet ingevuld', 'set': sk, 'field': k}
    if v['t'] == 'jn':
        s = (w or {}).get('s')
        return {'title': v['l'], 'status': {'ja': 'ok', 'nvt': 'ok', 'deels': 'warn', 'nee': 'err'}.get(s, 'unknown'),
                'text': JN_NL.get(s, '') + ((': ' + w['t']) if w.get('t') else ''), 'set': sk, 'field': k}
    tekst = f'{len(w)} regel(s)' if isinstance(w, list) else str(w)[:120]
    return {'title': v['l'], 'status': 'ok', 'text': tekst, 'set': sk, 'field': k}


def taak_stand(link_keys: list[str], meting: dict | None, info: dict, actief: list[str]) -> dict | None:
    """Stand bij de klant voor een taak die iets inricht: controles uit de laatste meting + bijbehorende vragen."""
    keys, vragen = [], []
    for lk in link_keys:
        keys += [k for k in LINK_CONTROLES.get(lk, []) if k not in keys]
        vragen += [x for x in LINK_VRAGEN.get(lk, []) if x not in vragen]
    items = []
    if meting:
        per = {x['key']: x for x in meting.get('checks') or []}
        items += [{'title': per[k]['title'], 'status': per[k]['status'], 'text': per[k].get('text') or '', 'source': 'meting'} for k in keys if k in per]
    for sk, k in vragen:
        v = _vraag_stand(info, actief, sk, k)
        if v:
            items.append({**v, 'source': 'lijst'})
    items = [x for x in items if x['status'] != 'unknown' or x.get('source') == 'lijst']
    if not items:
        return {'pending': True, 'text': 'Nog niet gemeten: voer de meting uit om de stand bij de klant te zien.'} if keys and not meting else None
    ok = sum(1 for x in items if x['status'] == 'ok')
    return {'ok': ok, 'total': len(items), 'items': items, 'at': (meting or {}).get('at', ''),
            'state': 'ok' if ok == len(items) else 'err' if any(x['status'] == 'err' for x in items) else 'warn'}


# ---------------------------------------------------------------- auditdossier
# (sleutel, titel, normverwijzing, vragen [(lijst, veld)], controles: NIS2-letter of NEN-categorieën, woorden in taaktitels, IT Glue-document)
AUDIT: dict[str, list[tuple]] = {
    'nis2': [
        ('a', 'a. Risicoanalyse en beveiligingsbeleid', 'NIS2 art. 21 lid 2 a', [('nis2-zorgplicht', 'a'), ('grc', 'assessment'), ('grc', 'policies'), ('nis2-intake', 'verantwoordelijk')],
         'a', ('risico', 'beleid', 'assessment', 'compliance', 'policies', 'nulmeting'), 'aansluiting'),
        ('b', 'b. Incidentbehandeling', 'NIS2 art. 21 lid 2 b', [('nis2-zorgplicht', 'b'), ('procedures', 'melden'), ('mdr', 'isoleren'), ('mdr', 'test')],
         'b', ('incident', 'soc', 'mdr', 'detectie', 'respons'), 'aansluiting'),
        ('c', 'c. Bedrijfscontinuïteit', 'NIS2 art. 21 lid 2 c', [('nis2-zorgplicht', 'c'), ('procedures', 'escalatie')],
         'c', ('back-up', 'backup', 'herstel', 'continu', 'crisis'), 'beheer'),
        ('d', 'd. Toeleveringsketen', 'NIS2 art. 21 lid 2 d', [('nis2-zorgplicht', 'd'), ('keten', 'partners'), ('keten', 'beoordeling')],
         'd', ('keten', 'leverancier'), 'keten'),
        ('e', 'e. Aanschaf, onderhoud en kwetsbaarheden', 'NIS2 art. 21 lid 2 e', [('nis2-zorgplicht', 'e'), ('pentest', 'scope'), ('pentest', 'bevindingen'), ('baseline', 'baseline')],
         'e', ('pentest', 'penetratie', 'kwetsba', 'patch', 'baseline', 'update'), 'inrichting'),
        ('f', 'f. Effectiviteit van de maatregelen', 'NIS2 art. 21 lid 2 f', [('nis2-zorgplicht', 'f'), ('pentest', 'retest'), ('grc', 'score'), ('baseline', 'bewaking')],
         'f', ('retest', 'review', 'eindmeting', 'evaluatie', 'controle'), 'bewijs'),
        ('g', 'g. Cyberhygiëne en training', 'NIS2 art. 21 lid 2 g', [('nis2-zorgplicht', 'g'), ('awareness', 'nulmeting'), ('awareness', 'plan'), ('nis2-intake', 'bestuur')],
         'g', ('awareness', 'training', 'phishing', 'hygi'), 'bewijs'),
        ('h', 'h. Cryptografie en versleuteling', 'NIS2 art. 21 lid 2 h', [('nis2-zorgplicht', 'h')],
         'h', ('bitlocker', 'versleutel', 'crypt', 'label'), 'inrichting'),
        ('i', 'i. Personeel, toegang en bedrijfsmiddelen', 'NIS2 art. 21 lid 2 i', [('nis2-zorgplicht', 'i'), ('procedures', 'autorisatie'), ('procedures', 'inuit'),
                                                                            ('beheerders', 'accounts'), ('wachtwoorden', 'geactiveerd')],
         'i', ('toegang', 'account', 'wachtwoord', 'intune', 'apparat', 'beheerder'), 'inrichting'),
        ('j', 'j. MFA en beveiligde communicatie', 'NIS2 art. 21 lid 2 j', [('nis2-zorgplicht', 'j'), ('wachtwoorden', 'mfa'), ('mail', 'domeinen')],
         'j', ('mfa', 'voorwaardelijke', 'e-mailauth', 'dmarc', 'spf', 'dkim'), 'inrichting'),
        ('meld', 'Meldplicht (24 uur, 72 uur, een maand)', 'NIS2 art. 23', [('nis2-zorgplicht', 'meldplicht'), ('procedures', 'melden'), ('procedures', 'contacten'), ('mdr', 'buiten')],
         None, ('meld',), 'keten'),
    ],
    'nen7510': [
        ('org', 'Organisatie en beleid', 'NEN 7510 5.1, 5.2, 5.35, 6.1', [('nen-beleid', 'ibbeleid'), ('nen-beleid', 'risicoanalyse'), ('nen-beleid', 'managementreview'),
                                                                     ('procedures', 'rollen'), ('intake', 'beslisser')],
         (), ('beleid', 'risico', 'gap', 'organisatie', 'rollen'), 'gap'),
        ('gegevens', 'Gegevens en classificatie', 'NEN 7510 5.12, 5.13, 5.34', [('nen-gegevens', 'systemen'), ('nen-gegevens', 'bijzonder'), ('nen-gegevens', 'classificatie')],
         ('labels',), ('classific', 'label', 'gegevens', 'patiënt', 'patient'), 'procedures'),
        ('toegang', 'Identiteit en toegang', 'NEN 7510 5.15-5.18, 8.2, 8.5', [('beheerders', 'accounts'), ('beheerders', 'breakglass'), ('procedures', 'autorisatie'), ('procedures', 'inuit')],
         ('Identiteit en toegang',), ('mfa', 'toegang', 'account', 'beheerder', 'voorwaardelijke'), 'm365'),
        ('endpoints', 'Werkplekken en endpoints', 'NEN 7510 8.1, 8.7, 8.8, 8.24', [('endpoints', 'edr'), ('endpoints', 'bitlocker'), ('endpoints', 'updates'), ('endpoints', 'lokaleadmin')],
         ('Apparaten',), ('endpoint', 'werkplek', 'bitlocker', 'intune', 'edr', 'patch'), 'endpoint'),
        ('mail', 'E-mail', 'NEN 7510 5.14, 8.7', [('mail', 'domeinen'), ('mail', 'inky'), ('mail', 'saasalerts')],
         ('E-mail',), ('mail', 'dmarc', 'spf', 'dkim', 'inky'), 'mail'),
        ('delen', 'Gegevens delen', 'NEN 7510 5.10, 5.14', [('data', 'extern'), ('data', 'gasten'), ('data', 'openlinks')],
         ('Gegevens en delen',), ('sharepoint', 'onedrive', 'delen', 'teams', 'gast'), 'm365'),
        ('logging', 'Logging en monitoring', 'NEN 7510 8.15, 8.16', [('logging', 'ual'), ('logging', 'mbaudit'), ('logging', 'review'), ('logging', 'signalering')],
         ('Logging en monitoring',), ('logging', 'audit log', 'monitoring', 'siem', 'soc', 'review'), 'm365'),
        ('continu', 'Back-up en continuïteit', 'NEN 7510 8.13, 5.30', [('nen-beleid', 'backup')],
         (), ('back-up', 'backup', 'herstel'), 'procedures'),
        ('incident', 'Incidenten en datalekken', 'NEN 7510 5.24-5.26', [('procedures', 'melden'), ('procedures', 'escalatie'), ('nen-beleid', 'datalekregister'), ('procedures', 'contacten')],
         (), ('incident', 'datalek', 'escalatie'), 'procedures'),
        ('leveranciers', 'Leveranciers en verwerkers', 'NEN 7510 5.19-5.22', [('nen-gegevens', 'verwerkers')],
         (), ('leverancier', 'verwerker'), 'procedures'),
        ('bewust', 'Bewustwording en gebruik', 'NEN 7510 6.3, 5.10', [('nen-beleid', 'awareness'), ('procedures', 'gebruik')],
         (), ('awareness', 'training', 'phishing', 'acceptabel'), 'procedures'),
    ],
}
AUDIT_NAAM = {'nis2': 'NIS2-dossier', 'nen7510': 'NEN 7510-dossier'}


def _controles_voor(meting: dict | None, kind: str, sel) -> list[dict]:
    if not meting or not sel:
        return []
    from .h_projectwerk import NIS2
    if kind == 'nis2':
        keys = [k for k, (_, letter) in NIS2.items() if letter == sel]
        return [x for x in meting.get('checks') or [] if x['key'] in keys]
    return [x for x in meting.get('checks') or [] if x.get('category') in sel or x['key'] in sel]


def _woorden(titel: str, woorden) -> bool:
    t = str(titel or '').lower()
    return any(re.search(r'(?<![a-zà-ÿ])' + re.escape(w), t) for w in woorden)   # begin van een woord: 'rollen' niet in 'uitrollen'


def audit(kind: str, info: dict, actief: list[str], metingen: list[dict], taken: list[dict], taakinfo: dict, docs: list[str]) -> dict | None:
    """Puur rekenwerk: auditdossier per onderdeel. None als de soort geen auditdossier heeft."""
    if kind not in AUDIT:
        return None
    profiel = 'nis2' if kind == 'nis2' else 'nen'
    meting = next((m for m in reversed(metingen) if m.get('profile') == profiel), None)
    uit = []
    for key, titel, norm, vragen, ctrl, woorden, doc in AUDIT[kind]:
        vr = [v for v in (_vraag_stand(info, actief, sk, k) for sk, k in vragen) if v]
        cs = _controles_voor(meting, kind, ctrl)
        tk = [t for t in taken if _woorden(t.get('title'), woorden)]
        bewijs = [{'task': t['title'], 'text': x.get('text'), 'by': x.get('by'), 'at': x.get('at')} for t in tk for x in (taakinfo.get(str(t['id'])) or [])]
        missing = []
        for v in vr:
            if v['status'] == 'unknown':
                missing.append({'text': f"Vraag invullen: {v['title']}", 'action': {'kind': 'set', 'key': v['set']}})
            elif v['status'] in ('err', 'warn'):
                missing.append({'text': f"{v['title']}: {v['text'] or 'nog niet op orde'}", 'action': {'kind': 'set', 'key': v['set']}})
        for x in cs:
            if x['status'] in ('err', 'warn'):
                missing.append({'text': f"Inrichting: {x['title']} ({STATUS_NL.get(x['status'])})", 'action': {'kind': 'meting'}})
        if ctrl and not meting:
            missing.append({'text': 'Technische meting uitvoeren (bewijs van de inrichting)', 'action': {'kind': 'meting'}})
        for t in tk:
            if not t.get('done'):
                missing.append({'text': f"Taak afronden: {t['title']}", 'action': {'kind': 'taak', 'id': t['id']}})
        if tk and not bewijs and all(t.get('done') for t in tk):
            missing.append({'text': 'Bewijs vastleggen bij de taak (wat is gedaan, waar staat het)', 'action': {'kind': 'taakinfo', 'id': tk[0]['id']}})
        punten = [1 if v['status'] == 'ok' else 0.5 if v['status'] == 'warn' else 0 for v in vr] + \
                 [1 if x['status'] == 'ok' else 0.5 if x['status'] == 'warn' else 0 for x in cs if x['status'] != 'unknown'] + \
                 [1 if t.get('done') else 0 for t in tk]
        pct = round(sum(punten) * 100 / len(punten)) if punten else 0
        staat = 'compleet' if punten and not missing else 'leeg' if not any(punten) else 'deels'
        uit.append({'key': key, 'title': titel, 'norm': norm, 'state': staat, 'pct': pct, 'questions': vr,
                    'checks': [{'title': x['title'], 'status': x['status'], 'text': x.get('text') or '', 'ref': x.get('ref') or ''} for x in cs],
                    'tasks': [{'id': t['id'], 'title': t['title'], 'done': bool(t.get('done'))} for t in tk], 'evidence': bewijs[:12],
                    'doc': doc, 'docPresent': bool(docs), 'missing': missing[:12]})
    compleet = sum(1 for x in uit if x['state'] == 'compleet')
    return {'kind': kind, 'name': AUDIT_NAAM[kind], 'parts': uit, 'complete': compleet, 'total': len(uit),
            'pct': round(sum(x['pct'] for x in uit) / len(uit)) if uit else 0,
            'measurement': {'at': meting['at'], 'score': meting.get('score'), 'name': meting.get('name')} if meting else None}


# ---------------------------------------------------------------- kompas
STAP_TITELS = {'planning': 'Planning met de klant', 'taken': 'Taken', 'info': 'Informatie verzamelen', 'meting': 'Meting (nulmeting en eindmeting)',
               'inrichting': 'Inrichting bij de klant', 'labels': 'Gevoeligheidslabels', 'netwerk': 'Netwerk in UniFi', 'uitleg': 'Uitleg aan de medewerkers', 'audit': 'Auditdossier', 'doc': 'Projectdocumentatie in IT Glue',
               'comm': 'Communicatie met de klant', 'oplevering': 'Oplevering'}


def _dagen(s: str) -> int | None:
    for f in ('%Y-%m-%d %H:%M', '%d-%m-%Y %H:%M', '%Y-%m-%d'):
        try:
            return (datetime.now() - datetime.strptime(str(s)[:16] if ' ' in str(s) else str(s)[:10], f)).days
        except ValueError:
            continue
    return None


def bereken(d: dict, werk: dict, st: dict, docstand: dict, auditd: dict | None, labels: dict | None, uitleg: dict | None = None, netwerk: dict | None = None) -> dict:
    """Puur rekenwerk. d = pr.project, werk = pr.werk, st = project-werk (comm, planning, metingen), docstand = doc.project.stand."""
    from .h_projectklant import voortgang
    v = voortgang(d)
    p = d.get('project') or {}
    taken = d.get('tasks') or []
    stappen = []

    def stap(key, state, text, action=None, detail=None):
        stappen.append({'key': key, 'title': STAP_TITELS[key], 'state': state, 'text': text, 'action': action, 'detail': detail or []})

    # 1. planning met de klant
    pl = (st.get('planning') or {}).get('versions') or []
    laatste = pl[-1] if pl else None
    intern = p.get('companyId') in (0, '0')
    if intern:
        stap('planning', 'nvt', 'Intern project: geen akkoord van een klant nodig.')
    elif not laatste:
        stap('planning', 'open', 'Leg de planning (fasen met data) voor aan de klant en vraag akkoord met één klik.', {'kind': 'planning', 'label': 'Planning voorleggen'})
    elif laatste.get('status') == 'akkoord':
        stap('planning', 'ok', f"Akkoord van {laatste.get('name') or 'de klant'} op {laatste.get('answeredAt') or ''} (versie {laatste['nr']}).", {'kind': 'planning', 'label': 'Bekijken'})
    elif laatste.get('status') == 'wijziging':
        stap('planning', 'open', f"De klant vraagt een wijziging: {str(laatste.get('reply') or '')[:200]}", {'kind': 'planning', 'label': 'Planning aanpassen'})
    else:
        dg = _dagen(laatste.get('at') or '')
        stap('planning', 'bezig', f"Voorgelegd op {laatste.get('at')}{f' ({dg} dagen geleden)' if dg else ''}; wacht op akkoord van de klant.",
             {'kind': 'planning', 'label': 'Herinnering sturen' if (dg or 0) >= 3 else 'Bekijken'})

    # 2. taken
    open_ = [t for t in taken if not t.get('done')]
    laat = [t for t in open_ if t.get('late')]
    niemand = [t for t in open_ if not t.get('assignedId')]
    if not taken:
        stap('taken', 'open', 'Er staan nog geen taken in dit project. Voeg fasen en taken toe.', {'kind': 'taak.nieuw', 'label': 'Taak toevoegen'})
    elif not open_:
        stap('taken', 'ok', f'Alle {len(taken)} taken zijn afgerond.')
    else:
        delen = [f"{v['done']} van {v['total']} af"] + ([f'{len(laat)} te laat'] if laat else []) + ([f'{len(niemand)} zonder behandelaar'] if niemand else [])
        eerst = (laat or niemand or open_)[0]
        stap('taken', 'open' if laat or niemand else 'bezig', ', '.join(delen) + f". Nu: {(v.get('next') or {}).get('title') or eerst['title']}.",
             {'kind': 'taak', 'id': eerst['id'], 'label': 'Taak openen'})

    # 3. informatie verzamelen
    sets = werk.get('sets') or []
    if sets:
        onaf = [s for s in sets if s['progress']['reqDone'] < s['progress']['req'] or not s['progress']['done']]
        if not onaf:
            stap('info', 'ok', f'Alle {len(sets)} lijsten zijn compleet.')
        else:
            stap('info', 'open' if v['pct'] >= 50 else 'bezig', f"Nog {werk.get('missing') or 0} verplicht(e) punt(en) open in {len(onaf)} lijst(en). Begin met '{onaf[0]['title']}'; "
                 'de app vult in wat hij al weet.', {'kind': 'set', 'key': onaf[0]['key'], 'label': 'Lijst invullen'},
                 [f"{s['title']}: {s['progress']['done']}/{s['progress']['total']}" for s in onaf[:6]])

    # 4. meting en 5. inrichting bij de klant
    metingen = st.get('metingen') or []
    if werk.get('measure') or metingen:
        if not metingen:
            stap('meting', 'open', 'Leg een nulmeting vast: dat is het startpunt en later het bewijs van de verbetering.', {'kind': 'meting', 'label': 'Nulmeting uitvoeren'})
        elif len(metingen) == 1 and v['pct'] >= 80:
            stap('meting', 'open', f"Nulmeting {metingen[0]['at'][:10]}: {metingen[0].get('score')}%. Het project is bijna klaar: leg de eindmeting vast.",
                 {'kind': 'meting', 'label': 'Eindmeting uitvoeren'})
        elif len(metingen) == 1:
            stap('meting', 'bezig', f"Nulmeting {metingen[0]['at'][:10]}: {metingen[0].get('score')}%. Aan het eind volgt de eindmeting.", {'kind': 'meting', 'label': 'Opnieuw meten'})
        else:
            stap('meting', 'ok', f"{len(metingen)} metingen: van {metingen[0].get('score')}% naar {metingen[-1].get('score')}%.", {'kind': 'meting', 'label': 'Opnieuw meten'})
        m = metingen[-1] if metingen else None
        if m:
            fout = [x for x in m.get('checks') or [] if x['status'] in ('err', 'warn')]
            if not fout:
                stap('inrichting', 'ok', f"Alle {len(m.get('checks') or [])} gemeten onderdelen zijn in orde ({m['at'][:10]}).")
            else:
                stap('inrichting', 'open' if v['pct'] >= 60 else 'bezig', f"{len(fout)} van {len(m.get('checks') or [])} onderdelen vragen nog werk bij de klant (meting {m['at'][:10]}). "
                     'Bij elke taak staat wat er nog mist en waar je het in de app doet.', {'kind': 'meting.resultaten', 'label': 'Bekijken'},
                     [f"{x['title']}: {STATUS_NL.get(x['status'])}" for x in fout[:8]])

    # 5b. UniFi-netwerk (h_projecttemplates_unifi.kompas_stap)
    if netwerk:
        stap('netwerk', netwerk['state'], netwerk['text'], netwerk.get('action'), netwerk.get('detail'))

    # 6. labels
    if labels and labels.get('relevant'):
        stap('labels', labels['state'], labels['text'], {'kind': 'labels', 'label': labels.get('action') or 'Labelplan openen'}, labels.get('detail'))

    # 6b. uitleg aan de medewerkers van de klant over wat nieuw is
    if uitleg:
        stap('uitleg', uitleg['state'], uitleg['text'], {'kind': 'uitleg', 'label': 'Uitleg versturen' if uitleg['state'] != 'ok' else 'Bekijken'}, uitleg.get('detail'))

    # 7. auditdossier
    if auditd:
        mist = [x for x in auditd['parts'] if x['state'] != 'compleet']
        if not mist:
            stap('audit', 'ok', f"{auditd['name']}: alle {auditd['total']} onderdelen zijn compleet en onderbouwd.", {'kind': 'audit', 'label': 'Dossier bekijken'})
        else:
            stap('audit', 'open' if v['pct'] >= 60 else 'bezig', f"{auditd['name']}: {auditd['complete']} van {auditd['total']} onderdelen compleet. Eerst: {mist[0]['title']}.",
                 {'kind': 'audit', 'label': 'Dossier aanvullen'}, [f"{x['title']}: {x['pct']}%" for x in mist[:8]])

    # 8. documentatie in IT Glue
    if docstand.get('planned'):
        stap('doc', 'bezig', 'Wordt binnen enkele minuten bijgewerkt in IT Glue.', {'kind': 'doc', 'label': 'Nu bijwerken'})
    elif docstand.get('docs'):
        dg = _dagen(docstand.get('at') or '')
        stap('doc', 'ok' if dg is not None and dg <= 14 else 'bezig', f"{len(docstand['docs'])} document(en) in IT Glue, bijgewerkt {docstand.get('at') or 'onbekend'}"
             + ('' if dg is None or dg <= 14 else ': werk ze bij') + '. Per onderdeel in 8. Projectdocumentatie.', {'kind': 'doc', 'label': 'Nu bijwerken'})
    else:
        stap('doc', 'open' if taken else 'later', 'Nog geen projectdocumentatie in IT Glue. Die bouwt de app per onderdeel op uit de taken, lijsten en metingen.',
             {'kind': 'doc', 'label': 'Documentatie maken'})

    # 9. communicatie
    comm = st.get('comm') or []
    gemeld = {str(x.get('phaseId')) for x in comm if x.get('phaseId')}
    af_zonder = [f for f in v['phases'] if f['state'] == 'af' and f.get('id') is not None and str(f['id']) not in gemeld]
    if intern:
        stap('comm', 'nvt', 'Intern project.')
    elif af_zonder:
        stap('comm', 'open', f"Fase '{af_zonder[0]['title']}' is af: stuur de klant het faserapport (voortgangsrapportage).",
             {'kind': 'bericht', 'start': {'kind': 'fase', 'phaseId': af_zonder[0]['id']}, 'label': 'Faserapport sturen'})
    elif not comm:
        stap('comm', 'open' if taken else 'later', 'De klant heeft nog niets van dit project gehoord. Stuur een eerste bericht met de aanpak en de planning.',
             {'kind': 'bericht', 'start': {'kind': 'voortgang'}, 'label': 'Klant informeren'})
    else:
        dg = _dagen(comm[-1].get('at') or '')
        stap('comm', 'bezig' if (dg or 0) > 14 and v['pct'] < 100 else 'ok',
             f"{len(comm)} bericht(en) aan de klant, laatste {comm[-1].get('at')}: {comm[-1].get('subject')}" + ('. Tijd voor een voortgangsupdate.' if (dg or 0) > 14 and v['pct'] < 100 else '.'),
             {'kind': 'bericht', 'start': {'kind': 'voortgang'}, 'label': 'Voortgangsupdate'})

    # 10. oplevering
    geleverd = any(x.get('delivery') for x in comm)
    if geleverd:
        stap('oplevering', 'ok', 'Opleveringsdocument verstuurd en opgeslagen in IT Glue.')
    elif v['total'] and v['pct'] == 100:
        stap('oplevering', 'open', 'Alles is af: maak het opleveringsdocument en stuur het naar de klant voor akkoord.', {'kind': 'oplevering', 'label': 'Oplevering maken'})
    else:
        stap('oplevering', 'later', 'Komt aan het eind: de app maakt het opleveringsdocument als alle taken af zijn.')

    telt = [s for s in stappen if s['state'] not in ('nvt', 'later')]
    ok = sum(1 for s in telt if s['state'] == 'ok')
    volgende = next((s for s in stappen if s['state'] == 'open' and s['action']), None) or next((s for s in stappen if s['state'] == 'bezig' and s['action']), None)
    return {'steps': stappen, 'pct': round(ok * 100 / len(telt)) if telt else 0, 'ok': ok, 'total': len(telt), 'next': volgende['key'] if volgende else None}


# ---------------------------------------------------------------- gegevens verzamelen
def _alles(c: Ctx, pid: int) -> tuple[dict, dict, dict]:
    from . import h_projectwerk as PW
    d = API['pr.project'](c, {'id': pid})
    werk = API['pr.werk'](c, {'projectId': pid, 'name': d['project'].get('name'), 'tasks': [{'id': t['id'], 'title': t['title'], 'marks': t.get('marks')} for t in d['tasks']]})
    st = PW.lees(pid)
    return d, werk, st


def _audit_van(d: dict, werk: dict, st: dict, docstand: dict) -> dict | None:
    return audit(werk.get('kind') or '', st.get('info') or {}, [s['key'] for s in werk.get('sets') or []], st.get('metingen') or [], d.get('tasks') or [],
                 st.get('taken') or {}, docstand.get('docs') or [])


@api('pr.kompas')
def pr_kompas(c: Ctx, b: dict) -> dict:
    from . import h_labelplan as LP
    from . import h_projectplanning as PP
    _zet_auth(c)
    pid = int(b['projectId'])
    try:
        PP.sync_klaar()   # antwoorden van klanten op de planning ophalen (kort, geen fout als de server niet bereikbaar is)
    except Exception as e:  # noqa: BLE001
        log.info('Planning ophalen: %s', e)
    d, werk, st = _alles(c, pid)
    try:
        docstand = API['doc.project.stand'](c, {'projectId': pid})
    except Exception:  # noqa: BLE001
        docstand = {}
    auditd = _audit_van(d, werk, st, docstand)
    labels = LP.stand(st, werk.get('kind'), d.get('tasks') or [])
    from .h_uitleg import stand as uitleg_stand
    netwerk = None
    if werk.get('kind') == 'unifi':
        from .h_projecttemplates_unifi import kompas_stap
        try:
            netwerk = kompas_stap(c, d, st)
        except Exception as e:  # noqa: BLE001 - de rest van het kompas gaat door
            log.info('Kompas netwerk %s: %s', pid, e)
    k = bereken(d, werk, st, docstand, auditd, labels, uitleg_stand(d.get('tasks') or [], st, (d.get('project') or {}).get('companyId') in (0, '0')), netwerk)
    k['kind'] = werk.get('kind')
    k['audit'] = {'complete': auditd['complete'], 'total': auditd['total'], 'name': auditd['name']} if auditd else None
    return k


@api('pr.audit')
def pr_audit(c: Ctx, b: dict) -> dict:
    _zet_auth(c)
    pid = int(b['projectId'])
    d, werk, st = _alles(c, pid)
    try:
        docstand = API['doc.project.stand'](c, {'projectId': pid})
    except Exception:  # noqa: BLE001
        docstand = {}
    a = _audit_van(d, werk, st, docstand)
    if not a:
        raise ApiFout('Dit project heeft geen auditdossier (alleen bij NIS2- en NEN 7510-projecten).')
    a['project'] = {'id': pid, 'name': d['project'].get('name'), 'company': d['project'].get('company')}
    return a


def audit_voor(c: Ctx, pid: int) -> tuple[dict, dict] | None:
    """(project, auditdossier) voor de PDF, het voortgangsrapport en IT Glue; None als het project geen auditdossier heeft."""
    d, werk, st = _alles(c, pid)
    a = _audit_van(d, werk, st, {})
    return (d, a) if a else None


# ---------------------------------------------------------------- PDF
def maak_pdf(d: dict, a: dict, door: dict) -> tuple[bytes, str]:
    from fpdf import FPDF

    from .h_projectklant import _justdata, _lang
    from .h_rapport import BLAUW, CYAAN, GRIJS, LEI, MAP, NAVY
    groen, oranje, rood, licht, rand = (27, 138, 85), (200, 120, 0), (190, 40, 40), (244, 247, 250), (214, 222, 232)
    p_ = d['project']
    j = _justdata()
    L, R = 16, 194
    W = R - L
    klant = p_.get('company') or ''

    class Pdf(FPDF):
        def header(self):
            if self.page_no() == 1:
                return
            self.image(str(MAP / 'logo.png'), x=L, y=9, h=8)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.set_xy(90, 10)
            self.cell(R - 90, 4, f"{a['name']}  ·  {klant}", align='R')
            self.set_draw_color(*CYAAN)
            self.set_line_width(0.6)
            self.line(L, 20, L + 30, 20)
            self.set_line_width(0.2)
            self.set_y(26)

        def footer(self):
            self.set_y(-14)
            self.set_font('Lato', '', 7.5)
            self.set_text_color(*GRIJS)
            self.cell(W * 0.75, 4, f"{j.get('handelsnaam') or j.get('naam') or 'Justdata'}  ·  {p_.get('name') or ''}")
            self.cell(W * 0.25, 4, f'Pagina {self.page_no()} van {{nb}}', align='R')

    p = Pdf(format='A4')
    p.set_auto_page_break(True, margin=20)
    p.set_margins(L, 26, 210 - R)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.set_title(f"{a['name']} - {klant}")
    p.add_page()

    def ruimte(n):
        if p.get_y() + n > p.h - 22:
            p.add_page()

    def chip(x, y, tekst, kleur):
        p.set_font('Lato', 'B', 7.5)
        bw = p.get_string_width(tekst) + 5
        p.set_fill_color(*kleur)
        p.rect(x, y, bw, 5, style='F', round_corners=True, corner_radius=1.4)
        p.set_text_color(255, 255, 255)
        p.set_xy(x, y)
        p.cell(bw, 5, tekst, align='C')
        return bw

    STAAT = {'compleet': ('Compleet', groen), 'deels': ('Deels', oranje), 'leeg': ('Ontbreekt', rood)}
    KL = {'ok': groen, 'warn': oranje, 'err': rood, 'unknown': GRIJS}

    p.image(str(MAP / 'logo.png'), x=L, y=12, h=11)
    p.set_font('Lato', '', 8.5)
    p.set_text_color(*GRIJS)
    p.set_xy(100, 14)
    p.cell(R - 100, 4, _lang(datetime.now().strftime('%Y-%m-%d')), align='R')
    p.set_y(34)
    p.set_font('Lato', 'B', 9)
    p.set_text_color(*CYAAN)
    p.cell(W, 5, 'AUDITDOSSIER', new_x='LMARGIN', new_y='NEXT')
    p.set_font('LatoBlack', '', 21)
    p.set_text_color(*NAVY)
    p.multi_cell(W, 9.5, a['name'], new_x='LMARGIN', new_y='NEXT')
    p.set_font('Lato', '', 10.5)
    p.set_text_color(*LEI)
    p.multi_cell(W, 5.5, f"{klant}  ·  {p_.get('name') or ''}", new_x='LMARGIN', new_y='NEXT')
    p.ln(4)
    m = a.get('measurement')
    tegels = [('Onderdelen compleet', f"{a['complete']}/{a['total']}", 'volledig onderbouwd'), ('Dossier gevuld', f"{a['pct']}%", 'gemiddeld per onderdeel'),
              ('Technische meting', f"{m['score']}%" if m else '-', m['at'][:10] if m else 'nog niet gemeten')]
    tw = (W - 8) / 3
    y = p.get_y()
    for i, (l_, n, s) in enumerate(tegels):
        x = L + i * (tw + 4)
        p.set_fill_color(*licht)
        p.set_draw_color(*rand)
        p.rect(x, y, tw, 22, style='DF', round_corners=True, corner_radius=2)
        p.set_xy(x + 4, y + 3)
        p.set_font('Lato', '', 8)
        p.set_text_color(*GRIJS)
        p.cell(tw - 8, 4, l_)
        p.set_xy(x + 4, y + 8)
        p.set_font('LatoBlack', '', 15)
        p.set_text_color(*NAVY)
        p.cell(tw - 8, 7, n)
        p.set_xy(x + 4, y + 16)
        p.set_font('Lato', '', 7.5)
        p.set_text_color(*GRIJS)
        p.cell(tw - 8, 4, s)
    p.set_y(y + 27)
    p.set_font('Lato', '', 9.2)
    p.set_text_color(*LEI)
    p.multi_cell(W, 4.8, 'Dit dossier laat per onderdeel zien wat er is ingericht, wat er is vastgelegd en waar het bewijs staat. Het is opgebouwd uit de '
                 'uitvoering van het project: de ingevulde vragenlijsten, de technische meting in Microsoft 365 en de afgeronde taken. De volledige '
                 'documentatie staat in het documentatiesysteem van Justdata en is op verzoek beschikbaar voor een auditor.', new_x='LMARGIN', new_y='NEXT')
    p.ln(2)
    # overzicht
    for x in a['parts']:
        ruimte(7)
        y = p.get_y()
        lab, kl = STAAT[x['state']]
        chip(L, y + 0.5, lab, kl)
        p.set_xy(L + 24, y)
        p.set_font('Lato', 'B', 9.4)
        p.set_text_color(*LEI)
        p.cell(W - 70, 6, x['title'])
        p.set_font('Lato', '', 8)
        p.set_text_color(*GRIJS)
        p.cell(46, 6, x['norm'], align='R')
        p.set_font('Lato', 'B', 9)
        p.set_text_color(*NAVY)
        p.cell(0, 6, f"{x['pct']}%", align='R', new_x='LMARGIN', new_y='NEXT')
    # per onderdeel
    for x in a['parts']:
        ruimte(30)
        p.ln(4)
        p.set_font('LatoBlack', '', 12.5)
        p.set_text_color(*NAVY)
        p.multi_cell(W, 6.5, x['title'], new_x='LMARGIN', new_y='NEXT')
        p.set_font('Lato', '', 8)
        p.set_text_color(*GRIJS)
        p.cell(W, 4, f"{x['norm']}  ·  {STAAT[x['state']][0]}  ·  {x['pct']}%", new_x='LMARGIN', new_y='NEXT')
        p.set_draw_color(*CYAAN)
        p.set_line_width(0.6)
        p.line(L, p.get_y() + 1, L + 14, p.get_y() + 1)
        p.set_line_width(0.2)
        p.ln(3)

        def regel(status, titel, tekst):
            p.set_font('Lato', '', 8.6)
            h = len(p.multi_cell(W - 10, 4.3, f'{titel}: {tekst}' if tekst else titel, dry_run=True, output='LINES')) * 4.3
            ruimte(h + 1)
            yy = p.get_y()
            p.set_fill_color(*KL.get(status, GRIJS))
            p.ellipse(L + 1.5, yy + 1.3, 2, 2, style='F')
            p.set_x(L + 6)
            p.set_text_color(*LEI)
            p.multi_cell(W - 10, 4.3, f'{titel}: {tekst}' if tekst else titel, new_x='LMARGIN', new_y='NEXT')
            p.ln(0.6)

        for v in x['questions']:
            regel(v['status'], v['title'], v['text'])
        for c_ in x['checks']:
            regel(c_['status'], f"Gemeten: {c_['title']}", c_['text'][:220])
        for t in x['tasks']:
            regel('ok' if t['done'] else 'unknown', f"Taak: {t['title']}", 'afgerond' if t['done'] else 'nog niet afgerond')
        for e in x['evidence'][:6]:
            regel('ok', 'Vastgelegd', f"{str(e.get('text') or '')[:260]} ({e.get('by') or ''}, {e.get('at') or ''})")
        if x['missing']:
            ruimte(10)
            p.ln(1)
            p.set_font('Lato', 'B', 8.8)
            p.set_text_color(*oranje)
            p.cell(W, 5, 'Nog aan te vullen', new_x='LMARGIN', new_y='NEXT')
            for mm in x['missing']:
                regel('warn', mm['text'], '')
    ruimte(26)
    p.ln(6)
    y = p.get_y()
    p.set_fill_color(*licht)
    p.set_draw_color(*rand)
    p.rect(L, y, W, 20, style='DF', round_corners=True, corner_radius=2)
    p.set_xy(L + 6, y + 4)
    p.set_font('Lato', 'B', 10)
    p.set_text_color(*NAVY)
    p.cell(W - 12, 5, 'Vragen over dit dossier?')
    p.set_xy(L + 6, y + 10)
    p.set_font('Lato', '', 9)
    p.set_text_color(*LEI)
    tel = str(j.get('servicedeskTel') or '')
    p.multi_cell(W - 12, 4.8, f"Neem contact op met {door.get('name') or 'uw projectleider'}" + (f" ({door['mail']})" if door.get('mail') else '') + (f' of bel {tel}.' if tel else '.'))
    veilig = re.sub(r'[^\w\- ]+', '', klant).strip().replace(' ', '-')[:50] or 'klant'
    return bytes(p.output()), f"{a['name'].replace(' ', '-')}-{veilig}-{datetime.now():%Y-%m-%d}.pdf"


@api('pr.audit.pdf')
def pr_audit_pdf(c: Ctx, b: dict) -> dict:
    from .h_projectklant import _ik, _openen
    _zet_auth(c)
    pid = int(b['projectId'])
    r = audit_voor(c, pid)
    if not r:
        raise ApiFout('Dit project heeft geen auditdossier.')
    data, naam = maak_pdf(r[0], r[1], _ik(c))
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    pad = map_ / naam
    n = 2
    while pad.exists():
        pad = map_ / naam.replace('.pdf', f'-{n}.pdf')
        n += 1
    pad.write_bytes(data)
    _openen(pad)
    c.L(f'Auditdossier opgeslagen: {pad.name}')
    return {'path': str(pad), 'name': pad.name}
