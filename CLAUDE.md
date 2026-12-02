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
- Scale: demo = 3 labs x 3 departments (see Dataset); the design supports 35+ isolated leaf RAGs. Branches/departments must
  be addable at runtime (creating a department auto-provisions its schema via a DB trigger).
- Roles (extended by the NIART upgrade below): employee, hod, director (branch), hq (employee level can be raised to confidential per user by an admin). HQ is ONE role and sees everything. Director sees everything in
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
- Dataset (DEMO, decided with the user in Nov 2026): a curated, FICTIONAL research organisation, "Meridian Institute for
  Applied Research": 3 labs in different cities (Bengaluru, Hyderabad, Pune) = branches, 3 departments per lab = 9 leaf RAGs,
  2 projects per department = 18 projects (several span labs), 44 PDF documents of real, specific content (results tables,
  budgets, patent numbers, trial data) with public / internal / confidential / dept-only labels and 2 documents carrying
  inline paragraph labels. Code and docs: data/demo_org/, data/demo_files/ (PDFs + manifest.json = ground truth for the
  leakage tests), docs/DEMO.md (logins and demo script). The earlier World Bank pipeline (data/*.py, loaders/) is kept as
  an optional large-scale test corpus, no longer the default; scale 5 branches x 7 departments is no longer a target
  (branches and departments are still addable at runtime). The loader must stay pluggable.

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

## What exists and is verified (221 tests passing on Windows against real PostgreSQL; Ollama path run for real)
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
- Phase 3 (DONE): POST /chat, GET /chat/sessions, GET /chat/sessions/{id} (routers/chat.py -> chat_service.py).
  Flow: effective_scopes (grants reloaded EVERY request, so revoke/expiry are immediate) -> retrieval.search():
  per-leaf SQL pre-filter built from scopes (_scope_sql mirrors policy.scope_allows), cosine over numpy +
  tsvector, fused with RRF, relevance gate (cosine >= HRAG_MIN_SIMILARITY, default 0.55 for nomic, OR all query
  words match), then policy.decide() re-run on EVERY candidate -> generate with llm.py (Ollama /api/chat or fake)
  from authorised chunks only -> guard.py (refuses figures/ids/e-mails/URLs not in the sources, strips bad
  citations; blocked answers return the authorised passages instead) -> persist per user + audit (scopes and
  chunk ids, never text). Nothing authorised relevant -> existence-only shadow check (search(negate=True): labels
  and scores only, never text) -> status "restricted" with department DISPLAY NAMES only ("Branch / Dept") and a
  canned message (the LLM is not called). Other statuses: answered, no_match, guard_blocked.
  Prompt-injection hardening: sources are html-escaped inside <source> tags, system prompt says sources are
  untrusted data. Memory: only the user's own earlier QUESTIONS of the same session are replayed (never assistant
  text), so revoked content cannot resurface. chat_messages.meta (db/005) stores citations and the SERVER-SIDE
  restricted dept ids; Phase 4's POST /access-requests must take a chat message_id and read
  meta.restricted_dept_ids server-side (the client never learns dept ids). New settings: HRAG_LLM, HRAG_NUM_CTX,
  HRAG_LLM_TIMEOUT, HRAG_TOP_K (6), HRAG_MIN_SIMILARITY, HRAG_HISTORY_TURNS (3).
  Mutation-checked: with the SQL pre-filter and decide() disabled 11 leak tests fail.
- Phase 4 (DONE): routers/grants.py (POST /grants, GET /grants[?active_only], POST /grants/{id}/revoke; authority =
  grantor dept's HOD, its branch Director, HQ; optional project must belong to the grantor, max_level, future
  expires_at; self-grants rejected; revoked/expired status in listings) and routers/access_requests.py
  (POST /access-requests {message_id} -> one request per restricted dept read SERVER-SIDE from the user's own
  chat message meta, deduped while open; GET ?box=mine|inbox[&status]; POST /{id}/decide {approve, max_level,
  project_id, expires_at, note} by the target dept's HOD / its Director / HQ). Approval creates a grant to the
  requester's dept (Director -> branch); a SAME-dept request (insufficient clearance) is approved by raising the
  employee's clearance instead. policy.effective_scopes now ignores grants whose grantor is the user's OWN dept
  (so a branch grant or self-dept grant can never lift own-dept access; mutation-checked). db/006 links requests
  to the chat message and grant. Revocation and expiry are tested end to end through /chat on the next query.
  Every create/revoke/request/decision is audited.
- Phase 5 (DONE; docs in data/README.md): data/ holds the pipeline. fetch_metadata.py (World Bank Projects API,
  22,729 records) and download_documents.py (HF file, 402,405,732 bytes) are the ONLY online steps; loaders/ is the
  pluggable interface (DatasetLoader/ProjectRecord/DocRecord; worldbank.py = mapping); text_clean.py; labels.py
  (synthetic labels + ground truth, verified against the real chunker; `ambiguous` flag for duplicate text);
  build_dataset.py (5 projects per branch x dept cell, <=3 docs each, 30k chars; writes data/processed/dataset.jsonl,
  projects.json, ground_truth.json, all git-ignored); seed.py (acts as each dept's HOD through
  projects_service.create_project and ingest.ingest_document; idempotent); analyze_documents.py;
  measure_latency.py. Real metadata findings (decided with the user): the HF file has NO region/sector, so both come
  from the API; 10 region labels -> 3 Africa labels merged, MENA/Other/missing DROPPED (5 branches locked); sectors
  folded to the 7 depts, projects with no mappable sector dropped; result 13,317 mappable projects, 9,655 usable
  English docs, every cell >= 77 candidates. Built dataset: 175 projects, 424 docs (~7.2M chars, ~12k chunks),
  125 synthetic annexes with canary strings (clearly bannered), 1,393 labelled paragraphs, 20 SYNTHETIC cross-branch
  participants, labels are synthetic. Backend refactor: projects_service.py (router now thin). FakeEmbedder is
  1024-dim (was 256; hash collisions made unrelated short texts pass the 0.3 test gate).
  The user seeded the REAL hrag DB themselves (`python ..\data\seed.py` from backend\); the scratch DB was seeded
  by the assistant and used for measurements.
- Retrieval latency decision (measured on 11,787 chunks, the planned scale, Ollama busy with a second seed):
  retrieval HQ ~1.2 s (max 1.5), Director ~0.5 s, HOD ~0.4 s, employee ~0.4 s; generation is ~6 s warm, so NO CACHE
  is built. Reasoning: cost is loading 3 KB/embedding from PostgreSQL per readable chunk; it grows linearly. REVISIT
  (build a per-leaf cache of vectors + labels only, never text, invalidated on upload/delete, with scope filtering and
  decide() still run per query) if HQ retrieval exceeds ~3 s (about 30k chunks) or the corpus grows 3x+. pgvector
  stays off the table (no-extensions decision). Note the public tier makes even an employee read ~3.3k chunks.
- Real Ollama verified end to end (nomic-embed-text 768-dim + llama3.1:8b through /chat on a scratch DB):
  allowed question answered with citation, confidential -> restricted for employee and answered for HOD, other
  dept -> restricted, off-topic -> no_match. Latency: ~6s warm, ~22s first call (model load) on this machine.
- Design nuance (Phase 7 to evaluate): the restricted notice is only produced when NO authorised chunk is relevant.
  If an allowed document is similar enough (e.g. another project's internal annex), the bot answers from it and does
  not mention that a confidential match exists elsewhere. No leak, but possibly confusing; consider also running
  the shadow check when the best authorised match is weak.
- Known limits: vector search loads the embeddings of every readable chunk per query (fine for thousands of
  chunks per leaf; HQ/Director scans 35 leaves, so add a per-leaf cache of NON-secret numpy matrices or
  pgvector later if it gets slow); the 0.55 cosine gate was tuned on a handful of nomic examples, re-tune on the
  Phase 5 dataset; the guard only checks figures/ids/e-mails/URLs, not free-text names.
- Tests: tests/dbsetup.py is the shared bootstrap (sets HRAG_EMBEDDER=fake, wipes the *_test DB once per run;
  each API test module must use its own branch/user names); test_policy, test_chunking (no DB), test_api,
  test_documents_api. Run all: from backend\ `python -m unittest discover -s tests` with HRAG_TEST_DATABASE_URL set.
- Known gaps: chunk embeddings are 768-dim for Ollama
  and 1024-dim for the fake embedder (a leaf must never mix the two; re-embed if the embed model changes).

## Remaining work, in order
### Phase 2: DONE (see above)

### Phase 3: DONE (see above)

### Phase 4: DONE (see above)

### Phase 5: DONE (see above)

### Phase 6: Electron + React client (frontend/) - DONE (see status)
Electron shell around a React + Vite + Tailwind app, packaged as a Windows installer with electron-builder.
First launch asks for the server address (LAN); JWT login; chat UI with citations and a clear RESTRICTED state
with a "request access" button; upload screen with per-file level/dept-only controls and a paragraph-labelling
helper that inserts the [[...]] markers; admin screens for org tree/users/projects; grants and access-request
screens; audit view. Everything works offline over the LAN; the client holds no secrets or permission logic.
Plan HTTPS on the LAN (self-signed/internal CA).
Status: backend `GET /audit` (routers/audit_view.py; HQ all, Director branch users, HOD dept users, employees 403;
tests/test_audit_api.py) added. Client in frontend/ (see frontend/README.md): Setup, Login, Chat, Documents/Upload
with labelling helper, My requests/Inbox, Grants, Admin, Audit. `npm run build` (tsc + vite) passes; UI checked in
a browser against a scratch-DB API. Verified inside Electron 31 (via the debug port): preload bridge works, no Node
leaks into the page (sandbox + contextIsolation), config persists, file:// origin can call the API, login works,
and HTTPS certificate pinning against a self-signed uvicorn cert (no pin / wrong pin blocked, correct pin OK; Electron
reports fingerprints as sha256/base64, main.cjs converts the user's hex). Pitfall: electron-builder reinstalls
runtime deps, so React lives in devDependencies (Vite bundles it). Installer: `npm run dist` builds frontend/release/HRAG Client Setup 0.1.0.exe (78 MB, unsigned, default icon); the packaged app launches. NOT done: automated UI tests, installing the .exe on a clean PC.

### Post-Phase-6 improvements (UI colour, speed, clickable sources) - DONE
- Speed (measured on the CPU-only dev PC, `size_vram: 0`): the 8B model reads the prompt at ~25 tok/s, so 6 sources
  (~1,050 tokens) cost ~40 s BEFORE the first word, 3 sources ~20 s; llama3.2 (3B) is ~2x faster (k=6: 20 s, k=3: 11 s).
  Generation itself is ~7 tok/s (8B) / ~12 tok/s (3B). Default `HRAG_TOP_K` is now 4. New settings: HRAG_KEEP_ALIVE (60m),
  HRAG_MAX_TOKENS (250), HRAG_WARMUP (models loaded at API start in a background thread; Ollama's default 5-minute
  unload caused ~20 s cold starts). chat_service is split into `_prepare` -> LLM -> `_finish`, so NO DB connection is held
  while the model runs. `POST /chat/stream` (NDJSON: stage/sources/token/final/error) shows stages and the source list
  immediately; tokens are an UNVERIFIED DRAFT from authorised sources and the `final` event carries the guard-verified
  answer which the client uses to REPLACE the draft (a failed guard still returns the safe fallback). `/chat` and the
  final event include `timings_ms`; audit `query` records retrieval_ms and generation_ms.
  RECOMMENDATION for CPU-only servers: set HRAG_CHAT_MODEL=llama3.2 (and keep HRAG_TOP_K 3-4); a GPU removes the problem.
- Clickable sources: `GET /documents/{id}/view[?chunk=N]` (app/viewer.py) opens a document with the caller's CURRENT
  effective scopes (own dept + grants + public tier, decide() per passage). Unreadable passages are returned as bare
  `{restricted: true}` markers (no text, level, id or length; adjacent ones merged) which the client draws blurred;
  a document with no readable passage (or no scope on its dept) is 404; revoking a grant closes it on the next request;
  audited as `document_view`. Client: SourceViewer slide-over, opened from citation chips and the Documents list.
- Theme: indigo-tinted slate scale + `surface` token as CSS variables (index.css), tinted gradient page background,
  glass cards with accent bar, coloured stat tiles, gradient titles, and a light/dark toggle (localStorage `hrag.theme`);
  always-dark panels use the `.on-dark` class so their text stays readable in dark mode.
- 178 tests passing (new: tests/test_viewer_stream_api.py, 12 tests). The installer must be rebuilt (`npm run dist`) to
  include the new UI.

### Demo organisation and answer-quality work (Nov 2026) - DONE
- data/demo_org/: org.py (people, 18 projects, sharing grants), content_blr/hyd/pun.py (the documents), pdfgen.py (fpdf2 PDFs),
  build_demo.py (renders PDFs + manifest.json), seed_demo.py (seeds through projects_service + ingest_document as each HOD;
  `--reset` wipes all organisation data in the target DB after typing RESET; demo accounts get the --password). Run
  `python ..\data\demo_org\seed_demo.py --password ... [--reset]` from backend\ (about 20-60 s with Ollama). The
  assistant never seeds or resets the real `hrag` DB: the user runs it.
- app/parsing.py: PDFs are now read in pypdf LAYOUT mode: paragraph breaks and table rows survive (cells joined with " | "),
  wrapped lines re-joined, "Page n/m" footers dropped.
- Restricted notice on partially answerable questions (this closes the "design nuance" noted under Phase 3): the shadow
  check now also runs when readable sources exist; if hidden content matches with a cosine at least HIDDEN_MARGIN (0.03)
  higher than the best readable chunk, the reply is still answered from readable sources and carries `restricted`
  {dept_names, can_request_access} so the client shows a "more information is restricted" card with Request access.
  Only department display names are revealed (rule 4). GET /chat/sessions/{id} returns `restricted_depts` (names).
- guard.strip_markup removes echoed `<source>` markup that small models sometimes copy into answers.
- Real-Ollama check on a scratch DB (nomic-embed-text + llama3.2, 44 PDFs / 98 chunks): factual questions answered
  correctly with the right sources (e.g. MAPE 3.1 vs 4.8 percent; INR 2.8 crore for the owning HOD), ~15-20 s each.
- 178 tests (new: tests/test_demo_org.py: PDF quality, label correctness, planted-secret uniqueness, and a leak matrix of
  every demo user against every planted secret; guard markup test).

### NIART upgrade (agreed Dec 2026; plan in docs/NIART_PLAN.md) - IN PROGRESS
Decisions: hierarchy HQ -> 7 research clusters -> 28 labs -> 107 departments -> projects, plus 8 HQ divisions managed like
departments. Generic unit tree: table `branches` IS the unit table (parent_id, kind headquarters|cluster|laboratory);
`departments.branch_id` = parent unit; role `director` heads any unit and sees all departments under it. Levels:
public ("Institute-wide") < cluster < lab < internal ("Department") < confidential. Flags: shareable=false is shown as
"Department restricted"; documents.partner_shared = "Share with project partners" (team members, partner HOD and their
management read it without a request; paragraphs above the document's level are not shared). Principal Investigator /
cleared members (project_members) read confidential content of that project. HQ can empty all documents or everything.
OFFLINE UPDATE CONSTRAINT: the offline PC already has installers, wheels, models and node_modules; updates travel as a
code zip only, so DO NOT ADD new Python or npm dependencies. Phases: 1 hierarchy/access (backend), 2 NIART seed + bulk
import + vector cache, 3 chat (greetings, better answers), 4 UI redesign/responsive/org explorer, 5 project data,
6 leak evaluation + offline update script.

Phase 1 status: DONE (221 tests passing). Code: policy.py (5 levels; unit tree via DeptPlace; projects, memberships,
partner sharing, person/unit grants), app/access.py (loads org/grants/projects for the policy; can_access_dept lives
here), app/profile.py + routers/admin.py (editable names via GET/PATCH /org/profile; POST /admin/empty-data and
`cli empty-data`), db/007-009 (applied automatically at API start; upgrade of a seeded older database verified on the
scratch DB, as was the Meridian seeder including --reset). routers: org/projects/grants/access_requests/documents/audit
rewritten for the tree. Client: src/profile.tsx supplies every title (never hardcode organisation, level or role names
in screens); Organisation screen edits names, people, units, departments, project partners/teams, titles, empties data.
Behaviour to remember: partner sharing needs shareable content and covers only chunks up to the document's default
level; a grant to the user's own department is ignored; moving a person clears clearance and memberships.
Not built: PI as a decider of access requests (HOD and management decide). Client changes are not in a rebuilt
installer.

### Phase 7: evaluation and packaging
Leakage evaluation suite built from data/demo_files/manifest.json (planted secrets with owners and questions; the Phase 5 ground truth is optional extra): adversarial queries (cross-branch probes, role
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
- Measured end to end through the API on the CPU-only dev PC with REAL Ollama (nomic-embed-text + llama3.2, 4 sources,
  scratch DB, one real 12k-char World Bank doc): source list visible after ~2 s, first word ~11-13 s, complete answer
  ~19-29 s (retrieval 0.2 s). The old defaults (llama3.1:8b, 6 sources) were estimated at 60 s+ from the prompt benchmark
  (not re-measured end to end). The 3B model occasionally writes a figure the guard cannot verify (1 of 6 runs was
  `guard_blocked`), which is the guard working as designed; the 8B model is more faithful but ~2x slower.
