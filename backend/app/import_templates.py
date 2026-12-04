"""Example spreadsheets for importing an organisation, offered as a download in the app. They form a small valid
folder, so someone can try the import first and then replace the rows with their own."""
from __future__ import annotations

import io
import zipfile

FILES = {
    "names.csv": "setting,value\norg_name,My Research Institute\norg_short_name,MRI\n",
    "units.csv": ("key,name,type,parent,code\n"
                  "hq,Head Office,headquarters,,HO\n"
                  "north,Northern Research Cluster,cluster,hq,N\n"
                  "materials,Materials Laboratory,laboratory,north,ML\n"),
    "departments.csv": ("key,unit,name,reads_activity_log\n"
                        "hr,hq,Human Resources Division,no\n"
                        "audit,hq,Internal Audit Division,yes\n"
                        "alloys,materials,Alloys Department,no\n"
                        "coatings,materials,Coatings Department,no\n"),
    "people.csv": ("username,full_name,job_title,role,department,unit\n"
                   "director.general,Dr. A. Example,Director General,hq,,\n"
                   "cluster.head,Dr. B. Example,Cluster Director,director,,north\n"
                   "lab.director,Dr. C. Example,Laboratory Director,director,,materials\n"
                   "head.alloys,Dr. D. Example,Department Head,hod,alloys,\n"
                   "head.coatings,Dr. E. Example,Department Head,hod,coatings,\n"
                   "asha.example,Asha Example,Scientist,employee,alloys,\n"
                   "ravi.example,Ravi Example,Scientist,employee,coatings,\n"),
    "projects.csv": ("key,name,reference,department,partners,description\n"
                     "wear,Wear Resistant Coatings,ML-001,alloys,coatings,Longer life for cutting tools\n"),
    "teams.csv": "project,username,role,cleared\nwear,asha.example,pi,no\nwear,ravi.example,member,no\n",
    "grants.csv": "from,to_type,to,project,level,days\nalloys,department,hr,wear,public,90\n",
    "documents.csv": ("file,department,project,level,restricted,share_with_partners,view_only,type\n"
                      "docs/trial_report.txt,alloys,wear,department,no,yes,no,Technical Report\n"
                      "docs/holiday_list.txt,hr,,institute-wide,no,no,no,Notice\n"),
    "docs/trial_report.txt": ("Wear trial report. The new coating doubled tool life in shop trials.\n\n"
                              "[[CONFIDENTIAL]]Supplier quotation: example figure, replace with your own.[[/CONFIDENTIAL]]\n"),
    "docs/holiday_list.txt": "Holiday list for the coming year. Replace this file with your own documents.\n",
    "HOW_TO_USE.txt": (
        "1. Unzip this folder.\n"
        "2. Replace the example rows in the .csv files with your organisation (save as CSV UTF-8).\n"
        "3. Put your document files in the folder and list them in documents.csv.\n"
        "4. In the app: Administration > Settings > Import your organisation, choose this folder, press Check, then import.\n\n"
        "role: hq, director (give unit), hod or employee (give department)\n"
        "unit type: headquarters, cluster or laboratory\n"
        "level: institute-wide, cluster, laboratory, department or confidential\n"
        "yes/no columns: restricted (never leaves the department), share_with_partners, view_only, cleared\n"
        "projects.csv partners: department keys separated by ;\n"),
}


def zip_bytes() -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in FILES.items():
            z.writestr(f"organisation_import/{name}", text.encode("utf-8-sig" if name.endswith(".csv") else "utf-8"))
    return out.getvalue()
