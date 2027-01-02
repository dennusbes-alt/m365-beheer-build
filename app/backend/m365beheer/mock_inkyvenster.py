"""Nagebootst handtekeningenscherm van INKY voor de testmodus en de tests: net zo streng als de echte pagina (velden en keuzes nagekeken op 2-1-2027)."""
from __future__ import annotations

import base64
import re
import time

from .clients import ApiFout

INDELING = {'no_signature', *('-'.join([s, *x]) for s in ('verbose', 'minimal') for x in (
    ('logo_image', 'footer_image', 'footer_html'), ('logo_image', 'footer_image'), ('logo_image', 'footer_html'), ('logo_image',), ('footer_image', 'footer_html'), ('footer_image',), ('footer_html',), ()))}
VELDEN = {'company_name', 'address', 'company_website_link', 'company_cta_link', 'full_name', 'pronouns', 'department', 'job_title', 'user_location', 'work_phone', 'mobile_phone', 'fax_number', 'primary_email',
          'user_linkedin_link', 'user_custom_link', 'license_fine_print', 'user_license_fine_print', 'talents_block', 'social_block', *(f'custom_attribute_{n}' for n in range(1, 16))}
KEUZE = {'signatureDeploymentMode': {'OPT_IN', 'OPT_OUT', 'REQUIRED'}, 'signatureLogoImagePosition': {'LEFT', 'RIGHT'}, 'signatureUserPhotoPlacement': {'OPPOSITE', 'OVERRIDE'},
         'signatureBackgroundColor': {'none', 'white'}, 'signatureLayoutNew': INDELING, 'signatureLayoutReply': INDELING, 'signatureLayoutForward': INDELING,
         'signatureSocialRenderFormat': {'icon', 'link_platform', 'icon_link_@username', 'icon_link_username', 'link_platform_@username', 'link_platform_username'}}
PLATFORM = {'facebook', 'github', 'instagram', 'linkedin_company', 'linkedin', 'pinterest', 'snapchat', 'threads', 'tiktok', 'twitter', 'vimeo', 'whatsapp', 'x', 'youtube'}


# beheerinstellingen (h_inkybeleid): zoals INKY ze kent, met per klant wat er anders staat
_LIJSTEN = ('sanitizeHTMLSenderExceptions', 'upgradePlainTextSenderExceptions', 'rewriteLinksSenderExceptions', 'rewriteLinksHostExceptions', 'burstSkipSenders', 'burstIgnoreRecipients', 'knownExternalSenders',
            'blockedCountryCodes', 'blockedTLDs', 'trustedMicrosoftSharingTenants')
_NIV, _DOEL = {'NEUTRAL', 'CAUTION', 'DANGER', 'NONE'}, {'INBOX', 'JUNK', 'USER_Q', 'ADMIN_Q', 'NONE'}
TALEN = ('ar', 'zh', 'de', 'en-gb', 'en-us', 'fr', 'nl', 'nl-be', 'pl', 'tr')


def beleid_start(tid: str) -> dict:
    from . import h_inkykeuzes as KZ
    p = {k: [] if k in _LIJSTEN else '' for k in KZ.LEZEN}
    p.update({v['k']: True for v in KZ.VELDEN if v['s'] == 'aan' and '.' not in v['k']}, **KZ.PROFIEL['advies']['zet'], defaultOU='NONE', lastModified=1796000000, defaultLanguageCode='nl',
             bannerConfiguration={'verbosityLevel': 'minimal', 'footerLinksInsideBanner': True, 'useFooterButtons': False, 'includeImageLeft': False, 'imageLeftIconPack': 'symbols', 'includeImageRight': False, 'useNeutralKnownColor': True},
             minimumThreatLevelToInjectExternally='NEUTRAL', minimumThreatLevelToInjectInternally='NEUTRAL', minimumThreatLevelToBlockInternally='DANGER', minimumThreatLevelToModifyCalendar='DANGER',
             minimumThreatLevelToModifyClearSigned='CAUTION', minimumThreatLevelToModifyEncryptedOpaqueSigned='CAUTION', graymailResultBucket='CAUTION_NON_SPAM', burstResultBucket='CAUTION_SPAM', burstMessageThreshold=50, burstIntervalSeconds=300,
             honorLangHeader=False, avoidBreakingDKIMIfNoBanner=False, includeReportLinkInPlainText=False, reportingAuthenticationRequired=False, treatAllowedSenderDomainsAsInternal=True, brandingAnchorText='Protection by INKY',
             brandingURL='https://www.voorbeeld.nl/inky', faqAnchorText='FAQ', faqURL='https://www.voorbeeld.nl/faq', **{f'deliveryMapping{k}Internal': 'INBOX' for k in ('Neutral', 'CautionNonSpam', 'CautionSpam', 'CautionHiSpam', 'Danger', 'DangerHi')})
    n = sum(map(ord, tid)) % 4   # een paar verschillende klanten, zodat vergelijken iets laat zien
    eigen = [{'defaultLanguageCode': 'en-us', 'deliveryMappingDangerExternal': 'JUNK', 'knownExternalSenders': ['leverancier.test', 'post@accountant.test']},
             {}, {'useInkyResultsForDelivery': False, 'spamSensitivity': 'INDEX7', 'enableVipSpoofingChecks': False, 'qrCodeResultsEnabled': False, 'enableSenderProfiling': False},
             {'spamSensitivity': 'INDEX2', 'minimumThreatLevelToBlockExternally': 'CAUTION', 'deliveryMappingCautionHiSpamExternal': 'USER_Q', 'newlyRegisteredDomainThreatLevel': 'DANGER', 'newlyRegisteredDomainAgeThreshold': 60}][n]
    return {'p': p | eigen, 'eigen': set(eigen), 'std': p, 'leer': 0, 'logo': '', 'tips': [
        {'recommendationKey': 'k1', 'category': 'known_external_sender', 'title': 'Add pakket.test', 'rationale': '', 'evidence': [{'label': '179 emails delivered to this team, 0 danger'}], 'confidenceBand': 'high',
         'action': {'list': 'Known External Senders', 'sender': 'pakket.test', 'scope': '', 'summary': 'Trust authenticated mail from pakket.test.', 'scopeKind': 'team'}},
        {'recommendationKey': 'k2', 'category': 'allow_list', 'title': 'Allow nieuws.test', 'rationale': '', 'evidence': [{'label': '213 caution messages delivered, 0 danger'}], 'confidenceBand': 'medium',
         'action': {'list': 'Allow List', 'sender': 'nieuws.test', 'scope': 'Spam Content', 'summary': 'Never warn about Spam Content for mail from nieuws.test.', 'scopeKind': 'team'}}]}


def beleid_fout(p: dict, bekend: dict) -> str:
    from . import h_inkykeuzes as KZ
    for k, w in p.items():
        if k not in bekend or k in ('lastModified', 'availableLanguageOptions'):
            return f'{k} is not defined'
        goed = (isinstance(w, list) and all(isinstance(x, str) for x in w) if k in _LIJSTEN else isinstance(w, bool) if isinstance(bekend[k], bool) else isinstance(w, int) and not isinstance(w, bool) if isinstance(bekend[k], int)
                else isinstance(w, dict) and set(w) <= set(KZ.BANNER) and w['verbosityLevel'] in ('micro', 'minimal', 'verbose', 'custom') if k == 'bannerConfiguration' else isinstance(w, str))
        if k.startswith('deliveryMapping'):
            goed = w in _DOEL
        elif k.startswith('minimumThreatLevel'):
            goed = w in _NIV
        elif k == 'defaultLanguageCode':
            goed = w in TALEN
        if not goed:
            return f'{k}: {w}'
    return ''


class NepInky:
    """Bewaart per klant de instellingen; `antwoord()` is wat de server van INKY zou geven."""

    def __init__(self, bestaand: tuple = (), geen_toegang: tuple = ()):
        self.teams, self.bestaand, self.geen_toegang, self.calls, self.beleid = {}, set(bestaand), set(geen_toegang), [], {}

    def team(self, tid: str) -> dict:
        from .h_inkyvenster import _LEES
        if tid not in self.teams:
            velden = dict.fromkeys(re.findall(r'\bsignature[A-Z]\w+', _LEES.split('signatureRenderingData')[0]))
            self.teams[tid] = {'p': {**velden, 'lastModified': '2026-12-01T10:00:00Z'}, 'signature_logo': '', 'signature_footer': ''}
            if tid in self.bestaand:
                self.teams[tid]['p'].update(signatureEnableTeamSignature=True, signatureDeploymentMode='REQUIRED', signatureCompanyName='Oude handtekening')
                self.teams[tid]['signature_logo'] = 'data:image/png;base64,T1VE'
        return self.teams[tid]

    def antwoord(self, query: str, v: dict) -> dict:
        naam = re.search(r'(?:query|mutation) (\w+)', query)[1]
        self.calls.append(naam)
        tid = v.get('teamId') or v['input']['teamId']
        if tid in self.geen_toegang:
            return {'data': {'team': None}, 'errors': [{'message': 'Not authorized'}]}
        r = self._beleid(naam, tid, v)
        if r:
            return r
        t = self.team(tid)
        if naam == 'JdHandtekening':
            return {'data': {'team': {'teamId': tid, 'policySettings': dict(t['p']), 'signatureRenderingData': {
                'logoImage': {'sourceTeamId': tid, 'dataUri': t['signature_logo']}, 'footerImage': {'sourceTeamId': tid, 'dataUri': t['signature_footer']}, 'userStats': {'totalActiveUsers': 7}}}}}
        if naam == 'uploadLogo':
            i = v['input']
            if set(i) != {'teamId', 'imageDataUrl', 'imageFileName', 'imageFileType', 'purpose'} or i['purpose'] not in ('signature_logo', 'signature_footer'):
                return {'errors': [{'message': 'Variable "$input" got invalid value'}]}
            b = base64.b64decode(i['imageDataUrl'].split(',', 1)[1])
            if not b.startswith((b'\x89PNG', b'GIF8', b'\xff\xd8', b'OUD')):
                return {'data': {'uploadLogo': {'success': False, 'message': 'Invalid image'}}}
            t[i['purpose']] = i['imageDataUrl']
            return {'data': {'uploadLogo': {'success': True, 'message': ''}}}
        if naam == 'UpdateTeamPolicySettings':
            p = dict(v['input']['policySettingsInput'])
            if p.pop('lastModified', None) != t['p']['lastModified']:
                return {'errors': [{'message': 'Policy settings were modified by another user'}]}
            f = self.fout(p, t['p'])
            if f:
                return {'errors': [{'message': f'Variable "$input" got invalid value: {f}'}]}
            t['p'].update(p, lastModified=f'2027-01-02T10:00:{len(self.calls):02d}Z')
            return {'data': {'updatePolicySettings': {'teamId': tid}}}
        return {'errors': [{'message': f'Unknown operation {naam}'}]}

    def _beleid(self, naam: str, tid: str, v: dict) -> dict | None:
        """De beheerinstellingen (h_inkybeleid). None = dit is voor de handtekening."""
        i = v.get('input') or {}
        zet = i.get('policySettingsInput') or {}
        if naam == 'UpdateTeamPolicySettings' and any(k.startswith('signature') for k in zet) or naam == 'uploadLogo' and i.get('purpose') != 'banner_logo' or naam == 'JdHandtekening':
            return None
        b = self.beleid.setdefault(tid, beleid_start(tid))
        team = lambda x: {'data': {'team': {'teamId': tid, **x}}}  # noqa: E731
        if naam == 'JdBeleid':
            return team({'policySettings': {**b['p'], 'availableLanguageOptions': [{'languageCode': c} for c in TALEN]}, 'policySettingsLineage': [
                {'key': k, 'sourceTeamId': tid if k in b['eigen'] else '$hoofd' if k.startswith('deliver') else '$global'} for k in b['p']]})
        if naam == 'JdLeer':
            return team({'teamInfo': {'learningMode': b['leer'] > time.time(), 'learningModeUntil': int(b['leer'])}})
        if naam == 'JdLogo':
            return team({'bannerRenderingData': {'bannerLogo': {'sourceTeamId': tid if b['logo'] else '$global', 'dataUri': b['logo']}}})
        if naam == 'AiRecommendations':
            return {'data': {'aiRecommendations': {'total': len(b['tips']), 'recommendations': b['tips']}}}
        if naam in ('ApplyAiRecommendation', 'DismissAiRecommendation'):
            r = next((x for x in b['tips'] if x['recommendationKey'] == i['recommendationKey']), None)
            if r:
                b['tips'] = [x for x in b['tips'] if x is not r]
                if naam.startswith('Apply') and r['category'] == 'known_external_sender':
                    b['p'] = {**b['p'], 'knownExternalSenders': [*b['p']['knownExternalSenders'], r['action']['sender']]}
                    b['eigen'].add('knownExternalSenders')
            k = naam[0].lower() + naam[1:]
            return {'data': {k: {'success': bool(r), 'message': '' if r else 'Not found'}}}
        if naam == 'UpdateLearningMode':
            b['leer'] = time.time() + i.get('days', 0) * 86400 if i['enabled'] else 0
            return {'data': {'updateLearningMode': {'message': 'ok'}}}
        if naam in ('uploadLogo', 'deleteImage'):
            b['logo'] = i.get('imageDataUrl') or ''
            return {'data': {naam: {'success': True, 'message': ''}}}
        if naam in ('UpdateTeamPolicySettings', 'removePolicySettingOverrides'):
            if (zet if zet else i).get('lastModified') != b['p']['lastModified']:
                return {'errors': [{'message': 'Policy settings were modified by another user'}]}
            if naam.startswith('remove'):
                for k in i['keys']:
                    b['eigen'].discard(k)
                    b['p'] = {**b['p'], k: b['std'][k]}
            else:
                zet = {k: w for k, w in zet.items() if k != 'lastModified'}
                f = beleid_fout(zet, b['p'])
                if f:
                    return {'errors': [{'message': f'Variable "$input" got invalid value: {f}'}]}
                b['p'] = {**b['p'], **zet}
                b['eigen'] |= set(zet)
            b['p']['lastModified'] += 1
            return {'data': {'updatePolicySettings': {'teamId': tid}} if zet else {'removePolicySettingOverrides': {'success': True, 'message': ''}}}
        return None

    @staticmethod
    def fout(p: dict, bekend: dict) -> str:
        for k, w in p.items():
            if k not in bekend:
                return f'{k} is not defined'
            if w is None:
                continue
            if k in KEUZE and w not in KEUZE[k]:
                return f'{k}: {w}'
            if re.search(r'BodyCell(Verbose|Minimal)(Column2)?$', k) and any(set(r) != {'fields', 'separator'} or set(r['fields']) - VELDEN for r in w):
                return f'{k}: {w}'
            if k == 'signatureSocialHandles' and any(set(s) != {'platform', 'handle'} or s['platform'] not in PLATFORM or '/' in s['handle'] for s in w):
                return f'{k}: {w}'
            if k.startswith('signatureFieldStyle') and (not isinstance(w, dict) or not w or set(w) - {'fontSize', 'fontFamily', 'color', 'fontWeight'}):
                return f'{k}: {w}'
            if re.search(r'Max(Height|Width)$|SeparatorWidth$', k) and not isinstance(w, int):
                return f'{k}: {w}'
            if re.search(r'^signature((Include|Enable|Use)[A-Z]|Require[A-Z]\w+OptIn)', k) and not isinstance(w, bool):
                return f'{k}: {w}'
        return ''


class NepPagina:
    """In plaats van het venster: inloggen duurt even, daarna antwoordt NepInky."""
    INKY = None
    INLOGTIJD = 2.5
    TRAAG = 0.5

    def __init__(self, url: str, titel: str):
        self.dicht, self.begin = False, time.time()

    def klaar(self) -> bool:
        return time.time() - self.begin > self.INLOGTIJD

    def porren(self, hard: bool) -> None:
        pass

    def vraag(self, query: str, variables: dict, wacht: int = 60) -> dict:
        time.sleep(self.TRAAG)
        r = self.INKY.antwoord(query, variables)
        if r.get('errors'):
            raise ApiFout('INKY weigerde dit: ' + r['errors'][0]['message'][:400])
        return r['data']

    def beeld(self, aan: bool) -> None:
        pass

    def stop(self) -> None:
        self.dicht = True


def zet(bestaand: tuple = ()) -> None:
    from . import h_inkyvenster as V
    NepPagina.INKY = NepInky(bestaand)
    V.Pagina, V.VENSTER = NepPagina, lambda *a: None
