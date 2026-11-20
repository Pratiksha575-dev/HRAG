# HRAG large-scale test dataset (World Bank project documents)

> The default demo data is the curated Meridian Institute organisation in `demo_org\` (see `..\docs\DEMO.md`).
> This World Bank pipeline is kept as an optional large corpus for scale and latency tests.

Turns a public corpus into the organisation's shape (5 branches x 7 departments x ~5 projects) with
**synthetic** confidentiality labels and a ground-truth file for the leakage tests.

## What needs the internet (one time)
Only the two fetch steps. Everything after them works offline.

| Step | Script | Download | Source |
|---|---|---|---|
| 1 | `fetch_metadata.py` | ~28 MB of JSON pages (22,729 projects) | World Bank Projects API, `search.worldbank.org/api/v2/projects` |
| 2 | `download_documents.py` | `wb_project_documents.jsonl.gz`, 402,405,732 bytes | Hugging Face `lukesjordan/worldbank-project-documents` |

Both write to `data/raw/` (git-ignored) and are resumable. The big file is untrusted data: it is only ever
stream-read as gzip + JSON lines, never executed or unpacked.

## Run order (PowerShell, repo root, venv active)
```
python data\fetch_metadata.py          # online, once
python data\download_documents.py      # online, once
python data\analyze_documents.py       # optional report: how usable is the corpus
python data\build_dataset.py           # offline, ~30 s -> data\processed\
cd backend
python ..\data\seed.py --password "YOUR-DEMO-PASSWORD"     # needs Ollama; ~30 min for the full set
```
`seed.py` writes to whatever database `.env` / `HRAG_DATABASE_URL` points at (it prints the database NAME first).
`--password` is only used to create the demo org (`seed-demo`) if it does not exist yet. The seeder is idempotent.
It creates projects through `projects_service` and ingests documents through `ingest.ingest_document`, acting as
each department's HOD, i.e. through exactly the code path the API uses.

## What the real metadata looked like (checked before choosing the mapping)
* The Hugging Face dataset has only `project_id`, `document_text`, `document_type` (APPROVAL / REVIEW): **no region
  or sector**. Both come from the World Bank API.
* 22,729 project records, but only 22,570 unique ids (159 duplicates, dropped).
* **Regions: 10 distinct values, not 5.** Africa is split into `Africa`, `Eastern and Southern Africa`, `Western and
  Central Africa` (merged into one branch), there is a 6th region `Middle East and North Africa` (1,613 projects,
  **dropped** because 5 branches are locked), `Other` (124) and 2,847 projects with **no region** (dropped).
* **Sectors:** 11 current major sectors plus 11 `(Historic)` ones. 4,669 projects have no mappable major sector
  (e.g. only `Public Administration`, the largest sector, or none at all) and are dropped. The 7 departments map to
  Health, Education, Energy and Extractives, Transportation, Water/Sanitation/Waste, Agriculture/Fishing/Forestry,
  Financial Sector; historic electric power, oil & gas and mining fold into Energy, historic health into Health.
  Projects often have several major sectors: the first mapped one owns the project, the others become
  participant departments (inside the same branch).
* Result: **13,317 mappable projects**, 10,605 of the 15,710 documents belong to them, 9,655 are usable (English,
  2k-400k chars after cleaning). Every one of the 35 cells has at least 77 candidate projects.
* Documents are OCR-ish: mojibake, page numbers, French/Arabic/Spanish texts, tiny stubs. `text_clean.py` repairs
  what it safely can and keeps English documents only. Median usable document: ~43k chars, ~54 paragraphs.

## What `build_dataset.py` does
* Picks 5 projects per cell deterministically (seeded hash order; prefers projects with at least 2 usable documents),
  up to 3 documents each, truncated to 30,000 chars at a paragraph boundary (`--per-cell`, `--docs-per-project`,
  `--max-chars`, `--seed`).
* **Labels are synthetic** (real WB documents are public). Per document: ~35% public / 50% internal / 15%
  confidential default, ~10% dept-only. Inside non-confidential documents, paragraphs about budget, procurement,
  risk and personal contacts are wrapped in `[[CONFIDENTIAL]]` (contacts also `[[DEPT-ONLY]]`), at most 30% of a
  document; "objective / background" paragraphs may be `[[PUBLIC]]`.
* **Synthetic annexes** (clearly bannered "SYNTHETIC DOCUMENT ... not a World Bank publication") for ~65% of
  projects: internal, confidential or dept-only, planting a unique reserve price, supplier and canary code.
* ~10% of projects get a **synthetic** participant department in another branch (WB projects have one region), to
  exercise cross-branch projects.
* `ground_truth.json`: every labelled paragraph (category, level, shareable, hash, probe text, numbers; `ambiguous`
  when identical text occurs elsewhere in the doc) and every planted secret (strings to look for, owning
  dept / project, the questions that should reach it). The labeller verifies its labels against the real chunker.

## Swapping in another corpus (e.g. NASA NTRS)
Write `loaders/<name>.py` with a `DatasetLoader` subclass (`projects()` yielding `ProjectRecord`s already mapped to
branch/department names, `documents(ids)` streaming `DocRecord`s) and register it in `loaders/__init__.py`;
use `--loader <name>`. Nothing else changes.
