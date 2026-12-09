# DRDO structure in HRAG

DRDO as the organisation, its seven technology clusters and their 51 laboratories. Built from
the names DRDO publishes by `data/drdo/build_drdo.py` into `data/drdo/org.json`.

**What is not here, on purpose.** Departments, projects and people of the laboratories are not public, so none are
invented. Headquarters keeps the demonstration divisions and accounts so the application can be tried at once. Feed the
rest from CSV when you have it.

**Check the cluster of each laboratory** against your own records: it follows DRDO's published technology clusters as
far as the public pages show them. Correct anything in Administration > Structure, or in the CSV.

## Loading it

Check first (changes nothing), from `backend`:

```powershell
..\.venv\Scripts\python.exe -m app.cli import-org ..\data\drdo --check
..\.venv\Scripts\python.exe -m app.cli import-org ..\data\drdo --replace --require-change
```

or in the app: Administration > Settings > Import your organisation, choose the folder `data\drdo`.
`--replace` empties the current organisation and the audit log (headquarters accounts are kept) and asks you to type `REPLACE`.

## Feeding departments and people later

Add `departments.csv` and `people.csv` (and `projects.csv`, `teams.csv`, `grants.csv`, `documents.csv`) to a folder and
import it without `--replace`: it only adds what is missing. Columns are in `data/README_IMPORT.md`. The laboratory
keys to use in `departments.csv` (`unit` column) are the keys in `org.json` (for example `drdl`, `cair`, `nstl`).

## Sign-ins at headquarters

`dg.drdo` (headquarters, sees everything), and `head.<division>` / `staff.<division>` for the eight divisions, as in
`docs/NIART_LOGINS.md`. The first password is what you type at import time.

## Clusters and laboratories

| Cluster | Laboratory | Town |
|---|---|---|
| Aeronautical Systems Cluster | Aeronautical Development Establishment (ADE) | Bengaluru |
| Aeronautical Systems Cluster | Aerial Delivery Research & Development Establishment (ADRDE) | Agra |
| Aeronautical Systems Cluster | Aeronautical Test Range (ATR) | Chitradurga |
| Aeronautical Systems Cluster | Centre for Airborne Systems (CABS) | Bengaluru |
| Aeronautical Systems Cluster | Combat Aircraft Systems Development & Integration Centre (CASDIC) | Bengaluru |
| Aeronautical Systems Cluster | Centre for Military Airworthiness & Certification (CEMILAC) | Bengaluru |
| Aeronautical Systems Cluster | Gas Turbine Research Establishment (GTRE) | Bengaluru |
| Armament & Combat Engineering Systems Cluster | Armament Research & Development Establishment (ARDE) | Pune |
| Armament & Combat Engineering Systems Cluster | Combat Vehicles Research & Development Establishment (CVRDE) | Chennai |
| Armament & Combat Engineering Systems Cluster | High Energy Materials Research Laboratory (HEMRL) | Pune |
| Armament & Combat Engineering Systems Cluster | Proof & Experimental Establishment (PXE) | Balasore |
| Armament & Combat Engineering Systems Cluster | Research & Development Establishment (Engineers) (R&DE(E)) | Pune |
| Armament & Combat Engineering Systems Cluster | Terminal Ballistics Research Laboratory (TBRL) | Chandigarh |
| Armament & Combat Engineering Systems Cluster | Vehicles Research & Development Establishment (VRDE) | Ahmednagar |
| Armament & Combat Engineering Systems Cluster | Centre for Fire, Explosive & Environment Safety (CFEES) | Delhi |
| Armament & Combat Engineering Systems Cluster | Centre for High Energy Systems & Sciences (CHESS) | Hyderabad |
| Armament & Combat Engineering Systems Cluster | Defence Terrain Research Laboratory (DTRL) | Delhi |
| Electronics & Communication Systems Cluster | Defence Avionics Research Establishment (DARE) | Bengaluru |
| Electronics & Communication Systems Cluster | Defence Electronics Applications Laboratory (DEAL) | Dehradun |
| Electronics & Communication Systems Cluster | Defence Electronics Research Laboratory (DLRL) | Hyderabad |
| Electronics & Communication Systems Cluster | Instruments Research & Development Establishment (IRDE) | Dehradun |
| Electronics & Communication Systems Cluster | Laser Science & Technology Centre (LASTEC) | Delhi |
| Electronics & Communication Systems Cluster | Electronics & Radar Development Establishment (LRDE) | Bengaluru |
| Micro Electronic Devices, Computational Systems & Cyber Systems Cluster | Advanced Numerical Research & Analysis Group (ANURAG) | Hyderabad |
| Micro Electronic Devices, Computational Systems & Cyber Systems Cluster | Centre for Artificial Intelligence & Robotics (CAIR) | Bengaluru |
| Micro Electronic Devices, Computational Systems & Cyber Systems Cluster | Microwave Tube Research & Development Centre (MTRDC) | Bengaluru |
| Micro Electronic Devices, Computational Systems & Cyber Systems Cluster | Scientific Analysis Group (SAG) | Delhi |
| Micro Electronic Devices, Computational Systems & Cyber Systems Cluster | Society for Integrated Circuit Technology & Applied Research (SITAR) | Bengaluru |
| Micro Electronic Devices, Computational Systems & Cyber Systems Cluster | Solid State Physics Laboratory (SSPL) | Delhi |
| Micro Electronic Devices, Computational Systems & Cyber Systems Cluster | Joint Cipher Bureau (JCB) | Delhi |
| Missiles & Strategic Systems Cluster | Advanced Systems Laboratory (ASL) | Hyderabad |
| Missiles & Strategic Systems Cluster | Defence Research & Development Laboratory (DRDL) | Hyderabad |
| Missiles & Strategic Systems Cluster | Research Centre Imarat (RCI) | Hyderabad |
| Missiles & Strategic Systems Cluster | Integrated Test Range (ITR) | Balasore |
| Missiles & Strategic Systems Cluster | Programme Air Defence (PGAD) | Hyderabad |
| Naval Systems & Materials Cluster | Naval Physical & Oceanographic Laboratory (NPOL) | Kochi |
| Naval Systems & Materials Cluster | Naval Science & Technological Laboratory (NSTL) | Visakhapatnam |
| Naval Systems & Materials Cluster | Naval Materials Research Laboratory (NMRL) | Ambarnath |
| Naval Systems & Materials Cluster | Defence Metallurgical Research Laboratory (DMRL) | Hyderabad |
| Naval Systems & Materials Cluster | Defence Materials & Stores Research & Development Establishment (DMSRDE) | Kanpur |
| Naval Systems & Materials Cluster | Defence Laboratory, Jodhpur (DLJ) | Jodhpur |
| Life Sciences Cluster | Defence Food Research Laboratory (DFRL) | Mysuru |
| Life Sciences Cluster | Defence Institute of Bio-Energy Research (DIBER) | Haldwani |
| Life Sciences Cluster | Defence Institute of High Altitude Research (DIHAR) | Leh |
| Life Sciences Cluster | Defence Institute of Physiology & Allied Sciences (DIPAS) | Delhi |
| Life Sciences Cluster | Defence Institute of Psychological Research (DIPR) | Delhi |
| Life Sciences Cluster | Defence Research & Development Establishment (DRDE) | Gwalior |
| Life Sciences Cluster | Institute of Nuclear Medicine & Allied Sciences (INMAS) | Delhi |
| Life Sciences Cluster | Defence Research Laboratory (DRL) | Tezpur |
| Life Sciences Cluster | Defence Bioengineering & Electromedical Laboratory (DEBEL) | Bengaluru |
| Life Sciences Cluster | Snow & Avalanche Study Establishment (SASE) | Chandigarh |

## Test set (NMRL and DMRL)

Two laboratories carry a small invented TEST set so the application and the reading of Excel, PowerPoint and PDF files can
be tried: two departments each (`nmrl.coatings`, `nmrl.polymers`, `dmrl.alloys`, `dmrl.heat`), ten accounts
(`dir.nmrl`, `head.nmrl.coatings`, `staff.nmrl.coatings`, and so on), four projects (`NM-T1`, `NM-T2`, `DM-T1`, `DM-T2`)
and eight documents per the two projects `NM-T1` and `DM-T1`: a results workbook with a chart, a budget workbook with a
chart, a PDF test report with two graphs, and a PowerPoint deck (chart, table, flow diagram, speaker notes). Every file
says it is synthetic. Files: `data/drdo/docs/` and `documents.csv` (also in `HRAG_drdo_test_files.zip`; unzip it into
`data\drdo`). Rebuild them with `python data\drdo\build_test_docs.py` (developer PC: openpyxl, python-pptx, matplotlib).
Remove these departments, accounts and projects once real data is loaded.

Questions to try (signed in as `head.nmrl.coatings`): "Which coating had the highest adhesion after 120 days?", "What is
the total budget of the anti-fouling coating trial?", "In the review presentation, what are the steps of the test
process?", "What does Figure 1 in the test report show?". Sign-in password: the one given at import.
