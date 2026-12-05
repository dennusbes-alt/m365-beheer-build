"""Contractdocumenten (h_contractdocs_tekst) als PDF (huisstijl Justdata, om te tekenen) en als Word-bestand (.docx, om te bewerken).

Het Word-bestand wordt zelf opgebouwd (Office Open XML in een zip), zonder extra bibliotheek: koppen, alinea's, opsommingen,
tabellen met kopregel, pagina-einden, handtekeningblok en een voettekst met paginanummer."""
from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

from .h_rapport import BLAUW, CYAAN, GRIJS, LEI, MAP, NAVY

LICHT = (244, 247, 250)
RAND = (205, 215, 225)


# ---------------------------------------------------------------- PDF
ANKER = ('jdteken1justdata', 'jdteken2klant')
PARAAF = {'justdata': 'jdparaaf1justdata', 'klant': 'jdparaaf2klant'}   # onzichtbare ankers in de parafeervakjes onderaan elke pagina (Signify, v2.103.6)   # onzichtbare ankers (wit, 1 pt) boven de handtekeninglijn: Signify plaatst daar het veld


PARAAF_STANDAARD = ('justdata', 'klant')


def maak_pdf(doc: dict, j: dict, anker: bool = False, paraaf: tuple | None = None) -> bytes:
    """paraaf = wie op elke pagina parafeert ('justdata', 'klant'): vakjes rechtsonder met een onzichtbaar anker voor Signify.
    v2.104.13: altijd parafeervakjes (standaard Justdata en klant) op elke pagina behalve de laatste: daar staat de handtekening.
    De offerte heeft een eigen opmaak (h_offerte_pdf)."""
    if paraaf is None:
        paraaf = PARAAF_STANDAARD
    if doc.get('offerte'):
        from .h_offerte_pdf import maak_offerte_pdf
        return maak_offerte_pdf(doc, j, anker, paraaf)
    from fpdf import FPDF
    from fpdf.fonts import FontFace

    kop = f"{j.get('naam') or 'Justdata B.V.'}  |  {doc['kop']}"

    class Pdf(FPDF):
        def header(self):
            if self.page_no() == 1:
                return
            self.set_y(9)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(0, 5, kop)
            self.set_draw_color(*RAND)
            self.line(20, 15, 190, 15)
            self.set_y(20)

        def footer(self):
            if paraaf and not getattr(self, 'laatste', False):   # parafeervakjes rechtsonder, boven de voetregel (niet op de handtekeningpagina)
                bw, bh, y0 = 32, 12, self.h - 31
                for i, wie in enumerate(reversed(paraaf)):
                    x0 = 190 - bw - i * (bw + 4)
                    self.set_draw_color(*RAND)
                    self.rect(x0, y0, bw, bh)
                    self.set_font('Lato', '', 1)
                    self.set_text_color(255, 255, 255)
                    self.set_xy(x0 + 1, y0 + 1)
                    self.cell(20, 1, PARAAF[wie])
                    self.set_font('Lato', '', 7)
                    self.set_text_color(*GRIJS)
                    self.set_xy(x0, y0 + bh + 0.5)
                    self.cell(bw, 3.5, 'Paraaf ' + ('Justdata' if wie == 'justdata' else 'klant'), align='C')
            self.set_y(-13)
            self.set_font('Lato', '', 8)
            self.set_text_color(*GRIJS)
            self.cell(85, 6, doc['titel'])
            self.cell(85, 6, f'Pagina {self.page_no()} van {{nb}}', align='R')

    p = Pdf(format='A4')
    p.set_auto_page_break(True, margin=36 if paraaf else 18)
    p.set_margins(20, 20, 20)
    for stijl, bestand in (('', 'Regular'), ('B', 'Bold'), ('I', 'Regular'), ('BI', 'Bold')):
        p.add_font('Lato', stijl, str(MAP / f'Lato-{bestand}.ttf'))
    p.add_font('LatoBlack', '', str(MAP / 'Lato-Black.ttf'))
    p.alias_nb_pages()
    p.add_page()
    B = p.epw

    def ruimte(nodig: float) -> None:
        if p.get_y() + nodig > p.h - 20:
            p.add_page()

    for blok in doc['blokken']:
        soort = blok[0]
        if soort == 'titel':
            _, titel, sub, intro = blok
            p.image(str(MAP / 'logo.png'), x=20, y=14, h=12)
            p.set_y(36)
            p.set_font('LatoBlack', '', 22)
            p.set_text_color(*NAVY)
            p.multi_cell(B, 10, titel, new_x='LMARGIN', new_y='NEXT')
            if sub:
                p.set_font('Lato', '', 11)
                p.set_text_color(*BLAUW)
                p.multi_cell(B, 6, sub, new_x='LMARGIN', new_y='NEXT')
            p.set_draw_color(*CYAAN)
            p.set_line_width(0.8)
            p.line(20, p.get_y() + 3, 60, p.get_y() + 3)
            p.set_line_width(0.2)
            p.ln(8)
            if intro:
                p.set_font('Lato', '', 10)
                p.set_text_color(*LEI)
                p.multi_cell(B, 5.4, intro, new_x='LMARGIN', new_y='NEXT')
                p.ln(3)
        elif soort == 'h1':
            ruimte(30)
            p.ln(3)
            p.set_font('LatoBlack', '', 14)
            p.set_text_color(*NAVY)
            p.multi_cell(B, 8, blok[1], new_x='LMARGIN', new_y='NEXT')
            p.ln(1)
        elif soort == 'h2':
            ruimte(22)
            p.ln(2)
            p.set_font('Lato', 'B', 10.5)
            p.set_text_color(*BLAUW)
            p.multi_cell(B, 6, blok[1], new_x='LMARGIN', new_y='NEXT')
        elif soort == 'p':
            p.set_font('Lato', '', 9.6)
            p.set_text_color(*LEI)
            p.multi_cell(B, 5, blok[1], new_x='LMARGIN', new_y='NEXT')
            p.ln(1.6)
        elif soort == 'klein':
            p.set_font('Lato', '', 8.2)
            p.set_text_color(*GRIJS)
            p.multi_cell(B, 4.2, blok[1], new_x='LMARGIN', new_y='NEXT')
            p.ln(1.5)
        elif soort == 'lijst':
            p.set_font('Lato', '', 9.6)
            p.set_text_color(*LEI)
            for item in blok[1]:
                p.set_x(26)
                p.multi_cell(B - 6, 5, item, new_x='LMARGIN', new_y='NEXT')
            p.ln(1.6)
        elif soort == 'tabel':
            _, koppen, rijen, breedtes = blok
            ruimte(20)
            p.set_font('Lato', '', 8.8)
            p.set_text_color(*LEI)
            p.set_draw_color(*RAND)
            totaal = sum(breedtes)
            with p.table(col_widths=tuple(B * w / totaal for w in breedtes), text_align='LEFT', line_height=4.5, padding=1.6,
                         headings_style=FontFace(family='Lato', emphasis='B', size_pt=8.8, color=(255, 255, 255), fill_color=NAVY),
                         cell_fill_color=LICHT, cell_fill_mode='ROWS', borders_layout='HORIZONTAL_LINES', repeat_headings=1) as t:
                r = t.row()
                for kop_ in koppen:
                    r.cell(kop_)
                for rij in rijen:
                    r = t.row()
                    for cel in rij:
                        r.cell(str(cel or ''))
            p.ln(3)
        elif soort == 'teken':
            _, links, rechts = blok
            ruimte(62)
            p.ln(3)
            y = p.get_y()
            for n, x in enumerate((links, rechts)):
                x0 = 20 + n * (B / 2 + 5)
                w = B / 2 - 5
                p.set_xy(x0, y)
                p.set_font('Lato', 'B', 10)
                p.set_text_color(*NAVY)
                p.multi_cell(w, 6, x['voor'], new_x='LEFT', new_y='NEXT')
                p.set_font('Lato', '', 9.4)
                p.set_text_color(*LEI)
                for label, waarde in (('Naam', x['naam']), (x.get('functieLabel') or 'Functie', x['functie']), ('Plaats en datum', x['plaats'])):
                    p.multi_cell(w, 5.6, f'{label}: {waarde}', new_x='LEFT', new_y='NEXT')
                if anker:   # links = Justdata, rechts = de klant (zie _teken); wit en piepklein, wel vindbaar als tekst
                    p.set_font('Lato', '', 1)
                    p.set_text_color(255, 255, 255)
                    p.set_xy(x0, p.get_y() + 1)
                    p.cell(20, 1, ANKER[n])
                    p.set_xy(x0, p.get_y() - 1)
                p.ln(16)
                p.set_x(x0)
                p.set_draw_color(*LEI)
                p.line(x0, p.get_y(), x0 + w - 8, p.get_y())
                p.set_font('Lato', '', 8)
                p.set_text_color(*GRIJS)
                p.cell(w, 5, 'Handtekening')
            p.set_xy(20, y + 58)
        elif soort == 'pagina':
            p.add_page()
    p.laatste = True   # de voettekst van de laatste pagina wordt pas bij output() getekend
    return bytes(p.output())


# ---------------------------------------------------------------- Word (.docx)
def _r(tekst: str, vet: bool = False, kleur: str | None = None, grootte: int | None = None) -> str:
    eig = ''
    if vet:
        eig += '<w:b/>'
    if kleur:
        eig += f'<w:color w:val="{kleur}"/>'
    if grootte:
        eig += f'<w:sz w:val="{grootte}"/><w:szCs w:val="{grootte}"/>'
    delen = str(tekst).split('\n')
    runs = []
    for n, d in enumerate(delen):
        br = '<w:br/>' if n else ''
        runs.append(f'<w:r>{f"<w:rPr>{eig}</w:rPr>" if eig else ""}{br}<w:t xml:space="preserve">{escape(d)}</w:t></w:r>')
    return ''.join(runs)


def _p(tekst: str = '', stijl: str | None = None, vet: bool = False, kleur: str | None = None, grootte: int | None = None,
       inspring: int = 0, na: int | None = None, pagina_voor: bool = False) -> str:
    pp = ''
    if stijl:
        pp += f'<w:pStyle w:val="{stijl}"/>'
    if pagina_voor:
        pp += '<w:pageBreakBefore/>'
    if na is not None:
        pp += f'<w:spacing w:after="{na}"/>'
    if inspring:
        pp += f'<w:ind w:left="{inspring}"/>'
    return f'<w:p>{f"<w:pPr>{pp}</w:pPr>" if pp else ""}{_r(tekst, vet, kleur, grootte) if tekst else ""}</w:p>'


def _hex(c: tuple) -> str:
    return '%02X%02X%02X' % c


def _tabel(koppen: list, rijen: list, breedtes: list) -> str:
    totaal = sum(breedtes)
    tw = [int(9638 * w / totaal) for w in breedtes]   # A4 met 2 cm marges = 9638 twips
    grid = ''.join(f'<w:gridCol w:w="{w}"/>' for w in tw)
    rand = f'<w:top w:val="single" w:sz="4" w:color="{_hex(RAND)}"/><w:bottom w:val="single" w:sz="4" w:color="{_hex(RAND)}"/>' \
           f'<w:insideH w:val="single" w:sz="4" w:color="{_hex(RAND)}"/>'

    def cel(t, w, kop=False, arcering=None):
        sh = f'<w:shd w:val="clear" w:color="auto" w:fill="{arcering}"/>' if arcering else ''
        return (f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>{sh}</w:tcPr>'
                + _p(str(t or ''), vet=kop, kleur='FFFFFF' if kop else None, grootte=18, na=40) + '</w:tc>')
    uit = [f'<w:tbl><w:tblPr><w:tblW w:w="9638" w:type="dxa"/><w:tblBorders>{rand}</w:tblBorders>'
           '<w:tblCellMar><w:top w:w="50" w:type="dxa"/><w:left w:w="90" w:type="dxa"/><w:bottom w:w="30" w:type="dxa"/><w:right w:w="90" w:type="dxa"/></w:tblCellMar>'
           f'</w:tblPr><w:tblGrid>{grid}</w:tblGrid>']
    uit.append('<w:tr><w:trPr><w:tblHeader/></w:trPr>' + ''.join(cel(k, w, True, _hex(NAVY)) for k, w in zip(koppen, tw)) + '</w:tr>')
    for n, rij in enumerate(rijen):
        uit.append('<w:tr><w:trPr><w:cantSplit/></w:trPr>' + ''.join(cel(c, w, False, _hex(LICHT) if n % 2 == 0 else None) for c, w in zip(rij, tw)) + '</w:tr>')
    uit.append('</w:tbl>')
    return ''.join(uit) + _p(na=60)


def maak_docx(doc: dict, j: dict) -> bytes:
    navy, blauw, lei, grijs = _hex(NAVY), _hex(BLAUW), _hex(LEI), _hex(GRIJS)
    body = []
    volgende_pagina = False
    for blok in doc['blokken']:
        soort = blok[0]
        if soort == 'pagina':
            volgende_pagina = True
            continue
        pv, volgende_pagina = volgende_pagina, False
        if soort == 'titel':
            _, titel, sub, intro = blok
            body.append(_p(titel, 'Title'))
            if sub:
                body.append(_p(sub, kleur=blauw, grootte=22))
            if intro:
                body.append(_p(intro))
        elif soort == 'h1':
            body.append(_p(blok[1], 'Heading1', pagina_voor=pv))
        elif soort == 'h2':
            body.append(_p(blok[1], 'Heading2', pagina_voor=pv))
        elif soort == 'p':
            body.append(_p(blok[1], pagina_voor=pv))
        elif soort == 'klein':
            body.append(_p(blok[1], kleur=grijs, grootte=16))
        elif soort == 'lijst':
            body += [_p(t, inspring=360, na=40) for t in blok[1]]
        elif soort == 'tabel':
            body.append(_tabel(blok[1], blok[2], blok[3]))
        elif soort == 'teken':
            _, links, rechts = blok

            def kolom(x):
                regels = [_p(x['voor'], vet=True, kleur=navy)]
                for label, w in (('Naam', x['naam']), (x.get('functieLabel') or 'Functie', x['functie']), ('Plaats en datum', x['plaats'])):
                    regels.append(_p(f'{label}: {w}', na=40))
                regels += [_p(), _p(), _p('Handtekening: _________________________')]
                return ''.join(regels)
            body.append('<w:tbl><w:tblPr><w:tblW w:w="9638" w:type="dxa"/><w:tblBorders><w:top w:val="nil"/><w:bottom w:val="nil"/>'
                        '<w:insideH w:val="nil"/><w:insideV w:val="nil"/></w:tblBorders></w:tblPr><w:tblGrid><w:gridCol w:w="4819"/><w:gridCol w:w="4819"/></w:tblGrid>'
                        f'<w:tr><w:trPr><w:cantSplit/></w:trPr><w:tc><w:tcPr><w:tcW w:w="4819" w:type="dxa"/></w:tcPr>{kolom(links)}</w:tc>'
                        f'<w:tc><w:tcPr><w:tcW w:w="4819" w:type="dxa"/></w:tcPr>{kolom(rechts)}</w:tc></w:tr></w:tbl>' + _p())
    sect = ('<w:sectPr><w:footerReference w:type="default" r:id="rIdVoet"/><w:pgSz w:w="11906" w:h="16838"/>'
            '<w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>')
    ns = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')
    document = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {ns}><w:body>{"".join(body)}{sect}</w:body></w:document>'
    voet = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr {ns}><w:p><w:pPr><w:tabs><w:tab w:val="right" w:pos="9638"/></w:tabs></w:pPr>'
            f'<w:r><w:rPr><w:color w:val="{grijs}"/><w:sz w:val="16"/></w:rPr><w:t xml:space="preserve">{escape((j.get("naam") or "Justdata B.V.") + "  |  " + doc["kop"])}</w:t></w:r>'
            f'<w:r><w:rPr><w:color w:val="{grijs}"/><w:sz w:val="16"/></w:rPr><w:tab/><w:t xml:space="preserve">Pagina </w:t></w:r>'
            f'<w:r><w:rPr><w:color w:val="{grijs}"/><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="begin"/></w:r>'
            f'<w:r><w:rPr><w:color w:val="{grijs}"/><w:sz w:val="16"/></w:rPr><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
            f'<w:r><w:rPr><w:color w:val="{grijs}"/><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="separate"/></w:r>'
            f'<w:r><w:rPr><w:color w:val="{grijs}"/><w:sz w:val="16"/></w:rPr><w:t>1</w:t></w:r>'
            f'<w:r><w:rPr><w:color w:val="{grijs}"/><w:sz w:val="16"/></w:rPr><w:fldChar w:fldCharType="end"/></w:r></w:p></w:ftr>')
    stijlen = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
               '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Lato" w:hAnsi="Lato" w:eastAsia="Lato" w:cs="Lato"/>'
               f'<w:color w:val="{lei}"/><w:sz w:val="19"/><w:szCs w:val="19"/><w:lang w:val="nl-NL"/></w:rPr></w:rPrDefault>'
               '<w:pPrDefault><w:pPr><w:spacing w:after="100" w:line="264" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
               '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>'
               '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:qFormat/>'
               f'<w:pPr><w:spacing w:after="120"/></w:pPr><w:rPr><w:b/><w:color w:val="{navy}"/><w:sz w:val="44"/><w:szCs w:val="44"/></w:rPr></w:style>'
               '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
               '<w:pPr><w:keepNext/><w:spacing w:before="280" w:after="100"/><w:outlineLvl w:val="0"/></w:pPr>'
               f'<w:rPr><w:b/><w:color w:val="{navy}"/><w:sz w:val="28"/><w:szCs w:val="28"/></w:rPr></w:style>'
               '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>'
               '<w:pPr><w:keepNext/><w:spacing w:before="180" w:after="60"/><w:outlineLvl w:val="1"/></w:pPr>'
               f'<w:rPr><w:b/><w:color w:val="{blauw}"/><w:sz w:val="21"/><w:szCs w:val="21"/></w:rPr></w:style>'
               '</w:styles>')
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
             '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
             '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
             '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
             '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            '</Relationships>')
    docrels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rIdStijl" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
               '<Relationship Id="rIdVoet" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>'
               '</Relationships>')
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>' + escape(doc['bestand']) + '</dc:title>'
            '<dc:creator>' + escape(j.get('naam') or 'Justdata B.V.') + '</dc:creator></cp:coreProperties>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', types)
        z.writestr('_rels/.rels', rels)
        z.writestr('word/document.xml', document)
        z.writestr('word/styles.xml', stijlen)
        z.writestr('word/footer1.xml', voet)
        z.writestr('word/_rels/document.xml.rels', docrels)
        z.writestr('docProps/core.xml', core)
    return buf.getvalue()
