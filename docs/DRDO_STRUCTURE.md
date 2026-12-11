# DRDO structure in HRAG

DRDO as the organisation, its seven technology clusters and their 49 laboratories. Built from
the names DRDO publishes by `data/drdo/build_drdo.py` into `data/drdo/org.json`.

**What is not here, on purpose.** Departments, projects and people of the laboratories are not public, so none are
invented. Feed them from CSV when you have them.

**Where this comes from.** Names, short forms and clusters follow the technology cluster pages on drdo.gov.in and
DRDO's list of establishments dated 20.08.2026; the one or two lines about each unit are our own summaries of DRDO's
pages, read on 10.12.2026. Check them against your own records: a laboratory's cluster can be corrected in
Administration > Structure.

**Years and extra lines.** Cluster descriptions follow DRDO's technology cluster pages. For DMRL's year and spin-offs
and ADE's year the source is DRDO's own notices and pages, and for NMRL's origin DRDO's history page. The other
founding years (GTRE, CEMILAC, ARDE, CVRDE, PXE, DLRL, IRDE, LRDE, DRDL, DFRL) come from Wikipedia, so check them
before relying on them. Where sources disagreed or none was found, no year is shown.

**Units with weaker evidence.** CHESS, DIBER, DIHAR and DRL are not on the current cluster pages (they are in the list of
establishments, and their cluster here is our best reading). The DFRL entry keeps the name in DRDO's list; one other DRDO
page calls it the Defence Institute of Biodefence Technology. DYSL-QT is shown at Pune; the list gives a Mumbai address.

**Updating an older load.** Importing this folder again (without `--replace`) renames and moves units to match, adds the
new ones and removes closed ones (ATR, DARE, LASTEC, ANURAG, DTRL, SITAR, JCB, PGAD) only where they hold nothing.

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

An import keeps the headquarters accounts that already exist, so sign in as before (for example `admin`).

## Clusters and laboratories

| Cluster (short form) | Laboratory (short form) | Town |
|---|---|---|
| Aeronautical Systems Cluster (Aero) | Aeronautical Development Establishment (ADE) | Bengaluru |
| Aeronautical Systems Cluster (Aero) | Aerial Delivery Research & Development Establishment (ADRDE) | Agra |
| Aeronautical Systems Cluster (Aero) | Centre for Airborne Systems (CABS) | Bengaluru |
| Aeronautical Systems Cluster (Aero) | Centre for Military Airworthiness & Certification (CEMILAC) | Bengaluru |
| Aeronautical Systems Cluster (Aero) | Gas Turbine Research Establishment (GTRE) | Bengaluru |
| Armament & Combat Engineering Systems Cluster (ACE) | Armament Research & Development Establishment (ARDE) | Pune |
| Armament & Combat Engineering Systems Cluster (ACE) | Combat Vehicles Research & Development Establishment (CVRDE) | Chennai |
| Armament & Combat Engineering Systems Cluster (ACE) | High Energy Materials Research Laboratory (HEMRL) | Pune |
| Armament & Combat Engineering Systems Cluster (ACE) | Proof & Experimental Establishment (PXE) | Balasore |
| Armament & Combat Engineering Systems Cluster (ACE) | Research & Development Establishment (Engineers) (R&DE(Engrs)) | Pune |
| Armament & Combat Engineering Systems Cluster (ACE) | Vehicles Research & Development Establishment (VRDE) | Ahilyanagar |
| Armament & Combat Engineering Systems Cluster (ACE) | Centre for Fire, Explosive & Environment Safety (CFEES) | Delhi |
| Armament & Combat Engineering Systems Cluster (ACE) | Centre for High Energy Systems & Sciences (CHESS) | Hyderabad |
| Electronics & Communication Systems Cluster (ECS) | Defence Electronics Applications Laboratory (DEAL) | Dehradun |
| Electronics & Communication Systems Cluster (ECS) | Defence Electronics Research Laboratory (DLRL) | Hyderabad |
| Electronics & Communication Systems Cluster (ECS) | Electronics & Radar Development Establishment (LRDE) | Bengaluru |
| Electronics & Communication Systems Cluster (ECS) | Instruments Research & Development Establishment (IRDE) | Dehradun |
| Electronics & Communication Systems Cluster (ECS) | Microwave Tube Research & Development Centre (MTRDC) | Bengaluru |
| Electronics & Communication Systems Cluster (ECS) | Combat Aircraft Systems Development & Integration Centre (CASDIC) | Bengaluru |
| Electronics & Communication Systems Cluster (ECS) | DRDO Young Scientist Laboratory - Cognitive Technologies (DYSL-CT) | Chennai |
| Micro Electronic Devices, Computational Systems & Cyber Security Cluster (MCC) | Centre for Artificial Intelligence & Robotics (CAIR) | Bengaluru |
| Micro Electronic Devices, Computational Systems & Cyber Security Cluster (MCC) | Institute for Systems Studies & Analyses (ISSA) | Delhi |
| Micro Electronic Devices, Computational Systems & Cyber Security Cluster (MCC) | Scientific Analysis Group (SAG) | Delhi |
| Micro Electronic Devices, Computational Systems & Cyber Security Cluster (MCC) | Solid State Physics Laboratory (SSPL) | Delhi |
| Micro Electronic Devices, Computational Systems & Cyber Security Cluster (MCC) | DRDO Young Scientist Laboratory - Artificial Intelligence (DYSL-AI) | Bengaluru |
| Micro Electronic Devices, Computational Systems & Cyber Security Cluster (MCC) | DRDO Young Scientist Laboratory - Quantum Technologies (DYSL-QT) | Pune |
| Missiles & Strategic Systems Cluster (MSS) | Advanced Systems Laboratory (ASL) | Hyderabad |
| Missiles & Strategic Systems Cluster (MSS) | Defence Research & Development Laboratory (DRDL) | Hyderabad |
| Missiles & Strategic Systems Cluster (MSS) | Research Centre Imarat (RCI) | Hyderabad |
| Missiles & Strategic Systems Cluster (MSS) | Integrated Test Range (ITR) | Balasore |
| Missiles & Strategic Systems Cluster (MSS) | Terminal Ballistics Research Laboratory (TBRL) | Chandigarh |
| Missiles & Strategic Systems Cluster (MSS) | DRDO Young Scientist Laboratory - Asymmetric Technologies (DYSL-AT) | Hyderabad |
| Naval Systems & Materials Cluster (NS&M) | Naval Physical & Oceanographic Laboratory (NPOL) | Kochi |
| Naval Systems & Materials Cluster (NS&M) | Naval Science & Technological Laboratory (NSTL) | Visakhapatnam |
| Naval Systems & Materials Cluster (NS&M) | Naval Materials Research Laboratory (NMRL) | Ambarnath |
| Naval Systems & Materials Cluster (NS&M) | Defence Metallurgical Research Laboratory (DMRL) | Hyderabad |
| Naval Systems & Materials Cluster (NS&M) | Defence Materials & Stores Research & Development Establishment (DMSRDE) | Kanpur |
| Naval Systems & Materials Cluster (NS&M) | Defence Laboratory, Jodhpur (DLJ) | Jodhpur |
| Naval Systems & Materials Cluster (NS&M) | DRDO Young Scientist Laboratory - Smart Materials (DYSL-SM) | Hyderabad |
| Soldier Support Systems Cluster (SSS) | Defence Bioengineering & Electromedical Laboratory (DEBEL) | Bengaluru |
| Soldier Support Systems Cluster (SSS) | Defence Institute of Physiology & Allied Sciences (DIPAS) | Delhi |
| Soldier Support Systems Cluster (SSS) | Defence Institute of Psychological Research (DIPR) | Delhi |
| Soldier Support Systems Cluster (SSS) | Defence Research & Development Establishment (DRDE) | Gwalior |
| Soldier Support Systems Cluster (SSS) | Institute of Nuclear Medicine & Allied Sciences (INMAS) | Delhi |
| Soldier Support Systems Cluster (SSS) | Defence Geoinformatics Research Establishment (DGRE) | Chandigarh |
| Soldier Support Systems Cluster (SSS) | Defence Food Research Laboratory (DFRL) | Mysuru |
| Soldier Support Systems Cluster (SSS) | Defence Institute of Bio-Energy Research (DIBER) | Haldwani |
| Soldier Support Systems Cluster (SSS) | Defence Institute of High Altitude Research (DIHAR) | Leh |
| Soldier Support Systems Cluster (SSS) | Defence Research Laboratory (DRL) | Tezpur |
