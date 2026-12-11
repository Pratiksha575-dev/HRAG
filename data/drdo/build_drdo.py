"""Writes data/drdo/org.json: DRDO as the organisation, its technology clusters and their laboratories.

Only what DRDO publishes is here. Names, short forms and which cluster a laboratory belongs to follow the technology
cluster pages on drdo.gov.in and DRDO's list of establishments dated 20.08.2026; the short notes are our own summaries
of what DRDO's pages say about each (read 10.12.2026). Departments, projects and people of the laboratories are NOT
public, so none are invented (except the TEST ones of NMRL and DMRL below): they are fed later by CSV
(data/README_IMPORT.md, or Administration > Settings > Import your organisation).
Headquarters keeps the accounts that already exist (an import never removes them), so sign in as before.

Importing this folder over an older DRDO structure brings it up to date: renamed units are renamed, moved ones are moved,
and units DRDO has closed or merged are removed if nothing (no department, person or grant) is in them.

Run from the repository root:  python data\\drdo\\build_drdo.py
"""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

# (key, short form, name, headquarters town, about, [(key, short form, name, town, about), ...])
CLUSTERS = [
    ("aero", "Aero", "Aeronautical Systems Cluster", "",
     "Unmanned air vehicles, aero gas turbine engines, airborne surveillance, parachutes and lighter-than-air systems, "
     "with certification of military airworthiness. Four laboratories and one certification centre.", [
        ("ade", "ADE", "Aeronautical Development Establishment", "Bengaluru",
         "Unmanned aerial vehicles, pilotless target aircraft, flight control systems and flight simulators; runs the "
         "Aeronautical Test Range at Challakere."),
        ("adrde", "ADRDE", "Aerial Delivery Research & Development Establishment", "Agra",
         "Parachutes, heavy-drop and supply-drop systems, aircraft arrester barriers and lighter-than-air systems."),
        ("cabs", "CABS", "Centre for Airborne Systems", "Bengaluru",
         "Airborne surveillance systems, including airborne early warning and control, with their radars, antennas and "
         "mission computers."),
        ("cemilac", "CEMILAC", "Centre for Military Airworthiness & Certification", "Bengaluru",
         "Certifies the airworthiness of military aircraft, helicopters, unmanned aircraft, aero-engines and airborne "
         "stores."),
        ("gtre", "GTRE", "Gas Turbine Research Establishment", "Bengaluru",
         "Design and development of aero gas turbine engines for military use, including the Kaveri engine."),
    ]),
    ("ace", "ACE", "Armament & Combat Engineering Systems Cluster", "Pune",
     "Armaments, ammunition, propellants, explosives and pyrotechnics, with combat vehicles, the main battle tank, "
     "bridging systems and missile launchers. Several of its technologies are produced by industry through transfer "
     "of technology.", [
        ("arde", "ARDE", "Armament Research & Development Establishment", "Pune",
         "Conventional armaments: guns, small arms, rockets, ammunition, fuzes, warheads and precision munitions."),
        ("cvrde", "CVRDE", "Combat Vehicles Research & Development Establishment", "Chennai",
         "Armoured fighting vehicles, manned and unmanned: hull, turret, engine, transmission, fire control and "
         "vehicle electronics."),
        ("hemrl", "HEMRL", "High Energy Materials Research Laboratory", "Pune",
         "Propellants for rockets and guns, high explosives, pyrotechnics and explosive reactive armour."),
        ("pxe", "PXE", "Proof & Experimental Establishment", "Balasore",
         "Proof and trials of guns, mortars, rockets, ammunition and armour."),
        ("rde", "R&DE(Engrs)", "Research & Development Establishment (Engineers)", "Pune",
         "Military bridging, mine-warfare and ground support systems, launchers and protective shelters."),
        ("vrde", "VRDE", "Vehicles Research & Development Establishment", "Ahilyanagar",
         "Light tracked and wheeled vehicle platforms, launcher vehicles and evaluation of military vehicles."),
        ("cfees", "CFEES", "Centre for Fire, Explosive & Environment Safety", "Delhi",
         "Fire science, explosive and environmental safety; sets safety rules for defence establishments."),
        ("chess", "CHESS", "Centre for High Energy Systems & Sciences", "Hyderabad",
         "High-energy directed-energy systems, mainly lasers."),
    ]),
    ("ecs", "ECS", "Electronics & Communication Systems Cluster", "Bengaluru",
     "Electronic, electro-optical and laser sensors, radar, electronic warfare, directed energy and communications, "
     "used on missiles, unmanned aircraft, airborne early warning, tanks, coastal surveillance and the Light Combat "
     "Aircraft.", [
        ("deal", "DEAL", "Defence Electronics Applications Laboratory", "Dehradun",
         "Satellite communication and surveillance, software-defined radios, data links and microwave communication."),
        ("dlrl", "DLRL", "Defence Electronics Research Laboratory", "Hyderabad",
         "Electronic warfare: intercepting, analysing and jamming radar and communication signals."),
        ("lrde", "LRDE", "Electronics & Radar Development Establishment", "Bengaluru",
         "Radars for land, sea and air, including phased-array and surveillance radars, with their antennas and signal "
         "processing."),
        ("irde", "IRDE", "Instruments Research & Development Establishment", "Dehradun",
         "Optical and electro-optical systems: night vision, thermal imaging, laser instruments and fire control "
         "optics."),
        ("mtrdc", "MTRDC", "Microwave Tube Research & Development Centre", "Bengaluru",
         "Microwave tubes and microwave power modules for radar, electronic warfare and communication."),
        ("casdic", "CASDIC", "Combat Aircraft Systems Development & Integration Centre", "Bengaluru",
         "Electronic warfare and avionics for military aircraft, such as radar warning receivers (formerly DARE)."),
        ("dyslct", "DYSL-CT", "DRDO Young Scientist Laboratory - Cognitive Technologies", "Chennai",
         "Cognitive radio and cognitive radar systems."),
    ]),
    ("mcc", "MCC", "Micro Electronic Devices, Computational Systems & Cyber Security Cluster", "New Delhi",
     "Solid-state electronics, artificial intelligence, robotics, command and control, cryptology, high-performance "
     "computing and cyber security.", [
        ("cair", "CAIR", "Centre for Artificial Intelligence & Robotics", "Bengaluru",
         "Artificial intelligence, robotics, command and control systems, networks and information security."),
        ("issa", "ISSA", "Institute for Systems Studies & Analyses", "Delhi",
         "Modelling, simulation and systems analysis for defence, including wargames for the three services."),
        ("sag", "SAG", "Scientific Analysis Group", "Delhi",
         "Cryptology and information security."),
        ("sspl", "SSPL", "Solid State Physics Laboratory", "Delhi",
         "Semiconductor materials and devices, photonics, sensors and quantum materials."),
        ("dyslai", "DYSL-AI", "DRDO Young Scientist Laboratory - Artificial Intelligence", "Bengaluru",
         "Research in artificial intelligence for defence."),
        ("dyslqt", "DYSL-QT", "DRDO Young Scientist Laboratory - Quantum Technologies", "Pune",
         "Research in quantum technologies for defence."),
    ]),
    ("mss", "MSS", "Missiles & Strategic Systems Cluster", "Hyderabad",
     "Missiles and strategic systems: airframe design and aerodynamics; solid, liquid, ramjet and scramjet propulsion; "
     "navigation, guidance and homing; warheads, launch and command systems; and the ranges that test them.", [
        ("asl", "ASL", "Advanced Systems Laboratory", "Hyderabad",
         "Missile system design, solid propulsion and composite structures."),
        ("drdl", "DRDL", "Defence Research & Development Laboratory", "Hyderabad",
         "Development of missiles: surface-to-air, air-to-air, anti-tank and hypersonic, with their propulsion."),
        ("rci", "RCI", "Research Centre Imarat", "Hyderabad",
         "Navigation systems, avionics computers and sensors for missiles and aircraft."),
        ("itr", "ITR", "Integrated Test Range", "Balasore",
         "Launch and tracking range at Chandipur for testing missiles, rockets and air-borne weapons."),
        ("tbrl", "TBRL", "Terminal Ballistics Research Laboratory", "Chandigarh",
         "Warheads and their effects, blast and fragmentation testing, and protective systems."),
        ("dyslat", "DYSL-AT", "DRDO Young Scientist Laboratory - Asymmetric Technologies", "Hyderabad",
         "Research in asymmetric technologies for defence."),
    ]),
    ("nsm", "NS&M", "Naval Systems & Materials Cluster", "Visakhapatnam",
     "Underwater sensors and weapons, air-independent propulsion, protection of marine platforms, stealth and advanced "
     "materials.", [
        ("npol", "NPOL", "Naval Physical & Oceanographic Laboratory", "Kochi",
         "Sonar and underwater sensing for ships, submarines and aircraft, and ocean studies."),
        ("nstl", "NSTL", "Naval Science & Technological Laboratory", "Visakhapatnam",
         "Underwater weapons such as torpedoes, and the hydrodynamics of ships and submarines."),
        ("nmrl", "NMRL", "Naval Materials Research Laboratory", "Ambarnath",
         "Materials for the marine environment, anti-corrosion and anti-fouling coatings, and fuel cells for "
         "air-independent propulsion."),
        ("dmrl", "DMRL", "Defence Metallurgical Research Laboratory", "Hyderabad",
         "Metals, alloys, ceramics and composites, including titanium and special steels."),
        ("dmsrde", "DMSRDE", "Defence Materials & Stores Research & Development Establishment", "Kanpur",
         "Polymers, composites, camouflage textiles, protective clothing, fuels and lubricants."),
        ("dlj", "DLJ", "Defence Laboratory, Jodhpur", "Jodhpur",
         "Camouflage and stealth, radiation management and desert studies."),
        ("dyslsm", "DYSL-SM", "DRDO Young Scientist Laboratory - Smart Materials", "Hyderabad",
         "Research in smart materials for defence."),
    ]),
    ("ls", "SSS", "Soldier Support Systems Cluster", "New Delhi",
     "The soldier's health and performance: selection of personnel, nutrition and rations, acclimatisation to harsh "
     "terrain, life support, protective clothing, biomedical devices, and defence against chemical, biological and "
     "nuclear hazards.", [
        ("debel", "DEBEL", "Defence Bioengineering & Electromedical Laboratory", "Bengaluru",
         "Life support systems, protective clothing for aircrew and crews, and biomedical devices."),
        ("dipas", "DIPAS", "Defence Institute of Physiology & Allied Sciences", "Delhi",
         "How soldiers cope with high altitude, heat and cold; nutrition and ergonomics."),
        ("dipr", "DIPR", "Defence Institute of Psychological Research", "Delhi",
         "Military psychology: officer selection, pilot aptitude tests, stress and well-being."),
        ("drde", "DRDE", "Defence Research & Development Establishment", "Gwalior",
         "Defence against chemical and biological threats: detection, protection, decontamination and antidotes."),
        ("inmas", "INMAS", "Institute of Nuclear Medicine & Allied Sciences", "Delhi",
         "Radiation and nuclear medicine research, medical imaging and care in radiological emergencies."),
        ("dgre", "DGRE", "Defence Geoinformatics Research Establishment", "Chandigarh",
         "Terrain, avalanches and landslides: forecasting and safe movement in the mountains (formed in 2020 from SASE "
         "and DTRL)."),
        ("dfrl", "DFRL", "Defence Food Research Laboratory", "Mysuru",
         "Foods and rations for service conditions."),
        ("diber", "DIBER", "Defence Institute of Bio-Energy Research", "Haldwani",
         "Bio-energy and agricultural research for hill areas."),
        ("dihar", "DIHAR", "Defence Institute of High Altitude Research", "Leh",
         "Agriculture and animal science for troops at high altitude."),
        ("drl", "DRL", "Defence Research Laboratory", "Tezpur",
         "Health and environment problems of troops in the north-east."),
    ]),
]
FORMER = {"Soldier Support Systems Cluster": ["Life Sciences Cluster"],
          "Micro Electronic Devices, Computational Systems & Cyber Security Cluster":
              ["Micro Electronic Devices, Computational Systems & Cyber Systems Cluster"],
          "Defence Geoinformatics Research Establishment": ["Snow & Avalanche Study Establishment"]}
# no longer separate laboratories, or not in DRDO's list of establishments
RETIRED = ["Aeronautical Test Range", "Defence Avionics Research Establishment", "Laser Science & Technology Centre",
           "Advanced Numerical Research & Analysis Group", "Defence Terrain Research Laboratory",
           "Society for Integrated Circuit Technology & Applied Research", "Joint Cipher Bureau", "Programme Air Defence"]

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


# When a laboratory was set up, only where it is stated plainly. Sources are listed in docs/DRDO_STRUCTURE.md.
SINCE = {"ade": 1959, "gtre": 1959, "cemilac": 1995, "arde": 1958, "cvrde": 1976, "pxe": 1895, "dlrl": 1961,
         "irde": 1960, "lrde": 1962, "drdl": 1961, "dmrl": 1963, "dfrl": 1961}
MORE = {
    "dmrl": "Its work led to the company Midhani and the powder-metallurgy centre ARCI, both in Hyderabad.",
    "nmrl": "It began in 1953 as the Naval Chemical & Metallurgical Laboratory.",
}


def _unit(key, code, name, kind, parent, town, about):
    about = " ".join(x for x in (about, MORE.get(key), f"Set up in {SINCE[key]}." if key in SINCE else "") if x)
    out = {"key": key, "name": name, "kind": kind, "parent": parent, "code": code, "town": town, "about": about,
           "update": True}
    if name in FORMER:
        out["former_names"] = FORMER[name]
    return out


def build() -> dict:
    """DRDO, its technology clusters and their laboratories: nothing else. Headquarters keeps the accounts that already
    exist (an import never removes them); departments, projects and people are added later by CSV."""
    units = [{"key": "hq", "name": "DRDO Headquarters", "kind": "headquarters", "code": "HQ", "town": "New Delhi",
              "update": True}]
    for ckey, short, cname, ctown, cabout, labs in CLUSTERS:
        units.append(_unit(ckey, short, cname, "cluster", "hq", ctown, cabout))
        units += [_unit(k, code, name, "laboratory", ckey, town, about) for k, code, name, town, about in labs]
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
                        "org_tagline": "", "unit_cluster": "Technology Cluster"},
            "units": units, "retired": RETIRED, "departments": departments, "people": people, "projects": projects, "grants": []}


if __name__ == "__main__":
    org = build()
    (HERE / "org.json").write_text(json.dumps(org, indent=1, ensure_ascii=False), encoding="utf-8")
    labs = sum(1 for u in org["units"] if u["kind"] == "laboratory")
    print(f"DRDO: {len(org['units'])} units ({labs} laboratories, 7 clusters), {len(org['departments'])} test departments, "
          f"{len(org['people'])} test people, {len(org['projects'])} test projects")
