"""Classeur Excel (.xlsx) minimal, écrit avec la bibliothèque standard : une feuille, une ligne d'en-tête en gras et
figée, des cellules de texte. Un .xlsx est une archive ZIP de fichiers XML ; aucune dépendance n'est ajoutée pour cela."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

_INTERDITS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")  # caractères de contrôle refusés par XML

TYPES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
         '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
         '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
         '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
         '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
CLASSEUR = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="{nom}" sheetId="1" r:id="rId1"/></sheets></workbook>')
RELS_CLASSEUR = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                 '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
          '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
          '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
          '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
          '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
          '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
          '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
          '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment wrapText="1" vertical="top"/></xf></cellXfs></styleSheet>')


def _colonne(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def ecrire(chemin, entetes: list[str], lignes: list[list], feuille: str = "Résultats", largeurs: list[int] | None = None) -> Path:
    """Écrit le classeur et rend son chemin. Toutes les cellules sont du texte (aucune formule : une valeur qui commence
    par « = » reste un texte)."""
    def rangee(n: int, valeurs: list, style: int) -> str:
        cellules = "".join(f'<c r="{_colonne(k)}{n}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{escape(_INTERDITS.sub(" ", str(v if v is not None else ""))[:32000])}</t></is></c>'
                           for k, v in enumerate(valeurs, 1))
        return f'<row r="{n}">{cellules}</row>'

    cols = "".join(f'<col min="{k}" max="{k}" width="{w}" customWidth="1"/>' for k, w in enumerate(largeurs or [], 1))
    feuille_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
                   + (f"<cols>{cols}</cols>" if cols else "") + "<sheetData>" + rangee(1, entetes, 1)
                   + "".join(rangee(n, l, 2) for n, l in enumerate(lignes, 2)) + "</sheetData></worksheet>")
    chemin = Path(chemin)
    with zipfile.ZipFile(chemin, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", TYPES)
        z.writestr("_rels/.rels", RELS)
        z.writestr("xl/workbook.xml", CLASSEUR.format(nom=escape(re.sub(r"[\[\]:*?/\\]", " ", feuille)[:31], {'"': "&quot;"})))
        z.writestr("xl/_rels/workbook.xml.rels", RELS_CLASSEUR)
        z.writestr("xl/styles.xml", STYLES)
        z.writestr("xl/worksheets/sheet1.xml", feuille_xml)
    return chemin
