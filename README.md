# Local Ollama HR & Reports Assistant

A self-contained, 100% local AI chatbot and embeddable intranet popup widget powered by **Ollama**, **FastAPI**, and vanilla **HTML/CSS/JS**. It answers employee HR policy questions and cross-references local reports or repository files directly from your local filesystem—with zero cloud API dependencies and zero hardcoded documents in the application code.

---

## Key Features

* **100% Local & Private Inference:** Runs against a local Ollama server (`llama3.1:latest` or other tool-capable models), keeping sensitive HR policies, employee ledgers, and internal reports on your machine.
* **Dynamic Local Drive & Repo Inspection:** Reads directly from two configurable directories (`HR_DOCS_DIR` and `REPORTS_REPO_DIR`). Drop new files into either folder and the assistant picks them up immediately without code changes or re-indexing.
* **Multi-Format Document Parsing:** Extracts text on the fly from `.pdf`, `.docx`, `.xlsx`, `.csv`, `.md`, `.txt`, and source/config files.
* **Agentic Tool-Calling Loop:** Uses native Ollama tool calling (`list`, `search`, and `read` tools) to inspect directory contents, search keywords, and synthesize cited answers across multiple files.
* **Dual Frontend Interface:** Includes both a standalone full-screen web chat UI (`http://localhost:8000`) and a lightweight floating popup widget ready to embed on any internal intranet page.
* **Built-in Health & Path Security:** Includes a `/health` diagnostic endpoint and strict `Path.resolve()` traversal guards to prevent access outside configured root folders.

---

## Architecture Overview

```text
┌──────────────────────────────┐        POST /api/chat        ┌──────────────────────────────┐
│   Intranet Popup / Web UI    │ ───────────────────────────► │       FastAPI Backend        │
│     (static/index.html)      │ ◄─────────────────────────── │           (app.py)           │
└──────────────────────────────┘         JSON Response        └──────────────┬───────────────┘
                                                                             │
                                                        Tool-Calling Loop    │
                                                        (list / search /     ▼
                                                         read files)  ┌──────────────────────┐
                                                                      │   Local Ollama API   │
                                                                      │ (llama3.1:latest)    │
                                                                      └──────┬───────────────┘
                                                                             │
                                                 ┌───────────────────────────┴───────────────────────────┐
                                                 ▼                                                       ▼
                                  ┌─────────────────────────────┐                         ┌─────────────────────────────┐
                                  │         HR_DOCS_DIR         │                         │      REPORTS_REPO_DIR       │
                                  │ (Policies, CSVs, Handbooks) │                         │ (Workforce Reports, Repo)   │
                                  └─────────────────────────────┘                         └─────────────────────────────┘
```

---

## Project Structure

```text
local-hr-bot/
├── .env                  # Environment configuration (Ollama host, model, local folder paths)
├── app.py                # FastAPI server, document extractors, and Ollama tool-calling agent
├── static/
│   └── index.html        # Full-page web UI + floating intranet popup widget
├── hr_docs/              # Local HR policies, spreadsheets, and employee records
└── reports_repo/         # Local analytics reports and linked repository files
```

---

## Prerequisites

1. **Python 3.10+**
2. **Ollama** installed and running locally ([ollama.com](https://ollama.com))
3. A **tool-capable Ollama model** pulled locally (recommended: `llama3.1:latest` or `qwen3:8b`):
   ```bash
   ollama pull llama3.1:latest
   ```
   *(Note: Older models without native tool-calling support, such as base `llama3:latest` or `gemma2`, are not compatible with the agent tool loop.)*

---

## Installation & Setup

### 1. Clone the Repository & Install Dependencies

```bash
git clone <your-repo-url>
cd local-hr-bot
pip install ollama fastapi uvicorn python-dotenv pypdf python-docx openpyxl
```

### 2. Configure Environment Variables

Create a `.env` file in the project root:

```env
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=llama3.1:latest
HR_DOCS_DIR=./hr_docs
REPORTS_REPO_DIR=./reports_repo
```

| Variable | Default | Description |
| :--- | :--- | :--- |
| `OLLAMA_HOST` | `http://localhost:11434` | URL of your local or LAN Ollama instance. |
| `OLLAMA_MODEL` | `llama3.1:latest` | Tool-capable Ollama model name (`ollama list`). |
| `HR_DOCS_DIR` | `./hr_docs` | Path to uploaded HR policies, handbooks, and CSV/Excel records. |
| `REPORTS_REPO_DIR` | `./reports_repo` | Path to workforce reports, analytics files, or a linked code repository. |

### 3. Add Your Documents

Create the target directories (if not using existing drive paths) and place your files inside:

```bash
mkdir -p hr_docs reports_repo
```

Supported file types include `.md`, `.txt`, `.pdf`, `.docx`, `.xlsx`, `.csv`, `.json`, `.yaml`, `.py`, and `.sql`.

### 4. Start the Server

```bash
uvicorn app:app --host 0.0.0.0 --port 8000
```

* **Web Chatbot & Popup Demo:** `http://localhost:8000`
* **Health Check Endpoint:** `http://localhost:8000/health`
* **Interactive API Docs (Swagger):** `http://localhost:8000/docs`

---

## API Reference

### `GET /health`
Verifies Ollama reachability, confirms whether `OLLAMA_MODEL` is installed locally, and checks that `HR_DOCS_DIR` and `REPORTS_REPO_DIR` exist on disk.

**Example Response:**
```json
{
  "ollama_host": "http://localhost:11434",
  "ollama_reachable": true,
  "configured_model": "llama3.1:latest",
  "model_installed": true,
  "installed_models": ["llama3.1:latest", "nomic-embed-text:latest"],
  "hr_docs_dir": "C:\\Users\\CK\\Desktop\\Chatbot\\hr_docs",
  "hr_docs_exists": true,
  "reports_repo_dir": "C:\\Users\\CK\\Desktop\\Chatbot\\reports_repo",
  "reports_repo_exists": true
}
```

### `POST /api/chat`
Sends a user message to the agent and returns the assistant's grounded response along with a session identifier for multi-turn conversation history.

**Request Body:**
```json
{
  "message": "Which employees exceed the 30-day annual leave cap?",
  "session_id": null
}
```

**Response Body:**
```json
{
  "session_id": "3f9a1c2e-7b4d-4e8a-9c12-5a6b7c8d9e0f",
  "reply": "Based on employee_leave_balances.csv and q4_2026_workforce_report.md, Liam O'Connor (E1004) holds 31.5 days of annual leave...",
  "model": "llama3.1:latest"
}
```

### `POST /api/reset`
Clears the in-memory message history for a given `session_id`.

```json
{
  "message": "",
  "session_id": "3f9a1c2e-7b4d-4e8a-9c12-5a6b7c8d9e0f"
}
```

---

## Embedding the Popup on an Intranet Page

To embed the floating bottom-right HR assistant popup onto an existing internal portal:

1. Copy the `#popup-launcher`, `#popup-box`, associated CSS rules, and popup `<script>` block from `static/index.html` into your intranet template before `</body>`.
2. Update `API_BASE` in the script to point to your hosted FastAPI server URL (for example, `http://intranet-ai.internal:8000`).
3. Ensure CORS (`allow_origins` in `app.py`) is restricted to your intranet domain(s) in production.

> **HTTPS Intranet Note:** If your intranet runs over `https://`, serve the FastAPI backend behind an HTTPS reverse proxy (e.g., Nginx, Caddy, or IIS) so browsers do not block requests as Mixed Content.

---

## Agent Tools Exposed to Ollama

During each turn, the model can invoke up to `MAX_TOOL_ROUNDS` calls across six local filesystem tools:

* `list_hr_documents()` — Lists all relative file paths in `HR_DOCS_DIR`.
* `search_hr_documents(query)` — Case-insensitive line search across extracted text in `HR_DOCS_DIR` (capped at 25 hits).
* `read_hr_document(file_path)` — Reads extracted text from a specific file in `HR_DOCS_DIR` (truncated at `MAX_CHARS = 12000`).
* `list_reports_and_repo()` — Lists all relative file paths in `REPORTS_REPO_DIR`.
* `search_reports_and_repo(query)` — Case-insensitive line search across `REPORTS_REPO_DIR`.
* `read_report_or_repo_file(file_path)` — Reads extracted text from a specific file in `REPORTS_REPO_DIR`.

---

## Troubleshooting

| Symptom | Cause | Resolution |
| :--- | :--- | :--- |
| `Error: Failed to fetch` | Browser cannot reach FastAPI (opened via `file://`, Uvicorn stopped, or port mismatch). | Open `http://localhost:8000` directly and verify `/health` loads. |
| `HTTP 500` (`model '...' not found`) | `OLLAMA_MODEL` in `.env` does not match an installed model. | Run `ollama list`, update `OLLAMA_MODEL` in `.env`, and restart Uvicorn. |
| `Directory does not exist` | `HR_DOCS_DIR` or `REPORTS_REPO_DIR` has not been created yet. | Create the folders or set absolute paths in `.env`. |
| `Reached maximum tool lookup steps` | Model looped across searches without synthesizing an answer. | Increase `MAX_TOOL_ROUNDS` in `app.py` and verify target files contain searchable text. |

---

## Roadmap / Future Enhancements

* **Hybrid Vector + Keyword Search:** Index large PDF collections locally with `nomic-embed-text` and ChromaDB/FAISS for faster semantic retrieval.
* **Token Streaming:** Stream responses via Server-Sent Events (SSE) so answers render progressively in the popup UI.
* **Persistent Session Store:** Replace the in-memory `sessions` dictionary with SQLite or Redis for multi-worker deployments.
