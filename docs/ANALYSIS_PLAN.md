# Plan: the Excel analytics modules inside HRAG (all six)

Status: **built** (11 December 2026) for files picked from the PC and for stored files the person may download.
Not built: pattern (regex)
cleaning rules, dashboard filters, files beyond 100,000 rows.

The source is the "Unified Data Analytics" Excel/VBA workbook. VBA runs only inside Excel, so its rules are rewritten in
Python on the HRAG server, with a new **Analyse** screen in the client. All figures are computed by code, never by the
AI model. No new Python or npm packages (the office PC is offline).

## Choices to confirm before phase 1

1. **Where files come from:** both (a) files already in HRAG and (b) a file picked from the PC that is analysed and
   **not stored**. (b) matters: adding a large table to the library cuts and embeds every row, which is very slow.
2. **Who may analyse a library file:** only someone who may read all of it (the same rule as download). A "view only"
   file can be analysed on screen, but nothing can be exported from it by people who may not download it.
3. **Where it lives:** its own screen. Asking in chat ("compare these two files") comes later.

## Phases

Each phase ends with something usable, with tests.

| # | Phase | Excel modules | What the person gets | Rough working time |
|---|---|---|---|---|
| 1 | Load | QDAS (load, structure) | Pick a CSV or XLSX file, see detected column types and roles, change them, preview rows | 1-2 h |
| 2 | Validate and clean | TDIQT | Quality score, missing values, type errors, duplicates, outliers; editable rules; before/after; change log; download | 1.5-2.5 h |
| 3 | Compare | ECVS | Two files by key columns or row by row; added, deleted and changed rows in colour | 1-1.5 h |
| 4 | Analyse and dashboard | QDAS (analysis), MRAD | Summary figures, categories, trends, anomalies, correlations, charts with a choice of type, filters | 2.5-3.5 h |
| 5 | Search and export | IEDSP | Up to three conditions (and/or), results, export | 1 h |
| 6 | Report and delivery | AETRG | One report with the figures and charts, saved as PDF; guides, update file, installer | 1-1.5 h |

Total about **8-12 hours** of working time and **4-6 million tokens**. Both are rough guesses and could be off by half.
Suggested split: three sessions (phases 1-2, 3-4, 5-6), each starting from this file.

## How it is built

- `backend/app/analytics/`: `table.py` (read CSV/XLSX into typed columns), `profile.py`, `clean.py`, `compare.py`,
  `analyse.py`, `search.py`; `backend/app/routers/analytics.py`. Pure functions with no database where possible.
- XLSX is read with the standard library (as `office.py` does, but keeping all rows and raw values). Old `.xls` files
  are not read: save them as `.xlsx`.
- Client: `views/Analyse.tsx`. Charts extend `components/ResultChart.tsx` (add area, doughnut, horizontal bar,
  histogram, correlation grid). The report is a printable screen saved with "Print to PDF".
- Nothing is kept on the server between requests. A file from the PC is sent with each request and dropped after it.
- Limits: upload limit as today (`HRAG_MAX_UPLOAD_MB`, 25 MB). A row limit is set after measuring on this laptop.

## Security

- Library files: the permission check runs on every request, before the file is read. No partial analysis: rows cannot
  be hidden safely, so a file with any restricted passage is refused.
- Exports neutralise cells starting with `=`, `+`, `-` or `@` (formula injection), keeping real numbers.
- The activity log records who analysed or exported which library file, never its contents.
- Saving a cleaned copy back into HRAG (later) must keep the source's level, "department restricted" flag and project.

## What will differ from Excel

Slicers and PivotCharts become filter lists and HRAG charts. Files beyond the row limit (Excel used Power Query for
millions of rows) are not covered in the first version.

## Checking the results

Run the same file through the workbook and through HRAG and compare: quality score, cleaning changes, differences found,
summary figures. Tests use small invented files only; no real datasets go into the repository.
