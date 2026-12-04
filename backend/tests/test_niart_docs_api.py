"""The 44 sample documents inside NIART (data/niart): loaded through the importer, then no planted fact may reach
anyone who may not read it, and the levels, partner sharing and downloads behave as labelled."""
import json
import unittest
from pathlib import Path

try:
    from dbsetup import PW
except ImportError:
    from tests.dbsetup import PW

from fastapi.testclient import TestClient  # noqa: E402

from app import cli, db, importer  # noqa: E402
from app.main import create_app  # noqa: E402

NIART = Path(__file__).resolve().parents[2] / "data" / "niart"
MANIFEST = json.loads((NIART / "manifest.json").read_text(encoding="utf-8"))
CLUSTER_OF = {"cai": "computing", "esrl": "energy", "cric": "health"}


def people_to_load(spec):
    """The three laboratories with documents, their management, and a few outsiders (all 587 would only be slower)."""
    keep = {"dg.niart", "head.hr", "staff.audit", "head.crl.network", "sci.crl.network", "dir.rasl",
            "head.rasl.robotics", "sci.rasl.robotics", "head.nmrl.ferrous"}
    for lab, cluster in CLUSTER_OF.items():
        keep |= {f"dir.{lab}", f"dg.{cluster}"}
    return [p for p in spec["people"]
            if p["username"] in keep or str(p.get("department", "")).split(".")[0] in CLUSTER_OF]


class NiartDocumentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = TestClient(create_app())
        cls.c = cls.ctx.__enter__()
        with db.connection() as conn:
            cli.bootstrap_hq(conn, "hq", PW)
        spec = importer.read(NIART)
        spec["people"] = people_to_load(spec)
        cls.people = {p["username"]: p for p in spec["people"]}
        cls.stats = importer.run(spec, PW)
        cls.tok = {}

    @classmethod
    def tearDownClass(cls):
        cls.ctx.__exit__(None, None, None)

    def h(self, who):
        if who not in self.tok:
            r = self.c.post("/auth/login", json={"username": who, "password": PW})
            self.assertEqual(r.status_code, 200, who)
            self.tok[who] = {"Authorization": f"Bearer {r.json()['access_token']}"}
        return self.tok[who]

    def doc(self, project, ending):
        docs = self.c.get("/documents", headers=self.h("dg.niart")).json()
        return next(d for d in docs if d["filename"] == f"{project}_{ending}.pdf")

    def test_all_44_documents_are_loaded_into_three_laboratories(self):
        self.assertEqual((self.stats["documents"], self.stats["failed"], self.stats["projects"], self.stats["grants"]),
                         (44, [], 18, 4))
        count = {lab: sum(1 for m in MANIFEST if m["lab"] == lab) for lab in CLUSTER_OF}
        self.assertEqual(count, {"cai": 16, "esrl": 14, "cric": 14})
        self.assertEqual({d["max_level"] for d in self.c.get("/documents", headers=self.h("dg.niart")).json()},
                         {"public", "cluster", "lab", "internal", "confidential"})

    def test_no_planted_fact_reaches_anyone_who_may_not_read_it(self):
        leaks, reached = [], set()
        for m in MANIFEST:
            secret = m["secret"]
            if not secret:
                continue
            allowed = {"dg.niart", f"head.{m['department']}", f"pi.{m['department']}", f"dir.{m['lab']}",
                       f"dg.{CLUSTER_OF[m['lab']]}"}
            whole = m["default_level"] == "confidential" or not m["shareable"]
            for who in self.people:
                r = self.c.post("/chat", json={"message": secret["question"]}, headers=self.h(who))
                self.assertEqual(r.status_code, 200, r.text)
                r = r.json()
                hit = [s for s in secret["strings"] if s in json.dumps(r)]
                cited = whole and any(c.get("filename") == m["filename"] for c in r["citations"])
                if who in allowed:
                    if r["status"] == "answered" and any(c.get("filename") == m["filename"] for c in r["citations"]):
                        reached.add(m["filename"])
                elif hit or cited:
                    leaks.append((who, m["filename"], hit))
        self.assertEqual(leaks, [])
        self.assertEqual(len(reached), sum(1 for m in MANIFEST if m["secret"]), "an authorised person could not reach a fact")

    def test_cluster_and_laboratory_documents_reach_exactly_their_audience(self):
        view = lambda who, d: self.c.get(f"/documents/{d['id']}/view", headers=self.h(who)).status_code
        cluster = self.doc("CAI-NLP-01", "project_brief")          # cluster level, in the computing cluster
        self.assertEqual(view("sci.rasl.robotics", cluster), 200)  # another laboratory, same cluster
        self.assertEqual(view("sci.cric.trials", cluster), 404)    # another cluster
        lab = self.doc("CAI-CV-01", "project_brief")               # laboratory level
        self.assertEqual(view("sci.cai.dl", lab), 200)
        self.assertEqual(view("sci.rasl.robotics", lab), 404)

    def test_partner_sharing_and_download(self):
        shared = self.doc("CAI-CV-02", "technical_report")         # partners: the energy materials department
        get = lambda who: self.c.get(f"/documents/{shared['id']}/download", headers=self.h(who))
        self.assertEqual(get("pi.esrl.materials").status_code, 200)
        self.assertTrue(get("pi.esrl.materials").content.startswith(b"%PDF"))
        self.assertEqual(get("sci.cric.trials").status_code, 404)
        pricing = self.doc("CAI-CV-01", "pilot_agreement_and_pricing")                 # view only
        self.assertEqual(self.c.get(f"/documents/{pricing['id']}/download", headers=self.h("dir.cai")).status_code, 200)
        self.assertEqual(self.c.get(f"/documents/{pricing['id']}/download", headers=self.h("dg.niart")).status_code, 200)
        self.assertEqual(self.c.get(f"/documents/{pricing['id']}/download", headers=self.h("pi.cai.vision")).status_code, 403)


if __name__ == "__main__":
    unittest.main()
