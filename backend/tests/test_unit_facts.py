"""Questions about clusters and laboratories, answered from the organisation's published descriptions. Pure: the
directory is read from the shipped DRDO file, no database and no model."""
import json
import unittest
from pathlib import Path

from app import orgfacts
from app.profile import DEFAULTS

ORG = json.loads((Path(__file__).resolve().parents[2] / "data" / "drdo" / "org.json").read_text(encoding="utf-8"))
LABELS = {**DEFAULTS, **{k: v for k, v in ORG["profile"].items() if v}}


def directory():
    return [{"id": u["key"], "name": u["name"], "kind": u["kind"], "code": u.get("code"), "parent_id": u.get("parent"),
             "town": u.get("town"), "about": u.get("about")} for u in ORG["units"]]


def person(role="employee", own="nmrl"):
    """What a member of staff sees: their own laboratory, with nothing else but the published directory."""
    mine = [{**u, "heads": [], "departments": []} for u in directory() if u["id"] == own]
    return orgfacts.View(role=role, units=mine, projects=[], dept_names={}, own_unit=own, own_dept=None,
                         members=lambda _: None, directory=directory())


def ask(question, view=None, history=()):
    found = orgfacts.detect(question)
    return orgfacts.reply(found, view or person(), LABELS, history) if found else None


class UnitQuestions(unittest.TestCase):
    def test_what_a_laboratory_does(self):
        for question in ("What does DMRL do?", "tell me about dmrl", "Can you tell me about the DMRL lab?",
                         "what is the Defence Metallurgical Research Laboratory", "give me information about DMRL",
                         "what is the full form of DMRL", "what work is done at DMRL"):
            text = ask(question)
            self.assertIsNotNone(text, question)
            self.assertIn("Defence Metallurgical Research Laboratory (DMRL)", text, question)
            self.assertIn("titanium", text, question)
            self.assertIn("Naval Systems & Materials Cluster", text, question)

    def test_a_cluster_and_its_laboratories(self):
        for question in ("tell me about the naval cluster", "what is NS&M", "what does the NS&M cluster do",
                         "about the naval systems and materials cluster"):
            text = ask(question)
            self.assertIsNotNone(text, question)
            self.assertIn("Naval Materials Research Laboratory (NMRL)", text, question)
        for question in ("how many labs are there in the naval cluster?", "how many laboratories does NS&M have"):
            self.assertIn("7 laboratories under the Naval Systems & Materials Cluster", ask(question) or "", question)
        listed = ask("list the labs in the naval cluster")
        self.assertIn("(DLJ)", listed)
        self.assertEqual(listed.count("\n- "), 7)
        self.assertIn("(GTRE)", ask("which labs come under the aeronautical cluster?"))

    def test_the_whole_organisation(self):
        self.assertIn("49 laboratories", ask("how many labs are there"))
        self.assertIn("7 technology clusters", ask("what is the number of clusters"))
        self.assertEqual(ask("list all clusters").count("\n- "), 7)
        self.assertIn("7 technology clusters and 49 laboratories", ask("what is DRDO?"))

    def test_which_cluster_and_where(self):
        self.assertIn("Naval Systems & Materials Cluster", ask("which cluster is NSTL in?"))
        self.assertIn("Aeronautical Systems Cluster", ask("GTRE belongs to which cluster"))
        self.assertIn("Visakhapatnam", ask("where is NSTL located?"))
        self.assertIn("Ambarnath", ask("where is my lab"))
        self.assertIn("Hyderabad", ask("where is it?", history=["tell me about DMRL"]))

    def test_which_laboratory_works_on_a_subject(self):
        self.assertIn("(NMRL)", ask("which lab works on anti-fouling coatings?"))
        self.assertIn("(GTRE)", ask("which laboratory develops gas turbine engines"))
        self.assertIn("(NPOL)", ask("which lab works on sonar"))
        self.assertIn("(CAIR)", ask("which labs are working on AI?"))

    def test_other_questions_go_to_the_documents(self):
        for question in ("what is the budget of DMRL?", "what is the coating loss of A-100", "tell me about the fatigue test",
                         "what is CDTRS", "which lab works on perpetual motion", "where is the test report",
                         "what does the report say", "explain the results", "what is your name"):
            self.assertIsNone(ask(question), question)

    def test_nothing_is_published_without_descriptions(self):
        quiet = person()
        quiet = orgfacts.View(**{**quiet.__dict__, "directory": ()})
        self.assertIsNone(ask("what does DMRL do?", quiet))
        self.assertIsNone(ask("which lab works on sonar", quiet))
        self.assertIn("1 laboratory", ask("how many labs are there", quiet))


class EchoedQuestion(unittest.TestCase):
    def test_the_question_written_back_is_not_part_of_the_answer(self):
        from app.chat_service import _without_echo
        self.assertEqual(_without_echo("When is safety week?\n\n- In March.", "When is safety week?"), "- In March.")
        self.assertEqual(_without_echo("Safety week is in March.", "When is safety week?"), "Safety week is in March.")
        self.assertEqual(_without_echo("When is safety week?", "When is safety week?"), "When is safety week?")


if __name__ == "__main__":
    unittest.main()
