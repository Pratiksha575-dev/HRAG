"""The demo organisation: Meridian Institute for Applied Research (MIAR), a fictional applied-research institute
with three city labs (branches), three departments per lab, two projects per department.

Everything here is FICTIONAL (people, partners, figures). Documents live in content_*.py."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

ORG_NAME = "Meridian Institute for Applied Research"

# ------------------------------------------------------------------ labs, departments, people
# role: director | hod | employee.  username = first.last (lower case), same demo password for everybody.
LABS: Dict[str, dict] = {
    "Bengaluru Lab": {
        "focus": "Computing and autonomy",
        "director": "Dr. Meera Iyer",
        "depts": {
            "AI & Machine Learning": {"hod": "Dr. Rohan Mehta", "staff": ["Ananya Krishnan", "Vikram Nair"]},
            "Robotics & Autonomy": {"hod": "Dr. Sunita Rao", "staff": ["Arjun Shetty", "Priya Menon"]},
            "Embedded & Edge Systems": {"hod": "Dr. Karthik Subramanian", "staff": ["Neha Joshi", "Rahul Bhat"]},
        },
    },
    "Hyderabad Lab": {
        "focus": "Life sciences",
        "director": "Dr. Suresh Reddy",
        "depts": {
            "Genomics": {"hod": "Dr. Lakshmi Narayan", "staff": ["Divya Chowdary", "Imran Qureshi"]},
            "Drug Discovery": {"hod": "Dr. Farhan Siddiqui", "staff": ["Sneha Kulkarni", "Manoj Varma"]},
            "Clinical Research": {"hod": "Dr. Aditi Sharma", "staff": ["Rajesh Pillai", "Tanvi Desai"]},
        },
    },
    "Pune Lab": {
        "focus": "Materials and energy",
        "director": "Dr. Kavita Deshmukh",
        "depts": {
            "Battery Materials": {"hod": "Dr. Prakash Joshi", "staff": ["Siddharth Kulkarni", "Ishita Bapat"]},
            "Solar & Photonics": {"hod": "Dr. Nandini Patwardhan", "staff": ["Omkar Gokhale", "Radhika Apte"]},
            "Hydrogen & Fuel Cells": {"hod": "Dr. Vivek Bhide", "staff": ["Mrunal Phadke", "Yash Tilak"]},
        },
    },
}
HQ_PEOPLE = [("Dr. Anjali Rao", "Director General")]


def username(full_name: str) -> str:
    n = full_name.replace("Dr. ", "").strip().lower().split()
    return f"{n[0]}.{n[-1]}"


# ------------------------------------------------------------------ projects
# (external_id, name, lab, dept, lead, short description, participant departments in OTHER labs/depts)
Participant = Tuple[str, str]
PROJECTS: List[dict] = []


def _p(ext, name, lab, dept, lead, desc, participants: Optional[List[Participant]] = None):
    PROJECTS.append({"external_id": ext, "name": name, "branch": lab, "department": dept, "lead": lead,
                     "description": desc, "participants": participants or []})


# Bengaluru - AI & Machine Learning
_p("BLR-AI-01", "Grid Load Forecasting", "Bengaluru Lab", "AI & Machine Learning", "Dr. Rohan Mehta",
   "Day-ahead electricity demand forecasting for a state grid operator using temporal fusion transformers.",
   [("Pune Lab", "Battery Materials")])
_p("BLR-AI-02", "MediSum-IN Clinical Note Summarisation", "Bengaluru Lab", "AI & Machine Learning", "Ananya Krishnan",
   "On-premise summarisation of multilingual clinical notes for Indian hospitals.",
   [("Hyderabad Lab", "Clinical Research")])
# Bengaluru - Robotics & Autonomy
_p("BLR-RB-01", "PickMate Warehouse Picking Arm", "Bengaluru Lab", "Robotics & Autonomy", "Dr. Sunita Rao",
   "Vision-guided robotic arm that picks mixed items from cluttered warehouse bins.")
_p("BLR-RB-02", "AgriSwarm Crop-Scouting Drones", "Bengaluru Lab", "Robotics & Autonomy", "Arjun Shetty",
   "Coordinated drone swarm for early detection of crop stress.",
   [("Pune Lab", "Solar & Photonics")])
# Bengaluru - Embedded & Edge Systems
_p("BLR-ED-01", "MotorSense Vibration Sensor", "Bengaluru Lab", "Embedded & Edge Systems", "Dr. Karthik Subramanian",
   "Ultra-low-power wireless sensor that detects bearing faults in industrial motors.")
_p("BLR-ED-02", "SafeUpdate Secure OTA Framework", "Bengaluru Lab", "Embedded & Edge Systems", "Neha Joshi",
   "Secure over-the-air firmware update framework for constrained devices.",
   [("Pune Lab", "Hydrogen & Fuel Cells")])
# Hyderabad - Genomics
_p("HYD-GN-01", "Sickle Cell Variant Atlas", "Hyderabad Lab", "Genomics", "Dr. Lakshmi Narayan",
   "Population genomics study of sickle cell disease variants across five Indian regions.")
_p("HYD-GN-02", "GenoWatch Pathogen Surveillance", "Hyderabad Lab", "Genomics", "Divya Chowdary",
   "Rapid sequencing and analysis pipeline for hospital outbreak surveillance.")
# Hyderabad - Drug Discovery
_p("HYD-DD-01", "KIN-7 Kinase Inhibitor Programme", "Hyderabad Lab", "Drug Discovery", "Dr. Farhan Siddiqui",
   "Lead optimisation of a kinase inhibitor series for triple-negative breast cancer.")
_p("HYD-DD-02", "PEPTIDA Antibiotic Peptide Design", "Hyderabad Lab", "Drug Discovery", "Sneha Kulkarni",
   "Machine-learning guided design of antimicrobial peptides against resistant bacteria.",
   [("Bengaluru Lab", "AI & Machine Learning")])
# Hyderabad - Clinical Research
_p("HYD-CR-01", "SugarSmart Diabetes Lifestyle Trial", "Hyderabad Lab", "Clinical Research", "Dr. Aditi Sharma",
   "Randomised trial of a digital lifestyle programme for type 2 diabetes.")
_p("HYD-CR-02", "MediSum Clinical Validation Study", "Hyderabad Lab", "Clinical Research", "Rajesh Pillai",
   "Clinician-rated validation of AI-generated discharge summaries.",
   [("Bengaluru Lab", "AI & Machine Learning")])
# Pune - Battery Materials
_p("PUN-BT-01", "NaStore Sodium-Ion Cells", "Pune Lab", "Battery Materials", "Dr. Prakash Joshi",
   "Sodium-ion cell development for stationary grid storage.",
   [("Bengaluru Lab", "AI & Machine Learning")])
_p("PUN-BT-02", "SSE-Screen Solid Electrolyte Screening", "Pune Lab", "Battery Materials", "Ishita Bapat",
   "High-throughput screening of sulfide solid electrolytes.")
# Pune - Solar & Photonics
_p("PUN-SL-01", "TandemX Perovskite-Silicon Cells", "Pune Lab", "Solar & Photonics", "Dr. Nandini Patwardhan",
   "Perovskite-on-silicon tandem solar cells targeting 30 percent efficiency.")
_p("PUN-SL-02", "Agri-PV Baramati Pilot", "Pune Lab", "Solar & Photonics", "Omkar Gokhale",
   "Agrivoltaic pilot combining crops and solar panels on a working farm.",
   [("Bengaluru Lab", "Robotics & Autonomy")])
# Pune - Hydrogen & Fuel Cells
_p("PUN-HY-01", "ElectroH2 Low-Cost PEM Electrolyser", "Pune Lab", "Hydrogen & Fuel Cells", "Dr. Vivek Bhide",
   "Low-cost proton-exchange-membrane electrolyser stack for green hydrogen.")
_p("PUN-HY-02", "TowerCell Fuel-Cell Backup Power", "Pune Lab", "Hydrogen & Fuel Cells", "Mrunal Phadke",
   "Hydrogen fuel-cell backup power for remote telecom towers.",
   [("Bengaluru Lab", "Embedded & Edge Systems")])

PROJECT_BY_ID = {p["external_id"]: p for p in PROJECTS}

# ------------------------------------------------------------------ sharing (grants) set up by the seeder
# grantor (lab, dept) -> grantee ("dept", lab, dept) | ("branch", lab); optional project; level; days until expiry
GRANTS = [
    {"grantor": ("Pune Lab", "Battery Materials"), "grantee": ("dept", "Bengaluru Lab", "AI & Machine Learning"),
     "project": "PUN-BT-01", "level": "internal", "days": None,
     "why": "Grid-forecasting team needs NaStore cell dispatch behaviour."},
    {"grantor": ("Hyderabad Lab", "Genomics"), "grantee": ("dept", "Hyderabad Lab", "Drug Discovery"),
     "project": "HYD-GN-01", "level": "internal", "days": None,
     "why": "Target discovery uses the sickle cell variant atlas."},
    {"grantor": ("Pune Lab", "Solar & Photonics"), "grantee": ("branch", "Bengaluru Lab"),
     "project": "PUN-SL-02", "level": "internal", "days": None,
     "why": "Whole Bengaluru lab collaborates on Agri-PV sensing and drones."},
    {"grantor": ("Hyderabad Lab", "Clinical Research"), "grantee": ("dept", "Bengaluru Lab", "AI & Machine Learning"),
     "project": "HYD-CR-02", "level": "internal", "days": 45,
     "why": "Time-limited access during the MediSum validation window."},
]


# ------------------------------------------------------------------ content builders (used by content_*.py)
def P(text: str):
    return ("p", text)


def H(text: str):
    return ("h", text)


def UL(*items: str):
    return ("ul", list(items))


def TB(header: List[str], rows: List[List[str]], widths: Optional[List[int]] = None):
    return ("table", header, rows, widths) if widths else ("table", header, rows)


def MARK(tag: str):
    return ("mark", tag)


def doc(project: str, kind: str, level: str, title: str, subtitle: str, date: str, authors: str, blocks: list, *,
        shareable: bool = True, secret: Optional[Tuple[str, List[str]]] = None, slug: Optional[str] = None) -> dict:
    """secret = (a question that should reach this document, [strings that must never leak to unauthorised users])"""
    pr = PROJECT_BY_ID[project]
    meta = [("Project", f"{project} - {pr['name']}"), ("Department", f"{pr['department']}, {pr['branch']}"),
            ("Authors", authors), ("Date", date), ("Document type", kind)]
    if pr["participants"]:
        meta.insert(2, ("Collaborating units", "; ".join(f"{d} ({b})" for b, d in pr["participants"])))
    fname = f"{project}_{slug or kind.lower().replace(' ', '_').replace('&', 'and')}.pdf"
    return {"project": project, "kind": kind, "classification": level, "shareable": shareable, "title": title,
            "subtitle": subtitle, "date": date, "meta": meta, "blocks": blocks, "filename": fname,
            "lab": pr["branch"], "dept": pr["department"], "code": project, "secret": secret}
