"""The Analyse screen on small invented files: reading, column types, insights and charts, and the endpoint."""
import io
import unittest
import zipfile

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db  # noqa: E402
from app.analytics import analyse, table  # noqa: E402
from app.main import create_app  # noqa: E402

SITES = ("North", "South", "East")
CSV = ("Order ID,Date,Site,Units,Amount\n" + "".join(
    f"{1000 + i},{1 + i % 28:02d}/{1 + i % 4:02d}/2025,{SITES[i % 3]},{i % 7 + 1},{(i % 7 + 1) * 10.5}\n"
    for i in range(120)) + "1120,01/05/2025,North,,99999\n").encode()


def xlsx(rows):
    def cell(v):
        return f"<c><v>{v}</v></c>" if isinstance(v, (int, float)) else f'<c t="inlineStr"><is><t>{v}</t></is></c>'
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" ' \
         'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns}><sheets><sheet name="Data" sheetId="1" r:id="r1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="r1" Type="x/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>" + "".join(
            "<row>" + "".join(cell(v) for v in r) + "</row>" for r in rows) + "</sheetData></worksheet>")
    return out.getvalue()


class ReadTests(unittest.TestCase):
    def test_types_and_roles(self):
        t = table.read("orders.csv", CSV)
        self.assertEqual({c.name: (c.type, c.role) for c in t.columns},
                         {"Order ID": ("Integer", "ID"), "Date": ("Date", "Date"), "Site": ("Text", "Category"),
                          "Units": ("Integer", "Category"), "Amount": ("Decimal", "Measure")})
        self.assertEqual(len(t.rows), 121)

    def test_separator_encoding_and_row_limit(self):
        t = table.read("a.csv", "Name;Café;Café\na;1;x\nb;2;y\n".encode("cp1252"))
        self.assertEqual([c.name for c in t.columns], ["Name", "Café", "Café (2)"])
        t = table.read("a.csv", b"n\n1\n2\n3\n", limit=2)
        self.assertEqual((len(t.rows), t.truncated), (2, True))

    def test_workbook(self):
        t = table.read("w.xlsx", xlsx([["Site", "Reading"]] + [["North", i + 0.5] for i in range(30)]))
        self.assertEqual((t.sheet, len(t.rows), t.columns[1].role), ("Data", 30, "Measure"))

    def test_unreadable(self):
        for name, data in (("a.xls", b"x"), ("a.csv", b""), ("a.csv", b"only,a,heading\n"), ("a.xlsx", b"not a zip")):
            with self.assertRaises(table.Unreadable):
                table.read(name, data)

    def test_insights_charts_and_overrides(self):
        t = table.read("orders.csv", CSV)
        r = analyse.analyse(t)
        self.assertEqual((r["measures"], r["categories"]), (["Amount"], ["Site", "Units"]))
        amount = r["columns"][4]
        self.assertEqual((amount["stats"]["max"], amount["stats"]["outliers"], r["columns"][3]["missing"]), (99999, 1, 1))
        titles = [c["title"] for c in r["charts"]]
        self.assertIn("Total Amount by Site", titles)
        self.assertIn("Total Amount by month", titles)
        self.assertIn("Spread of Amount", titles)
        table.override(t, {"Units": {"role": "Measure"}, "Site": {"role": "Ignore"}})
        r = analyse.analyse(t, measure="Units")
        self.assertEqual(r["measures"][0], "Units")
        self.assertNotIn("Site", r["categories"])
        self.assertEqual(r["correlation"]["names"], ["Units", "Amount"])


class EndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        token = cls.c.post("/auth/login", json={"username": "hq", "password": PW}).json()["access_token"]
        cls.h = {"Authorization": f"Bearer {token}"}

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def post(self, headers, name="orders.csv", data=CSV, **form):
        return self.c.post("/analytics/analyse", headers=headers, files={"file": (name, data)}, data=form)

    def test_signed_in_only_and_nothing_stored(self):
        self.assertEqual(self.post({}).status_code, 401)
        r = self.post(self.h, columns='{"Units": {"role": "Measure"}}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["measures"], ["Units", "Amount"])
        self.assertEqual(self.c.get("/documents", headers=self.h).json(), [])

    def test_bad_input(self):
        self.assertEqual(self.post(self.h, name="a.xls").status_code, 422)
        self.assertEqual(self.post(self.h, columns="[1]").status_code, 422)
