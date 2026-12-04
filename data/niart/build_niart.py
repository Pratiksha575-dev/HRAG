"""Writes data/niart/org.json: the structure and people of the (hypothetical) National Institute of Advanced Research &
Technology. Run from anywhere:  python data/niart/build_niart.py

Every person and name here is invented. Sign-in names follow a pattern so any role is easy to find in a demonstration:
    dg.niart                   Director General (headquarters)
    dg.<cluster>               Director General of a research cluster            dg.materials
    dir.<lab>                  Laboratory Director                               dir.nmrl
    head.<lab>.<dept>          Department Head                                   head.nmrl.ferrous
    pi. / sci. / ra. / tech.   Principal Investigator, Scientist, Research Associate, Technical Staff
    head.<division> / staff.<division>   headquarters divisions                  head.hr
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

PROFILE = {
    "org_name": "National Institute of Advanced Research & Technology",
    "org_short_name": "NIART",
    "org_tagline": "A hypothetical institute used for demonstration",
}

DIVISIONS = [  # (key, name, may read the whole activity log)
    ("hr", "Human Resources Division", False), ("finance", "Finance & Accounts Division", False),
    ("planning", "Research Planning Division", False), ("techtransfer", "Technology Transfer Division", False),
    ("procurement", "Procurement & Infrastructure Division", False),
    ("international", "International Collaboration Division", False),
    ("legal", "Legal & Compliance Division", False), ("audit", "Internal Audit Division", True),
]

# cluster key, name, short name for the title; laboratories: key, name, code; departments: "slug:Name"
CLUSTERS = [
    ("materials", "Advanced Materials & Nanotechnology Cluster", "Materials", [
        ("nmrl", "National Metallurgy Research Laboratory", "NMRL",
         "ferrous:Ferrous Metallurgy|nonferrous:Non-Ferrous Metals|alloy:Alloy Development|testing:Materials Testing & Characterisation"),
        ("cnr", "Centre for Nanotechnology Research", "CNR",
         "synthesis:Nanomaterials Synthesis|electronics:Nanoelectronics|coatings:Nanocoatings|characterisation:Nanomaterial Characterisation"),
        ("pcrl", "Polymer & Composite Research Laboratory", "PCRL",
         "chemistry:Polymer Chemistry|composites:Composite Materials|elastomer:Elastomer Research|processing:Polymer Processing"),
        ("acrc", "Advanced Ceramics Research Centre", "ACRC",
         "processing:Ceramic Processing|functional:Functional Ceramics|refractory:Refractory Materials"),
    ]),
    ("computing", "Artificial Intelligence & Computational Sciences Cluster", "Computing", [
        ("cai", "Centre for Artificial Intelligence", "CAI",
         "ml:Machine Learning|dl:Deep Learning|nlp:Natural Language Processing|vision:Computer Vision"),
        ("crl", "Cybersecurity Research Laboratory", "CRL",
         "network:Network Security|crypto:Cryptography|forensics:Digital Forensics|infosec:Information Security"),
        ("rasl", "Robotics & Autonomous Systems Laboratory", "RASL",
         "robotics:Robotic Systems|navigation:Autonomous Navigation|hri:Human-Robot Interaction|embedded:Embedded Systems"),
        ("hpcc", "High Performance Computing Centre", "HPCC",
         "super:Supercomputing|cloud:Cloud Computing|distributed:Distributed Systems|modelling:Computational Modelling"),
    ]),
    ("lifesciences", "Life Sciences & Biotechnology Cluster", "Life Sciences", [
        ("mbrc", "Molecular Biology Research Centre", "MBRC",
         "genetics:Genetics|genomics:Genomics|diagnostics:Molecular Diagnostics|cell:Cell Biology"),
        ("nmrlbio", "National Microbiology Research Laboratory", "NMRL-Bio",
         "bacteriology:Bacteriology|virology:Virology|mycology:Mycology|biotech:Microbial Biotechnology"),
        ("bri", "Biomedical Research Institute", "BRI",
         "engineering:Biomedical Engineering|devices:Medical Devices|diagnostics:Clinical Diagnostics|tissue:Tissue Engineering"),
        ("bdc", "Biotechnology Development Centre", "BDC",
         "industrial:Industrial Biotechnology|agri:Agricultural Biotechnology|bioprocess:Bioprocess Engineering"),
    ]),
    ("energy", "Energy & Environmental Sciences Cluster", "Energy & Environment", [
        ("rerc", "Renewable Energy Research Centre", "RERC",
         "solar:Solar Energy|wind:Wind Energy|bio:Bioenergy|systems:Renewable Energy Systems"),
        ("esrl", "Energy Storage Research Laboratory", "ESRL",
         "battery:Battery Technology|fuelcell:Fuel Cell|hydrogen:Hydrogen Storage|materials:Energy Materials"),
        ("esl", "Environmental Science Laboratory", "ESL",
         "air:Air Quality Research|water:Water Pollution Research|climate:Climate Change|monitoring:Environmental Monitoring"),
        ("stc", "Sustainable Technologies Centre", "STC",
         "waste:Waste Management|carbon:Carbon Capture|circular:Circular Economy"),
    ]),
    ("aerospace", "Aerospace & Space Sciences Cluster", "Aerospace", [
        ("arl", "Aeronautical Research Laboratory", "ARL",
         "aero:Aerodynamics|structures:Aircraft Structures|flight:Flight Mechanics|propulsion:Propulsion Systems"),
        ("strc", "Space Technology Research Centre", "STRC",
         "satellite:Satellite Systems|spacecraft:Spacecraft Design|instruments:Space Instrumentation|comms:Space Communication"),
        ("rsri", "Remote Sensing Research Institute", "RSRI",
         "imaging:Satellite Imaging|geospatial:Geospatial Analysis|observation:Earth Observation|applications:Remote Sensing Applications"),
        ("arc", "Astrophysics Research Centre", "ARC",
         "stellar:Stellar Physics|cosmology:Cosmology|observation:Space Observation"),
    ]),
    ("earth", "Earth, Ocean & Atmospheric Sciences Cluster", "Earth & Ocean Sciences", [
        ("norl", "National Oceanographic Research Laboratory", "NORL",
         "physical:Physical Oceanography|chemical:Chemical Oceanography|marine:Marine Biology|circulation:Ocean Circulation"),
        ("atrc", "Atmospheric Research Centre", "ATRC",
         "meteorology:Meteorology|chemistry:Atmospheric Chemistry|climate:Climate Modelling|forecasting:Weather Forecasting"),
        ("gri", "Geological Research Institute", "GRI",
         "minerals:Mineral Exploration|geophysics:Geophysics|seismology:Seismology|structure:Earth Structure"),
        ("wrrc", "Water Resources Research Centre", "WRRC",
         "groundwater:Groundwater Research|hydrology:Hydrology|treatment:Water Treatment|rivers:River Systems"),
    ]),
    ("health", "Medical, Pharmaceutical & Health Sciences Cluster", "Healthcare", [
        ("pri", "Pharmaceutical Research Institute", "PRI",
         "discovery:Drug Discovery|medchem:Medicinal Chemistry|pharmacology:Pharmacology|formulation:Drug Formulation"),
        ("mdrc", "Medical Diagnostics Research Centre", "MDRC",
         "molecular:Molecular Diagnostics|pathology:Pathology Research|imaging:Medical Imaging|instruments:Diagnostic Instrumentation"),
        ("phrl", "Public Health Research Laboratory", "PHRL",
         "epidemiology:Epidemiology|infectious:Infectious Disease Research|analytics:Public Health Analytics|informatics:Health Informatics"),
        ("cric", "Clinical Research & Innovation Centre", "CRIC",
         "trials:Clinical Trials|translational:Translational Medicine|evaluation:Medical Technology Evaluation"),
    ]),
]

FIRST = ("Aarav Aditi Ajay Akanksha Amit Ananya Anil Anjali Arjun Asha Bhavna Chetan Deepa Deepak Divya Farah Gaurav "
         "Geeta Harish Isha Jatin Jyoti Karan Kavita Kiran Lata Mahesh Manish Meera Mohan Nandini Naveen Neha Nikhil "
         "Pallavi Pankaj Pooja Prakash Priya Rahul Rajesh Ramesh Rashmi Ravi Rekha Rohit Sachin Sanjay Seema Shalini "
         "Shreya Sneha Sonal Suresh Swati Tanvi Tarun Uma Varun Vidya Vikram Vinay Yamini Zoya Imran Joseph").split()
LAST = ("Agarwal Banerjee Bhat Chatterjee Chauhan Das Deshpande Dutta Ghosh Gupta Hegde Iyer Jain Joshi Kapoor Khan "
        "Krishnan Kulkarni Kumar Mehta Menon Mishra Mukherjee Nair Pandey Patel Patil Pillai Rao Reddy Saxena Sen "
        "Shah Sharma Shetty Singh Sinha Srinivasan Subramanian Thomas Trivedi Varma Verma Yadav").split()


def names():
    """An endless, repeatable supply of distinct invented names."""
    i = 0
    while True:
        first = FIRST[(i * 7) % len(FIRST)]
        last = LAST[(i * 11 + i // len(FIRST)) % len(LAST)]
        yield f"{first} {last}"
        i += 1


def build() -> dict:
    supply, used = names(), set()

    def name(title="Dr. "):
        while True:
            n = next(supply)
            if n not in used:
                used.add(n)
                return title + n

    units = [{"key": "hq", "name": "NIART Headquarters", "kind": "headquarters", "code": "HQ"}]
    departments, people = [], []

    def person(username, full, job, role, *, department=None, unit=None):
        p = {"username": username, "full_name": full, "designation": job, "role": role}
        if department:
            p["department"] = department
        if unit:
            p["unit"] = unit
        people.append(p)

    person("dg.niart", "Dr. A. Sharma", "Director General", "hq")
    for key, dname, audit_wide in DIVISIONS:
        departments.append({"key": key, "unit": "hq", "name": dname, "audit_wide": audit_wide})
        person(f"head.{key}", name(""), "Division Head", "hod", department=key)
        person(f"staff.{key}", name(""), "Officer", "employee", department=key)

    for ckey, cname, short, labs in CLUSTERS:
        units.append({"key": ckey, "name": cname, "kind": "cluster", "parent": "hq"})
        person(f"dg.{ckey}", name(), f"Director General - {short} Cluster", "director", unit=ckey)
        for lkey, lname, code, depts in labs:
            units.append({"key": lkey, "name": lname, "kind": "laboratory", "parent": ckey, "code": code})
            person(f"dir.{lkey}", name(), "Laboratory Director", "director", unit=lkey)
            for item in depts.split("|"):
                slug, title = item.split(":")
                dkey = f"{lkey}.{slug}"
                departments.append({"key": dkey, "unit": lkey, "name": f"{title} Department"})
                person(f"head.{dkey}", name(), "Department Head", "hod", department=dkey)
                for prefix, job, honorific in (("pi", "Principal Investigator", "Dr. "), ("sci", "Scientist", "Dr. "),
                                               ("ra", "Research Associate", ""), ("tech", "Technical Staff", "")):
                    person(f"{prefix}.{dkey}", name(honorific), job, "employee", department=dkey)
    import sample                      # the sample documents' projects, teams and grants in three laboratories
    return {"profile": PROFILE, "units": units, "departments": departments, "people": people,
            "projects": sample.projects(), "grants": sample.grants()}


if __name__ == "__main__":
    data = build()
    (HERE / "org.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print({k: len(v) for k, v in data.items() if isinstance(v, list)})
