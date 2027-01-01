"""Invullijst voor de klant bij de e-mailhandtekening (v2.170): een verzorgd Excel-bestand met de medewerkers, waarin de klant functie en
telefoonnummers aanvult. Zonder extra bibliotheek: een .xlsx is een zip met XML.

- Naam en e-mailadres staan vast (aan het e-mailadres herkent de app de medewerker); de rest is in te vullen. Lege vakken zijn geel.
- Werkdagen staan er altijd bij: die weet alleen de klant. Staan ze niet in de handtekening, dan is het vak niet geel en mag het leeg blijven.
- Alle vakken zijn tekst: anders laat Excel de eerste 0 van een telefoonnummer weg.
`maak` is een pure functie (test: test_handtekening.py). Inlezen: h_productimport._xlsx_tekst en daarna leesLijst in Handtekening.jsx.
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

LOGO = Path(__file__).parent / 'rapport' / 'logo-wit.png'   # 520 x 125
KOLOM = {'title': ('Functie', 'bijv. Adviseur', 28), 'dept': ('Afdeling', 'bijv. Verkoop', 24),
         'phone': ('Vast nummer', 'bijv. 0320 123456', 22), 'mobile': ('06-nummer', 'bijv. 06 12345678', 22),
         'days': ('Werkdagen', 'bijv. ma, di en do', 26)}
NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006'
KOP = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'

_rand = '<border><left/><right/><top/><bottom style="thin"><color rgb="FFD9E1E8"/></bottom><diagonal/></border>'
_vak = '<border>' + ''.join(f'<{k} style="thin"><color rgb="FFD9E1E8"/></{k}>' for k in ('left', 'right', 'top', 'bottom')) + '<diagonal/></border>'
# 1 blauwe balk, 2 titel, 3 uitleg, 4 kop, 5 naam (vast), 6 e-mail (vast), 7 invulvak
STIJL = (f'{KOP}<styleSheet xmlns="{NS}"><fonts count="5"><font><sz val="11"/><color rgb="FF323841"/><name val="Calibri"/></font>'
         '<font><b/><sz val="18"/><color rgb="FF003F6B"/><name val="Calibri"/></font><font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
         '<font><b/><sz val="11"/><color rgb="FF003F6B"/><name val="Calibri"/></font><font><sz val="10"/><color rgb="FF6B7785"/><name val="Calibri"/></font></fonts>'
         '<fills count="5"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
         + ''.join(f'<fill><patternFill patternType="solid"><fgColor rgb="{k}"/><bgColor indexed="64"/></patternFill></fill>' for k in ('FF1B7EA9', 'FF003F6B', 'FFF7F9FB')) +
         f'</fills><borders count="3"><border><left/><right/><top/><bottom/><diagonal/></border>{_rand}{_vak}</borders>'
         '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="8"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
         '<xf numFmtId="0" fontId="0" fillId="2" borderId="0" xfId="0" applyFill="1"/>'
         '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="bottom" indent="1"/></xf>'
         '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1" indent="1"/></xf>'
         '<xf numFmtId="0" fontId="2" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center" wrapText="1" indent="1"/></xf>'
         '<xf numFmtId="49" fontId="3" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" indent="1"/></xf>'
         '<xf numFmtId="49" fontId="4" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="center" indent="1"/></xf>'
         '<xf numFmtId="49" fontId="0" fillId="0" borderId="2" xfId="0" applyNumberFormat="1" applyBorder="1" applyAlignment="1" applyProtection="1"><alignment vertical="center" wrapText="1" indent="1"/><protection locked="0"/></xf>'
         '</cellXfs><cellStyles count="1"><cellStyle name="Standaard" xfId="0" builtinId="0"/></cellStyles>'
         '<dxfs count="1"><dxf><fill><patternFill patternType="solid"><fgColor rgb="FFFFF3C4"/><bgColor rgb="FFFFF3C4"/></patternFill></fill></dxf></dxfs></styleSheet>')


def _t(w) -> str:
    return escape(re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]', '', str(w or '')))


def maak(klant: str, personen: list[dict], velden: list[str]) -> bytes:
    """Het Excel-bestand. velden = welke gegevens in de handtekening staan (title, dept, phone, mobile); leeg = alle. Werkdagen wordt altijd gevraagd."""
    velden = [k for k in KOLOM if k in velden] or list(KOLOM)
    los = 'days' not in velden   # wel gevraagd, niet verplicht
    velden += ['days'] * los
    koppen = [('Naam', '', 30), ('E-mailadres', '', 36), *((KOLOM[k][0], 'mag leeg blijven, ' + KOLOM[k][1] if los and k == 'days' else KOLOM[k][1], KOLOM[k][2]) for k in velden), ('Opmerking', 'bijv. naam klopt niet', 34)]
    n = len(koppen)
    laatste = 'ABCDEFGHIJ'[n - 1]

    def cel(r, k, s, w=None, klein=''):
        plek = f'{"ABCDEFGHIJ"[k]}{r}'
        if not w:
            return f'<c r="{plek}" s="{s}"/>'
        if klein:
            return (f'<c r="{plek}" s="{s}" t="inlineStr"><is><r><rPr><b/><sz val="11"/><color rgb="FFFFFFFF"/><rFont val="Calibri"/></rPr><t xml:space="preserve">{_t(w)}\n</t></r>'
                    f'<r><rPr><sz val="9"/><color rgb="FFC9DCE8"/><rFont val="Calibri"/></rPr><t>{_t(klein)}</t></r></is></c>')
        return f'<c r="{plek}" s="{s}" t="inlineStr"><is><t xml:space="preserve">{_t(w)}</t></is></c>'

    def rij(r, hoog, cellen):
        return f'<row r="{r}" ht="{hoog}" customHeight="1">{"".join(cellen)}</row>'
    rijen = [rij(1, 48, [cel(1, k, 1) for k in range(n)]), rij(2, 38, [cel(2, 0, 2, 'Gegevens voor de e-mailhandtekening')]),
             rij(3, 50, [cel(3, 0, 3, f'Voor {klant}. Vul de gele vakken in, sla het bestand op en stuur het terug naar Justdata. '
                                      'Heeft iemand geen eigen nummer? Laat het vak dan leeg. Werkdagen komen alleen in de handtekening als u dat wilt. Klopt er iets niet, zet dat dan bij Opmerking.')]),
             rij(4, 36, [cel(4, k, 4, t, x) for k, (t, x, _) in enumerate(koppen)])]
    for r, p in enumerate(personen, 5):
        rijen.append(rij(r, 24, [cel(r, 0, 5, p.get('name')), cel(r, 1, 6, p.get('mail')), *(cel(r, k, 7, p.get(v)) for k, v in enumerate(velden, 2)), cel(r, n - 1, 7)]))
    eind = max(5, 4 + len(personen))
    vak = f'C5:{"ABCDEFGHIJ"[n - 2 - los]}{eind}'
    blad = (f'{KOP}<worksheet xmlns="{NS}" xmlns:r="{REL}"><sheetPr><tabColor rgb="FF1B7EA9"/><pageSetUpPr fitToPage="1"/></sheetPr><dimension ref="A1:{laatste}{eind}"/>'
            '<sheetViews><sheetView showGridLines="0" workbookViewId="0"><pane ySplit="4" topLeftCell="A5" activePane="bottomLeft" state="frozen"/><selection pane="bottomLeft" activeCell="C5" sqref="C5"/></sheetView></sheetViews>'
            '<sheetFormatPr defaultRowHeight="15"/><cols>' + ''.join(f'<col min="{k}" max="{k}" width="{b}" customWidth="1"/>' for k, (_, _, b) in enumerate(koppen, 1)) +
            f'</cols><sheetData>{"".join(rijen)}</sheetData>'
            # alleen tegen per ongeluk wijzigen van naam en e-mailadres; geen wachtwoord
            '<sheetProtection sheet="1" objects="1" scenarios="1" formatColumns="0" formatRows="0"/>'
            f'<mergeCells count="2"><mergeCell ref="A2:{laatste}2"/><mergeCell ref="A3:{laatste}3"/></mergeCells>'
            f'<conditionalFormatting sqref="{vak}"><cfRule type="expression" dxfId="0" priority="1"><formula>LEN(TRIM(C5))=0</formula></cfRule></conditionalFormatting>'
            '<pageMargins left="0.4" right="0.4" top="0.5" bottom="0.5" header="0.3" footer="0.3"/><pageSetup paperSize="9" orientation="landscape" fitToHeight="0"/>'
            f'<ignoredErrors><ignoredError sqref="C5:{laatste}{eind}" numberStoredAsText="1"/></ignoredErrors><drawing r:id="rId1"/></worksheet>')   # geen groen driehoekje bij een nummer
    titels = '<definedNames><definedName name="_xlnm.Print_Titles" localSheetId="0">Medewerkers!$4:$4</definedName></definedNames>'
    teken = (f'{KOP}<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
             '<xdr:oneCellAnchor><xdr:from><xdr:col>0</xdr:col><xdr:colOff>114300</xdr:colOff><xdr:row>0</xdr:row><xdr:rowOff>104775</xdr:rowOff></xdr:from><xdr:ext cx="1664208" cy="400050"/>'
             '<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="2" name="Justdata" descr="Logo van Justdata"/><xdr:cNvPicPr><a:picLocks noChangeAspect="1"/></xdr:cNvPicPr></xdr:nvPicPr>'
             f'<xdr:blipFill><a:blip xmlns:r="{REL}" r:embed="rId1"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>'
             '<xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1664208" cy="400050"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:pic><xdr:clientData/></xdr:oneCellAnchor></xdr:wsDr>')

    def rels(*x):
        return f'{KOP}<Relationships xmlns="{PKG}/relationships">' + ''.join(f'<Relationship Id="rId{k}" Type="{REL}/{s}" Target="{d}"/>' for k, (s, d) in enumerate(x, 1)) + '</Relationships>'
    hoofd = 'application/vnd.openxmlformats-officedocument.'
    delen = {
        '[Content_Types].xml': f'{KOP}<Types xmlns="{PKG}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                               '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
                               f'<Override PartName="/xl/workbook.xml" ContentType="{hoofd}spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="{hoofd}spreadsheetml.worksheet+xml"/>'
                               f'<Override PartName="/xl/styles.xml" ContentType="{hoofd}spreadsheetml.styles+xml"/><Override PartName="/xl/drawings/drawing1.xml" ContentType="{hoofd}drawing+xml"/></Types>',
        '_rels/.rels': rels(('officeDocument', 'xl/workbook.xml')),
        'xl/workbook.xml': f'{KOP}<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets><sheet name="Medewerkers" sheetId="1" r:id="rId1"/></sheets>{titels}</workbook>',
        'xl/_rels/workbook.xml.rels': rels(('worksheet', 'worksheets/sheet1.xml'), ('styles', 'styles.xml')),
        'xl/styles.xml': STIJL, 'xl/worksheets/sheet1.xml': blad, 'xl/worksheets/_rels/sheet1.xml.rels': rels(('drawing', '../drawings/drawing1.xml')),
        'xl/drawings/drawing1.xml': teken, 'xl/drawings/_rels/drawing1.xml.rels': rels(('image', '../media/logo.png')),
    }
    uit = io.BytesIO()
    with zipfile.ZipFile(uit, 'w', zipfile.ZIP_DEFLATED) as z:
        for naam, inhoud in delen.items():
            z.writestr(naam, inhoud)
        z.writestr('xl/media/logo.png', LOGO.read_bytes())
    return uit.getvalue()
