# Hierarchical RAG (HRAG) — Architecture

## 1. Problem statement
A fully **offline** chatbot for an organization with HQ → branches (clusters) → departments
(leaf nodes) → projects. Each department has its own **isolated RAG**. Every answer is
built only from content the asking user is entitled to read. Projects can span departments
and branches; sharing across them is explicit, owner-defined and revocable. When relevant
content exists but the user may not see it, the bot says it is **restricted** (and offers an
access request) without revealing the content.

## 2. Locked decisions
| Topic | Decision |
|---|---|
| Scale | 5 branches × 7 departments = 35 leaf RAGs, ~5 projects per leaf; branches/depts can be added at runtime |
| Roles | Employee, HOD, Director (branch), HQ (single role, sees all) |
| Granularity | Per document and per paragraph/chunk, set by the owning dept at upload |
| Dept secrecy | A dept can mark content **dept-only**; HOD, branch Director and HQ still see it (no secrets from the management chain) |
| Sharing | Owner dept creates **grants** to another dept or whole branch, optionally limited by project and max level; revocable, optional expiry |
| Denial | Explicit "restricted" message + access-request flow |
| Dataset | World Bank project documents (default); loader is pluggable (NASA NTRS possible later) |
| Runtime | 100% offline after one-time setup |

## 3. Deployment topology
```
 SERVER PC                                      CLIENT PCs (N)
 ├─ PostgreSQL 13+ (native install, no extensions)           Electron desktop app
 ├─ Ollama (LLM + optional embeddings)  <─LAN─> (React + Vite + Tailwind inside)
 └─ FastAPI backend (auth, policy, RAG)         server address set on first launch
```
Clients hold no data, secrets or permission logic. All enforcement is server-side.
The server PC can be swapped (e.g. a laptop now, a GPU workstation later); model size is
configuration, not code.

## 4. Access model (implemented in `backend/app/policy.py`)
Levels: `public < internal < confidential`. Content flag `shareable` (false = dept-only).

| Viewer | Reads |
|---|---|
| Employee | own dept up to *internal* (an admin can raise a specific employee to *confidential*, own dept only, via `users.clearance`) |
| HOD | own dept, everything |
| Director | every dept of own branch, everything |
| HQ | everything |
| Anyone (org-wide, configurable) | other depts' *public* + shareable content |
| Grantee dept/branch | grantor's **shareable** content up to grant `max_level`, within grant's project (if set), until expiry/revocation |

`effective_scopes(user)` returns per-leaf scopes used as a retrieval **pre-filter**;
`decide()` is re-run on every retrieved chunk as a second, independent check.

## 5. Data model
Relational tables (users, branches, departments, projects, documents, grants,
access_requests, chat, audit_log) live in schema `public`. Each department gets its own
Postgres schema `leaf_<id>` holding `chunks` (text, embedding, tsvector, level, shareable,
project). Creating a department auto-provisions its schema (trigger → `provision_leaf`).
See `db/001_core_schema.sql`.

## 6. Pipelines
**Ingestion** (`app/ingest.py`, shared by the API and the Phase 5 seeder; dept user uploads): parse → chunk → user/auto labels (file-level default +
paragraph-level overrides, e.g. selecting text or a `[[CONFIDENTIAL]]…[[/CONFIDENTIAL]]`
marker) → embed → insert into that leaf's schema → audit.

**Query**
1. Authenticate; compute `effective_scopes`.
2. Hybrid retrieval (vector + full-text, rank fusion) per readable leaf, filtered by scope.
3. Re-check each chunk with `decide()`; drop failures.
4. Generate answer from authorized chunks only, with citations.
5. Output guard (no entities/figures outside the authorized context).
6. If nothing authorized matched, run an **existence-only shadow check** (privileged,
   returns a boolean + owning dept, never text). If true → "restricted" reply + access request.
7. Write audit record (user, scopes, chunk ids, decision).

Implementation notes: retrieval is `app/retrieval.py` (per-leaf SQL pre-filter, cosine + tsvector, RRF),
orchestration `app/chat_service.py`, model client `app/llm.py`, output guard `app/guard.py`. Chunks count as
relevant when cosine >= `HRAG_MIN_SIMILARITY` or every query word matches. The shadow check runs the same search
over the COMPLEMENT of the user's scopes and loads only labels and scores; the API reveals nothing but the
department display names ("Branch / Dept"). The server keeps the restricted dept ids in `chat_messages.meta` for
the access-request flow. Conversation memory is limited to the user's own earlier questions in the same session.

Grants and access requests: `POST /grants` (grantor HOD / Director / HQ), `POST /grants/{id}/revoke`. A restricted
reply carries a message id; `POST /access-requests` turns it into one request per restricted department (ids read
server-side). The target HOD/Director/HQ approves (creating a grant to the requester's department or, for a
Director, branch; a same-department request raises the employee's clearance instead) or denies. Grants from a
user's own department are ignored by the policy engine so they can never raise own-department access.

**Revocation:** revoking a grant sets `revoked_at`; scopes are recomputed per request, so
effect is immediate. Caches are keyed per user scope and never shared across users.

Ingestion rules: HQ uploads anywhere, Director in own branch, HOD/employee in own dept; employees may not
store confidential content (default level or any paragraph marker); the project must be owned by or include the
dept. Label markers nest fail-safe (highest open level wins). Embedding happens before the DB transaction; the
documents row and its chunks are written in one transaction, so an embedder failure (502) stores nothing.
`documents.max_level` is the highest label inside the file; employees never see documents above internal.

## 7. Leakage controls
Pre-filtered retrieval; second-line chunk check; per-user cache/memory only; prompt-injection
hardening (documents are data, never instructions); shadow check returns only a boolean;
chat history stored per user; full audit trail; LLM never receives unauthorized text.

## 8. Tech stack
PostgreSQL (native; embeddings stored as bytea, ranked with numpy; pgvector optional later) · Ollama (local LLM; 3B model for CPU-only, 7–8B with a GPU) ·
nomic-embed-text embeddings via Ollama (768-dim) · FastAPI · React+Vite+Tailwind in Electron ·
native Windows services on the server (Docker not used for now). Model choice to be validated on the actual hardware.

## 9. Dataset plan (World Bank)
Branches ← 5 World Bank regions (Africa's three labels merged; Middle East & North Africa, Other and unlabelled dropped); departments ← 7 sectors; projects ← P-IDs (~5 per leaf);
files ← project documents. Sensitivity labels are **synthetic**: a script marks budget/risk/
procurement/personal passages as confidential, marks some files dept-only, and writes
ground-truth labels used by the leakage tests. Download is a one-time online step.

## 10. Roadmap
0. Foundations: docs, schema, policy engine + tests ✅
1. Backend core: auth, org admin APIs, DB layer, migrations, demo seed (27 tests) ✅
2. Ingestion + embeddings + per-leaf indexing ✅ (projects/documents API, 62 tests)
3. Query pipeline: retrieval, generation (Ollama), guard, restricted flow ✅ (/chat, 96 tests, live-verified)
4. Grants & access requests (API + audit) ✅ (112 tests)
5. Dataset loader + label injection + seeding of 5×7 org ✅ (145 tests; see data/README.md)
6. Electron/React client (frontend/): chat, upload with visibility controls, admin, grants/requests, audit view; `GET /audit` added (see frontend/README.md)
7. Leakage evaluation suite, packaging/installer, offline bundle

## 11. Open items
Server hardware (laptop vs GPU PC); exact embedding/LLM models;
whether public tier should be org-wide (default yes, configurable).
