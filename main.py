"""
main.py - FastAPI backend for HD SKYE Agentic System.
Serves both the API endpoints and the frontend SPA.
"""
import sys
import os
from pathlib import Path

# Ensure project root is in path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from agentic_code.agents.orchestrator import process_query
from agentic_code.agents.caching_agent import clear_history
from agentic_code.agents.feedback_agent import submit_feedback
from agentic_code.tools.gcs_tools import generate_signed_url

app = FastAPI(title="HD SKYE Agentic System")

# ─── Static Files ────────────────────────────────────────────────────────────
STATIC_DIR = Path("/app/dist")
if not STATIC_DIR.exists():
    STATIC_DIR = Path(__file__).parent / "frontend" / "dist"

if STATIC_DIR.exists() and (STATIC_DIR / "assets").exists():
    app.mount("/assets", StaticFiles(directory=str(STATIC_DIR / "assets")), name="static-assets")

# ─── CORS ────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── Request Models ──────────────────────────────────────────────────────────

class QueryRequest(BaseModel):
    question: str
    session_id: str = "default"
    teams_metadata: dict = None
    data_scope: str = "regional"


class FeedbackRequest(BaseModel):
    session_id: str
    helpful: bool
    comment: str = ""


# ─── API Endpoints ───────────────────────────────────────────────────────────

@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.post("/chat")
def chat(request: QueryRequest):
    """Main chat endpoint — runs the full agentic pipeline."""
    return process_query(
        question=request.question,
        session_id=request.session_id,
        teams_metadata=request.teams_metadata,
        data_scope=request.data_scope,
    )


@app.post("/new-chat")
def new_chat(request: QueryRequest):
    clear_history(request.session_id)
    return {"status": "success", "message": f"History cleared for session {request.session_id}"}


@app.post("/feedback")
def feedback(request: FeedbackRequest):
    return submit_feedback(
        session_id=request.session_id,
        helpful=request.helpful,
        comment=request.comment,
    )


@app.get("/documents/{filename}")
def get_document(filename: str):
    try:
        url = generate_signed_url(filename)
        return RedirectResponse(url=url)
    except Exception as e:
        return {"error": f"Could not generate access link: {e}"}


@app.get("/agents")
def list_agents_endpoint():
    """List all registered agents and their descriptions."""
    from agentic_code.agents.agent import AGENT_REGISTRY
    return {
        name: {"description": agent.description}
        for name, agent in AGENT_REGISTRY.items()
    }


# ─── Frontend Serving ────────────────────────────────────────────────────────

@app.get("/")
async def serve_index():
    if not STATIC_DIR.exists():
        return HTMLResponse("<h1>Frontend not built</h1><p>Run 'cd frontend && npm run build'</p>", status_code=404)
    index = STATIC_DIR / "index.html"
    return FileResponse(str(index)) if index.exists() else HTMLResponse("<h1>index.html not found</h1>", status_code=404)


@app.get("/{path:path}")
async def serve_frontend(path: str):
    if path in ("healthz",):
        return {"error": "Not found"}
    if not STATIC_DIR.exists():
        return HTMLResponse("<h1>Frontend not built</h1>", status_code=404)
    file_path = STATIC_DIR / path
    if file_path.exists() and file_path.is_file():
        return FileResponse(str(file_path))
    index = STATIC_DIR / "index.html"
    return FileResponse(str(index)) if index.exists() else HTMLResponse("<h1>Not found</h1>", status_code=404)
