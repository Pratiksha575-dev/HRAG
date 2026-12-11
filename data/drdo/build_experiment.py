r"""Writes a SYNTHETIC sheet of laboratory readings (144 rows, 10 columns) for trying out what HRAG makes of a large
table: data/drdo/docs/nmrl/NM-T2_exposure_readings.xlsx. Everything in it is invented. Standard library only.

Run from the repository root:   python data\drdo\build_experiment.py
"""
import random
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
FILE = HERE / "docs" / "nmrl" / "NM-T2_exposure_readings.xlsx"
ROW = ["docs/nmrl/NM-T2_exposure_readings.xlsx", "nmrl.polymers", "NM-T2", "internal", "no", "no", "no", "Workbook"]
HEADER = ["Sample ID", "Material", "Batch", "Exposure (days)", "Water temperature (C)", "Salinity (ppt)",
          "Hardness (Shore A)", "Tensile strength (MPa)", "Elongation (%)", "Mass change (%)"]
# material: (value at the start, change by 120 days) of hardness, strength, elongation and mass
MATERIALS = {"Viton": ((75, 1), (14.0, -0.6), (210, -10), (0.2, 0.5)),
             "Nitrile": ((70, 9), (15.5, -5.2), (380, -120), (0.5, 4.6)),
             "Silicone": ((60, -3), (8.5, -1.4), (450, -60), (0.3, 1.8))}


def rows():
    chance = random.Random(7)                       # the same file every time
    out, number = [], 0
    for material, (hardness, strength, elongation, mass) in MATERIALS.items():
        for days in (30, 60, 90, 120):
            for i in range(12):
                number += 1
                aged = days / 120
                out.append([f"S-{number:03d}", material, "B1" if i < 6 else "B2", days,
                            round(chance.gauss(40, 0.4), 1), round(chance.gauss(35, 0.3), 1),
                            round(hardness[0] + hardness[1] * aged + chance.gauss(0, 0.8), 1),
                            round(strength[0] + strength[1] * aged + chance.gauss(0, 0.25), 2),
                            round(elongation[0] + elongation[1] * aged + chance.gauss(0, 6)),
                            round(mass[0] + mass[1] * aged + chance.gauss(0, 0.12), 2)])
    out[78][7] = 6.1                                # one sample far weaker than its neighbours (S-079)
    out[40][8] = ""                                 # and one reading nobody wrote down
    return out


def _column(i: int) -> str:
    return chr(ord("A") + i)


def _sheet(table) -> str:
    lines = []
    for r, row in enumerate(table, 1):
        cells = []
        for c, value in enumerate(row):
            ref = f"{_column(c)}{r}"
            if value == "":
                continue
            if isinstance(value, str):
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(value)}</t></is></c>')
            else:
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
        lines.append(f'<row r="{r}">{"".join(cells)}</row>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(lines)}</sheetData></worksheet>')


def build(path: Path = FILE) -> Path:
    table = [["SYNTHETIC TEST DATA: invented for trying out HRAG. Not a real result."], [], HEADER] + rows()
    ns = "http://schemas.openxmlformats.org"
    parts = {
        "[Content_Types].xml":
            f'<Types xmlns="{ns}/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        "_rels/.rels":
            f'<Relationships xmlns="{ns}/package/2006/relationships"><Relationship Id="rId1" '
            f'Type="{ns}/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml":
            f'<workbook xmlns="{ns}/spreadsheetml/2006/main" xmlns:r="{ns}/officeDocument/2006/relationships">'
            '<sheets><sheet name="Readings" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels":
            f'<Relationships xmlns="{ns}/package/2006/relationships"><Relationship Id="rId1" '
            f'Type="{ns}/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": _sheet(table),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, xml in parts.items():
            z.writestr(zipfile.ZipInfo(name, (2026, 12, 11, 0, 0, 0)), xml, zipfile.ZIP_DEFLATED)
    return path


if __name__ == "__main__":
    print("wrote", build())
