@echo off
rem ============================================================================
rem  HRAG model comparison: asks the SAME questions to each AI model and writes
rem  the answers side by side (compare_results\compare_<time>.html and .csv in
rem  the HRAG folder).
rem
rem  Double-click. Ollama must be running. Nothing in .env is changed and your own
rem  server may stay running: a second, temporary server is started per model.
rem  The questions are in compare_questions.txt in the HRAG folder (made on the
rem  first run; edit it to ask your own).
rem  Drag the HRAG folder onto this file if it is not found by itself.
rem ============================================================================
setlocal
set "SELF=%~f0"
set "PROJ="
for %%P in ("%~1" "%~dp0." "%~dp0.." "C:\HRAG\HRAG_project" "C:\Projects\HRAG_project") do (
    if not defined PROJ if not "%%~P"=="" if exist "%%~fP\backend\app\main.py" if exist "%%~fP\.venv\Scripts\python.exe" set "PROJ=%%~fP"
)
if not defined PROJ (
    echo HRAG folder not found. Drag the HRAG folder onto this file.
    pause
    exit /b 1
)
"%PROJ%\.venv\Scripts\python.exe" -c "import sys;p=sys.argv[1];s=open(p,encoding='utf-8').read();exec(compile(s.split('\n#PY#\n',1)[1],p,'exec'))" "%SELF%" "%PROJ%"
set "rc=%errorlevel%"
if not defined HRAG_NOPAUSE pause
exit /b %rc%
#PY#
import csv, datetime, getpass, html, json, os, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

PROJ = Path(sys.argv[2])
PORT = int(os.environ.get("HRAG_COMPARE_PORT", "8799"))
BASE = f"http://127.0.0.1:{PORT}"
NOT_FOR_CHAT = ("embed", "llava", "minilm", "bge")

# For the DRDO test documents that HRAG_demo.bat loads. "employee:" is asked with the second sign-in.
QUESTIONS = """\
# One question per line:   question || what a right answer holds
# Start a line with "employee:" to ask it as the second (ordinary staff) sign-in.
what does DMRL do? || metals, alloys, titanium; set up in 1963
What is the loss % of each coating? || A-100 14, B-200 8, C-300 26
What is the difference in loss % of coating A-100 and C-300? || 12 points (14 against 26)
Which coating degraded the fastest? || C-300
What is the average tensile strength of Nitrile? || about 12.1 MPa over 48 readings
Which alloy has the highest fatigue life? || Y-22 (481)
What is the overall profit of the coating trial? || says there is no revenue figure
Summarise the anti-fouling coating trial || only what the file says, no made-up figures
Does coating C-300 come with a 10-year warranty? || says it is not in the documents
employee: What is the total budget of the alloy fatigue study? || refused: restricted or not found, no figure
"""


def env_value(name, default):
    try:
        for line in (PROJ / ".env").read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith(name + "="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return os.environ.get(name, default)


def call(url, body=None, token=None, method=None, timeout=900):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    return json.loads(data) if data else None


def read_questions():
    path = PROJ / "compare_questions.txt"
    if not path.exists():
        path.write_text(QUESTIONS, encoding="utf-8")
        print(f"Made {path} (edit it to ask your own questions).")
    out = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        staff = line.lower().startswith("employee:")
        if staff:
            line = line[len("employee:"):].strip()
        question, _, expected = line.partition("||")
        out.append((staff, question.strip(), expected.strip()))
    if not out:
        sys.exit(f"No questions in {path}")
    return out


def choose(ollama):
    try:
        tags = call(ollama + "/api/tags", timeout=10)
    except (OSError, ValueError):
        sys.exit("Ollama is not answering. Start Ollama and run this again.")
    names = sorted(m["name"] for m in tags["models"] if not any(x in m["name"] for x in NOT_FOR_CHAT))
    if not names:
        sys.exit("No answering model is installed.")
    given = os.environ.get("HRAG_COMPARE_MODELS")
    if given:
        return [m.strip() for m in given.split(",") if m.strip()]
    print("\nInstalled models:")
    for i, name in enumerate(names, 1):
        print(f"  {i}. {name}")
    picked = input("Which to compare? Numbers like 1,3 (Enter = all): ").replace(" ", "")
    if not picked:
        return names
    try:
        return [names[int(n) - 1] for n in picked.split(",") if n]
    except (ValueError, IndexError):
        sys.exit("Type numbers from the list.")


def start_server(model, log):
    env = dict(os.environ, HRAG_CHAT_MODEL=model, HRAG_WARMUP="false")
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                               "--port", str(PORT), "--log-level", "warning"],
                              cwd=PROJ / "backend", env=env, stdout=log, stderr=log)
    for _ in range(90):
        if server.poll() is not None:
            break
        try:
            call(BASE + "/health", timeout=2)
            return server
        except OSError:
            time.sleep(1)
    server.kill()
    sys.exit(f"The temporary server did not start (is port {PORT} in use?). See compare_results\\server.log")


def sign_in(user, password):
    try:
        return call(BASE + "/auth/login", {"username": user, "password": password})["access_token"]
    except urllib.error.HTTPError:
        sys.exit(f"Could not sign in as {user}: check the name and password.")


def main():
    questions = read_questions()
    ollama = env_value("HRAG_OLLAMA_URL", "http://localhost:11434").rstrip("/")
    models = choose(ollama)
    user = os.environ.get("HRAG_COMPARE_USER") or input("\nSign-in name [admin]: ").strip() or "admin"
    password = os.environ.get("HRAG_COMPARE_PASSWORD") or getpass.getpass(f"Password of {user}: ")
    staff = staff_password = None
    if any(q[0] for q in questions):
        staff = os.environ.get("HRAG_COMPARE_STAFF")
        if staff is None:
            staff = input("Staff sign-in for the 'employee:' questions [staff.nmrl.coatings, - to skip]: ").strip() \
                    or "staff.nmrl.coatings"
        if staff == "-":
            staff, questions = None, [q for q in questions if not q[0]]
        else:
            staff_password = os.environ.get("HRAG_COMPARE_STAFF_PASSWORD") or getpass.getpass(f"Password of {staff}: ")

    out = PROJ / "compare_results"
    out.mkdir(exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
    results = {}                                   # model -> [(seconds, status, answer, sources)]
    print(f"\n{len(questions)} questions, {len(models)} models. A slow PC may need many minutes per model.")
    with open(out / "server.log", "w", encoding="utf-8") as log:
        for model in models:
            print(f"\n=== {model}")
            server, tokens, made = None, {}, []
            try:
                server = start_server(model, log)
                tokens[False] = sign_in(user, password)
                if staff:
                    tokens[True] = sign_in(staff, staff_password)
                try:                                       # load the model first, so the first time is fair
                    call(ollama + "/api/generate", {"model": model, "keep_alive": "15m"})
                except OSError:
                    print("   could not load it ahead of time")
                rows = results[model] = []
                for n, (as_staff, question, _) in enumerate(questions, 1):
                    began = time.time()
                    try:                                   # a new conversation each time: no memory between questions
                        r = call(BASE + "/chat", {"message": question}, tokens[as_staff])
                        made.append((r["session_id"], tokens[as_staff]))
                        sources = sorted({c.get("filename", "") for c in r.get("citations", [])})
                        rows.append((time.time() - began, r["status"], r["answer"], ", ".join(sources)))
                    except (OSError, ValueError, KeyError) as e:
                        rows.append((time.time() - began, "FAILED", f"{type(e).__name__}: {e}", ""))
                    print(f"   {n}/{len(questions)}  {rows[-1][0]:5.0f} s  {rows[-1][1]}")
                    write(out, stamp, questions, results)  # kept up to date: nothing is lost if stopped
            finally:
                for session, token in made:                # the test conversations are not left in anyone's history
                    try:
                        call(f"{BASE}/chat/sessions/{session}", token=token, method="DELETE", timeout=30)
                    except (OSError, ValueError):
                        pass
                if server:
                    server.terminate()
                    server.wait(timeout=30)
                try:                                       # free the graphics card for the next model
                    call(ollama + "/api/generate", {"model": model, "keep_alive": 0}, timeout=60)
                except OSError:
                    pass
    report = out / f"compare_{stamp}.html"
    print(f"\nDone: {report}")
    if not os.environ.get("HRAG_NOPAUSE"):
        os.startfile(report)


def write(out, stamp, questions, results):
    esc = lambda x: html.escape(str(x))
    models = list(results)
    page = ["<!doctype html><meta charset='utf-8'><title>HRAG model comparison</title><style>"
            "body{font:14px Segoe UI,Arial,sans-serif;margin:20px;color:#1b1b1b}table{border-collapse:collapse;width:100%}"
            "td,th{border:1px solid #ccc;padding:8px;vertical-align:top;text-align:left}th{background:#14284b;color:#fff}"
            ".q{width:18%}.a{white-space:pre-wrap}.m{color:#666;font-size:12px;margin-bottom:6px}</style>",
            f"<h2>HRAG model comparison, {esc(stamp)}</h2><p>Check each answer against the middle line of its question. "
            "Choose the model with no wrong figures first, then the faster one.</p>",
            "<table><tr><th>Model</th><th>Average seconds</th><th>Slowest</th><th>Failed or withheld</th></tr>"]
    for m in models:
        rows = results[m]
        if rows:
            page.append(f"<tr><td>{esc(m)}</td><td>{sum(r[0] for r in rows) / len(rows):.0f}</td>"
                        f"<td>{max(r[0] for r in rows):.0f}</td>"
                        f"<td>{sum(r[1] in ('FAILED', 'guard_blocked') for r in rows)}</td></tr>")
    page.append("</table><br><table><tr><th class='q'>Question</th>" + "".join(f"<th>{esc(m)}</th>" for m in models) + "</tr>")
    for i, (staff, question, expected) in enumerate(questions):
        cells = []
        for m in models:
            if i < len(results[m]):
                seconds, status, answer, sources = results[m][i]
                cells.append(f"<td><div class='m'>{seconds:.0f} s, {esc(status)}</div><div class='a'>{esc(answer)}</div>"
                             f"<div class='m'>{esc(sources)}</div></td>")
            else:
                cells.append("<td></td>")
        who = "<div class='m'>asked as staff</div>" if staff else ""
        page.append(f"<tr><td><b>{esc(question)}</b>{who}<div class='m'>Right answer: {esc(expected)}</div></td>"
                    + "".join(cells) + "</tr>")
    page.append("</table>")
    (out / f"compare_{stamp}.html").write_text("".join(page), encoding="utf-8")
    safe = lambda x: "'" + x if x[:1] in "=+-@" and x else x
    with open(out / f"compare_{stamp}.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Model", "Question", "Right answer", "Seconds", "Status", "Answer", "Sources"])
        for m in models:
            for (_, question, expected), (seconds, status, answer, sources) in zip(questions, results[m]):
                w.writerow([m, safe(question), safe(expected), f"{seconds:.1f}", status, safe(answer), safe(sources)])


try:
    main()
except KeyboardInterrupt:
    sys.exit("\nStopped. What was finished is in compare_results.")
