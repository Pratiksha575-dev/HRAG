"""Excel workbooks and PowerPoint presentations as text, read with the standard library only (both are zip files of XML).

What is read, in the order a person meets it:
  workbook   each visible sheet as a table (the first row is the column names), then the notes on its cells, then what
             stands on it: charts (title, axes, every series with its values), text boxes, flow-chart connections and
             pictures
  deck       each visible slide: its title, text, tables, charts, SmartArt diagrams (as "Parent > Child" lines), the
             connections between shapes, then the speaker notes
A picture that holds a chart or diagram only as pixels is described by the local vision model (vision.py) when there is
one. Hidden sheets, rows, columns and slides are left out: someone hid them on purpose.

Everything here is plain text in the order it stands, so the [[label]] markers of a labelled copy (see ingest) land on
the passages they were written for."""
from __future__ import annotations

import hashlib
import io
import posixpath
import re
import zipfile
from datetime import datetime, timedelta
from typing import Dict, Iterator, List, Optional, Tuple
from xml.etree import ElementTree as ET

from . import vision

NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MAX_PART = 80 * 1024 * 1024               # one unpacked part
MAX_TOTAL = 400 * 1024 * 1024             # the whole file unpacked: a zip bomb is refused
ROWS_PER_SHEET = 5000
POINTS_PER_SERIES = 60


# ------------------------------------------------------------------------------------------------------ the package
class Package:
    """An Office Open XML file: its parts and the relationships between them."""

    def __init__(self, data: bytes):
        self.z = zipfile.ZipFile(io.BytesIO(data))
        infos = self.z.infolist()
        if any(i.file_size > MAX_PART for i in infos) or sum(i.file_size for i in infos) > MAX_TOTAL:
            raise ValueError("the file is too large once unpacked")
        self.names = set(self.z.namelist())

    def read(self, name: str) -> Optional[bytes]:
        return self.z.read(name) if name in self.names else None

    def xml(self, name: str) -> Optional[ET.Element]:
        raw = self.read(name)
        return ET.fromstring(raw) if raw is not None else None

    def rels(self, part: str) -> Dict[str, Tuple[str, str]]:
        """relationship id -> (kind, path of the part it points to), for one part."""
        folder, base = posixpath.split(part)
        root = self.xml(posixpath.join(folder, "_rels", base + ".rels"))
        out: Dict[str, Tuple[str, str]] = {}
        for r in root if root is not None else []:
            if r.get("TargetMode") == "External" or not r.get("Target"):
                continue
            target = r.get("Target")
            path = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
            out[r.get("Id")] = (r.get("Type", "").rsplit("/", 1)[-1], path)
        return out


def _tag(e) -> str:
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def _rid(e, name: str = "id") -> Optional[str]:
    return e.get(f"{{{NS_R}}}{name}")


def _kids(e, tag: str) -> List[ET.Element]:
    return [c for c in e if _tag(c) == tag]


def _kid(e, tag: str) -> Optional[ET.Element]:
    return next((c for c in e if _tag(c) == tag), None)


def _flat(s: str) -> str:
    return " ".join(s.split())


def _sentence(s: str) -> str:
    s = _flat(s)
    return s if not s or s[-1] in ".!?" else s + "."


def _quote(s: str) -> str:
    return f"“{s}”"


class Pictures:
    """The pictures of one file that the vision model is asked about: few, not small, none twice."""

    def __init__(self, on: bool):
        self.on = on and vision.enabled()
        self.left = vision.get_limit() if self.on else 0
        self.seen: set = set()
        self.read = 0

    def describe(self, data: Optional[bytes], where: str) -> Optional[str]:
        if not data or not self.on or self.left <= 0 or not vision.worth_reading(data):
            return None
        digest = hashlib.sha256(data).hexdigest()
        if digest in self.seen:
            return None                                       # the same logo or figure on every slide
        self.seen.add(digest)
        self.left -= 1
        text = vision.describe(data)
        if not text:
            return None
        self.read += 1
        return _sentence(f"Picture {where}, described automatically (values may be misread): {text}")


# ----------------------------------------------------------------------------------------------------------- charts
_KINDS = {"bar": "bar chart", "line": "line chart", "pie": "pie chart", "ofPie": "pie chart", "doughnut": "doughnut chart",
          "area": "area chart", "scatter": "scatter chart", "bubble": "bubble chart", "radar": "radar chart",
          "stock": "stock chart", "surface": "surface chart"}


def _number(x, percent: bool = False) -> str:
    try:
        f = float(x)
    except (TypeError, ValueError):
        return _flat(str(x))
    if percent:
        return f"{f * 100:.10g}%"
    return str(int(f)) if f == int(f) and abs(f) < 1e15 else f"{f:.10g}"


def _cache(node: Optional[ET.Element], resolve=None) -> Tuple[List[str], str]:
    """The values a chart kept for a series part (categories, values, x or y), and where the data lives. Charts made by
    some programs keep only the cell references: those are read from the sheets themselves (`resolve`)."""
    if node is None:
        return [], ""
    where = next((_flat(f.text or "") for f in node.iter() if _tag(f) == "f"), "")
    cache = next((c for c in node.iter() if _tag(c) in ("strCache", "numCache", "multiLvlStrCache")), None)
    if cache is None:
        return (resolve(where) if resolve and where else []), where
    if _tag(cache) == "multiLvlStrCache":
        cache = _kid(cache, "lvl") or cache
    percent = "%" in (next((_flat(f.text or "") for f in cache if _tag(f) == "formatCode"), ""))
    points: Dict[int, str] = {}
    for pt in _kids(cache, "pt"):
        v = _kid(pt, "v")
        if v is not None and pt.get("idx", "").isdigit():
            points[int(pt.get("idx"))] = _number(v.text, percent) if _tag(cache) == "numCache" else _flat(v.text or "")
    size = int(next((c.get("val") for c in cache if _tag(c) == "ptCount"), 0) or 0)
    return [points.get(i, "") for i in range(max(size, max(points, default=-1) + 1))], where


def _rich(node: Optional[ET.Element]) -> str:
    if node is None:
        return ""
    text = _flat(" ".join("".join(t.text or "" for t in p.iter() if _tag(t) == "t") for p in node.iter() if _tag(p) == "p"))
    return text or _flat(" ".join(v.text or "" for v in node.iter() if _tag(v) == "v"))


def chart_text(root: ET.Element, where: str = "", resolve=None) -> str:
    """A chart as sentences: what it is, then every series with the values it holds."""
    inner = _kid(root, "chart")
    chart = root if _tag(root) == "chart" or inner is None else inner
    title = _rich(_kid(chart, "title"))
    plot = _kid(chart, "plotArea")
    if plot is None:
        return ""
    name = f"Chart {_quote(title)}" if title else "Chart"
    kinds, axes = [], []
    for el in plot:
        tag = _tag(el)
        if tag.endswith("Chart") or tag.endswith("3DChart"):
            base = tag[:-len("3DChart")] if tag.endswith("3DChart") else tag[:-len("Chart")]
            kind = _KINDS.get(base, base + " chart")
            if base == "bar":
                kind = "bar chart" if (_kid(el, "barDir") is not None and _kid(el, "barDir").get("val") == "bar") else "column chart"
            grouping = _kid(el, "grouping")
            if grouping is not None and grouping.get("val") in ("stacked", "percentStacked"):
                kind = f"stacked {kind}"
            kinds.append((kind, el))
        elif tag in ("catAx", "valAx", "dateAx", "serAx"):
            label = _rich(_kid(el, "title"))
            role = "value" if tag == "valAx" else "series" if tag == "serAx" else "category"
            if label:
                axes.append(f"{role} axis {_quote(label)}")
    lines = []
    if kinds:
        what = " and ".join(sorted({k for k, _ in kinds}))
        lines.append(_sentence(f"{name}{' ' + where if where else ''} is a {what}" + (f" with {', '.join(axes)}" if axes else "")))
    for kind, el in kinds:
        for n, ser in enumerate(_kids(el, "ser"), 1):
            tx = _kid(ser, "tx")
            label = _rich(tx) or " ".join(_cache(tx, resolve)[0]) or f"series {n}"
            prefix = f"{name}, series {_quote(label)}"
            if _kid(ser, "xVal") is not None:                              # scatter and bubble: points
                xs, xf = _cache(_kid(ser, "xVal"), resolve)
                ys, yf = _cache(_kid(ser, "yVal"), resolve)
                pairs = [f"({x}, {y})" for x, y in zip(xs, ys)][:POINTS_PER_SERIES]
                lines.append(_sentence(f"{prefix}: points (x, y) {'; '.join(pairs)}" if pairs
                                       else f"{prefix} takes its data from {yf or xf or 'cells of the workbook'}"))
                continue
            cats, cf = _cache(_kid(ser, "cat"), resolve)
            vals, vf = _cache(_kid(ser, "val"), resolve)
            if not vals:
                lines.append(_sentence(f"{prefix} takes its values from {vf or 'cells of the workbook'}"))
                continue
            shown = [f"{c or i + 1} = {v}" for i, (c, v) in enumerate(zip(cats + [""] * len(vals), vals))][:POINTS_PER_SERIES] \
                if cats else vals[:POINTS_PER_SERIES]
            more = f" ({len(vals)} values in all)" if len(vals) > POINTS_PER_SERIES else ""
            lines.append(_sentence(f"{prefix}: {'; '.join(shown) if cats else 'values ' + ', '.join(shown)}{more}"))
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------- shapes, diagrams, tables
_SKIP_PLACEHOLDER = {"sldNum", "dt", "ftr", "hdr", "sldImg"}
_USELESS_ALT = re.compile(r"^(?:picture|image|graphic|chart|diagram|object)\s*\d*$|\.(?:png|jpe?g|gif|bmp|emf|wmf|svg)$", re.I)


def _walk(node: ET.Element) -> Iterator[ET.Element]:
    """The shapes on a slide or drawing in the order they were placed; groups and anchors are opened."""
    for ch in node:
        t = _tag(ch)
        if t in ("sp", "pic", "graphicFrame", "cxnSp"):
            yield ch
        elif t in ("grpSp", "twoCellAnchor", "oneCellAnchor", "absoluteAnchor"):
            yield from _walk(ch)
        elif t == "AlternateContent":
            pick = next((c for c in ch if _tag(c) == "Choice"), None) or next((c for c in ch if _tag(c) == "Fallback"), None)
            if pick is not None:
                yield from _walk(pick)


def _paragraph_texts(el: ET.Element) -> List[str]:
    out = []
    for p in el.iter():
        if _tag(p) == "p":
            text = _flat("".join((" " if _tag(t) == "br" else (t.text or "")) for t in p.iter() if _tag(t) in ("t", "br")))
            if text:
                out.append(text)
    return out


def _placeholder(sp: ET.Element) -> Optional[str]:
    for x in sp.iter():
        if _tag(x) == "ph":
            return x.get("type") or "body"
    return None


def _props(sh: ET.Element) -> Tuple[Optional[str], str]:
    c = next((x for x in sh.iter() if _tag(x) == "cNvPr"), None)
    return (c.get("id"), c.get("descr") or "") if c is not None else (None, "")


def _smartart(root: ET.Element) -> str:
    """A SmartArt diagram as an outline in which every line carries its path ("Board > Director > Manager"), so a line
    still says where it belongs when it is read alone."""
    points = {}
    for pt in root.iter():
        if _tag(pt) == "pt" and (pt.get("type") or "node") in ("node", "doc"):
            points[pt.get("modelId")] = (pt.get("type") or "node", _flat(" ".join(_paragraph_texts(pt))))
    kids: Dict[str, List[Tuple[int, str]]] = {}
    for c in root.iter():
        if _tag(c) == "cxn" and (c.get("type") or "parOf") == "parOf" and c.get("srcId") in points and c.get("destId") in points:
            kids.setdefault(c.get("srcId"), []).append((int(c.get("srcOrd") or 0), c.get("destId")))
    child_ids = {d for v in kids.values() for _, d in v}
    tops = [m for m, (kind, _) in points.items() if kind == "doc"] or [m for m in points if m not in child_ids]
    lines: List[str] = []

    def visit(model: str, path: List[str], depth: int) -> None:
        if depth > 6 or len(lines) >= 200:
            return
        for _, child in sorted(kids.get(model, [])):
            text = points[child][1]
            here = path + [text] if text else path
            if text:
                lines.append("- " + " > ".join(here))
            visit(child, here, depth + 1)

    for top in tops:
        text = points[top][1] if points[top][0] == "node" else ""
        if text:
            lines.append("- " + text)
        visit(top, [text] if text else [], 0)
    return ("Diagram:\n" + "\n".join(lines)) if lines else ""


def _table_rows(frame: ET.Element) -> List[str]:
    rows = []
    for tr in (x for x in frame.iter() if _tag(x) == "tr"):
        cells = [_flat(" ".join(_paragraph_texts(tc))).replace("|", "/")
                 for tc in _kids(tr, "tc") if tc.get("hMerge") != "1" and tc.get("vMerge") != "1"]
        while cells and not cells[-1]:
            cells.pop()
        if cells:
            rows.append(" | ".join(cells if cells[0] else ["-"] + cells[1:]))
    return rows


def _canvas(pkg: Package, node: ET.Element, rels: Dict[str, Tuple[str, str]], where: str, pics: Pictures,
            skip_title: bool = False, resolve=None) -> List[str]:
    """The paragraphs a slide or a worksheet's drawing holds, one entry per piece."""
    paragraphs: List[str] = []
    names: Dict[str, str] = {}
    links: List[Tuple[str, str, str]] = []
    for sh in _walk(node):
        tag = _tag(sh)
        shape_id, alt = _props(sh)
        if tag == "sp":
            kind = _placeholder(sh)
            if kind in _SKIP_PLACEHOLDER or (skip_title and kind in ("title", "ctrTitle")):
                continue
            lines = _paragraph_texts(sh)
            if lines:
                paragraphs.append("\n".join(f"- {x}" for x in lines) if len(lines) > 1 else lines[0])
                if shape_id:
                    names[shape_id] = " ".join(lines)[:70]
        elif tag == "cxnSp":
            ends = {_tag(x): x.get("id") for x in sh.iter() if _tag(x) in ("stCxn", "endCxn")}
            line = next((x for x in sh.iter() if _tag(x) == "ln"), None)

            def arrow(side: str) -> bool:
                e = _kid(line, side) if line is not None else None
                return e is not None and e.get("type", "triangle") != "none"
            if ends.get("stCxn") and ends.get("endCxn"):
                start, end, how = ends["stCxn"], ends["endCxn"], "->"
                if arrow("headEnd") and not arrow("tailEnd"):
                    start, end = end, start
                elif not arrow("headEnd") and not arrow("tailEnd"):
                    how = "--"
                links.append((start, end, how))
        elif tag == "graphicFrame":
            table = _table_rows(sh)
            if table:
                paragraphs.append("\n".join(table))
            chart = next((x for x in sh.iter() if _tag(x) == "chart" and _rid(x)), None)
            if chart is not None and rels.get(_rid(chart), ("", ""))[0] == "chart":
                root = pkg.xml(rels[_rid(chart)][1])
                text = chart_text(root, where, resolve) if root is not None else ""
                if text:
                    paragraphs.append(text)
            dm = next((x for x in sh.iter() if _tag(x) == "relIds" and _rid(x, "dm")), None)
            if dm is not None and rels.get(_rid(dm, "dm"), ("", ""))[0] == "diagramData":
                root = pkg.xml(rels[_rid(dm, "dm")][1])
                text = _smartart(root) if root is not None else ""
                if text:
                    paragraphs.append(text)
        elif tag == "pic":
            if alt and not _USELESS_ALT.search(alt.strip()):
                paragraphs.append(_sentence(f"Picture {where}: {alt}"))
            blip = next((x for x in sh.iter() if _tag(x) == "blip" and _rid(x, "embed")), None)
            if blip is not None and rels.get(_rid(blip, "embed"), ("", ""))[0] == "image":
                seen = pics.describe(pkg.read(rels[_rid(blip, "embed")][1]), where)
                if seen:
                    paragraphs.append(seen)
    flow = [f"{names[a]} {how} {names[b]}" for a, b, how in links if a in names and b in names]
    if flow:
        paragraphs.append(_sentence("Connections between the shapes " + where + ": " + "; ".join(flow[:80])))
    return paragraphs


# ------------------------------------------------------------------------------------------------------- workbooks
_BUILTIN_DATES = set(range(14, 23)) | {45, 46, 47}
_COLUMN = re.compile(r"[A-Z]+")


def _column(ref: str) -> int:
    n = 0
    for ch in _COLUMN.match(ref or "A").group():
        n = n * 26 + ord(ch) - 64
    return n - 1


def _formats(pkg: Package) -> List[str]:
    """For each cell style: "date", "percent" or "" (anything else)."""
    root = pkg.xml("xl/styles.xml")
    if root is None:
        return []
    custom = {x.get("numFmtId"): x.get("formatCode", "") for n in _kids(root, "numFmts") for x in n}
    out = []
    for xfs in _kids(root, "cellXfs"):
        for xf in xfs:
            fid = xf.get("numFmtId", "0")
            code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", custom.get(fid, ""))
            if fid in custom:
                out.append("date" if re.search(r"[ymdhs]", code, re.I) and "General" not in code
                           else "percent" if "%" in code else "")
            else:
                out.append("date" if int(fid) in _BUILTIN_DATES else "percent" if fid in ("9", "10") else "")
    return out


def _runs_text(si: ET.Element) -> str:
    parts = []
    for ch in si:
        if _tag(ch) == "t":
            parts.append(ch.text or "")
        elif _tag(ch) == "r":
            parts.extend(t.text or "" for t in ch if _tag(t) == "t")
    return "".join(parts)


def _when(serial: float, epoch: datetime) -> str:
    try:
        moment = epoch + timedelta(days=serial)
    except OverflowError:
        return _number(serial)
    if serial < 1:
        return moment.strftime("%H:%M")
    return moment.strftime("%Y-%m-%d") if serial == int(serial) else moment.strftime("%Y-%m-%d %H:%M")


def _sheet_table(pkg: Package, path: str, strings: List[str], styles: List[str], epoch: datetime,
                 limit: int = ROWS_PER_SHEET, raw: bool = False):
    """(rows, cut, grid): the visible rows as lists, whether the sheet was cut short, and every cell by (row, column).
    raw: cells keep their spacing and characters, and no grid is built (the Analyse screen)."""
    rows: List[List[str]] = []
    grid: Dict[Tuple[int, int], str] = {}
    rownum = 0
    hidden_cols: set = set()
    cut = False
    with pkg.z.open(path) as f:
        for _, el in ET.iterparse(f, events=("end",)):
            tag = _tag(el)
            if tag == "col":
                if el.get("hidden") in ("1", "true"):
                    hidden_cols.update(range(int(el.get("min", "1")) - 1, min(int(el.get("max", "1")), 16384)))
            elif tag == "row":
                rownum = int(el.get("r")) if (el.get("r") or "").isdigit() else rownum + 1
                if el.get("hidden") not in ("1", "true") and not cut:
                    cells: Dict[int, str] = {}
                    nxt = 0
                    for c in _kids(el, "c"):
                        col = _column(c.get("r")) if c.get("r") else nxt
                        nxt = col + 1
                        value = _kid(c, "v")
                        kind = c.get("t", "n")
                        if kind == "inlineStr":
                            text = _runs_text(_kid(c, "is")) if _kid(c, "is") is not None else ""
                        elif value is None or value.text is None:
                            continue
                        elif kind == "s":
                            i = int(value.text)
                            text = strings[i] if i < len(strings) else ""
                        elif kind == "b":
                            text = "TRUE" if value.text == "1" else "FALSE"
                        elif kind == "e":
                            continue
                        elif kind in ("str", "d"):
                            text = value.text
                        else:
                            style = styles[int(c.get("s", "0"))] if int(c.get("s", "0")) < len(styles) else ""
                            try:
                                number = float(value.text)
                            except ValueError:
                                text = value.text
                            else:
                                text = _when(number, epoch) if style == "date" else _number(number, style == "percent")
                        if not raw:
                            text = _flat(text).replace("|", "/")
                        if text and col not in hidden_cols:
                            cells[col] = text
                            if not raw:
                                grid[(rownum, col)] = text
                    if cells:
                        row = [cells.get(i, "") for i in range(max(cells) + 1)]
                        rows.append(row if raw or row[0] else ["-"] + row[1:])
                        cut = len(rows) >= limit
                el.clear()
    return rows, cut, grid


_REF = re.compile(r"^(?:'((?:[^']|'')+)'|([^'!]+))!\$?([A-Z]+)\$?(\d+)(?::\$?([A-Z]+)\$?(\d+))?$")


def _resolver(grids: Dict[str, Dict[Tuple[int, int], str]]):
    """Turns a chart's cell reference ("Summary!$B$2:$B$5") into the values of those cells."""
    def resolve(ref: str) -> List[str]:
        out: List[str] = []
        for part in ref.strip("()").split(","):
            m = _REF.match(part.strip())
            if not m:
                return []
            sheet = (m.group(1) or m.group(2)).replace("''", "'")
            grid = grids.get(sheet)
            if grid is None:
                return []
            c0, r0 = _column(m.group(3) + "1"), int(m.group(4))
            c1, r1 = (_column(m.group(5) + "1"), int(m.group(6))) if m.group(5) else (c0, r0)
            for r in range(r0, min(r1, r0 + 400) + 1):
                for c in range(c0, c1 + 1):
                    out.append(grid.get((r, c), ""))
        return out
    return resolve


def sheet_rows(data: bytes, sheet: Optional[str], limit: int) -> Tuple[List[str], str, List[List[str]], bool]:
    """(visible sheet names, the one read, its rows as they are, whether it was cut short)."""
    pkg = Package(data)
    book = pkg.xml("xl/workbook.xml")
    if book is None:
        raise ValueError("not a workbook")
    rels = pkg.rels("xl/workbook.xml")
    sheets = {}
    for x in (x for x in book.iter() if _tag(x) == "sheet"):
        target = rels.get(_rid(x) or "")
        if x.get("state", "visible") == "visible" and target and target[1] in pkg.names:
            sheets[x.get("name", "Sheet")] = target[1]
    if not sheets:
        raise ValueError("no visible sheet")
    name = sheet if sheet in sheets else next(iter(sheets))
    pr = next((x for x in book.iter() if _tag(x) == "workbookPr"), None)
    epoch = datetime(1904, 1, 1) if pr is not None and pr.get("date1904") in ("1", "true") else datetime(1899, 12, 30)
    shared = pkg.xml("xl/sharedStrings.xml")
    strings = [_runs_text(si) for si in _kids(shared, "si")] if shared is not None else []
    rows, cut, _ = _sheet_table(pkg, sheets[name], strings, _formats(pkg), epoch, limit=limit, raw=True)
    return list(sheets), name, rows, cut


def read_xlsx(data: bytes, pictures: bool = False) -> Tuple[str, int]:
    """(text, pictures read by the vision model)."""
    pkg = Package(data)
    book = pkg.xml("xl/workbook.xml")
    if book is None:
        raise ValueError("not a workbook")
    rels = pkg.rels("xl/workbook.xml")
    pr = next((x for x in book.iter() if _tag(x) == "workbookPr"), None)
    epoch = datetime(1904, 1, 1) if pr is not None and pr.get("date1904") in ("1", "true") else datetime(1899, 12, 30)
    strings = []
    shared = pkg.xml("xl/sharedStrings.xml")
    for si in _kids(shared, "si") if shared is not None else []:
        strings.append(_runs_text(si))
    styles = _formats(pkg)
    pics = Pictures(pictures)
    parts: List[str] = []
    read: List[Tuple[str, str, list, bool]] = []
    grids: Dict[str, Dict[Tuple[int, int], str]] = {}
    for sheet in (x for x in book.iter() if _tag(x) == "sheet"):          # first every visible sheet: a chart may use another
        name, state = sheet.get("name", "Sheet"), sheet.get("state", "visible")
        target = rels.get(_rid(sheet) or "")
        if state != "visible" or not target or target[1] not in pkg.names:
            continue
        rows, cut, grid = _sheet_table(pkg, target[1], strings, styles, epoch)
        grids[name] = grid
        read.append((name, target[1], rows, cut))
    resolve = _resolver(grids)
    for name, path, rows, cut in read:
        block: List[str] = []
        if rows:
            block.append("\n".join(" | ".join(r) for r in rows))
            if cut:
                block.append(f"(Only the first {ROWS_PER_SHEET} rows of this sheet were read.)")
        sheet_rels = pkg.rels(path)
        for kind, target_path in sheet_rels.values():
            if kind == "comments":
                notes = pkg.xml(target_path)
                found = [f"{c.get('ref')}: {_flat(' '.join(t.text or '' for t in c.iter() if _tag(t) == 't'))}"
                         for c in (notes.iter() if notes is not None else []) if _tag(c) == "comment"]
                if found:
                    block.append(_sentence(f"Notes on cells of sheet {_quote(name)}: " + "; ".join(found[:50])))
            elif kind == "drawing":
                drawing = pkg.xml(target_path)
                if drawing is not None:
                    block += _canvas(pkg, drawing, pkg.rels(target_path), f"on sheet {_quote(name)}", pics, resolve=resolve)
        if block:
            parts.append(f"Sheet: {name}\n\n" + "\n\n".join(block))
    return "\n\n".join(parts), pics.read


# ----------------------------------------------------------------------------------------------------- presentations
def read_pptx(data: bytes, pictures: bool = False) -> Tuple[str, int]:
    """(text, pictures read by the vision model)."""
    pkg = Package(data)
    pres = pkg.xml("ppt/presentation.xml")
    if pres is None:
        raise ValueError("not a presentation")
    rels = pkg.rels("ppt/presentation.xml")
    pics = Pictures(pictures)
    parts: List[str] = []
    ids = [_rid(x) for x in pres.iter() if _tag(x) == "sldId"]
    for number, rid in enumerate(ids, 1):
        target = rels.get(rid or "")
        slide = pkg.xml(target[1]) if target else None
        if slide is None or slide.get("show") in ("0", "false"):
            continue
        srels = pkg.rels(target[1])
        tree = next((x for x in slide.iter() if _tag(x) == "spTree"), None)
        title = ""
        if tree is not None:
            first = next((sp for sp in _walk(tree) if _tag(sp) == "sp" and _placeholder(sp) in ("title", "ctrTitle")), None)
            title = _flat(" ".join(_paragraph_texts(first))) if first is not None else ""
        block = [f"Slide {number}: {title}" if title and len(title) <= 70 and title[-1] not in ".!?,;"
                 else f"Slide {number}"]
        if title and block[0] == f"Slide {number}":
            block.append(_sentence(f"Title: {title}"))
        if tree is not None:
            block += _canvas(pkg, tree, srels, f"on slide {number}", pics, skip_title=True)
        for kind, path in srels.values():
            if kind == "notesSlide":
                notes = pkg.xml(path)
                lines = [t for sp in (_walk(next((x for x in notes.iter() if _tag(x) == "spTree"), notes))
                                      if notes is not None else []) if _tag(sp) == "sp" and _placeholder(sp) == "body"
                         for t in _paragraph_texts(sp)]
                if lines:
                    block.append(_sentence("Speaker notes: " + " ".join(lines)))
        parts.append("\n\n".join(block))
    return "\n\n".join(parts), pics.read
