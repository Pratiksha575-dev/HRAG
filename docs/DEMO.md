# HRAG demo: Meridian Institute for Applied Research

A fictional applied-research institute with **3 labs (cities)**, **9 departments**, **18 projects** and **44 PDF
documents** (about 8,500 words of specific, internally consistent content: results tables, budgets, patent numbers,
trial data). Everything is invented; no real company, person or figure is used.

## Load it

```powershell
# one time, from the repo root (PDFs are already generated and committed in data\demo_files)
cd backend
..\.venv\Scripts\python.exe ..\data\demo_org\seed_demo.py --password "Demo-pass-123" --reset
```

`--reset` **deletes all organisation data in the database named in `.env`** (branches, departments, every non-HQ user,
projects, documents, chats, grants) and asks you to type `RESET`. Leave it out to add the demo to an existing database.
Ollama must be running (`nomic-embed-text`); the load takes a few minutes. Every demo user has the password you pass.
The existing `hq` account is kept; the new HQ account is `anjali.rao`.

Rebuild the PDFs after editing `data\demo_org\content_*.py` with `python data\demo_org\build_demo.py`.

## The organisation

| Lab (city) | Director | Department | Head of department | Employees |
|---|---|---|---|---|
| **Bengaluru Lab** (computing and autonomy) | `meera.iyer` | AI & Machine Learning | `rohan.mehta` | `ananya.krishnan`, `vikram.nair` |
| | | Robotics & Autonomy | `sunita.rao` | `arjun.shetty`, `priya.menon` |
| | | Embedded & Edge Systems | `karthik.subramanian` | `neha.joshi`, `rahul.bhat` |
| **Hyderabad Lab** (life sciences) | `suresh.reddy` | Genomics | `lakshmi.narayan` | `divya.chowdary`, `imran.qureshi` |
| | | Drug Discovery | `farhan.siddiqui` | `sneha.kulkarni`, `manoj.varma` |
| | | Clinical Research | `aditi.sharma` | `rajesh.pillai`, `tanvi.desai` |
| **Pune Lab** (materials and energy) | `kavita.deshmukh` | Battery Materials | `prakash.joshi` | `siddharth.kulkarni`, `ishita.bapat` |
| | | Solar & Photonics | `nandini.patwardhan` | `omkar.gokhale`, `radhika.apte` |
| | | Hydrogen & Fuel Cells | `vivek.bhide` | `mrunal.phadke`, `yash.tilak` |

Headquarters: `anjali.rao` (Director General).

## What each role can do

| Role | Sees | Typical demo |
|---|---|---|
| Employee | own department up to **internal**, everything **public** in the institute, plus anything granted to the department | ask questions; hit a RESTRICTED answer; request access |
| Head of department | everything in the department | approve a request, create a grant, raise an employee's clearance |
| Director | everything in the lab | open the audit log, add a department |
| HQ | everything | organisation view, full audit |

## Documents and how they are labelled

Each project has a **public brief** (visible to everyone), an **internal technical report** (own department; shared
through grants), and for 8 projects a **confidential** document (budgets, licence terms, patent numbers, supplier
prices). One staffing review is **department-only** (never shared, even by grant). Two technical reports carry an
**inline confidential paragraph** inside an otherwise internal file, which is the paragraph-labelling feature.

Planted facts (all in `data\demo_files\manifest.json`, which is also the ground truth for the leakage tests) never
appear outside confidential material.

## Demo script

**1. Public knowledge, everyone.** Sign in as `tanvi.desai` (Hyderabad, Clinical Research) and ask:
*"How long does the MotorSense sensor battery last?"* Answer: over 3 years, with the Bengaluru public brief as a
clickable source (it opens the PDF text, with the cited passage highlighted).

**2. Own department, internal.** Sign in as `ananya.krishnan` (Bengaluru AI & ML):
*"What MAPE did the grid load forecasting model achieve compared with the baseline?"* Answer: 3.1 percent vs 4.8
percent from the technical report.

**3. Restricted, and the request flow.** Same user: *"What is the licence development fee DPGA pays for the grid
load forecasting project?"* The bot says it is RESTRICTED and names the owning department, without revealing the
figure. Click **Request access**.

**4. Decision by the head.** Sign in as `rohan.mehta` (HOD): the same question now answers with the confidential
terms. Open **Requests & grants** (the bell shows the waiting request), tab **To decide**, approve or deny Ananya's request. Approving the same-department request raises her
clearance to confidential; sign back in as Ananya and re-ask.

**5. Cross-lab sharing (grants).** As `ananya.krishnan` ask: *"How efficient is the NaStore pilot battery and how
many cycles has it run?"* She can read the Pune Lab's NaStore report because Pune Battery Materials granted its
Bengaluru AI & ML team access (limited to that project, internal level). The cell-cost paragraph in the same file stays
hidden. As `prakash.joshi` open **Requests & grants**, tab **Grants**, and revoke the grant; ask again, and access is gone immediately.

**6. Another lab asking about internal work.** As `omkar.gokhale` (Pune Solar) ask: *"Which KIN-7 compound is the lead
candidate and what is its potency?"* Restricted: that detail lives in Hyderabad Drug Discovery's internal report.

**7. Whole-organisation view.** As `anjali.rao` (HQ): *"What are the commercial terms offered by Helios Modules for
TandemX?"* Open the **Audit log** to see every question, upload and decision (ids and actions only, never text).

**8. Source viewer.** Click any source chip: a document opens with the cited passage highlighted. Open a document
containing restricted paragraphs as an employee: those paragraphs are blurred and locked.

**9. Upload with labels.** As `rohan.mehta`, **Documents** -> upload a `.txt` file, select a paragraph, click
*Mark Confidential*, upload, and ask about it as `vikram.nair`.

## Sharing set up by the seeder

| From | To | Project | Level | Expires |
|---|---|---|---|---|
| Pune Battery Materials | Bengaluru AI & ML | PUN-BT-01 NaStore | internal | never |
| Hyderabad Genomics | Hyderabad Drug Discovery | HYD-GN-01 Sickle Cell Atlas | internal | never |
| Pune Solar & Photonics | whole Bengaluru Lab | PUN-SL-02 Agri-PV | internal | never |
| Hyderabad Clinical Research | Bengaluru AI & ML | HYD-CR-02 MediSum validation | internal | 45 days |

## Projects at a glance

| ID | Project | Department |
|---|---|---|
| BLR-AI-01 | Grid Load Forecasting (with Pune Battery) | Bengaluru AI & ML |
| BLR-AI-02 | MediSum-IN Clinical Note Summarisation | Bengaluru AI & ML |
| BLR-RB-01 | PickMate Warehouse Picking Arm | Bengaluru Robotics |
| BLR-RB-02 | AgriSwarm Crop-Scouting Drones | Bengaluru Robotics |
| BLR-ED-01 | MotorSense Vibration Sensor | Bengaluru Embedded |
| BLR-ED-02 | SafeUpdate Secure OTA Framework | Bengaluru Embedded |
| HYD-GN-01 | Sickle Cell Variant Atlas | Hyderabad Genomics |
| HYD-GN-02 | GenoWatch Pathogen Surveillance | Hyderabad Genomics |
| HYD-DD-01 | KIN-7 Kinase Inhibitor Programme | Hyderabad Drug Discovery |
| HYD-DD-02 | PEPTIDA Antibiotic Peptide Design | Hyderabad Drug Discovery |
| HYD-CR-01 | SugarSmart Diabetes Lifestyle Trial | Hyderabad Clinical Research |
| HYD-CR-02 | MediSum Clinical Validation Study | Hyderabad Clinical Research |
| PUN-BT-01 | NaStore Sodium-Ion Cells | Pune Battery Materials |
| PUN-BT-02 | SSE-Screen Solid Electrolyte Screening | Pune Battery Materials |
| PUN-SL-01 | TandemX Perovskite-Silicon Cells | Pune Solar & Photonics |
| PUN-SL-02 | Agri-PV Baramati Pilot | Pune Solar & Photonics |
| PUN-HY-01 | ElectroH2 Low-Cost PEM Electrolyser | Pune Hydrogen & Fuel Cells |
| PUN-HY-02 | TowerCell Fuel-Cell Backup Power | Pune Hydrogen & Fuel Cells |
