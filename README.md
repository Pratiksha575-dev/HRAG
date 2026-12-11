# HRAG: the complete guide

**HRAG** (Hierarchical, access-controlled Retrieval-Augmented Generation) is a chatbot for an organisation with
headquarters, research clusters, laboratories, departments and projects. Its assistant, **VYOMA**, answers each person
using **only the documents their role allows**. If relevant information exists but the person may not see it, VYOMA says
it is **restricted** and lets them ask the owner for access, without revealing what it says.

It runs entirely on your own computers, with **no internet after setup**: one **server PC** runs PostgreSQL, Ollama (the
local AI) and the backend; any number of **client PCs** run the desktop app over the local network.

Client version **0.3.0**. This page is the starting point for everyone; deeper material is linked in
[section 18](#18-all-documents-in-this-project).

## Quick start for a new developer (Windows, with internet)

1. Install [Git](https://git-scm.com/download/win), [Python 3.12](https://www.python.org/downloads/release/python-31210/)
   (not 3.13; tick *Add python.exe to PATH*), [PostgreSQL 16](https://www.postgresql.org/download/windows/) (remember the
   `postgres` password you choose), [Ollama](https://ollama.com/download) and [Node.js 20](https://nodejs.org/) or newer.
2. Open PowerShell, clone the repository and go into its folder.
3. Run the setup once. It asks for the PostgreSQL password and a password for the sample accounts, downloads the AI
   models (about 2.5 GB), creates the databases, loads the sample institute and builds the app:

   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\setup_dev.ps1
   ```

4. Double-click `start_backend.bat` (keep it open), then `start_frontend.bat`. The server address is
   `http://localhost:8000`. Sign in as `admin`, `head.cai.ml` or `sci.cai.ml`
   (more in `docs/NIART_LOGINS.md`).

**Working on the code.** Make your own branch (`git checkout -b my-change`) and never commit `.env`. Start with
[section 17](#17-for-developers) and `docs/ARCHITECTURE.md`. Run the tests before and after a change (about 11 minutes;
they use the `hrag_test` database that the setup created, which is wiped each time):

```powershell
$env:HRAG_TEST_DATABASE_URL = "postgresql://postgres:YOUR_PASSWORD@localhost:5432/hrag_test"
```

```powershell
cd backend; ..\.venv\Scripts\python.exe -m unittest discover -s tests
```

For screen changes, `cd frontend; npm run build` and start the app again.

## Contents

1. [What it does](#1-what-it-does)
2. [How it works](#2-how-it-works)
3. [Organisation, roles and privacy levels](#3-organisation-roles-and-privacy-levels)
4. [Sharing: grants, projects, co-working and access requests](#4-sharing-grants-projects-co-working-and-access-requests)
5. [Using the app](#5-using-the-app)
6. [Asking VYOMA](#6-asking-vyoma)
7. [What you need](#7-what-you-need)
8. [Installing the server](#8-installing-the-server)
9. [Starting, stopping and connecting other PCs](#9-starting-stopping-and-connecting-other-pcs)
10. [Building the desktop .exe](#10-building-the-desktop-exe)
11. [Updating an existing installation](#11-updating-an-existing-installation)
12. [Looking after the server](#12-looking-after-the-server)
13. [Your own organisation and the sample ones](#13-your-own-organisation-and-the-sample-ones)
14. [Configuration](#14-configuration)
15. [Security](#15-security)
16. [Testing](#16-testing)
17. [For developers](#17-for-developers)
18. [All documents in this project](#18-all-documents-in-this-project)
19. [Troubleshooting](#19-troubleshooting)
20. [Known limits](#20-known-limits)

---

## 1. What it does

| Area | What you get |
|---|---|
| **Chat with documents** | Answers that open with a full sentence, grow when you type *explain in detail*, and carry clickable sources |
| **Access control** | Four roles, five privacy levels, per-file and per-paragraph labels, project teams, partner sharing |
| **Restricted replies** | The person is told information exists and which department owns it, and can press *Request access* |
| **Sharing** | Revocable grants to a department, a laboratory or cluster, or one person, with optional project, level and expiry |
| **Co-working** | A department invites another to a project, or asks to join one the owner opened; either side can end it |
| **Documents** | Upload one file, many or a whole folder (PDF, Word, text, CSV); filed under projects; download only if you may read all of it |
| **Management** | Edit the organisation tree, people, projects and names; account requests; clearance; activity log in plain words |
| **Your organisation** | Nothing about one organisation is built in: import yours from spreadsheets |
| **Screens** | Dashboard, organisation explorer (cluster map), search (Ctrl+K), light and dark themes, any window size, zoom |
| **Offline** | No document, question or answer ever leaves your network |

## 2. How it works

```
 Desktop app (Electron + React)  <-- local network -->  FastAPI backend  -->  PostgreSQL (all data)
                                                               |         -->  Ollama (embeddings + chat model)
                                                        policy.py = the one place that decides who may read what
```

1. **Upload.** A file is read, cut into short passages that never mix privacy labels, turned into vectors by the
   embedding model, and stored in the owning department's own database schema.
2. **Ask.** The server works out what this person may read right now (role, department, projects, clearance, active
   grants), searches only those passages, checks every one a second time, and gives the AI **only** those.
3. **Check.** The draft answer is compared with its sources; invented figures, identifiers and names are removed or the
   draft is withheld.
4. **Record.** The conversation is saved for that person alone, and the activity log records who did what, never the text.

The client holds no data, no secrets and no permission logic.

## 3. Organisation, roles and privacy levels

```
 Headquarters
   +-- Headquarters divisions (HR, Finance, Internal Audit ...)
   +-- Research cluster
         +-- Laboratory
               +-- Department   (owns a private document store)
                     +-- Project (may have partner departments; has a team)
                           +-- Documents
```

Units and departments can be added while the system runs, and every name can be changed.

### Roles

| Role | Reads in full | Can also do |
|---|---|---|
| **Staff** (employee) | Own department up to *Department* level | Chat, upload to own department, request access |
| **Department head** | Everything in the own department | Decide requests, give and revoke grants, co-working, project teams, clearance, ask for accounts, own activity log |
| **Director** (of a cluster or laboratory) | Everything in every department below | The same for any department below; manage units and departments below; unit activity log |
| **Headquarters** | Everything | Everything; **only headquarters creates accounts** and sets passwords; names, emblem, import, emptying data |

A **Principal Investigator** (or cleared member) of a project also reads that project's confidential content in their own
department. An administrator can raise one employee's **clearance** to confidential, inside their own department only.
Titles such as "Director General" are settings.

### Privacy levels

| Level | Who reads it without special permission |
|---|---|
| **Institute-wide** | Everyone |
| **Cluster** | Everyone in the same research cluster |
| **Laboratory** | Everyone in the same laboratory |
| **Department** | The department and its management chain |
| **Confidential** | The head, the management chain and headquarters; staff only as Principal Investigator, cleared member or with clearance |

Two extra switches on a document: **Department restricted** (never leaves the department, not even by a grant) and
**Share with project partners**. Individual paragraphs can be labelled inside the file:

```
[[CONFIDENTIAL]] This paragraph is confidential. [[/CONFIDENTIAL]]
```

Markers: `[[PUBLIC]]`, `[[CLUSTER]]`, `[[LAB]]`, `[[INTERNAL]]`, `[[CONFIDENTIAL]]`, `[[DEPT-ONLY]]`. Inside an open
marker the highest level wins. The upload screen has a helper that inserts them.

> **Label with care.** HRAG enforces exactly what a document is labelled. A confidential file uploaded again under a
> lower label can be read by whoever that lower label allows.

## 4. Sharing: grants, projects, co-working and access requests

| Way of sharing | Who starts it | What it opens | Ends |
|---|---|---|---|
| **Grant** | Owning department's head, a director above, or headquarters | Shareable content up to a level, optionally one project, to a department, unit or person | Revoke, or expiry date |
| **Share with project partners** | Department managers or the project's Principal Investigator | That document, up to its own level, to the project team and partner heads | Untick, remove partner or member |
| **Co-working** | Invitation by the owner, or a request by another department for a project *open to co-working*; the other side must agree | Partnership on the project, plus other project files if the owner offers them | Either side, at once |
| **Access request** | Anyone, after a restricted reply, or for a joint project | What the decider approves, to that person or their department | Revoke the resulting grant, or lower clearance |

Rules that always hold: grants never expose department-restricted content; a grant never changes access to your own
department; revocation works on the very next question.

## 5. Using the app

On first start the app asks for the **server address** (`http://localhost:8000` on the server itself, otherwise
`http://<server address>:8000`). Then sign in.

| Screen | What you do there | Who sees it |
|---|---|---|
| **Home** | Ask a question, see what is waiting for you, activity counts | Everyone |
| **Chat** | Talk to VYOMA; open sources; request access; rename or delete conversations; edit or delete your questions | Everyone |
| **Documents** | Files folded under their projects, plus *Shared with you by others*; upload, share, view-only, delete | Everyone (actions follow role) |
| **Analyse** | A CSV or Excel file from your own PC (not stored), or a stored one you may download (open it, press **Analyse**): insights and charts, check and clean, compare two files, search, printable report | Everyone |
| **Requests & grants** | *To decide*, *Co-working* / *Joint projects*, *My requests*, *Grants* / *Shared with me*; the bell counts news | Everyone |
| **Explorer** | A map of the part of the organisation you may see: a row of its top branches, the units of the chosen one, and that unit's departments with a find box and sorting | Everyone |
| **Administration** | Tabs: Structure, People, Accounts, Projects, Settings | Heads, directors, headquarters (Settings: headquarters) |
| **Audit log** | What happened, in sentences | Heads, directors, headquarters |

Excel workbooks (every visible sheet as a table, cell notes, charts with their values, text boxes) and PowerPoint decks
(slide text, tables, charts, SmartArt diagrams, connections between shapes, speaker notes) are read as text, so VYOMA can
summarise and answer about them. Pictures that hold a chart or diagram only as pixels are described by the local vision
model (`HRAG_VISION_MODEL`, default `llava:7b`; empty switches it off) and marked *described automatically*. Hidden sheets,
rows, columns and slides are left out.

Also: **Ctrl+K** searches; **Ctrl +**, **Ctrl -**, **Ctrl 0** zoom; the key button at the bottom of the menu changes your
password; the theme switch is below the menu.

### Common tasks

| I want to | Do this |
|---|---|
| Get access to something VYOMA called restricted | Press **Request access** on the reply; watch *My requests* |
| Approve a request | Bell, then **Requests & grants > To decide**; choose level, person or department, expiry |
| Check, clean, compare or search a data file | **Analyse**: choose the file, then the tab you need. Cleaned data, differences and search results download as Excel or CSV |
| Save a data report as PDF | **Analyse > Overview > Printable report**, then **Print or save as PDF** |
| Share files with another department | **Requests & grants > Grants**: pick the receiver, optional project, level and expiry |
| Work together on a project | **Requests & grants > Co-working**: invite, or ask to join; the other head accepts |
| See what others shared with me | **Documents**, or ask VYOMA to *list the documents shared with me* |
| Add documents | **Documents > Upload**: choose files or a folder (PDF, Word, **Excel**, **PowerPoint**, text), department, project, level. Choose ONE file to label paragraphs by hand: this works for every type |
| Change my name or job title | Click your name at the bottom of the menu: **Your profile** (name and designation, for example *Scientist C*; the designation does not change what you may read) |
| Go from a project to its files | **Explorer**: open a department, then **Open its documents** on the department or on a project |
| Add a person | Heads and directors: **Administration > Accounts > ask for a new account**. Headquarters approves it |
| Let a staff member read confidential files | **Administration > People**: set clearance (set it back to remove) |
| Add or edit information about a cluster, laboratory or department | **Administration > Structure > Add details** (or **Details**): description, and for units the short form and location. Headquarters: any; a director: their own unit and below; a head of department: their department. It shows in **Explorer**, and VYOMA can answer from it |

## 6. Asking VYOMA

| Situation | What you get |
|---|---|
| The documents you may read answer it | An answer with numbered, clickable sources |
| Only restricted content matches | **Restricted**: the owning department's name and *Request access* |
| You can answer partly, and something better is restricted | The answer, plus a *More information is restricted* card |
| Nothing matches | A polite reply that the information was not found. VYOMA does not guess from general knowledge |
| The draft cannot be verified | The relevant passages are shown instead |
| *hello*, *what can I see?* | An instant reply |
| *list the documents shared with me* (or by a department, or for a project) | An instant list; numbers open the files |
| *explain in detail* | A longer answer to your previous question |
| *total budget*, *difference in loss % of A and B*, *average*, *highest*, *profit this month*, *change between 30 and 120 days* | Worked out by HRAG from the tables in your files (not by the AI model), with every figure used |
| *draw a line chart of adhesion against time*, *pie chart of the budget* | A bar, line or pie chart drawn from your files. The **Chart type** list on the chart redraws it as column, horizontal bar, line, area, pie or doughnut (those that suit the figures), with a table view and *Save picture* |
| *summarise this report*, *explain the X project*, *compare these two* | The whole of the files is read (as far as you may), then explained in VYOMA's own words. The headings follow what the document is about |
| *give me insights from the exposure readings*, *anything unusual in this data?*, *average of each material* (a large sheet) | HRAG reads every row and says what stands out: differences between groups, change over time, figures that move together, odd readings, blanks, with charts. Rows are not listed |
| *which material degraded the most?*, *which lost the most strength?* (a large sheet) | How far each group moved from the first stage to the last, figure by figure |
| The model says "not found" but the lines are there | The matching lines are quoted word for word, with their sources |
| *what risks are noted?* right after asking about a project | An answer about that same project |
| *how many projects are there?*, *list all labs*, *who owns X?*, *who is working on it?*, *who heads my department?* | An instant reply from the organisation's records, limited to what your screens show |
| *how do I upload a document?*, *what are the privacy levels?* | Instant instructions that fit your role |
| *what does DMRL do?*, *tell me about the naval cluster*, *which cluster is NMRL in?*, *where is NSTL?*, *which lab works on sonar?* | An instant reply from the published descriptions of the units |

**Ask about projects and files.** Above the question box, *Ask about projects or files...* opens a list of the
projects and files you can see (the same ones as on *Documents*, which also has an *Ask* link beside every file and one
above every project's files). Tick as many as you like, projects and files together. Every question is then answered from those alone: handy to go
through one report, workbook or deck, or two related ones. Wording does not have to match the project's name, and a figure caption or table row is found
even if the question is phrased differently. It only narrows the search: you still get nothing you may not read, and a
file that holds restricted passages shows the usual *restricted* notice. Choosing is recorded in the audit log (the
choice, never the text). The x on the chip, or *New chat*, goes back to everything.
The list shows how many files of each project you can read (*No files you can read* if none). Asking about a project
that holds no file at all gets a reply saying so, with its owning department and partners.

**Your conversations.** Hover over a conversation in *History* (on a small screen the buttons are always there) to rename
or delete it. Under each of your questions are **Edit** (replaces that question and everything after it with the new
reply) and **Delete** (removes the question and its reply). Deleting cannot be undone; access requests you already sent
stay. Nobody else can see or change your conversations.

**Figures and charts** come from tables: Excel and CSV sheets, tables in Word, PowerPoint and PDF files, and the data
behind Office charts. A table needs a header row naming its columns. When a file does not hold what the question needs
(for example costs but no revenue for a profit), VYOMA says so. Restricted passages are never added up; the answer says
when a file holds some.

**Summaries and explanations** read every passage you may read of the files meant (up to eight at a time). A long file is
read part by part first, which takes a while the first time (about half a minute for every few pages without a graphics
card); the notes are kept, so the next request is much quicker. Figures in a summary are checked against the files; the
wording is the model's own, so check important points.

**Large sheets of readings** (20 rows or more, with a header row) are not sent to the AI model: HRAG reads every row and computes the overview and the answers itself. It reports patterns, not causes. Columns it recognises: words that sort the readings into up to 12 kinds (material, batch), a stage the readings are taken along (days, hours, cycles) and the measured figures. To try it: `data/drdo/docs/nmrl/NM-T2_exposure_readings.xlsx` (invented, 144 rows, 10 columns; `python data\drdo\build_experiment.py` rewrites it).

**Laboratories and clusters.** When units have descriptions (the DRDO structure does), everyone who is signed in can
ask what a laboratory or cluster does, which cluster it belongs to, where it is and which one works on a subject. Only
the name, short form, description, cluster and location are told: never heads, departments, people, counts or files.

Organisation questions are recognised only in common wordings like those above; anything else is searched for in the
documents. Questions work best when they name the project or subject. Without a graphics card an answer takes roughly 15 to 45
seconds. **Check important figures against the cited source:** a small AI model can misread a passage even though every
passage it sees is one you may read.

## 7. What you need

| | Server PC | Client PCs |
|---|---|---|
| Windows | 10 or 11, 64-bit | 10 or 11, 64-bit |
| Memory | 16 GB or more recommended | Any current PC |
| Disk | About 10 GB free | About 300 MB |
| Software | Python **3.12** (not 3.13), PostgreSQL 16, Ollama with `nomic-embed-text` and a chat model | Only the HRAG `.exe` |
| Graphics card | Optional; makes answers much faster | Not needed |

Chat model: `llama3.2` on a PC without a graphics card, `llama3.1:8b` with one. Node.js 20 is needed only to build the
`.exe` or to run the app from source.

## 8. Installing the server

### A. A PC with internet

`scripts\setup_dev.ps1` does all of this section in one go (see the quick start at the top). By hand:
Commands are PowerShell, from the project folder unless stated.

```powershell
ollama pull nomic-embed-text
```

```powershell
ollama pull llama3.2
```

Create the database: open *SQL Shell (psql)* and run `CREATE DATABASE hrag;`

```powershell
py -3.12 -m venv .venv
```

```powershell
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Copy `.env.example` to `.env`. Set your PostgreSQL password in `HRAG_DATABASE_URL`, a long random `HRAG_JWT_SECRET`, and
`HRAG_CHAT_MODEL=llama3.2`. Never share or commit `.env`.

```powershell
cd backend
```

```powershell
..\.venv\Scripts\python.exe -m app.cli init-db
```

```powershell
..\.venv\Scripts\python.exe -m app.cli create-hq --username hq --password "choose-a-password"
```

Then load an organisation ([section 13](#13-your-own-organisation-and-the-sample-ones)).

### B. A PC without internet

| Situation | Follow |
|---|---|
| First installation, using a second PC that has internet | `SETUP_GUIDE.txt` (`scripts\download_requirements.ps1`, then `scripts\setup_offline.ps1`) |
| First installation from a complete bundle made on a working PC | `scripts\make_offline_bundle.ps1 -Zip`, carry it over, run `setup_offline.ps1` inside it |
| HRAG already runs there and you bring new code | `UPDATE_GUIDE.txt` |

## 9. Starting, stopping and connecting other PCs

1. PostgreSQL runs as a Windows service. Make sure Ollama is running (llama icon near the clock).
2. Double-click `start_backend.bat` and keep the window open. `http://localhost:8000/health` should show
   `{"status":"ok"}`. Close the window (or press Ctrl+C) to stop.
3. Open the desktop app: the built `.exe`, or `start_frontend.bat` (needs Node.js and `frontend\node_modules`).

**Other PCs on the network.** On the server, in PowerShell opened with *Run as administrator*:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\allow_lan.ps1
```

It opens port 8000 to the local network only and prints the address to type on the other PCs. `-Remove` closes it again.

**HTTPS** (recommended beyond a trusted network): set `HRAG_SSL_KEY` and `HRAG_SSL_CERT` to PEM files before running
`start_backend.bat`, and enter the certificate's fingerprint on the app's setup screen. See `frontend/README.md`.

## 10. Building the desktop .exe

The `.exe` is built on the PC where you want it, with one script:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_client_exe.ps1
```

Result, in `frontend\release`:

| File | Use |
|---|---|
| `HRAG Client Portable 0.3.0.exe` | Copy to any PC and double-click; nothing is installed |
| `HRAG Client Setup 0.3.0.exe` | A normal installer |

**On a PC without internet** the script needs a small *build kit*. Make it once on a PC that has built the `.exe` before:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\make_build_kit.ps1
```

Carry `HRAG_build_kit.zip` from the Desktop to the offline PC and run there (change the path):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_client_exe.ps1 -Kit "E:\HRAG_build_kit.zip"
```

The kit is needed only once; later builds use the same command without `-Kit`. It holds Node.js and the packaging tools.
If that PC has no `frontend\node_modules` folder, make the kit with `-WithPackages`. `-CheckOnly` says what is missing
without building. The `.exe` files are not code-signed, so Windows may ask: *More info > Run anyway*.

## 11. Updating an existing installation

Database changes apply themselves; settings, people, documents, grants and chats are kept. The full procedure, including
backup, roll back and a test checklist, is in **`UPDATE_GUIDE.txt`**. In short, from the new folder:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\apply_update.ps1 -Target "C:\HRAG\HRAG_project"
```

```powershell
cd C:\HRAG\HRAG_project\backend; ..\.venv\Scripts\python.exe -m app.cli reindex
```

```powershell
cd C:\HRAG\HRAG_project; powershell -ExecutionPolicy Bypass -File scripts\build_client_exe.ps1
```

## 12. Looking after the server

Run these from `backend\` as `..\.venv\Scripts\python.exe -m app.cli <command>`.

| Command | What it does |
|---|---|
| `init-db` | Creates or upgrades the tables |
| `create-hq --username NAME --password PASSWORD` | Creates a headquarters account |
| `list-users` | Prints the sign-in names (passwords can never be read back) |
| `reset-password --username NAME` | Sets a new password, for example if headquarters forgot it |
| `check-ollama` | Checks that the AI models answer |
| `import-org FOLDER [--check\|--replace\|--require-change]` | Loads an organisation from a folder |
| `reindex` | Reads and cuts all stored documents again (after an update that improves this) |
| `empty-data documents\|everything` | Deletes data and starts the activity log afresh; cannot be undone |

**Backup** (into the `backups` folder):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\backup_database.ps1
```

**Restore** (replaces the current data; close the backend first):

```powershell
& "C:\Program Files\PostgreSQL\16\bin\pg_restore.exe" -U postgres -h localhost -d hrag --clean --if-exists "backups\<file>.dump"
```

## 13. Your own organisation and the sample ones

A DRDO structure (organisation, seven clusters, 51 laboratories; departments, projects and people are fed later by CSV) is
kept on the office machines only: `data/drdo/`, see `docs/DRDO_STRUCTURE.md`.
It also holds a small TEST set for two laboratories (NMRL and DMRL: two departments each, ten test accounts, four
projects and eight invented documents: two Excel workbooks (one with a chart), a PDF report with graphs and a PowerPoint
deck with a chart, table and flow diagram per laboratory). `python data\drdo\build_test_docs.py` rewrites them (developer
tool: needs openpyxl, python-pptx and matplotlib; the application needs none). Remove the test folder content when real data arrives.

**Your own.** Sign in as headquarters, **Administration > Settings > Import your organisation**: download the example
folder, replace its rows with yours, choose the folder, **Check**, then **Replace and import**. This deletes the current
organisation (your own account stays). Format: `data/README_IMPORT.md`. You can also rename everything under *Names and
titles*, or remove the sample documents with *Empty the data*.

**NIART** (`data/niart/`): a hypothetical institute with 7 research clusters, 28 laboratories, 115 departments, 587
accounts, and 18 projects with 44 documents in three laboratories. Every person is invented.

```powershell
cd backend; ..\.venv\Scripts\python.exe -m app.cli import-org ..\data\niart --replace
```

It asks you to type `REPLACE` and choose the password for the new accounts; Ollama must be running (about 1.5 minutes).
Sign-in names: `docs/NIART_LOGINS.md`. Questions with expected results: `docs/NIART_TESTS.md`.

| Sign in as | Role |
|---|---|
| `admin` | Headquarters |
| `dg.computing` | Cluster director general |
| `dir.cai` | Laboratory director |
| `head.cai.ml`, `head.cai.dl` | Department heads |
| `pi.cai.vision` | Principal Investigator |
| `sci.cai.ml`, `sci.esrl.battery` | Scientists |
| `head.hr` | Headquarters division head |

**Showing the app (the demo).** With the DRDO structure and its test departments loaded (`data\drdo`) and Ollama
running, double-click `HRAG_demo.bat` (it starts the server if it is off). It asks for the headquarters password and a password to give
the ten test accounts. Then it uploads the test files and a few notes, asks VYOMA every kind of question (greetings,
laboratories and clusters, figures, charts, summaries, comparisons, restricted and not-found ones), and creates access
requests, grants (including one given and revoked), co-working invitations and account requests: some finished, some left
waiting for you. You check it all with **two sign-ins**, `head.nmrl.coatings` and your headquarters account. Every answer
is saved in `HRAG_demo_report.txt`, with a CHECK line where the right answer is known, and what is left for you in
`HRAG_demo_steps.txt`. `HRAG_demo.bat quick` leaves out the slow summaries. Without a graphics card it takes 15 to 40
minutes. It changes the data of the server you point it at, so take a backup first (section 12).

**Meridian Institute** (`data/demo_org/`): a smaller sample with 3 laboratories, 9 departments and the same kind of
documents: from `backend\`, `..\.venv\Scripts\python.exe ..\data\demo_org\seed_demo.py --password "<choose one>"`.
Logins and a demo script: `docs/DEMO.md`.

## 14. Configuration

Settings are lines in `.env` on the server; restart the backend after changing them.

### Installing Ollama and the models

`HRAG_ai_setup.bat` does it. On a PC with internet, double-click it: it downloads Ollama 0.40.21 and the models
(`nomic-embed-text`, `llama3.2`, `llava:7b`, `qwen3.5:4b`, `qwen3.5:9b`, `gpt-oss:20b`, about 35 GB) into the folder
`HRAG_ai` beside it, after asking. Copy the bat and that folder to the server (an NTFS or exFAT drive), double-click it
there and choose Install; it checks every file before using it. `HRAG_ai_setup.bat check` only reports what is there,
and `HRAG_ai_setup.bat download gpt-oss:20b` fetches only what you name.

### Changing the AI model

`HRAG_compare_models.bat` asks every installed model the same questions (`compare_questions.txt`) through a temporary
server and writes the answers side by side into `compare_results\`.

Double-click `HRAG_model.bat` on the server, type the number of the model, and restart the backend. Nothing else changes:
documents do not need re-loading, because search uses its own model (`nomic-embed-text`).

A server without internet gets a model from a PC that has it. On the internet PC:

```powershell
ollama pull gpt-oss:20b
```
```powershell
.\HRAG_model.bat pack gpt-oss:20b E:\models-to-carry
```

Carry the folder across and, on the server:

```powershell
.\HRAG_model.bat add E:\models-to-carry
```

The server needs an Ollama as new as the internet PC's, or newer. Bigger models want a graphics card: `qwen3.5:9b`
or `gpt-oss:20b` on a 16 GB card. With such a card also set these in `.env`, so long documents are read in bigger
pieces and detailed answers are not stopped early:

```
HRAG_NUM_CTX=8192
HRAG_DETAIL_TOKENS=1200
```

| Variable | Default | Meaning |
|---|---|---|
| `HRAG_DATABASE_URL` | local `hrag` database | PostgreSQL connection |
| `HRAG_JWT_SECRET` | (set it) | Signs sign-ins; long and random |
| `HRAG_JWT_TTL_MINUTES` | 480 | How long a sign-in lasts |
| `HRAG_CHAT_MODEL` | `llama3.1:8b` | Answering model; `llama3.2` without a graphics card |
| `HRAG_EMBED_MODEL` | `nomic-embed-text` | Search model; after changing it run `reindex` |
| `HRAG_OLLAMA_URL` | `http://localhost:11434` | Where Ollama runs |
| `HRAG_TOP_K` | 4 | Passages given to the model; fewer is faster |
| `HRAG_MIN_SIMILARITY` | 0.55 | How close a passage must be to count |
| `HRAG_MAX_TOKENS` / `HRAG_DETAIL_TOKENS` | 300 / 700 | Longest answer / detailed answer |
| `HRAG_GENERAL_KNOWLEDGE` | false | Allow clearly marked answers without documents |
| `HRAG_KEEP_ALIVE` / `HRAG_WARMUP` | 60m / true | Keep the models loaded; load them at start |
| `HRAG_NUM_CTX` / `HRAG_LLM_TIMEOUT` | 4096 / 300 | Model context size / longest wait in seconds |
| `HRAG_HISTORY_TURNS` | 3 | Earlier questions of a conversation taken into account |
| `HRAG_PUBLIC_ORG_WIDE` | true | Institute-wide content visible to the whole organisation |
| `HRAG_MAX_UPLOAD_MB` / `HRAG_CHUNK_CHARS` | 25 / 900 | Largest upload / passage size |
| `HRAG_THINK` | `false` | Let a "thinking" model (for example qwen3.5) reason before answering; much slower |
| `HRAG_VISION_MODEL` | `llava:7b` | Ollama model that describes pictures inside Excel and PowerPoint files; empty = skip pictures |
| `HRAG_VISION_MAX_PICTURES` / `HRAG_VISION_TIMEOUT` / `HRAG_VISION_MIN_BYTES` | 6 / 180 / 8000 | Pictures read per file / seconds per picture / smaller images (logos) are ignored |
| `HRAG_CORS_ORIGINS` | `*` | Allowed browser origins |
| `HRAG_PORT`, `HRAG_SSL_KEY`, `HRAG_SSL_CERT` | 8000, none | Environment variables read by `start_backend.bat` |

## 15. Security

1. Access is enforced **before** the language model sees anything; the model is never asked to keep a secret.
2. A passage never mixes labels.
3. Two independent checks: a database filter built from the person's permissions, then `policy.decide()` on every passage.
4. The check for hidden matches reveals only yes or no and a department name.
5. Passwords are stored as argon2 hashes; the sign-in token stays in the app's memory; `.env` stays on the server.
6. Every department's passages are in a separate database schema.
7. Documents are treated as untrusted data (they cannot give the model instructions), and answers are checked against them.
8. Sign-ins, questions, views, downloads, changes and refusals are logged, without document or question text.

Before real use: choose strong passwords, require them to be changed at first sign-in, use HTTPS, restrict who can reach
the server PC, and back up the database regularly.

## 16. Testing

| What | Where |
|---|---|
| **348 automated tests** (permissions, labels, documents, chat, grants, requests, co-working, audit, import, leak matrix) | `backend/tests/` |
| **End-to-end test matrix** with results, run against a copy of the real data with the real AI models | `docs/HRAG_Test_Matrix.xlsx` |
| **Manual checklist** (about 40 minutes by hand) | `docs/MANUAL_TEST.md` |
| Sample questions with expected results | `docs/NIART_TESTS.md`, `docs/DEMO_TESTS.md` |

Running the automated tests needs a **scratch** database whose name ends in `_test`; it is wiped on every run and any
other name is refused. **Never point the tests at the real `hrag` database.**

```powershell
.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
```

```powershell
$env:HRAG_TEST_DATABASE_URL = "postgresql://postgres:YOUR_PASSWORD@localhost:5432/hrag_test"
```

```powershell
cd backend; ..\.venv\Scripts\python.exe -m unittest discover -s tests
```

They use a stand-in embedder and AI model, so Ollama is not needed.

## 17. For developers

| Path | Contents |
|---|---|
| `backend/app/policy.py` | The permission engine, single source of truth |
| `backend/app/access.py` | Loads the tree, grants, projects and memberships for it |
| `backend/app/ingest.py`, `parsing.py`, `chunking.py` | The one ingestion path |
| `backend/app/retrieval.py` | Scoped search (database filter, vectors, keywords) |
| `backend/app/chat_service.py`, `answering.py`, `guard.py` | Question to checked answer |
| `backend/app/listing.py`, `smalltalk.py`, `suggest.py`, `viewer.py` | Shared-file lists, greetings, suggestions, source viewer |
| `backend/app/orgfacts.py` | Organisation, laboratory and how-to questions answered without the model |
| `backend/app/tables.py`, `datasets.py`, `quotes.py`, `summaries.py` | Calculations and charts; large-sheet insights; quoted lines; whole-file summaries |
| `backend/app/routers/` | The web interface (interactive list at `http://<server>:8000/docs`) |
| `db/001...018_*.sql` | Schema and migrations, applied in order; never edit an applied one |
| `frontend/src`, `frontend/electron` | React screens and the desktop shell |
| `data/` | Sample organisations, importer format, optional large test corpus |
| `scripts/` | Build, update, backup, network and offline scripts |

Technology: Python 3.12, FastAPI, psycopg 3, numpy, PostgreSQL 16 without extensions, Ollama, React, Vite, Tailwind,
Electron 31. Because updates reach the offline PC as code only, **do not add new Python or npm packages** without planning
how to carry them there. `CLAUDE.md` records the project's decisions and history.

## 18. All documents in this project

| File | What it is |
|---|---|
| `README.md` (and `docs/HRAG_README.docx`) | This guide |
| `UPDATE_GUIDE.txt` | Taking new code to the office and running it |
| `SETUP_GUIDE.txt` | First installation with an internet PC and an offline PC |
| `docs/ARCHITECTURE.md` (and Word copy) | How everything works, in detail |
| `docs/HRAG_Overview.pdf` | Two-page summary with a picture |
| `docs/HRAG_Test_Matrix.xlsx` | Test cases and results |
| `docs/MANUAL_TEST.md` | Checks to do by hand |
| `docs/NIART_LOGINS.md`, `docs/NIART_TESTS.md` | NIART sign-ins and questions |
| `docs/DEMO.md`, `docs/DEMO_TESTS.md` | Meridian demo |
| `HRAG_demo.bat` | Runs through the app on the DRDO test departments and leaves cases to finish by hand |
| `HRAG_ai_setup.bat`, `HRAG_model.bat` | Install Ollama and the models; choose the answering model |
| `data/README_IMPORT.md`, `data/README.md` | Import format; large dataset pipeline |
| `frontend/README.md` | The desktop app, HTTPS and certificate pinning |

## 19. Troubleshooting

| Problem | Fix |
|---|---|
| App cannot reach the server | Is the `start_backend.bat` window open, and does `/health` answer? From another PC run `allow_lan.ps1` on the server and check both PCs are on the same network |
| Wrong password | Headquarters can reset it, or `reset-password` on the server |
| *Embedding service failed* | Start Ollama; `ollama list` must show `nomic-embed-text` and your chat model |
| Answers very slow | Use `llama3.2`, keep `HRAG_TOP_K` at 3 or 4; the first question after a long pause also loads the model |
| Everything is restricted or not found | Documents were stored with another search model: run `reindex` |
| A file I should see is missing | Check its level and project in Documents; a *Department restricted* file never leaves its department |
| PowerShell refuses to run a script | `powershell -ExecutionPolicy Bypass -File <script>` |
| `.exe` build mentions *symbolic link* | Run PowerShell as administrator and repeat |
| `.exe` build tries to download without internet | Use the build kit ([section 10](#10-building-the-desktop-exe)) |
| `pip` finds no packages offline | The offline PC needs 64-bit Python **3.12** |

## 20. Known limits

- The answer check catches patterns (figures, identifiers, names, unsupported claims), not meaning. A small model can still
  attach a true figure to the wrong thing. A larger model on a graphics card does better.
- Calculations and charts need tables with a header row; a figure written only in running text, or in a picture, is not
  added up. Comparisons in words (not figures) rest on the model and are the weakest.
- Reading a very long document (a few hundred pages) for the first time takes many minutes without a graphics card.
- Questions that ask the model to compare or calculate from running text are still weak. Questions about *risks* are weak too:
  the small model can list the problem a project sets out to solve as one of its risks.
- A script that asks the server to close the connection after each request (`Connection: close`) can lose the end of a
  very large reply on Windows. The desktop app and browsers keep the connection open and are not affected.
- Scanned pages (pictures of text) are not read. A picture inside an Excel or PowerPoint file is described only when the vision model is installed, and its values may be misread (the description says so).
- A document labelled by hand keeps its labels, but its pictures are not described in that upload.
- Access is only as good as the labels people choose when they upload.
- A Principal Investigator cannot yet decide access requests; the head and management do.
- Not yet done: automated tests of the screens, running the server as a Windows service, code signing the `.exe`, and a
  formal adversarial security review.
