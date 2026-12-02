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
  Headquarters (root unit)
   |
   +-- Headquarters divisions (departments directly under headquarters: HR, Finance, Internal Audit ...)
   |
   +-- Research cluster (unit)
        |
        +-- Laboratory (unit)
             |
             +-- Department (a LEAF: owns its own private document store)
                  |
                  +-- Project (may have partner departments anywhere; has a team)
                       |
                       +-- Documents (PDF, Word, text) split into chunks
```

- Headquarters, clusters and laboratories are **units** in one tree (`branches` is the unit table: `parent_id` and
  `kind`). Units manage; they hold no documents. The tree can be as deep or shallow as an organisation needs.
- A **department** is a leaf with its **own isolated store**. Units and departments can be added while the system is
  running; creating a department automatically creates its private store.
- A **project** belongs to one department and may list **partner departments** (other departments, laboratories or
  clusters). Its **team** consists of Principal Investigators and members.
- **Nothing about a particular organisation is written into the software.** Its name, the words for the layers, role
  titles, privacy level names and flag names are settings (`GET /org/profile`, editable by headquarters), and every unit,
  department, project and person can be renamed in the app.

---

## 3. How data is stored

### 3.1 Shared tables (schema `public`)

| Table | Holds |
|---|---|
| `branches`, `departments` | The unit tree and the leaf departments. Each department row points to its private store; `audit_wide` lets a department (Internal Audit) read the whole activity log. |
| `users` | Username, password hash (argon2), role, unit, department, job title, optional `clearance`, active flag. |
| `projects`, `project_departments`, `project_members` | Projects, their owner and partner departments, and their teams (Principal Investigator or member, optionally cleared). |
| `documents` | One row per uploaded file: filename, type, default level, shareable and partner-sharing flags, the highest level found inside, chunk count, uploader. **It holds no document text.** |
| `grants` | Sharing rules (section 8). |
| `access_requests` | Requests for access to restricted content (section 9). |
| `chat_sessions`, `chat_messages` | Each user's private conversations; the answer's metadata (status, sources). |
| `audit_log` | Who did what and when (section 11). |
| `org_settings` | The organisation's own names and titles. |

### 3.2 One private store per department (schema `leaf_<id>`)

When a department is created, a database trigger creates a separate schema containing one table, **`chunks`**:

| Column | Meaning |
|---|---|
| `id`, `document_id`, `project_id`, `ordinal` | Which chunk, from which document and project, and its position in the document |
| `content` | The text of this passage (about 900 characters) |
| `level` | `public`, `cluster`, `lab`, `internal` or `confidential` |
| `shareable` | `false` means **department restricted** (never shared outside the department) |
| `partner_shared` | `true` means readable by the project's partners |
| `embedding` | The vector (768 numbers) stored as raw bytes (`bytea`) |
| `tsv` | A full-text search index generated automatically from `content` |

Departments are physically separated: one department's chunks live in a different schema from every other
department's. There is no vector database and no PostgreSQL extension: vectors are stored as plain bytes and compared
in Python with numpy; keyword search uses PostgreSQL's built-in full-text search.

### 3.3 How a document becomes searchable (ingestion)

All uploads (the app and the demo loader) go through one function, `ingest.py`:

1. **Permission check.** HQ may upload anywhere, a Director in any department under their unit, an HOD or employee in
   their own department. An employee **cannot store confidential content** (neither as the file's level nor through a
   paragraph label) unless they have a raised clearance, or are Principal Investigator or cleared member of the
   document's project. The project must be owned by, or include, the department.
2. **Read the file.** Text files as they are. PDFs and Word files are read with their layout kept: paragraphs, table
   rows and bullet points survive, and page-number footers are removed.
3. **Split into chunks, respecting labels.** Authors may label paragraphs inline:

   | Marker | Meaning |
   |---|---|
   | `[[PUBLIC]]` or `[[INSTITUTE]]` | Readable by the whole organisation |
   | `[[CLUSTER]]` | Readable by the research cluster |
   | `[[LAB]]` or `[[LABORATORY]]` | Readable by the laboratory |
   | `[[INTERNAL]]` or `[[DEPARTMENT]]` | Readable by the department |
   | `[[CONFIDENTIAL]]` | Confidential |
   | `[[DEPARTMENT-RESTRICTED]]` or `[[DEPT-ONLY]]` | This part never leaves the department |

   Each marker is closed with `[[/NAME]]`.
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

There are four roles. What they are *called* is a setting (for example "Director General", "Laboratory Director").

| Role | Reads in full | Can also do |
|---|---|---|
| **Employee** (staff) | Own department up to **internal** | Chat; upload to the own department; request access |
| **HOD** (department head) | **Everything** in the own department | Approve or deny access requests; create and revoke grants; create and edit the department's staff; raise clearance; create projects, add partners and team members; view the department's activity log |
| **Director** (heads a unit: a cluster or a laboratory) | **Everything** in every department under the unit | Everything an HOD can, for any department below; add and edit units and departments below; appoint heads and the directors of lower units; view the unit's activity log |
| **HQ** | **Everything** | Everything; rename the organisation and its titles; empty the data; full activity log |

On top of the role, everyone reads (shareable content only): **public** content of every department, **cluster**
content of their own cluster, and **laboratory** content of their own laboratory.

Further ways to read more:

- **Principal Investigator or cleared member** of a project: confidential content of *that project* in their own
  department.
- **Employee clearance** (optional): an admin raises one employee to confidential inside their own department. It never
  lowers access and never crosses departments.
- **Project partners** (section 8.6), **grants** (section 8) and **access requests** (section 9).

Two points are deliberate: there are **no secrets from the management chain** (an HOD sees everything in the
department, a Director everything below the unit, HQ everything), and **authority stops at the border** (a Director does
not see another unit's department or confidential content without a grant or an approved request). **Headquarters
divisions** are managed like departments: private store, own head, no automatic access to research. A department marked
for audit (Internal Audit) can read the whole activity log, which never contains document text.

Names and accounts can be edited at any time: full name, job title, user name, password, active flag and department.
Moving someone to another department clears their clearance and project memberships.

---

## 5. Privacy levels

Every chunk has a **level** and two flags, set by the owning department at upload (per file, and per paragraph).

| Level (default name) | Readable without special permission by |
|---|---|
| `public` (Institute-wide) | Everyone |
| `cluster` (Cluster) | Everyone in the same research cluster |
| `lab` (Laboratory) | Everyone in the same laboratory |
| `internal` (Department) | Members of the department and its management chain |
| `confidential` (Confidential) | Department head, management chain, HQ; employees only as Principal Investigator, cleared member or with clearance |

Order: `public < cluster < lab < internal < confidential`.

- **Department restricted** (`shareable = false`): never exposed through the public, cluster or laboratory audiences, a
  grant or project partners. Only the department and its management chain read it.
- **Share with project partners** (`partner_shared`): see section 8.6.

*The public audience is organisation-wide by default; it can be switched off with `HRAG_PUBLIC_ORG_WIDE=false`.*

---

## 6. Where the permission rules live: `policy.py`

All access rules are in one pure, tested module, `backend/app/policy.py`:

- **`effective_scopes(user, departments, grants, now, ..., projects)`** returns the ways the user may read each
  department. A scope is: a department, the highest level, an optional project limit, whether only shareable content
  counts and whether only partner-shared content counts. It is recomputed on every request.
- **`decide(scopes, chunk)`** answers "may this user read this chunk?" and is used as a second, independent check.

`backend/app/access.py` loads the unit tree, grants, projects and memberships from the database for it.

| Who | Scopes |
|---|---|
| HQ | Every department, confidential |
| Director | Every department under the unit, confidential |
| HOD | Own department, confidential |
| Employee | Own department up to internal (or raised clearance); confidential for projects where Principal Investigator or cleared |
| Everyone | Public everywhere; cluster level in the own cluster; laboratory level in the own laboratory (shareable only) |
| Project team members and partner heads | Partner-shared documents of the project in the other participating departments |
| Grant receivers | One scope per active grant targeting their department, any unit above them, or them personally (section 8) |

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

## 8. Grants: controlled sharing

A **grant** lets a department (the *grantor*, which owns the content) share some of its content with a department, a
unit (laboratory or cluster) or one person. Grants are defined by the owner and are always revocable.

### 8.1 What a grant contains

| Field | Meaning |
|---|---|
| **Grantor department** | The department that owns and shares the content |
| **Grantee** | A department, a whole unit (all departments below it), or one person |
| **Project** (optional) | Share only this project's content; empty means all shareable content of the grantor |
| **Maximum level** | The highest level the receiver may read |
| **Expiry** (optional) | A future date and time after which the grant stops working |
| **Revoked** | Set when the grant is cancelled |

### 8.2 The rules

1. **A grant only ever exposes shareable content.** Department-restricted content is never included.
2. **It is capped by the maximum level**, even inside the same file.
3. **It can be limited to one project.**
4. **It never changes access to the receiver's own department.** A grant whose grantor is the user's own department is
   ignored.
5. **It takes effect, and ends, immediately.** Grants are re-read on every request.
6. A department cannot grant to itself or to its own staff, and a grant's project must include the grantor.

### 8.3 Who can create and revoke grants

The grantor department's **HOD**, any **Director above it**, or **HQ**. A **Principal Investigator** may share their own
project, up to department level, with individual people. Whoever created a grant may also revoke it.

### 8.4 Example (from the Meridian demo)

> **Pune Lab / Battery Materials** grants **Bengaluru Lab / AI & Machine Learning** access to its project **NaStore**,
> maximum level **internal**.

The Bengaluru employee can now read NaStore's internal technical report, but not its confidential cost paragraph and not
other Pune projects. Revoking the grant ends the access on their next question.

### 8.5 Unit grants and time-limited grants

A grant to a unit reaches every department below it. A grant with an expiry stops working by itself.

### 8.6 Share with project partners (no request needed)

For joint projects (between departments, laboratories or clusters) the owner can tick **Share with project partners** on
a document, at upload or later. Then the project's team members, the partner department heads and their management read
it without any request. The rules:

- Only shareable (not department-restricted) content, and only up to the document's own default level: a paragraph
  marked higher stays private.
- Works in both directions between the owner and its partners.
- Unticking it, removing the partner or removing a team member ends the access at once.
- Department managers or the project's Principal Investigator may toggle it.

Project teams: the owner's management names Principal Investigators and members, each partner's management names its own
people, a Principal Investigator may add members, and only a person's own management can clear them for confidential
content.

---

## 9. Access requests: asking the owner for access

1. After a restricted (or partly restricted) reply the user clicks **Request access**. The app sends only the chat
   message id; the server reads the restricted departments from its own metadata.
2. One request is created per owning department (duplicates are merged while open).
3. The department's HOD, a Director above it, or HQ decides: maximum level, optional project and expiry, a note, and
   whether the access goes to **that person only** or to their **whole department**.
4. **Approving** a request from another department creates a grant. Approving a request from the **same** department
   raises that employee's clearance instead.
5. The requester sees the result under **My requests**; access applies on the next question.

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
8. **Uploading confidential material needs the right to read it**, and hidden documents are reported as "not found".
9. **Everything is audited.**

---

## 11. Audit log

Every login (including failures), question, upload, document view, change to the organisation, people, projects,
sharing, grants, requests, clearance and names, and every emptying of data is recorded with the user and time. A
question's entry holds the scopes used, chunk ids, status and timings, and **never the question or document text**. HQ
and audit departments see everything, a Director their unit, an HOD their department.

### Emptying the data

HQ can remove the sample data and feed the organisation's own: **documents** (all documents, chats and requests; keeps
the structure and people) or **everything** (also units, departments, people except HQ accounts, projects, grants and
names). In the app it needs the exact confirmation phrase and the password; from the command line:
`python -m app.cli empty-data documents|everything`. It cannot be undone.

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

All endpoints except `/health`, `/auth/login` and `GET /org/profile` need a login token.

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/login`, `GET /auth/me`, `POST /auth/change-password` |
| Names and data | `GET /org/profile` (no login: names for the sign-in screen), `PATCH /org/profile`, `POST /admin/empty-data` |
| Organisation | `GET /org/tree`; `POST`/`PATCH`/`DELETE` `/org/branches` and `/org/departments`; `GET`/`POST /org/users`, `PATCH /org/users/{id}`, `PATCH /org/users/{id}/clearance` |
| Projects | `POST /projects`, `GET /projects`, `PATCH /projects/{id}`, `/projects/{id}/partners`, `/projects/{id}/members` |
| Documents | `POST /documents`, `GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/view`, `PATCH /documents/{id}/sharing`, `DELETE /documents/{id}` |
| Chat | `POST /chat`, `POST /chat/stream`, `GET /chat/sessions`, `GET /chat/sessions/{id}` |
| Grants | `POST /grants`, `GET /grants`, `POST /grants/{id}/revoke` |
| Access requests | `POST /access-requests`, `GET /access-requests?box=mine\|inbox`, `POST /access-requests/{id}/decide` |
| Audit | `GET /audit` |

Interactive documentation of every endpoint is served by the running backend at `/docs`.

---

## 14. Testing and verification

The project has **221 automated tests** (unittest, run against a scratch PostgreSQL database whose name must end in
`_test`; the real database is never touched). They cover the permission engine, chunking and labels, ingestion, the
chat pipeline, grants and access requests (including revocation and expiry through the chat), the audit log, the
source viewer, streaming, the layered organisation (levels, partners, teams, editing, emptying data), and a **leak matrix**: every demo user is asked about every planted secret, and none may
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
- **A Principal Investigator is not yet a decider of access requests**; the department head and management decide.
- **Embedding model changes** require re-embedding the stored chunks (a leaf must not mix models).

---

## Glossary

| Term | Meaning |
|---|---|
| **RAG** | Retrieval-Augmented Generation: find the relevant passages first, then have the AI answer from them |
| **Chunk** | A passage of about 900 characters; the unit that is stored, labelled and searched |
| **Embedding / vector** | A list of numbers that captures the meaning of a text, used to find similar passages |
| **Unit** | Headquarters, a cluster or a laboratory: a node of the tree that manages what is below it |
| **Leaf** | A department; the lowest level of the hierarchy, with its own private store |
| **Scope** | One way a user may read a department: which level, which project, which flags |
| **Grant** | A revocable rule by which an owner department shares content with a department, unit or person |
| **Department restricted** | Content that never leaves the department and its management chain |
| **Shadow check** | The existence-only check for content the user may not read |
