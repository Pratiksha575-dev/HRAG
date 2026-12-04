"""Renders the sample documents for NIART: the 44 documents of data/demo_org with the institute, laboratory, department,
people and project references renamed, written as PDFs with documents.csv (labels) and manifest.json (answers key for
the leak tests).  Needs fpdf2 (development only; the generated files are committed):

    python data/niart/build_docs.py"""
from __future__ import annotations

import csv
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_niart  # noqa: E402
import sample       # noqa: E402  (also puts data/demo_org on the path)
import build_demo   # noqa: E402
import org as demo  # noqa: E402
import pdfgen       # noqa: E402

ORG_FULL = "National Institute of Advanced Research & Technology"
ACCENT = {"cai": (30, 58, 104), "esrl": (21, 94, 80), "cric": (122, 47, 47)}
BADGE = {"public": ("INSTITUTE-WIDE", (22, 120, 74)), "cluster": ("CLUSTER", (22, 110, 110)),
         "lab": ("LABORATORY", (37, 80, 150)), "internal": ("DEPARTMENT", (176, 108, 10)),
         "confidential": ("CONFIDENTIAL", (170, 36, 36))}
# how the sample text writes each department
SPELLINGS = {"AI & Machine Learning": ["AI & Machine Learning", "AI and Machine Learning"],
             "Robotics & Autonomy": ["Robotics & Autonomy", "Robotics and Autonomy"],
             "Embedded & Edge Systems": ["Embedded & Edge Systems", "Embedded and Edge Systems"],
             "Drug Discovery": ["Drug Discovery"], "Clinical Research": ["Clinical Research"],
             "Battery Materials": ["Battery Materials"],
             "Solar & Photonics": ["Solar & Photonics", "Solar and Photonics"],
             "Hydrogen & Fuel Cells": ["Hydrogen & Fuel Cells", "Hydrogen and Fuel Cells"]}


def renaming(source_project: dict, org: dict) -> dict:
    """old text -> new text, for the documents of one sample project."""
    people = {p["username"]: p["full_name"] for p in org["people"]}
    units = {u["key"]: u for u in org["units"]}
    departments = {d["key"]: d["name"] for d in org["departments"]}
    own = (source_project["branch"], source_project["department"])
    target = sample.PLACE[source_project["external_id"]][0]
    out = {"Meridian Institute for Applied Research": ORG_FULL, "MIAR": "NIART", "Meridian": "NIART"}
    for lab, info in demo.LABS.items():
        key = sample.LAB[lab]
        out[lab] = units[key]["name"]
        out[info["director"]] = people[f"dir.{key}"]
        for dname, d in info["depts"].items():
            dept = target if (lab, dname) == own else sample.DEPARTMENT[(lab, dname)]
            for old, new in zip([d["hod"], *d["staff"]], (f"head.{dept}", f"pi.{dept}", f"sci.{dept}")):
                out[old] = people[new]
            for spelling in SPELLINGS.get(dname, []):
                out[spelling] = departments[dept].replace(" Department", "")
    out[demo.HQ_PEOPLE[0][0]] = people["dg.niart"]
    for old, (_, ref) in sample.PLACE.items():
        out[old] = ref
    for old, new in list(out.items()):                    # "Dr. X" and plain "X" both become the new name
        if old.startswith("Dr. "):
            out[old[4:]] = new
    return out


def renamer(table: dict):
    pattern = re.compile("|".join(re.escape(k) for k in sorted(table, key=len, reverse=True)))

    def apply(value):                                      # one pass, so a new name is never renamed again
        if isinstance(value, str):
            return pattern.sub(lambda m: table[m.group(0)], value)
        if isinstance(value, tuple):
            return tuple(apply(x) for x in value)
        if isinstance(value, list):
            return [apply(x) for x in value]
        return value
    return apply


def build() -> list:
    org = build_niart.build()
    departments = {d["key"]: d for d in org["departments"]}
    units = {u["key"]: u for u in org["units"]}
    out = HERE / "docs"
    shutil.rmtree(out, ignore_errors=True)
    rows, manifest = [], []
    for d in build_demo.all_docs():
        source = demo.PROJECT_BY_ID[d["project"]]
        dept, ref = sample.PLACE[d["project"]]
        lab = departments[dept]["unit"]
        new = renamer(renaming(source, org))
        level = sample.LEVELS.get((ref, d["kind"]), d["classification"])
        partners = [departments[x]["name"] for x in sample.partners(source) if x != dept]
        meta = [("Project", f"{ref} - {new(source['name'])}"),
                ("Department", f"{departments[dept]['name']}, {units[lab]['name']}")]
        if partners:
            meta.append(("Partner departments", "; ".join(partners)))
        meta += [(k, new(v)) for k, v in d["meta"] if k in ("Authors", "Date", "Document type")]
        label, colour = BADGE[level]
        filename = f"{ref}_{d['filename'].split('_', 1)[1]}"
        spec = {**d, "title": new(d["title"]), "subtitle": new(d["subtitle"]), "meta": meta, "blocks": new(d["blocks"]),
                "lab": units[lab]["code"], "dept": departments[dept]["name"], "code": ref,
                "org_name": ORG_FULL.upper(), "org_short": "NIART", "org_full": ORG_FULL, "accent": ACCENT[lab],
                "header_right": units[lab]["code"], "badge": label, "badge_colour": colour}
        folder = out / lab / dept.split(".")[1]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / filename).write_bytes(pdfgen.render(spec))
        path = (folder / filename).relative_to(HERE).as_posix()
        shared = (ref, d["kind"]) in sample.SHARED_WITH_PARTNERS
        view_only = (ref, d["kind"]) in sample.VIEW_ONLY
        rows.append({"file": path, "department": dept, "project": ref, "level": level,
                     "restricted": "no" if d["shareable"] else "yes", "share_with_partners": "yes" if shared else "no",
                     "view_only": "yes" if view_only else "no", "type": d["kind"]})
        secret = d["secret"]
        manifest.append({"project": ref, "filename": filename, "path": path, "title": spec["title"], "lab": lab,
                         "department": dept, "default_level": level, "shareable": d["shareable"],
                         "secret": {"question": new(secret[0]), "strings": new(secret[1])} if secret else None})
    with open(HERE / "documents.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    (HERE / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    (HERE / "org.json").write_text(json.dumps(build_niart.build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    made = build()
    by: dict = {}
    for m in made:
        by[m["lab"]] = by.get(m["lab"], 0) + 1
    print(f"{len(made)} documents:", by, "| planted facts:", sum(1 for m in made if m["secret"]))
