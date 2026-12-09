"""Excel and PowerPoint files: read as text (tables, charts, diagrams, notes), uploaded, labelled by hand and re-cut."""
import io
import unittest
from unittest import mock

try:
    from dbsetup import PW
    import office_samples as samples
except ImportError:
    from tests.dbsetup import PW
    from tests import office_samples as samples

from fastapi.testclient import TestClient  # noqa: E402
from psycopg import sql  # noqa: E402

from app import cli, db, office  # noqa: E402
from app.main import create_app  # noqa: E402


class ReadingTests(unittest.TestCase):
    def test_workbook_reads_tables_charts_notes_and_leaves_hidden_things_out(self):
        text, pictures = office.read_xlsx(samples.workbook())
        self.assertEqual(pictures, 0)
        for wanted in ("Sheet: Budget", "Item | Amount | Date", "Laptops | 1250.5 | 2024-03-31", "Share of budget | 0.1 | 25%",
                       "is a column chart with category axis “Quarter”, value axis “INR lakh”",
                       "series “Revenue”: Q1 = 10; Q2 = 12.5; Q3 = 15", "Figures are provisional", "B2: Includes tax"):
            self.assertIn(wanted, text)
        for hidden in ("secret column", "hidden row", "Private", "Sheet: Empty"):
            self.assertNotIn(hidden, text)

    def test_a_chart_that_keeps_only_cell_references_is_read_from_the_cells(self):
        text, _ = office.read_xlsx(samples.workbook_chart_without_cache())
        self.assertIn("series “Count”: Pumps = 12; Valves = 7.5", text)
        self.assertIn("category axis “Item”", text)

    def test_deck_reads_slides_tables_charts_diagrams_connections_and_notes(self):
        text, _ = office.read_pptx(samples.deck())
        for wanted in ("Slide 1: Grid Load Forecasting", "Review of results", "Slide 2: Results", "- Error fell by a third",
                       "- Peak hours improved most", "Model | MAPE\nTFT | 3.1", "series “MAPE”: TFT = 3.1; ARIMA = 4.8",
                       "- Director > Manager", "Collect data -> Train model", "Speaker notes: Mention the 2024 baseline."):
            self.assertIn(wanted, text)
        for left_out in ("Draft slide", "not for readers", "\n7\n"):
            self.assertNotIn(left_out, text)

    def test_a_picture_is_described_once_and_the_description_is_marked_as_automatic(self):
        with mock.patch("app.vision.enabled", return_value=True), \
                mock.patch("app.vision.describe", return_value="A bar chart: Q1 10, Q2 14.") as ask:
            text, pictures = office.read_pptx(samples.deck_with_picture(copies=2), pictures=True)
        self.assertEqual((pictures, ask.call_count), (1, 1))                 # the same bytes twice: one model call
        self.assertIn("described automatically", text)
        self.assertIn("A bar chart: Q1 10, Q2 14.", text)
        self.assertIn("Sales by quarter", text)                              # the alt text the author wrote
        with mock.patch("app.vision.enabled", return_value=False):
            self.assertEqual(office.read_pptx(samples.deck_with_picture(), pictures=True)[1], 0)

    def test_small_pictures_are_not_sent_to_the_model(self):
        with mock.patch("app.vision.enabled", return_value=True), mock.patch("app.vision.describe") as ask:
            office.read_pptx(samples.deck_with_picture(size=500), pictures=True)
        ask.assert_not_called()

    def test_a_file_that_is_not_a_workbook_is_refused(self):
        with self.assertRaises(Exception):
            office.read_xlsx(b"not a zip file")


class UploadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        cls.hq = cls.login("hq")
        branch = cls.post(cls.hq, "/org/branches", {"name": "Office Branch"})
        cls.dept = cls.post(cls.hq, "/org/departments", {"branch_id": branch["id"], "name": "Office Dept"})
        cls.post(cls.hq, "/org/users", {"username": "of_hod", "password": PW, "role": "hod", "dept_id": cls.dept["id"]})
        cls.hod = cls.login("of_hod")

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    @classmethod
    def login(cls, u):
        return cls.c.post("/auth/login", json={"username": u, "password": PW}).json()["access_token"]

    @classmethod
    def post(cls, tok, path, body):
        r = cls.c.post(path, json=body, headers={"Authorization": f"Bearer {tok}"})
        assert r.status_code < 300, r.text
        return r.json()

    def upload(self, name, data, **form):
        return self.c.post("/documents", data={"dept_id": self.dept["id"], **form}, files={"file": (name, io.BytesIO(data))},
                           headers={"Authorization": f"Bearer {self.hod}"})

    def extract(self, name, data):
        return self.c.post("/documents/extract", files={"file": (name, io.BytesIO(data))}, headers={"Authorization": f"Bearer {self.hod}"})

    def passages(self, filename):
        with db.connection() as conn:
            schema = conn.execute("SELECT rag_schema FROM departments WHERE id=%s", (self.dept["id"],)).fetchone()["rag_schema"]
            return conn.execute(sql.SQL("SELECT c.content, c.level FROM {}.chunks c JOIN documents d ON d.id = c.document_id "
                                        "WHERE d.filename = %s ORDER BY c.ordinal").format(sql.Identifier(schema)), (filename,)).fetchall()

    def test_a_workbook_and_a_deck_can_be_uploaded_and_their_chart_values_are_searchable_text(self):
        self.assertEqual(self.upload("budget.xlsx", samples.workbook()).status_code, 201)
        self.assertEqual(self.upload("review.pptx", samples.deck()).status_code, 201)
        self.assertIn("Q2 = 12.5", " ".join(p["content"] for p in self.passages("budget.xlsx")))
        self.assertIn("TFT = 3.1", " ".join(p["content"] for p in self.passages("review.pptx")))

    def test_paragraphs_of_a_deck_can_be_labelled_by_hand_and_keep_their_label_when_cut_again(self):
        text = self.extract("labelled.pptx", samples.deck()).json()["text"]
        notes = "Speaker notes: Mention the 2024 baseline."
        self.assertIn(notes, text)
        labelled = text.replace(notes, f"[[CONFIDENTIAL]]\n{notes}\n[[/CONFIDENTIAL]]")
        r = self.upload("labelled.pptx", samples.deck(), labelled_text=labelled, default_level="internal")
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["max_level"], "confidential")
        levels = {p["level"] for p in self.passages("labelled.pptx") if "baseline" in p["content"]}
        self.assertEqual(levels, {"confidential"})
        from app.reindex import reindex
        reindex(log=lambda m: None)
        again = self.passages("labelled.pptx")
        self.assertEqual({p["level"] for p in again if "baseline" in p["content"]}, {"confidential"})
        self.assertIn("internal", {p["level"] for p in again})

    def test_labelled_text_may_only_add_labels(self):
        text = self.extract("tamper.pptx", samples.deck()).json()["text"]
        r = self.upload("tamper.pptx", samples.deck(), labelled_text=text + "\n\nA made-up extra paragraph.")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.passages("tamper.pptx"), [])

    def test_preview_refuses_unknown_types_and_empty_files(self):
        self.assertEqual(self.extract("tool.exe", b"MZ").status_code, 415)
        self.assertEqual(self.extract("blank.txt", b"   ").status_code, 422)


if __name__ == "__main__":
    unittest.main()
