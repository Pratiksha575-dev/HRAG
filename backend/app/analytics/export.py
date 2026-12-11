"""Writing results as CSV or XLSX with the standard library. A cell that a spreadsheet could take for a formula gets a
leading apostrophe; real numbers stay numbers."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from datetime import datetime
from typing import List, Sequence, Tuple
from xml.sax.saxutils import escape, quoteattr

from .table import number

Sheet = Tuple[str, List[str], Sequence[Sequence[str]]]          # name, heading row, rows
_PLAIN = re.compile(r"-?(?:0|[1-9]\d{0,14})(?:\.\d+)?$")        # written to XLSX as a number
_BAD_XML = re.compile(r"[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")


def safe(cell: str) -> str:
    return "'" + cell if cell.lstrip(" ")[:1] in ("=", "+", "-", "@", "\t", "\r") and number(cell) is None else cell


def to_csv(header: List[str], rows: Sequence[Sequence[str]]) -> bytes:
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow([safe(c) for c in header])
    writer.writerows([safe(c) for c in r] for r in rows)
    return out.getvalue().encode("utf-8-sig")


_DATE = re.compile(r"(?:19|2\d)\d\d-\d\d-\d\d(?: \d\d:\d\d:\d\d)?$")
# two cell styles beyond the plain one: a date and a date with time
_STYLES = ('<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           '<numFmts count="2"><numFmt numFmtId="164" formatCode="yyyy-mm-dd"/>'
           '<numFmt numFmtId="165" formatCode="yyyy-mm-dd hh:mm:ss"/></numFmts><fonts count="1"><font/></fonts>'
           '<fills count="1"><fill/></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
           '<cellXfs count="3"><xf/><xf numFmtId="164" applyNumberFormat="1"/><xf numFmtId="165" applyNumberFormat="1"/>'
           '</cellXfs></styleSheet>')


def _cell(value: str) -> str:
    if _DATE.match(value):
        try:
            moment = datetime.fromisoformat(value)
            days = (moment - datetime(1899, 12, 30)).total_seconds() / 86400
            return f'<c s="{2 if " " in value else 1}"><v>{days:.10g}</v></c>'
        except ValueError:
            pass                                            # 2025-13-01 stays text
    if _PLAIN.match(value):
        return f"<c><v>{value}</v></c>"
    return f'<c t="inlineStr"><is><t xml:space="preserve">{escape(_BAD_XML.sub("", safe(value))[:32000])}</t></is></c>'


def to_xlsx(sheets: Sequence[Sheet]) -> bytes:
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pack = "http://schemas.openxmlformats.org/package/2006/relationships"
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   f'<Override PartName="/xl/workbook.xml" ContentType="{kind}.sheet.main+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{kind}.worksheet+xml"/>'
                             for i in range(1, len(sheets) + 1))
                   + f'<Override PartName="/xl/styles.xml" ContentType="{kind}.styles+xml"/></Types>')
        z.writestr("xl/styles.xml", _STYLES)
        z.writestr("_rels/.rels", f'<Relationships xmlns="{pack}"><Relationship Id="r1" Type="{rel}/officeDocument" '
                                  'Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>' + "".join(
            f'<sheet name={quoteattr(name[:31])} sheetId="{i}" r:id="r{i}"/>'
            for i, (name, _, _) in enumerate(sheets, 1)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", f'<Relationships xmlns="{pack}">' + "".join(
            f'<Relationship Id="r{i}" Type="{rel}/worksheet" Target="worksheets/sheet{i}.xml"/>'
            for i in range(1, len(sheets) + 1))
                   + f'<Relationship Id="rs" Type="{rel}/styles" Target="styles.xml"/></Relationships>')
        for i, (_, header, rows) in enumerate(sheets, 1):
            with z.open(f"xl/worksheets/sheet{i}.xml", "w") as f:
                f.write(f'<worksheet xmlns="{main}"><sheetData>'.encode())
                for row in [header, *rows]:
                    f.write(("<row>" + "".join(_cell(c) for c in row) + "</row>").encode("utf-8"))
                f.write(b"</sheetData></worksheet>")
    return out.getvalue()
