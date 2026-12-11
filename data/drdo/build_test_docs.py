r"""Writes SYNTHETIC test documents for the DRDO sample structure: for each of two laboratories, two Excel workbooks (one
with a native chart), a PDF report with graphs, and a PowerPoint deck with a table, a chart and a flow diagram.
Everything in them is invented test data (every file says so); it exists to try the Excel / PowerPoint / PDF reading.

Developer tool only: needs openpyxl, python-pptx and matplotlib (the application itself needs none of them).
Run from the repository root:   python data\drdo\build_test_docs.py
It writes data/drdo/docs/... and data/drdo/documents.csv.
"""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from openpyxl.chart import BarChart, LineChart, Reference  # noqa: E402
from openpyxl.styles import Font  # noqa: E402
from pptx import Presentation  # noqa: E402
from pptx.chart.data import CategoryChartData  # noqa: E402
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION  # noqa: E402
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE  # noqa: E402
from pptx.util import Inches, Pt  # noqa: E402

import build_experiment  # noqa: E402

HERE = Path(__file__).resolve().parent
NOTE = "SYNTHETIC TEST DATA: invented for trying out HRAG. Not a real result, budget or plan."
matplotlib.rcParams["pdf.fonttype"] = 42          # real text in the PDF, so it can be read back

# lab key, dept key, project key, project name, subject words, coatings/alloys data
SETS = [
    dict(lab="nmrl", dept="nmrl.coatings", project="NM-T1", name="Anti-fouling coating trial", unit="Coatings Department",
         items=["Coating A-100", "Coating B-200", "Coating C-300"], measure="adhesion", unit_m="MPa",
         days=[30, 60, 90, 120], base=[(14.2, 13.1, 12.4, 11.8), (16.8, 16.1, 15.7, 15.2), (12.5, 10.9, 9.6, 8.1)],
         loss=[(2, 5, 9, 14), (1, 3, 5, 8), (4, 9, 17, 26)], budget=[("Panels and test rigs", 4.2), ("Sea-water exposure", 6.8),
         ("Instruments", 3.5), ("Staff", 9.1), ("Reporting", 1.4)], finding="Coating B-200 kept the highest adhesion (15.2 MPa) after 120 days"),
    dict(lab="dmrl", dept="dmrl.alloys", project="DM-T1", name="Alloy fatigue study", unit="Alloys Department",
         items=["Alloy X-11", "Alloy Y-22", "Alloy Z-33"], measure="fatigue life", unit_m="thousand cycles",
         days=[100, 200, 300, 400], base=[(410, 395, 372, 350), (520, 505, 498, 481), (330, 301, 262, 230)],
         loss=[(1, 2, 4, 6), (0.5, 1, 2, 3), (2, 5, 9, 15)], budget=[("Specimens", 5.1), ("Test machine time", 7.9),
         ("Instruments", 2.8), ("Staff", 8.4), ("Reporting", 1.1)], finding="Alloy Y-22 reached the longest fatigue life (481 thousand cycles at the last stage)"),
]


def workbook_results(s, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Results"
    ws.append([NOTE])
    ws.append([])
    ws.append(["Specimen", s["unit_m"].capitalize() and f"Stage ({'days' if s['lab'] == 'nmrl' else 'hours'})",
               f"{s['measure'].capitalize()} ({s['unit_m']})", "Loss (%)", "Remark"])
    for c in ws[3]:
        c.font = Font(bold=True)
    for i, item in enumerate(s["items"]):
        for j, d in enumerate(s["days"]):
            ws.append([item, d, s["base"][i][j], s["loss"][i][j], "best" if i == 1 and j == 3 else ""])
    ws2 = wb.create_sheet("Summary")
    ws2.append(["Specimen", f"Final {s['measure']} ({s['unit_m']})", "Final loss (%)"])
    for i, item in enumerate(s["items"]):
        ws2.append([item, s["base"][i][-1], s["loss"][i][-1]])
    ws2.append([])
    ws2.append(["Conclusion", s["finding"]])
    chart = BarChart()
    chart.type = "col"
    chart.title = f"Final {s['measure']} by specimen"
    chart.y_axis.title = f"{s['measure']} ({s['unit_m']})"
    chart.x_axis.title = "Specimen"
    chart.add_data(Reference(ws2, min_col=2, min_row=1, max_row=4), titles_from_data=True)
    chart.set_categories(Reference(ws2, min_col=1, min_row=2, max_row=4))
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    ws2.add_chart(chart, "E2")
    wb.save(path)


def workbook_budget(s, path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws.append([NOTE])
    ws.append([])
    ws.append(["Head of expenditure", "Amount (INR lakh)"])
    for c in ws[3]:
        c.font = Font(bold=True)
    for head, amt in s["budget"]:
        ws.append([head, amt])
    ws.append(["Total", round(sum(a for _, a in s["budget"]), 1)])
    ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
    ws.cell(row=ws.max_row + 2, column=1, value=f"Project {s['project']}: {s['name']}, {s['unit']}.")
    chart = LineChart()
    chart.title = "Spending by head of expenditure"
    chart.y_axis.title = "INR lakh"
    chart.x_axis.title = "Head of expenditure"
    chart.add_data(Reference(ws, min_col=2, min_row=3, max_row=3 + len(s["budget"])), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=4, max_row=3 + len(s["budget"])))
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    ws.add_chart(chart, "D3")
    wb.save(path)


def pdf_report(s, path):
    days = s["days"]
    unit_t = "days" if s["lab"] == "nmrl" else "hours"
    with PdfPages(path) as pdf:
        fig = plt.figure(figsize=(8.27, 11.69))
        fig.text(0.1, 0.92, f"{s['project']}: {s['name']}", fontsize=18, weight="bold")
        fig.text(0.1, 0.89, f"Test report, {s['unit']}", fontsize=12)
        fig.text(0.1, 0.86, NOTE, fontsize=9, color="#a00")
        body = [
            "1. Summary",
            f"Three specimens ({', '.join(s['items'])}) were tested over four stages of {days[0]} to {days[-1]} {unit_t}.",
            f"{s['finding']}.",
            "The best specimen lost less than the others at the last stage (see Figure 1 and Figure 2).",
            "",
            "2. Method",
            f"Each specimen was measured at {', '.join(str(d) for d in days)} {unit_t}. The measure was {s['measure']} in {s['unit_m']}.",
            "",
            f"3. Results ({s['measure']}, {s['unit_m']}, at {', '.join(str(d) for d in days)} {unit_t})",
            *[f"{item}: {', '.join(str(v) for v in s['base'][i])}; loss (percent): {', '.join(str(v) for v in s['loss'][i])}."
              for i, item in enumerate(s["items"])],
        ]
        for n, line in enumerate(body):
            fig.text(0.1, 0.80 - n * 0.03, line, fontsize=10, weight="bold" if line[:2] in ("1.", "2.", "3.") else None)
        pdf.savefig(fig)
        plt.close(fig)

        fig, ax = plt.subplots(figsize=(8.27, 6.5))
        for i, item in enumerate(s["items"]):
            ax.plot(days, s["base"][i], marker="o", label=item)
            for d, v in zip(days, s["base"][i]):
                ax.annotate(str(v), (d, v), textcoords="offset points", xytext=(0, 6), ha="center", fontsize=7)
        ax.set_title(f"Figure 1: {s['measure'].capitalize()} against time")
        ax.set_xlabel(f"Exposure time ({unit_t})")
        ax.set_ylabel(f"{s['measure'].capitalize()} ({s['unit_m']})")
        ax.legend()
        fig.text(0.1, 0.02, f"Figure 1 shows {s['measure']} falling with time for every specimen; {s['items'][1]} falls least.", fontsize=8)
        pdf.savefig(fig)
        plt.close(fig)

        fig, ax = plt.subplots(figsize=(8.27, 6.5))
        width = 0.25
        for i, item in enumerate(s["items"]):
            xs = [k + i * width for k in range(len(days))]
            ax.bar(xs, s["loss"][i], width, label=item)
            for x, v in zip(xs, s["loss"][i]):
                ax.annotate(str(v), (x, v), textcoords="offset points", xytext=(0, 3), ha="center", fontsize=7)
        ax.set_xticks([k + width for k in range(len(days))], [str(d) for d in days])
        ax.set_title("Figure 2: Loss (percent) at each stage")
        ax.set_xlabel(f"Exposure time ({unit_t})")
        ax.set_ylabel("Loss (percent)")
        ax.legend()
        fig.text(0.1, 0.02, f"Figure 2: the highest loss was {max(max(l) for l in s['loss'])} percent, for {s['items'][2]}.", fontsize=8)
        pdf.savefig(fig)
        plt.close(fig)


def deck(s, path):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.33), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[0])
    sl.shapes.title.text = f"{s['project']}: {s['name']}"
    sl.placeholders[1].text = f"{s['unit']} - review. {NOTE}"

    sl = prs.slides.add_slide(prs.slide_layouts[1])
    sl.shapes.title.text = "Key findings"
    tf = sl.placeholders[1].text_frame
    tf.text = s["finding"]
    for line in (f"Three specimens tested over four stages", f"Highest loss: {max(max(l) for l in s['loss'])} percent ({s['items'][2]})",
                 "Next step: repeat with a longer exposure"):
        tf.add_paragraph().text = line
    sl.notes_slide.notes_text_frame.text = f"Mention that {s['items'][1]} is the preferred option. All figures are synthetic test data."

    sl = prs.slides.add_slide(prs.slide_layouts[5])
    sl.shapes.title.text = f"Final {s['measure']} by specimen"
    data = CategoryChartData()
    data.categories = s["items"]
    data.add_series(f"{s['measure'].capitalize()} ({s['unit_m']})", [row[-1] for row in s["base"]])
    gf = sl.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.8), Inches(1.6), Inches(6.5), Inches(5), data)
    gf.chart.has_legend = True
    gf.chart.legend.position = XL_LEGEND_POSITION.BOTTOM
    gf.chart.legend.include_in_layout = False
    rows, cols = len(s["items"]) + 1, 3
    tbl = sl.shapes.add_table(rows, cols, Inches(7.7), Inches(1.8), Inches(5), Inches(2.2)).table
    for c, h in enumerate(["Specimen", f"Final ({s['unit_m']})", "Loss (%)"]):
        tbl.cell(0, c).text = h
    for r, item in enumerate(s["items"], 1):
        tbl.cell(r, 0).text, tbl.cell(r, 1).text, tbl.cell(r, 2).text = item, str(s["base"][r - 1][-1]), str(s["loss"][r - 1][-1])

    sl = prs.slides.add_slide(prs.slide_layouts[5])
    sl.shapes.title.text = "Test process"
    boxes = []
    for k, label in enumerate(["Prepare specimens", "Expose and measure", "Analyse results", "Report"]):
        b = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.7 + k * 3.1), Inches(3), Inches(2.5), Inches(1.2))
        b.text_frame.text = label
        boxes.append(b)
    for a, b in zip(boxes, boxes[1:]):
        c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 0, 0)
        c.begin_connect(a, 3)
        c.end_connect(b, 1)
        ln = c.line._get_or_add_ln()
        from lxml import etree
        etree.SubElement(ln, "{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd").set("type", "triangle")
    prs.save(path)


def main():
    rows = [["file", "department", "project", "level", "restricted", "share_with_partners", "view_only", "type"]]
    for s in SETS:
        folder = HERE / "docs" / s["lab"]
        folder.mkdir(parents=True, exist_ok=True)
        files = [
            (f"{s['project']}_specimen_results.xlsx", workbook_results, "internal", "Workbook"),
            (f"{s['project']}_budget.xlsx", workbook_budget, "confidential", "Budget"),
            (f"{s['project']}_test_report.pdf", pdf_report, "internal", "Test Report"),
            (f"{s['project']}_review.pptx", deck, "internal", "Presentation"),
        ]
        for name, make, level, kind in files:
            make(s, folder / name)
            rows.append([f"docs/{s['lab']}/{name}", s["dept"], s["project"], level, "no", "yes" if level == "internal" else "no", "no", kind])
            print("wrote", folder / name)
    # a large sheet of readings (stdlib only: build_experiment.py)
    build_experiment.build()
    rows.append(build_experiment.ROW)
    with open(HERE / "documents.csv", "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)


if __name__ == "__main__":
    main()
