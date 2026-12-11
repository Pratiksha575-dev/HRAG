HRAG - OFFICE UPDATE, 11 DECEMBER 2026
======================================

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
