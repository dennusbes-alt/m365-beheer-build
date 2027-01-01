"""Nagebootste INKY External API (1.16.0) voor de testmodus en de tests: net zo streng als de echte.

Antwoordt op HTTP-niveau (vervangt h_inky._S), zodat de echte aanroepcode inclusief foutafhandeling draait. Streng betekent:
onbekende parameters of velden = 400, ontbrekend recht = 403, al afgehandeld/bestaat al = 409, dezelfde lijst binnen 60 s = 429,
bulk altijd 200 met `result` als tekst, en alleen de velden die een soort echt accepteert.
"""
from __future__ import annotations

import json
import random
import re
import time
from datetime import date, datetime, timedelta, timezone
from urllib.parse import unquote

ALLES = {'messages': ['read'], 'statistics': ['read'], 'reported_mail': ['read', 'execute'], 'allow_list': ['read', 'create', 'modify', 'delete', 'execute'],
         'block_list': ['read', 'create', 'modify', 'delete'], 'vip_list': ['read', 'create', 'modify', 'delete'], 'admins': ['read', 'create', 'modify', 'delete'],
         'billable_users': ['read'], 'teams': ['read']}
TEAMS = [('$org1', 'org', None, 'Justdata', []), ('t-kor', 'team', '$org1', 'Bakkerij De Korenaar', ['korenaar.test']),
         ('t-wit', 'team', '$org1', 'Advocatenkantoor De Wit', ['dewit-advocaten.nl']),
         ('t-bos', 'team', '$org1', 'Installatiebedrijf Bos', ['bos-installatie.nl', 'bosinstallatie.nl']), ('t-glim', 'team', '$org1', 'Tandartspraktijk Glimlach', ['glimlach.nl'])]
REDENEN = [('brand_impersonation', 'Brand Impersonation'), ('spam_content', 'Spam Content'), ('first_time_sender', 'First-Time Sender'),
           ('confusable_domain', 'Confusable Domain'), ('graymail', 'Graymail'), ('suspicious_URL', 'Suspicious URL')]
ONDERWERP = ['Uw mailbox is bijna vol', 'Factuur 2026-1188 openstaand', 'DocuSign: document ter ondertekening', 'Nieuwsbrief november', 'Re: offerte',
             'Wachtwoord verloopt vandaag', 'Uw pakket kon niet worden bezorgd', 'Teams: gemiste berichten', 'Betaalverzoek', 'Uitnodiging webinar']
AFZENDER = ['support@micros0ft-security.example', 'noreply@docusign.example', 'info@nieuwsbrief-shop.example', 'facturen@leverancier.example', 'admin@bezorging.example',
            'jan@partnerbedrijf.example', 'no-reply@teams-melding.example']
BLOK = ['from_email', 'from_domain', 'sender_ip']
# code -> (naam, lijsten, vorm, velden voor allow, velden voor block)
SOORTEN = {'*': ('Any Threats', ['allow'], 'sender', ['sender'], None), 'blocked_sender': ('Blocked Sender', ['block'], None, None, BLOK),
           'spam_content': ('Spam Content', ['allow', 'block'], 'sender', ['sender'], BLOK), 'graymail': ('Graymail', ['allow', 'block'], 'sender', ['sender'], BLOK),
           'phishing_content': ('Phishing Content', ['allow', 'block'], 'sender', ['sender'], BLOK),
           'potential_sender_risk': ('Potential Sender Risk', ['block'], None, None, BLOK), 'first_time_sender': ('First-Time Sender', ['allow'], 'sender', ['sender'], None),
           'suspicious_URL': ('Suspicious URL', ['allow'], 'sender', ['sender'], None), 'suspicious_URL_alt': ('Suspicious URL', ['allow'], 'url', ['full_url', 'url_domain'], None),
           'newly_registered_domain': ('Newly Registered Domain', ['allow'], 'domain', ['domain'], None),
           'confusable_domain': ('Confusable Domain', ['allow'], 'domain_pair', ['observed_domain', 'confused_with_domain'], None),
           'suspicious_sender': ('Suspicious Sender', ['allow'], 'display_name', ['display_name', 'email_address'], None),
           'brand_impersonation': ('Brand Impersonation', ['allow'], 'domain_pair', None, None),
           'unauthenticated_known_external_sender': ('Possible Spoofed Known Sender', ['allow'], 'sender_ip', None, None)}
BASISREGEL = {'result_type', 'user_email', 'enabled'}
_MAIL = re.compile(r'[^@\s]+@[a-z0-9.-]+\.[a-z0-9-]+', re.I)
_DOM = re.compile(r'(?!\d+\.\d+\.\d+\.\d+$)[a-z0-9-]+(\.[a-z0-9-]+)+', re.I)


def _t(sec: float = 0) -> str:
    return datetime.fromtimestamp(time.time() - sec, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


class Fout(Exception):
    def __init__(self, status, code, msg, details=None, retry=0):
        super().__init__(msg)
        self.status, self.code, self.msg, self.details, self.retry = status, code, msg, details, retry


class Antwoord:
    def __init__(self, status, data, headers=None):
        self.status_code, self._d, self.headers = status, data, headers or {}
        self.text = '' if data is None else json.dumps(data)
        self.content = self.text.encode()

    def json(self):
        return json.loads(self.text)


class NepInky:
    def __init__(self, perm=None, leeg=False):
        self.perm = {k: list(v) for k, v in (perm or ALLES).items()}
        self.versie_115 = False   # oudere omgeving: geen merken/gevoelige onderwerpen
        self.audit_stuk = False   # volgende wijziging slaagt, maar antwoordt 500 AUDIT_UNAVAILABLE
        self.log: list = []
        self._gezien: dict = {}
        self._n = 100
        self.recs: dict = {}
        self.regels = {'allow': [], 'block': []}
        self.vips: list = []
        self.admins = [{'email': 'directie@voorbeeld.nl', 'team': '$org1', 'role': 'super_admin'}, {'email': 'servicedesk@voorbeeld.nl', 'team': '$org1', 'role': 'analyst'},
                       {'email': 'ict@korenaar.test', 'team': 't-kor', 'role': 'viewer'}]
        if not leeg:
            self._vul()

    # ------------------------------------------------------------ gegevens
    def _vul(self):
        r = random.Random(5)
        for i in range(9):
            t = TEAMS[1 + i % 4]
            lab, dicht = r.choice(['phish', 'spam', 'safe']), i > 5
            self.recs[f'rec-{i}'] = self.maak_record(f'rec-{i}', t[0], lab, dicht, i * 86400 * 2 + 3600, r, n=2 if i == 1 else 1)
        self.regels['allow'].append(self._regel('allow', 't-kor', {'result_type': 'first_time_sender', 'sender': 'facturen@leverancier.example'}))
        self.regels['allow'].append(self._regel('allow', 't-bos', {'result_type': 'confusable_domain', 'observed_domain': 'bos-installatie.example', 'confused_with_domain': 'bos-installatie.nl'}))
        self.regels['block'].append(self._regel('block', 't-wit', {'result_type': 'blocked_sender', 'from_domain': 'bezorging.example'}))
        self.regels['block'].append(self._regel('block', '$org1', {'result_type': 'blocked_sender', 'from_domain': 'micros0ft-security.example'}))
        self.vips.append({'id': '41', 'team_id': 't-wit', 'first_name': 'Eva', 'last_name': 'De Wit', 'email': 'eva@dewit-advocaten.nl', 'updated_at': _t(86400 * 30), 'updated_by': None})

    def maak_record(self, rid, tid, lab='phish', dicht=False, oud=3600.0, r=None, n=1):
        r = r or random.Random(rid)
        dom = next(t[4][0] for t in TEAMS if t[0] == tid)
        items = [{'id': f'{rid}-it{k}', 'source_type': 'user_report', 'source_event_id': None, 'rfc822_message_id': f'<{rid}.{k}@voorbeeld.example>', 'sender': r.choice(AFZENDER),
                  'direction': 'inbound', 'comment': None, 'status': 'resolved' if dicht else 'open', 'created_at': _t(oud),
                  'reports': [{'id': 1000 + int(re.sub(r'\D', '', rid) or 0) * 10 + k, 'label': lab, 'status': 'confirmed' if dicht else 'open',
                               'contact_email': f"{r.choice(['anna', 'piet'])}@{dom}", 'comment': 'Vertrouw ik niet' if lab != 'safe' else 'Dit is gewoon onze leverancier',
                               'reported_at': _t(oud), 'reviewed_by': None}]} for k in range(n)]
        return {'id': rid, 'team_id': tid, 'title': r.choice(ONDERWERP), 'status': 'closed' if dicht else 'open', 'severity': r.choice(['low', 'medium', 'high']), 'priority': 'normal',
                'queue_route': {'phish': 'false_negative_phishing', 'spam': 'false_negative_spam', 'safe': 'false_positive_phishing'}[lab], 'record_type': 'classification_review',
                'resolution': 'resolved' if dicht else None, 'resolution_summary': None, 'details': None, 'assigned_to': None, 'external_ticket': None, 'created_at': _t(oud),
                'updated_at': _t(oud / 2), 'item_count': n, 'items': items}

    def _id(self):
        self._n += 1
        return str(self._n)

    def _regel(self, soort, tid, body):
        x = {k: None for k in (BLOK if soort == 'block' else ['sender', 'domain'])}
        x.update({'id': self._id(), 'team_id': tid, 'result_type_label': SOORTEN[body['result_type']][0], 'enabled': True, 'inherited': False, 'user_email': None,
                  'updated_at': _t(), 'updated_by': None})
        x.update({'if_authenticated': False, 'include_subdomains': False, 'shape': SOORTEN[body['result_type']][2]} if soort == 'allow' else {'if_unauthenticated': False})
        return {**x, **body}

    # ------------------------------------------------------------ http
    def request(self, methode, url, params=None, json=None, timeout=None, allow_redirects=False, headers=None, **k):  # noqa: A002
        pad = re.sub(r'^https?://[^/]+', '', url)
        q: dict = {}
        for a, w in (params or []):
            q.setdefault(a, []).append(w)
        self.log.append((methode, pad, {a: w[0] if len(w) == 1 else w for a, w in q.items()}, json))
        try:
            if not (headers or {}).get('X-API-Key'):
                raise Fout(401, 'MISSING_API_KEY', 'Missing API key')
            d = self._route(methode, pad, {a: w[0] if len(w) == 1 else w for a, w in q.items()}, json)
            if self.audit_stuk and methode != 'GET':
                self.audit_stuk = False
                raise Fout(500, 'AUDIT_UNAVAILABLE', 'The change was made but could not be audited.')
            return Antwoord(204 if d is None else 200, d)
        except Fout as e:
            fout = {'code': e.code, 'message': e.msg}
            if e.details:
                fout['details'] = e.details
            return Antwoord(e.status, {'error': fout}, {'Retry-After': str(e.retry)} if e.retry else {})

    def _mag(self, ns, op):
        if op not in (self.perm.get(ns) or []):
            raise Fout(403, 'FORBIDDEN', f'Missing permission: {ns}.{op}')

    @staticmethod
    def _q(q, *mag):
        fout = set(q) - set(mag)
        if fout:
            raise Fout(400, 'VALIDATION_ERROR', f"Unknown query parameter(s): {', '.join(sorted(fout))}")

    def _team(self, tid, org=True):
        t = next((t for t in TEAMS if t[0] == tid), None)
        if not t:
            raise Fout(404, 'NOT_FOUND', 'Team not found.')
        if t[1] == 'org' and not org:
            raise Fout(422, 'VALIDATION_ERROR', 'This operation is not available on an organization node.')
        return t

    @staticmethod
    def _blad(rijen, q, sleutel, maxi=999, extra=None):
        try:
            n = int(q.get('limit') or 50)
        except ValueError:
            n = 0
        if not 1 <= n <= maxi:
            raise Fout(400, 'VALIDATION_ERROR', f'limit must be between 1 and {maxi}')
        a = int(q.get('cursor') or 0)
        return {**(extra or {}), sleutel: rijen[a:a + n], 'pagination': {'next_cursor': str(a + n) if a + n < len(rijen) else None, 'limit': n}}

    def _route(self, m, pad, q, body):
        d = [unquote(x) for x in pad.strip('/').split('/')]
        if d == ['v1', 'me']:
            self._q(q)
            return {'team_id': '$org1', 'key_prefix': 'inky_ext_test', 'key_name': 'Justdata app (testmodus)', 'scope_type': 'org', 'permissions': self.perm,
                    'expires_at': '2027-11-30T00:00:00Z', 'status': 'active'}
        if d == ['v1', 'teams']:
            self._q(q, 'limit', 'cursor')
            return self._blad([{'team_id': a, 'kind': b, 'parent_team_id': c, 'team_label': e, 'disabled': False, 'domains': f, 'created_at': _t(86400 * 400)} for a, b, c, e, f in TEAMS], q, 'teams')
        if d == ['v1', 'usage']:
            self._q(q, 'limit', 'cursor')
            rs = [{'team_id': t[0], 'team_name': t[3], 'billable_mailbox_count': 8 + 7 * i, 'product_skus': ['inky_pro_k365' if i % 2 else 'inky_pro']} for i, t in enumerate(TEAMS[1:])]
            return self._blad(rs, q, 'teams', extra={'data_as_of': (date.today() - timedelta(days=1)).isoformat(), 'is_trial': False,
                                                     'summary': {'total_billable_mailboxes': sum(x['billable_mailbox_count'] for x in rs)}})
        if d[0] != 'beta':
            raise Fout(404, 'NOT_FOUND', 'Not found')
        if d[1:] == ['result_types']:
            self._q(q)
            return {'result_types': [{'code': k, 'label': v[0], 'description': f'{v[0]} (testmodus).', 'lists': v[1], 'shape': v[2],
                                      'writable_fields': {**({'allow': v[3]} if v[3] else {}), **({'block': v[4]} if v[4] else {})}} for k, v in SOORTEN.items()]}
        if d[1] == 'teams' and len(d) > 3:
            return self._team_route(m, d[2], d[3:], q, body)
        return self._alles_route(m, d[1:], q, body)

    def _alles_route(self, m, d, q, body):
        f = d[0]
        if f in ('reported_mail:remediate', 'reported_mail:dismiss') and m == 'POST':
            self._mag('reported_mail', 'execute')
            return self._bulk(f.endswith('remediate'), body)
        if f == 'reported_mail' and m == 'GET':
            return self._gemeld(None, q)
        if f in ('allow_list', 'block_list') and m == 'GET':
            return self._lijst(f.split('_')[0], None, q)
        if f == 'vips' and m == 'GET':
            self._mag('vip_list', 'read')
            self._q(q, 'limit', 'cursor', 'email')
            return self._blad(self.vips, q, 'vips')
        if f == 'admins' and m == 'GET':
            self._mag('admins', 'read')
            self._q(q, 'limit', 'cursor', 'email')
            return self._blad(self._beheerders(lambda a: not q.get('email') or a['email'] == q['email']), q, 'admins')
        raise Fout(404, 'NOT_FOUND', 'Not found')

    def _beheerders(self, wie):
        per: dict = {}
        for a in self.admins:
            if wie(a):
                per.setdefault(a['email'], []).append({'team_id': a['team'], 'roles': [a['role']]})
        return [{'principal': {'type': 'email', 'email': k}, 'scope_grants': v} for k, v in per.items()]

    def _team_route(self, m, tid, d, q, body):
        f = d[0]
        t = self._team(tid)
        if f == 'statistics' and m == 'GET':
            self._mag('statistics', 'read')
            return self._statistiek(tid, d[1] if len(d) > 1 else '', q)
        if f == 'messages' and m == 'GET' and len(d) == 1:
            self._mag('messages', 'read')
            return self._berichten(tid, q)
        if f == 'billable_users' and m == 'GET':
            self._mag('billable_users', 'read')
            self._q(q, 'limit', 'cursor', 'as_of')
            self._team(tid, org=False)
            us = [{'email': f'{n}@{t[4][0]}', 'display_name': n.title(), 'licensed_products': ['SPB'], 'group_status': 'included' if n != 'scanner' else 'not_in_group', 'billable': n != 'scanner',
                   **({'not_billable_reason': 'not_in_include_group'} if n == 'scanner' else {})} for n in ('anna', 'piet', 'info', 'scanner')]
            return self._blad(us, q, 'users', extra={'team_id': tid, 'as_of': q.get('as_of') or 'nightly', 'platform': 'microsoft', 'usage_date': (date.today() - timedelta(days=1)).isoformat(),
                                                     'read_at': _t(), 'final': True, 'pending_reason': None, 'billing_basis': 'include_group',
                                                     'billing_basis_label': 'Members of the INKY include group', 'usage_ignored': None, 'usage_ignored_reason': None, 'billable_count': 3})
        if f == 'reported_mail' or f.startswith('reported_mail'):
            return self._gemeld(tid, q) if len(d) == 1 and m == 'GET' else self._record(m, tid, d[1:], q, body)
        fam, _, actie = f.partition(':')
        if fam in ('allow_list', 'block_list'):
            soort = fam.split('_')[0]
            if m == 'GET' and len(d) == 1:
                return self._lijst(soort, tid, q)
            return self._lijst_schrijf(m, soort, tid, d[1] if len(d) > 1 else '', actie == 'batch', body)
        if fam == 'vips':
            return self._vips(m, tid, d[1] if len(d) > 1 else '', actie == 'batch', q, body)
        if fam == 'admins':
            return self._admins(m, tid, d[1] if len(d) > 1 else '', q, body)
        raise Fout(404, 'NOT_FOUND', 'Not found')

    # ------------------------------------------------------------ statistiek en berichten
    def _statistiek(self, tid, deel, q):
        self._q(q, 'since', 'until')
        nu = datetime.now(timezone.utc).date()
        van = date.fromisoformat(q.get('since') or (nu - timedelta(days=30)).isoformat())
        tot = date.fromisoformat(q.get('until') or (nu - timedelta(days=1)).isoformat())
        if tid.startswith('$'):
            raise Fout(422, 'VALIDATION_ERROR', 'Statistics are not available on an organization node.')
        if tot >= nu or (tot - van).days > 89 or (nu - van).days > 180:
            raise Fout(400, 'VALIDATION_ERROR', 'since/until out of range')
        if self.versie_115 and deel in ('impersonated_brands', 'sensitive_categories'):
            raise Fout(404, 'NOT_FOUND', 'Not found')
        r = random.Random(tid + deel)
        dagen = [(van + timedelta(days=i)).isoformat() for i in range((tot - van).days + 1)]
        if not deel:
            return {'days': [{'date': x, 'neutral': r.randint(80, 300), 'caution': r.randint(5, 40), 'danger': r.randint(0, 4)} for x in dagen]}
        if deel == 'reasons':
            return {'reasons': [{'date': x, 'reason': c, 'label': n, 'count': r.randint(0, 9)} for x in dagen for c, n in REDENEN]}
        veld, keuzes = {'result_categories': ('result_category', ('neutral', 'caution-non-spam', 'caution-spam', 'caution-hi-spam', 'danger', 'danger-hi')),
                        'impersonated_brands': ('impersonated_brand', ('Microsoft', 'DocuSign', 'PostNL')),
                        'sensitive_categories': ('sensitive_category', ('money', 'password'))}.get(deel) or (None, ())
        if not veld:
            raise Fout(404, 'NOT_FOUND', 'Not found')
        return {deel: [{'date': x, veld: c, 'count': r.randint(0, 200 if c == 'neutral' else 20)} for x in dagen for c in keuzes]}

    def _alle_berichten(self, tid):
        r = random.Random(tid)
        teams = [t for t in TEAMS[1:] if tid.startswith('$') or t[0] == tid]
        uit = []
        for i in range(60):
            t = r.choice(teams)
            lvl = r.choices(['neutral', 'caution', 'danger'], [6, 3, 1])[0]
            afz, red = r.choice(AFZENDER), r.choice(REDENEN)
            uit.append({'team_id': t[0], 'mailbox': f"{r.choice(['anna', 'piet', 'info', 'balie'])}@{t[4][0]}", 'rfc822_message_id': f'<m{i}.{t[0]}@voorbeeld.example>',
                        'received_at': _t(i * 3600 * 5 + r.randint(0, 3000)), 'subject': r.choice(ONDERWERP),
                        'sender': {'email': afz, 'display_name': afz.split('@')[0].title(), 'domain': afz.split('@')[1]}, 'recipients': [f'anna@{t[4][0]}'], 'threat_level': lvl,
                        'reasons': [] if lvl == 'neutral' else [{'code': red[0], 'label': red[1]}],
                        'delivery_target': {'neutral': 'inbox', 'caution': r.choice(['inbox', 'junk']), 'danger': r.choice(['admin_quarantine', 'junk'])}[lvl],
                        'result_category': {'neutral': 'neutral', 'caution': r.choice(['caution-spam', 'caution-non-spam']), 'danger': r.choice(['danger', 'danger-hi'])}[lvl],
                        'impersonated_brands': ['Microsoft'] if 'micros0ft' in afz else [], 'sensitive_categories': ['money'] if lvl == 'danger' else [],
                        'direction': 'inbound', 'has_attachments': r.random() < .3, 'link_count': r.randint(0, 6), 'reports': {'open': 1 if i in (3, 7) else 0, 'confirmed': 0, 'rejected': 0}})
        for x in self.recs.values():   # gemelde berichten zijn ook terug te vinden
            for it in x['items']:
                if tid.startswith('$') or x['team_id'] == tid:
                    uit.append({**uit[0], 'team_id': x['team_id'], 'rfc822_message_id': it['rfc822_message_id'], 'received_at': _t(86400 * 20), 'subject': x['title'],
                                'sender': {'email': it['sender'], 'display_name': it['sender'].split('@')[0], 'domain': it['sender'].split('@')[1]}})
        return uit

    def _berichten(self, tid, q):
        mag = ['since', 'until', 'limit', 'cursor', 'detail', 'threat_level', 'delivery_target', 'result_category', 'reason', 'sender', 'recipient', 'from_domain', 'rfc822_message_id', 'reported']
        self._q(q, *mag, *([] if self.versie_115 else ['brand', 'sensitive_category']))
        ms = self._alle_berichten(tid)
        for k in ('threat_level', 'delivery_target', 'result_category', 'rfc822_message_id'):
            if q.get(k):
                ms = [x for x in ms if x[k] == q[k]]
        for k, fn in (('sender', lambda x: x['sender']['email']), ('from_domain', lambda x: x['sender']['domain'])):
            if q.get(k):
                ms = [x for x in ms if fn(x) == q[k]]
        if q.get('recipient'):
            ms = [x for x in ms if q['recipient'] in x['recipients'] or x['mailbox'] == q['recipient']]
        if q.get('reason'):
            ms = [x for x in ms if any(r['code'] == q['reason'] for r in x['reasons'])]
        if q.get('brand'):
            ms = [x for x in ms if q['brand'] in x['impersonated_brands']]
        if q.get('sensitive_category'):
            ms = [x for x in ms if q['sensitive_category'] in x['sensitive_categories']]
        if q.get('reported') in ('true', 'false'):
            ms = [x for x in ms if bool(x['reports']['open']) == (q['reported'] == 'true')]
        van, tot = q.get('since') or _t(7 * 86400), q.get('until') or _t()   # beide mogen weg: dan de laatste 7 dagen
        if (datetime.fromisoformat(tot.replace('Z', '+00:00')) - datetime.fromisoformat(van.replace('Z', '+00:00'))).total_seconds() > 90 * 86400:
            raise Fout(400, 'VALIDATION_ERROR', 'The window may not exceed 90 days.')
        ms = [x for x in ms if van <= x['received_at'] <= tot]
        if q.get('detail') == 'true':
            ms = [{**x, 'links': [{'url': 'https://login-voorbeeld.example/verify', 'domain': 'login-voorbeeld.example'}], 'total_links': 1,
                   'attachments': [{'filename': 'factuur.pdf.html', 'content_type': 'text/html', 'size': 18200, 'sha256': 'ab12' * 16}] if x['has_attachments'] else [],
                   'reply_to': [{'email': 'betaling@voorbeeld.example'}], 'cc': [], 'sender_ip': '192.0.2.44', 'sender_country_name': 'Rusland', 'helo': 'mail.voorbeeld.example',
                   'envelope_from': x['sender']['email'], 'known_external_sender': False, 'origin': 'external',
                   'provider_signals': {'google_spam': None, 'google_phish': None, 'microsoft_scl': 5}} for x in ms]
        return self._blad(ms, q, 'messages', 100)

    # ------------------------------------------------------------ gemelde e-mails
    def _gemeld(self, tid, q):
        self._mag('reported_mail', 'read')
        self._q(q, 'limit', 'cursor', 'created_since', 'created_until', 'updated_since', 'severity', 'rfc822_message_id')
        if not q.get('cursor'):
            k = json.dumps([tid, sorted(q.items())])
            over = 60 - (time.time() - self._gezien.get(k, 0))
            if over > 0 and not q.get('rfc822_message_id'):
                raise Fout(429, 'POLLED_TOO_SOON', 'This key read this same first page less than 60 seconds ago.', retry=int(over) + 1)
            self._gezien[k] = time.time()
        rs = [x for x in self.recs.values() if not tid or tid.startswith('$') or x['team_id'] == tid]
        if q.get('updated_since'):
            rs = [x for x in rs if x['updated_at'] >= q['updated_since']]
        else:
            rs = [x for x in rs if x['status'] != 'closed' and x['created_at'] >= (q.get('created_since') or _t(7 * 86400))]
        if q.get('created_until'):
            rs = [x for x in rs if x['created_at'] <= q['created_until']]
        if q.get('severity'):
            rs = [x for x in rs if x['severity'] == q['severity']]
        return self._blad(json.loads(json.dumps(rs)), q, 'records', 100, {'poll_from': _t(60)})

    def _sluit(self, x, verdict, item=None):
        n = [0, 0, 0]
        for it in x['items']:
            if it['status'] != 'open' or (item and it['id'] != item):
                continue
            it['status'] = 'resolved'
            n[0] += 1
            for rp in it['reports']:
                if rp['status'] == 'open' and verdict:
                    rp['status'] = 'confirmed' if rp['label'] == verdict else 'rejected'
                    n[1 if rp['status'] == 'confirmed' else 2] += 1
        dicht = all(i['status'] != 'open' for i in x['items'])
        x['updated_at'] = _t()
        if dicht:
            x.update(status='closed', resolution='resolved' if verdict else 'no_action')
        return n, dicht

    def _bulk(self, oordeel, body):
        self._body(body, {'targets', 'verdict'} if oordeel else {'targets'}, {'targets', 'verdict'} if oordeel else {'targets'})
        if oordeel and body['verdict'] not in ('safe', 'spam', 'phish') or not 1 <= len(body['targets']) <= 200:
            raise Fout(400, 'VALIDATION_ERROR', 'Request failed schema validation.')
        uit = []
        for t in body['targets']:
            x = self.recs.get(t['record_id'])
            if not x:
                uit.append({'record_id': t['record_id'], 'result': 'denied', 'reason': 'not-found'})
            elif x['status'] == 'closed':
                uit.append({'record_id': x['id'], 'result': 'ok', 'reason': 'already-resolved', 'record_closed': True})
            else:
                _, dicht = self._sluit(x, body.get('verdict'))
                uit.append({'record_id': x['id'], 'result': 'ok', 'reason': None, 'record_closed': dicht})
        return {'summary': {'requested': len(uit), 'ok': sum(x['result'] == 'ok' for x in uit), 'denied': sum(x['result'] == 'denied' for x in uit), 'errors': 0}, 'results': uit}

    @staticmethod
    def _body(body, mag, moet=()):
        if not isinstance(body, dict):
            raise Fout(400, 'INVALID_REQUEST_BODY', 'Invalid request body')
        if set(body) - set(mag):
            raise Fout(400, 'VALIDATION_ERROR', f"Unknown field(s): {', '.join(sorted(set(body) - set(mag)))}")
        if set(moet) - set(body):
            raise Fout(400, 'VALIDATION_ERROR', f"Missing field(s): {', '.join(sorted(set(moet) - set(body)))}")

    def _acties(self, x, it):
        afz = it['sender']
        rijen = [('blok-afzender', 'block', 'blocked_sender', {'from_email': afz, 'from_domain': None, 'sender_ip': None}, False),
                 ('blok-domein', 'block', 'blocked_sender', {'from_email': None, 'from_domain': afz.split('@')[1], 'sender_ip': None}, False),
                 ('sta-toe', 'allow', 'first_time_sender', {'sender': afz}, False), ('sta-alles-toe', 'allow', '*', {'sender': afz}, True)]
        uit = []
        for a, lijst, soort, crit, priv in rijen:
            best = next((r for r in self.regels[lijst] if r['team_id'] == x['team_id'] and r['result_type'] == soort and all(r.get(k) == v for k, v in crit.items())), None)
            uit.append({'action_id': a, 'list': lijst, 'result_type': soort, 'description': f'{lijst} {soort}', 'criteria': crit, 'privileged': priv, 'already_exists': bool(best),
                        **({'existing_entry': {'id': best['id'], 'added_by': 'servicedesk@voorbeeld.nl'}} if best else {})})
        return uit

    def _record(self, m, tid, d, q, body):
        rid, _, werk = d[0].partition(':')
        x = self.recs.get(rid)
        if m == 'GET' and len(d) == 1:
            self._mag('reported_mail', 'read')
        else:
            self._mag('reported_mail', 'execute')
        if not x or (x['team_id'] != tid and not tid.startswith('$')):
            raise Fout(404, 'NOT_FOUND', 'Record not found.')
        kopie = lambda: json.loads(json.dumps(x))  # noqa: E731
        if len(d) == 1 and m == 'GET':
            return kopie()
        if len(d) == 1 and werk == 'remediate':
            self._body(body, {'verdict'}, {'verdict'})
            if x['status'] == 'closed':
                raise Fout(409, 'CONFLICT', 'This record is already closed.')
            n, _d = self._sluit(x, body['verdict'])
            return {'items_resolved': n[0], 'reports_confirmed': n[1], 'reports_rejected': n[2], 'record': kopie()}
        iid, _, iwerk = d[2].partition(':')
        it = next((i for i in x['items'] if i['id'] == iid), None)
        if not it:
            raise Fout(404, 'NOT_FOUND', 'Item not found.')
        if iwerk == 'remediate':
            self._body(body, {'verdict'}, {'verdict'})
            if it['status'] != 'open':
                raise Fout(409, 'CONFLICT', 'This item is already resolved.')
            n, dicht = self._sluit(x, body['verdict'], iid)
            return {'items_resolved': n[0], 'reports_confirmed': n[1], 'reports_rejected': n[2], 'record_closed': dicht, 'record': kopie()}
        if d[3:] == ['actions'] and m == 'GET':
            return {'actions': self._acties(x, it)}
        if d[3:] == ['actions:apply']:
            self._body(body, {'action_id'}, {'action_id'})
            a = next((a for a in self._acties(x, it) if a['action_id'] == body['action_id']), None)
            if not a:
                raise Fout(404, 'NOT_FOUND', 'No current option matches this action_id.')
            self._mag(f"{a['list']}_list", 'create')
            if a['privileged']:
                self._mag('allow_list', 'execute')
            if a['already_exists']:
                raise Fout(409, 'CONFLICT', 'An equivalent rule is already active.')
            r = self._regel(a['list'], x['team_id'], {'result_type': a['result_type'], **a['criteria']})
            self.regels[a['list']].append(r)
            return {'list': a['list'], 'entry_id': r['id']}
        if d[3] == 'reports':
            nr, _, rw = d[4].partition(':')
            rp = next((r for r in it['reports'] if str(r['id']) == nr), None)
            if not rp:
                raise Fout(404, 'NOT_FOUND', 'Report not found.')
            self._body(body, {'status'}, {'status'})
            if rw != 'review' or body['status'] not in ('confirmed', 'rejected'):
                raise Fout(400, 'VALIDATION_ERROR', 'status must be confirmed or rejected')
            if rp['status'] != 'open':
                raise Fout(409, 'CONFLICT', 'This report was already reviewed.')
            rp['status'] = body['status']
            x['updated_at'] = _t()
            return kopie()
        raise Fout(404, 'NOT_FOUND', 'Not found')

    # ------------------------------------------------------------ allow/block
    def _lijst(self, soort, tid, q):
        self._mag(f'{soort}_list', 'read')
        self._q(q, 'limit', 'cursor', 'result_type', 'user_email', 'enabled', *(['sender', 'domain'] if soort == 'allow' else BLOK), *(['inherited'] if tid else []))
        uit = []
        for x in self.regels[soort]:
            if not tid or x['team_id'] == tid:
                uit.append(x)
            elif x['team_id'].startswith('$'):
                uit.append({**x, 'inherited': True})
        return self._blad(uit, q, f'{soort}_list')

    def _keur(self, soort, tid, body):
        s = SOORTEN.get(body.get('result_type'))
        if not s or soort not in s[1]:
            raise Fout(400, 'VALIDATION_ERROR', 'Unknown result_type for this list')
        velden = s[3] if soort == 'allow' else s[4]
        if not velden:
            raise Fout(400, 'DETECTION_DERIVED', 'This result_type can only be created from a detection.')
        self._body(body, BASISREGEL | set(velden) | ({'include_subdomains', 'if_authenticated'} if soort == 'allow' else {'if_unauthenticated'}), {'result_type'})
        crit = {k: body[k] for k in velden if body.get(k)}
        if not crit:
            raise Fout(400, 'VALIDATION_ERROR', 'A criterion is required')
        for k, v in crit.items():
            if k in ('from_email', 'email_address') and not _MAIL.fullmatch(v) or k.endswith('domain') and not _DOM.fullmatch(v) \
                    or k == 'sender' and not (_MAIL.fullmatch(v) or _DOM.fullmatch(v)) or k == 'sender_ip' and not re.fullmatch(r'[\d.]+|[0-9a-f:]+', v):
                raise Fout(400, 'VALIDATION_ERROR', f'{k} is not valid')
        if body.get('user_email') and tid.startswith('$'):
            raise Fout(422, 'VALIDATION_ERROR', 'A mailbox rule cannot be created on an organization node.')
        return velden

    def _dubbel(self, soort, tid, x, velden, behalve=None):
        return next((r for r in self.regels[soort] if r['id'] != behalve and r['team_id'] == tid and r['result_type'] == x['result_type']
                     and (r.get('user_email') or None) == (x.get('user_email') or None) and all((r.get(k) or None) == (x.get(k) or None) for k in velden)), None)

    def _lijst_schrijf(self, m, soort, tid, eid, batch, body):
        ns = f'{soort}_list'
        self._mag(ns, {'POST': 'create', 'PATCH': 'modify', 'DELETE': 'delete'}.get(m, 'read'))
        if m == 'POST':
            rijen = body.get('entries') if batch else [body]
            if batch:
                self._body(body, {'entries'}, {'entries'})
            uit = {'team_id': tid, 'created': [], 'conflicts': [], 'errors': []}
            gekeurd = [self._keur(soort, tid, r) for r in rijen]
            for i, r in enumerate(rijen):
                if r['result_type'] == '*' and 'execute' not in self.perm.get(ns, []):
                    if not batch:
                        self._mag(ns, 'execute')
                    uit['errors'].append({**r, 'index': i, 'reason': 'Missing permission: allow_list.execute'})
                    continue
                best = self._dubbel(soort, tid, r, gekeurd[i])
                if best:
                    if not batch:
                        raise Fout(409, 'CONFLICT', 'A rule for this criterion and scope already exists.', {'conflicting_entry_id': best['id']})
                    uit['conflicts'].append({**r, 'index': i, 'reason': 'already exists'})
                    continue
                x = self._regel(soort, tid, r)
                self.regels[soort].append(x)
                if not batch:
                    return x
                uit['created'].append({**x, 'index': i})
            uit['summary'] = {'requested': len(rijen), **{k: len(uit[k]) for k in ('created', 'conflicts', 'errors')}}
            return uit
        x = next((r for r in self.regels[soort] if r['id'] == eid and r['team_id'] == tid), None)
        if not x:
            raise Fout(404, 'NOT_FOUND', 'Rule not found.')
        if m == 'DELETE':
            self.regels[soort].remove(x)
            return None
        if SOORTEN[x['result_type']][3 if soort == 'allow' else 4] is None:
            raise Fout(422, 'READ_ONLY_ENTRY', 'This entry is read-only.')
        if 'enabled' in body and not isinstance(body['enabled'], bool):
            raise Fout(400, 'VALIDATION_ERROR', 'enabled must be true or false')
        nieuw = {**x, **body}
        alleen = {k: v for k, v in {**nieuw, 'result_type': x['result_type']}.items() if v not in (None, False) and k in
                  BASISREGEL | set(SOORTEN[x['result_type']][3 if soort == 'allow' else 4]) | {'include_subdomains', 'if_authenticated', 'if_unauthenticated'}}
        if 'result_type' in body:
            raise Fout(400, 'VALIDATION_ERROR', 'result_type is immutable')
        velden = self._keur(soort, tid, alleen)
        if set(body) - set(velden) - BASISREGEL - {'include_subdomains', 'if_authenticated', 'if_unauthenticated'}:
            raise Fout(400, 'VALIDATION_ERROR', 'Unknown field')
        gevuld = {k for k in velden if x.get(k)}
        if soort == 'allow' and set(body) & set(velden) and gevuld - set(body):
            raise Fout(400, 'VALIDATION_ERROR', 'Send the whole criterion')
        best = self._dubbel(soort, tid, nieuw, velden, eid)
        if best:
            raise Fout(409, 'CONFLICT', 'The resulting rule already exists.', {'conflicting_entry_id': best['id']})
        x.update(body, updated_at=_t())
        return x

    # ------------------------------------------------------------ vips en beheerders
    def _vips(self, m, tid, eid, batch, q, body):
        self._mag('vip_list', {'GET': 'read', 'POST': 'create', 'PATCH': 'modify', 'DELETE': 'delete'}[m])
        if m == 'GET':
            self._q(q, 'limit', 'cursor', 'email')
            return self._blad([v for v in self.vips if v['team_id'] == tid], q, 'vips')
        self._team(tid, org=False)
        velden = {'first_name', 'last_name', 'email'}
        zelfde = lambda a, b: all(str(a[k]).lower() == str(b[k]).lower() for k in velden)  # noqa: E731
        if m == 'POST':
            rijen = body.get('vips') if batch else [body]
            if not rijen:
                raise Fout(400, 'VALIDATION_ERROR', 'vips is required')
            for r in rijen:
                self._body(r, velden, velden)
                if not _MAIL.fullmatch(r['email']) or not r['first_name'] or not r['last_name']:
                    raise Fout(400, 'VALIDATION_ERROR', 'email is not valid')
            uit = {'team_id': tid, 'created': [], 'conflicts': [], 'errors': []}
            for i, r in enumerate(rijen):
                best = next((v for v in self.vips if v['team_id'] == tid and zelfde(v, r)), None)
                if best:
                    if not batch:
                        raise Fout(409, 'CONFLICT', 'A VIP with this name and email already exists on this team.', {'conflicting_entry_id': best['id']})
                    uit['conflicts'].append({**r, 'index': i, 'reason': 'exists'})
                    continue
                v = {'id': self._id(), 'team_id': tid, **r, 'updated_at': _t(), 'updated_by': None}
                self.vips.append(v)
                if not batch:
                    return v
                uit['created'].append({**v, 'index': i})
            uit['summary'] = {'requested': len(rijen), **{k: len(uit[k]) for k in ('created', 'conflicts', 'errors')}}
            return uit
        v = next((v for v in self.vips if v['id'] == eid and v['team_id'] == tid), None)
        if not v:
            raise Fout(404, 'NOT_FOUND', 'VIP not found.')
        if m == 'DELETE':
            self.vips.remove(v)
            return None
        self._body(body, velden)
        if any(w is not v and w['team_id'] == tid and zelfde(w, {**v, **body}) for w in self.vips):
            raise Fout(409, 'CONFLICT', 'A VIP with this name and email already exists on this team.')
        v.update(body, updated_at=_t())
        return v

    def _admins(self, m, tid, mail, q, body):
        self._mag('admins', {'GET': 'read', 'POST': 'create', 'PATCH': 'modify', 'DELETE': 'delete'}[m])
        if m == 'GET':
            self._q(q, 'limit', 'cursor', 'inherited')
            return self._blad(self._beheerders(lambda a: a['team'] == tid or (a['team'].startswith('$') and q.get('inherited') != 'false')), q, 'admins')
        rollen = ('viewer', 'analyst', 'policy_admin', 'super_admin')
        if m == 'POST':
            self._body(body, {'principal', 'roles'}, {'principal', 'roles'})
            mail = body['principal'].get('email') or ''
            if body['principal'].get('type') != 'email' or not _MAIL.fullmatch(mail):
                raise Fout(400, 'VALIDATION_ERROR', 'Only email principals can be written')
        x = next((a for a in self.admins if a['team'] == tid and a['email'] == mail), None)
        rol = (body or {}).get('roles') or []
        if m != 'DELETE' and (len(rol) != 1 or rol[0] not in rollen):
            raise Fout(400, 'VALIDATION_ERROR', 'roles must hold exactly one role')
        if tid == '$org1' and 'super_admin' in ([x['role']] if x else []) + rol:
            raise Fout(403, 'ROLE_NOT_GRANTABLE', 'super_admin cannot be granted or revoked at the scope root.')
        if m == 'POST':
            if x:
                raise Fout(409, 'CONFLICT', 'This email is already an admin at this team. Use PATCH to change the role.')
            self.admins.append({'email': mail, 'team': tid, 'role': rol[0]})
            return {'principal': body['principal'], 'scope_grants': [{'team_id': tid, 'roles': rol}]}
        if not x:
            raise Fout(404, 'NOT_FOUND', 'No direct grant on this team.')
        if m == 'DELETE':
            self.admins.remove(x)
            return None
        x['role'] = rol[0]
        return {'principal': {'type': 'email', 'email': mail}, 'scope_grants': [{'team_id': tid, 'roles': rol}]}
