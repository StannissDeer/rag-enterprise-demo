# rag-enterprise-demo
On-premise enterprise RAG demo: Ollama, Qdrant, Redis semantic cache, RBAC

A company knowledge assistant for the fictional company **Quillmere Systems**: employees ask questions in natural language and get answers with sources, built only from the documents **their role** may see. The LLM, the embedding model, the vector database and the cache all run on-premise; no document text leaves the machine.

## Architecture

```mermaid
flowchart LR
    subgraph OFF["Offline: ingestion"]
        D["Documents<br/>.md / .pdf / .txt<br/>+ allowed_roles"] --> P["Parse<br/>(pypdf / markdown)"]
        P --> C["Chunk<br/>sections + size limit + overlap<br/>+ contextual header"]
        C --> E1["Embed<br/>bge-m3 (1024-d)"]
        E1 --> Q[("Qdrant<br/>vectors + payload:<br/>allowed_roles, source, section")]
        E1 -. after upload .-> INV["Invalidate cache<br/>for the document's roles"]
    end

    subgraph ON["Online: question"]
        U["Streamlit UI<br/>question + role"] --> API["FastAPI /ask"]
        API --> E2["Embed question<br/>bge-m3"]
        E2 --> SC{"Semantic cache<br/>Redis, per role<br/>cosine >= threshold?"}
        SC -- HIT --> ANS["Answer + sources<br/>+ latency per stage"]
        SC -- MISS --> R["Vector search in Qdrant<br/>RBAC filter INSIDE the search"]
        R --> RF{"best score >=<br/>MIN_RETRIEVAL_SCORE?"}
        RF -- no --> NF["'I could not find this information...'<br/>(no LLM call, not cached)"]
        RF -- yes --> L["LLM qwen2.5:3b<br/>answers only from context"]
        L --> ANS
        L -. store .-> SC
    end

    Q --- R
    INV -.- SC
```

| Component | Technology | Runs |
|---|---|---|
| LLM | `qwen2.5:3b` via Ollama, `num_ctx` 8192, temperature 0.1 | native Windows, GPU |
| Embeddings | `bge-m3` via Ollama (1024 dims, L2-normalised, cosine) | native Windows, GPU |
| Vector DB | Qdrant, keyword payload index on `allowed_roles` and `source` | Docker |
| Semantic cache | Redis 7 (plain); similarity computed with numpy | Docker |
| Backend | FastAPI (`app/api.py`) | native |
| UI | Streamlit (`ui/streamlit_app.py`) | native |

### Key design decisions

- **RBAC inside the vector search.** Every chunk carries `allowed_roles`; Qdrant filters on it while searching. Chunks a role may not see are never retrieved, so the LLM never sees them. (In production the role would come from SSO/JWT; here it is chosen in the UI.)
- **One embedding per question.** The same vector is used for the cache lookup and for retrieval.
- **Semantic cache per role.** A paraphrased question is answered from Redis in milliseconds instead of seconds. Entries are separated by role, otherwise an HR answer (salaries) could be served to an Employee and the cache would bypass RBAC.
- **Cache invalidation on ingestion.** Uploading a document deletes the cached answers of every role that can see it, so no stale answer is served. Entries also expire after `CACHE_TTL_SECONDS`, and each role keeps at most `CACHE_MAX_PER_ROLE`.
- **Refusal instead of hallucination.** If no chunk reaches `MIN_RETRIEVAL_SCORE`, the API answers "I could not find this information in the documents you have access to." without calling the LLM. Refused answers are not cached.
- **Contextual chunk headers.** Each chunk starts with `Document: <title> | Section: <heading>`, so short sections still say where they come from.

### Code map

| File | Purpose |
|---|---|
| `app/config.py` | all settings, read from `.env` |
| `app/models.py` | shared pydantic models: `Chunk`, `Timings`, `Response`, `AskRequest`, `IngestResult` |
| `app/ingestion.py` | parse, chunk, embed, upsert; Qdrant collection setup |
| `app/embeddings.py` | `embed()` / `embed_one()` with bge-m3 |
| `app/retrieval.py` | `retrieve(query_vector, role)` with the RBAC filter |
| `app/cache.py` | role-based semantic cache: `lookup`, `store`, `invalidate` |
| `app/generation.py` | prompt + Ollama chat call |
| `app/pipeline.py` | `answer(question, role)`: the online flow with per-stage timings |
| `app/api.py` | FastAPI endpoints |
| `ui/streamlit_app.py` | web UI |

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

## Usage

With the stack running (sections 3–7 above):

### Demo script

`data/demo_questions.md` section 1 is the live demo, in order:

1. **Employee:** "How many days per week can I work remotely?" → answer from `remote_work_policy.md`, **CACHE MISS**
2. **Employee:** "What is the maximum number of remote work days in a week?" → same answer, **CACHE HIT** in milliseconds
3. **Employee:** "What is the salary band for a Senior Engineer?" → no salary numbers (salary bands are HR-only)
4. **HR:** the same question → the L3 band from the salary PDF, **CACHE MISS** (HR has its own cache)
5. **Employee:** "How many weeks of parental leave do I get?" → only a pointer to a separate policy
6. Upload `data/demo_upload/parental_leave_policy_2026.pdf` in the sidebar (all roles) → chunks indexed, cache invalidated
7. Ask step 5 again → 20 weeks / 6 weeks, from the new PDF

### Scripts

| Command | What it does |
|---|---|
| `python scripts/warmup.py` | loads both models into GPU memory; run it before presenting |
| `python scripts/ingest_all.py --reset` | re-indexes the 9 documents (also clears the cache) |
| `python scripts/test_rbac.py` | retrieval + RBAC check per role; prints scores for `MIN_RETRIEVAL_SCORE` |
| `python scripts/calibrate_cache.py` | cosine similarity of paraphrase / non-paraphrase pairs; suggests `CACHE_THRESHOLD` |
| `python scripts/smoke_api.py` | runs the whole demo script against the API and checks the contract and RBAC |

### API

Interactive docs: <http://127.0.0.1:8000/docs>

```powershell
# Ask a question as a role
Invoke-RestMethod -Uri http://127.0.0.1:8000/ask -Method Post -ContentType "application/json" `
  -Body '{"question": "What is the hotel limit in Berlin?", "role": "Employee"}'

# Upload a document (curl.exe ships with Windows 10+)
curl.exe -F "file=@data/demo_upload/parental_leave_policy_2026.pdf" -F "allowed_roles=Employee,HR,IT,Manager" -F "department=HR" http://127.0.0.1:8000/ingest

# Service status / clear the semantic cache
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod -Uri http://127.0.0.1:8000/cache/clear -Method Post
```

| Endpoint | Body | Returns |
|---|---|---|
| `POST /ask` | `{"question", "role"}`; role is `Employee`, `HR`, `IT` or `Manager` | `answer`, `sources` (with scores), `cache_hit`, `refused`, `timings` (ms per stage) |
| `POST /ingest` | multipart: `file`, `allowed_roles` (comma-separated), `department` | `{"chunks", "invalidated"}` |
| `GET /health` | – | `{"ollama", "qdrant", "redis"}` as booleans |
| `POST /cache/clear` | – | `{"deleted"}` |

### Changing models or thresholds

Edit `.env` and restart the API. For example `LLM_MODEL=qwen2.5:7b` (pull it first with `ollama pull qwen2.5:7b`; it needs more VRAM than a 6 GB card has free next to bge-m3, so it partly runs on the CPU). `CACHE_THRESHOLD` and `MIN_RETRIEVAL_SCORE` come from `scripts/calibrate_cache.py` and `scripts/test_rbac.py`.
