# Run This Project in VS Code — Step by Step (Windows)

You already have this folder open in VS Code ✅

## Step 1 — Open Terminal in VS Code
Press: **Ctrl + `** (backtick, below Esc)
Or: **Terminal → New Terminal**
You should see a PowerShell prompt like `PS C:\...\lost-found-agentic>`

## Step 2 — Go to the project folder (only if terminal opens elsewhere)
```powershell
cd "C:\Users\Dell\AppData\Local\Claude-3p\local-agent-mode-sessions\95ac016f\00000000\82e0f2f7\outputs\lost-found-agentic"
```

## Step 3 — Create + activate a Python environment
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```
If PowerShell blocks it, run once:
```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```
then repeat the Activate line. You should see `(venv)` before the prompt.

## Step 4 — Install backend (3 small packages only)
```powershell
cd backend
pip install -r requirements.txt
cd ..
```

## Step 5 — Start the app (backend serves the frontend too)
```powershell
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```
Leave this terminal running. You should see `Uvicorn running on http://127.0.0.1:8000`

## Step 6 — Open in browser
Go to: **http://127.0.0.1:8000**
- Submit a **FOUND** item (Type = Found) and fill in the three Secret fields — these are the private details only the real owner should know.
- Submit a matching **LOST** item (Type = Lost).
- Click **Refresh Items**, then click **Match** on the lost item.
- Click **Start Negotiation**, then answer the verification questions with the same private details you entered for the found item.
- Status should become **VERIFIED - READY FOR HANDOFF** 🎉

API docs: **http://127.0.0.1:8000/docs**

## Step 7 — Stop
Press **Ctrl + C** in the terminal.

---

# Put it on GitHub
In VS Code terminal (from project root):
```powershell
git init
git add .
git commit -m "Agentic Lost & Found system"
```
Then create a repo at github.com → **Add remote** (`git remote add origin YOUR_URL`) → `git push -u origin main`
(On first push, git may open a browser to sign in to GitHub.)

# Get a deployment link (free, one service)
1. Push to GitHub (above).
2. Go to **render.com** → New → Web Service → connect your repo.
3. Settings: Runtime **Python**, Build Command `pip install -r backend/requirements.txt`, Start Command `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT` — simpler: set Root Directory to `backend`, Build `pip install -r requirements.txt`, Start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
   Note: frontend is served by the backend, but Render root=backend means `../frontend` won't exist — the API/docs still work; for the demo link keep the frontend fix in mind, or deploy from repo root with the start command above so `frontend/` is present.
4. Deploy → you get a public `https://...onrender.com` link. Submit that + your GitHub link.

Alternative free deploy: **railway.com** (New Project → Deploy from GitHub, same start command).

# Project structure
```
lost-found-agentic/
  backend/
    requirements.txt        (fastapi, uvicorn, pydantic only)
    app/
      main.py               (API + serves frontend)
      agents.py             (Matcher, Verification, Custody, Logistics, Orchestrator)
  frontend/
    index.html              (full UI, calls the API)
  RUN_IN_VSCODE.md          (this file)
  README.md
```
Note: earlier heavy files (Postgres/pgvector/OPA/LangGraph scaffolding) are inside `backend/app/` subfolders from the design phase but are **not needed** to run — `main.py` is self-contained. Data is kept in memory while the server runs; swap for a database in production. The app starts empty — items only appear once you submit them through the form.
