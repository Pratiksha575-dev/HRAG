"""Output guard + retrieval helpers. No database needed."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.answering import mentions_risks  # noqa: E402
from app.guard import check_answer, check_summary  # noqa: E402
from app.policy import LeafScope, Level  # noqa: E402
from app.retrieval import _scope_sql, query_terms  # noqa: E402

SRC = "The clinic budget is 1,250,000 dollars for 2024. Contact info@health.org or see https://example.org/plan. Ref P123456."


class GuardTests(unittest.TestCase):
    def test_grounded_answer_passes(self):
        r = check_answer("The budget is $1,250,000 for 2024 [1]. Ref P123456.", SRC, 1)
        self.assertTrue(r.ok, r.reasons)

    def test_invented_figure_blocked(self):
        r = check_answer("The budget is 9,876,543 dollars [1].", SRC, 1)
        self.assertFalse(r.ok)
        self.assertTrue(any("9876543" in x.replace(",", "") for x in r.reasons))

    def test_small_prose_numbers_ignored(self):
        self.assertTrue(check_answer("There are 3 key points. 1. one 2. two", SRC, 1).ok)

    def test_invented_identifier_email_url_blocked(self):
        for bad in ("See P999999.", "Mail secret@corp.com.", "Open https://evil.example/x"):
            self.assertFalse(check_answer(bad, SRC, 1).ok, bad)

    def test_known_identifier_email_url_pass(self):
        self.assertTrue(check_answer("Mail info@health.org or https://example.org/plan [1]", SRC, 1).ok)

    def test_invalid_citations_stripped(self):
        r = check_answer("Fact [1] and fake [7].", SRC, 1)
        self.assertEqual(r.answer, "Fact [1] and fake .")
        self.assertFalse(r.ok)

    def test_decimal_in_sources(self):
        self.assertTrue(check_answer("Growth was 4.5% [1]", "Growth was 4.5% last year", 1).ok)
        self.assertFalse(check_answer("Growth was 4.6% [1]", "Growth was 4.5% last year", 1).ok)


class ContradictionTests(unittest.TestCase):
    SRC = "Field trial: the sensors ran for 40 days. The battery lasted 31 days. The pilot budget is confidential."

    def answer(self, draft):
        r = check_answer(draft, self.SRC, 1)
        self.assertTrue(r.ok, r.reasons)
        return r.answer

    def test_a_repeated_answer_and_a_denial_of_it_are_removed(self):
        draft = ("The battery lasted 31 days.\n\n- The battery lasted 31 days.\n"
                 "- No information on the battery life is available in the documents.")
        self.assertEqual(self.answer(draft), "The battery lasted 31 days.")
        for line in ("The battery life is not mentioned in the documents.", "No information is available in the documents.",
                     "The documents do not mention the battery."):
            self.assertEqual(self.answer("The battery lasted 31 days [1].\n- " + line), "The battery lasted 31 days [1].", line)

    def test_saying_that_something_else_is_missing_stays(self):
        for line in ("No information on the battery cost is available in the documents.",
                     "The documents do not mention the pilot budget.",
                     "No information on the battery supplier is available."):
            draft = "The battery lasted 31 days.\n- " + line
            self.assertEqual(self.answer(draft), draft, line)
        timeless = "The battery is a lithium cell.\n- No information on the battery life is available."
        self.assertEqual(check_answer(timeless, "The battery is a lithium cell.", 1).answer, timeless)

    def test_points_that_say_different_things_are_all_kept(self):
        draft = "The sensors ran for 40 days.\n- The battery lasted 31 days.\n- The sensors ran well for 40 days."
        self.assertEqual(self.answer(draft).count("\n- "), 2)


class RetrievalHelperTests(unittest.TestCase):
    def test_query_terms(self):
        self.assertEqual(query_terms("What is the Budget? budget!"), ["what", "is", "the", "budget"])
        self.assertEqual(query_terms("a ' | & ! ( ) :*"), [])       # no tsquery operators can get through

    def test_scope_sql_mirrors_policy(self):
        own = LeafScope("L", Level.INTERNAL, None, False, "own")
        pub = LeafScope("L", Level.PUBLIC, None, True, "public")
        grant = LeafScope("L", Level.INTERNAL, frozenset(["p1"]), True, "grant")
        clause, params = _scope_sql([own, pub, grant])
        self.assertEqual(clause.count("level <= %s::sensitivity"), 3)
        self.assertEqual(clause.count(" OR "), 2)
        self.assertEqual(params, ["internal", "public", "internal", ["p1"]])
        self.assertIn("COALESCE(project_id = ANY(%s::uuid[]), false)", clause)
        self.assertEqual(clause.count("shareable"), 2)
        self.assertNotIn("p1", clause)           # data only ever travels as parameters


class StripMarkupTests(unittest.TestCase):
    def test_echoed_source_markup_is_removed(self):
        from app.guard import check_answer, strip_markup
        raw = ('It lasts more than 3 years. [1]\n\n'
               '[1] <source id="1" document="a.pdf">Target battery life: 3 years or more.</source>')
        self.assertEqual(strip_markup(raw), "It lasts more than 3 years. [1]")
        g = check_answer(raw, "Target battery life: 3 years or more.", 1)
        self.assertTrue(g.ok)
        self.assertNotIn("<source", g.answer)
        self.assertEqual(strip_markup("a <source id='2'>b</source> c"), "a b c")

    def test_escaped_arrows_copied_from_the_sources_read_normally(self):
        from app.guard import strip_markup
        self.assertEqual(strip_markup("Prepare -&gt; Expose &amp; measure"), "Prepare -> Expose & measure")
        self.assertNotIn("<source", strip_markup("a &lt;source id='2'&gt;b&lt;/source&gt; c"))


SEALS = """| Material | Hardness at start | Hardness after 90 days | Compression set % |
|---|---|---|---|
| Nitrile | 70 | 78 | 24 |
| Viton | 75 | 77 | 11 |
| EPDM | 65 | 69 | 16 |"""
FINAL = """Specimen | Final adhesion (MPa) | Final loss (%)
Coating A-100 | 11.8 | 14
Coating B-200 | 15.2 | 8
Coating C-300 | 8.1 | 26"""


class TableClaimTests(unittest.TestCase):
    def test_a_wrong_direction_is_put_right_from_the_table(self):
        draft = ("After 90 days, the hardness of Nitrile increased to 78, Viton remained at 77, "
                 "and EPDM decreased to 69.")
        for check in (check_summary, check_answer):
            got = check(draft, SEALS + "\n90 days", 1).answer
            self.assertIn("Nitrile increased to 78", got)
            self.assertIn("Viton rose to 77", got)
            self.assertIn("EPDM rose to 69", got)

    def test_a_wrong_lowest_is_left_out_and_a_right_one_stays(self):
        draft = ("Coating A-100 had the lowest adhesion, with a loss of 14%. "
                 "Coating C-300 had the highest loss, 26%.")
        for check in (check_summary, check_answer):
            got = check(draft, FINAL, 1).answer
            self.assertNotIn("lowest adhesion", got)
            self.assertIn("Coating C-300 had the highest loss", got)

    def test_two_or_more_lines_about_what_is_not_said_go(self):
        source = "Safety week is held in the second week of March."
        draft = ("Safety week is held in the second week of March.\n\n"
                 "- The exact dates of safety week are not specified in the notice.\n"
                 "- The duration of safety week is not mentioned in the notice.")
        self.assertEqual(check_answer(draft, source, 1).answer, source)

    def test_a_point_that_only_says_the_answer_again_goes(self):
        source = "Safety week is held in the second week of March."
        draft = source + "\n\n- The second week of March is the specific time period for safety week."
        self.assertEqual(check_answer(draft, source, 1).answer, source)

    def test_risks_are_looked_for_in_the_project_passages(self):
        trial = {"text": "Highest loss: 26 percent. Next step: repeat.", "project_name": "Coating"}
        other = {"text": "A single supplier is a risk.", "project_name": "Seals"}
        self.assertFalse(mentions_risks([trial], [trial, other]))
        self.assertTrue(mentions_risks([trial], [{"text": "Delays are expected.", "project_name": "Coating"}]))


if __name__ == "__main__":
    unittest.main()
