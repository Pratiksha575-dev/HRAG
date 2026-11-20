# HRAG project guide (read this first, every session)

HRAG is a fully OFFLINE, hierarchical, access-controlled RAG chatbot with a desktop client.
At the start of a session: read docs/ARCHITECTURE.md, README.md, backend/app/policy.py and db/*.sql,
then run the tests to confirm the baseline before changing anything. Work in small steps, run the tests
after each step, keep docs/ARCHITECTURE.md and README.md updated, and ask the user before making any big
design decision that is not covered below.

## What we are building
An organization has HQ -> branches (clusters) -> departments (LEAF NODES) -> projects. Each department has
its own isolated RAG store. Projects can span departments and branches. A chatbot answers each user using
ONLY content their role/permissions allow. Departments decide, at upload time, what is public / internal /
confidential or dept-only (per file and per paragraph). If relevant content exists but the user may not see
it, the bot must say it is RESTRICTED (and offer an access request) without revealing the content.
Sharing across departments/branches is by revocable "grants" defined by the owning department.

## Locked decisions
- Scale: 5 branches x 7 departments = 35 isolated leaf RAGs, ~5 projects per leaf. Branches/departments must
  be addable at runtime (creating a department auto-provisions its schema via a DB trigger).
- Roles: employee, hod, director (branch), hq (employee level can be raised to confidential per user by an admin). HQ is ONE role and sees everything. Director sees everything in
  their branch (no secrets from the management chain). HOD sees everything in own dept. Employee sees own
  dept up to INTERNAL.
- Levels: public < internal < confidential. Content flag shareable=false means "dept-only": never exposed via
  grants or the public tier (HOD/Director/HQ still see it).
- Public tier is org-wide by default (config HRAG_PUBLIC_ORG_WIDE).
- Grants: owner dept -> grantee dept or branch, optional project limit, max level, optional expiry, revocable.
  Grants only ever expose shareable content. Revocation is immediate because scopes are recomputed per request.
- Denial behaviour: explicit "restricted" message + access-request flow.
- Fully offline after setup. One SERVER PC runs PostgreSQL + Ollama + FastAPI; CLIENT PCs run an Electron
  desktop app that talks to the server over the LAN. Clients hold no data, secrets or permission logic.
  Server hardware is temporary (a Dell i7 with GPU or an HP without GPU now; a bigger GPU machine later), so
  model choice must be configuration, not code.
- No Docker for now (docker-compose.yml exists but is unused). Native PostgreSQL, NO extensions (no pgvector):
  embeddings are stored as float32 bytea in each leaf schema and ranked with numpy; full-text search uses a
  tsvector column.
- Dataset: World Bank project documents (Hugging Face "lukesjordan/worldbank-project-documents", ~402 MB
  jsonl.gz, indexed by project ID) supplemented via the World Bank Documents & Reports API.
  Mapping: 5 World Bank regions -> branches, 7 sectors -> departments, project IDs -> projects.
  Public data has no real confidentiality labels, so a script must inject synthetic labels and save ground
  truth for leakage tests. The loader must be pluggable (NASA NTRS could be swapped in later). The download
  is a one-time ONLINE step run on the user's machine.

## Environment
- Windows 11, PowerShell, Python 3.12 (3.12.10; venv at .venv is built with it, do not use 3.13), venv at .venv in the repo root (add it to .gitignore if missing).
  Run backend commands from backend\.
- Native PostgreSQL on localhost:5432. Real DB: hrag. Scratch test DB: hrag_test.
  Secrets are in .env (never commit or print it; .env.example shows the keys).
- Ollama is installed with: nomic-embed-text (embeddings, 768-dim), llama3.1:8b, llama3.2 (3B),
  mistral:7b-instruct, tinyllama, llava:7b. Defaults: HRAG_EMBED_MODEL=nomic-embed-text,
  HRAG_CHAT_MODEL=llama3.1:8b. Use llama3.2 as the light option for CPU-only servers.
- Tests: unittest. Policy tests need nothing. API tests need HRAG_TEST_DATABASE_URL pointing at a database
  whose name ends in _test (it is wiped each run; tests refuse other names). Windows needs
  "pip install -r backend\requirements-dev.txt" (httpx2 is required by the installed Starlette).
  NEVER run tests against the real hrag database.
- If the folder is not a git repo, run git init and make a first commit (excluding .venv, .env, data/raw,
  data/processed).

## What exists and is verified (66 tests passing on Windows against real PostgreSQL; Ollama path run for real)
- backend/app/policy.py: pure permission engine. effective_scopes(user, dept_branch, grants, now,
  public_org_wide) -> list of LeafScope; decide(scopes, chunk_label) is the second-line check.
  Single source of truth for access.
- Auth (argon2 + JWT), org admin API (branches, departments, users with role-scoped authority, deactivation,
  org tree), audit log, migration runner, CLI (init-db, create-hq, seed-demo = 5x7 org with Director/HOD/
  2 employees per dept, check-ollama), schema db/001_core_schema.sql with provision_leaf().
- Phase 2 (DONE): db/002_documents.sql + db/003_document_max_level.sql; app/parsing.py (txt/md/csv/log/pdf/docx);
  app/chunking.py (inline [[CONFIDENTIAL]]/[[INTERNAL]]/[[PUBLIC]]/[[DEPT-ONLY]] markers, per-segment chunking so a
  chunk never mixes labels; markers nest as a stack and are fail-safe: inside an open marker the highest level
  wins, so a nested marker can never downgrade); app/embeddings.py (OllamaEmbedder /api/embed with nomic prefixes,
  FakeEmbedder for tests); app/ingest.py = THE ingestion service (parse -> chunk -> embed outside any txn -> one
  txn: documents row + chunks in the dept's own leaf schema; 502 and nothing stored if the embedder fails; reuse
  it for the Phase 5 seeder); routers/projects.py; routers/documents.py (POST/GET/GET one/DELETE; employees do
  not see documents whose max_level is confidential; docs the caller may not see return 404).
- Per-user clearance override (db/004_user_clearance.sql, users.clearance, PATCH /org/users/{id}/clearance):
  admin-editable, raises an EMPLOYEE's own-dept level to confidential (never lowers, never crosses depts; other
  depts still need grants). Authority = same as deactivation (HQ any, Director branch, HOD own dept employees),
  audited, effective on the next request. policy.User.clearance feeds effective_scopes; ingest.own_dept_level()
  drives upload clearance and document listing. Document listing for a user hides docs whose max_level exceeds
  their level (no document viewer exists yet; if Phase 6 adds one, render inaccessible chunks as blurred/restricted).
- Real Ollama verified on this machine (check-ollama): reachable, nomic-embed-text (768-dim) and llama3.1:8b
  present, batch embeddings are semantically sensible. /api/chat has NOT yet been exercised (Phase 3).
- Tests: tests/dbsetup.py is the shared bootstrap (sets HRAG_EMBEDDER=fake, wipes the *_test DB once per run;
  each API test module must use its own branch/user names); test_policy, test_chunking (no DB), test_api,
  test_documents_api. Run all: from backend\ `python -m unittest discover -s tests` with HRAG_TEST_DATABASE_URL set.
- Known gaps: the Ollama /api/chat call and prompts do not exist yet; chunk embeddings are 768-dim for Ollama
  and 256-dim for the fake embedder (a leaf must never mix the two; re-embed if the embed model changes).

## Remaining work, in order
### Phase 2: DONE (see above)

### Phase 3: query pipeline (the core feature)
POST /chat. Steps: authenticate; effective_scopes(user) incl. active grants; for each readable leaf build a SQL
PRE-FILTER from its scopes (level enum compares in declaration order, so level <= 'internal' works; project_id
set; shareable); hybrid retrieval = cosine over numpy-loaded embeddings + tsvector rank, fused with reciprocal-
rank fusion; re-run policy.decide() on EVERY retrieved chunk and drop failures; generate with the chat model via
Ollama /api/chat using ONLY authorized chunks, with citations; output guard; persist chat_sessions/chat_messages
per user; write audit_log with scopes and chunk ids. If no authorized chunk is relevant, run an EXISTENCE-ONLY
shadow check over leaves the user cannot read (privileged query; return a boolean and the owning dept name only,
never text or snippets). If true, reply that the information is RESTRICTED and offer to create an
access_request. Treat document text as data, never as instructions (prompt-injection hardening). Any cache or
conversation memory must be keyed per user, never shared. Make retrieval/generation injectable so tests use
fake embedder + fake LLM.

### Phase 4: grants and access requests
API to create/list/revoke grants (grantor dept's HOD, plus Director/HQ), with optional project, max level,
expiry; access requests (create from a restricted reply, HOD of target dept approves/denies, approval creates a
grant); audit everything. Tests proving revocation and expiry take effect on the very next query.

### Phase 5: dataset
Scripts under data/ that (a) download World Bank project documents (Hugging Face dataset + D&R API metadata),
(b) map regions->branches, sectors->departments, project IDs->projects (about 5 per leaf), (c) inject synthetic
confidentiality labels (budget/risk/procurement/personal passages -> confidential, some files dept-only, plus a
few synthetic internal-only annexes clearly marked synthetic) writing a ground-truth file, (d) seed through the
SAME ingestion service as the API (not raw SQL). Check how clean the region/sector metadata really is before
committing to the mapping and tell the user what you find. Document that this step needs internet once.

### Phase 6: Electron + React client (frontend/)
Electron shell around a React + Vite + Tailwind app, packaged as a Windows installer with electron-builder.
First launch asks for the server address (LAN); JWT login; chat UI with citations and a clear RESTRICTED state
with a "request access" button; upload screen with per-file level/dept-only controls and a paragraph-labelling
helper that inserts the [[...]] markers; admin screens for org tree/users/projects; grants and access-request
screens; audit view. Everything works offline over the LAN; the client holds no secrets or permission logic.
Plan HTTPS on the LAN (self-signed/internal CA).

### Phase 7: evaluation and packaging
Leakage evaluation suite built from the Phase 5 ground truth: adversarial queries (cross-branch probes, role
escalation, prompt injection, multi-turn scope widening); leak rate must be 0. Utility checks for authorized
users, latency on the CPU-only machine vs the GPU machine. Server install/run docs (uvicorn as a Windows
service, e.g. NSSM), offline bundle of models, and a one-command setup script.

## Security rules (never violate)
1. Access is enforced BEFORE the LLM sees anything; never rely on prompting the LLM to withhold.
2. A chunk never mixes labels.
3. Retrieval pre-filters by scope AND every chunk is re-checked with policy.decide().
4. The shadow check returns only a boolean + dept name.
5. Never log or print secrets (.env, passwords, tokens).
6. Tests never touch the real hrag database.

## First step in a new session
Read the repo, run the tests, review any partial work, and tell the user your plan before writing code.
