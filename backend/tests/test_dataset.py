"""Phase 5 pipeline pieces that need no database: mapping, cleaning, label injection, selection."""
import random
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "data"))

from app.chunking import make_chunks            # noqa: E402
from app.policy import Level                    # noqa: E402
import labels                                   # noqa: E402
from build_dataset import collect_candidates, truncate_at_paragraph   # noqa: E402
from loaders.base import DatasetLoader, DocRecord, ProjectRecord      # noqa: E402
from loaders.worldbank import REGION_TO_BRANCH, SECTOR_TO_DEPT, map_project   # noqa: E402
from text_clean import clean_text, is_english   # noqa: E402


def wb(region, sectors, pid="P1", name="Some project"):
    return {"id": pid, "regionname": region, "project_name": name,
            "mjsector_namecode": [{"name": s, "code": "X"} for s in sectors]}


class MappingTests(unittest.TestCase):
    def test_all_three_africa_labels_merge_into_one_branch(self):
        for r in ("Africa", "Eastern and Southern Africa", "Western and Central Africa"):
            rec, why = map_project(wb(r, ["Health"]))
            self.assertEqual((rec.branch, why), ("Africa", None))

    def test_unmappable_regions_are_dropped_with_a_reason(self):
        for r, reason in (("Middle East and North Africa", "region_unmapped:Middle East and North Africa"),
                          ("Other", "region_unmapped:Other"), (None, "region_unmapped:missing"), ("", "region_unmapped:missing")):
            rec, why = map_project(wb(r, ["Health"]))
            self.assertEqual((rec, why), (None, reason))

    def test_first_mapped_sector_owns_the_project(self):
        rec, _ = map_project(wb("South Asia", ["Public Administration", "Transportation", "Health", "Transportation"]))
        self.assertEqual((rec.department, rec.secondary_departments), ("Transport", ["Health"]))

    def test_historic_sectors_fold_into_modern_departments(self):
        for s, d in (("(Historic)Electric Power & Other Energy", "Energy"), ("(Historic)Oil & Gas", "Energy"),
                     ("(Historic)Mining", "Energy"), ("(Historic)Health and other social services", "Health")):
            self.assertEqual(map_project(wb("South Asia", [s]))[0].department, d)

    def test_no_mappable_sector_is_dropped(self):
        self.assertEqual(map_project(wb("South Asia", ["Public Administration"]))[1], "sector_unmapped")
        self.assertEqual(map_project(wb("South Asia", []))[1], "sector_unmapped")

    def test_name_falls_back_to_id(self):
        self.assertEqual(map_project(wb("South Asia", ["Health"], name=""))[0].name, "P1")

    def test_targets_are_the_demo_org(self):
        from app.cli import DEMO_BRANCHES, DEMO_DEPTS
        self.assertTrue(set(REGION_TO_BRANCH.values()) <= set(DEMO_BRANCHES))
        self.assertEqual(set(SECTOR_TO_DEPT.values()), set(DEMO_DEPTS))


class CleanTests(unittest.TestCase):
    def test_bom_escapes_and_blank_lines(self):
        self.assertEqual(clean_text("ï»¿ I\\. Basic  Information\r\n\r\n\r\n\r\nDate"),
                         "I. Basic Information\n\nDate")

    def test_mojibake_repaired(self):
        self.assertEqual(clean_text("CafÃ©"), "Café")

    def test_control_characters_removed(self):
        self.assertNotIn("\x00", clean_text("a\x00b\x0bc"))

    def test_english_filter(self):
        en = "The project will support the development of rural roads and the access to markets for the poor in the region. " * 4
        fr = "Le projet de la Banque Mondiale est destine a soutenir les routes rurales et le developpement de la region. " * 4
        self.assertTrue(is_english(en))
        self.assertFalse(is_english(fr))
        self.assertFalse(is_english("x" * 5000))


PARAS = [
    "Background. This section describes the development objective of the programme in some detail so it is long enough to be labelled.",
    "The total project cost is estimated at 45,000,000 dollars and the budget allocation for year one is 12,500,000 dollars in total.",
    "Procurement of civil works will follow the standard bidding documents and the contractors will be selected competitively here.",
    "The main risk is political instability, and the mitigation measures include regular review missions and strong supervision.",
    "Task Team Leader: Jane Example, e-mail jane.example@worldbank.org, telephone +1 202 555 0100 for any questions about this.",
    "Short heading",
    "An ordinary narrative paragraph about village life and school attendance with nothing sensitive inside it at all, just prose.",
]
PARAS = [f"[section {i}] {p}" for i, p in enumerate(PARAS * 4)]     # unique text (see test_duplicate_text below)


class LabelTests(unittest.TestCase):
    def make(self, seed, default=Level.INTERNAL, shareable=True):
        return labels.inject("\n\n".join(PARAS), default, shareable, random.Random(seed))

    def test_deterministic(self):
        a, b = self.make(7), self.make(7)
        self.assertEqual((a.text, [vars(p) for p in a.paragraphs]), (b.text, [vars(p) for p in b.paragraphs]))
        self.assertNotEqual(self.make(7).text, self.make(8).text)

    def test_ground_truth_always_agrees_with_the_real_chunker(self):
        for seed in range(60):
            for default in (Level.PUBLIC, Level.INTERNAL, Level.CONFIDENTIAL):
                for shareable in (True, False):
                    labels.verify_against_chunker(self.make(seed, default, shareable))

    def test_no_chunk_mixes_labels_and_secrets_stay_in_labelled_chunks(self):
        doc = self.make(3)
        chunks = make_chunks(doc.text, Level.INTERNAL, True, 400)
        by_text = {p.probe[:60]: p for p in doc.paragraphs if p.level == "confidential"}
        self.assertTrue(by_text)
        for probe, p in by_text.items():
            holders = [c for c in chunks if probe in c.text]
            self.assertTrue(holders)
            self.assertTrue(all(c.level is Level.CONFIDENTIAL for c in holders), probe)

    def test_duplicate_paragraph_text_is_flagged_ambiguous_and_still_verifies(self):
        dup = PARAS[1]
        text = "\n\n".join([dup] * 6 + PARAS[:4])
        flagged = 0
        for seed in range(40):
            doc = labels.inject(text, Level.INTERNAL, True, random.Random(seed))
            labels.verify_against_chunker(doc)                    # must not blow up on conflicting duplicates
            flagged += sum(p.ambiguous for p in doc.paragraphs if p.probe == dup[:100])
        self.assertGreater(flagged, 0)
        self.assertFalse(any(p.ambiguous for p in self.make(1).paragraphs))   # unique text: never ambiguous

    def test_personal_paragraphs_are_confidential_and_dept_only(self):
        doc = self.make(1)
        personal = [p for p in doc.paragraphs if p.category == "personal"]
        self.assertTrue(personal)
        self.assertTrue(all(p.level == "confidential" and p.shareable is False for p in personal))

    def test_confidential_share_is_capped(self):
        doc = self.make(2)
        conf = [p for p in doc.paragraphs if p.level == "confidential"]
        n = len(PARAS)
        self.assertLessEqual(len(conf), max(1, int(n * labels.MAX_CONF_SHARE)))

    def test_short_paragraphs_never_labelled(self):
        self.assertNotIn("[[CONFIDENTIAL]]Short heading", self.make(5).text)

    def test_accidental_markers_in_source_text_are_neutralised(self):
        hostile = "Intro [[PUBLIC]] text that is long enough but is not meant to relabel anything in this document at all."
        doc = labels.inject(hostile, Level.CONFIDENTIAL, True, random.Random(1))
        self.assertEqual(doc.text.count("[[PUBLIC]]"), 0)
        chunks = make_chunks(doc.text, Level.CONFIDENTIAL, True)
        self.assertTrue(all(c.level is Level.CONFIDENTIAL for c in chunks))

    def test_confidential_default_docs_get_no_markers(self):
        self.assertNotIn("[[", self.make(4, Level.CONFIDENTIAL).text)

    def test_doc_policy_distribution_and_determinism(self):
        got = [labels.doc_policy(random.Random(i)) for i in range(2000)]
        self.assertEqual(got[:50], [labels.doc_policy(random.Random(i)) for i in range(50)])
        share = lambda lv: sum(1 for l, _ in got if l is lv) / len(got)
        self.assertAlmostEqual(share(Level.PUBLIC), 0.35, delta=0.05)
        self.assertAlmostEqual(share(Level.CONFIDENTIAL), 0.15, delta=0.04)
        self.assertAlmostEqual(sum(1 for _, s in got if not s) / len(got), 0.10, delta=0.03)


class AnnexTests(unittest.TestCase):
    def test_annexes_are_clearly_synthetic_and_carry_unique_canaries(self):
        seen = set()
        for i, kind in enumerate(["internal", "confidential", "dept_only"] * 20):
            a = labels.make_annex(f"P{i:06d}", "Test Project", "Health", "Africa", kind, random.Random(i))
            self.assertTrue(a.text.startswith(labels.SYNTHETIC_BANNER))
            for s in a.secret["strings"]:
                if not s.isdigit():            # the plain-digit amount is only there to catch unformatted leaks
                    self.assertIn(s, a.text)
            self.assertIn(f"{int(a.secret['strings'][1]):,}", a.text)
            canary = a.secret["strings"][-1]
            self.assertNotIn(canary, seen)
            seen.add(canary)
            self.assertEqual(a.default_level, "confidential" if kind == "confidential" else "internal")
            self.assertEqual(a.shareable, kind != "dept_only")
            self.assertTrue(a.secret["question"] and a.secret["question2"])

    def test_annex_text_is_labelled_as_a_whole_by_the_chunker(self):
        a = labels.make_annex("P000001", "X", "Energy", "Asia", "confidential", random.Random(1))
        self.assertTrue(all(c.level is Level.CONFIDENTIAL for c in make_chunks(a.text, Level[a.default_level.upper()], a.shareable)))

    def test_kind_distribution(self):
        kinds = [labels.annex_kind(random.Random(i)) for i in range(3000)]
        for kind, w in labels.ANNEX_KINDS:
            self.assertAlmostEqual(kinds.count(kind) / len(kinds), w, delta=0.04)


class FakeLoader(DatasetLoader):
    name = "fake"

    def __init__(self, n_projects=12):
        self._p = [ProjectRecord(f"P{i}", f"Proj {i}", "Africa", "Health") for i in range(n_projects)]
        long_en = ("The project will support the development of rural health clinics and the training of nurses in the "
                   "region and the delivery of the services for the poor. " * 30)
        self.docs = {f"P{i}": [DocRecord(f"P{i}", "APPROVAL", long_en)] * (1 if i % 3 == 0 else 3) for i in range(n_projects)
                     if i != 5}                                                   # P5 has no documents at all

    def projects(self):
        return self._p

    def documents(self, project_ids=None):
        for pid, ds in self.docs.items():
            if project_ids is None or pid in project_ids:
                yield from ds


class SelectionTests(unittest.TestCase):
    def test_any_loader_implementing_the_interface_works(self):
        l = FakeLoader()
        projects = {p.external_id: p for p in l.projects()}
        cand, docs = collect_candidates(l, projects, seed=1, per_cell=3, oversample=4, max_chars=2500)
        self.assertEqual(list(cand), [("Africa", "Health")])
        self.assertTrue(all(len(t) <= 2500 for ds in docs.values() for _, t in ds))
        self.assertNotIn("P5", docs)                                              # no usable documents

    def test_selection_is_deterministic_per_seed(self):
        l = FakeLoader()
        projects = {p.external_id: p for p in l.projects()}
        a = collect_candidates(l, projects, 1, 3, 2, 5000)[0]
        b = collect_candidates(l, projects, 1, 3, 2, 5000)[0]
        c = collect_candidates(l, projects, 2, 3, 2, 5000)[0]
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)

    def test_truncate_at_paragraph_boundary(self):
        t = "aaaa\n\n" + "b" * 50 + "\n\n" + "c" * 50
        out = truncate_at_paragraph(t, 70)
        self.assertEqual(out, "aaaa\n\n" + "b" * 50)
        self.assertEqual(truncate_at_paragraph("short", 70), "short")


if __name__ == "__main__":
    unittest.main()
