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

Design (chosen by the user, Dec 2026; their teammate found the earlier look "too AI"): light = institutional (navy
#14284B, off-white, thin gold rule, Cambria/Georgia headings), dark = console (slate, green, Consolas brand mark). Flat:
NO gradients, glow, glass/blur, sparkle icons or large rounded corners. All colours/fonts are CSS variables in
frontend/src/index.css; the light/dark switch (src/theme.ts) is in the sidebar and on the sign-in/setup screens. Logo = initials of the org short name, or an emblem HQ uploads (PUT /org/emblem, PNG/JPEG
<= 200 KB, scaled in the client; read as a data: URL because the page CSP blocks blob:). Responsive layout for small and
very large screens, and the organisation explorer, are still to do (design phase). 223 tests.
Fixed with it: a revoked grant could stay usable for up to ~16 ms (Windows: Python's clock lags the database's), seen as
flaky revoke tests; any revoked_at now means revoked (policy.Grant.is_active and access.load_grants).

Accounts (decided by the user, Dec 2026): ONLY HQ creates accounts and changes sign-in names/passwords; Directors and
HODs send account requests (routers/account_requests.py, db/010) that HQ approves/rejects. They keep name edits,
deactivation and clearance. HQ-set passwords can be temporary (users.must_change_password blocks every endpoint except
/auth/me and /auth/change-password, enforced in deps.get_current_user). users.token_version ends old sign-ins on change or
reset. Passwords are never readable; `cli list-users` / `cli reset-password` for recovery on the server. Client:
PasswordInput (eye), views/Password.tsx, views/Accounts.tsx. 228 tests.

NIART Phase 2: DONE. app/importer.py + `cli import-org <folder> [--check|--replace|--require-change]` (format
data/README_IMPORT.md; org.json + people.csv + documents.csv; validate everything first; idempotent). data/niart/
build_niart.py writes data/niart/org.json (36 units, 115 departments, 587 invented people, NO projects/documents yet;
usernames admin, dg.<cluster>, dir.<lab>, head|pi|sci|ra|tech.<lab>.<dept>; docs/NIART_LOGINS.md). Loading takes ~1
min. retrieval.py now caches VECTORS ONLY per leaf, keyed by chunk id + xmin; the SQL scope pre-filter still selects rows
and labels on every query and decide() still runs (this supersedes the old "no cache" note). Measured 113 stores/6,780
chunks, 768-dim: ~1.0 s -> ~0.3 s per question. The user runs imports on the real DB; the assistant never does.
233 tests.

NIART Phase 3 (chat): DONE. app/smalltalk.py (instant greetings/help/access; whole-message match only), app/suggest.py
(starters via GET /chat/suggestions and follow-ups; built ONLY from readable chunks with the scope filter + decide();
follow-ups never echo the question, which the leak matrix would flag), app/general.py (general knowledge only when no
readable AND no hidden match and the wording is plainly general; no documents, labelled; HRAG_GENERAL_KNOWLEDGE), new
statuses smalltalk/general. guard.py: strips citation-only lines, collapses rambling not-found replies (restricted if
hidden content matched), and now LEAVES OUT sentences with unverified figures (with a note) when more remains than is
removed; any other violation still blocks. HRAG_MAX_TOKENS default 300. Client: components/Formatted.tsx (safe
formatting, clickable [n]). Real llama3.2 on the Meridian demo: greetings instant, restricted/not-found good, 5-20 s
answers; comparison questions still fail sometimes because the 3B model computes differences itself (use llama3.1:8b on
a GPU). 249 tests.

NIART Phase 4 (layout): DONE. App.tsx: drawer (<768) / icon rail (<1280) / sidebar; tables become cards below 768 via
data-label (useTableLabels + index.css); 3xl (1800px) screens get a chat sources panel. views/Explorer.tsx +
views/Home.tsx dashboard (routers/overview.py: GET /org/explore follows /org/tree visibility, document counts only for
managers; GET /dashboard counts follow audit-log scope, never other people's text), components/Charts.tsx (single hue,
tooltip, table view), components/Palette.tsx (Ctrl+K, only fetches what the user may already list), nav.ts intents.
Checked for horizontal overflow at 375/768/1280/1920/2560 with NIART in the scratch DB (index.html now has a viewport
meta). Installer NOT rebuilt. 253 tests.

NIART Phase 5: DONE (scope changed by the user: reuse the 44 Meridian docs, no new project content, no World Bank
data; a safety classifier had stopped an earlier attempt to author per-department project facts: do NOT recreate that).
data/niart/sample.py places them in 3 labs (cai 16, esrl 14, cric 14); build_docs.py (needs fpdf2, dev only) renames and
re-renders into data/niart/docs + documents.csv + manifest.json; org.json now has 18 projects and 4 grants. Guide:
docs/NIART_TESTS.md. Also done: originals stored (db/011 document_files), download only if EVERY passage and the
file's default level are readable, view_only (viewer.download_document); multi-file/folder upload; in-app organisation
import (routers/admin.py: /admin/import-organisation, /admin/import-templates; importer reads units/departments/people/
projects/teams/grants/names/documents CSVs; ImportOrg.tsx; unique temporary passwords returned once). Real models on the
laptop: NIART load 85 s, answers 17-43 s, comparison questions sometimes guard-blocked (3B). 267 tests (~4.5 min; the
NIART leak matrix is the slow part). Installer not rebuilt; offline update script and Phase 6 evaluation still to do.

Offline delivery (Dec 2026): UPDATE_GUIDE.txt is the current guide (laptop -> internet PC -> offline PC).
scripts/make_update_zip.ps1 (zips git-known + new files, never .env, ~3 MB; works without committing),
build_client_exe.ps1 (installer + portable exe, build tools cached under offline_files/electron_cache, -Zip makes
HRAG_for_offline.zip ~150 MB), apply_update.ps1 -Target <existing install> (backs up DB + code, copies, keeps .env/.venv/
offline_files/node_modules, runs init-db), backup_database.ps1, allow_lan.ps1 (admin; LocalSubnet firewall rule). Use
%SystemRoot%\System32\tar.exe in scripts (Git's tar breaks on C: paths). Client version 0.2.0; app name HRAG stays visible
(profile.tsx APP_NAME). Update rehearsed from commit baef578 on the scratch DB; exe built and opened on the laptop;
allow_lan not run; nothing tried on the real office PCs.

Interface round (user's list, 2026-12-03): the application is HRAG and its assistant is VYOMA (user's choice; product
constants in components/Brand.tsx and smalltalk.BOT_NAME; highlight VYOMA in chat only, no long tagline; sign-in and menu
lead with HRAG, the organisation only quietly). app/answering.py: answers open with a sentence naming the subject,
"explain in detail" (HRAG_DETAIL_TOKENS 700, two more sources; a bare request is about the previous question and is put
to the model as "<that question> Explain in detail.": sent as written after it, llama3.2 answered with LESS than before;
"what is <project/file name>" leads with that paper's summary/introduction from a pool of 40; user report on their own
CDTRS_Report.docx: 62 -> ~190 words, brief 88. Tried at the user's suggestion and rejected with llama3.2: a "go through
every source" instruction made it invent ("no farmers have bought it", a swapped risk, "cost is above"); 8-10 sources gave
no longer answers (10 gave 62 words) and a slower first word. Detail for risk questions uses the brief wording without its
limits; detail after a not-found/restricted/withheld reply asks the same question again without pressing. Guard also
drops unstated "is above/below" and "no X has ..." claims and invented CamelCase names ("PyTorch" had slipped through).
Still open with llama3.2: a question typed together with "explain in detail" can be answered wrongly where the plain
question is refused (it read "data beyond 4,000 cycles is needed to support a 10-year warranty" as a warranty)), a project
named in the question keeps the sources on that project. Zoom handled in electron/main.cjs (+ ZoomControl). Dashboard
fills a laptop screen (tailwind "fit"/"tall" screens). Chat has no sources side panel. Explorer = layout A (user's
choice, 2026-12-04, replacing the uneven card map): one-row carousel of top branches (components/BranchStrip.tsx; arrows
and an "All (n)" searchable list only when they do not fit), units as equal rows, the chosen unit's departments as equal
tiles with find + sort. Never hardcode unit-kind words. Administration = tabs (user's choice): views/admin/{Structure,People,Projects,Settings}.tsx, editable coloured
tree. components/Pickers.tsx (searchable unit-then-department window; never wrap it in a <label>), orgshape.ts (branch
colours). GET /org/directory (managers; unit and department names only) so heads can share with / add other departments.
Audit: app/audit_text.py gives sentences; file names looked up only for the reader's managed departments.
Answer opening (user follow-up the same day: an answer must read as the reply to the question, not background):
answering.py recognises results/risks/money/about questions (instruction, passage order, fixed opening words when one
project is meant), spells out table rows with column names, drops other projects' passages when one is named; guard
splits run-on "- " points and removes repeated lines. Verified with llama3.2: openings good; later lines still pad or
over-infer sometimes (3B). llama3.1:8b not tried on these questions.
Strict answering (user: "model shouldn't give wrong info ... stick to provided documents, and if no info say no"):
system prompt rewritten, temperature 0, no length target for detail, HRAG_GENERAL_KNOWLEDGE now defaults to FALSE,
replies without an answer are polite full sentences (user: never a bare "No"; chat_service NO_MATCH/NOT_ABOUT/
_restricted_text/GUARD_PREFIX), guard drops invented names, unstated cause/effect and verdicts, and treats a reply with two
"not mentioned" lines as a no. Before these, llama3.2 invented answers ("written in Python", "comes with a 10-year warranty"). With
answering.CHECK_FIRST (the last words of the user message) it said no to all 4 unanswerable questions and still answered
the 5 real ones; one risks answer swapped "bollworm" for "water stress". llama3.1:8b did WORSE at saying no (kept the
warranty claim) and is 2-3x slower on this CPU, so llama3.2 stays. Checks catch patterns, not meaning.
The refusal the MODEL is told to write ("No, I could not find that ...", chat_service rule 3 and CHECK_FIRST) is only a
signal replaced by the server's polite text; wording it politely made llama3.2 open answers worse and garble a target,
so re-test with the real model before touching it. Same day: guard drops "exceeds/met/missed the target" claims no
source sentence states (llama3.2 invented one), and chunking keeps a heading with the list/table under it (a "Targets"
heading was cut off). Documents loaded earlier keep their old chunks until re-uploaded or re-imported.
Document reading and cutting (user asked for no half or broken information; audit of all 44 NIART PDFs): chunks end at
paragraph/sentence/item/row ends, headings and table column names repeat into continuation chunks (headings never into a
more open label), parsing joins page breaks, repairs wrapped/fused cells, unfolds two columns, keeps Word tables in place
(they used to be appended at the end, OUTSIDE surrounding [[CONFIDENTIAL]] markers), reads CSV as a table; vectors are
made from "project - file name" + chunk (right passage ranked first 16/40 vs 7/40 on project-named questions, real
nomic); app/reindex.py + `cli reindex` re-cuts stored originals (the user runs it on the real DB).
Checked: 302 tests (a test that uploads an Institute-wide document must remove it, or later modules can read it); screens
at 375/1280x680/1536x826, light and dark; zoom keys through the desktop shell's own input path (DevTools-protocol key
presses do not reach before-input-event; use webContents.sendInputEvent). Client NOT rebuilt as an installer.

Co-working and "Requests & grants" (design approved by the user, 2026-12-03): a department joins a project only when
both sides agree (routers/cowork.py: owner INVITES, or another head ASKS to join a project the owner marked "open to
co-working", off by default, showing only name, owning department and the owner's summary); someone managing both sides
adds directly. projects_service.create_project is unchanged (seeders/importer still add partners directly). The owner may
offer the project's other documents up to a level (a project-limited grant, made on acceptance). Ending co-working
revokes every grant on that project to/from the leaving department and closes open project requests. Joint-project
access requests: POST /access-requests/project (routers/coprojects.py), never wider than the project. Bell:
GET /notifications (counts only; db/012, db/013 access_seen). 313 tests. Client: one menu item "Requests & grants" (views/Access.tsx,
CoWorking.tsx) replacing My requests / Requests inbox / Sharing; the "Explain in more detail" button was removed at the
user's request (typing "explain in detail" still works). Client NOT rebuilt as an installer.

Documents screen (user report the same day: a file shared by a partner department could be read but was listed nowhere,
and one flat list would grow endless): views/Library.tsx folds files under their project ("Not part of a project" last),
with search and 50 per page; GET /documents/shared (viewer.shared_documents: scope filter + decide(); grant, partner or
own-project files of other departments; nothing for HQ, who lists any department).

Shared files in the chat (user request, 2026-12-04): app/listing.py answers "list the documents shared with me / by X /
for project Y" without search or model, only from viewer.shared_documents (new status "listing"; a named sharer with
nothing shared is never answered with others' files). Questions about a project add the best passage of up to two other
departments that hold relevant readable passages of it but missed the top-k (chat_service._other_departments,
OTHER_DEPTS). Real llama3.2: answers combined own and partner facts. It once added a repeated line and "no information
on the battery life" after a correct answer: guard now drops short repeated points and denial lines whose every named
thing an earlier sentence of the reply states (guard._contradicts; re-checked with the real model). Sign-in screen wording chosen by the user:
"Shared knowledge, protected boundaries." with four points (AuthShell.tsx); do not add a description paragraph.
328 tests. Client NOT rebuilt as an installer.

Release round (user's request, 2026-12-04): manual checklist docs/MANUAL_TEST.md (M01-M31); end-to-end scenario run
with the real models on a COPY of the real database (database hrag_uat_test; the real one is only read by pg_dump);
test matrix docs/HRAG_Test_Matrix.xlsx; README.md rewritten as the one complete guide (Word copy: scripts/md_to_docx.py
README.md docs/HRAG_README.docx); UPDATE_GUIDE.txt; client version 0.3.0. The user wants the office to BUILD the .exe
with a script, not receive one: scripts/make_build_kit.ps1 (laptop) packs Node and the packaging tools,
scripts/build_client_exe.ps1 [-Kit zip] [-CheckOnly] builds offline. Found by the run and fixed: guard's "two lines say
the sources are silent" rule threw away a correct answer (lines denying a figure just given, or only saying nothing
further, no longer count); a bare follow-up ("What risks are noted?") stays on the project just discussed
(answering.leans_on_previous / about_project); no fixed opening words for "what is X about" asked in detail (llama3.2
stopped after one sentence); GET /audit no longer sends scope / chunk_ids (1.4 MB for HQ). Known: on Windows, uvicorn
can cut off large replies to clients that send Connection: close (scripts only; use keep-alive). Still weak with
llama3.2: risk questions list the problem a project addresses as a risk. 333 tests (about 11 min).

After 0.3.0 (user's request, 2026-12-07): app/orgfacts.py answers organisation questions (counts, lists, owner, team,
heads) and how-to-use questions without search or model, from the same functions as the screens (never wider; narrow
whole-message matching, so keep new wordings narrow too; status "smalltalk"). Chat: rename/delete conversations, delete
or edit a question (owner only; db/014 chat_sessions.title). Menu names in the how-to texts must follow the screens.
HRAG_update.bat applies everything since 0.3.0 to an installed copy and builds the new .exe (it replaced
HRAG_update_chat.bat; regenerate it when more files change).

Next day (user's request): on Requests & grants departments are named "Cluster / Laboratory / Department"
(access.unit_path_sql / full_names, OrgPicker `full`); load_org's shorter "Unit / Department" stays elsewhere on purpose
(listing.py splits it). HRAG_demo.bat (self-contained Python, stdlib only) signs in as NIART users and creates finished
and waiting requests, grants and co-working for a demo; rehearsed with real llama3.2 on a scratch database. If NIART
accounts, projects or restricted questions change, rehearse it again. The presenter uses only TWO sign-ins (user's
request): head.cai.ml and admin, so everything left waiting must be decidable by one of them; the two can sit in two
app windows at once (no single-instance lock; the token is kept in memory only).

### Release round 3 (user's list, 2026-12-09) - DONE (not yet pushed)
Excel/PowerPoint: app/office.py reads xlsx/xlsm/pptx/pptm with the standard library only (sheets as " | " tables, dates and
percentages from the styles, cell notes, charts with their cached values, text boxes, SmartArt as "Parent > Child", connectors
as "A -> B", speaker notes; hidden sheets/rows/columns/slides skipped); app/vision.py describes pictures with llava through
Ollama (HRAG_VISION_MODEL, off when empty; descriptions are marked automatic). parsing.read_document returns text + pictures
read; extract_text wraps it. Paragraph labelling for EVERY type: POST /documents/extract returns the text the server will
index, POST /documents takes `labelled_text` (accepted only if, with [[markers]] removed, it equals the server's own reading:
labels can be added, words cannot), db/015 document_files.source_text keeps it so `reindex` keeps labels and picture
descriptions. Chat: an answer still streaming belongs to its own conversation (view token in Chat.tsx). Profile: users edit
their own name/designation (PATCH /auth/me); /auth/me and the sidebar show the designation (else the role title) and the
place "Cluster / Lab / Dept"; Audit names people and accounts with designation and place (audit_text _TABLES, audit_view).
Navigation: Intent.dept/project open Documents on that department with the project unfolded (Explorer links), chat note links
to Requests & grants. DRDO: data/drdo/build_drdo.py -> org.json (7 clusters, 51 labs, HQ divisions/accounts from NIART, no
invented departments/projects/people; kept out of git via .git/info/exclude, docs/DRDO_STRUCTURE.md). Icon: scripts/
make_icon.py (Pillow, dev only) and HRAG_make_exe.bat New-SmoothIcon (trims the pale frame of a screenshot, squares it,
draws every size smoothly; put HRAG_icon.png next to the bat). Office update: HRAG_update_v2.bat (untracked: embeds DRDO).

### Release round 4 (user's requests, 2026-12-09) - DONE (not yet pushed)
Explorer names what is below a head in the organisation's own word ("laboratories below"). DRDO test set for NMRL and DMRL
(data/drdo/build_drdo.py TEST_*: 4 departments, 10 accounts, 4 projects; build_test_docs.py makes 8 invented documents:
2 xlsx with charts, a PDF with graphs, a pptx with chart/table/flow per lab; HRAG_drdo_test_files.zip carries them because
the update bat cannot hold binaries). office.py reads charts that keep only cell references from the sheets (second pass
over all sheets; axes named by role). Real llama3.1:8b (the office model) answered all of them correctly on the scratch DB;
llama3.2 missed "Figure 1" without a chosen file. guard: html.unescape of the answer ("-&gt;"), echoed "SOURCES:" line
dropped; answering.names_project ignores a bracketed "(test)" suffix.
"Ask about projects and files" (user's idea; several at once, any mix, asked for later the same day): POST /chat and /chat/stream take `focus` = a list of {kind: document|project, id} (a single object is still accepted);
chat_service.resolve_focus (404 unless a department of it is reachable), retrieval.search(focus=...) ANDs
`document_id|project_id = %s` onto the scope SQL (positive and shadow search), relevance floor -1 inside the focus, 6 sources,
org/listing shortcuts skipped; audit `query` detail carries the focus ids. Client: components/FocusPicker.tsx, chip above the
question box, Intent.focus, "Ask" links in Library. tests/test_focus_api.py. Replace-import also clears the audit log.

Tidier document viewer (user's request, 2026-12-09; they declined PDF/Word/Excel previews because a full copy cannot hide restricted passages):
components/DocumentText.tsx redraws the passage text the server sends as headings, paragraphs, lists, real tables, slides with notes and flow chains, sheet tabs and charts as bars; graph tick labels are muted; text a passage repeats from the one before it (heading, caption, table header) is shown once. Reads only what the server sent, builds React elements, withheld passages stay blurred markers. No backend change. Tables carry class doc-table so the narrow-screen table-to-card rule skips them. Client not rebuilt as an installer.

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

### Smarter chat and DRDO details (user's request, 2026-12-10) - DONE (not committed)
Figures are never left to the model: app/tables.py computes totals, differences, averages, max/min, change over stages,
shares, profit (says so when there is no revenue) from table/chart lines of the readable files and returns chart specs
(client components/ResultChart.tsx, SVG, colours validated for both themes). "Summarise / explain / compare" reads the
whole readable files (app/summaries.py, map-reduce with db/016 summary_cache; guard.check_summary). When the model refuses
but every key word of the question is in the sources, app/quotes.py quotes the lines. Streaming hides a refusal draft and
stops repetition; HRAG_THINK (false) keeps "thinking" models quick. Real llama3.2: figures and charts instant and correct
on the DRDO test files; summaries 25-180 s, wording fair; free-text comparison still weak. Better models NOT tried
(download needs the user's yes). NIART HQ sign-in renamed dg.niart -> admin everywhere (on the real DB `admin` already
exists: deactivate dg.niart there). DRDO: 49 labs with real short forms (Aero, ACE, ECS, MCC, MSS, NS&M, SSS), town and a
short note each (db/017, data/drdo/build_drdo.py, sources in docs/DRDO_STRUCTURE.md); re-import data\drdo to update an
existing load. Not packaged for the office PC yet. 403 tests (rehearsed demo and the update file checked on a scratch database and a copy of 8bee230).

Model comparison (2026-12-10, user approved the downloads; five questions on the DRDO test files, database copy, this
CPU laptop): llama3.2 10-73 s per answer, padded and once invented a purpose; qwen3.5:4b 22-138 s, clearer, but gave one
specimen's losses as another's; qwen3.5:9b 29-208 s, no wrong figure found. The office server has a 16 GB graphics card:
try qwen3.5:9b and gpt-oss:20b there (neither gpt-oss nor any GPU run is tested). Switching is HRAG_model.bat
(scripts/model.py: list/use/pack/add; the office PC is offline, so models travel by pack/add and its Ollama must be as new
as the laptop's, 0.40.21). gpt-oss takes a thinking level and extra tokens (llm.py). A reply cut at the length limit now
ends on a whole sentence and says so.

### Demo, AI setup and one update file (user's request, 2026-12-10, later)
Explorer shows no town and says "laboratories", not "laboratories below". Emptying data (app or CLI) starts the activity
log afresh, leaving the one entry that says who did it. orgfacts answers about any laboratory or cluster (what it does,
its cluster, town, who works on a subject) from the units' descriptions for EVERY signed-in user (names and published
notes only, only when descriptions exist: it widens what staff are told in chat, not on screens). DRDO calls them
Technology Clusters; some founding years added (sources in docs/DRDO_STRUCTURE.md). HRAG_ai_setup.bat downloads Ollama
0.40.21 and the models on an internet PC and installs them on the offline PC. HRAG_demo.bat is now the DRDO demo (NIART
is no longer used): it sets a password on the 10 test accounts, uploads, asks, leaves requests/grants/co-working/accounts
finished and half done, writes HRAG_demo_report.txt; rehearse it on a scratch database after changing the test set. The
assistant's own attempt to update the REAL database was blocked by the permission mode: the user runs it.
HRAG_update_v3.bat holds every change since 0.3.0 (its generator is a scratch script; v1 and v2 are superseded).

Chosen project with no files (user's report, 2026-12-11, options B and C): the chat says the project is empty
(chat_service._empty_choice; never for one that holds only unreadable files) and the "Ask about" picker marks it from
GET /documents/project-counts (readable files only). Real hrag DB at that date: Heat treatment and Polymer seal ageing
projects had no files (demo not run there).

Editable details (user's request, 2026-12-11): Administration > Structure > Add details / Details writes a description for any
unit or department (units also short form and town); HOD only their own department. db/018; a unit edited in the app
keeps its text on re-import. HRAG_demo.bat now asks again after a wrong password and saves any error to
HRAG_demo_error.txt; the user's own error text was never seen (full run on a copy of their database was checked).
The Excel-modules plan (docs/ANALYSIS_PLAN.md) is on hold at the user's request.

### Summaries and large sheets (user's questions, 2026-12-11)
No fixed summary parts (the user did not want "Money" in every summary): headings follow the document, the model writes
paragraphs of its own (asked for "- " lines, llama3.2 copied the file). guard.check_summary drops its own conclusions
("this suggests ...") and increased/decreased claims no passage or figure shows (llama3.2 wrote that hardness
"decreased" when it rose); a removed sentence can take correct figures with it. app/datasets.py: a table of 20+ rows is
read whole and its insights, averages, rankings, odd readings and charts are computed (no model); beside other files in a
project summary the sheet is kept from the model and its findings are appended (llama3.2 skipped or misread it).
Test sheet (invented, 144 x 10): data/drdo/build_experiment.py -> NM-T2_exposure_readings.xlsx; demo step 3b.
Same day: "which degraded/changed the most" is computed from first-to-last-stage movement (llama3.2 said Viton when it was
Nitrile); "what does this show" gives the overview; a question naming another file (note, report) is left to that file;
ResultChart has a Chart type list (column, horizontal bar, line, area, pie, doughnut; pie only for parts of one whole).

### Analyse screen (user's request, 2026-12-11)
The Excel modules of docs/ANALYSIS_PLAN.md for files picked from the PC (never stored): backend/app/analytics/,
routers/analytics.py, views/Analyse.tsx + views/analyse/ (insights, check and clean, compare, search, printable report).
A stored CSV/XLSX can be analysed too (viewer's Analyse button), only under the download rule, re-checked on every
request and audited (document_analyse). No pattern rule, no filters.
HRAG_update_v4.bat + GUIDE_2026-12-11.txt replace v3.
