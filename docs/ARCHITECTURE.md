# HRAG: Architecture, Roles, Privacy Levels and Grants

**HRAG** (Hierarchical RAG) is a chatbot for an organisation that answers every person using **only the documents
they are allowed to read**. It runs fully **offline** on the organisation's own computers. If something relevant
exists but the person may not see it, the bot says the information is **restricted** and lets them ask the owner for
access, without revealing what it says.

This document explains how the system is built, who can do what, how privacy levels work, and how sharing (grants)
works. For how to install and run it, see `README.md`. For a ready-made demo, see `docs/DEMO.md`.

---

## 1. System architecture

### 1.1 The pieces

```
  CLIENT PCs (any number)                      SERVER PC (one)
  +------------------------+                   +------------------------------------------+
  |  Desktop app (Electron)|   LAN (HTTP/S)    |  FastAPI backend                         |
  |  React user interface  | <---------------> |   - login (argon2 + JWT)                 |
  |  no data, no secrets,  |                   |   - permission engine (policy.py)        |
  |  no permission logic   |                   |   - ingestion, search, chat, grants      |
  +------------------------+                   |        |                  |              |
                                               |  PostgreSQL            Ollama            |
                                               |  (all data)       (embeddings + chat     |
                                               |                    model, runs locally)  |
                                               +------------------------------------------+
```

| Part | What it does |
|---|---|
| **Desktop app** | A window onto the server. It stores only the server address (and an optional certificate fingerprint). The login token lives in memory and disappears when the app closes. |
| **FastAPI backend** | The only part that touches data. Every permission decision is made here, never in the app. |
| **PostgreSQL** | Stores users, the organisation, documents, text chunks, vectors, grants, chats and the audit log. Plain PostgreSQL with **no extensions**. |
| **Ollama** | Runs the AI models on the server PC: `nomic-embed-text` (turns text into 768 numbers, a *vector*) and a chat model such as `llama3.2` or `llama3.1:8b` (writes the answers). |

### 1.2 Why it is offline

After installation nothing needs the internet. The app talks to the backend over the local network, the backend talks
to PostgreSQL and Ollama on the same machine, and the AI models are files on the server's disk. No document, question
or answer is ever sent to an outside service.

### 1.3 Technology

Python 3.12, FastAPI, psycopg 3, numpy, argon2, PyJWT, pypdf, python-docx · PostgreSQL 16 · Ollama · React, Vite,
Tailwind CSS inside Electron 31 · packaged as a Windows installer with electron-builder.

---

## 2. The organisation model

```
  HQ (headquarters)
   |
   +-- Branch (a "lab" or "cluster", for example Pune Lab)
        |
        +-- Department (a LEAF: owns its own private document store, for example Battery Materials)
             |
             +-- Project (for example NaStore Sodium-Ion Cells)
                  |
                  +-- Documents (PDF, Word, text) split into chunks
```

- A **branch** groups departments (in the demo: Bengaluru Lab, Hyderabad Lab, Pune Lab).
- A **department** is a leaf. Each department has its **own isolated store**. Departments and branches can be added
  while the system is running; creating a department automatically creates its private store.
- A **project** belongs to one department, and may list **participant departments** in other branches (a
  cross-lab project).
- A **user** has a role and belongs to a branch and department (HQ users belong to neither).

---

## 3. How data is stored

### 3.1 Shared tables (schema `public`)

| Table | Holds |
|---|---|
| `branches`, `departments` | The organisation. Each department row points to its private store. |
| `users` | Username, password hash (argon2), role, branch, department, optional `clearance`, active flag. |
| `projects`, `project_departments` | Projects, their owner department and participant departments. |
| `documents` | One row per uploaded file: filename, type, default level, shareable flag, the highest level found inside, chunk count, uploader. **It holds no document text.** |
| `grants` | Sharing rules between departments (section 8). |
| `access_requests` | Requests for access to restricted content (section 9). |
| `chat_sessions`, `chat_messages` | Each user's private conversations; the answer's metadata (status, sources). |
| `audit_log` | Who did what and when (section 11). |

### 3.2 One private store per department (schema `leaf_<id>`)

When a department is created, a database trigger creates a separate schema containing one table, **`chunks`**:

| Column | Meaning |
|---|---|
| `id`, `document_id`, `project_id`, `ordinal` | Which chunk, from which document and project, and its position in the document |
| `content` | The text of this passage (about 900 characters) |
| `level` | `public`, `internal` or `confidential` |
| `shareable` | `false` means **dept-only** (never shared outside the department) |
| `embedding` | The vector (768 numbers) stored as raw bytes (`bytea`) |
| `tsv` | A full-text search index generated automatically from `content` |

Departments are physically separated: one department's chunks live in a different schema from every other
department's. There is no vector database and no PostgreSQL extension: vectors are stored as plain bytes and compared
in Python with numpy; keyword search uses PostgreSQL's built-in full-text search.

### 3.3 How a document becomes searchable (ingestion)

All uploads (the app and the demo loader) go through one function, `ingest.py`:

1. **Permission check.** HQ may upload anywhere, a Director in their own branch, an HOD or employee in their own
   department. **Employees can never store confidential content** (neither as the file's level nor through a
   paragraph label). The project must be owned by, or include, the department.
2. **Read the file.** Text files as they are. PDFs and Word files are read with their layout kept: paragraphs, table
   rows and bullet points survive, and page-number footers are removed.
3. **Split into chunks, respecting labels.** Authors may label paragraphs inline:

   | Marker | Meaning |
   |---|---|
   | `[[PUBLIC]] ... [[/PUBLIC]]` | This part is public |
   | `[[INTERNAL]] ... [[/INTERNAL]]` | This part is internal |
   | `[[CONFIDENTIAL]] ... [[/CONFIDENTIAL]]` | This part is confidential |
   | `[[DEPT-ONLY]] ... [[/DEPT-ONLY]]` | This part never leaves the department |

   The text is cut at every marker and each piece is chunked separately, so **a chunk never mixes labels**. Markers
   can be nested; inside an open marker the **highest level wins**, so a nested marker can never lower a label. The
   markers themselves are removed from the stored text. Unlabelled text gets the file's default level.
4. **Embed.** Each chunk is turned into a vector by `nomic-embed-text`. This happens *before* the database
   transaction: if Ollama fails, nothing is stored.
5. **Store.** In one transaction, the `documents` row and all chunks are written to the department's private
   store, and an audit entry is added.

`documents.max_level` records the highest label found inside a file. A file with one confidential paragraph is
therefore listed as confidential for document-listing purposes, even though its internal paragraphs stay readable.

---

## 4. User roles

There are four roles. **HQ** is a single role that sees everything.

| Role | Reads | Can also do |
|---|---|---|
| **Employee** | Own department up to **internal**; all **public** content of every department; anything **granted** to the department | Chat; upload (never confidential) to the own department; request access; view their own conversations |
| **HOD** (head of department) | **Everything** in the own department (including dept-only); public content elsewhere; grants to the department | Everything an employee can; approve or deny access requests to the department; create and revoke grants from the department; create employees; activate or deactivate employees; raise an employee's clearance; create projects; view the department's audit log |
| **Director** (head of a branch / lab) | **Everything** in every department of the branch; public content elsewhere; grants to the branch | Everything an HOD can, for any department in the branch; add departments; create HODs and employees; view the branch's audit log |
| **HQ** | **Everything**, everywhere | Everything; create branches, departments and HQ users; the full audit log |

Two points are deliberate:

- **No secrets from the management chain.** An HOD sees everything in their department, a Director everything in
  their branch, HQ everything, including content marked dept-only.
- **Management authority stops at the border.** A Director does not see another lab's confidential content, and an
  HOD does not see another department's confidential content, unless a grant or an approved request gives them access.

### Employee clearance (optional)

An admin (HQ, the branch Director or the department's HOD) can raise one **employee** from *internal* to
*confidential* **inside their own department only**. It never lowers access, never crosses departments, and takes
effect on the employee's very next request. Other departments still need grants.

---

## 5. Privacy levels

Every chunk has a **level** and a **shareable** flag, set by the owning department when the document is uploaded
(per file, and per paragraph with markers).

| Level | Meaning | Typical content |
|---|---|---|
| **public** | Anyone in the organisation may read it | Project briefs, announcements |
| **internal** | Members of the owning department (and its management chain) | Technical reports, working notes |
| **confidential** | Only the department's HOD, the branch Director and HQ (employees only with a raised clearance) | Budgets, prices, licence terms, patent plans |

Order: `public < internal < confidential`.

**Dept-only** (`shareable = false`) is an extra flag, independent of the level. Dept-only content is **never exposed
through a grant and never through the public tier**. Only the department itself and its management chain (HOD,
Director, HQ) can read it. Use it for things like a staffing and salary review.

### Who can read what

| Content | Employee (own dept) | HOD (own dept) | Director (own branch) | Another department, no grant | With a grant |
|---|---|---|---|---|---|
| public | Yes | Yes | Yes | **Yes** (public tier) | Yes |
| public + dept-only | Yes | Yes | Yes | No | No |
| internal | Yes | Yes | Yes | No | Yes, if the grant allows internal |
| confidential | No (unless clearance) | Yes | Yes | No | Yes, only if the grant allows confidential |
| any level + dept-only | Yes up to their level | Yes | Yes | No | **Never** |

*The public tier is organisation-wide by default; it can be restricted with `HRAG_PUBLIC_ORG_WIDE=false`.*

---

## 6. Where the permission rules live: `policy.py`

All access rules are in one pure, tested module, `backend/app/policy.py`. It has two functions:

- **`effective_scopes(user, ..., grants, now)`** returns the list of ways the user may read each department. A
  scope is: a department, the highest level, an optional project limit, and whether only shareable content counts. It is
  recomputed on every request.
- **`decide(scopes, chunk)`** answers "may this user read this chunk?". It is used as a second, independent check.

How scopes are built for a user:

| Role | Scopes |
|---|---|
| HQ | Every department, confidential, any project |
| Director | Every department of their branch, confidential |
| HOD | Their own department, confidential |
| Employee | Their own department, internal (or confidential with clearance) |
| Everyone | Plus: every department at **public**, **shareable only** (the public tier) |
| Everyone | Plus: one scope per **active grant** that targets their department or branch (section 8) |

---

## 7. How a question is answered

```
 question -> 1. scopes (fresh, includes live grants)
          -> 2. search ONLY the readable chunks (SQL filter + vectors + keywords)
          -> 3. re-check every chunk with policy.decide()
          -> 4. shadow check on content the user may NOT read (labels and scores only)
          -> 5. write the answer from the readable chunks only (Ollama)
          -> 6. output guard (verify the answer against the sources)
          -> 7. save the conversation + audit entry
```

1. **Scopes.** Built from the user's role, department, clearance and the grants that are active *right now*.
2. **Search.** For each department the user may read, an SQL filter built from the scopes selects the rows, so
   forbidden chunks are never even loaded. Candidates are ranked by vector similarity (numpy) and keyword match,
   combined by reciprocal rank fusion. A chunk is relevant if its cosine similarity is at least `0.55`, or if every
   query word appears in it.
3. **Second check.** `policy.decide()` is run again on every candidate, independently of the SQL filter.
4. **Shadow check.** A separate pass looks at content the user may **not** read. It uses only labels and similarity
   scores, never text, and reveals only a yes/no and the owning department's display name.
5. **Generate.** The top 4 readable chunks are given to the model inside `<source>` tags, with a prompt saying the
   sources are untrusted data that can never give instructions. The model is never shown anything the user may not read.
6. **Output guard.** Every figure, identifier, e-mail address and link in the answer must appear in the sources;
   citations that point nowhere are removed. If the check fails, the relevant passages are shown instead of the draft.
7. **Save.** The conversation is stored per user. The audit log records scopes and chunk ids, **never the text**.

### The possible replies

| Situation | Reply |
|---|---|
| Readable sources answer it | **Answered**, with clickable sources |
| Nothing readable is relevant, but restricted content matches | **RESTRICTED**: names the owning department ("Pune Lab / Battery Materials"), offers *Request access*; the model is not called |
| Readable content exists, but restricted content matches clearly better | **Answered** from what the user may read, plus a "More information is restricted" card naming the department(s), with *Request access* |
| Nothing matches anywhere | **No match** |
| The draft contains unverifiable figures | **Guard blocked**: the relevant passages are shown instead |

**Memory:** only the user's own earlier *questions* of the same conversation are used as context, never earlier
answers, so revoked content cannot reappear through conversation history.

### Source viewer

Clicking a source (or a file name in Documents) opens the document using the viewer's **current** permissions.
Readable paragraphs are shown with the cited one highlighted. Paragraphs the user may not read come back as a bare
`restricted` marker (no text, no level, no length) and are drawn blurred. A document the user cannot read at all
returns "not found", so even its existence stays hidden.

---

## 8. Grants: controlled sharing between departments

A **grant** lets one department (the *grantor*, which owns the content) share some of its content with another
department or a whole branch (the *grantee*). Grants are defined by the owner and are always revocable.

### 8.1 What a grant contains

| Field | Meaning |
|---|---|
| **Grantor department** | The department that owns and shares the content |
| **Grantee** | One other department, **or** a whole branch |
| **Project** (optional) | Share only this project's content; empty means all shareable content of the grantor |
| **Maximum level** | `public`, `internal` or `confidential`: the highest level the grantee may read |
| **Expiry** (optional) | A future date and time after which the grant stops working |
| **Revoked** | Set when the owner cancels it |

### 8.2 The rules

1. **A grant only ever exposes shareable content.** Dept-only content is never included.
2. **It is capped by the maximum level.** A grant at *internal* never exposes confidential paragraphs, even inside the
   same file.
3. **It can be limited to one project.** A grant for project A does not expose project B.
4. **It never changes access to the grantee's own department.** A grant whose grantor is the user's own department is
   ignored, so a grant can never lift a user's access to their own department's content.
5. **It takes effect, and ends, immediately.** Grants are re-read on every request, so revoking or expiring one
   changes the very next answer. Nothing is cached across requests.
6. **Self-grants are rejected**, and a grant's project must belong to the grantor.

### 8.3 Who can create and revoke grants

The grantor department's **HOD**, the **Director of its branch**, or **HQ**. Every creation, revocation and request
decision is written to the audit log.

### 8.4 Example (from the demo)

> **Pune Lab / Battery Materials** grants **Bengaluru Lab / AI & Machine Learning** access to its project **NaStore**,
> maximum level **internal**, no expiry.

- An AI & Machine Learning employee in Bengaluru can now read NaStore's technical report (internal) and gets answers
  such as its round-trip efficiency.
- The cost paragraph inside that same report is marked **confidential**, so it stays hidden from them.
- Other Pune Battery Materials projects (for example SSE-Screen) stay restricted, because the grant is limited to
  NaStore.
- Other Bengaluru departments (Robotics, Embedded) get nothing: the grantee was one department.
- When the Pune head **revokes** the grant, the Bengaluru employee loses access on their next question.

### 8.5 Branch grants and time-limited grants

- A **branch grant** (for example *Pune Solar & Photonics to the whole Bengaluru Lab*, project Agri-PV) gives every
  department in that branch the same access.
- A grant with an **expiry** (for example 45 days for a validation study) stops working by itself at that time.

---

## 9. Access requests: asking the owner for access

When a reply is restricted (or partly restricted), the user can click **Request access**.

1. The app sends only the **chat message id**. The server reads which departments were restricted from its own stored
   metadata, so the client never learns or chooses department ids.
2. One request is created per owning department (duplicates are merged while open).
3. The owning department's HOD, its branch Director, or HQ sees it in the **Requests inbox** and approves or denies it,
   choosing a maximum level, an optional project, an optional expiry and a note.
4. **Approving** a request from another department **creates a grant** to the requester's department (or to the
   branch, if a Director asked). Approving a request from the **same** department (an employee who lacks clearance)
   **raises that employee's clearance** instead.
5. The requester sees the result under **My requests**, and the new access applies on their next question.

---

## 10. Security principles

1. **Access is enforced before the language model sees anything.** The model only ever receives chunks the user may
   read; the system never relies on asking the model to keep a secret.
2. **A chunk never mixes labels**, so a passage cannot carry a higher label's content into a lower one.
3. **Two independent checks:** an SQL pre-filter built from the scopes, and `policy.decide()` on every chunk.
4. **The shadow check reveals only a yes/no and a department name**, never text.
5. **No secrets in logs or the client.** Passwords are hashed with argon2; the login token is kept in memory only;
   the `.env` file stays on the server and is never committed.
6. **Departments are physically isolated** in separate database schemas.
7. **Prompt-injection hardening:** sources are escaped inside tags and treated as data; the output guard rejects
   made-up figures, identifiers, e-mails and links.
8. **Employees cannot upload confidential material**, and hidden documents are reported as "not found".
9. **Everything is audited.**

---

## 11. Audit log

Every login (including failures), question, upload, document view, deletion, project creation, grant creation or
revocation, access request and decision, and clearance change is recorded with the user and time. A question's entry
holds the scopes used, the chunk ids, the answer's status and timings, and **never the question or document text**.
HQ sees everything, a Director sees their branch's users, an HOD sees their department's users, employees see none.

---

## 12. Performance and configuration

On a CPU-only server, reading the prompt dominates the answer time, so the defaults are conservative: 4 sources per
answer, an answer cap of 250 tokens, models kept loaded in memory for 60 minutes, and the models are loaded when the
server starts. A streaming endpoint shows progress and the source list immediately. Measured on the development PC
(no GPU) with `llama3.2`: the source list appears after about 2 seconds, the first word after about 11 to 13 seconds,
and the complete answer after about 19 to 29 seconds. A GPU makes this much faster. `llama3.1:8b` is more careful but
about twice as slow.

All settings are environment variables in `.env`:

| Variable | Default | Meaning |
|---|---|---|
| `HRAG_DATABASE_URL` | local `hrag` database | PostgreSQL connection string |
| `HRAG_JWT_SECRET` | (required outside dev) | Secret that signs login tokens |
| `HRAG_JWT_TTL_MINUTES` | 480 | Login lifetime |
| `HRAG_CHAT_MODEL` | `llama3.1:8b` (demo uses `llama3.2`) | The answering model |
| `HRAG_EMBED_MODEL` | `nomic-embed-text` | The embedding model (a leaf must not mix embedding models) |
| `HRAG_OLLAMA_URL` | `http://localhost:11434` | Where Ollama runs |
| `HRAG_TOP_K` | 4 | Sources given to the model |
| `HRAG_MIN_SIMILARITY` | 0.55 | Relevance threshold (cosine) |
| `HRAG_MAX_TOKENS` | 250 | Cap on answer length |
| `HRAG_NUM_CTX` | 4096 | Model context window |
| `HRAG_KEEP_ALIVE` | 60m | How long models stay in memory |
| `HRAG_WARMUP` | true | Load the models at server start |
| `HRAG_HISTORY_TURNS` | 3 | Earlier questions used as context |
| `HRAG_PUBLIC_ORG_WIDE` | true | Whether the public tier is visible across the whole organisation |
| `HRAG_MAX_UPLOAD_MB` | 25 | Largest accepted upload |
| `HRAG_CHUNK_CHARS` | 900 | Target chunk size |
| `HRAG_CORS_ORIGINS` | `*` | Allowed browser origins |

---

## 13. API overview

All endpoints except `/health` and `/auth/login` need a login token.

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/login`, `GET /auth/me`, `POST /auth/change-password` |
| Organisation | `GET /org/tree`, `POST /org/branches`, `POST /org/departments`, `POST /org/users`, `GET /org/users`, `PATCH /org/users/{id}`, `PATCH /org/users/{id}/clearance` |
| Projects | `POST /projects`, `GET /projects` |
| Documents | `POST /documents`, `GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/view`, `DELETE /documents/{id}` |
| Chat | `POST /chat`, `POST /chat/stream`, `GET /chat/sessions`, `GET /chat/sessions/{id}` |
| Grants | `POST /grants`, `GET /grants`, `POST /grants/{id}/revoke` |
| Access requests | `POST /access-requests`, `GET /access-requests?box=mine\|inbox`, `POST /access-requests/{id}/decide` |
| Audit | `GET /audit` |

Interactive documentation of every endpoint is served by the running backend at `/docs`.

---

## 14. Testing and verification

The project has **178 automated tests** (unittest, run against a scratch PostgreSQL database whose name must end in
`_test`; the real database is never touched). They cover the permission engine, chunking and labels, ingestion, the
chat pipeline, grants and access requests (including revocation and expiry through the chat), the audit log, the
source viewer, streaming, and a **leak matrix**: every demo user is asked about every planted secret, and none may
ever see a secret from a document they may not read. Mutation checks confirmed that turning off the SQL filter or the
second check makes the leak tests fail.

---

## 15. Known limits and future work

- **Search cost grows with the number of readable chunks** (embeddings are loaded per query). It is fast for the demo
  and thousands of chunks; a per-department cache would be the next step for tens of thousands.
- **The output guard checks figures, identifiers, e-mails and links**, not free-text names.
- **The relevance threshold (0.55)** was tuned on a small set of examples.
- **Not yet done:** automated user-interface tests, installing the app on a clean PC, a formal leakage-evaluation
  suite with adversarial prompts, running the server as a Windows service, and an automated offline installer.
- **Embedding model changes** require re-embedding the stored chunks (a leaf must not mix models).

---

## Glossary

| Term | Meaning |
|---|---|
| **RAG** | Retrieval-Augmented Generation: find the relevant passages first, then have the AI answer from them |
| **Chunk** | A passage of about 900 characters; the unit that is stored, labelled and searched |
| **Embedding / vector** | A list of numbers that captures the meaning of a text, used to find similar passages |
| **Leaf** | A department; the lowest level of the hierarchy, with its own private store |
| **Scope** | One way a user may read a department: which level, which project, shareable only or not |
| **Grant** | A revocable rule by which an owner department shares content with another department or a branch |
| **Dept-only** | Content that never leaves the owning department's management chain |
| **Shadow check** | The existence-only check for content the user may not read |
