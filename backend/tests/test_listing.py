"""Recognising "list the documents shared with me" and writing the reply (pure functions, no database)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import listing  # noqa: E402

LABELS = {"unit_department": "Department", "role_hq": "Headquarters", "level_internal": "Department",
          "level_public": "Institute-wide", "level_confidential": "Confidential"}


def row(name, dept_id, department, project=None, level="internal"):
    return {"id": name, "filename": name, "dept_id": dept_id, "department": department,
            "project_id": project and project.lower(), "project": project, "level": level}


ROWS = [row("pilot_pricing.pdf", "f", "Energy Lab / Fuel Cell Department", "MotorSense Vibration Sensor"),
        row("tank_notes.pdf", "f", "Energy Lab / Fuel Cell Department"),
        row("survey.pdf", "h", "River Lab / Hydrology Department", "River Basin Survey")]


def ask(question, rows=ROWS, is_hq=False):
    return listing.reply(question, listing.detect(question), rows, own_department="Vision Lab / Deep Learning Department",
                         labels=LABELS, is_hq=is_hq)


class DetectTests(unittest.TestCase):
    def test_requests_for_a_list_are_recognised(self):
        for q in ("list the documents shared with me", "What documents are shared with us?", "show shared files",
                  "hi, can you list all docs shared by fuel cell?", "which papers have been shared with my department",
                  "list the documents shared by fuelcell for motorsense vibration sensor project",
                  "did hydrology share any documents with us", "shared documents", "any new files shared with me?"):
            self.assertEqual(listing.detect(q), "shared", q)

    def test_what_we_gave_others_is_told_apart(self):
        for q in ("list the documents we shared with fuel cell", "which files did I share?",
                  "show documents shared by my department"):
            self.assertEqual(listing.detect(q), "outgoing", q)

    def test_questions_about_contents_are_left_to_the_search(self):
        for q in ("what does the shared pricing document say about fees?", "summarise the shared documents",
                  "what is the budget in the shared report?", "which shared files mention vibration?",
                  "list the main risks in the documents shared with me", "what is the MotorSense project about?",
                  "list the documents", "how was the pilot agreement document shared?"):
            self.assertIsNone(listing.detect(q), q)


class ReplyTests(unittest.TestCase):
    def names(self, found):
        return [r["filename"] for r in found.shown]

    def test_everything_shared_is_listed_by_project_with_unfiled_last(self):
        found = ask("list the documents shared with me")
        self.assertEqual(self.names(found), ["pilot_pricing.pdf", "survey.pdf", "tank_notes.pdf"])
        self.assertIn("3 documents are shared with you", found.text)
        self.assertIn("- survey.pdf, from River Lab / Hydrology Department (Department) [2]", found.text)
        self.assertLess(found.text.index("**River Basin Survey**"), found.text.index("**Not part of a project**"))

    def test_a_named_department_and_project_narrow_the_list(self):
        for q in ("list the documents shared by fuelcell for motorsense vibration sensor project",
                  "show the files shared from Fuel Cell on the MotorSense project", "documents shared for motorsense"):
            self.assertEqual(self.names(ask(q)), ["pilot_pricing.pdf"], q)
        self.assertEqual(self.names(ask("what files has fuel cell shared with dl")),
                         ["pilot_pricing.pdf", "tank_notes.pdf"])
        self.assertEqual(self.names(ask("documents shared by energy lab")), ["pilot_pricing.pdf", "tank_notes.pdf"])

    def test_a_departments_name_is_not_taken_for_a_project_with_the_same_words(self):
        rows = [*ROWS, row("stack_report.pdf", "f", "Energy Lab / Fuel Cell Department", "Fuel Cell Durability")]
        self.assertEqual(self.names(ask("what files did fuel cell share with dl", rows)),
                         ["stack_report.pdf", "pilot_pricing.pdf", "tank_notes.pdf"])
        self.assertEqual(self.names(ask("files shared by fuel cell for the fuel cell durability project", rows)),
                         ["stack_report.pdf"])

    def test_someone_who_shared_nothing_is_not_answered_with_other_peoples_files(self):
        for q in ("list documents shared by wind energy", "list documents shared by wind energy for motorsense",
                  "did wind energy share any documents with us"):
            found = ask(q)
            self.assertEqual(found.shown, [], q)
            self.assertIn("nothing shared with you by", found.text, q)

    def test_leftover_words_fall_back_to_the_search(self):
        self.assertIsNone(ask("which shared documents talk of bearing wear"))

    def test_nothing_shared_headquarters_and_long_lists(self):
        self.assertIn("Nothing from another department", ask("list shared documents", rows=[]).text)
        self.assertIn("already read every department", ask("list shared documents", is_hq=True).text)
        many = [row(f"f{i}.pdf", "f", "Energy Lab / Fuel Cell Department") for i in range(listing.SHOWN + 5)]
        found = ask("list shared documents", rows=many)
        self.assertEqual(len(found.shown), listing.SHOWN)
        self.assertIn(f"{len(many)} documents are shared with you", found.text)
        self.assertIn("newest", found.text)


if __name__ == "__main__":
    unittest.main()
