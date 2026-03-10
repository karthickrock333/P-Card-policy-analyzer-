# HD SKYE - P-Card Policy Analyzer 2.0

HD SKYE is an AI-powered agentic system designed to analyze corporate policies, with a primary focus on P-Card (Procurement Card) allowable and non-allowable expenses. It provides concise, strictly-sourced answers to employee queries to ensure compliance and reduce overhead for corporate card teams.

## 🚀 Key Features

### 1. Strict P-Card Logic (v2.1)
- **Primary Source First**: The system strictly prioritizes `PCard_Allowable_NonAllowable.png` as the single source of truth for all P-Card queries.
- **Footnote-Triggered Deep Dive**: Secondary policy documents (e.g., Global Employee Gift Policy, Third Party Gifts & Travel Policy) are ONLY referenced if the primary summary contains explicit footnote markers (`*` or `**`) related to the query.
- **Zero-Leaking Fallback**: If a query is not found in the P-Card summary tables, the system avoids hallucination and redirects the user to `CorporateCard@hitachidigital.com` immediately.

### 2. Structured & Multilingual Responses
- **3-Part Format**:
    1. **Direct Answer**: A one-sentence bottom-line ("Yes", "No", or "Conditional").
    2. **Short Summary**: A 2-3 sentence explanation for human understanding.
    3. **Original Policy Data**: Raw text snippets for auditability.
- **Auto-Translation**: Automatically detects the user's input language and responds in the same language.

### 3. Automated Q&A Reporting
- Built-in tools to extract questions from `.docx` files and generate large-scale Q&A summary reports in text format.

---

## 🛠 Tech Stack

- **Backend**: Python 3.11, FastAPI, Uvicorn
- **Frontend**: Node.js 20, Vite (served as a single-page application)
- **AI/ML**: Google Vertex AI (Gemini 2.0 Flash, Text Embeddings)
- **Data & Storage**:
    - **Firestore**: Vector metadata and chunk storage.
    - **Google Cloud Storage**: Source document hosting.
    - **BigQuery**: Employee and organizational metadata.
    - **Redis**: Session and conversation history caching.

---

## 📦 Deployment

The project is configured for containerized deployment (e.g., Google Cloud Run).

### Deployment Configuration
- **Dockerfile**: Optimized for production, building the frontend assets and serving the FastAPI backend.
- **deploy.config.yaml**: Defines resource limits (2Gi Memory, 2 CPU), service name (`hd1d-skye-agent`), and security settings (IAP enabled).

### Environment Variables
Required variables in `.env`:
- `PROJECT_ID`: Your GCP Project ID.
- `REGION`: Deployment region (default: `us-central1`).
- `LLM_MODEL`: `gemini-2.0-flash`.
- `GCS_BUCKET_NAME`: Bucket where policy documents are stored.

---

## 💻 Local Development

1. **Install Dependencies**:
   ```bash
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
