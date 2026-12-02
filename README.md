# rag-enterprise-demo
On-premise enterprise RAG demo: Ollama, Qdrant, Redis semantic cache, RBAC

<!-- Architecture and Usage sections: Gökay -->

## Installation & Setup

Everything runs on your own machine. No document text leaves it.

### Prerequisites

| Tool | Version | Used for |
|---|---|---|
| [Python](https://www.python.org/downloads/) | 3.13 | API, ingestion, UI |
| [Docker Desktop](https://www.docker.com/products/docker-desktop/) | recent | Qdrant (vector DB) and Redis (semantic cache) |
| [Ollama for Windows](https://ollama.com/download) | recent | LLM `qwen2.5:3b` and embeddings `bge-m3`, runs natively (not in Docker) |

Disk: about 3.2 GB for the two models. The commands below are for **PowerShell**, run from the repository folder.

### 1. Clone and create a virtual environment

```powershell
git clone https://github.com/StannissDeer/rag-enterprise-demo.git
cd rag-enterprise-demo
py -3.13 -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If `Activate.ps1` is blocked ("running scripts is disabled"), allow local scripts once for your user, then activate again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### 2. Configuration

```powershell
Copy-Item .env.example .env
```

The defaults work as they are. `.env` is git-ignored; every key is documented in `.env.example` and read by `app/config.py`.

### 3. Start Qdrant and Redis

Start Docker Desktop first, then:

```powershell
docker compose up -d
docker compose ps
```

Both containers (`rag-qdrant`, `rag-redis`) should be `Up`. Qdrant's dashboard: <http://localhost:6333/dashboard>

### 4. Pull the models

Ollama runs in the background after installation (llama icon in the system tray).

```powershell
ollama pull bge-m3
ollama pull qwen2.5:3b
```

### 5. Index the documents

```powershell
python scripts/ingest_all.py --reset
```

This reads the 9 documents listed in `data/roles.json` with their access roles and stores 86 chunks in Qdrant (about 30 s on a CPU; the first call also loads `bge-m3`). `data/demo_upload/` is **not** indexed: it is uploaded live during the demo.

Optional check that the role filter works (exit code 0 = no leaks):

```powershell
python scripts/test_rbac.py
```

### 6. Start the API

```powershell
uvicorn app.api:app --host 127.0.0.1 --port 8000
```

Check <http://localhost:8000/health>: all three services should be `true`.

### 7. Start the UI

In a **second** terminal (activate the venv again):

```powershell
streamlit run ui/streamlit_app.py
```

The browser opens <http://localhost:8501>. The sidebar shows a green dot for the API and each service. If the API is not running, the UI says "Mock backend" and shows fake answers.

### Before the demo

- Click **Clear cache** in the sidebar, so the first question is a cache miss.
- Ask one question once, so Ollama loads `qwen2.5:3b` into memory before the audience is watching.
- Do not index `data/demo_upload/parental_leave_policy_2026.pdf` beforehand. If it was uploaded during a rehearsal, run `python scripts/ingest_all.py --reset` again.

### Stop

```powershell
docker compose down      # keeps the indexed vectors
docker compose down -v   # also deletes them; run step 5 again afterwards
```

### Troubleshooting

| Symptom | Fix |
|---|---|
| `Cannot reach Ollama at http://127.0.0.1:11434` | Start the Ollama app; check with `ollama list`. |
| Every answer, even a cache hit, takes about 2 s more than expected | A URL in your `.env` uses `localhost`. On Windows that tries IPv6 first and waits ~2 s per request. Use `127.0.0.1` for `OLLAMA_URL`, `QDRANT_URL`, `REDIS_URL` and `API_URL` (as in `.env.example`), and start the API with `--host 127.0.0.1`. |
| `model 'bge-m3' not found` | `ollama pull bge-m3` |
| `Connection refused` on port 6333 or 6379 | Docker is not running, or the containers are stopped: `docker compose up -d`. |
| `Conflict. The container name "/rag-qdrant" is already in use` | The containers already run from another copy of the repo. Use those, or remove them first: `docker rm -f rag-qdrant rag-redis` (the vectors stay in the volume). |
| Port already in use | Another program uses 6333, 6379, 8000 or 8501. Stop it, or change the port in `docker-compose.yml` / `.env`. |
| First answer takes 30 s or more | The LLM is loading on CPU. Later answers are faster. |
| `pip install` fails with `OSError: [WinError 3]` and a hint about *Long Path support* | The clone is in a deep folder and a file inside the Streamlit package exceeds Windows' 260-character path limit. Clone to a short path such as `C:\dev\rag-enterprise-demo`, or [enable long paths](https://pip.pypa.io/warnings/enable-long-paths). |
| `py` is not recognized | Open a new terminal after installing Python, or use the full path to `python.exe`. |
| Docker Desktop crashes at start with `The file cannot be accessed by the system` on a `.sock` file | Known on some Windows builds. Workaround: install Docker Engine inside WSL Ubuntu (`sudo apt install docker.io docker-compose-v2`) and run `docker compose up -d` there; the ports are still reachable from Windows at `localhost`. |
