"""Chunking, parsing and embedding helpers. No database needed."""
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from app.chunking import chunk_text, embedding_text, make_chunks, parse_segments  # noqa: E402
from app.embeddings import FakeEmbedder, from_bytes, to_bytes  # noqa: E402
from app.parsing import UnsupportedFile, extract_text  # noqa: E402
from app.policy import Level  # noqa: E402

I, C, P = Level.INTERNAL, Level.CONFIDENTIAL, Level.PUBLIC


def levels(text, default=I, shareable=True, **kw):
    return [(c.text, c.level, c.shareable) for c in make_chunks(text, default, shareable, **kw)]


class MarkerTests(unittest.TestCase):
    def test_default_applies_without_markers(self):
        self.assertEqual(levels("Hello world."), [("Hello world.", I, True)])

    def test_markers_label_and_are_stripped(self):
        out = levels("open [[CONFIDENTIAL]]secret budget[[/CONFIDENTIAL]] open again")
        self.assertEqual(out, [("open", I, True), ("secret budget", C, True), ("open again", I, True)])
        self.assertFalse(any("[[" in t for t, _, _ in out))

    def test_case_insensitive_and_spaced(self):
        out = levels("[[ confidential ]]x[[ /Confidential ]] y [[Public]]z[[/PUBLIC]]")
        self.assertEqual(out, [("x", C, True), ("y", I, True), ("z", P, True)])

    def test_dept_only_variants(self):
        for tag in ("DEPT-ONLY", "dept_only", "Dept Only", "deptonly"):
            out = levels(f"a [[{tag}]]b[[/{tag}]] c")
            self.assertEqual(out, [("a", I, True), ("b", I, False), ("c", I, True)], tag)

    def test_dept_only_default_stays_dept_only(self):
        self.assertTrue(all(not s for _, _, s in levels("a [[PUBLIC]]b[[/PUBLIC]]", shareable=False)))

    def test_nested_markers_restore_outer_label(self):
        out = levels("[[CONFIDENTIAL]]a [[DEPT-ONLY]]b[[/DEPT-ONLY]] c[[/CONFIDENTIAL]] d")
        self.assertEqual(out, [("a", C, True), ("b", C, False), ("c", C, True), ("d", I, True)])

    def test_nested_marker_cannot_downgrade(self):
        out = levels("[[CONFIDENTIAL]]a [[PUBLIC]]b[[/PUBLIC]] c[[/CONFIDENTIAL]]")
        self.assertTrue(all(lv is C for _, lv, _ in out))

    def test_unmatched_open_runs_to_end(self):
        out = levels("start [[CONFIDENTIAL]] secret to the end")
        self.assertEqual(out, [("start", I, True), ("secret to the end", C, True)])

    def test_unmatched_close_is_ignored(self):
        self.assertEqual(levels("a [[/CONFIDENTIAL]] b"), [("a", I, True), ("b", I, True)])

    def test_secret_only_in_confidential_chunks(self):
        secret = "ZEBRA-4417-SECRET"
        text = (("public intro paragraph. " * 40) + "\n\n"
                f"[[CONFIDENTIAL]]The contract value is {secret}. " + ("details " * 300) +
                "[[/CONFIDENTIAL]]\n\n" + ("closing remarks. " * 40))
        chunks = make_chunks(text, I, True, 300)
        with_secret = [c for c in chunks if secret in c.text]
        self.assertTrue(with_secret)
        self.assertTrue(all(c.level is C for c in with_secret))
        self.assertTrue(all(c.level is I for c in chunks if secret not in c.text and "details" not in c.text))
        # a chunk never mixes labels: every chunk text comes from exactly one segment
        segs = parse_segments(text, I, True)
        for c in chunks:
            owners = [s for s in segs if c.text in s.text]
            self.assertEqual(len(owners), 1)
            self.assertEqual((owners[0].level, owners[0].shareable), (c.level, c.shareable))


class SplitTests(unittest.TestCase):
    def test_long_paragraph_is_split_within_limit(self):
        para = " ".join(f"Sentence number {i} is here." for i in range(200))
        chunks = chunk_text(para, 300)
        self.assertGreater(len(chunks), 5)
        self.assertTrue(all(len(c) <= 300 for c in chunks))

    def test_text_without_sentence_boundaries_uses_windows(self):
        chunks = chunk_text("x" * 2500, 900)
        self.assertTrue(all(len(c) <= 900 for c in chunks))
        self.assertGreaterEqual(len(chunks), 3)

    def test_short_paragraphs_are_merged(self):
        self.assertEqual(len(chunk_text("one\n\ntwo\n\nthree", 900)), 1)

    def test_empty_text_yields_nothing(self):
        self.assertEqual(make_chunks("  \n\n  ", I), [])
        self.assertEqual(make_chunks("[[CONFIDENTIAL]][[/CONFIDENTIAL]]", I), [])


class WholeMeaningTests(unittest.TestCase):
    """A passage must read correctly on its own."""

    def test_a_cut_never_follows_a_title_or_an_initial(self):
        p = "The review covered hiring in detail. " * 7 + "It was approved by Dr. A. Meera Iyer on Monday. " \
            + "More follows next quarter. " * 8
        for size in range(250, 340, 7):
            chunks = chunk_text(p, size)
            self.assertTrue(any("approved by Dr. A. Meera Iyer on Monday." in c for c in chunks), (size, chunks))

    def test_an_overlong_sentence_is_cut_between_words(self):
        chunks = chunk_text(" ".join(f"item{i:04d}" for i in range(400)), 300)
        self.assertTrue(all(len(c) <= 300 and all(len(w) == 8 for w in c.split()) for c in chunks), chunks[:2])

    def test_wrapped_lines_are_not_cut_in_mid_sentence(self):
        sentence = "The pump was inspected by the maintenance team and found to be in\nworking order after the repair."
        chunks = chunk_text("\n".join([sentence] * 12), 300)
        for c in chunks:
            self.assertTrue(c.startswith("The pump") and c.endswith("repair."), c)

    def test_a_long_table_repeats_its_column_names_and_keeps_rows_whole(self):
        table = "Part | Supplier | Cost\n" + "\n".join(f"Gasket {i} | Supplier {i} | INR {100 + i}" for i in range(60))
        chunks = chunk_text(table, 300)
        self.assertGreater(len(chunks), 3)
        for c in chunks:
            self.assertEqual(c.split("\n")[0], "Part | Supplier | Cost")
            self.assertTrue(all(line.count(" | ") == 2 for line in c.split("\n")), c)

    def test_a_section_running_on_keeps_its_heading(self):
        chunks = chunk_text("4. Risks\n\n" + "\n\n".join(f"Risk {i}: the supply may slip by a month." for i in range(30)), 300)
        self.assertGreater(len(chunks), 3)
        self.assertTrue(all(c.startswith("4. Risks\n\n") for c in chunks), chunks)

    def test_a_heading_follows_into_a_restricted_part_but_never_out_of_it(self):
        out = levels("Price terms\n\n[[CONFIDENTIAL]]\n\nThe fee is five lakh.\n\n[[/CONFIDENTIAL]]")
        self.assertIn(("Price terms\n\nThe fee is five lakh.", C, True), out)
        out = levels("[[CONFIDENTIAL]]\n\nProject Falcon buyout\n\nThe fee is five.\n\n[[/CONFIDENTIAL]]\n\nGeneral notes follow.")
        self.assertEqual(out[-1], ("General notes follow.", I, True))
        out = levels("[[DEPT-ONLY]]\n\nHidden codename\n\nStays here.\n\n[[/DEPT-ONLY]]\n\nGeneral notes follow.")
        self.assertEqual(out[-1], ("General notes follow.", I, True))

    def test_vectors_carry_the_project_and_file_names(self):
        self.assertEqual(embedding_text("body", "AB-01_status_report.pdf", "Falcon"),
                         "Falcon - AB-01 status report\n\nbody")


NIART_DOCS = Path(__file__).resolve().parents[2] / "data" / "niart" / "docs"


def niart(name):
    return extract_text(name, next(NIART_DOCS.rglob(name)).read_bytes())


class ReadingOrderTests(unittest.TestCase):
    def test_word_table_stays_in_place_and_inside_its_marker(self):
        import docx
        d = docx.Document()
        d.add_paragraph("Open introduction.")
        d.add_paragraph("[[CONFIDENTIAL]]")
        t = d.add_table(rows=2, cols=2)
        for r, values in enumerate((("Buyer", "Price"), ("Acme", "INR 5 crore"))):
            t.cell(r, 0).text, t.cell(r, 1).text = values
        d.add_paragraph("[[/CONFIDENTIAL]]")
        d.add_paragraph("Open closing words.")
        buf = io.BytesIO()
        d.save(buf)
        chunks = make_chunks(extract_text("t.docx", buf.getvalue()), I)
        self.assertEqual([c.level for c in chunks if "INR 5 crore" in c.text], [C])
        self.assertEqual([c.level for c in chunks], [I, C, I])

    def test_spreadsheet_rows_stay_whole_under_the_column_names(self):
        data = "item,note,cost\n" + "".join(f'Pump {i},"spare, boxed",{1000 + i}\n' for i in range(80))
        chunks = chunk_text(extract_text("a.csv", data.encode("utf-8-sig")), 300)
        for c in chunks:
            self.assertEqual(c.split("\n")[0], "item | note | cost")
            self.assertTrue(all(line.count(" | ") == 2 for line in c.split("\n")), c)

    def test_two_columns_are_read_one_after_the_other(self):
        from fpdf import FPDF
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Helvetica", size=10)
        for x, words in ((10, "The sodium cells passed every safety test during the spring trial period and were "
                              "then sent to the partner laboratory for a longer cycling study."),
                         (110, "The hydrogen stack failed twice during commissioning and has been returned to the "
                               "supplier, who has promised a replacement membrane assembly.")):
            pdf.set_xy(x, 25)
            pdf.multi_cell(90, 5, words)
        text = " ".join(extract_text("c.pdf", bytes(pdf.output())).split())
        self.assertIn("passed every safety test during the spring trial period and were then sent", text)
        self.assertIn("failed twice during commissioning and has been returned to the supplier", text)

    def test_sentence_over_a_page_break_is_whole(self):
        self.assertIn("so a storage planner can size reserves.", niart("CAI-ML-01_technical_report.pdf"))

    def test_crowded_and_wrapped_table_cells(self):
        self.assertIn("Controller firmware 212 KB | 212 KB | 27 KB | 87.3 percent", niart("CAI-DL-02_technical_report.pdf"))
        self.assertIn("Capacity at minus 10 degrees Celsius | 75 percent | 81 percent",
                      niart("ESRL-BT-01_technical_report.pdf"))
        self.assertIn("Participants reaching HbA1c below 7 percent | 27 percent | 11 percent",
                      niart("CRIC-CT-01_interim_analysis_report.pdf"))

    def test_page_number_footer_is_dropped_even_when_run_into_the_text(self):
        self.assertNotRegex(niart("CAI-NLP-01_staffing_review.pdf"), r"Page\s*\d+\s*/")


class ParserTests(unittest.TestCase):
    def test_txt(self):
        self.assertEqual(extract_text("a.TXT", "héllo".encode()), "héllo")

    def test_unsupported(self):
        with self.assertRaises(UnsupportedFile):
            extract_text("a.exe", b"x")

    def test_docx(self):
        import docx
        d = docx.Document()
        d.add_paragraph("Paragraph one about water.")
        d.add_paragraph("[[CONFIDENTIAL]]Hidden budget[[/CONFIDENTIAL]]")
        t = d.add_table(rows=1, cols=2)
        t.rows[0].cells[0].text, t.rows[0].cells[1].text = "cellA", "cellB"
        buf = io.BytesIO()
        d.save(buf)
        text = extract_text("x.docx", buf.getvalue())
        self.assertIn("Paragraph one about water.", text)
        self.assertIn("cellA | cellB", text)
        self.assertEqual([c.level for c in make_chunks(text, I)], [I, C, I])

    def test_pdf(self):
        from fpdf import FPDF
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Helvetica", size=12)
        pdf.multi_cell(0, 8, "Rural electrification report. Solar mini grids.")
        text = extract_text("r.pdf", bytes(pdf.output()))
        self.assertIn("Rural electrification", text)

    def test_corrupt_pdf_raises(self):
        with self.assertRaises(Exception):
            extract_text("bad.pdf", b"not a pdf")


class EmbeddingTests(unittest.TestCase):
    def test_fake_similarity(self):
        e = FakeEmbedder()
        d = e.embed_documents(["malaria clinics in rural districts", "highway construction budget"])
        q = e.embed_query("malaria clinics")
        self.assertGreater(float(q @ d[0]), float(q @ d[1]) + 0.2)
        self.assertAlmostEqual(float(np.linalg.norm(d[0])), 1.0, places=5)

    def test_fake_is_deterministic(self):
        e = FakeEmbedder()
        self.assertTrue(np.array_equal(e.embed_query("same text"), e.embed_query("same text")))

    def test_bytes_round_trip(self):
        v = FakeEmbedder().embed_query("round trip")
        b = to_bytes(v)
        self.assertIsInstance(b, bytes)
        self.assertEqual(len(b), 4 * len(v))
        self.assertTrue(np.array_equal(from_bytes(memoryview(b)), v))


if __name__ == "__main__":
    unittest.main()
