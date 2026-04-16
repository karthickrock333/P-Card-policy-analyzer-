# HD SKYE — P-Card Policy Analyzer 2.0

**AI-Powered Procurement Card Policy Assistant** — A multi-agent RAG system that answers P-Card (Procurement Card) policy questions and classifies transactions as Allowable / Not Allowable using Google Gemini, with strict gold-source enforcement and multilingual support.

---

## Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Agents](#agents)
- [Tools](#tools)
- [Pipeline Flow](#pipeline-flow)
- [Gold-Source Logic](#gold-source-logic)
- [Transaction Classification](#transaction-classification)
- [Frontend](#frontend)
- [API Endpoints](#api-endpoints)
- [Environment Variables (.env)](#environment-variables-env)
- [Setup & Installation](#setup--installation)
- [Deployment](#deployment)
- [Infrastructure](#infrastructure)

---

## Overview

P-Card Policy Analyzer 2.0 is a specialized AI assistant built on a **multi-agent agentic architecture** using Google's Agent Development Kit (ADK). It serves two primary functions:

1. **Policy Q&A** — Answers procurement card policy questions using RAG with strict source control
2. **Transaction Classification** — Classifies expense transactions as Allowable / Not Allowable / Needs Review using policy context

### Key Capabilities

- **Strict Gold-Source Enforcement** — Primary answers sourced exclusively from `PCard_Allowable_NonAllowable.png`; secondary PDFs included only when footnote markers `(*)` or `(**)` are detected
- **Footnote-Triggered Deep Dive** — `(*)` triggers Global Employee Gift Policy; `(**)` triggers Third Party Gifts/Travel Policy
- **Zero-Leaking Fallback** — If no relevant policy chunk is found, responds with fallback email (`CorporateCard@hitachidigital.com`) instead of hallucinating
- **Transaction Classification** — Batch (Excel upload) and single-transaction classification against policy context via LLM
- **Multilingual Support** — Auto-detects user language, translates queries to English for retrieval, translates answers back (preserves Markdown)
- **Structured Responses** — 3-part format: Direct answer → Short contextual summary → Original policy data with source attribution
- **Role-Based Access Control** — Resolves user identity and roles (IC / Manager / VP / Executive) from BigQuery
- **Conversation History** — Maintains last 10 turns per session in Redis for follow-up context

---

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                   React SPA Frontend (Vite)                  │
│               Served from same origin (FastAPI)              │
└──────────────────────────┬───────────────────────────────────┘
                           │
                           ▼
          ┌────────────────────────────────┐
          │    FastAPI Backend (main.py)   │
          │        Port 8080 (Cloud Run)   │
          └────────────────┬───────────────┘
                           │
          ┌────────────────┼────────────────┐
          │                │                │
          ▼                ▼                ▼
     Chat Pipeline    Classification    Document
     (Orchestrator)   (Batch/Single)    Serving
          │
          └──► 16 Agents (ADK-based) ──► Tools & External Services
               • Query Understanding       • Vertex AI (Gemini 2.5 Flash)
               • Guardrails                • Matching Engine (Vector Search)
               • Access Control            • Firestore (chunk store)
               • Retrieval                 • BigQuery (user/role data)
               • Reranking                 • Redis (caching layer)
               • Generation                • GCS (policy documents)
               • Translation               • Document AI (OCR)
               • Post-Validation           • Cloud Translation API
               • Classification
               • Caching, Feedback, Observability
               • Embedding, Parsing, Indexing, Ingestion
```

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| **Backend Framework** | FastAPI + Uvicorn |
| **Agent Framework** | Google ADK (Agent Development Kit) `>=0.4.0` |
| **LLM** | Google Gemini 2.5 Flash (via Vertex AI) |
| **Embeddings** | Vertex AI `text-embedding-004` (768-dim) |
| **Vector Search** | Vertex AI Matching Engine |
| **Document Store** | Google Cloud Firestore |
| **User Data** | Google BigQuery (employee snapshots, manager hierarchy, VP/exec roles) |
| **Cache** | Redis (conversation history, search results, user profiles) |
| **Object Storage** | Google Cloud Storage (policy PDFs, images, signed URLs) |
| **OCR** | Google Document AI (PDF/form parsing) |
| **Translation** | Gemini LLM-based + Google Cloud Translation API |
| **Frontend** | React 19 + Vite + npm |
| **Containerization** | Docker (multi-stage: Node 20 builder → Python 3.11-slim) |
| **Deployment** | Google Cloud Run |
| **CI/CD** | Google Cloud Build |
| **Language** | Python 3.11 (backend), JavaScript/JSX (frontend) |

### Python Dependencies

| Package | Purpose |
|---------|---------|
| `google-adk>=0.4.0` | Google Agent Development Kit |
| `google-cloud-aiplatform` | Vertex AI (LLM, embeddings, vector search) |
| `google-cloud-firestore` | Document chunk storage |
| `google-cloud-bigquery` | User/role data queries |
| `google-cloud-storage` | Policy document access & signed URLs |
| `google-cloud-translate` | Language translation |
| `google-cloud-documentai` | OCR & form parsing |
| `google-cloud-logging` | Structured logging |
| `google-cloud-discoveryengine` | Discovery engine integration |
| `fastapi` | Web framework |
| `uvicorn[standard]` | ASGI server |
| `pydantic>=2.0.0` | Request/response validation |
| `redis` | Cache client |
| `pypdf` | PDF text extraction |
| `python-docx` | DOCX text extraction |
| `openpyxl` | Excel file reading (transaction classification) |
| `langdetect` | Language detection |
| `httpx` | Async HTTP client |
| `python-dotenv` | Environment variable loading |
| `python-multipart` | File upload handling |

### Frontend Dependencies

| Package | Purpose |
|---------|---------|
| `react@^19.2.0` | UI framework |
| `react-dom@^19.2.0` | DOM rendering |
| `react-markdown@^10.1.0` | Markdown rendering in chat |
| `remark-gfm@^4.0.1` | GitHub Flavored Markdown (tables, strikethrough) |
| `uuid@^13.0.0` | Session ID generation |
| `vite` | Build tool & dev server |
| `eslint` | Code linting |

---

## Project Structure

```
p-card-policy-agent/
├── main.py                    # FastAPI app entry point & route definitions
├── config.py                  # All configuration & environment variable loading
├── requirements.txt           # Python dependencies
├── Dockerfile                 # Multi-stage Docker build (Node + Python)
├── deploy.config.yaml         # Cloud Run deployment configuration
├── __init__.py                # Package init
│
├── agents/                    # All 16 agents + orchestrator (ADK-based)
│   ├── __init__.py
│   ├── agent.py               # Agent registry (name → agent mapping)
│   ├── orchestrator.py        # Main pipeline orchestrator (v3.0 parallel)
│   ├── access_control_agent.py
│   ├── query_understanding_agent.py
│   ├── guardrails_agent.py
│   ├── embedding_agent.py
│   ├── retrieval_agent.py
│   ├── reranking_agent.py
│   ├── generation_agent.py
│   ├── translation_agent.py
│   ├── post_validation_agent.py
│   ├── caching_agent.py
│   ├── feedback_agent.py
│   ├── observability_agent.py
│   ├── classification_agent.py
│   ├── parsing_chunking_agent.py
│   ├── indexing_agent.py
│   └── ingestion_agent.py
│
├── tools/                     # Shared utility modules
│   ├── __init__.py
│   ├── bq_tools.py            # BigQuery queries (user profile, roles)
│   ├── gcs_tools.py           # GCS operations (upload, signed URLs)
│   ├── embedding_tools.py     # Vertex AI embedding generation
│   ├── cache_tools.py         # Redis wrapper (JSON cache, lists)
│   └── opco_tools.py          # OPCO classification, P-Card/holiday detection
│
├── frontend/                  # React SPA
│   ├── package.json
│   ├── vite.config.js
│   ├── index.html
│   ├── eslint.config.js
│   ├── public/
│   └── src/
│       ├── App.jsx            # Main chat component
│       ├── App.css            # Styles
│       ├── main.jsx           # React entry point
│       ├── index.css          # Global styles
│       └── assets/
│           └── skye_logo.jpg
│
├── doc/                       # Policy documents (gold sources)
│   ├── PCard_Allowable_NonAllowable.png     # PRIMARY gold source
│   ├── Global Corporate Card Program Policy 1.pdf
│   ├── Global Employee Gift and Celebration Policy v.2.1.pdf
│   ├── Third Party Gifts Travel and Entertainment Policy.pdf
│   ├── P-Card_Data_HD_&_DS_US__PCARD_expense_report_details.xlsx
│   └── ...
│
├── deploy/                    # CI/CD infrastructure
│   ├── deploy.sh              # Cloud Run deployment script
│   ├── cloudbuild.yaml        # Cloud Build pipeline
│   └── README.md              # Deployment documentation
│
├── env/                       # Environment configs (per deployment)
│   └── prod.yaml              # Production Cloud Run config
│
└── test/                      # Test files
```

---

## Agents

The system uses **16 modular agents**, each handling a single responsibility:

| # | Agent | Purpose |
|---|-------|---------|
| 1 | **Query Understanding** | Detects language (langdetect + Cloud Translate), translates to English, extracts intent, handles greetings/follow-ups, expands abbreviations, classifies response mode (concise/detailed) |
| 2 | **Guardrails** | Pre-flight validation: blocks Hitachi Vantara queries (out-of-scope), P-Card permission gating, greeting early return |
| 3 | **Access Control** | Resolves user identity from BigQuery, determines home location, builds role matrix (`is_manager`, `is_vp`, `is_executive`, `is_super_admin`), computes allowed regions |
| 4 | **Embedding** | Generates 768-dim vector embeddings using Vertex AI `text-embedding-004` for query and document encoding |
| 5 | **Retrieval** | Vector search via Vertex AI Matching Engine → hydrates chunk IDs from Firestore. Includes Redis caching for repeated queries |
| 6 | **Reranking** | Filters and sorts results by rank score (top 10), builds OPCO context notes, formats context text for generation |
| 7 | **Generation** | Synthesizes P-Card policy answer using Gemini 2.5 Flash with master prompt, conversation history, region context, and OPCO labeling |
| 8 | **Translation** | Translates English answer to user's detected language via Gemini LLM (preserves Markdown formatting) |
| 9 | **Post-Validation** | Validates answer quality, detects "no-info" responses, attributes sources (distinguishes gold source vs secondary policies) |
| 10 | **Classification** | Batch transaction classification: retrieves policy context → batches transactions (20/batch) → LLM classifies as ALLOWABLE / NOT_ALLOWABLE / NEEDS_REVIEW |
| 11 | **Caching** | Manages conversation history in Redis (last 10 turns per session): `get_conversation_history()`, `save_conversation_turn()`, `clear_history()` |
| 12 | **Feedback** | Stores user feedback (thumbs up/down + comments) to Firestore `user_feedback` collection with timestamps |
| 13 | **Observability** | Structured logging: `log_agent_step()`, `log_user_context()`, `time_logger` decorator for pipeline timing |
| 14 | **Parsing & Chunking** | Document parsing (PDF via pypdf/Document AI OCR, DOCX via python-docx) and intelligent text chunking (1000 chars, 150 overlap) |
| 15 | **Indexing** | Manages Vertex AI Matching Engine index lifecycle: `get_index_status()`, `update_index()` (upsert vectors) |
| 16 | **Ingestion** | End-to-end document ingestion: parse → chunk → embed → Firestore store → vector index upsert |

All agents are registered in `agents/agent.py` under the `AGENT_REGISTRY` dictionary.

---

## Tools

Shared utility modules used by agents:

| Tool Module | Description |
|-------------|-------------|
| **bq_tools.py** | BigQuery queries: fetch user profile (name, country, location, job title, department), check manager/VP/executive status, get direct reports and their countries. Uses 24h caching. Supports 2-level hierarchy traversal for VPs. |
| **gcs_tools.py** | GCS operations: upload/download blobs, list blobs by prefix, generate v4 signed URLs (15-min expiry) for policy document access. |
| **embedding_tools.py** | Vertex AI text-embedding-004 wrapper: generates 768-dim embeddings with batching (up to 100 texts/call) + retry logic (3 attempts with exponential backoff). |
| **cache_tools.py** | Redis wrapper with JSON serialization, thread-safe operations, graceful fallback if Redis is unavailable. Supports key-value, list (FIFO, trimmed to 10 entries), and delete operations. |
| **opco_tools.py** | Operating company (OPCO) classification: detects HDS, GlobalLogic, HD, HV entities from text. P-Card query/file detection. Holiday query/file detection. HV source filtering. OPCO context note builder. |

---

## Pipeline Flow

The orchestrator runs a **7-phase parallel pipeline** (v3.0):

```
Phase 1: Parallel Startup
  ├─ Translation detection (is the query in a non-English language?)
  ├─ Conversation history fetch (Redis)
  └─ Explicit language detection

Phase 2: Parallel Retrieval
  ├─ Query embedding (Vertex AI text-embedding-004)
  └─ RAG vector search (Matching Engine + Firestore hydration)

Phase 3: Parallel Processing
  ├─ Embedding refinement
  ├─ Guardrails check (greeting? HV? permission?)
  └─ Query understanding (intent, entities, abbreviations)

Phase 4: Sequential — Reranking & Filtering
  └─ Apply strict P-Card source rules (see Gold-Source Logic)
  └─ Sort by rank score → Top 10 → Build context text

Phase 5: Sequential — Generation & Translation
  └─ Gemini 2.5 Flash answer synthesis → Translate if non-English

Phase 6: Sequential — Post-Processing
  ├─ Source validation & attribution
  └─ Follow-up question suggestions

Phase 7: Sequential — Finalize
  ├─ Save conversation turn to Redis
  └─ Format final response with sources & suggestions
```

---

## Gold-Source Logic

The P-Card pipeline enforces **strict source control** to prevent policy leakage:

```
┌─────────────────────────────────────────────────────────┐
│                   RETRIEVAL RESULTS                     │
└──────────────────────────┬──────────────────────────────┘
                           │
                           ▼
              ┌─── PNG chunks found? ───┐
              │                         │
             YES                        NO
              │                         │
              ▼                         ▼
    Use PNG as primary          Return EMPTY list
    gold source                 (triggers fallback email:
              │                  CorporateCard@hitachidigital.com)
              │
    ┌─── Contains (*) marker? ───┐
    │                            │
   YES                           NO
    │                            │
    ▼                            │
  + Include "Global Employee     ├─── Contains (**) marker? ───┐
    Gift & Celebration Policy"   │                             │
                                YES                            NO
                                 │                             │
                                 ▼                             ▼
                      + Include "Third Party        PNG only
                        Gifts/Travel Policy"        (no secondary sources)
```

### Source Documents

| Document | Role | Trigger |
|----------|------|---------|
| `PCard_Allowable_NonAllowable.png` | **Primary gold source** | Always used when found |
| `Global Employee Gift and Celebration Policy v.2.1.pdf` | Secondary | Only when `(*)` footnote detected |
| `Third Party Gifts Travel and Entertainment Policy.pdf` | Secondary | Only when `(**)` footnote detected |
| `Global Corporate Card Program Policy 1.pdf` | Reference | Available but not auto-included |

---

## Transaction Classification

The system can classify P-Card expense transactions against policy:

### Batch Classification (Excel Upload)

1. Upload an Excel file with transaction data via `POST /classify/upload`
2. The **Classification Agent** retrieves relevant policy context from the vector DB
3. Transactions are batched (20 per batch) and sent to Gemini LLM
4. Each transaction is classified as:
   - **ALLOWABLE** — Permitted under P-Card policy
   - **NOT_ALLOWABLE** — Prohibited under P-Card policy
   - **NEEDS_REVIEW** — Requires manual review
5. Returns summary statistics + classified transactions

### Single Transaction

```json
POST /classify/single
{
  "description": "Office supplies from Staples",
  "amount": 150.00,
  "merchant": "Staples"
}
```

Returns classification result with policy justification.

---

## Frontend

React 19 SPA served from the same FastAPI origin.

### Features
- Real-time chat interface with message history
- Markdown rendering with GFM support (tables, strikethrough, lists)
- Source document linking (clickable links to policy documents via signed URLs)
- Suggested follow-up questions (clickable chips)
- Feedback mechanism (thumbs up/down with optional comment form)
- Session management via UUID
- SKYE logo branding
- Auto-scrolling chat window
- Loading state during API calls
- Error handling with user-friendly messages

### Dev Server

```bash
cd frontend
npm install
npm run dev     # Starts Vite dev server with proxy to backend at :8080
```

The Vite dev server proxies API calls (`/chat`, `/new-chat`, `/feedback`, `/documents`, `/healthz`, `/agents`) to `http://localhost:8080`.

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/chat` | Main P-Card policy chat (agentic pipeline) |
| `POST` | `/classify` | Classify all transactions from Excel file |
| `POST` | `/classify/upload` | Upload Excel file & classify transactions |
| `POST` | `/classify/single` | Classify a single transaction in real-time |
| `POST` | `/new-chat` | Clear conversation history for a session |
| `POST` | `/feedback` | Submit user feedback (helpful/not helpful + comment) |
| `GET` | `/healthz` | Health check |
| `GET` | `/documents/{filename}` | Generate signed GCS URL for policy documents |
| `GET` | `/agents` | List all registered agents with descriptions |
| `GET` | `/` | Serve React SPA |
| `GET` | `/{path:path}` | Catch-all for frontend SPA routing |

### Chat Request

```json
{
  "question": "Can I use my P-Card for office supplies?",
  "session_id": "abc-123",
  "teams_metadata": { "name": "John", "email": "john@company.com" },
  "data_scope": "regional"
}
```

### Chat Response

```json
{
  "answer": "**Yes, office supplies are allowable on your P-Card.**\n\nAccording to the P-Card Allowable/Non-Allowable policy...",
  "response_time_seconds": 2.15,
  "sources": [
    { "title": "PCard_Allowable_NonAllowable.png", "score": 0.92 }
  ],
  "source_links": {
    "PCard_Allowable_NonAllowable.png": "/documents/PCard_Allowable_NonAllowable.png"
  },
  "suggested_questions": [
    "What is the single transaction limit?",
    "Are gift cards allowable on P-Card?"
  ]
}
```

### Single Transaction Classification

```json
POST /classify/single
{
  "description": "Team dinner at restaurant",
  "amount": 450.00,
  "merchant": "Restaurant XYZ"
}
```

---

## Environment Variables (.env)

The application loads environment variables from `.env` file using `python-dotenv`.

### .env File Structure

```env
# =============================================================================
# Google Cloud Platform
# =============================================================================
PROJECT_ID=your-gcp-project-id
REGION=us-central1
GCS_BUCKET_NAME=your-gcs-bucket
GCS_PREFIX=pdf/

# =============================================================================
# Vertex AI Vector Search (Matching Engine)
# =============================================================================
INDEX_ID=your-matching-engine-index-id
INDEX_ENDPOINT_ID=projects/PROJECT_NUM/locations/REGION/indexEndpoints/ENDPOINT_ID
DEPLOYED_INDEX_ID=rag_hr_deployed_index

# =============================================================================
# Firestore (Document Chunk Store)
# =============================================================================
FIRESTORE_DATABASE=(default)
FIRESTORE_COLLECTION=hr_policy_chunks

# =============================================================================
# BigQuery Tables (User & Role Data)
# =============================================================================
BQ_CREDENTIALS_PATH=auth2.json
BQ_USER_SNAPSHOT_TABLE=project.dataset.worker_snapshot_table
BQ_MANAGER_SNAPSHOT_TABLE=project.dataset.manager_snapshot_table
BQ_GBLC_LIFECYCLE_TABLE=project.dataset.gblc_lifecycle_table
BQ_GBLC_JOB_MAP_TABLE=project.dataset.gblc_job_map_table

# =============================================================================
# Document AI (OCR & Form Parsing)
# =============================================================================
DOCUMENT_AI_OCR_ID=your-ocr-processor-id
DOCUMENT_AI_FORM_PARSER_ID=your-form-parser-id
DOCUMENT_AI_LOCATION=us

# =============================================================================
# Redis Cache
# =============================================================================
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_PASSWORD=

# =============================================================================
# LLM & Embedding Models
# =============================================================================
LLM_MODEL=gemini-2.5-flash
EMBEDDING_MODEL=text-embedding-004

# =============================================================================
# Application Settings
# =============================================================================
TENANT=hd-skye
SUPER_ADMIN_COLLECTION=super_admins

# =============================================================================
# Google Application Credentials (for local development)
# =============================================================================
GOOGLE_APPLICATION_CREDENTIALS=path/to/service-account.json
```

---

## Setup & Installation

### Prerequisites

- Python 3.11+
- Node.js 20+ (or npm)
- Redis server (local or remote)
- Google Cloud project with Vertex AI, Firestore, BigQuery, GCS enabled
- GCP service account credentials

### Quick Start

```bash
# 1. Clone the repository
git clone https://github.com/karthickrock333/P-Card-policy-analyzer-.git
cd P-Card-policy-analyzer-

# 2. Create virtual environment & install dependencies
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS/Linux
pip install -r requirements.txt

# 3. Create .env file (copy the structure above and fill in your values)
# See "Environment Variables" section for all required variables

# 4. Set Google credentials
set GOOGLE_APPLICATION_CREDENTIALS=path\to\service-account.json    # Windows
export GOOGLE_APPLICATION_CREDENTIALS=path/to/service-account.json # Linux/Mac

# 5. Start Redis (if running locally)
redis-server --daemonize yes

# 6. Build frontend
cd frontend
npm install
npm run build
cd ..

# 7. Start the API server
uvicorn main:app --host 0.0.0.0 --port 8080 --reload
```

### Docker

```bash
# Build
docker build -t pcard-policy-agent .

# Run
docker run -p 8080:8080 \
  --env-file .env \
  pcard-policy-agent
```

---

## Deployment

### Cloud Run Configuration

From `deploy.config.yaml`:

| Setting | Value |
|---------|-------|
| Service Name | `hd1d-pcard-policy-analyser-agent` |
| Port | 8080 |
| Memory | 2 Gi |
| CPU | 2 |
| Min Instances | 0 (scales to zero) |
| Max Instances | 10 |
| Request Timeout | 300s |
| Concurrency | 100 requests/instance |
| CPU Throttling | Disabled (always-on CPU) |
| Session Affinity | Enabled |
| Ingress | All traffic |

### Docker Build (Multi-Stage)

1. **Stage 1 — Frontend Builder** (`node:20-alpine`): Builds React SPA with npm + Vite
2. **Stage 2 — Production** (`python:3.11-slim`): Installs Python deps, copies built frontend, runs Uvicorn on port 8080

### Deployment Script

```bash
# Deploy to production
./deploy/deploy.sh hd1d-pcard-policy-analyser-agent prod

# Dry run (preview without deploying)
./deploy/deploy.sh hd1d-pcard-policy-analyser-agent prod --dry-run

# Deploy to UAT
./deploy/deploy.sh hd1d-pcard-policy-analyser-agent uat
```

### Cloud Build Pipeline (`deploy/cloudbuild.yaml`)

1. **build-image** — Docker build with dynamic build args
2. **push-image** — Push to Artifact Registry
3. **deploy-service** — `gcloud run deploy` with full configuration

### Health Check

```
GET /healthz → 200 OK
```

---

## Infrastructure

### Google Cloud Services Used

| Service | Purpose |
|---------|---------|
| **Vertex AI** | Gemini 2.5 Flash LLM, text-embedding-004, Matching Engine (vector search) |
| **Cloud Firestore** | P-Card policy document chunks storage |
| **BigQuery** | Employee data (user snapshots, manager hierarchy, VP/exec roles, job families) |
| **Cloud Storage (GCS)** | Policy documents (PDFs, PNGs), signed URL generation for frontend |
| **Cloud Run** | Serverless container deployment |
| **Cloud Build** | CI/CD pipeline for automated builds and deployments |
| **Document AI** | OCR processor + form parser for document ingestion |
| **Cloud Logging** | Structured application logs |
| **Cloud Translation** | Backup translation service |
| **Redis (Memorystore)** | Caching layer (conversation history, search results, user profiles) |
| **Artifact Registry** | Docker image storage |

### Key Architectural Patterns

1. **Modularity** — Each of the 16 agents handles exactly one responsibility
2. **Parallelization** — Phases 1-3 run tasks in parallel for lower latency
3. **Strict Source Control** — Gold-source enforcement prevents policy leakage and hallucination
4. **Graceful Degradation** — Fallback to `CorporateCard@hitachidigital.com` instead of uncertain answers
5. **Role-Aware** — Access control + region-based filtering from BigQuery user data
6. **Multilingual** — Language detection, translation, and Markdown preservation
7. **Caching** — Redis-backed caching for search results, conversation history, and user profiles

---

## License

This project is proprietary and confidential.
   pip install -r requirements.txt
   cd frontend && npm install
   ```

2. **Authentication**:
   Ensure `auth.json` (Service Account Key) is present in the project root and `GOOGLE_APPLICATION_CREDENTIALS` is set.

3. **Run the App**:
   ```bash
   uvicorn main:app --host 0.0.0.0 --port 8080 --reload
   ```

---

## 📁 Repository Structure

- `agents/`: Core agent logic (Orchestrator, Retrieval, Caching, etc.)
- `frontend/`: React/Vite frontend source code.
- `doc/`: Policy source documents and generated reports.
- `tools/`: Helper utilities for GCS, BigQuery, and Firestore.
- `main.py`: Entry point for the FastAPI service.
