# NIART: sign-in names

A hypothetical institute: every person here is invented. 7 research clusters, 28 laboratories, 107 research
departments, 8 headquarters divisions, 587 accounts.

## Load it

From the project folder. It **replaces** everything in the database named in `.env` except headquarters accounts
(you are asked to type `REPLACE`), then asks for the password every NIART account will get:

```powershell
cd backend; ..\.venv\Scripts\python.exe -m app.cli import-org ..\data\niart --replace
```

Loading takes about 1.5 minutes with Ollama running. It includes 44 documents in three laboratories; see
`NIART_TESTS.md` for what to try.

## Pattern

| Sign-in name | Who |
|---|---|
| `dg.niart` | Director General, headquarters |
| `dg.<cluster>` | Director General of a research cluster |
| `dir.<lab>` | Laboratory Director |
| `head.<lab>.<dept>` | Department Head |
| `pi.<lab>.<dept>` | Principal Investigator |
| `sci.` / `ra.` / `tech.<lab>.<dept>` | Scientist / Research Associate / Technical Staff |
| `head.<division>`, `staff.<division>` | Headquarters divisions |

## Headquarters

| Sign-in name | Name | Role |
|---|---|---|
| `dg.niart` | Dr. A. Sharma | Director General |
| `head.hr` | Aarav Agarwal | Division Head, Human Resources Division |
| `head.finance` | Divya Mukherjee | Division Head, Finance & Accounts Division |
| `head.planning` | Meera Agarwal | Division Head, Research Planning Division |
| `head.techtransfer` | Rashmi Mukherjee | Division Head, Technology Transfer Division |
| `head.procurement` | Tarun Agarwal | Division Head, Procurement & Infrastructure Division |
| `head.international` | Amit Mukherjee | Division Head, International Collaboration Division |
| `head.legal` | Harish Agarwal | Division Head, Legal & Compliance Division |
| `head.audit` | Neha Mukherjee | Division Head, Internal Audit Division |

## Clusters and laboratories

### Advanced Materials & Nanotechnology Cluster

`dg.materials` - Dr. Sachin Agarwal

| Laboratory | Director | Departments (`head.<lab>.<dept>`) |
|---|---|---|
| National Metallurgy Research Laboratory (NMRL) | `dir.nmrl` | `ferrous`, `nonferrous`, `alloy`, `testing` |
| Centre for Nanotechnology Research (CNR) | `dir.cnr` | `synthesis`, `electronics`, `coatings`, `characterisation` |
| Polymer & Composite Research Laboratory (PCRL) | `dir.pcrl` | `chemistry`, `composites`, `elastomer`, `processing` |
| Advanced Ceramics Research Centre (ACRC) | `dir.acrc` | `processing`, `functional`, `refractory` |

### Artificial Intelligence & Computational Sciences Cluster

`dg.computing` - Dr. Deepa Banerjee

| Laboratory | Director | Departments (`head.<lab>.<dept>`) |
|---|---|---|
| Centre for Artificial Intelligence (CAI) | `dir.cai` | `ml`, `dl`, `nlp`, `vision` |
| Cybersecurity Research Laboratory (CRL) | `dir.crl` | `network`, `crypto`, `forensics`, `infosec` |
| Robotics & Autonomous Systems Laboratory (RASL) | `dir.rasl` | `robotics`, `navigation`, `hri`, `embedded` |
| High Performance Computing Centre (HPCC) | `dir.hpcc` | `super`, `cloud`, `distributed`, `modelling` |

### Life Sciences & Biotechnology Cluster

`dg.lifesciences` - Dr. Deepak Joshi

| Laboratory | Director | Departments (`head.<lab>.<dept>`) |
|---|---|---|
| Molecular Biology Research Centre (MBRC) | `dir.mbrc` | `genetics`, `genomics`, `diagnostics`, `cell` |
| National Microbiology Research Laboratory (NMRL-Bio) | `dir.nmrlbio` | `bacteriology`, `virology`, `mycology`, `biotech` |
| Biomedical Research Institute (BRI) | `dir.bri` | `engineering`, `devices`, `diagnostics`, `tissue` |
| Biotechnology Development Centre (BDC) | `dir.bdc` | `industrial`, `agri`, `bioprocess` |

### Energy & Environmental Sciences Cluster

`dg.energy` - Dr. Rohit Kapoor

| Laboratory | Director | Departments (`head.<lab>.<dept>`) |
|---|---|---|
| Renewable Energy Research Centre (RERC) | `dir.rerc` | `solar`, `wind`, `bio`, `systems` |
| Energy Storage Research Laboratory (ESRL) | `dir.esrl` | `battery`, `fuelcell`, `hydrogen`, `materials` |
| Environmental Science Laboratory (ESL) | `dir.esl` | `air`, `water`, `climate`, `monitoring` |
| Sustainable Technologies Centre (STC) | `dir.stc` | `waste`, `carbon`, `circular` |

### Aerospace & Space Sciences Cluster

`dg.aerospace` - Dr. Chetan Krishnan

| Laboratory | Director | Departments (`head.<lab>.<dept>`) |
|---|---|---|
| Aeronautical Research Laboratory (ARL) | `dir.arl` | `aero`, `structures`, `flight`, `propulsion` |
| Space Technology Research Centre (STRC) | `dir.strc` | `satellite`, `spacecraft`, `instruments`, `comms` |
| Remote Sensing Research Institute (RSRI) | `dir.rsri` | `imaging`, `geospatial`, `observation`, `applications` |
| Astrophysics Research Centre (ARC) | `dir.arc` | `stellar`, `cosmology`, `observation` |

### Earth, Ocean & Atmospheric Sciences Cluster

`dg.earth` - Dr. Ravi Kulkarni

| Laboratory | Director | Departments (`head.<lab>.<dept>`) |
|---|---|---|
| National Oceanographic Research Laboratory (NORL) | `dir.norl` | `physical`, `chemical`, `marine`, `circulation` |
| Atmospheric Research Centre (ATRC) | `dir.atrc` | `meteorology`, `chemistry`, `climate`, `forecasting` |
| Geological Research Institute (GRI) | `dir.gri` | `minerals`, `geophysics`, `seismology`, `structure` |
| Water Resources Research Centre (WRRC) | `dir.wrrc` | `groundwater`, `hydrology`, `treatment`, `rivers` |

### Medical, Pharmaceutical & Health Sciences Cluster

`dg.health` - Dr. Rekha Reddy

| Laboratory | Director | Departments (`head.<lab>.<dept>`) |
|---|---|---|
| Pharmaceutical Research Institute (PRI) | `dir.pri` | `discovery`, `medchem`, `pharmacology`, `formulation` |
| Medical Diagnostics Research Centre (MDRC) | `dir.mdrc` | `molecular`, `pathology`, `imaging`, `instruments` |
| Public Health Research Laboratory (PHRL) | `dir.phrl` | `epidemiology`, `infectious`, `analytics`, `informatics` |
| Clinical Research & Innovation Centre (CRIC) | `dir.cric` | `trials`, `translational`, `evaluation` |
