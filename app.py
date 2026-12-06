import csv
import json
import os
import traceback
import uuid
from pathlib import Path

import ollama
from docx import Document
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from openpyxl import load_workbook
from pydantic import BaseModel
from pypdf import PdfReader

load_dotenv()

OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.1:latest")
HR_DOCS_DIR = Path(os.environ.get("HR_DOCS_DIR", "./hr_docs")).resolve()
REPORTS_REPO_DIR = Path(os.environ.get("REPORTS_REPO_DIR", "./reports_repo")).resolve()

MAX_CHARS = 12000
MAX_TOOL_ROUNDS = 10

client = ollama.Client(host=OLLAMA_HOST)

app = FastAPI(title="Local Ollama HR & Reports Assistant")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

sessions: dict[str, list[dict]] = {}


def safe_path(root: Path, rel_path: str) -> Path:
    target = (root / rel_path).resolve()
    if target != root and root not in target.parents:
        raise ValueError("Path escapes configured root directory.")
    return target


def extract_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        reader = PdfReader(str(path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    if ext == ".docx":
        doc = Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
    if ext == ".xlsx":
        wb = load_workbook(str(path), read_only=True, data_only=True)
        out = []
        for sheet in wb.sheetnames:
            out.append(f"--- Sheet: {sheet} ---")
            ws = wb[sheet]
            for row in ws.iter_rows(values_only=True):
                if any(cell is not None for cell in row):
                    out.append("\t".join("" if c is None else str(c) for c in row))
        return "\n".join(out)
    if ext == ".csv":
        with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
            return "\n".join(", ".join(row) for row in csv.reader(f))
    return path.read_text(encoding="utf-8", errors="replace")


def list_directory(root: Path) -> str:
    if not root.exists():
        return f"Directory does not exist: {root}"
    files = [
        str(p.relative_to(root))
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts
    ]
    return "\n".join(files) if files else f"No files found in {root}"


def search_directory(root: Path, query: str) -> str:
    if not root.exists():
        return f"Directory does not exist: {root}"
    needle = query.lower()
    hits: list[str] = []

    for path in sorted(root.rglob("*")):
        if not path.is_file() or ".git" in path.parts or "__pycache__" in path.parts:
            continue
        try:
            text = extract_text(path)
        except Exception:
            continue
        for line_no, line in enumerate(text.splitlines(), start=1):
            if needle in line.lower():
                hits.append(f"{path.relative_to(root)}:{line_no}: {line.strip()[:220]}")
                if len(hits) >= 25:
                    return "\n".join(hits) + "\n[Capped at 25 matches]"
    return "\n".join(hits) if hits else f"No matches for '{query}'."


def read_directory_file(root: Path, file_path: str) -> str:
    target = safe_path(root, file_path)
    if not target.exists() or not target.is_file():
        return f"File not found: {file_path}"
    content = extract_text(target)
    if len(content) > MAX_CHARS:
        return content[:MAX_CHARS] + f"\n\n[Truncated at {MAX_CHARS} characters]"
    return content


def list_hr_documents() -> str:
    """List all files available in the local HR documents folder."""
    return list_directory(HR_DOCS_DIR)


def search_hr_documents(query: str) -> str:
    """Search for a keyword or phrase across all local HR documents (PDF, DOCX, XLSX, CSV, TXT, MD)."""
    return search_directory(HR_DOCS_DIR, query)


def read_hr_document(file_path: str) -> str:
    """Read the full text of a specific file inside the HR documents folder using its relative path."""
    return read_directory_file(HR_DOCS_DIR, file_path)


def list_reports_and_repo() -> str:
    """List all files in the local reports and repository folder."""
    return list_directory(REPORTS_REPO_DIR)


def search_reports_and_repo(query: str) -> str:
    """Search for a keyword, metric, or code reference across the local reports and repository folder."""
    return search_directory(REPORTS_REPO_DIR, query)


def read_report_or_repo_file(file_path: str) -> str:
    """Read a specific report, spreadsheet, or code file from the reports/repo folder by relative path."""
    return read_directory_file(REPORTS_REPO_DIR, file_path)


TOOLS = [
    list_hr_documents,
    search_hr_documents,
    read_hr_document,
    list_reports_and_repo,
    search_reports_and_repo,
    read_report_or_repo_file,
]
TOOL_MAP = {fn.__name__: fn for fn in TOOLS}

SYSTEM_PROMPT = (
    "You are an internal HR and reporting assistant running locally. "
    "Use your tools to find and read relevant files in the HR documents or reports/repository folders. "
    "Once you have the needed file contents, stop calling tools and give a clear, direct answer citing the relative file paths. "
    "Do not repeat searches that already returned no matches."
)

def run_agent(history: list[dict], user_message: str) -> str:
    if not history:
        history.append({"role": "system", "content": SYSTEM_PROMPT})

    history.append({"role": "user", "content": user_message})

    for _ in range(MAX_TOOL_ROUNDS):
        response = client.chat(
            model=OLLAMA_MODEL,
            messages=history,
            tools=TOOLS,
            options={"temperature": 0.1, "num_ctx": 16384},
        )
        msg = response.message

        assistant_entry: dict = {"role": "assistant", "content": msg.content or ""}
        if msg.tool_calls:
            assistant_entry["tool_calls"] = [
                {
                    "function": {
                        "name": call.function.name,
                        "arguments": call.function.arguments or {},
                    }
                }
                for call in msg.tool_calls
            ]
        history.append(assistant_entry)

        if not msg.tool_calls:
            return msg.content or "No response generated."

        for call in msg.tool_calls:
            fn_name = call.function.name
            raw_args = call.function.arguments or {}
            if isinstance(raw_args, str):
                raw_args = json.loads(raw_args)

            fn = TOOL_MAP.get(fn_name)
            try:
                result = fn(**raw_args) if fn else f"Unknown tool: {fn_name}"
            except Exception as exc:
                result = f"Tool error ({fn_name}): {exc}"

            history.append(
                {
                    "role": "tool",
                    "tool_name": fn_name,
                    "content": str(result),
                }
            )

    return "Reached maximum tool lookup steps without a final answer."


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    model: str


@app.get("/health")
def health() -> dict:
    try:
        tags = client.list()
        models = [m.model for m in getattr(tags, "models", [])]
        ollama_ok = True
    except Exception as exc:
        models = []
        ollama_ok = False
        ollama_error = str(exc)

    status = {
        "ollama_host": OLLAMA_HOST,
        "ollama_reachable": ollama_ok,
        "configured_model": OLLAMA_MODEL,
        "model_installed": any(OLLAMA_MODEL in name for name in models),
        "installed_models": models,
        "hr_docs_dir": str(HR_DOCS_DIR),
        "hr_docs_exists": HR_DOCS_DIR.exists(),
        "reports_repo_dir": str(REPORTS_REPO_DIR),
        "reports_repo_exists": REPORTS_REPO_DIR.exists(),
    }
    if not ollama_ok:
        status["ollama_error"] = ollama_error
    return status


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    sid = req.session_id or str(uuid.uuid4())
    history = sessions.setdefault(sid, [])
    try:
        reply = run_agent(history, req.message)
        return ChatResponse(session_id=sid, reply=reply, model=OLLAMA_MODEL)
    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/reset")
def reset_session(req: ChatRequest) -> dict:
    if req.session_id and req.session_id in sessions:
        del sessions[req.session_id]
    return {"status": "cleared"}


static_dir = Path("static")
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.get("/")
def serve_frontend() -> FileResponse:
    return FileResponse("static/index.html")