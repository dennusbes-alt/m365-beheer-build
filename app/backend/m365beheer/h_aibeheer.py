"""AI buiten Copilot: monitoren en beperken in niveaus (v2.146, 'ai.', Microsoft 365 > Compliance > AI buiten Copilot).

Bedoeld voor Business Premium (Entra ID P1, Intune P1, Defender for Business; GEEN Defender for Cloud Apps/Purview DSPM for AI).
Monitoren (`ai.stand`), alleen lezen:
- Entra: enterprise-apps van AI-diensten (catalogus `DIENSTEN` op naam) met toestemmingen (wie, welke rechten; risico bij mail,
  bestanden, agenda, Teams) en aanmeldingen van de laatste 30 dagen (auditLogs/signIns, P1).
- Intune: AI-programma's op de computers (detectedApps op naam, `PROGRAMMAS`).
- Copilot: licenties Microsoft 365 Copilot; Copilot Chat met zakelijke gegevensbescherming zit in Business Premium.
- Huidige bescherming: gebruikerstoestemming voor apps, browserbeleid van de app, Defender-indicatoren, uitzonderingsgroep.
- Bezoek van AI-websites zelf is met Business Premium NIET te zien (daarvoor Defender for Cloud Apps); dat staat in scherm en rapport.
Beperken (`ai.toepassen`, alleen na een klik): niveau `NIVEAUS` + per dienst toestaan/blokkeren + uitzonderingsgroep 'AI - Uitzondering':
- Toestemming voor nieuwe apps (authorizationPolicy permissionGrantPoliciesAssigned) en bestaande AI-apps uitschakelen
  (servicePrincipal accountEnabled=false, omkeerbaar).
- Browser: Intune settings catalog 'Justdata AI - Browserbeleid' (gebruikersbereik, Edge + Chrome URLBlocklist; definities worden
  opgezocht, `_definities`), toegewezen aan alle gebruikers, uitzonderingsgroep uitgesloten.
- Optioneel buiten de browser (ook desktop-apps): Defender for Business aangepaste indicatoren (domein blokkeren) via de Defender-API
  (token 'mde'); werkt alleen als netwerkbeveiliging in blokkeermodus staat; geldt voor alle apparaten (geen uitzonderingen per persoon).
Bewijs: elke wijziging in de historie (gedeeld 'ai-beheer' {tenantId: {...}}), PDF-rapport `ai.pdf` (h_aibeheer_pdf.py).
NIET getest met een echte tenant: settings catalog-definitie-ID's voor Edge/Chrome URLBlocklist, Defender-API via GDAP (rol Security
Administrator) en de rechten van de app-registratie daarvoor (WindowsDefenderATP Ti.ReadWrite), signIns-filter op appId.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from .clients import ApiFout, _sessie, parallel
from .context import API, Ctx, api

log = logging.getLogger('m365beheer')
BETA = 'https://graph.microsoft.com/beta'
MDE = 'https://api.securitycenter.microsoft.com/api'
BELEID = 'Justdata AI - Browserbeleid'
GROEP = 'AI - Uitzondering'
TITEL = 'Justdata AI - '

# soort: chat, notulen, schrijven, beeld, code. 'app' = woorden voor enterprise-apps in Entra; 'pc' = programmanaam in Intune.
DIENSTEN = [
    {'key': 'chatgpt', 'name': 'ChatGPT (OpenAI)', 'kind': 'chat', 'domains': ['chatgpt.com', 'chat.openai.com', 'sora.com'], 'app': ['chatgpt', 'openai'], 'pc': ['chatgpt']},
    {'key': 'claude', 'name': 'Claude (Anthropic)', 'kind': 'chat', 'domains': ['claude.ai'], 'app': ['claude', 'anthropic'], 'pc': ['claude']},
    {'key': 'gemini', 'name': 'Google Gemini en NotebookLM', 'kind': 'chat', 'domains': ['gemini.google.com', 'aistudio.google.com', 'notebooklm.google.com', 'bard.google.com'], 'app': ['gemini'], 'pc': []},
    {'key': 'perplexity', 'name': 'Perplexity', 'kind': 'chat', 'domains': ['perplexity.ai'], 'app': ['perplexity'], 'pc': ['perplexity']},
    {'key': 'deepseek', 'name': 'DeepSeek', 'kind': 'chat', 'domains': ['deepseek.com'], 'app': ['deepseek'], 'pc': ['deepseek']},
    {'key': 'grok', 'name': 'Grok (xAI)', 'kind': 'chat', 'domains': ['grok.com', 'x.ai'], 'app': ['grok'], 'pc': ['grok']},
    {'key': 'mistral', 'name': 'Mistral Le Chat', 'kind': 'chat', 'domains': ['chat.mistral.ai'], 'app': ['mistral'], 'pc': []},
    {'key': 'meta', 'name': 'Meta AI', 'kind': 'chat', 'domains': ['meta.ai'], 'app': [], 'pc': []},
    {'key': 'overig-chat', 'name': 'Overige AI-chats (Poe, Character.ai, Pi, You.com, Qwen, Kimi)', 'kind': 'chat',
     'domains': ['poe.com', 'character.ai', 'pi.ai', 'you.com', 'chat.qwen.ai', 'kimi.com'], 'app': ['poe'], 'pc': []},
    {'key': 'lokaal', 'name': 'Lokale AI-programma\'s (Ollama, LM Studio, GPT4All, Jan)', 'kind': 'chat', 'domains': ['ollama.com', 'lmstudio.ai'], 'app': [], 'pc': ['ollama', 'lm studio', 'gpt4all', 'jan']},
    {'key': 'notulen', 'name': 'AI-notulisten (Otter, Fireflies, Read.ai, tl;dv, Fathom)', 'kind': 'notulen',
     'domains': ['otter.ai', 'fireflies.ai', 'read.ai', 'tldv.io', 'fathom.video'], 'app': ['otter', 'fireflies', 'read.ai', 'read ai', 'tldv', 'tl;dv', 'fathom'], 'pc': ['otter', 'fireflies']},
    {'key': 'schrijven', 'name': 'AI-schrijfhulpen (Jasper, Copy.ai, QuillBot)', 'kind': 'schrijven', 'domains': ['jasper.ai', 'copy.ai', 'quillbot.com'], 'app': ['jasper', 'quillbot'], 'pc': ['quillbot']},
    {'key': 'grammarly', 'name': 'Grammarly', 'kind': 'schrijven', 'domains': ['grammarly.com'], 'app': ['grammarly'], 'pc': ['grammarly']},
    {'key': 'beeld', 'name': 'AI-beeld, -video en -stem (Midjourney, Leonardo, Runway, Ideogram, Suno, ElevenLabs, HeyGen)', 'kind': 'beeld',
     'domains': ['midjourney.com', 'leonardo.ai', 'runwayml.com', 'ideogram.ai', 'suno.com', 'elevenlabs.io', 'heygen.com'], 'app': ['midjourney', 'heygen', 'elevenlabs'], 'pc': []},
    {'key': 'code', 'name': 'AI-programmeren (Cursor, Replit, Lovable, Bolt, v0)', 'kind': 'code', 'domains': ['cursor.com', 'replit.com', 'lovable.dev', 'bolt.new', 'v0.dev'], 'app': ['cursor', 'replit'], 'pc': ['cursor']},
]
SOORTEN = {'chat': 'AI-chat', 'notulen': 'AI-notulist (leest mee in vergaderingen)', 'schrijven': 'Schrijfhulp', 'beeld': 'Beeld/video/stem', 'code': 'Programmeren'}
# Niveaus: welke soorten standaard geblokkeerd worden, of nieuwe apps toestemming krijgen, en of AI-apps in Entra uit gaan.
NIVEAUS = {
    'monitor': {'label': 'Alleen inzicht', 'block': [], 'consent': None, 'apps': False,
                'text': 'Niets blokkeren; de app laat zien welke AI er gebruikt wordt. Goed als eerste stap.'},
    'veilig': {'label': 'Veilig gebruik', 'block': ['notulen'], 'consent': 'low', 'apps': True,
               'text': 'Geen nieuwe apps meer met toegang tot bedrijfsgegevens zonder goedkeuring van Justdata, AI-apps met toegang uitgeschakeld en AI-notulisten geblokkeerd. AI-websites blijven bruikbaar; advies: Copilot Chat.'},
    'goedgekeurd': {'label': 'Alleen goedgekeurde AI', 'block': ['chat', 'notulen', 'schrijven', 'beeld', 'code'], 'consent': 'none', 'apps': True,
                    'text': 'Alle AI-diensten geblokkeerd behalve Copilot en wat de klant goedkeurt (per dienst toe te staan). Uitzonderingen per medewerker via de groep.'},
    'strikt': {'label': 'Alleen Copilot', 'block': ['chat', 'notulen', 'schrijven', 'beeld', 'code'], 'consent': 'none', 'apps': True, 'noAllow': True,
               'text': 'Alleen Microsoft Copilot. Geen uitzonderingen per dienst; alleen de uitzonderingsgroep.'},
}
RISICO = re.compile(r'^(Mail|Files|Sites|Calendars|Chat|ChannelMessage|OnlineMeetings|Notes|Contacts|User\.ReadWrite|Directory)', re.I)
MICROSOFT_TENANT = 'f8cdef31-a31e-4b4a-93e4-5f571e91255a'


def _nu() -> str:
    return datetime.now().strftime('%d-%m-%Y %H:%M')


def _tid(c: Ctx) -> str:
    return str(getattr(c.t, 'id', '') or 'onbekend')


def _past(naam: str, woorden: list[str]) -> bool:
    def norm(t):
        return ' ' + ' '.join(re.findall(r'[a-z0-9]+', str(t or '').lower())) + ' '
    n = norm(naam)
    return any(norm(w).strip() and norm(w) in n for w in woorden)


def dienst_van(naam: str, veld: str) -> dict | None:
    if re.search(r'microsoft|copilot', str(naam or ''), re.I):
        return None
    return next((d for d in DIENSTEN if _past(naam, d[veld])), None)


def geblokkeerd(niveau: str, toegestaan: list[str], geblokt: list[str]) -> list[str]:
    """Pure functie: welke diensten (keys) worden geblokkeerd bij dit niveau en deze keuzes per dienst."""
    n = NIVEAUS.get(niveau) or NIVEAUS['monitor']
    uit = {d['key'] for d in DIENSTEN if d['kind'] in n['block']} | set(geblokt or [])
    if not n.get('noAllow'):
        uit -= set(toegestaan or [])
    return [d['key'] for d in DIENSTEN if d['key'] in uit]


def domeinen(keys: list[str]) -> list[str]:
    return sorted({dm for d in DIENSTEN if d['key'] in keys for dm in d['domains']})


# ================================================================ IO (los, zodat de testmodus ze kan vervangen)
def _gedeeld() -> dict:
    from .h_backup import GEDEELD
    try:
        return json.loads(GEDEELD.lees_raw('ai-beheer') or '{}')
    except Exception:  # noqa: BLE001
        return {}


def _gedeeld_wijzig(tid: str, fn) -> None:
    """fn(huidige keuze van deze klant) -> nieuwe keuze (None = niets opslaan). Vers gelezen; schreef een collega net ook iets, dan opnieuw."""
    from .h_backup import GEDEELD, Botsing
    for poging in range(6):
        w, tag = GEDEELD.lees_vers_tag('ai-beheer')
        alles = json.loads(w or '{}')
        nieuw = fn(alles.get(tid) or {})
        if nieuw is None:
            return
        alles[tid] = nieuw
        try:
            return GEDEELD.schrijf_als('ai-beheer', json.dumps(alles), tag)
        except Botsing:
            time.sleep(0.4 * (poging + 1))
    raise ApiFout('Een collega wijzigde dit tegelijk; probeer het opnieuw.')


def _gedeeld_zet(tid: str, waarde: dict) -> None:
    _gedeeld_wijzig(tid, lambda oud: waarde)


def _apps(c: Ctx) -> list[dict]:
    """Enterprise-apps van AI-diensten met toestemmingen."""
    uit = []
    for sp in c.g.all('/servicePrincipals?$select=id,appId,displayName,accountEnabled,appOwnerOrganizationId,publisherName,verifiedPublisher,createdDateTime&$top=999'):
        if sp.get('appOwnerOrganizationId') == MICROSOFT_TENANT:
            continue
        d = dienst_van(sp.get('displayName'), 'app')
        if not d:
            continue
        uit.append({'id': sp['id'], 'appId': sp.get('appId'), 'name': sp.get('displayName') or '', 'service': d['key'], 'enabled': sp.get('accountEnabled', True),
                    'publisher': (sp.get('verifiedPublisher') or {}).get('displayName') or sp.get('publisherName') or '', 'verified': bool((sp.get('verifiedPublisher') or {}).get('displayName')),
                    'created': sp.get('createdDateTime') or ''})
    if uit:
        def grants(a):
            gs = c.g.all(f"/servicePrincipals/{a['id']}/oauth2PermissionGrants")
            scopes = sorted({s for g in gs for s in str(g.get('scope') or '').split() if s})
            return {'scopes': scopes, 'risky': [s for s in scopes if RISICO.match(s)], 'everyone': any(g.get('consentType') == 'AllPrincipals' for g in gs),
                    'users': len({g.get('principalId') for g in gs if g.get('principalId')})}
        r = parallel({a['id']: (lambda a=a: grants(a)) for a in uit})
        for a in uit:
            a.update(r[a['id']] if not isinstance(r[a['id']], Exception) else {'scopes': [], 'risky': [], 'everyone': False, 'users': 0})
    return uit


def _aanmeldingen(c: Ctx, apps: list[dict]) -> dict:
    """appId -> {count, users, last} van de laatste 30 dagen."""
    van = (datetime.now(timezone.utc) - timedelta(days=30)).strftime('%Y-%m-%dT%H:%M:%SZ')

    def een(a):
        rij = c.g.all(f"/auditLogs/signIns?$filter=appId eq '{a['appId']}' and createdDateTime ge {van}&$top=200&$select=userPrincipalName,createdDateTime")[:500]
        return {'count': len(rij), 'users': sorted({x.get('userPrincipalName') or '' for x in rij} - {''}), 'last': max((x.get('createdDateTime') or '' for x in rij), default='')}
    r = parallel({a['appId']: (lambda a=a: een(a)) for a in apps if a.get('appId')})
    return {k: v for k, v in r.items() if not isinstance(v, Exception)}


def _programmas(c: Ctx) -> list[dict]:
    uit = []
    for x in c.g.all('/deviceManagement/detectedApps?$top=999&$select=id,displayName,version,deviceCount,publisher'):
        d = dienst_van(x.get('displayName'), 'pc')
        if d:
            uit.append({'id': x['id'], 'name': x.get('displayName') or '', 'version': x.get('version') or '', 'devices': x.get('deviceCount') or 0, 'service': d['key']})
    for x in uit[:30]:
        try:
            x['deviceNames'] = sorted({m.get('deviceName') or '' for m in c.g.all(f"/deviceManagement/detectedApps/{x['id']}/managedDevices?$select=deviceName")} - {''})
        except Exception:  # noqa: BLE001
            x['deviceNames'] = []
    return uit


def _licenties(c: Ctx) -> dict:
    skus = c.g.all('/subscribedSkus?$select=skuPartNumber,consumedUnits,prepaidUnits')
    bp = any(re.search(r'^(SPB|SPE_E3|SPE_E5|O365_BUSINESS_PREMIUM|Microsoft_365_Business_Premium)', s.get('skuPartNumber') or '', re.I) for s in skus)
    cop = sum(int(s.get('consumedUnits') or 0) for s in skus if 'copilot' in str(s.get('skuPartNumber') or '').lower())
    return {'businessPremium': bp, 'copilot': cop, 'skus': [s.get('skuPartNumber') for s in skus]}


def _toestemming(c: Ctx) -> str:
    """'all' (iedereen mag elke app toestaan), 'low' (alleen geverifieerde uitgevers, weinig rechten) of 'none'."""
    p = c.g.get('/policies/authorizationPolicy')
    p = (p.get('value') or [p])[0] if isinstance(p, dict) else {}
    lijst = ((p.get('defaultUserRolePermissions') or {}).get('permissionGrantPoliciesAssigned')) or []
    if not lijst:
        return 'none'
    return 'low' if all('low' in x for x in lijst) else 'all'


def _toestemming_zet(c: Ctx, stand: str) -> None:
    waarde = [] if stand == 'none' else ['ManagePermissionGrantsForSelf.microsoft-user-default-low']
    from .h_compliance import authz_zet
    authz_zet(c, {'defaultUserRolePermissions': {'permissionGrantPoliciesAssigned': waarde}})


def _app_aan(c: Ctx, spid: str, aan: bool) -> None:
    c.g.patch(f'/servicePrincipals/{spid}', {'accountEnabled': aan})


def _groep(c: Ctx, maken: bool) -> dict | None:
    l = c.g.all(f"/groups?$filter=displayName eq '{GROEP}'&$select=id,displayName")
    nieuw = False
    if l:
        g = l[0]
    elif maken:
        g = c.g.post('/groups', {'displayName': GROEP, 'mailNickname': 'AIUitzondering', 'mailEnabled': False, 'securityEnabled': True, 'groupTypes': [],
                                 'description': 'Justdata: medewerkers die AI-diensten mogen gebruiken die voor de rest geblokkeerd zijn (alleen in de browser).'})
        nieuw = True
    else:
        return None
    leden = []
    if not nieuw:   # een net aangemaakte groep is leeg en bestaat de eerste seconden nog niet overal bij Microsoft (gaf 'does not exist')
        try:
            leden = [{'id': x['id'], 'name': x.get('displayName') or '', 'upn': x.get('userPrincipalName') or ''}
                     for x in c.g.all(f"/groups/{g['id']}/members?$select=id,displayName,userPrincipalName")]
        except ApiFout as e:
            log.info('AI-uitzonderingsgroep: leden lezen lukte niet: %s', e)
    return {'id': g['id'], 'name': g.get('displayName') or GROEP, 'members': leden, 'new': nieuw}


def _lid(c: Ctx, gid: str, oid: str, erbij: bool) -> None:
    if not erbij:
        try:
            c.g.delete(f'/groups/{gid}/members/{oid}/$ref')
        except ApiFout as e:
            if e.status != 404:   # stond er al niet meer in
                raise
        return
    try:
        c.g.post(f'/groups/{gid}/members/$ref', {'@odata.id': f'https://graph.microsoft.com/v1.0/directoryObjects/{oid}'})
    except ApiFout as e:
        if 'already exist' not in str(e).lower():
            raise


def _beleid(c: Ctx) -> dict | None:
    for x in c.g.all(BETA + "/deviceManagement/configurationPolicies?$select=id,name,lastModifiedDateTime&$expand=assignments&$top=500"):
        if x.get('name') == BELEID:
            return {'id': x['id'], 'modified': x.get('lastModifiedDateTime') or '', 'assignments': len(x.get('assignments') or [])}
    return None


# URLBlocklist in de settings catalog. De precieze ID's verschillen per (ADMX-)versie; daarom eerst bekende ID's, dan zoeken op naam.
URL_KANDIDATEN = {
    'edge': ['user_vendor_msft_policy_config_microsoft_edge~policy~microsoft_edge_urlblocklist',
             'user_vendor_msft_policy_config_microsoft_edgev80diff~policy~microsoft_edge_urlblocklist',
             'user_vendor_msft_policy_config_microsoft_edgev77.3~policy~microsoft_edge_urlblocklist',
             'device_vendor_msft_policy_config_microsoft_edge~policy~microsoft_edge_urlblocklist'],
    'chrome': ['user_vendor_msft_policy_config_chromeintunev1~policy~googlechrome_urlblocklist',
               'device_vendor_msft_policy_config_chromeintunev1~policy~googlechrome_urlblocklist'],
}
URL_ZOEK = ['Block access to a list of URLs', 'URLBlocklist', 'URL blocklist']


def kies_definitie(defs: list[dict], browser: str) -> dict | None:
    """Pure functie: de URLBlocklist-definitie voor deze browser uit zoekresultaten (geen InPrivate/allowlist), gebruikersbereik eerst."""
    def past(d):
        i = str(d.get('id') or '').lower()
        if not i.startswith(('user_', 'device_')) or not i.endswith('urlblocklist') or any(w in i for w in ('inprivate', 'incognito', 'allowlist')):
            return False
        return ('edge' in i) if browser == 'edge' else ('chrome' in i)
    kand = sorted((d for d in defs if past(d)), key=lambda d: (0 if str(d['id']).lower().startswith('user_') else 1, len(str(d['id']))))
    return kand[0] if kand else None


def drietal(d: dict | None, bekend: list[str] | None = None) -> tuple | None:
    """Pure functie: (ouder, lijst-kind, optie 'aan') uit een definitie, of None als het geen bruikbare URLBlocklist is.
    Bij ADMX-instellingen staat het lijstveld niet in childIds maar in options[].dependedOnBy (bij een klant gezien); anders uit de
    bekende ID's (zoekresultaten) of volgens het vaste patroon <ouder>_<naam>desc."""
    if not d or not d.get('id'):
        return None
    i = str(d['id'])
    kids = list(d.get('childIds') or [])
    kids += [str(x.get('dependedOnBy') or '') for o in d.get('options') or [] for x in (o.get('dependedOnBy') or []) if isinstance(x, dict)]
    kids += [k for k in bekend or [] if k.lower().startswith(i.lower() + '_')]
    kids = [k for k in kids if k]
    kind = next((k for k in kids if k.lower().endswith('desc')), kids[0] if kids else '')
    if not kind and i.lower().endswith('urlblocklist'):
        kind = f"{i}_{i.rsplit('_', 1)[-1]}desc"
    if not kind:
        return None
    aan = next((o.get('itemId') for o in d.get('options') or [] if str(o.get('itemId') or '').endswith('_1')), d['id'] + '_1')
    return (d['id'], kind, aan)


def _definities(c: Ctx) -> dict:
    """{'edge': (ouder, kind, aan), 'chrome': (...)} voor URLBlocklist, opgezocht (eerst bekende ID's, dan zoeken op naam)."""
    uit, mis = {}, []

    def haal(i):
        try:
            return c.g.get(BETA + '/deviceManagement/configurationSettings/' + quote(i, safe=''))
        except ApiFout as e:
            mis.append(f'{i}: {str(e)[:80]}')
            return None
    for browser, kandidaten in URL_KANDIDATEN.items():
        for i in kandidaten:
            t = drietal(haal(i))
            if t:
                uit[browser] = t
                break
    if len(uit) < len(URL_KANDIDATEN):
        gevonden = []
        for q in URL_ZOEK:
            try:
                gevonden += (c.g.get(BETA + f'/deviceManagement/configurationSettings?$search="{q}"&$top=100') or {}).get('value') or []
            except ApiFout as e:
                mis.append(f'zoeken {q}: {str(e)[:80]}')
        log.info('URLBlocklist-zoekresultaten: %s', sorted({str(d.get('id')) for d in gevonden if 'url' in str(d.get('id') or '').lower()})[:30])
        ids = [str(d.get('id') or '') for d in gevonden]
        for browser in URL_KANDIDATEN:
            if browser in uit:
                continue
            d = kies_definitie(gevonden, browser)
            if d and not d.get('childIds') and not d.get('options'):
                d = haal(d['id']) or d
            t = drietal(d, ids)
            if t:
                uit[browser] = t
    log.info('AI-browserbeleid: definities %s%s', uit, f' (niet gevonden: {mis[:8]})' if len(uit) < len(URL_KANDIDATEN) else '')
    return uit


def beleid_inhoud(defs: dict, doms: list[str]) -> list[dict]:
    """Settings catalog-instellingen: per browser URLBlocklist aan met de domeinen als lijst."""
    uit = []
    for browser, (ouder, kind, aan) in defs.items():
        uit.append({'@odata.type': '#microsoft.graph.deviceManagementConfigurationSetting', 'settingInstance': {
            '@odata.type': '#microsoft.graph.deviceManagementConfigurationChoiceSettingInstance', 'settingDefinitionId': ouder,
            'choiceSettingValue': {'value': aan, 'children': [{
                '@odata.type': '#microsoft.graph.deviceManagementConfigurationSimpleSettingCollectionInstance', 'settingDefinitionId': kind,
                'simpleSettingCollectionValue': [{'@odata.type': '#microsoft.graph.deviceManagementConfigurationStringSettingValue', 'value': dm} for dm in doms]}]}}})
    return uit


def _beleid_zet(c: Ctx, doms: list[str], groep_id: str | None) -> str:
    bestaand = _beleid(c)
    if not doms:
        if bestaand:
            c.g.delete(BETA + f"/deviceManagement/configurationPolicies/{bestaand['id']}")
        return ''
    defs = _definities(c)
    if not defs:
        raise ApiFout('De Intune-instellingen voor het browserbeleid (URLBlocklist voor Edge/Chrome) zijn niet gevonden bij deze klant.')
    body = {'name': BELEID, 'description': 'AI-diensten geblokkeerd in Edge en Chrome, beheerd door Justdata beheer. Niet handmatig wijzigen.',
            'platforms': 'windows10', 'technologies': 'mdm', 'settings': beleid_inhoud(defs, doms)}
    # Instellingen van een settings catalog-beleid kunnen alleen met PUT; daarom een nieuw beleid en pas daarna het oude weg
    # (mislukt het nieuwe, dan blijft het oude staan).
    pid = c.g.post(BETA + '/deviceManagement/configurationPolicies', body)['id']
    toew = [{'target': {'@odata.type': '#microsoft.graph.allLicensedUsersAssignmentTarget'}}]
    if groep_id:
        toew.append({'target': {'@odata.type': '#microsoft.graph.exclusionGroupAssignmentTarget', 'groupId': groep_id}})
    for poging in range(4):   # een net aangemaakte uitzonderingsgroep is soms nog niet bekend bij Intune
        try:
            c.g.post(BETA + f'/deviceManagement/configurationPolicies/{pid}/assign', {'assignments': toew})
            break
        except ApiFout:
            if poging == 3 or not groep_id:
                raise
            time.sleep(8)
    if bestaand:
        c.g.delete(BETA + f"/deviceManagement/configurationPolicies/{bestaand['id']}")
    return pid


# ---- Defender for Business (aangepaste indicatoren)
_MDE_GEKOPPELD: set = set()


def _mde_app_ok(c: Ctx) -> bool:
    """Staat het Defender-recht op de app-registratie in de Justdata-tenant? (Anders kan geen klantkoppeling het krijgen.)"""
    try:
        from .h_appinrichting import ontbrekende_scopes
        return 'Defender: Ti.ReadWrite' not in ontbrekende_scopes(c)
    except Exception:  # noqa: BLE001
        return True


def _mde_token(c: Ctx) -> str:
    """Token voor de Defender-API. Ontbreekt de toestemming (oudere koppeling zonder Defender-recht), dan één keer per klant per
    sessie opnieuw koppelen via Partner Center (koppeling.toestemming_geven vraagt het Defender-recht nu mee) en opnieuw proberen."""
    from .auth import KoppelingNodig, LoginFout
    try:
        return c.t._auth.token(c.t.id, 'mde', interactief=False)
    except (KoppelingNodig, LoginFout) as e:
        if c.t.id == c.staat.auth.home_tenant:   # eigen tenant: nooit via Partner Center (zie koppeling.toestemming_geven)
            raise ApiFout("In de eigen Justdata-tenant heeft de app nog geen toestemming voor de Defender-API. Gebruik 'Toestemming bijwerken' "
                          '(Global Administrator).') from e
        if c.t.id in _MDE_GEKOPPELD:
            raise ApiFout('Geen toestemming voor de Defender-API bij deze klant (heeft de klant Defender for Business en de GDAP-rol '
                          f'Security Administrator?): {str(e)[:200]}') from e
        _MDE_GEKOPPELD.add(c.t.id)
        log.info('Defender-API zonder toestemming bij %s; koppeling vernieuwen met het Defender-recht', c.t.id)
        from . import koppeling
        koppeling.koppelen(c.t._auth, c.t.id, max_sec=150)
        for _ in range(6):
            try:
                c.t._auth.vergeet(c.t.id)
                return c.t._auth.token(c.t.id, 'mde', interactief=False)
            except (KoppelingNodig, LoginFout):
                import time
                time.sleep(10)
        raise ApiFout('De koppeling is vernieuwd, maar de Defender-API geeft nog geen toegang. Heeft de klant Defender for Business? '
                      'Probeer het over een paar minuten opnieuw.') from e


def _mde(c: Ctx, methode: str, pad: str, body=None):
    tok = _mde_token(c)
    r = _sessie().request(methode, MDE + pad, json=body, headers={'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json'}, timeout=60)
    if r.status_code >= 400:
        raise ApiFout(f'Defender-API {r.status_code}: {r.text[:300]}')
    return r.json() if r.content else {}


def _indicatoren(c: Ctx) -> list[dict]:
    r = _mde(c, 'GET', "/indicators?$filter=indicatorType eq 'DomainName'&$top=1000")
    return [{'id': x.get('id'), 'value': x.get('indicatorValue'), 'action': x.get('action')} for x in r.get('value') or [] if str(x.get('title') or '').startswith(TITEL)]


def _indicator_zet(c: Ctx, domein: str, dienst: str) -> None:
    _mde(c, 'POST', '/indicators', {'indicatorValue': domein, 'indicatorType': 'DomainName', 'action': 'Block', 'title': TITEL + dienst, 'severity': 'Informational',
                                    'description': 'AI-dienst geblokkeerd door Justdata beheer (AI buiten Copilot).', 'generateAlert': False})


def _indicator_weg(c: Ctx, iid) -> None:
    _mde(c, 'DELETE', f'/indicators/{iid}')


# ================================================================ monitoren
def _door(c: Ctx) -> str:
    try:
        from .h_projectklant import _ik
        return str((_ik(c) or {}).get('name') or '')
    except Exception:  # noqa: BLE001
        try:
            return str((c.t._auth.account or {}).get('username') or '')
        except Exception:  # noqa: BLE001
            return ''


def _veilig(fn, standaard):
    try:
        return fn(), ''
    except Exception as e:  # noqa: BLE001
        return standaard, str(e)[:300]


@api('ai.stand')
def ai_stand(c: Ctx, b: dict) -> dict:
    r = parallel({'apps': lambda: _veilig(lambda: _apps(c), []), 'pcs': lambda: _veilig(lambda: _programmas(c), []), 'lic': lambda: _veilig(lambda: _licenties(c), {}),
                  'consent': lambda: _veilig(lambda: _toestemming(c), ''), 'groep': lambda: _veilig(lambda: _groep(c, False), None),
                  'beleid': lambda: _veilig(lambda: _beleid(c), None), 'ind': lambda: _veilig(lambda: _indicatoren(c), [])})
    (apps, e_apps), (pcs, e_pcs), (lic, e_lic) = r['apps'], r['pcs'], r['lic']
    (consent, e_con), (groep, _), (beleid, e_bel), (ind, e_ind) = r['consent'], r['groep'], r['beleid'], r['ind']
    aanm, e_aan = _veilig(lambda: _aanmeldingen(c, apps), {})
    for a in apps:
        a['signins'] = aanm.get(a.get('appId')) or {'count': 0, 'users': [], 'last': ''}
    keuze = _gedeeld().get(_tid(c)) or {}
    niveau = keuze.get('level') or 'monitor'
    blok = geblokkeerd(niveau, keuze.get('allowed') or [], keuze.get('blocked') or []) if keuze else []
    diensten = []
    for d in DIENSTEN:
        da = [a for a in apps if a['service'] == d['key']]
        dp = [p for p in pcs if p['service'] == d['key']]
        gebruikers = sorted({u for a in da for u in a['signins']['users']})
        diensten.append({**{k: d[k] for k in ('key', 'name', 'kind', 'domains')}, 'kindLabel': SOORTEN[d['kind']], 'apps': len(da), 'risky': sum(1 for a in da if a.get('risky') and a.get('enabled')),
                         'users': gebruikers, 'devices': sum(p['devices'] for p in dp), 'seen': bool(da or dp), 'blocked': d['key'] in blok,
                         'allowed': d['key'] in (keuze.get('allowed') or []), 'forced': d['key'] in (keuze.get('blocked') or [])})
    bevind = bevindingen(apps, pcs, consent, beleid, groep, keuze, lic)
    return {'services': diensten, 'apps': apps, 'programs': pcs, 'license': lic, 'consent': consent, 'policy': beleid, 'group': groep,
            'indicators': len(ind), 'indicatorError': e_ind, 'mdeApp': _mde_app_ok(c), 'choice': keuze, 'level': niveau, 'levels': [{'key': k, **v} for k, v in NIVEAUS.items()],
            'findings': bevind, 'errors': {k: v for k, v in (('apps', e_apps), ('programs', e_pcs), ('license', e_lic), ('consent', e_con), ('policy', e_bel), ('signins', e_aan)) if v},
            'at': _nu(), 'kinds': SOORTEN}


def bevindingen(apps, pcs, consent, beleid, groep, keuze, lic) -> list[dict]:
    """Pure functie: wat er opvalt, in gewone taal, ernstigste eerst."""
    b = []
    risk = [a for a in apps if a.get('risky') and a.get('enabled')]
    if risk:
        b.append({'level': 'err', 'title': f'{len(risk)} AI-app(s) hebben toegang tot bedrijfsgegevens',
                  'text': 'Deze apps mogen mail, bestanden, agenda of Teams lezen: ' + ', '.join(f"{a['name']} ({', '.join(a['risky'][:3])})" for a in risk[:6])})
    if consent == 'all':
        b.append({'level': 'err', 'title': 'Medewerkers mogen zelf elke app toegang geven', 'text': 'Elke medewerker kan een AI-app toegang geven tot zijn mail en bestanden, zonder controle.'})
    elif consent == 'low':
        b.append({'level': 'warn', 'title': 'Medewerkers mogen apps van geverifieerde uitgevers beperkte toegang geven', 'text': 'Alleen apps met weinig rechten; voor meer is goedkeuring nodig.'})
    pcs_n = sum(p['devices'] for p in pcs)
    if pcs_n:
        b.append({'level': 'warn', 'title': f'AI-programma\'s op {pcs_n} computer(s)', 'text': ', '.join(sorted({p['name'] for p in pcs}))[:300]})
    gebruikt = sorted({a['name'] for a in apps if (a.get('signins') or {}).get('count')})
    if gebruikt:
        b.append({'level': 'info', 'title': 'Aangemeld met het Microsoft-account bij AI-diensten (30 dagen)', 'text': ', '.join(gebruikt)[:300]})
    if not keuze:
        b.append({'level': 'info', 'title': 'Nog geen AI-beleid gekozen', 'text': 'Er is nog niets ingesteld. Kies een niveau en pas het toe.'})
    elif keuze.get('level') not in ('monitor', None) and not beleid and geblokkeerd(keuze['level'], keuze.get('allowed') or [], keuze.get('blocked') or []):
        b.append({'level': 'err', 'title': 'Het browserbeleid ontbreekt in Intune', 'text': 'Het gekozen niveau blokkeert AI-sites, maar het beleid staat niet (meer) in Intune. Pas het niveau opnieuw toe.'})
    if lic and lic.get('businessPremium') is False:
        b.append({'level': 'warn', 'title': 'Geen Business Premium gevonden', 'text': 'Zonder Intune en Entra ID P1 werken het browserbeleid en de aanmeldgegevens niet.'})
    b.append({'level': 'info', 'title': 'Bezoek aan AI-websites is niet zichtbaar', 'text': 'Met Business Premium ziet Microsoft niet welke websites medewerkers bezoeken. Daarvoor is Defender for Cloud Apps nodig (E5 of los). Wel zichtbaar: apps met toegang, aanmeldingen met het Microsoft-account en geïnstalleerde programma\'s.'})
    volg = {'err': 0, 'warn': 1, 'info': 2}
    return sorted(b, key=lambda x: volg[x['level']])


# ================================================================ beperken
@api('ai.toepassen')
def ai_toepassen(c: Ctx, b: dict) -> dict:
    """{level, allowed: [key], blocked: [key], defender: bool, apps: [spId] (uit te schakelen), note}"""
    niveau = b.get('level')
    if niveau not in NIVEAUS:
        raise ApiFout('Kies een niveau.')
    n = NIVEAUS[niveau]
    tid = _tid(c)
    oud = _gedeeld().get(tid) or {}
    toegestaan = [] if n.get('noAllow') else [k for k in b.get('allowed') or [] if any(d['key'] == k for d in DIENSTEN)]
    geblokt = [k for k in b.get('blocked') or [] if any(d['key'] == k for d in DIENSTEN)]
    blok = geblokkeerd(niveau, toegestaan, geblokt)
    doms = domeinen(blok)
    stappen, fouten = [], []

    def stap(t, fn):
        try:
            r = fn()
            stappen.append(t + (f' ({r})' if isinstance(r, str) and r else ''))
        except Exception as e:  # noqa: BLE001
            fouten.append(f'{t}: {e}')

    if n['consent']:
        stap({'none': 'Medewerkers kunnen apps geen toegang meer geven (alleen beheerders)', 'low': 'Medewerkers kunnen alleen apps van geverifieerde uitgevers met weinig rechten toestaan'}[n['consent']],
             lambda: _toestemming_zet(c, n['consent']))
    uit = [str(x) for x in b.get('apps') or []] if n['apps'] else []
    namen = {str(k): str(v) for k, v in (b.get('appNames') or {}).items()}
    for spid in uit:
        stap(f"AI-app uitgeschakeld in Entra: {namen.get(spid) or spid}", lambda spid=spid: _app_aan(c, spid, False))
    for spid in [str(x) for x in b.get('enable') or []]:
        stap(f"AI-app weer ingeschakeld in Entra: {namen.get(spid) or spid}", lambda spid=spid: _app_aan(c, spid, True))
    groep = None
    if doms:
        try:
            groep = _groep(c, True)
        except Exception as e:  # noqa: BLE001
            fouten.append(f'Uitzonderingsgroep: {e}')
    stap(f'Browserbeleid (Edge en Chrome): {len(doms)} AI-domein(en) geblokkeerd' if doms else 'Browserbeleid weggehaald (niets geblokkeerd)',
         lambda: _beleid_zet(c, doms, (groep or {}).get('id')) and '')
    if b.get('defender') or oud.get('defender'):
        def defender():
            bestaand = _indicatoren(c)
            weg = [x for x in bestaand if x['value'] not in doms or not b.get('defender')]
            for x in weg:
                _indicator_weg(c, x['id'])
            al = {x['value'] for x in bestaand} - {x['value'] for x in weg}
            nieuw = [dm for dm in doms if dm not in al] if b.get('defender') else []
            for dm in nieuw:
                _indicator_zet(c, dm, next(d['name'] for d in DIENSTEN if dm in d['domains']))
            return f'{len(nieuw)} erbij, {len(weg)} weg'
        stap('Defender (ook buiten de browser en in programma\'s)', defender)
    hist = list(oud.get('history') or [])
    wie = _door(c)
    hist.append({'at': _nu(), 'by': str(wie or ''), 'level': niveau, 'blocked': blok, 'allowed': toegestaan, 'steps': stappen, 'errors': fouten, 'note': str(b.get('note') or '')[:500],
                 'disabledApps': uit})
    keuze = {'level': niveau, 'allowed': toegestaan, 'blocked': geblokt, 'defender': bool(b.get('defender')), 'at': _nu(), 'by': str(wie or ''),
             'disabledApps': sorted(set((oud.get('disabledApps') or []) + uit) - set(str(x) for x in b.get('enable') or [])), 'history': hist[-50:]}
    try:
        _gedeeld_zet(tid, keuze)
    except Exception as e:  # noqa: BLE001
        fouten.append(f'Keuze bewaren: {e}')
    c.L(f"AI buiten Copilot: niveau '{n['label']}' toegepast; {len(blok)} dienst(en) geblokkeerd. " + '; '.join(stappen) + (f" Fouten: {'; '.join(fouten)}" if fouten else ''))
    return {'steps': stappen, 'errors': fouten, 'blocked': blok}


@api('ai.uitzondering')
def ai_uitzondering(c: Ctx, b: dict) -> dict:
    """{add: [userId], remove: [userId]}: medewerkers in/uit de uitzonderingsgroep."""
    g = _groep(c, True)
    for oid in b.get('add') or []:
        for wacht in ([1, 2, 4, 8, 15] if g.get('new') else []) + [0]:   # een net gemaakte groep kent Entra de eerste seconden nog niet overal
            try:
                _lid(c, g['id'], str(oid), True)
                break
            except ApiFout as e:
                if not wacht or not (getattr(e, 'status', 0) == 404 or 'does not exist' in str(e).lower()):
                    raise
                time.sleep(wacht)
    for oid in b.get('remove') or []:
        _lid(c, g['id'], str(oid), False)
    def erbij(oud: dict) -> dict | None:
        if not oud:
            return None
        regel = {'at': _nu(), 'by': _door(c), 'level': oud.get('level'), 'steps': [f"Uitzonderingsgroep: {len(b.get('add') or [])} erbij, {len(b.get('remove') or [])} eraf"], 'errors': []}
        return {**oud, 'history': (list(oud.get('history') or []) + [regel])[-50:]}
    try:
        _gedeeld_wijzig(_tid(c), erbij)
    except Exception as e:  # noqa: BLE001 - de groep zelf is al bijgewerkt
        log.info('AI-beheer: geschiedenis niet opgeslagen: %s', str(e)[:200])
    c.L(f"AI-uitzonderingsgroep: {len(b.get('add') or [])} erbij, {len(b.get('remove') or [])} eraf.")
    return {'group': _groep(c, False)}


@api('ai.pdf')
def ai_pdf(c: Ctx, b: dict) -> dict:
    from pathlib import Path
    from .h_aibeheer_pdf import maak_pdf
    from .h_rapport import _openen
    st = ai_stand(c, {})
    klant = str(b.get('company') or getattr(c.t, 'naam', '') or 'klant')
    map_ = Path.home() / 'Downloads'
    if not map_.is_dir():
        map_ = Path.home()
    veilig = re.sub(r'[^\w\- ]+', '', klant).strip().replace(' ', '-') or 'klant'
    pad = map_ / f'AI-gebruik-en-beleid-{veilig}-{datetime.now():%Y-%m-%d}.pdf'
    n = 2
    while pad.exists():
        pad = map_ / f'AI-gebruik-en-beleid-{veilig}-{datetime.now():%Y-%m-%d}-{n}.pdf'
        n += 1
    pad.write_bytes(maak_pdf(klant, st, bool(b.get('names', True))))
    c.L(f'Rapport AI-gebruik en beleid opgeslagen: {pad}')
    _openen(pad)
    return {'path': str(pad)}
