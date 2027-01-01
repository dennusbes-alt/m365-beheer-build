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


class NepInky:
    """Bewaart per klant de instellingen; `antwoord()` is wat de server van INKY zou geven."""

    def __init__(self, bestaand: tuple = (), geen_toegang: tuple = ()):
        self.teams, self.bestaand, self.geen_toegang, self.calls = {}, set(bestaand), set(geen_toegang), []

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

    def stop(self) -> None:
        self.dicht = True


def zet(bestaand: tuple = ()) -> None:
    from . import h_inkyvenster as V
    NepPagina.INKY = NepInky(bestaand)
    V.Pagina, V.VENSTER = NepPagina, lambda *a: None
