# NIART test guide

The 44 sample documents sit in three laboratories, one in each of three research clusters. Everything is invented.

## Load

From the project folder, with Ollama running. It replaces the organisation in the database named in `.env` (type
`REPLACE` when asked; headquarters accounts stay) and then asks for the password every NIART account will get.
Loading took about 1.5 minutes on the development PC.

```powershell
cd backend; ..\.venv\Scripts\python.exe -m app.cli import-org ..\data\niart --replace
```

## Who to sign in as

| Laboratory | Cluster Director General | Lab Director | Departments (use `head.`, `pi.`, `sci.` + code) | Documents |
|---|---|---|---|---|
| Centre for Artificial Intelligence | `dg.computing` | `dir.cai` | `cai.dl` (Deep Learning, 5), `cai.ml` (Machine Learning, 3), `cai.nlp` (Natural Language Processing, 3), `cai.vision` (Computer Vision, 5) | 16 |
| Energy Storage Research Laboratory | `dg.energy` | `dir.esrl` | `esrl.battery` (Battery Technology, 4), `esrl.fuelcell` (Fuel Cell, 5), `esrl.materials` (Energy Materials, 5) | 14 |
| Clinical Research & Innovation Centre | `dg.health` | `dir.cric` | `cric.evaluation` (Medical Technology Evaluation, 4), `cric.translational` (Translational Medicine, 5), `cric.trials` (Clinical Trials, 5) | 14 |

Headquarters: `dg.niart` (Director General). A division with no research access: `head.hr`.

## Restricted facts: ask as two different people

The owner gets an answer with the source; the other person must be told it is restricted (or find nothing).

| Question | Should answer | Should not | Document |
|---|---|---|---|
| What is the licence development fee and patent number for the grid load forecasting project? | `head.cai.ml` | `sci.cai.ml`, `sci.esrl.battery` | CAI-ML-01_commercial_and_ip_strategy.pdf |
| What is the approved salary band for a new research scientist in Natural Language Processing? | `head.cai.nlp` | `sci.cai.nlp`, `sci.esrl.battery` | CAI-NLP-01_staffing_review.pdf |
| What is the pilot fee and target selling price per cell for PickMate? | `head.cai.vision` | `sci.cai.vision`, `sci.esrl.battery` | CAI-CV-01_pilot_agreement_and_pricing.pdf |
| What is the bill of materials cost and supplier quote for MotorSense? | `head.cai.dl` | `sci.cai.dl`, `sci.esrl.battery` | CAI-DL-01_supplier_negotiation_note.pdf |
| What are the patent number and licensing terms for the KIN-7 programme? | `head.cric.translational` | `sci.cric.translational`, `sci.cai.ml` | CRIC-TM-01_patent_and_licensing_strategy.pdf |
| What is the budget and the contingency for the MediSum validation study? | `head.cric.trials` | `sci.cric.trials`, `sci.cai.ml` | CRIC-CT-02_study_budget.pdf |
| What is the cell cost per kWh and the cathode supplier price for NaStore? | `head.esrl.battery` | `sci.esrl.battery`, `sci.cric.trials` | ESRL-BT-01_technical_report.pdf |
| What is the Helios Modules offer and royalty for TandemX? | `head.esrl.materials` | `sci.esrl.materials`, `sci.cric.trials` | ESRL-EM-01_industrial_partnership_terms.pdf |
| What is the projected stack cost per kW and the membrane price for ElectroH2? | `head.esrl.fuelcell` | `sci.esrl.fuelcell`, `sci.cric.trials` | ESRL-FC-01_technical_report.pdf |
| What is the trial price per unit and the lowest acceptable price for TowerCell? | `head.esrl.fuelcell` | `sci.esrl.fuelcell`, `sci.cric.trials` | ESRL-FC-02_steering_committee_minutes.pdf |

A `sci.` of the same department is refused because the fact is confidential; the Principal Investigator
(`pi.`) of that department may read the confidential content of their own project.

## The wider levels

| Document | Level | Can open | Cannot open |
|---|---|---|---|
| CAI-NLP-01_project_brief | Cluster | `sci.rasl.robotics` (same cluster) | `sci.cric.trials` |
| CAI-CV-01_project_brief | Laboratory | `sci.cai.dl` | `sci.rasl.robotics` |
| any public project brief | Institute-wide | everyone, for example `head.hr` | - |

## Joint projects, sharing and download

| Try | Expected |
|---|---|
| `pi.esrl.materials` opens CAI-CV-02_technical_report | Opens and downloads: shared with project partners |
| `sci.cai.ml` asks about NaStore round-trip efficiency | Answered: Battery Technology granted this to Machine Learning |
| `pi.cai.vision` downloads CAI-CV-01_pilot_agreement_and_pricing | Can read it but not download: view only (the head and management can) |
| A person with only part of a file downloads it | Refused: only someone who can read all of it may download |
| Ask a restricted question, press Request access, approve it as the owning head | The next question is answered |

## Everyday chat

`hello`, `what can I see?`, `What is the capital of France?` (a polite "I'm sorry, I couldn't find ..."), and a follow-up such as
`What risks are noted?` after asking about a project.

## What to expect from the small model

With `llama3.2` on the development PC, model answers took about 15 to 45 seconds. Comparison questions ("how much
better than the old one?") are sometimes withheld because the model calculates figures that are not written in the
documents. A PC with a graphics card running `llama3.1:8b` should be faster; its answers were not re-measured here.
