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
from app.analytics import analyse, clean, compare, export, search, table  # noqa: E402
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

    def test_title_lines_above_the_heading_row_are_skipped(self):
        data = b"SYNTHETIC TEST DATA: invented\n\nSample,Hardness,Mass\nS1,70,2\nS2,71,3\n"
        t = table.read("a.csv", data)
        self.assertEqual([c.name for c in t.columns], ["Sample", "Hardness", "Mass"])
        self.assertEqual(len(t.rows), 2)
        one = table.read("b.csv", b"Name\nAnn\nBo\n")                       # a single column keeps its heading
        self.assertEqual(([c.name for c in one.columns], len(one.rows)), (["Name"], 2))


MESSY = ("Name,City,Score\n  Asha ,pune,10\nRavi,NA,abc\nRavi,NA,abc\n,NA,\nMeena,Delhi,\n"
         + "".join(f"P{i},Pune,{10 + i % 3}\n" for i in range(12)) + "Zed,Pune,900\n=1+1,Pune,11\n").encode()


class CleanTests(unittest.TestCase):
    def test_default_rules_score_and_log(self):
        t = table.read("m.csv", MESSY)
        t.columns[2].type, t.columns[2].role = "Integer", "Measure"
        t.columns[1].role = "Category"
        r = clean.clean(t)
        self.assertLess(r["before"]["overall"], r["after"]["overall"])
        self.assertEqual((r["after"]["duplicates"], r["after"]["type_errors"], r["after"]["missing"]), (0, 0, 0))
        self.assertEqual(r["rows"][0], ["Asha", "pune", "10"])
        actions = {x["action"] for x in r["summary"]}
        self.assertTrue({"Empty row removed", "Duplicate row removed", "Type error made blank", "Spaces trimmed",
                         "Missing filled", "Unusual value kept"} <= actions)
        self.assertEqual(len(t.rows), len(table.read("m.csv", MESSY).rows))      # the original is untouched

    def test_own_rules(self):
        t = table.read("m.csv", MESSY)
        t.columns[2].type, t.columns[2].role = "Integer", "Measure"
        r = clean.clean(t, {"City": {"case": "upper"}, "Score": {"max": 100, "range": "cap", "missing": "remove",
                                                                 "case": "nonsense"}}, {"duplicates": False})
        self.assertIn("100", [x[2] for x in r["rows"]])
        self.assertEqual(r["rows"][0][1], "PUNE")
        self.assertNotIn("Meena", [x[0] for x in r["rows"]])

    def test_exports_neutralise_formulas(self):
        rows = [["=1+1", "-5", "@x", "007"]]
        self.assertIn("'=1+1,-5,'@x,007", export.to_csv(["a", "b", "c", "d"], rows).decode("utf-8-sig"))
        back = table.read("x.xlsx", export.to_xlsx([("S", ["a", "b", "c", "d"], rows)]))
        self.assertEqual(back.rows, [["'=1+1", "-5", "'@x", "007"]])


class StandardiseTests(unittest.TestCase):
    DATA = ('Code,Paid,Amount\n' + ''.join(f'00{i},{i:02d}/03/2025,"1,{i:03d}.50"\n' for i in range(1, 10))).encode()

    def test_dates_and_numbers_written_one_way(self):
        t = table.read("p.csv", self.DATA)
        r = clean.clean(t, options={})
        self.assertEqual(r["rows"][0], ["001", "2025-03-01", "1001.50"])
        self.assertEqual(clean.clean(t, options={"standardise": False})["rows"][0][2], "1,001.50")
        self.assertEqual([clean.standard(v, "Decimal", True) for v in ("(3)", "₹ 5", "45%", "007", "abc")],
                         ["-3", "5", "45%", "007", "abc"])
        back = table.read("x.xlsx", export.to_xlsx([("S", ["Code", "Paid", "Amount"], r["rows"])]))
        self.assertEqual(back.rows[0], ["001", "2025-03-01", "1001.5"])

    def test_column_profile(self):
        t = table.read("m.csv", MESSY)
        columns = {c["name"]: c for c in analyse.analyse(t)["columns"]}
        self.assertEqual((columns["City"]["placeholders"], columns["Name"]["untidy"]), (3, 1))
        self.assertEqual(columns["City"]["common"], "Pune")
        self.assertTrue(0 < columns["Name"]["quality"] < 1)


class CompareTests(unittest.TestCase):
    OLD = b"ID,Name,Amount,Note\n1,Pen,10,a\n2,Ink,\"1,200\",b\n3,Pad,5,c\n"
    NEW = b"id,Name,Amount,Extra\n2,Ink,1200,x\n1,Pen,12,y\n4,Clip,1,z\n"

    def test_by_key(self):
        r = compare.compare(table.read("a.csv", self.OLD), table.read("b.csv", self.NEW), ["ID"])
        self.assertEqual(r["counts"], {"added": 1, "deleted": 1, "changed": 1, "unchanged": 1})
        self.assertEqual((r["only_old"], r["only_new"], r["by_column"]), (["Note"], ["Extra"], {"Amount": 1}))
        self.assertIn(["changed", "2", "3", "1", "Pen", "10 -> 12"], compare.as_rows(r)[1])

    def test_row_by_row_and_bad_key(self):
        a, b = table.read("a.csv", self.OLD), table.read("b.csv", self.NEW)
        self.assertEqual(compare.compare(a, b)["counts"]["changed"], 3)
        with self.assertRaises(table.Unreadable):
            compare.compare(a, b, ["Note"])


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.t = table.read("orders.csv", CSV)

    def find(self, *conditions, **more):
        return search.search(self.t, [dict(zip(("column", "op", "value", "value2"), c)) for c in conditions], **more)

    def test_numbers_dates_text_and_any(self):
        self.assertEqual(len(self.find(("Amount", ">", "99998"))), 1)
        self.assertEqual(len(self.find(("Units", "is blank"))), 1)
        north = self.find(("Site", "equals", "north"))
        self.assertEqual(len(north), 41)
        january = self.find(("Date", "between", "01/01/2025", "31/01/2025"))
        self.assertTrue(january and all(r[1].endswith("/01/2025") for r in january))
        both = self.find(("Site", "equals", "North"), ("Amount", ">", "99998"))
        either = self.find(("Site", "equals", "North"), ("Amount", ">", "99998"), any_one=True)
        self.assertEqual((len(both), len(either)), (1, 41))
        self.assertEqual(len(self.find(text="99999")), 1)

    def test_bad_conditions(self):
        for condition in (("Nothing", "equals", "1"), ("Site", ">", "1"), ("Amount", ">", "abc"), ("Site", "contains")):
            with self.assertRaises(table.Unreadable):
                self.find(condition)
        with self.assertRaises(table.Unreadable):
            self.find(*[("Units", "not blank")] * 4)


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

    def test_clean_and_compare(self):
        files = {"file": ("m.csv", MESSY)}
        r = self.c.post("/analytics/clean", headers=self.h, files=files)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("after", r.json())
        r = self.c.post("/analytics/clean/download", headers=self.h, files=files, data={"form": "csv"})
        self.assertIn("m%20-%20cleaned.csv", r.headers["content-disposition"])
        two = {"file": ("a.csv", CompareTests.OLD), "other": ("b.csv", CompareTests.NEW)}
        r = self.c.post("/analytics/compare", headers=self.h, files=two, data={"keys": '["ID"]'})
        self.assertEqual(r.json()["total"], 3, r.text)
        r = self.c.post("/analytics/compare/download", headers=self.h, files=two)
        self.assertEqual(r.content[:2], b"PK")
        for path in ("/analytics/clean", "/analytics/compare/download"):
            self.assertEqual(self.c.post(path, files=two).status_code, 401)

    def test_search_and_quality(self):
        self.assertIn("overall", self.post(self.h).json()["quality"])
        files, form = {"file": ("orders.csv", CSV)}, {"conditions": '[{"column": "Site", "op": "equals", "value": "East"}]'}
        r = self.c.post("/analytics/search", headers=self.h, files=files, data=form)
        self.assertEqual((r.json()["total"], r.json()["of"]), (40, 121), r.text)
        r = self.c.post("/analytics/search/download", headers=self.h, files=files, data=form)
        self.assertEqual(r.content[:2], b"PK")
        self.assertEqual(self.c.post("/analytics/search", files=files).status_code, 401)
