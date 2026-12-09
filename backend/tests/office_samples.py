"""Small Excel and PowerPoint files built by hand (they are zip files of XML), so the tests need no extra library."""
import io
import zipfile

NS = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
      'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
      'xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
      'xmlns:dgm="http://schemas.openxmlformats.org/drawingml/2006/diagram"')
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"


def rels(*items):
    body = "".join(f'<Relationship Id="{i}" Type="{REL}{kind}" Target="{target}"/>' for i, kind, target in items)
    return f'<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{body}</Relationships>'


def chart(title="Quarterly revenue", cats=("Q1", "Q2", "Q3"), vals=(10, 12.5, 15), name="Revenue", pct=False):
    def pts(values):
        return "".join(f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>' for i, v in enumerate(values))
    fmt = "<c:formatCode>0%</c:formatCode>" if pct else ""
    return (f'<?xml version="1.0"?><c:chartSpace {NS}><c:chart><c:title><c:tx><c:rich><a:p><a:r><a:t>{title}</a:t></a:r></a:p>'
            f'</c:rich></c:tx></c:title><c:plotArea><c:barChart><c:barDir val="col"/><c:ser><c:tx><c:strRef><c:strCache>'
            f'<c:pt idx="0"><c:v>{name}</c:v></c:pt></c:strCache></c:strRef></c:tx><c:cat><c:strRef><c:strCache>'
            f'<c:ptCount val="{len(cats)}"/>{pts(cats)}</c:strCache></c:strRef></c:cat><c:val><c:numRef><c:numCache>{fmt}'
            f'<c:ptCount val="{len(vals)}"/>{pts(vals)}</c:numCache></c:numRef></c:val></c:ser></c:barChart>'
            f'<c:catAx><c:axPos val="b"/><c:title><c:tx><c:rich><a:p><a:r><a:t>Quarter</a:t></a:r></a:p></c:rich></c:tx></c:title></c:catAx>'
            f'<c:valAx><c:axPos val="l"/><c:title><c:tx><c:rich><a:p><a:r><a:t>INR lakh</a:t></a:r></a:p></c:rich></c:tx></c:title></c:valAx>'
            f'</c:plotArea></c:chart></c:chartSpace>')


def zipped(files: dict) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in files.items():
            z.writestr(name, content)
    return out.getvalue()


def workbook() -> bytes:
    """Two visible sheets and a hidden one: a table with a date and a percentage, a note, a chart and a text box."""
    sheet1 = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><cols>'
              '<col min="4" max="4" hidden="1"/></cols><sheetData>'
              '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>5</v></c></row>'
              '<row r="2"><c r="A2" t="s"><v>3</v></c><c r="B2"><v>1250.5</v></c><c r="C2" s="1"><v>45382</v></c><c r="D2" t="s"><v>5</v></c></row>'
              '<row r="3"><c r="A3" t="s"><v>4</v></c><c r="B3"><v>0.1</v></c><c r="C3" s="2"><v>0.25</v></c></row>'
              '<row r="4" hidden="1"><c r="A4" t="s"><v>6</v></c></row>'
              '</sheetData><drawing r:id="rId1" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/></worksheet>')
    drawing = (f'<?xml version="1.0"?><xdr:wsDr {NS}><xdr:twoCellAnchor><xdr:graphicFrame><xdr:nvGraphicFramePr><xdr:cNvPr id="2" name="Chart 1"/>'
               f'</xdr:nvGraphicFramePr><a:graphic><a:graphicData><c:chart r:id="rId1"/></a:graphicData></a:graphic></xdr:graphicFrame></xdr:twoCellAnchor>'
               f'<xdr:twoCellAnchor><xdr:sp><xdr:nvSpPr><xdr:cNvPr id="3" name="Box"/></xdr:nvSpPr><xdr:txBody><a:p><a:r><a:t>Figures are provisional</a:t></a:r></a:p></xdr:txBody></xdr:sp></xdr:twoCellAnchor></xdr:wsDr>')
    styles = ('<?xml version="1.0"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><cellXfs>'
              '<xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="9"/></cellXfs></styleSheet>')
    strings = ('<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
               + "".join(f"<si><t>{t}</t></si>" for t in ("Item", "Amount", "Date", "Laptops", "Share of budget", "secret column", "hidden row"))
               + "</sst>")
    comments = ('<?xml version="1.0"?><comments xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><commentList>'
                '<comment ref="B2"><text><r><t>Includes tax</t></r></text></comment></commentList></comments>')
    return zipped({
        "xl/workbook.xml": ('<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                            '<sheet name="Budget" sheetId="1" r:id="rId1"/><sheet name="Private" sheetId="2" state="hidden" r:id="rId2"/>'
                            '<sheet name="Empty" sheetId="3" r:id="rId3"/></sheets></workbook>'),
        "xl/_rels/workbook.xml.rels": rels(("rId1", "worksheet", "worksheets/sheet1.xml"), ("rId2", "worksheet", "worksheets/sheet2.xml"),
                                           ("rId3", "worksheet", "worksheets/sheet3.xml")),
        "xl/worksheets/sheet1.xml": sheet1,
        "xl/worksheets/_rels/sheet1.xml.rels": rels(("rId1", "drawing", "../drawings/drawing1.xml"), ("rId2", "comments", "../comments1.xml")),
        "xl/worksheets/sheet2.xml": sheet1.replace("<drawing", "<x"), "xl/worksheets/sheet3.xml":
            '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData/></worksheet>',
        "xl/drawings/drawing1.xml": drawing,
        "xl/drawings/_rels/drawing1.xml.rels": rels(("rId1", "chart", "../charts/chart1.xml")),
        "xl/charts/chart1.xml": chart(), "xl/comments1.xml": comments, "xl/styles.xml": styles, "xl/sharedStrings.xml": strings,
    })


def deck() -> bytes:
    """A title slide, a content slide (bullets, table, chart, SmartArt, flow chart, notes) and a hidden slide."""
    def sp(i, text, ph=None):
        holder = f'<p:nvPr><p:ph type="{ph}"/></p:nvPr>' if ph else "<p:nvPr/>"
        paras = "".join(f"<a:p><a:r><a:t>{t}</a:t></a:r></a:p>" for t in (text if isinstance(text, list) else [text]))
        return (f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="s{i}"/><p:cNvSpPr/>{holder}</p:nvSpPr><p:txBody>{paras}</p:txBody></p:sp>')
    slide1 = (f'<?xml version="1.0"?><p:sld {NS}><p:cSld><p:spTree>{sp(2, "Grid Load Forecasting", "ctrTitle")}{sp(3, "Review of results", "subTitle")}'
              f'{sp(4, "7", "sldNum")}</p:spTree></p:cSld></p:sld>')
    table = ('<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="10" name="T"/></p:nvGraphicFramePr><a:graphic><a:graphicData><a:tbl>'
             '<a:tr><a:tc><a:txBody><a:p><a:r><a:t>Model</a:t></a:r></a:p></a:txBody></a:tc><a:tc><a:txBody><a:p><a:r><a:t>MAPE</a:t></a:r></a:p></a:txBody></a:tc></a:tr>'
             '<a:tr><a:tc><a:txBody><a:p><a:r><a:t>TFT</a:t></a:r></a:p></a:txBody></a:tc><a:tc><a:txBody><a:p><a:r><a:t>3.1</a:t></a:r></a:p></a:txBody></a:tc></a:tr>'
             '</a:tbl></a:graphicData></a:graphic></p:graphicFrame>')
    chart_frame = ('<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="11" name="C"/></p:nvGraphicFramePr><a:graphic><a:graphicData>'
                   '<c:chart r:id="rId2"/></a:graphicData></a:graphic></p:graphicFrame>')
    art = ('<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="12" name="D"/></p:nvGraphicFramePr><a:graphic><a:graphicData>'
           '<dgm:relIds r:dm="rId3" r:lo="rId9" r:qs="rId9" r:cs="rId9"/></a:graphicData></a:graphic></p:graphicFrame>')
    link = ('<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="20" name="L"/><p:cNvCxnSpPr><a:stCxn id="5"/><a:endCxn id="6"/></p:cNvCxnSpPr></p:nvCxnSpPr>'
            '<p:spPr><a:ln><a:tailEnd type="triangle"/></a:ln></p:spPr></p:cxnSp>')
    slide2 = (f'<?xml version="1.0"?><p:sld {NS}><p:cSld><p:spTree>{sp(2, "Results", "title")}{sp(3, ["Error fell by a third", "Peak hours improved most"])}'
              f'{table}{chart_frame}{art}{sp(5, "Collect data")}{sp(6, "Train model")}{link}</p:spTree></p:cSld></p:sld>')
    slide3 = f'<?xml version="1.0"?><p:sld {NS} show="0"><p:cSld><p:spTree>{sp(2, "Draft slide", "title")}{sp(3, "not for readers")}</p:spTree></p:cSld></p:sld>'
    notes = (f'<?xml version="1.0"?><p:notes {NS}><p:cSld><p:spTree>{sp(2, "image", "sldImg")}{sp(3, "Mention the 2024 baseline", "body")}</p:spTree></p:cSld></p:notes>')
    data = (f'<?xml version="1.0"?><dgm:dataModel {NS}><dgm:ptLst><dgm:pt modelId="0" type="doc"/>'
            '<dgm:pt modelId="1"><dgm:t><a:p><a:r><a:t>Director</a:t></a:r></a:p></dgm:t></dgm:pt>'
            '<dgm:pt modelId="2"><dgm:t><a:p><a:r><a:t>Manager</a:t></a:r></a:p></dgm:t></dgm:pt>'
            '<dgm:pt modelId="3" type="pres"/></dgm:ptLst><dgm:cxnLst><dgm:cxn srcId="0" destId="1" srcOrd="0"/>'
            '<dgm:cxn srcId="1" destId="2" srcOrd="0"/><dgm:cxn srcId="1" destId="3" type="presOf"/></dgm:cxnLst></dgm:dataModel>')
    return zipped({
        "ppt/presentation.xml": f'<?xml version="1.0"?><p:presentation {NS}><p:sldIdLst><p:sldId id="256" r:id="rId1"/><p:sldId id="257" r:id="rId2"/><p:sldId id="258" r:id="rId3"/></p:sldIdLst></p:presentation>',
        "ppt/_rels/presentation.xml.rels": rels(("rId1", "slide", "slides/slide1.xml"), ("rId2", "slide", "slides/slide2.xml"), ("rId3", "slide", "slides/slide3.xml")),
        "ppt/slides/slide1.xml": slide1, "ppt/slides/slide2.xml": slide2, "ppt/slides/slide3.xml": slide3,
        "ppt/slides/_rels/slide2.xml.rels": rels(("rId1", "notesSlide", "../notesSlides/notesSlide1.xml"), ("rId2", "chart", "../charts/chart1.xml"),
                                                 ("rId3", "diagramData", "../diagrams/data1.xml")),
        "ppt/notesSlides/notesSlide1.xml": notes, "ppt/charts/chart1.xml": chart("Error by model", ("TFT", "ARIMA"), (3.1, 4.8), "MAPE"),
        "ppt/diagrams/data1.xml": data,
    })


def deck_with_picture(copies: int = 2, size: int = 9000) -> bytes:
    """One slide holding the same picture `copies` times (a logo repeated), with the picture's alt text."""
    pics = "".join(
        f'<p:pic><p:nvPicPr><p:cNvPr id="{10 + i}" name="P{i}" descr="Sales by quarter"/></p:nvPicPr><p:blipFill><a:blip r:embed="rId1"/></p:blipFill></p:pic>'
        for i in range(copies))
    slide = (f'<?xml version="1.0"?><p:sld {NS}><p:cSld><p:spTree><p:sp><p:nvSpPr><p:cNvPr id="2" name="t"/><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>'
             f'<p:txBody><a:p><a:r><a:t>Sales</a:t></a:r></a:p></p:txBody></p:sp>{pics}</p:spTree></p:cSld></p:sld>')
    return zipped({
        "ppt/presentation.xml": f'<?xml version="1.0"?><p:presentation {NS}><p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst></p:presentation>',
        "ppt/_rels/presentation.xml.rels": rels(("rId1", "slide", "slides/slide1.xml")),
        "ppt/slides/slide1.xml": slide, "ppt/slides/_rels/slide1.xml.rels": rels(("rId1", "image", "../media/image1.png")),
        "ppt/media/image1.png": bytes(range(256)) * (size // 256 + 1),
    })


def workbook_chart_without_cache() -> bytes:
    """A chart that holds only cell references (as some programs write it): the values live on another sheet."""
    sheet_data = ('<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                  '<row r="1"><c r="A1" t="inlineStr"><is><t>Item</t></is></c><c r="B1" t="inlineStr"><is><t>Count</t></is></c></row>'
                  '<row r="2"><c r="A2" t="inlineStr"><is><t>Pumps</t></is></c><c r="B2"><v>12</v></c></row>'
                  '<row r="3"><c r="A3" t="inlineStr"><is><t>Valves</t></is></c><c r="B3"><v>7.5</v></c></row></sheetData></worksheet>')
    chart_xml = (f'<?xml version="1.0"?><c:chartSpace {NS}><c:chart><c:plotArea><c:barChart><c:barDir val="col"/><c:ser>'
                 '<c:tx><c:strRef><c:f>\'Data sheet\'!$B$1</c:f></c:strRef></c:tx>'
                 '<c:cat><c:strRef><c:f>\'Data sheet\'!$A$2:$A$3</c:f></c:strRef></c:cat>'
                 '<c:val><c:numRef><c:f>\'Data sheet\'!$B$2:$B$3</c:f></c:numRef></c:val></c:ser></c:barChart>'
                 '<c:catAx><c:axPos val="l"/><c:title><c:tx><c:rich><a:p><a:r><a:t>Item</a:t></a:r></a:p></c:rich></c:tx></c:title></c:catAx>'
                 '</c:plotArea></c:chart></c:chartSpace>')
    drawing = (f'<?xml version="1.0"?><xdr:wsDr {NS}><xdr:twoCellAnchor><xdr:graphicFrame><xdr:nvGraphicFramePr><xdr:cNvPr id="2" name="C"/>'
               f'</xdr:nvGraphicFramePr><a:graphic><a:graphicData><c:chart r:id="rId1"/></a:graphicData></a:graphic></xdr:graphicFrame></xdr:twoCellAnchor></xdr:wsDr>')
    return zipped({
        "xl/workbook.xml": ('<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                            '<sheet name="Overview" sheetId="1" r:id="rId1"/><sheet name="Data sheet" sheetId="2" r:id="rId2"/></sheets></workbook>'),
        "xl/_rels/workbook.xml.rels": rels(("rId1", "worksheet", "worksheets/sheet1.xml"), ("rId2", "worksheet", "worksheets/sheet2.xml")),
        "xl/worksheets/sheet1.xml": ('<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                                     'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheetData/><drawing r:id="rId1"/></worksheet>'),
        "xl/worksheets/_rels/sheet1.xml.rels": rels(("rId1", "drawing", "../drawings/drawing1.xml")),
        "xl/worksheets/sheet2.xml": sheet_data,
        "xl/drawings/drawing1.xml": drawing, "xl/drawings/_rels/drawing1.xml.rels": rels(("rId1", "chart", "../charts/chart1.xml")),
        "xl/charts/chart1.xml": chart_xml,
    })
