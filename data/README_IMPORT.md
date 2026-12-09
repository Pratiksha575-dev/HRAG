# Loading your own organisation

Put your data in one folder and import it, either in the app (**Administration > Settings > Import your organisation**,
headquarters only) or from the command line. NIART (`data/niart/`) is loaded exactly this way.

In the app: press **Get the example folder**, replace its rows with yours, choose the folder, **Check**, then
**Replace and import**. Each new account gets its own temporary password (or one shared one), shown once as a
downloadable sheet. The app then uploads the documents one by one.

```
my-org/
  units.csv         headquarters, clusters, laboratories        key,name,type,parent,code
  departments.csv   departments and divisions                   key,unit,name,reads_activity_log
  people.csv        username,full_name,job_title,role,department,unit
  projects.csv      optional: key,name,reference,department,partners,description   (partners separated by ;)
  teams.csv         optional: project,username,role,cleared
  grants.csv        optional: from,to_type,to,project,level,days
  names.csv         optional: setting,value                      (organisation name, titles)
  documents.csv     optional: file,department,project,level,restricted,share_with_partners,view_only,type
  docs/...          the files themselves (pdf, docx, txt, md, csv, log)
  org.json          alternative to the first seven spreadsheets
```

From the `backend` folder. Check the folder first (changes nothing):

```powershell
..\.venv\Scripts\python.exe -m app.cli import-org ..\data\niart --check
```

Load it, replacing whatever is in the database (headquarters accounts are kept, the audit log is cleared too; you are asked to type `REPLACE`):

```powershell
..\.venv\Scripts\python.exe -m app.cli import-org ..\data\niart --replace
```

- It asks for the **first password** given to the accounts it creates. Add `--require-change` to make everyone replace it
  at first sign-in (recommended for real use).
- Without `--replace` it only **adds what is missing**. Existing accounts and passwords are never changed, so a run that
  stopped part way can simply be repeated.
- The whole folder is checked before anything is written; every problem is listed.
- Documents need Ollama running (for the embeddings).

## org.json

`key` is a short label used inside these files to refer to things; it is not shown in the app.

```json
{
  "profile": {"org_name": "My Institute", "org_short_name": "MI"},
  "units": [
    {"key": "hq", "name": "Head Office", "kind": "headquarters"},
    {"key": "north", "name": "Northern Cluster", "kind": "cluster", "parent": "hq"},
    {"key": "lab1", "name": "Materials Laboratory", "kind": "laboratory", "parent": "north", "code": "ML"}
  ],
  "departments": [
    {"key": "hr", "unit": "hq", "name": "Human Resources", "audit_wide": false},
    {"key": "alloys", "unit": "lab1", "name": "Alloys Department"},
    {"key": "coatings", "unit": "lab1", "name": "Coatings Department"}
  ],
  "people": [
    {"username": "dg", "full_name": "Dr. A. Person", "role": "hq"},
    {"username": "dir.lab1", "full_name": "Dr. B. Person", "role": "director", "unit": "lab1"},
    {"username": "head.alloys", "full_name": "Dr. C. Person", "role": "hod", "department": "alloys"},
    {"username": "asha", "full_name": "Asha Person", "role": "employee", "department": "alloys", "designation": "Scientist"}
  ],
  "projects": [
    {"key": "p1", "name": "Wear resistant coatings", "reference": "ML-001", "department": "alloys",
     "partners": ["coatings"], "team": [{"username": "asha", "role": "pi"}]}
  ],
  "grants": [
    {"from": "alloys", "to": {"department": "hr"}, "project": "p1", "level": "internal", "days": 30}
  ]
}
```

- Roles: `hq`, `director` (needs `unit`), `hod` and `employee` (need `department`).
- Grant `to` is one of `{"department": key}`, `{"unit": key}` or `{"person": sign-in name}`; `project` and `days` are
  optional.
- Team role: `pi` or `member`; add `"cleared": true` to let a member read the project's confidential content.
- `profile` may set any name or title listed under **Administration > Settings > Names and titles** in the app.

## people.csv

```
username,full_name,job_title,role,department,unit
asha,Asha Person,Scientist,employee,alloys,
dir.lab1,Dr. B. Person,Laboratory Director,director,,lab1
```

## documents.csv

```
file,department,project,level,restricted,share_with_partners,type
docs/coating_report.pdf,alloys,p1,internal,no,yes,Technical Report
docs/open_day.pdf,hr,,public,no,no,Notice
docs/salary_review.docx,hr,,confidential,yes,no,Review
```

- `level`: `public`, `cluster`, `lab`, `internal` (the default) or `confidential`.
- `restricted`: `yes` means it never leaves the department.
- `share_with_partners`: `yes` lets the project's partner departments read it without a request.
- Paragraph labels inside text files (`[[CONFIDENTIAL]] ... [[/CONFIDENTIAL]]`) work as in the app.
