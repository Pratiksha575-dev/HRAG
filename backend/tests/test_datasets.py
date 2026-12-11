"""A large sheet of readings: what it adds up to is computed from every row. Pure: no database, no model."""
import sys
import unittest
from pathlib import Path

from app import chunking, datasets, guard, parsing, summaries, tables

DRDO = Path(__file__).resolve().parents[2] / "data" / "drdo"
sys.path.insert(0, str(DRDO))
import build_experiment  # noqa: E402

NAME = "NM-T2_exposure_readings.xlsx"


def passages(text, name=NAME, document="d1"):
    return [{"chunk_id": str(i), "document_id": document, "filename": name, "project_name": None, "text": part}
            for i, part in enumerate(chunking.chunk_text(text))]


class LargeSheet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parts = passages(parsing.extract_text(NAME, (DRDO / "docs" / "nmrl" / NAME).read_bytes()))

    def ask(self, question):
        return datasets.answer(question, self.parts, first="d1")

    def test_the_whole_sheet_is_read_though_it_is_cut_into_passages(self):
        self.assertGreater(len(self.parts), 5)
        found = datasets.find(self.parts)
        self.assertEqual(len(found[0].rows), len(build_experiment.rows()))

    def test_in_a_project_summary_the_sheet_is_computed_not_given_to_the_model(self):
        from app import chat_service
        found = datasets.find(self.parts)
        whole = "\n\n".join(p["text"] for p in self.parts)
        self.assertTrue(datasets.is_mostly(found, whole))
        self.assertFalse(datasets.is_mostly(found, whole + "A long report around the table. " * 1000))
        note = {"filename": "note.txt", "text": "A note."}
        sheet = {"filename": NAME, "text": "", "computed": [datasets.overview(found[0], "")]}
        self.assertEqual(chat_service._for_model([note, sheet]), [note])
        text, charts = chat_service._findings([note, sheet])
        self.assertIn(f"**Readings in {NAME}** [2]", text)
        self.assertIn("S-079", text)
        self.assertNotIn("[1]", text)
        self.assertEqual([c["source"] for c in charts], [2, 2])
        self.assertEqual(chat_service._findings([sheet]), ("", []))     # alone, the model is given what was computed

    def test_an_overview_not_a_listing_of_rows(self):
        result = self.ask("Give me insights from the exposure readings")
        for expected in ("144 readings in 10 columns", "Viton (48)", "Nitrile changed most", "S-079",
                         "1 in elongation", "water temperature and salinity"):
            self.assertIn(expected, result.text)
        self.assertNotIn("S-001", result.text)
        self.assertLess(len(result.text.splitlines()), 30)
        self.assertEqual(len(result.charts), 2)

    def test_unusual_readings_alone_when_that_is_the_question(self):
        text = self.ask("Is there anything unusual in the exposure data?").text
        self.assertIn("S-079", text)
        self.assertIn("1 in elongation", text)
        self.assertNotIn("What stands out", text)

    def test_averages_and_rankings_are_by_group_and_stage(self):
        rows = build_experiment.rows()
        nitrile = [r[7] for r in rows if r[1] == "Nitrile"]
        self.assertIn(tables.fmt(round(sum(nitrile) / 48, 2)),
                      self.ask("What is the average tensile strength of Nitrile?").text)
        text = self.ask("Which material has the highest mass change at 120 days?").text
        self.assertTrue(text.startswith("Nitrile has the highest average mass change at 120 days"), text)
        chart = self.ask("Draw a chart of the elongation of each material").charts[0]
        self.assertIn("Elongation", chart["title"])
        self.assertEqual([s["name"] for s in chart["series"]], ["Viton", "Nitrile", "Silicone"])

    def test_which_changed_most_is_about_movement_not_level(self):
        text = self.ask("Which material degraded the most?").text
        self.assertTrue(text.startswith("Nitrile changed the most between 30 and 120 days"), text)
        self.assertTrue(self.ask("Which material degraded the least?").text.startswith("Viton changed the least"))
        text = self.ask("Which material lost the most tensile strength?").text
        self.assertTrue(text.startswith("Nitrile changed the most in tensile strength"), text)
        self.assertIn("144 readings", self.ask("What does this show?").text)
        note = passages("Viton changed least and is proposed for the next trial.", "seal note.txt", "d2")
        # no file chosen and another file matched first: naming what the sheet compares is enough
        self.assertIn("Nitrile changed the most",
                      datasets.answer("Which material degraded the most?", note + self.parts, first="d2").text)
        self.assertIsNone(datasets.answer("Which material changed least in the seal ageing note?", note + self.parts,
                                          first="d2"))

    def test_the_kind_of_chart_asked_for(self):
        self.assertEqual(self.ask("Draw a bar chart of tensile strength for each material").charts[0]["type"], "bar")
        shares = self.ask("Draw a pie chart of the readings by material").charts[0]
        self.assertEqual((shares["type"], shares["labels"], shares["series"][0]["values"]),
                         ("pie", ["Viton", "Nitrile", "Silicone"], [48, 48, 48]))
        for question, said in (("Draw a pie chart of tensile strength by material", "shares of one whole"),
                               ("Draw a scatter plot of hardness against elongation", "bar, line and pie charts only")):
            chart = self.ask(question).charts
            self.assertIn(said, tables.other_kind(question, chart))
        self.assertEqual(tables.other_kind("Plot tensile strength", self.ask("Plot tensile strength").charts), "")

    def test_links_are_found_inside_each_material_not_across_them(self):
        text = self.ask("Analyse the exposure data").text
        # over all materials together hardness and strength seem to rise together; within Nitrile they do not
        self.assertNotIn("Hardness and tensile strength rise", text)

    def test_other_questions_are_left_alone(self):
        self.assertIsNone(self.ask("What is the warranty period?"))
        self.assertIsNone(self.ask("What is the tensile strength of sample S-005?"))      # one row: tables.py
        report = passages("Summary of the trial. The coating held well.", "report.pdf", "d2")
        self.assertIsNone(datasets.answer("Summarise the project", report + self.parts, first="d2"))
        small = passages("Item | Cost\nPaint | 4\nRigs | 6", "budget.xlsx")
        self.assertIsNone(datasets.answer("Give me insights from the budget data", small, first="d1"))


class SummaryHeadings(unittest.TestCase):
    def test_no_part_is_asked_for_that_the_document_does_not_have(self):
        for word in ("Money", "Risks", "Next steps", "Results"):
            self.assertNotIn(word, summaries.EXPLAIN)

    def test_the_headings_offered_are_the_documents_own(self):
        text = "Purpose\nTo test seals.\nSea water exposure\nSeals sat for 90 days.\nExposure time (days)\n30 60 90"
        sources = [{"filename": "a.pdf", "text": text}]
        self.assertEqual(summaries.headings(sources), ["Purpose", "Sea water exposure"])
        said = summaries.messages("Summarise it", "summary", sources)[1]["content"]
        self.assertIn("Purpose; Sea water exposure", said)

    def test_numbered_sections_are_the_headings_when_there_are_any(self):
        text = "Test report\n\n1. Summary\n\nThree specimens were tested.\n\n2. Method\n\nShort label\n\nmore"
        self.assertEqual(summaries.headings([{"text": text}]), ["Summary", "Method"])

    def test_graph_tick_labels_are_not_given_to_the_model(self):
        text = ("Figure 1: Adhesion against time\n\n16.8 | Coating A-100\n16 | 15.7 | Coating C-300\n15.2\n\n"
                "Figure 1 shows adhesion falling with time.\n\nSpecimen | Final\nCoating A | 11.8")
        kept = summaries.without_graph_labels(text)
        self.assertNotIn("16.8 |", kept)
        for line in ("Figure 1: Adhesion against time", "falling with time.", "Coating A | 11.8"):
            self.assertIn(line, kept)


class SummaryGuard(unittest.TestCase):
    SOURCE = ("Nitrile hardness was 70 at start and 78 after 90 days. Viton changed least. "
              "Figure 1 shows adhesion falling with time for every coating.")

    def kept(self, answer):
        return guard.check_summary(answer, self.SOURCE, 1).answer

    def test_what_the_files_do_not_say_is_left_out(self):
        for added in ("The hardness of the materials decreased over time.",
                      "This suggests that Viton is part of a larger programme.",
                      "Nitrile hardness fell from 70 to 78."):
            self.assertNotIn(added, self.kept(f"Viton changed least. {added}"), added)

    def test_figures_compared_the_wrong_way_round_are_left_out(self):
        wrong = "Cycle H2 had a temperature of 510 C, which was also above 540 C."
        self.assertTrue(guard._wrong_way(wrong))
        source = "Cycle H3 gave 388 HV at 540 C. Cycle H2 was run at 510 C."
        self.assertNotIn("above 540", guard.check_answer(f"H3 gave 388 HV at 540 C. {wrong}", source, 1).answer)
        for fine in ("It reached 388 HV, more than 350 HV.", "It fell to 8 MPa after 120 days, below 10 MPa.",
                     "A loss of 5% for B-200, less than 14% for A-100.", "H2 was run at 510 C, below 540 C."):
            self.assertFalse(guard._wrong_way(fine), fine)

    def test_honest_paraphrase_stays(self):
        for said in ("The adhesion of the coatings fell as time went on.", "Nitrile hardness rose from 70 to 78.",
                     "Of the materials, Viton changed the least."):
            self.assertIn(said, self.kept(said), said)


if __name__ == "__main__":
    unittest.main()
