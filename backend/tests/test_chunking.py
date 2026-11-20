"""Chunking, parsing and embedding helpers. No database needed."""
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402

from app.chunking import chunk_text, make_chunks, parse_segments  # noqa: E402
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
