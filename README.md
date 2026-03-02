# HD SKYE — Multi-Agent RAG System (Google ADK)

## Architecture Overview

```
┌──────────────────────────────────────────────────────────────────────┐
│                        ORCHESTRATOR AGENT                            │
│                    (Google ADK RootAgent)                            │
└────────────────────────────┬─────────────────────────────────────────┘
                             │ delegates to
     ┌───────────────────────┼──────────────────────────────┐
     ▼                       ▼                              ▼
┌──────────────┐   ┌─────────────────────┐    ┌────────────────────────┐
│  INGESTION   │   │   QUERY PIPELINE    │    │    SUPPORT AGENTS      │
│  PIPELINE    │   │   PIPELINE          │    │                        │
│              │   │                     │    │  ✦ CachingAgent        │
│ ✦ IngestionA │   │ ✦ TranslationAgent  │    │  ✦ ObservabilityAgent  │
│ ✦ ParsingA   │   │ ✦ QueryUnderstandA  │    │  ✦ FeedbackAgent       │
│ ✦ EmbeddingA │   │ ✦ RetrievalAgent    │    │                        │
│ ✦ IndexingA  │   │ ✦ ReRankingAgent    │    └────────────────────────┘
└──────────────┘   │ ✦ GuardrailsAgent   │
                   │   (Model Armor)     │
                   │ ✦ GenerationAgent   │
                   │ ✦ PostValidatorAgent│
                   └─────────────────────┘
```

## Agents Summary

| Agent | Role |
|---|---|
| `IngestionAgent` | Downloads files from GCS, triggers pipeline |
| `ParsingChunkingAgent` | Reads PDF/DOCX via DocAI, splits into chunks |
| `EmbeddingAgent` | Calls Vertex AI `text-embedding-004` |
| `IndexingAgent` | Upserts to Vertex AI Matching Engine + Firestore |
| `TranslationAgent` | Detect language, translate to EN via Cloud Translate |
| `QueryUnderstandingAgent` | Classify intent, rewrite query, extract region, detect follow-up |
| `RetrievalAgent` | Vector search across multiple indexes |
| `ReRankingAgent` | Vertex AI Discovery Engine Ranking API |
| `GuardrailsAgent` | **Two-layer security**: Local patterns + Google Model Armor |
| `GenerationAgent` | Gemini 2.5 Flash — generate final answer |
| `PostValidationAgent` | Validate answer has no hallucinations / fallback phrases |
| `CachingAgent` | Redis read/write for vector results & chat history |
| `ObservabilityAgent` | Structured logging, latency tracking |
| `FeedbackAgent` | Save thumbs up/down + comments to Firestore |

## Local Setup

### Prerequisites
```bash
# 1. Python 3.11+
python -m venv .venv && source .venv/bin/activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Google ADK
pip install google-adk

# 4. Redis (local)
docker run -d -p 6379:6379 redis:7

# 5. Auth
gcloud auth application-default login
```

### Environment
```bash
cp .env.example .env
# Fill in your GCP values
```

### Run Backend
```bash
# Via ADK CLI (recommended for local dev)
cd backend
adk api_server --port 8000

# OR via FastAPI directly
uvicorn backend.api.main:app --reload --port 8000
```

### Run Frontend
```bash
cd frontend
npm install
npm run dev     # http://localhost:5173
```

### Run Tests
```bash
pytest tests/ -v
```

### ADK Web UI (local agent debugging)
```bash
cd backend
adk web           # http://localhost:8080
```

## GCP Services Used
- **Vertex AI Matching Engine** — vector index
- **Firestore** — chunk metadata storage
- **Cloud Storage** — document storage
- **Vertex AI Generative Models** — Gemini 2.5 Flash
- **Vertex AI Text Embeddings** — text-embedding-004
- **Cloud Translate API** — multilingual support
- **Discovery Engine Ranking API** — semantic reranking
- **Document AI** — PDF/form parsing
- **Google Model Armor** — guardrails & content safety
- **Redis** — caching layer
