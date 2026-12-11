HRAG - OFFICE UPDATE, 11 DECEMBER 2026
======================================

A PC WITH NO HRAG AT ALL (a fresh install): do not use this folder. Download the whole project and
follow INSTALL_GUIDE.txt in it.

IN THIS FOLDER
  HRAG_update_v4.bat    the whole update; it also builds the new app (.exe) and puts HRAG_model.bat
                        and HRAG_demo.bat into the HRAG folder
  HRAG_ai_setup.bat     Ollama and the AI models
  HRAG_compare_models.bat  asks every model the same questions, answers side by side
  GUIDE_2026-12-11.txt  what is new, and the update steps (read this one)
  GUIDE_2026-12-10.txt  models, DRDO descriptions and the demo

The AI models are NOT here: they are far too large for GitHub.

CARRY THE MODELS IN SMALL PARTS
On a PC with internet, name only the models you want. Open a Command Prompt in this folder:

  Trip 1 (about 12 GB)  HRAG_ai_setup.bat download qwen3.5:9b qwen3.5:4b
  Trip 2 (about 16 GB)  HRAG_ai_setup.bat download gpt-oss:20b

Each download also fetches the Ollama installer (2 GB) and needs about twice its size free on that PC.
Copy HRAG_ai_setup.bat and the folder HRAG_ai it makes to the drive. For trip 2 you may delete the earlier
models from HRAG_ai\ first, or start with a fresh copy of this folder. On the office PC run HRAG_ai_setup.bat
and answer i. It adds what is there and skips the rest.
The office PC keeps the models it already has (search, pictures, llama), so they need not be carried.

UPDATE (office PC)
  1. Close the backend window and every HRAG app.
  2. In PowerShell, in the HRAG folder:
       powershell -ExecutionPolicy Bypass -File scripts\backup_database.ps1
  3. Double-click HRAG_update_v4.bat. If it does not find HRAG, drag the HRAG folder onto it.
  4. Start start_backend.bat and install frontend\release\HRAG Client Setup 0.3.0.exe on each PC.

COMPARE THE MODELS (office PC, after the update and the models)
  1. Start Ollama. Run HRAG_demo.bat once first (from the HRAG folder): the ready-made questions are about
     its test documents. For your own documents, edit compare_questions.txt (made on the first run).
  2. Double-click HRAG_compare_models.bat. Choose the models, then sign in (headquarters, and one ordinary
     staff sign-in for the restricted question).
  3. It opens a page with every answer side by side and the time of each. It is saved in the compare_results
     folder of HRAG. Choose the model with no wrong figures, then the faster one, with HRAG_model.bat.
  It does not change .env, and removes the test conversations afterwards.

IF THE GRAPHICS CARD IS IN ANOTHER PC (no HRAG there)
HRAG, its database and the app stay on the SERVER PC. The GRAPHICS PC only runs Ollama and the models.
Both must be on the same network.

  GRAPHICS PC (nothing of HRAG needed: only HRAG_ai_setup.bat and the HRAG_ai folder)
    1. It needs ALL the models VYOMA uses, search and pictures too. On the internet PC:
         HRAG_ai_setup.bat download nomic-embed-text llama3.2 llava:7b qwen3.5:9b qwen3.5:4b
       (about 19 GB with Ollama; gpt-oss:20b can follow later).  Then run the bat there and answer i.
    2. Let it answer other PCs. PowerShell:
         [Environment]::SetEnvironmentVariable("OLLAMA_HOST", "0.0.0.0", "User")
       Quit Ollama (icon by the clock) and start it again.
    3. Open the port for the server PC only. PowerShell run as administrator, with the SERVER PC's address:
         New-NetFirewallRule -DisplayName "Ollama for HRAG" -Direction Inbound -Protocol TCP -LocalPort 11434 -RemoteAddress 192.168.1.10 -Action Allow
    4. Type ipconfig and note this PC's IPv4 address (ask IT to keep it fixed).

  SERVER PC (HRAG)
    1. Run the update as above. Models need not be installed here.
    2. Check the link, with the GRAPHICS PC's address (it should list the models):
         curl.exe http://192.168.1.20:11434/api/tags
    3. In .env add:   HRAG_OLLAMA_URL=http://192.168.1.20:11434
       and             HRAG_NUM_CTX=8192
                       HRAG_DETAIL_TOKENS=1200
    4. Restart start_backend.bat. HRAG_compare_models.bat finds the models on the graphics PC by itself.
    5. To choose a model, edit the line HRAG_CHAT_MODEL=... in .env (HRAG_model.bat only sees models
       installed on its own PC).

  Ollama has no password and the text of questions and passages crosses the network unencrypted. Keep the
  firewall rule limited to the server PC. If the graphics PC is off, VYOMA cannot answer or take uploads.
