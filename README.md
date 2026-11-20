# HRAG — Hierarchical, access-controlled RAG (offline)

Status: **Phases 1-5 done** — architecture, DB schema, policy engine, auth, org/user admin API,
demo seed (5 branches x 7 departments), projects API, document ingestion (parse, label-aware chunking, Ollama embeddings, per-department storage), the access-controlled chat endpoint, revocable grants with access requests, and the World Bank dataset pipeline. See `docs/ARCHITECTURE.md`.

## Layout
- `docs/` architecture and decisions
- `db/` PostgreSQL schema (applied automatically by the app / `init-db`)
- `backend/` FastAPI app + tests
- `frontend/` Electron + React client (see frontend/README.md)
- `data/` dataset scripts and data (git-ignored)
- `docker-compose.yml` optional, not needed for the native setup

## Setup on Windows (native PostgreSQL, no Docker)
1. Install PostgreSQL 13+ (any recent installer). Remember the `postgres` password.
2. Create the database: open *SQL Shell (psql)* and run `CREATE DATABASE hrag;`
3. In the project folder: `copy .env.example .env` and edit the password / secret.
4. Create a virtualenv and install:
   ```
   py -3.12 -m venv .venv
   .venv\Scripts\activate
   pip install -r backend\requirements.txt
   ```
5. Initialise and seed (from `backend\`):
   ```
   cd backend
   python -m app.cli init-db
   python -m app.cli create-hq --username admin --password "hrag@123"
   python -m app.cli seed-demo --password "hrag@123"
   ```
   `seed-demo` creates 5 branches x 7 departments (35 isolated leaf RAG schemas), one Director
   per branch, one HOD and two employees per department. Usernames are listed in
   `data/processed/demo_users.csv` (e.g. `dir.south-asia`, `hod.south-asia.health`,
   `emp1.south-asia.health`).
6. Check Ollama (needs `ollama serve` running and the models pulled):
   ```
   python -m app.cli check-ollama
   ```
   It reports reachability, whether `nomic-embed-text` and `llama3.1:8b` exist (override with
   `HRAG_EMBED_MODEL` / `HRAG_CHAT_MODEL`; use `llama3.2` on CPU-only servers) and embeds a sample string.
7. Run the API: `uvicorn app.main:app --host 0.0.0.0 --port 8000` then open
   http://localhost:8000/docs

## Uploading documents
`POST /documents` (multipart: `file`, `dept_id`, optional `project_id`, `default_level`, `shareable`,
`doc_type`). Supported: txt, md, csv, log, pdf, docx. Paragraphs can be labelled inline:
`[[CONFIDENTIAL]]...[[/CONFIDENTIAL]]`, `[[INTERNAL]]`, `[[PUBLIC]]`, `[[DEPT-ONLY]]` (markers are stripped;
nested markers can only raise the level). See `/docs` for projects and documents endpoints.

## Chatting
`POST /chat` with `{"message": "...", "session_id": optional}` returns `status` (`answered`, `restricted`,
`no_match` or `guard_blocked`), `answer`, `citations` and, for `restricted`, the owning department names. The
bot only ever sees content the caller may read; if relevant content exists but is off-limits it replies that it is
restricted. Config: `HRAG_CHAT_MODEL` (default `llama3.1:8b`, use `llama3.2` on CPU-only servers), `HRAG_TOP_K`,
`HRAG_MIN_SIMILARITY`, `HRAG_NUM_CTX`, `HRAG_LLM_TIMEOUT`. History: `GET /chat/sessions[/{id}]` (own sessions only).

## Sharing and access requests
Owner departments share with `POST /grants` (`grantor_dept_id`, `grantee_type` dept|branch, `grantee_id`,
optional `project_id`, `max_level`, `expires_at`) and withdraw with `POST /grants/{id}/revoke`; both take
effect on the very next chat query. When a reply is `restricted`, send its `message_id` to
`POST /access-requests`; the owning HOD (or Director/HQ) lists `GET /access-requests?box=inbox` and decides with
`POST /access-requests/{id}/decide`. Only shareable (not dept-only) content is ever exposed through a grant.

## Demo organisation (default)
A fictional research institute (3 city labs, 9 departments, 18 projects, 44 PDF documents with real, specific content and
public / internal / confidential / dept-only labels). Logins, the role matrix and a step-by-step demo script are in
`docs\DEMO.md`. Load it from `backend\` (Ollama running; `--reset` wipes the target database's organisation data and asks
you to type RESET):
```
..\.venv\Scripts\python.exe ..\data\demo_org\seed_demo.py --password "Demo-pass-123" --reset
```

## Large-scale test dataset (World Bank documents, optional)
See `data\README.md`: two one-time ONLINE steps, then an offline build and seed. Useful for scale tests only.

## Tests
First `pip install -r backend\requirements-dev.txt` (Python 3.12).
Policy tests need nothing:
```
cd backend
python -m unittest discover -s tests -v
```
API tests need a **scratch** PostgreSQL database whose name ends in `_test` (it is wiped
on every run, and the tests refuse to touch any other name). One-time setup in SQL Shell (psql):
`CREATE DATABASE hrag_test;` then, in PowerShell:
```
$env:HRAG_TEST_DATABASE_URL = "postgresql://postgres:YOUR_PG_PASSWORD@localhost:5432/hrag_test"
python -m unittest discover -s tests -v
```
Without that variable the API tests are skipped (or use `pgserver` on Linux/macOS).
