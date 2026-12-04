"""The 44 sample documents (data/demo_org) placed into three NIART laboratories, one in each of three research clusters,
so those three can be tested thoroughly:

    Centre for Artificial Intelligence (cai)            16 documents
    Energy Storage Research Laboratory (esrl)           14 documents
    Clinical Research & Innovation Centre (cric)        14 documents

Only placement lives here (no PDF code): which department owns each project, its team, partners and grants."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "demo_org"))
import org as demo  # noqa: E402

# sample project -> (NIART department, NIART project reference)
PLACE = {
    "BLR-AI-01": ("cai.ml", "CAI-ML-01"), "BLR-AI-02": ("cai.nlp", "CAI-NLP-01"),
    "BLR-RB-01": ("cai.vision", "CAI-CV-01"), "BLR-RB-02": ("cai.vision", "CAI-CV-02"),
    "BLR-ED-01": ("cai.dl", "CAI-DL-01"), "BLR-ED-02": ("cai.dl", "CAI-DL-02"),
    "HYD-GN-01": ("cric.evaluation", "CRIC-MTE-01"), "HYD-GN-02": ("cric.evaluation", "CRIC-MTE-02"),
    "HYD-DD-01": ("cric.translational", "CRIC-TM-01"), "HYD-DD-02": ("cric.translational", "CRIC-TM-02"),
    "HYD-CR-01": ("cric.trials", "CRIC-CT-01"), "HYD-CR-02": ("cric.trials", "CRIC-CT-02"),
    "PUN-BT-01": ("esrl.battery", "ESRL-BT-01"), "PUN-BT-02": ("esrl.battery", "ESRL-BT-02"),
    "PUN-SL-01": ("esrl.materials", "ESRL-EM-01"), "PUN-SL-02": ("esrl.materials", "ESRL-EM-02"),
    "PUN-HY-01": ("esrl.fuelcell", "ESRL-FC-01"), "PUN-HY-02": ("esrl.fuelcell", "ESRL-FC-02"),
}
# sample department -> the NIART department that stands in for it when it is merely mentioned
DEPARTMENT = {
    ("Bengaluru Lab", "AI & Machine Learning"): "cai.ml", ("Bengaluru Lab", "Robotics & Autonomy"): "cai.vision",
    ("Bengaluru Lab", "Embedded & Edge Systems"): "cai.dl", ("Hyderabad Lab", "Genomics"): "cric.evaluation",
    ("Hyderabad Lab", "Drug Discovery"): "cric.translational", ("Hyderabad Lab", "Clinical Research"): "cric.trials",
    ("Pune Lab", "Battery Materials"): "esrl.battery", ("Pune Lab", "Solar & Photonics"): "esrl.materials",
    ("Pune Lab", "Hydrogen & Fuel Cells"): "esrl.fuelcell",
}
LAB = {"Bengaluru Lab": "cai", "Hyderabad Lab": "cric", "Pune Lab": "esrl"}

# public project briefs given the two in-between levels, so all five can be tried
LEVELS = {("CAI-NLP-01", "Project Brief"): "cluster", ("CAI-CV-01", "Project Brief"): "lab",
          ("ESRL-EM-01", "Project Brief"): "cluster", ("ESRL-BT-02", "Project Brief"): "lab",
          ("CRIC-TM-02", "Project Brief"): "cluster", ("CRIC-MTE-02", "Project Brief"): "lab"}
SHARED_WITH_PARTNERS = {("CAI-CV-02", "Technical Report"), ("CRIC-CT-02", "Technical Report"),
                        ("ESRL-FC-02", "Technical Report")}
VIEW_ONLY = {("CAI-CV-01", "Pilot Agreement and Pricing"), ("ESRL-EM-01", "Industrial Partnership Terms")}


def partners(sample_project: dict) -> list:
    return [DEPARTMENT[tuple(x)] for x in sample_project["participants"]]


def projects() -> list:
    """Project records for org.json: owner, partners and team (Principal Investigator and a scientist of each side)."""
    out = []
    for p in demo.PROJECTS:
        dept, ref = PLACE[p["external_id"]]
        others = [d for d in partners(p) if d != dept]
        team = [{"username": f"pi.{dept}", "role": "pi"}, {"username": f"sci.{dept}", "role": "member"}]
        team += [{"username": f"pi.{d}", "role": "member"} for d in others]
        out.append({"key": ref, "name": p["name"], "reference": ref, "department": dept, "partners": others,
                    "description": p["description"], "team": team})
    return out


def grants() -> list:
    out = []
    for g in demo.GRANTS:
        source = DEPARTMENT[tuple(g["grantor"])]
        ref = PLACE[g["project"]][1]
        if g["grantee"][0] == "branch":
            to = {"unit": LAB[g["grantee"][1]]}
        else:
            target = DEPARTMENT[tuple(g["grantee"][1:])]
            if g["project"] == "HYD-CR-02":                   # the summarisation work sits in language processing
                target = "cai.nlp"
            to = {"department": target}
        out.append({"from": source, "to": to, "project": ref, "level": g["level"], **({"days": g["days"]} if g["days"] else {})})
    return out
