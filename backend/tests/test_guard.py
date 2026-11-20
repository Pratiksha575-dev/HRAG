"""Output guard + retrieval helpers. No database needed."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.guard import check_answer  # noqa: E402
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


if __name__ == "__main__":
    unittest.main()
