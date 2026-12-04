# NIART: Implementation Plan

**National Institute of Advanced Research & Technology (hypothetical model).**
Status: *design agreed; Phases 1 (hierarchy, access rules, editing), 2 (NIART, import, search cache), 3 (chat), 4 (design and layout) and 5 (44 sample documents in three laboratories, bulk upload, download, in-app
import) complete; leak evaluation and offline update next.*

---

## 1. The organisation

```
NIART Headquarters                         ROOT        Director General: Dr. A. Sharma
 |
 +-- 8 central administrative divisions    LEAF        Division Head + staff
 |
 +-- 7 Research Clusters                   NODE        Director General (Cluster)
       +-- 28 Research Laboratories        NODE        Laboratory Director
             +-- 107 Research Departments  LEAF        Department Head / Group Head
                   +-- Research Projects   inside leaf Principal Investigator, Scientists,
                                                       Research Associates, Technical Staff
```

| # | Research cluster | Laboratories | Departments |
|---|---|---|---|
| 1 | Advanced Materials & Nanotechnology | NMRL, CNR, PCRL, ACRC | 15 |
| 2 | Artificial Intelligence & Computational Sciences | CAI, CRL, RASL, HPCC | 16 |
| 3 | Life Sciences & Biotechnology | MBRC, NMRL-Bio, BRI, BDC | 15 |
| 4 | Energy & Environmental Sciences | RERC, ESRL, ESL, STC | 15 |
| 5 | Aerospace & Space Sciences | ARL, STRC, RSRI, ARC | 15 |
| 6 | Earth, Ocean & Atmospheric Sciences | NORL, ATRC, GRI, WRRC | 16 |
| 7 | Medical, Pharmaceutical & Health Sciences | PRI, MDRC, PHRL, CRIC | 15 |
| | **Total** | **28** | **107** |

Central divisions: Human Resources, Finance & Accounts, Research Planning, Technology Transfer, Procurement &
Infrastructure, International Collaboration, Legal & Compliance, Internal Audit.

### Root, nodes and leaves

- **Root:** NIART Headquarters. One only.
- **Nodes (management only, no documents of their own):** 7 clusters and 28 laboratories.
- **Leaves (each has its own private document store):** 107 departments + 8 divisions = **115 isolated stores**.
- **Projects** live inside a department's store. A project may involve people from other departments.

---

## 2. Privacy access levels (proposed final)

Each level matches a layer of the organisation, from widest audience to narrowest.

| Level | Readable without any special permission by | Example |
|---|---|---|
| **1. Institute-wide** | Everyone in NIART | Project summaries, announcements |
| **2. Cluster** | Everyone in the same research cluster | Cluster roadmap, shared facility guide |
| **3. Laboratory** | Everyone in the same laboratory | Lab safety manual, equipment booking, lab reviews |
| **4. Department** (called *Internal* today) | Members of the department | Technical reports, experiment results |
| **5. Confidential** | The project's Principal Investigator (own project), Department Head and the management chain above | Budgets, patent drafts, vendor prices, personnel matters |

**Flag "Department restricted":** never shared through a grant, an access request, project partners or the wider
levels. Only the department and its management chain read it.

**Flag "Share with project partners":** the owner ticks it on a document of a joint project (inter-cluster,
inter-laboratory or inter-department). The partner project team, the partner Department Head and the management above
them can then read it without any request. Paragraphs marked above the document's own level are not shared.
Unticking it, or removing the partner, ends access at once.

Levels are set per file or per paragraph, as today (`[[CLUSTER]]` and `[[LAB]]` markers are added).

## 3. Roles and what they can read

| Role | Public | Cluster | Laboratory | Department | Confidential |
|---|---|---|---|---|---|
| Director General (HQ) | all | all | all | all | all |
| Director General (Cluster) | all | own cluster | own cluster | own cluster | own cluster |
| Laboratory Director | all | own cluster | own lab | own lab | own lab |
| Department / Group Head | all | own cluster | own lab | own department | own department |
| Principal Investigator | all | own cluster | own lab | own department | **own projects only** |
| Scientist, Research Associate, Technical Staff | all | own cluster | own lab | own department | only a project they are cleared for |
| Division Head (HR, Finance, ...) | all | none | none | own division | own division |
| Division staff | all | none | none | own division | no, unless cleared |

Anything outside these cells needs a **grant** or an approved **access request**.
**Internal Audit** additionally sees the audit log of the whole institute (who did what; never document text).

### Sharing and administration

| Topic | Rule |
|---|---|
| Grant: who receives | A person (project collaborator), a department, a laboratory or a cluster |
| Grant: limits | One project or all shareable content; maximum level; optional expiry; revoke any time |
| Grant: who creates | Owning Department Head, its Laboratory Director, its Cluster DG, or HQ. A PI may add collaborators to their own project (Department level only) |
| Access request | Goes to the owning Department Head; management above can also decide. (Letting the PI decide requests about their project is still to be built) |
| Creating units and people | HQ creates clusters; Cluster DG creates labs and lab directors; Lab Director creates departments and heads; Department Head creates staff, projects and PIs; PI manages project members |

---

## 4. Feeding an organisation's own data

- **Empty documents:** one confirmed action (Headquarters only) deletes all documents, their search data and chats,
  keeping the organisation and users.
- **Empty everything:** additionally removes the organisation, users (except Headquarters), projects and grants.
- **Bulk import (Phase 2):** an organisation file plus a folder of documents with a list of labels. NIART itself is
  loaded this way.

## 4a. Offline updates

The offline PC already has the installers, Python packages, models and Node packages. Updates travel as a **code zip
only**, so no new Python or Node packages are added, and an update script applies new code over the existing folder
without touching `.env`, `.venv`, `offline_files` or `node_modules`.

## 4b. Technical changes

| Area | Change |
|---|---|
| Hierarchy | One flexible **tree of units** (headquarters, cluster, laboratory) with departments as leaves; headquarters divisions are departments under headquarters. Adding another layer later needs no redesign |
| Roles | The director role heads any unit (cluster or laboratory); editable job titles (Scientist, Research Associate, ...); project teams with Principal Investigators |
| Levels | Two new levels, Cluster and Laboratory |
| Permission engine | `policy.py` works on the chain of parent units. Project-limited scopes already exist and carry the PI rule |
| Grants, requests | Receiver can be any unit or a person |
| Speed | With 115 stores a cache of vectors and labels (never text) is needed. Without it I estimate several seconds of search per question |
| Existing demo | The Meridian demo (3 labs) is replaced by NIART |

## 4c. Names are data

The institution's name, the words for each layer, role titles, level and flag names, and every unit, department,
project and person are editable in the app. Nothing about NIART is written into the screens.

## 5. Smarter, friendlier chat

- **Everyday talk handled instantly, without searching documents:** hello, thank you, goodbye, help, "what can you do",
  "what am I allowed to see". Replies use the person's name and role.
- **Better answers:** direct answer first, then key points and figures with sources; formatted text; suggested
  follow-up questions; asks which project you mean when the question is ambiguous.
- **General questions** ("what is a perovskite?"): answered from the model's own knowledge, clearly labelled
  *"General knowledge, not from NIART documents"*, and only when no document matches, readable or restricted.
- **Model quality:** on a PC without a graphics card, richer answers take longer (the small model writes roughly 9 words
  per second). A PC with a graphics card allows a larger, noticeably better model.

## 6. Interface

- **Professional look:** calm institutional colours, consistent spacing and type, fewer decorative effects.
- **Responsive on any size:** menu becomes a slide-out drawer on small windows, an icon rail on medium ones and a full
  sidebar on large ones; tables turn into cards when narrow; very large screens get extra panels instead of empty space.
- **Alive, not empty:** interactive **organisation explorer** (headquarters down to projects), role-based dashboard with
  activity charts and pending actions, search everything (Ctrl+K), loading skeletons, helpful empty states.
- **Checked** with screenshots at phone, tablet, laptop, full-HD and 2K widths.
- *Note:* the desktop app does not run on phones. If phone use is needed, the server can also offer the same screens as a
  web page on the office network.

## 7. Project data

| Part | Content | Approximate size |
|---|---|---|
| Every department | 1 project: public summary, technical report, confidential budget / IP note | about 320 documents |
| 14 showcase departments (2 per cluster) | 2 more projects each: proposal, progress report, results with tables, review minutes, procurement, patent or publication draft | about 170 documents |
| Management | Cluster and laboratory-level documents, division policies | about 60 documents |

Each project gets its own written facts (objectives, methods, equipment, results, budget, risks, people), and all its
documents are generated from them so figures agree with each other. Everything is fictional. Every confidential fact is
recorded, so tests can prove it never reaches the wrong person. Loading this on a PC without a GPU takes about an hour;
a database export can be shipped so the office PC restores it in minutes.

## 8. Testing

- Permission tests for every role at every level, including grants to a person, department, lab and cluster.
- Leak test over all recorded secrets and a sample of users from every layer; must be zero.
- Question script (per role) with a report, plus small-talk, general-knowledge and trick-question cases.
- Screen-size checks for the interface.

## 9. Order of work

| Phase | Work | You can demo afterwards | Size |
|---|---|---|---|
| 1 | Hierarchy, levels, roles, grants (backend) with tests | New rules through the test suite | Large |
| 2 | NIART structure and users loaded; search cache | Sign in as any role of NIART | Medium |
| 3 | Chat: small talk, better answers | A friendlier assistant | Medium |
| 4 | Interface redesign, organisation explorer, responsive | The new look | Large |
| 5 | Project documents and test cases | Realistic, thorough questions | Largest |
| 6 | Leak evaluation, offline package, documents updated | Ready for the office PC | Medium |

## 10. Decisions (agreed)

| Question | Decision |
|---|---|
| Privacy levels | Institute-wide, Cluster, Laboratory, Department, Confidential; flags "Department restricted" and "Share with project partners" |
| Management chain | Cluster Director Generals and Laboratory Directors read everything below them |
| Headquarters divisions | Kept: managed like departments, own private store, publish institute-wide policies, no automatic access to research; Internal Audit sees the activity log |
| Principal Investigator | A role on a project; reads confidential content of that project |
| General questions and greetings | Greetings and help answered instantly; general knowledge clearly labelled |
| Offline | Updates by code zip only; no new packages |
