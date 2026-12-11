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

## 2a. The desktop app's screens

- **The application is HRAG and its assistant is VYOMA** (product names, fixed). The organisation's name and emblem are
  data and appear quietly: under the HRAG mark in the menu and in a corner of the sign-in screen.
- **Any window size:** below 768 px the menu is a slide-out drawer and tables become cards; up to 1280 px it is an icon
  rail; above that a full sidebar. On a laptop screen or larger the dashboard fills the window without cutting boxes off.
  Zoom with Ctrl +, Ctrl -, Ctrl 0, Ctrl + mouse wheel or the buttons at the bottom of the menu (remembered).
- **Home** is a dashboard: ask a question, things waiting for you, questions per day and their outcomes (counts only,
  for the same people whose activity log you may read), and documents by level.
- **Explorer** is a map of the part of the organisation the person may see, built to stay tidy at any size: one row of
  coloured tiles for the top branches (arrows, arrow keys or swipe, and a searchable list of all of them once they do
  not fit), the chosen branch's units as a list of equal rows, the chosen unit's departments as tiles of one size with a
  find box and a choice of order, and a side panel for one department (head, people, projects; document counts only for
  managers). On a narrow window the departments sit below the list. The search box looks through every branch.
- **Administration** is split into tabs: Structure (an editable tree), People, Accounts, Projects and, for headquarters,
  Settings. Long lists are chosen through a searchable picker (unit first, then department).
- **`GET /org/directory`** gives department heads and directors the *names* of all units and departments, so they can
  share with, or invite to a project, departments outside their own part of the tree. No people, projects or documents.
- **Requests & grants** is one screen for everything about getting and giving access, with a bell and a count on the
  menu item: *To decide* (heads, directors, headquarters), *Co-working* / *Joint projects*, *My requests* and *Grants* /
  *Shared with me*. The count comes from `GET /notifications` (numbers only), asked every 20 seconds: things waiting for
  a decision stay counted until decided; other news (a decision on your request, a grant made or revoked, co-working
  accepted, declined or ended) clears when its tab is opened, where the new rows are tagged. Each event is counted once.
  On this screen a department is always named with the units above it, *cluster / laboratory / department* (headquarters
  is named only for its own divisions); elsewhere the shorter *unit / department* is used.
- **Documents** files everything under its project, one folded row each, with the files that belong to no project in a
  row of their own; a search box finds a file, project or department, and a long project shows 50 files at a time. Each
  row holds the chosen department's files and, marked *shared with you*, other departments' files that reached the person
  through a grant, partner sharing or a project they take part in (`GET /documents/shared`: scope filter plus
  `decide()` on every passage; the level shown is the highest the person may read). Headquarters lists any department
  directly. The same list can be asked for in the chat (see *Listing shared files*).
- **Search (Ctrl+K)** jumps to screens, units, projects, people (managers) and documents, using the person's own
  permissions, or asks the typed question.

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
| `chat_sessions`, `chat_messages` | Each user's private conversations (with an optional name they gave); the answer's metadata (status, sources). |
| `audit_log` | Who did what and when (section 11). |
| `document_files` | The original uploaded files, for download. |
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
2. **Read the file**, in the order a person reads it (`parsing.py`). Paragraphs, bullet points and table rows
   survive. PDFs: a sentence or list running over a page break is joined; wrapped or crowded table cells are put back
   together; two columns of text are read one after the other; page-number footers are removed. Word: tables stay where
   they stand (so they stay inside any label markers around them). CSV: each row becomes one table line under the
   column names. Scanned pages (pictures of text) are not read.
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
   The text is cut at every marker and each piece is chunked separately, so **a chunk never mixes labels**. A chunk
   (about 900 characters) ends at the end of a paragraph, sentence, list item or table row; only a single sentence
   longer than a whole chunk is cut, between words. A heading goes with the text under it and is repeated when its
   section runs into further chunks, and a split table repeats its column names. A heading is carried across a marker
   only into a part that is at least as restricted, never into a more open one. Markers
   can be nested; inside an open marker the **highest level wins**, so a nested marker can never lower a label. The
   markers themselves are removed from the stored text. Unlabelled text gets the file's default level.
4. **Embed.** Each chunk is turned into a vector by `nomic-embed-text`, made from the chunk under its project name
   and file name so that a passage from the middle of a report is still found by a question that names them (the stored
   text is unchanged). This happens *before* the database transaction: if Ollama fails, nothing is stored.
5. **Store.** In one transaction, the `documents` row and all chunks are written to the department's private
   store, and an audit entry is added.

**After an update that changes steps 2-4**, `python -m app.cli reindex` (Ollama running) cuts and embeds every stored
document again from its original file, replacing each in one transaction and keeping its settings. It lists documents
whose highest label changed, and those it left alone (uploaded before originals were kept, or unreadable).

`documents.max_level` records the highest label found inside a file. A file with one confidential paragraph is
therefore listed as confidential for document-listing purposes, even though its internal paragraphs stay readable.

---

## 4. User roles

There are four roles. What they are *called* is a setting (for example "Director General", "Laboratory Director").

| Role | Reads in full | Can also do |
|---|---|---|
| **Employee** (staff) | Own department up to **internal** | Chat; upload to the own department; request access |
| **HOD** (department head) | **Everything** in the own department | Approve or deny access requests; create and revoke grants; ask headquarters for new staff accounts; edit and deactivate the department's staff; raise clearance; create projects, invite partners, answer requests to co-work, name team members; view the department's activity log |
| **Director** (heads a unit: a cluster or a laboratory) | **Everything** in every department under the unit | Everything an HOD can, for any department below; add and edit units and departments below; ask headquarters for heads, staff and the directors of lower units; view the unit's activity log |
| **HQ** | **Everything** | Everything; **create accounts**, set sign-in names and passwords; rename the organisation and its titles; empty the data; full activity log |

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

Names and accounts can be edited at any time. Moving someone to another department clears their clearance and project
memberships.

### Accounts and passwords

- **Only headquarters creates accounts** and sets or changes sign-in names and passwords. Directors and department heads
  send an **account request** (within the same limits on whom they may add); headquarters approves it, choosing the
  sign-in name and first password, or rejects it. They can still edit names and job titles and deactivate their people.
- A password set by headquarters can be marked **temporary**: until the person replaces it, nothing else works.
- Everyone can **change their own password** after proving the current one. A change or reset ends other sign-ins.
- **Nobody can read a password**: only argon2 hashes are stored. A newly set one is shown once so it can be handed over.
- If headquarters forgets its own password, on the server PC: `python -m app.cli reset-password --username NAME`.
  `python -m app.cli list-users` prints the sign-in names.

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
   For a question about a project, a department that holds a relevant readable passage of that project but is not among
   those chunks adds its best one (at most two departments), so files a partner shared are not crowded out by the
   asker's own. They have passed the same two access checks, and appear among the sources.
6. **Output guard.** Every figure, identifier, e-mail address and link in the answer must appear in the sources;
   citations that point nowhere are removed. If only a few sentences hold unverified figures they are left out (and the
   reply says so); otherwise the relevant passages are shown instead of the draft.
7. **Save.** The conversation is stored per user. The audit log records scopes and chunk ids, **never the text**.

### Listing shared files

"List the documents shared with me", "what did Fuel Cell share with us?" or "documents shared for the MotorSense
project" is answered by the server (`app/listing.py`), without search or model, because the model only reads what is
inside documents. The list is exactly `GET /documents/shared` (files of other departments the person can open now),
narrowed by a department or project named in the question, grouped by project, with a numbered link to open each file
(the 30 newest if there are more). A named sharer who has shared nothing is answered as such, never with someone else's
files. Recognition is narrow: a question about what shared documents *say* goes through the normal search.

### Questions about the organisation and about HRAG

"How many projects are there?", "list all labs", "who owns CDTRS?", "who is working on it?", "who heads my department?"
and "how do I upload a document?" are answered by the server from the database (`app/orgfacts.py`), without search or
model, because the model only reads what is inside documents. The facts come from the same functions as the screens
(`GET /org/explore`, `GET /projects`, the project team list), so the chat never tells a person more than their screens
do: headquarters gets the whole organisation, others their own part, and a project team is named only to those who may
open it. Recognition is deliberately narrow: the whole message has to be such a question, and any unit, department or
project it names has to be one the person can see; anything else ("what is the budget of CDTRS?") goes to the document
search. "It" means the one project named earlier in the conversation. How-to replies fit the role and use the
organisation's own titles. These replies have the status *smalltalk*.

**Laboratories and clusters.** "What does DMRL do?", "which cluster is NMRL in?", "where is NSTL?" and "which lab
works on sonar?" are answered from the published face of the organisation: each unit's name, short form, description,
cluster and town. This is the one thing the chat tells that a person's screens may not: it is the same for everyone who
is signed in, it exists only when descriptions were written (the DRDO structure has them), and it never holds heads,
departments, people, counts or files. A name that is not a unit's goes to the document search.

### Your own conversations

A person can rename or delete their conversations, delete one question together with its reply, and edit a question
(which removes it and everything after it, then asks again). Only the owner can do this; for anyone else, headquarters
included, the conversation does not exist. Deleting is permanent. Access requests already sent from a removed reply
stay, and the activity log records that something was removed, never its text.

### Everyday talk, suggestions and general questions

- **Greetings, thanks, "what can you do" and "what can I see"** are answered at once, without searching or calling the
  model. The match is narrow: a greeting followed by a question is treated as a question.
- **Suggestions** (on an empty chat and after answers) are built only from documents the asking user may read. When an
  answer draws on several projects and the question names none, the app asks which one is meant.
- **Answers** open with a full sentence that answers the question itself, then short points that serve the same
  question (`app/answering.py`). Questions about results, risks, money or "what is it about" are recognised: the model
  is told what to write about, passages that speak of it are put first, and when one project is clearly meant it is
  given the opening words ("The X project reported ..."). Table rows are handed to the model with their column names, so
  a target is not read as a measured value. Typing *explain in detail* asks for a longer reply
  from two more passages (risk questions get the same longer look); a request that names no subject of its own is about
  the previous question, and is put to the model as that question asked in detail (sent as written, a small model answered
  with less than before). Asked in detail what a project is about, the model is not given opening words (it finished them
  and stopped). A follow-up about results, risks or money that names nothing ("What risks are noted?") stays on the one
  project the conversation was on: the model is asked about that project and offered only its passages. "What is X?",
  where X is a project or file name, leads with that paper's summary and introduction, looked for further down the search
  results. A point that only repeats part of an earlier line is
  dropped. When the question names a project, only readable passages of that project (and papers outside
  any project that mention it) are given to the model; another project's paper that refers to it is left out. A reply
  that only says "not found" is shown once, without sources (or as *restricted* when hidden content matched better).
- **Documents only:** the model is told that every statement must be written in the sources, that it may not interpret,
  and that when the sources lack the answer it must reply with one fixed short refusal. That refusal is only a signal:
  what the person reads (not found, restricted, withheld by the check) is written by the server as full, courteous
  sentences with a way forward. Re-test with the real model before changing the signal's wording. It runs at temperature 0, and "detail" means more facts, with no length target. The guard then removes
  sentences that state a cause or effect no single source sentence states, that say a target was exceeded, met or
  missed, or that something is above or below a figure, when no source sentence says so, that say there is or was none of
  something likewise, that praise in words the sources do not use, or that remark that no further details exist, and
  lines saying the documents are silent about something the reply has just told (or repeating it as a point). A reply
  with two such lines counts as "not found", except lines that deny a figure the reply has just given or only say there
  is nothing further (a small model adds those to a correct answer). If only an admission that the answer is missing
  remains after that, the reply is "not found". *Explain in detail* after a
  reply that gave no answer asks the same question again without pressing for length.
  Limit: these checks catch patterns, not meaning. A small model can still misread a source (for example by attaching a
  true figure to the wrong thing), so answers should be checked against the cited document; a larger model does better.
- **General knowledge** is **off** by default. With `HRAG_GENERAL_KNOWLEDGE=true`, a plainly general question that
  matches nothing readable or restricted is answered by the model without documents and labelled *not from the
  organisation's documents*.

### The possible replies

| Situation | Reply |
|---|---|
| Readable sources answer it | **Answered**, with clickable sources |
| Nothing readable is relevant, but restricted content matches | **RESTRICTED**: names the owning department ("Pune Lab / Battery Materials"), offers *Request access*; the model is not called |
| Readable content exists, but restricted content matches clearly better | **Answered** from what the user may read, plus a "More information is restricted" card naming the department(s), with *Request access* |
| Nothing matches anywhere | **No match** |
| A few sentences contain unverifiable figures | **Answered**, with those sentences left out and a note saying so |
| The draft is mostly unverifiable, or has unknown identifiers, e-mails or links | **Guard blocked**: the relevant passages are shown instead |
| Everyday talk, or a question about the organisation or about using HRAG | **Small talk**: an instant reply |
| A request to list what has been shared | **Listing**: an instant list of those files, each openable |
| A general question that matches nothing | **No** (or general knowledge, clearly labelled, if switched on) |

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
- Works in both directions between the owner and its partners. How a department becomes a partner is in section 8.7.
- Unticking it, removing the partner or removing a team member ends the access at once.
- Department managers or the project's Principal Investigator may toggle it.

Project teams: the owner's management names Principal Investigators and members, each partner's management names its own
people, a Principal Investigator may add members, and only a person's own management can clear them for confidential
content.

### 8.7 Co-working: how departments join a project

A department joins another department's project only when both sides agree (`routers/cowork.py`).

| Way in | Who starts | Who decides |
|---|---|---|
| **Invitation** | Management of the owning department picks a department | Management of the invited department accepts or declines |
| **Request to co-work** | Management of another department, with a reason; only for a project the owner marked **open to co-working** | Management of the owning department approves or declines |

- Someone who manages both departments (a director above both, headquarters) adds the partner directly; both are told.
- **Open to co-working** is off unless the owner turns it on. Other heads then see the project name, the owning
  department and the summary the owner wrote, nothing else. A project that is not open answers "not found".
- Joining gives partner sharing (8.6) and nothing more, unless the owner **also offers** the project's other shareable
  documents up to a level. That offer is an ordinary grant to the partner department, limited to the project, created
  only when the co-working starts, and revocable like any grant. The invited side cannot raise it.
- Either side can **end** co-working. In the same step the partner's team members leave the project and every grant on
  that project to the department, to its people or from it is revoked (a unit-wide grant too, once no other department
  of that unit is on the project); open requests about it are closed. Grants not limited to the project are untouched.
- Once on a joint project, anyone taking part can **request access** to another participating department's share of
  that project; approval can never reach beyond the project.
- Employees see their joint projects but ask their head to start or change co-working.

---

## 9. Access requests: asking the owner for access

1. After a restricted (or partly restricted) reply the user clicks **Request access**. The app sends only the chat
   message id; the server reads the restricted departments from its own metadata.
2. One request is created per owning department (duplicates are merged while open).
3. The department's HOD, a Director above it, or HQ decides: maximum level, optional project and expiry, a note, and
   whether the access goes to **that person only** or to their **whole department**.
4. **Approving** a request from another department creates a grant. Approving a request from the **same** department
   raises that employee's clearance instead.
5. The requester sees the result under **Requests & grants, My requests** (the bell shows it); access applies on the
   next question.

A request can also be made without a chat question, for one **joint project** (section 8.7).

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
and audit departments see everything, a Director their unit and the units below it, an HOD their department; staff see
no log. The screen shows each entry as a sentence (`app/audit_text.py`); a document's file name is looked up only for
someone who manages its department. The scopes and chunk ids stay in the database: `GET /audit` does not send them (no
screen shows them, and for headquarters they made the reply over a megabyte).

### Loading an organisation from a folder

`python -m app.cli import-org <folder>` loads units, departments, people, projects, teams, grants and documents from
`org.json` and two optional spreadsheets (format: `data/README_IMPORT.md`). The whole folder is validated first, the
structure is written in one transaction, documents go through the normal ingestion service, and a rerun only adds what
is missing. `--replace` empties the organisation first (typed confirmation). NIART (`data/niart/`) is loaded this way.

### Importing from the app

Headquarters can replace the whole organisation from **Administration**: choose a folder of spreadsheets (an example
folder can be downloaded), have it checked, type the confirmation phrase and their password. Everything current except
their own account is deleted (documents and conversations included), the new structure is written in one transaction,
temporary passwords are returned once as an account sheet, and the app uploads the listed documents one at a time.

### Uploading and downloading documents

Many files, or a whole folder, can be uploaded in one go. The original file is kept in the database. Someone may
**download** it only if they can read **every** part of it (and the file at its own level); the owning department can
make a document **view-only**, leaving download to its management. Downloads and refusals are recorded. Documents
added before this have no stored original.

### Emptying the data

HQ can remove the sample data and feed the organisation's own: **documents** (all documents, chats and requests; keeps
the structure and people) or **everything** (also units, departments, people except HQ accounts, projects, grants and
names). Either way the activity log starts afresh, leaving one entry that says who emptied the data (so it never
describes things that no longer exist); replacing the organisation by import does the same. In the app it needs the exact confirmation phrase and the password; from the command line:
`python -m app.cli empty-data documents|everything`. It cannot be undone.

---

## 12. Performance and configuration

On a CPU-only server, reading the prompt dominates the answer time, so the defaults are conservative: 4 sources per
answer, an answer cap of 300 tokens, models kept loaded in memory for 60 minutes, and the models are loaded when the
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
| `HRAG_MAX_TOKENS` | 300 | Cap on answer length |
| `HRAG_DETAIL_TOKENS` | 700 | Cap when a detailed explanation is asked for |
| `HRAG_GENERAL_KNOWLEDGE` | false | Set true to let plainly general questions be answered without documents (labelled) |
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
| Auth | `POST /auth/login`, `GET /auth/me`, `POST /auth/change-password` (returns a new sign-in) |
| Account requests | `POST /account-requests`, `GET /account-requests`, `POST /account-requests/{id}/approve` and `/reject` (HQ) |
| Names and data | `GET /org/profile` (no login: names and emblem for the sign-in screen), `PATCH /org/profile`, `PUT`/`DELETE /org/emblem` (HQ; PNG or JPEG up to 200 KB), `POST /admin/empty-data`, `GET /admin/import-templates`, `POST /admin/import-organisation` |
| Organisation | `GET /org/tree`; `POST`/`PATCH`/`DELETE` `/org/branches` and `/org/departments`; `GET`/`POST /org/users`, `PATCH /org/users/{id}`, `PATCH /org/users/{id}/clearance` |
| Projects | `POST /projects`, `GET /projects`, `PATCH /projects/{id}`, `/projects/{id}/partners`, `/projects/{id}/members` |
| Co-working | `GET /joint-projects`; `GET /cowork/requests`, `/cowork/projects`, `/cowork/open`; `POST /cowork/invite`, `/cowork/request`, `/cowork/requests/{id}/decide` and `/withdraw`; `PUT /cowork/projects/{id}` (open to co-working) |
| Documents | `POST /documents`, `GET /documents`, `GET /documents/shared`, `GET /documents/{id}`, `GET /documents/{id}/view`, `PATCH /documents/{id}/sharing`, `GET /documents/{id}/download`, `PATCH /documents/{id}/view-only`, `DELETE /documents/{id}` |
| Chat | `POST /chat`, `POST /chat/stream`, `GET /chat/suggestions`, `GET /chat/sessions`, `GET /chat/sessions/{id}`; own conversations: `PATCH /chat/sessions/{id}` (rename), `DELETE /chat/sessions/{id}`, `DELETE /chat/sessions/{id}/messages/{message_id}[?and_later=true]` |
| Grants | `POST /grants`, `GET /grants`, `GET /grants/received`, `POST /grants/{id}/revoke` |
| Access requests | `POST /access-requests`, `POST /access-requests/project`, `GET /access-requests?box=mine\|inbox`, `POST /access-requests/{id}/decide` |
| Bell | `GET /notifications`, `POST /notifications/seen` |
| Audit | `GET /audit` |
| Explorer and home | `GET /org/explore`, `GET /dashboard` |

Interactive documentation of every endpoint is served by the running backend at `/docs`.

---

## 14. Testing and verification

The project has **348 automated tests** (unittest, run against a scratch PostgreSQL database whose name must end in
`_test`; the real database is never touched). They cover the permission engine, chunking and labels, ingestion, the
chat pipeline, grants and access requests (including revocation and expiry through the chat), the audit log, the
source viewer, streaming, the layered organisation (levels, partners, teams, editing, emptying data), and a **leak matrix**: every demo user is asked about every planted secret, and none may
ever see a secret from a document they may not read. Mutation checks confirmed that turning off the SQL filter or the
second check makes the leak tests fail.

---

## 15. Known limits and future work

- **Search cost grows with the number of readable chunks.** Vectors are cached in the server's memory (never text or
  labels: the scope-filtered query still picks the rows on every question, and a changed row is read again). Measured
  with 113 stores and 6,780 chunks on the development PC: about 0.3 s per question, down from about 1 s without it.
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

## Office files, labelling by hand and pictures (Dec 2026)
`app/office.py` turns Excel and PowerPoint files into ordered plain text with the standard library only (zip + XML), so the
same chunker, labels, access checks and guard apply as for any text. `app/vision.py` optionally describes embedded pictures
through Ollama; descriptions are text marked as automatic. For hand labelling of any file type the client asks
`POST /documents/extract` for the text the server will index, adds `[[LEVEL]]` markers, and sends it back as `labelled_text`;
the server accepts it only if it equals its own reading once the markers are removed (so nothing but labels can change) and
stores it in `document_files.source_text` (db/015) so a later `reindex` keeps both labels and picture descriptions.

## Asking about one project or file (Dec 2026)

`POST /chat` and `POST /chat/stream` accept `focus`: a list (up to 20, any mix) of `{kind: "document" | "project", id}`; a single object is also accepted. `chat_service.resolve_focus` accepts it
only if a department of that document or project is one the caller can read from at all (otherwise 404, so a foreign id says
nothing). `retrieval.search(..., focus=...)` appends `(document_id = ANY(...) OR project_id = ANY(...))` to the scope SQL, in the positive
search and in the existence-only shadow search alike, so the choice can only NARROW what the access rules select; `decide()`
still re-checks every candidate. Inside a chosen file or project the cosine floor is lifted (a caption or a table row ranks low
against a differently worded question) and six sources are used; the answer rules and the output guard still say "not found"
when the sources do not hold the answer. The organisation and "documents shared with me" shortcuts are skipped. The audit
`query` entry records the focus ids (never text). `tests/test_focus_api.py` covers narrowing, no widening, unknown ids, audit.

If nothing readable and nothing hidden matches and the chosen projects hold no file at all, the reply says they are empty
(`chat_service._empty_choice`; project names, owner and partners only for projects on the caller's own Projects list). A
project holding only unreadable files is never called empty: it stays "restricted". `GET /documents/project-counts` gives
the picker the number of files per project with at least one passage the caller may read (scope filter + `decide()`).

## Figures, charts, summaries and quoted lines (Dec 2026)

All four work only on passages that passed the same two checks as ordinary search (SQL scope pre-filter, then
`policy.decide()` per passage). `retrieval.document_passages` loads every readable passage of a file and reports which
files also hold passages the caller may not read, so the answer can say it covers only part of them.

- **Figures and charts** (`app/tables.py`): table lines (`a | b | c`) and chart-data lines are parsed from the passages;
  totals, differences, averages, highest/lowest, change over stages, shares and profit are computed in code. The model is
  not called (status `answered`, `meta.charts` holds chart specs which the client draws as SVG).
- **Large sheets** (`app/datasets.py`): a table of 20 rows or more is read in full (all readable passages put back
  together) and its overview is computed: kinds, stages, change over stages, correlations inside each kind, readings
  far from their neighbours, blanks, charts of averages. Questions about averages, rankings, differences, counts and
  charts of such a sheet are answered the same way. A summary that covers other files too gives the model this
  overview in place of the rows. No model is called for the sheet itself.
- **Summaries, explanations, comparisons** (`app/summaries.py`): the whole readable text of the files is given to the
  model; when it does not fit the context window it is noted part by part first. Notes are cached in `summary_cache`
  (db/016) under a hash of the exact text read, and go when the document goes. The output is checked by
  `guard.check_summary` (citations and figures only). The headings are not fixed: the model is asked to take them
  from the document (section titles found in the text are listed to it) and to write sentences rather than lines.
- **Quoted lines** (`app/quotes.py`): when the model answers "not found" although the passages use every key word of the
  question, the matching lines are copied word for word.
- **Streaming**: a refusal is not streamed while it is being written, and the model is stopped when it repeats itself.

Units also carry `town` and `about` (db/017): the explorer shows the description, and the town is only told when
somebody asks the chat where a unit is; an import file may mark a unit `update` (the file
is the authority for it), give `former_names`, and list `retired` units, which are removed only when empty.

Units and departments can be described in **Administration > Structure** (db/018: `departments.about`). Units: HQ and
the director above them (`PATCH /org/branches/{id}`); departments: also their own head. A unit edited there is marked
`about_edited`, and importing a file again no longer overwrites its description or town. A unit's description is told
by the chat to anyone signed in; a department's only to people whose own screens show that department.

## Analyse screen (Dec 2026)

`app/analytics/` reads a CSV or XLSX sent with the request (`table.py`: headings, column types and roles), computes
insights and charts (`analyse.py`, reusing `datasets.py`), a quality score and rule-driven cleaning (`clean.py`), the
differences between two files (`compare.py`) and a search with up to three conditions (`search.py`). `export.py` writes
CSV and XLSX with the standard library; a cell that could be read as a formula is neutralised. `routers/analytics.py`
needs a signed-in user and keeps nothing: no database writes, no files, no model. Files are limited by
`HRAG_MAX_UPLOAD_MB`, 100,000 rows and 200 columns. The report is a client page printed to PDF (`views/analyse/Report.tsx`).
A stored document (`document_id`) is read through `viewer.download_document`, so only someone who may download it
may analyse it; checked on every request and audited as `document_analyse`. Not covered: pattern (regex) cleaning rules, dashboard filters.

## Checks on what the model writes about tables and risks

- `app/claims.py`: "rose to / fell to / remained at X" is compared with the earlier column of the same measure in the
  source tables and put right; a "had the highest/lowest <column>" that the table contradicts is left out.
- A question about risks whose readable project passages hold no risk wording (`answering.mentions_risks`) is not put
  to the model: the reply says none could be found. This is a word list, so a risk written in other words can be missed.
- Two or more lines saying what the files do not state, after an answer, are removed.
