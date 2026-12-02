# HRAG: Hierarchical, access-controlled RAG chatbot (fully offline)

HRAG is a chatbot for an organisation with headquarters, research clusters, laboratories, departments and projects. It answers each
person using **only the documents their role allows**. If relevant information exists but they may not see it, the
bot says it is **RESTRICTED** and lets them request access, without revealing the content.

It runs entirely on your own computers, with **no internet needed after setup**: one server PC runs PostgreSQL, Ollama
(the local AI) and the backend; any number of PCs run the desktop app over the local network.

> Read `docs/ARCHITECTURE.md` for the full explanation of the architecture, user roles, privacy levels and grants.
> Read `docs/DEMO.md` for logins and a step-by-step demo script.

## What it can do

- **Chat with your documents** and get answers with clickable sources (open the cited passage in a viewer).
- **Four roles:** staff, department head, director of a unit (cluster or laboratory), headquarters, plus Principal
  Investigators and project teams.
- **Five privacy levels** (institute-wide, cluster, laboratory, department, confidential) plus **department restricted**,
  set per file or per paragraph, and **share with project partners** for joint projects.
- **Your own organisation:** names, titles, units, departments, projects and people are all editable in the app, and
  headquarters can empty the sample data to load its own.
- **Restricted replies and access requests:** click *Request access*; the owner approves or denies.
- **Grants:** departments share content with departments, units or single people, limited by project and level, with
  an optional expiry; revoking takes effect on the next question.
- **Upload** PDF, Word and text files, with a paragraph-labelling helper.
- **Admin screens:** organisation, users, clearance, projects, grants, requests, audit log.
- **Light and dark themes**, streaming answers, and a source viewer that blurs paragraphs you may not read.

## How it works in one minute

```
 Desktop app (Electron + React)  <--LAN-->  FastAPI backend  -->  PostgreSQL (all data)
                                                    |        -->  Ollama (embeddings + chat model)
                                             policy.py = the one place that decides who may read what
```

1. **Upload:** a file is read, split into small passages ("chunks") that never mix privacy labels, turned into
   vectors by the embedding model, and stored in the owning department's private database schema.
2. **Ask:** the server works out what the user may read (role, position, projects, clearance, active grants), searches only
   those passages, double-checks every one, and gives the AI **only** those passages to write the answer from.
3. **Verify:** an output check rejects invented figures and identifiers; the conversation is saved per user and audited.

## Repository layout

| Path | What is in it |
|---|---|
| `backend/` | FastAPI application (`app/`), the permission engine `app/policy.py`, tests (`tests/`) |
| `db/` | PostgreSQL schema and migrations (applied automatically) |
| `frontend/` | Electron + React desktop app |
| `data/demo_org/` | The demo organisation: people, projects, document text, PDF generator, seeder, test questions |
| `data/demo_files/` | The 44 generated demo PDFs and `manifest.json` (labels and planted secrets) |
| `data/*.py`, `data/loaders/` | Optional large World Bank dataset pipeline (for scale tests) |
| `scripts/` | Offline bundle maker and the offline setup script |
| `docs/` | `HRAG_Overview.pdf` (2-page summary with a picture), `ARCHITECTURE.md` (+ Word copy), `DEMO.md`, `DEMO_TESTS.md` |
| `start_backend.bat`, `start_frontend.bat` | One-click start scripts |

## Requirements

- Windows 10/11, 64-bit. 16 GB RAM or more is recommended. About 10 GB of free disk space. A GPU is optional.
- **Python 3.12** (not 3.13).
- **PostgreSQL 16** (any recent version, no extensions needed).
- **Ollama** with two models: `nomic-embed-text` and a chat model (`llama3.2` for CPU-only machines, `llama3.1:8b`
  if you have a GPU).
- Node.js 20 is needed **only** to develop or rebuild the desktop app, not to run it from the installer.

## Install and run (on a PC with internet)

All commands are PowerShell, run from the project folder unless stated.

**1. Get the AI models (one time, online):**

```powershell
ollama pull nomic-embed-text
```

```powershell
ollama pull llama3.2
```

**2. Create the database:** open *SQL Shell (psql)* (installed with PostgreSQL) and run `CREATE DATABASE hrag;`

**3. Create the Python environment:**

```powershell
py -3.12 -m venv .venv
```

```powershell
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

**4. Configure:** copy `.env.example` to `.env` and edit it. At minimum set your PostgreSQL password in
`HRAG_DATABASE_URL`, a long random `HRAG_JWT_SECRET`, and `HRAG_CHAT_MODEL=llama3.2`. Never share or commit `.env`.

**5. Create the tables and the first admin, then load the demo** (from `backend\`; Ollama must be running):

```powershell
cd backend
```

```powershell
..\.venv\Scripts\python.exe -m app.cli init-db
```

```powershell
..\.venv\Scripts\python.exe -m app.cli create-hq --username hq --password "choose-a-password"
```

```powershell
..\.venv\Scripts\python.exe ..\data\demo_org\seed_demo.py --password "Demo-pass-123"
```

The demo load takes about a minute. Add `--reset` to first **delete all organisation data** in the database (it asks you
to type `RESET`).

**6. Start the server and the app:**

```powershell
.\start_backend.bat
```

```powershell
.\start_frontend.bat
```

In the app, enter the server address: `http://localhost:8000` on the same PC, or `http://<server-ip>:8000` from other
PCs on the network (allow port 8000 in the server's firewall). Check the server is up at `http://localhost:8000/health`.

## Updating an existing installation

New code applies its database changes by itself when the server starts; existing data is kept. Back up first if the data
matters.

## Using your own data

Sign in as headquarters, open **Organisation**: rename the organisation and titles under *Names and titles*, and use
*Empty the data* to remove the sample documents (or everything). The same from `backend\`:

```powershell
..\.venv\Scripts\python.exe -m app.cli empty-data documents
```

## The demo organisation

A fictional research institute, **Meridian Institute for Applied Research**: 3 labs (Bengaluru, Hyderabad, Pune),
9 departments, 18 projects and 44 PDF documents with realistic results, budgets and patent information at different
privacy levels, plus four sharing grants. Every demo user has the password you gave `seed_demo.py`.

| Sign in as | Role | Try |
|---|---|---|
| `ananya.krishnan` | Employee, Bengaluru AI & ML | Ask about the grid-forecasting licence fee: RESTRICTED, with a Request access button |
| `rohan.mehta` | Head of AI & ML | The same question gets the confidential answer; approve Ananya's request in the inbox |
| `meera.iyer` | Director, Bengaluru Lab | Sees the whole lab, but not Hyderabad's confidential content |
| `anjali.rao` | HQ | Sees everything; opens the audit log |

The full user list, grants and a 9-step demo script are in `docs/DEMO.md`. About 70 ready-made test questions for
different users and cases are in `docs/DEMO_TESTS.md`.

## Run it on a PC with no internet (for example, to demo in an office)

### If you can carry only the code (download everything on another PC that has internet)

**Step-by-step instructions for both PCs are in `SETUP_GUIDE.txt`.** In short:

Take just the code and the demo PDFs (for example `git archive --format=zip --prefix=HRAG_project/ -o HRAG_code.zip HEAD`).
On the internet PC, unzip into `C:\HRAG` (giving `C:\HRAG\HRAG_project`; the final zip is written to `C:\HRAG`), open
PowerShell in the project folder and run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\download_requirements.ps1 -CheckOnly
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\download_requirements.ps1 -Zip
```

It downloads the installers, Python packages, both AI models, the desktop client's packages and the client installer
into the project folder (about 6 GB; keep 15 GB free; nothing is installed on that PC) and writes `HRAG_ready.zip` next
to it. On the offline PC: unzip, install whatever is missing from `offline_files\installers`, then run
`powershell -ExecutionPolicy Bypass -File scripts\setup_offline.ps1`.

### If you can carry the whole bundle

You need a bundle made on a PC that has internet. On the **office PC**, Python 3.12, PostgreSQL 16 and Ollama must
already be installed.

**On the PC with internet** (this project, working, with the models pulled):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\make_offline_bundle.ps1 -Zip
```

This builds `HRAG_offline` on the Desktop: the project, every Python package (`wheels\`), **only** the two AI models
(about 2.3 GB), the desktop-app installer, and `setup_offline.ps1`; `-Zip` also makes `HRAG_offline.zip`. Rebuild the
installer first (`npm run dist` in `frontend\`) if you changed the app. Use an NTFS or exFAT USB drive.

**On the office PC:** unzip the folder, open PowerShell inside it and run:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup_offline.ps1
```

It copies the models into Ollama, builds the Python environment from the bundled packages (no internet), asks for the
PostgreSQL password, creates the database, creates an `hq` admin, and loads the demo. Then run
`HRAG_project\start_backend.bat`, install `HRAG Client Setup.exe`, and use the address `http://localhost:8000`.
`setup_offline.ps1 -DryRun` only checks the PC and prints what it would do.

**Before presenting:** turn the network off at home and run the whole demo once; ask one throwaway question about
five minutes before the meeting so the model is already loaded.

## Configuration

All settings are environment variables in `.env`. The most useful ones:

| Variable | Default | Meaning |
|---|---|---|
| `HRAG_DATABASE_URL` | local `hrag` database | PostgreSQL connection string |
| `HRAG_JWT_SECRET` | (set it) | Secret that signs login tokens |
| `HRAG_CHAT_MODEL` | `llama3.1:8b` | Answering model; use `llama3.2` on CPU-only machines |
| `HRAG_TOP_K` | 4 | Sources given to the model (fewer is faster) |
| `HRAG_MAX_TOKENS` | 250 | Maximum answer length |
| `HRAG_KEEP_ALIVE` | 60m | How long the models stay loaded |
| `HRAG_PUBLIC_ORG_WIDE` | true | Whether public content is visible across the whole organisation |

The complete list is in `docs/ARCHITECTURE.md` (section 12) and `.env.example`.

## Tests

221 automated tests. The API tests need a **scratch** database whose name ends in `_test`; it is wiped on every run and
the tests refuse any other name. **Never point them at the real `hrag` database.**

```powershell
pip install -r backend\requirements-dev.txt
```

```powershell
$env:HRAG_TEST_DATABASE_URL = "postgresql://postgres:YOUR_PASSWORD@localhost:5432/hrag_test"
```

```powershell
cd backend
```

```powershell
python -m unittest discover -s tests
```

The tests use a fake embedder and fake AI model, so Ollama is not needed.

## Troubleshooting

| Problem | Fix |
|---|---|
| App says it cannot reach the server | Check `start_backend.bat` is running and `http://localhost:8000/health` opens; for other PCs use the server's IP and allow port 8000 in Windows Firewall |
| Login says wrong password | Use the password you passed to `seed_demo.py`; re-running the seeder resets the demo users' password |
| "Embedding service failed" / 502 | Ollama is not running, or the model is missing: `ollama list` must show `nomic-embed-text` |
| Answers are very slow | Use `HRAG_CHAT_MODEL=llama3.2`, keep `HRAG_TOP_K` at 3 or 4; the first question after a long idle also loads the model |
| Everything says RESTRICTED or no match | The documents were embedded with a different model; reseed with `--reset`, or check `HRAG_EMBED_MODEL` |
| PowerShell blocks `.ps1` scripts | Run them with `powershell -ExecutionPolicy Bypass -File <script>` |
| `pip` cannot find packages offline | The office PC's Python must be 64-bit **3.12**, the same as the PC that built the bundle |

## Security notes

- The desktop app stores no data and no secrets; the login token is in memory only.
- Passwords are hashed with argon2; `.env` is never committed. Do not use the demo password anywhere real.
- For use beyond a trusted network, serve the backend over HTTPS (see `frontend/README.md` for certificate pinning).

## Status

Backend, desktop app, source viewer, streaming answers, grants and access requests, audit log, and the demo
organisation are complete and tested. Still to do: a formal adversarial leakage-evaluation suite, automated UI tests,
running the server as a Windows service, and a fully automated offline installer.
