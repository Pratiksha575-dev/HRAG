# HRAG manual test: logins and what to check

About 30 to 40 minutes. Use your own NIART data. All NIART accounts use the password you chose when you loaded it.
Forgotten it? From the `backend` folder: `..\.venv\Scripts\python.exe -m app.cli reset-password --username <name>`.

## Start

1. Ollama running (llama icon near the clock). PostgreSQL running.
2. Double-click `start_backend.bat` and keep the window open.
3. Double-click `start_frontend.bat`. Server address: `http://localhost:8000`.

Answers from the model take about 15 to 45 seconds on a PC without a graphics card.

**Before M04:** `sci.cai.ml` may still hold Confidential clearance from an earlier approved request. Sign in as
`head.cai.ml`, open Administration > People and set the clearance of `sci.cai.ml` back to normal, or M05 will answer
instead of showing RESTRICTED.

## Who is who

| Sign-in name | Who |
|---|---|
| `admin` | Headquarters (sees everything) |
| `dg.computing`, `dg.energy` | Cluster Director General |
| `dir.cai`, `dir.esrl` | Laboratory Director |
| `head.cai.dl` | Head, Deep Learning (called DL below) |
| `head.esrl.fuelcell` | Head, Fuel Cell |
| `head.cai.ml`, `sci.cai.ml`, `pi.cai.vision` | ML head, ML scientist, Vision Principal Investigator |
| `sci.cai.dl`, `sci.esrl.battery`, `head.hr` | DL scientist, Battery scientist, HR division head |

## Checks

Mark each one Pass or Fail. Steps marked (changes data) leave something behind in your database.

| ID | Sign in as | Do this | You should see |
|---|---|---|---|
| M01 | (sign-in screen) | Look at the left panel | "Shared knowledge, protected boundaries." and four points |
| M02 | `sci.cai.ml` | Type a wrong password, then the right one | Refused, then Home opens |
| M03 | `sci.cai.ml` | Chat: `hello`, then `what can I see?` | Instant friendly replies from VYOMA |
| M04 | `head.cai.ml` | `What is the licence development fee and patent number for the grid load forecasting project?` | An answer with sources |
| M05 | `sci.cai.ml` | Ask the same question | RESTRICTED, naming the department, with Request access. No figures |
| M06 | `sci.esrl.battery` | Ask the same question | No figures; restricted or not found |
| M07 | `sci.cai.ml` | Press Request access on M05 (changes data) | "Request sent" |
| M08 | `head.cai.ml` | Open Requests & grants (bell shows a number), tab To decide, approve (changes data) | The request is decided |
| M09 | `sci.cai.ml` | Ask the M04 question again | Now answered |
| M10 | `head.cai.ml` | Administration > People: set the clearance of `sci.cai.ml` back to normal, because approving a request from your own department raises it (changes data) | `sci.cai.ml` is restricted again |
| M11 | `head.cai.dl` | Documents tab | Files folded under projects; "Not part of a project" last |
| M12 | `head.cai.dl` | Open the MotorSense folder | Own files, plus "Shared with you by others" with the Fuel Cell file |
| M13 | `head.cai.dl` | Click the Fuel Cell file | It opens |
| M14 | `head.cai.dl` | Chat: `list the documents shared with me` | Instant list grouped by project; numbers open the files |
| M15 | `head.cai.dl` | `list the documents shared by fuelcell for motorsense vibration sensor project` | Only the Fuel Cell file of MotorSense |
| M16 | `head.cai.dl` | `what is the motorsense vibration sensor project about?` | Answer with sources; a Fuel Cell file is among them |
| M17 | `head.cai.dl` | Type `explain in detail` | A longer answer on the same project |
| M18 | `head.cai.vision` | `What is the pilot fee and target selling price per cell for PickMate?` | Answered with source |
| M19 | `pi.cai.vision` | Open `CAI-CV-01_pilot_agreement_and_pricing` in Documents or from a source | Readable, but no download (view only) |
| M20 | `sci.cai.ml` | `What is the capital of France?` | A polite "I'm sorry, I couldn't find ..." |
| M21 | `head.cai.dl` | Requests & grants > Co-working: invite another department to a DL project (changes data) | Invitation is listed as waiting |
| M22 | that department's head | Open To decide and accept (changes data) | The project appears under their joint projects |
| M23 | `head.cai.dl` | End that co-working (changes data) | The other department loses access at once |
| M24 | `head.esrl.fuelcell` | Requests & grants > Grants: revoke the MotorSense grant to DL, then M14 as `head.cai.dl`, then grant it again (changes data) | The file disappears from the list, then returns |
| M25 | `head.cai.ml` | Documents: upload a small text file under a project (changes data) | It appears in that project's folder; delete it afterwards |
| M26 | `head.cai.ml` | Administration: ask for a new account (changes data) | Request waits for headquarters |
| M27 | `admin` | Approve it, give a temporary password; sign in as the new person (changes data) | Must choose a new password first |
| M28 | `admin` | Explorer: choose a cluster, a laboratory, then a department. Then Search (Ctrl+K) | A row of clusters, a list of laboratories, department tiles and a side panel; search jumps to screens and units |
| M29 | `sci.cai.ml` | Look for Administration and Audit log | Not offered |
| M30 | `admin` | Audit log | Plain sentences describing what you just did |
| M31 | any | Dark theme, narrow window, Ctrl + / Ctrl - / Ctrl 0 | Layout stays usable; zoom works |
| M32 | any | Analyse: choose a CSV or XLSX file | Insights, charts and column types; changing a type or role redraws them |
| M33 | any | Check and clean, then Download Excel | Score before and after; the download holds the cleaned rows and the changes |
| M34 | any | Compare with an edited copy, matching by an ID column | Added, deleted and changed rows are right |
| M35 | any | Search with two conditions, then download | Only matching rows |
| M36 | any | Overview > Printable report > Print or save as PDF | A light-coloured PDF with figures and charts |

Do **not** press "Replace and import" or "empty data" under Administration > Settings: they erase your organisation.

## A note on your MotorSense upload

The Fuel Cell file `CAI-CV-01_pilot_agreement_and_pricing.pdf`, filed under MotorSense, talks about the PickMate pilot.
In M16 or a pricing question VYOMA may therefore quote PickMate prices. That follows from where the file was filed.
