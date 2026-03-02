"""
FastAPI backend for HD SKYE Multi-Agent System.
Endpoints map 1-to-1 with the original main.py; all logic lives in agents.
"""
from pathlib import Path

from fastapi import FastAPI, Request, UploadFile, File
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from backend.agents.orchestrator import root_agent
from backend.common.utils import generate_signed_url

# ── App ────────────────────────────────────────────────────────────────────────
app = FastAPI(title="HD SKYE — Multi-Agent RAG API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Static files (SPA) ─────────────────────────────────────────────────────────
_STATIC_DIR = Path("/app/dist")
if not _STATIC_DIR.exists():
    _STATIC_DIR = Path(__file__).resolve().parents[2] / "frontend" / "dist"

if _STATIC_DIR.exists() and (_STATIC_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(_STATIC_DIR / "assets")), name="static-assets")


# ── Request / Response schemas ─────────────────────────────────────────────────
class QueryRequest(BaseModel):
    question: str
    session_id: str = "default"
    email: str | None = None              # User email (from Teams sign-in)
    teams_country: str | None = None      # Country from Teams profile (if available)
    teams_timezone: str | None = None     # Timezone from Teams profile (fallback)
    access_control: bool = True           # Toggle from UI — skip access control when False


class FeedbackRequest(BaseModel):
    session_id: str
    helpful: bool
    comment: str = ""


class IngestionRequest(BaseModel):
    source: str = "gcs"   # "gcs" | "local"
    path:   str = ""
    session_id: str = "ingestion"


# ── Health ─────────────────────────────────────────────────────────────────────
@app.get("/healthz")
def health_check():
    return {"status": "ok", "system": "HD SKYE Multi-Agent v2"}


# ── Chat ───────────────────────────────────────────────────────────────────────
@app.post("/chat")
def chat(request: QueryRequest):
    """
    Main conversational endpoint.
    Returns: answer, sources, source_links, suggested_questions, user_profile.
    """
    response = root_agent.chat(
        request.question,
        session_id=request.session_id,
        email=request.email,
        teams_country=request.teams_country,
        teams_timezone=request.teams_timezone,
        access_control=request.access_control,
    )
    return {
        "answer":              response.answer,
        "sources":             response.sources,
        "source_links":        response.source_links,
        "suggested_questions": response.suggested_questions,
        "user_country":        response.user_country,
        "is_manager":          response.is_manager,
        "country_source":      response.country_source,
    }


@app.post("/new-chat")
def new_chat(request: QueryRequest):
    """Clears the conversation history for a session."""
    from backend.agents.caching_agent import caching_agent
    caching_agent.clear_history(request.session_id)
    return {"status": "success", "message": f"History cleared for session {request.session_id}"}


# ── Feedback ───────────────────────────────────────────────────────────────────
@app.post("/feedback")
def submit_feedback(request: FeedbackRequest):
    return root_agent.submit_feedback(request.session_id, request.helpful, request.comment)


# ── Ingestion (admin / trigger) ────────────────────────────────────────────────
@app.post("/admin/ingest")
def trigger_ingestion(request: IngestionRequest):
    """
    Triggers the full ingestion pipeline.
    Requires admin auth in production (add your auth middleware here).
    """
    result = root_agent.trigger_ingestion(
        source=request.source,
        path=request.path,
        session_id=request.session_id,
    )
    return result


@app.post("/admin/ingest/file")
async def ingest_single_file(file: UploadFile = File(...)):
    """Upload and ingest a single document."""
    import tempfile, os
    from backend.agents.ingestion_agent import ingestion_agent

    ext = os.path.splitext(file.filename or "")[1].lower()
    with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = tmp.name

    result = ingestion_agent.ingest_single_file(tmp_path)
    os.unlink(tmp_path)
    return result


# ── Document serving ───────────────────────────────────────────────────────────
@app.get("/documents/{filename}")
def get_document(filename: str):
    """Generates a signed GCS URL and redirects the browser."""
    try:
        url = generate_signed_url(filename)
        return RedirectResponse(url=url)
    except Exception as exc:
        return {"error": f"Could not generate link: {exc}"}


# ── Observability ──────────────────────────────────────────────────────────────
@app.get("/traces")
def get_traces(session_id: str | None = None):
    from backend.agents.observability_agent import observability
    return {"traces": observability.get_traces(session_id)}


# ── SPA Fallback ───────────────────────────────────────────────────────────────
@app.get("/")
async def serve_index():
    if not _STATIC_DIR.exists():
        return HTMLResponse("<h1>Frontend not built</h1><p>Run: cd frontend && npm run build</p>", 404)
    idx = _STATIC_DIR / "index.html"
    return FileResponse(str(idx)) if idx.exists() else HTMLResponse("<h1>index.html not found</h1>", 404)


@app.get("/{path:path}")
async def serve_frontend(path: str, request: Request):
    if path in ("healthz", "chat", "feedback", "new-chat", "traces"):
        return {"error": "Not found"}
    if not _STATIC_DIR.exists():
        return HTMLResponse("<h1>Frontend not built</h1>", 404)
    file_path = _STATIC_DIR / path
    if file_path.exists() and file_path.is_file():
        return FileResponse(str(file_path))
    idx = _STATIC_DIR / "index.html"
    return FileResponse(str(idx)) if idx.exists() else HTMLResponse("<h1>Not Found</h1>", 404)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
