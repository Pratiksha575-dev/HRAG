"""Writes data/drdo/org.json: DRDO as the organisation, its technology clusters and their laboratories.

Only what DRDO publishes is here: the cluster and laboratory names (with the town of each, which is kept in
`TOWN` for the documentation). Departments, projects and people of the laboratories are NOT public, so none are
invented (except the TEST ones of NMRL and DMRL below): they are fed later by CSV (data/README_IMPORT.md, or Administration > Settings > Import your organisation).
Headquarters keeps the accounts that already exist (an import never removes them), so sign in as before.

The cluster each laboratory belongs to follows DRDO's published technology clusters as far as the public pages show
them; check the list against your own records and edit it (Administration > Structure, or the CSV) where it differs.

Run from the repository root:  python data\\drdo\\build_drdo.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

# (key, name, [(key, code, name, town), ...])
CLUSTERS = [
    ("aero", "Aeronautical Systems Cluster", [
        ("ade", "ADE", "Aeronautical Development Establishment", "Bengaluru"),
        ("adrde", "ADRDE", "Aerial Delivery Research & Development Establishment", "Agra"),
        ("atr", "ATR", "Aeronautical Test Range", "Chitradurga"),
        ("cabs", "CABS", "Centre for Airborne Systems", "Bengaluru"),
        ("casdic", "CASDIC", "Combat Aircraft Systems Development & Integration Centre", "Bengaluru"),
        ("cemilac", "CEMILAC", "Centre for Military Airworthiness & Certification", "Bengaluru"),
        ("gtre", "GTRE", "Gas Turbine Research Establishment", "Bengaluru"),
    ]),
    ("ace", "Armament & Combat Engineering Systems Cluster", [
        ("arde", "ARDE", "Armament Research & Development Establishment", "Pune"),
        ("cvrde", "CVRDE", "Combat Vehicles Research & Development Establishment", "Chennai"),
        ("hemrl", "HEMRL", "High Energy Materials Research Laboratory", "Pune"),
        ("pxe", "PXE", "Proof & Experimental Establishment", "Balasore"),
        ("rde", "R&DE(E)", "Research & Development Establishment (Engineers)", "Pune"),
        ("tbrl", "TBRL", "Terminal Ballistics Research Laboratory", "Chandigarh"),
        ("vrde", "VRDE", "Vehicles Research & Development Establishment", "Ahmednagar"),
        ("cfees", "CFEES", "Centre for Fire, Explosive & Environment Safety", "Delhi"),
        ("chess", "CHESS", "Centre for High Energy Systems & Sciences", "Hyderabad"),
        ("dtrl", "DTRL", "Defence Terrain Research Laboratory", "Delhi"),
    ]),
    ("ecs", "Electronics & Communication Systems Cluster", [
        ("dare", "DARE", "Defence Avionics Research Establishment", "Bengaluru"),
        ("deal", "DEAL", "Defence Electronics Applications Laboratory", "Dehradun"),
        ("dlrl", "DLRL", "Defence Electronics Research Laboratory", "Hyderabad"),
        ("irde", "IRDE", "Instruments Research & Development Establishment", "Dehradun"),
        ("lastec", "LASTEC", "Laser Science & Technology Centre", "Delhi"),
        ("lrde", "LRDE", "Electronics & Radar Development Establishment", "Bengaluru"),
    ]),
    ("mcc", "Micro Electronic Devices, Computational Systems & Cyber Systems Cluster", [
        ("anurag", "ANURAG", "Advanced Numerical Research & Analysis Group", "Hyderabad"),
        ("cair", "CAIR", "Centre for Artificial Intelligence & Robotics", "Bengaluru"),
        ("mtrdc", "MTRDC", "Microwave Tube Research & Development Centre", "Bengaluru"),
        ("sag", "SAG", "Scientific Analysis Group", "Delhi"),
        ("sitar", "SITAR", "Society for Integrated Circuit Technology & Applied Research", "Bengaluru"),
        ("sspl", "SSPL", "Solid State Physics Laboratory", "Delhi"),
        ("jcb", "JCB", "Joint Cipher Bureau", "Delhi"),
    ]),
    ("mss", "Missiles & Strategic Systems Cluster", [
        ("asl", "ASL", "Advanced Systems Laboratory", "Hyderabad"),
        ("drdl", "DRDL", "Defence Research & Development Laboratory", "Hyderabad"),
        ("rci", "RCI", "Research Centre Imarat", "Hyderabad"),
        ("itr", "ITR", "Integrated Test Range", "Balasore"),
        ("pgad", "PGAD", "Programme Air Defence", "Hyderabad"),
    ]),
    ("nsm", "Naval Systems & Materials Cluster", [
        ("npol", "NPOL", "Naval Physical & Oceanographic Laboratory", "Kochi"),
        ("nstl", "NSTL", "Naval Science & Technological Laboratory", "Visakhapatnam"),
        ("nmrl", "NMRL", "Naval Materials Research Laboratory", "Ambarnath"),
        ("dmrl", "DMRL", "Defence Metallurgical Research Laboratory", "Hyderabad"),
        ("dmsrde", "DMSRDE", "Defence Materials & Stores Research & Development Establishment", "Kanpur"),
        ("dlj", "DLJ", "Defence Laboratory, Jodhpur", "Jodhpur"),
    ]),
    ("ls", "Life Sciences Cluster", [
        ("dfrl", "DFRL", "Defence Food Research Laboratory", "Mysuru"),
        ("diber", "DIBER", "Defence Institute of Bio-Energy Research", "Haldwani"),
        ("dihar", "DIHAR", "Defence Institute of High Altitude Research", "Leh"),
        ("dipas", "DIPAS", "Defence Institute of Physiology & Allied Sciences", "Delhi"),
        ("dipr", "DIPR", "Defence Institute of Psychological Research", "Delhi"),
        ("drde", "DRDE", "Defence Research & Development Establishment", "Gwalior"),
        ("inmas", "INMAS", "Institute of Nuclear Medicine & Allied Sciences", "Delhi"),
        ("drl", "DRL", "Defence Research Laboratory", "Tezpur"),
        ("debel", "DEBEL", "Defence Bioengineering & Electromedical Laboratory", "Bengaluru"),
        ("sase", "SASE", "Snow & Avalanche Study Establishment", "Chandigarh"),
    ]),
]
TOWN = {lab[0]: lab[3] for _, _, labs in CLUSTERS for lab in labs}

# TEST ONLY: two laboratories (NMRL, DMRL) get a couple of departments, accounts and projects so the application and the
# reading of Excel / PowerPoint / PDF files can be tried (documents: build_test_docs.py). They are invented, are not
# DRDO's, and are named as tests.
TEST_DEPARTMENTS = [
    ("nmrl", "nmrl.coatings", "Coatings Department"), ("nmrl", "nmrl.polymers", "Polymers Department"),
    ("dmrl", "dmrl.alloys", "Alloys Department"), ("dmrl", "dmrl.heat", "Heat Treatment Department"),
]
TEST_PEOPLE = [
    ("dir.nmrl", "Test Director NMRL", "Director", "director", None, "nmrl"),
    ("dir.dmrl", "Test Director DMRL", "Director", "director", None, "dmrl"),
    ("head.nmrl.coatings", "Test Head Coatings", "Scientist G", "hod", "nmrl.coatings", None),
    ("staff.nmrl.coatings", "Test Scientist Coatings", "Scientist B", "employee", "nmrl.coatings", None),
    ("head.nmrl.polymers", "Test Head Polymers", "Scientist F", "hod", "nmrl.polymers", None),
    ("staff.nmrl.polymers", "Test Scientist Polymers", "Scientist C", "employee", "nmrl.polymers", None),
    ("head.dmrl.alloys", "Test Head Alloys", "Scientist G", "hod", "dmrl.alloys", None),
    ("staff.dmrl.alloys", "Test Scientist Alloys", "Scientist B", "employee", "dmrl.alloys", None),
    ("head.dmrl.heat", "Test Head Heat Treatment", "Scientist F", "hod", "dmrl.heat", None),
    ("staff.dmrl.heat", "Test Scientist Heat Treatment", "Scientist C", "employee", "dmrl.heat", None),
]
TEST_PROJECTS = [
    ("NM-T1", "Anti-fouling coating trial (test)", "nmrl.coatings", ["nmrl.polymers"], "head.nmrl.coatings", "staff.nmrl.coatings",
     "Synthetic test project: coating specimens exposed to sea water."),
    ("NM-T2", "Polymer seal ageing study (test)", "nmrl.polymers", [], "head.nmrl.polymers", "staff.nmrl.polymers",
     "Synthetic test project: ageing of polymer seals."),
    ("DM-T1", "Alloy fatigue study (test)", "dmrl.alloys", ["dmrl.heat"], "head.dmrl.alloys", "staff.dmrl.alloys",
     "Synthetic test project: fatigue life of three alloys."),
    ("DM-T2", "Heat treatment cycle study (test)", "dmrl.heat", [], "head.dmrl.heat", "staff.dmrl.heat",
     "Synthetic test project: heat treatment cycles."),
]


def build() -> dict:
    """DRDO, its technology clusters and their laboratories: nothing else. Headquarters keeps the accounts that already
    exist (an import never removes them); departments, projects and people are added later by CSV."""
    units = [{"key": "hq", "name": "DRDO Headquarters", "kind": "headquarters", "code": "HQ"}]
    for ckey, cname, labs in CLUSTERS:
        units.append({"key": ckey, "name": cname, "kind": "cluster", "parent": "hq"})
        units += [{"key": k, "name": name, "kind": "laboratory", "parent": ckey, "code": code} for k, code, name, _ in labs]
    departments = [{"key": k, "unit": unit, "name": name, "audit_wide": False} for unit, k, name in TEST_DEPARTMENTS]
    people = []
    for username, name, title, role, dept, unit in TEST_PEOPLE:
        person = {"username": username, "full_name": name, "designation": title, "role": role}
        person.update({"department": dept} if dept else {"unit": unit})
        people.append(person)
    projects = [{"key": key, "name": name, "reference": key, "department": dept, "partners": partners, "description": text,
                 "team": [{"username": pi, "role": "pi"}, {"username": member, "role": "member"}]}
                for key, name, dept, partners, pi, member, text in TEST_PROJECTS]
    return {"profile": {"org_name": "Defence Research & Development Organisation", "org_short_name": "DRDO",
                        "org_tagline": ""},
            "units": units, "departments": departments, "people": people, "projects": projects, "grants": []}


if __name__ == "__main__":
    org = build()
    (HERE / "org.json").write_text(json.dumps(org, indent=1, ensure_ascii=False), encoding="utf-8")
    labs = sum(1 for u in org["units"] if u["kind"] == "laboratory")
    print(f"DRDO: {len(org['units'])} units ({labs} laboratories, 7 clusters), {len(org['departments'])} test departments, "
          f"{len(org['people'])} test people, {len(org['projects'])} test projects")
