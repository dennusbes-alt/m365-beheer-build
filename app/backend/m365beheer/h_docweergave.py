"""Documenten uit IT Glue netjes tonen in de app (v2.65): veilige HTML (alleen opmaak, geen scripts/stijlen), IT Glue Documents
met secties (Document::Heading / Text / Step / Gallery) en flexible assets per veld. Ook terug van HTML naar eenvoudige
opmaak (# koppen, - opsommingen) om te bewerken.
"""
from __future__ import annotations

import ast
import html
import re
from html.parser import HTMLParser

TOEGESTAAN = {'p', 'br', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'li', 'b', 'strong', 'i', 'em', 'u', 's', 'a', 'table', 'thead', 'tbody',
              'tfoot', 'tr', 'th', 'td', 'pre', 'code', 'blockquote', 'hr', 'span', 'div', 'sub', 'sup', 'dl', 'dt', 'dd', 'caption'}
LEEG = {'br', 'hr'}
WEG_MET_INHOUD = {'script', 'style', 'head', 'title', 'iframe', 'object', 'embed', 'svg', 'math', 'noscript', 'template', 'form', 'button', 'select', 'textarea'}


class _Schoon(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.uit: list[str] = []
        self.open: list[str] = []
        self.weg = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in WEG_MET_INHOUD:
            self.weg += 1
            return
        if self.weg:
            return
        if tag == 'img':
            alt = dict(attrs).get('alt') or ''
            self.uit.append(f'<span class="dc-afb">[afbeelding{": " + html.escape(alt) if alt else ""} - zie IT Glue]</span>')
            return
        if tag not in TOEGESTAAN:
            return
        extra = ''
        a = dict(attrs)
        if tag == 'a':
            href = str(a.get('href') or '').strip()
            if re.match(r'^(https?:|mailto:)', href, re.I):
                extra = f' href="{html.escape(href, quote=True)}" target="_blank" rel="noopener noreferrer"'
        if tag in ('td', 'th'):
            for k in ('colspan', 'rowspan'):
                if str(a.get(k) or '').isdigit():
                    extra += f' {k}="{a[k]}"'
        self.uit.append(f'<{tag}{extra}>')
        if tag not in LEEG:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag.lower() in TOEGESTAAN and tag.lower() not in LEEG and self.open and self.open[-1] == tag.lower():
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in WEG_MET_INHOUD:
            self.weg = max(0, self.weg - 1)
            return
        if self.weg or tag not in TOEGESTAAN or tag in LEEG or tag not in self.open:
            return
        while self.open:
            t = self.open.pop()
            self.uit.append(f'</{t}>')
            if t == tag:
                break

    def handle_data(self, data):
        if not self.weg:
            self.uit.append(html.escape(data, quote=False))

    def klaar(self) -> str:
        while self.open:
            self.uit.append(f'</{self.open.pop()}>')
        return ''.join(self.uit)


def veilig(s) -> str:
    """HTML uit IT Glue opschonen; platte tekst krijgt alinea's/regeleinden."""
    s = str(s or '')
    if not re.search(r'<[a-zA-Z/][^>]*>', s):
        s = '<p>' + html.escape(s).replace('\n\n', '</p><p>').replace('\n', '<br>') + '</p>' if s.strip() else ''
        return s
    p = _Schoon()
    try:
        p.feed(s)
        p.close()
    except Exception:  # noqa: BLE001
        return '<p>' + html.escape(re.sub(r'<[^>]+>', ' ', s)) + '</p>'
    uit = p.klaar()
    # afvinklijsten (☐ / ☑ aan het begin van een regel) als echte vinkjes
    uit = re.sub(r'<li>\s*(☑|&#9745;)\s*', '<li class="dc-vink ok">', uit)
    uit = re.sub(r'<li>\s*(☐|&#9744;)\s*', '<li class="dc-vink">', uit)
    uit = re.sub(r'(<p>\s*(&nbsp;|\s)*</p>)+', '', uit)
    return uit


def _sectie_lijst(content):
    """Inhoud van een IT Glue Document: HTML-tekst, of een lijst secties (soms als Python-tekst opgeslagen)."""
    if isinstance(content, str) and content.strip().startswith('[{') and ("'resource" in content or '"resource' in content):
        try:
            content = ast.literal_eval(content)
        except (ValueError, SyntaxError):
            try:
                import json
                content = json.loads(content)
            except ValueError:
                pass
    return content


def document_html(content) -> str:
    """Secties van een IT Glue Document (Heading, Text, Step, Gallery) samenvoegen tot één leesbaar document."""
    content = _sectie_lijst(content)
    if not isinstance(content, list):
        return veilig(content)
    delen, stap = [], 0
    for s in sorted([x for x in content if isinstance(x, dict)], key=lambda x: (x.get('sort') or 0)):
        at = s.get('attributes') if isinstance(s.get('attributes'), dict) else s
        soort = str(at.get('resource_type') or at.get('resource-type') or at.get('type') or '')
        res = at.get('resource') if isinstance(at.get('resource'), dict) else at
        inhoud = res.get('rendered_content') or res.get('rendered-content') or res.get('content') or ''
        if 'Heading' in soort:
            n = min(4, max(2, int(res.get('level') or 2)))
            delen.append(f'<h{n}>{html.escape(re.sub(r"<[^>]+>", "", str(inhoud)).strip())}</h{n}>')
        elif 'Step' in soort:
            stap += 1
            delen.append(f'<div class="dc-stap"><b>Stap {stap}</b>{veilig(inhoud)}</div>')
        elif 'Gallery' in soort:
            delen.append('<p class="dc-afb">[afbeelding(en) - zie IT Glue]</p>')
        elif str(inhoud).strip():
            delen.append(veilig(inhoud))
    return ''.join(delen)


def tekst(h: str) -> str:
    """Platte tekst (voor zoeken en de korte inhoud in de lijst)."""
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', re.sub(r'</(p|li|h\d|tr|div)>', '\n', str(h or ''))))).strip()


def naar_opmaak(h: str) -> str:
    """HTML terug naar eenvoudige opmaak (# kop, - opsomming, 1. genummerd) om te bewerken."""
    s = str(h or '')
    s = re.sub(r'<h([1-6])[^>]*>(.*?)</h\1>', lambda m: '\n' + '#' * max(1, min(3, int(m.group(1)) - 1)) + ' ' + m.group(2) + '\n', s, flags=re.S | re.I)

    def lijst(m):
        geteld = m.group(1).lower() == 'ol'
        items = re.findall(r'<li[^>]*>(.*?)</li>', m.group(2), flags=re.S | re.I)
        return '\n' + '\n'.join(f"{f'{i + 1}.' if geteld else '-'} {x.strip()}" for i, x in enumerate(items)) + '\n'
    s = re.sub(r'<(ul|ol)[^>]*>(.*?)</\1>', lijst, s, flags=re.S | re.I)
    s = re.sub(r'<br\s*/?>', '\n', s, flags=re.I)
    s = re.sub(r'</(p|div|tr)>', '\n', s, flags=re.I)
    s = re.sub(r'</t[dh]>', ' | ', s, flags=re.I)
    s = html.unescape(re.sub(r'<[^>]+>', '', s)).replace('\xa0', ' ')
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(r.rstrip() for r in s.splitlines())).strip()
