# Backend - Vidhoor Legal Copilot

## Offline backend tests

From the repository root, activate the existing `vidhoor` Conda environment and run `python -B -m backend.tests.run_offline`. This entry point installs the guard before pytest starts and excludes operational scripts and live integrations. It confines test writes and SQLite storage to disposable paths and blocks ordinary Python networking, subprocesses and guarded provider entry points. The guard is intended for trusted tests. It does not replace operating-system isolation for arbitrary native code. See [the Phase 0A.0 remediation report](../PHASE_0A_0_REMEDIATION_REPORT.md) for the verified boundary and probe results.

FastAPI backend for legal chat, retrieval, drafting, OCR/FIR analysis, evidence handling, and chat history persistence.

## Tech Stack

- FastAPI + Uvicorn
- Qdrant (hybrid dense+sparse legal retrieval with BGE-M3 + BGE reranker)
- Oracle DB (`oracledb`) for sessions/messages/evidence/drafts
- Groq LLM via `langchain-groq`
- Presidio for PII masking
- BeautifulSoup + requests for live Indian Kanoon link extraction

## Folder Structure

- `main.py` — API entrypoint and core request orchestration
- `qdrant_manager.py` — Qdrant collection lifecycle, ingestion, and hybrid retrieval
- `services/legal_embeddings.py` — BGE-M3 dense + sparse embedding helpers
- `services/legal_reranker.py` — BGE reranker for citation reranking
- `database.py` — Oracle repositories + schema initialization
- `llm_engine.py` — legal/general generation pipelines and prompting
- `pii_vault.py` — masking/unmasking sensitive user data
- `ingest_legal_resources.py` — Qdrant-only ingestion utility for statutes/cases from `data/`
- `ingest_constitution.py` — Constitution-focused Qdrant ingestion helper
- `docker-compose.qdrant.yml` — local Qdrant service
- `requirements.txt` — Python dependencies
- `services/`
  - `indian_kanoon_live.py` — live case-link extraction + relevance scoring
  - `ocr_vision.py` — OCR workflow utilities
  - `translate_helsinki.py` — translation pipeline helpers
  - `draft_exporter.py` — draft export helpers (PDF/DOCX)
  - `draft_mailer.py` — SMTP delivery helpers
- `data/` — legal source files used for ingestion. Never served or deployed
- `public_legal/` — copies of public statutes served at `/legal`, limited to `public_corpus_manifest.txt`
- `private_data/` — local SQLite database
  - `Case/` — case-law source documents
  - statute PDFs (BNS, BNSS, BSA, Constitution, etc.)
- `wallet/` — Oracle wallet/config files
- `__pycache__/` — Python bytecode cache

## Setup

```bash
cd backend
conda activate vidhoor
pip install -r requirements.txt
```

## Run Services

### Start Qdrant

```bash
docker compose -f docker-compose.qdrant.yml up -d
python scripts/diag_qdrant.py
```

### Ingest legal resources (maintenance only)

```bash
python ingest_legal_resources.py --input-dir data --resource-category auto --status active --ocr-fallback
```

### Run API

```bash
python -m uvicorn main:app --host 127.0.0.1 --port 8001 --reload
```

> **Windows VPN note:** If you see `WinError 10013`, your VPN/endpoint-security agent is blocking the loopback bind. Workaround: use `BACKEND_HOST=0.0.0.0` and/or change `BACKEND_PORT` (e.g. `9000`).

## Key API Endpoints

- `GET /` — health check
- `POST /api/chat` — primary chat endpoint
- `POST /api/drafts/generate` — generate legal draft
- `POST /api/drafts/{draft_id}/email` — email a draft
- `GET /api/drafts` — list drafts
- `GET /api/drafts/{draft_id}` — get draft by id
- `GET /api/drafts/{draft_id}/export` — export PDF/DOCX
- `POST /api/fir/analyze` — OCR + legal analysis flow
- `GET /api/evidence` — list evidence
- `GET /api/evidence/{evidence_id}` — fetch encrypted evidence payload
- `GET /api/history/sessions` — list chat sessions
- `GET /api/history/sessions/{session_id}` — list session messages
- `DELETE /api/history/sessions/{session_id}` — delete session

## Required Environment Variables

### Core

- `GROQ_API_KEY`
- `BACKEND_HOST` (default `0.0.0.0`)
- `BACKEND_PORT` (default `8001`)

### Qdrant

- `QDRANT_HOST` (default `127.0.0.1`)
- `QDRANT_PORT` (default `6333`)
- `QDRANT_GRPC_PORT` (default `6334`)
- `QDRANT_COLLECTION` (default `indian_law_v2`)
- `QDRANT_PREFER_GRPC` (default `true`)

### Oracle

- `ORACLE_USER`, `ORACLE_PASSWORD`, `ORACLE_DSN`
- `ORACLE_CONFIG_DIR`, `ORACLE_WALLET_LOCATION`, `ORACLE_WALLET_PASSWORD`

## Optional Environment Variables

### Source links + app URL

- `APP_PUBLIC_BASE_URL`
- `LEGAL_SOURCE_BASE_URL`

### CORS

- `CORS_ALLOW_ORIGINS` (comma-separated origins, optional)
- `CORS_ALLOW_ORIGIN_REGEX` (optional, no default)

### Outbound data policy

`services/egress_policy.py` decides what may leave the server. Anything not approved returns 403.

| Setting | Default | Allows |
| --- | --- | --- |
| `EGRESS_LLM_ENABLED` | `true` | Masked chat to the LLM |
| `EGRESS_LLM_CONFIDENTIAL_APPROVED` | `false` | Masked documents and case facts to the LLM. Required for document analysis and drafting |
| `EGRESS_OCR_CONFIDENTIAL_APPROVED` | `false` | The original, unmasked file to OCR.space when it has no usable text layer |
| `EGRESS_EMAIL_APPROVED` | `false` | Drafts to the owner's verified address |

### Live Indian Kanoon links

- `ENABLE_INDIAN_KANOON_LINKS` (default `false`; sends only Act names, section numbers and fixed topics)
- `INDIAN_KANOON_MAX_LINKS` (default `3`, recommended <= `5`)
- `INDIAN_KANOON_TRIGGER_MODE`
  - `recent_only`: only recent/current/year-specific case requests
  - `case_queries`: any legal case/judgment-style request (default)
  - `always_legal`: all legal queries

### OCR

- `OCR_SPACE_API_KEY`
- `OCR_SPACE_ENDPOINT`, `OCR_SPACE_LANGUAGE`, `OCR_SPACE_ENGINE`
- `OCR_SPACE_TIMEOUT_SECONDS`, `OCR_SPACE_MAX_RETRIES`, `OCR_SPACE_RETRY_DELAY_SECONDS`
- `HELSINKI_DEVANAGARI_FALLBACK`

### Draft email

- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`
- `SMTP_FROM_EMAIL` (STARTTLS is always required)

## Development Notes

- Responses are citation-grounded where available; legal prompts are strict about context use.
- Indian Kanoon results are fetched live and appended as links; they are not stored in the vector database.
- Keep `wallet/` and secret files out of source control where possible.

## Backend Deployment (Oracle Cloud + Docker)

Backend-only deployment assets are available under `deploy/`:

- `deploy/build_and_push_ocir.sh` — build image and push to OCIR
- `deploy/deploy_backend_oci.sh` — pull image and start stack on OCI host
- `deploy/docker-compose.oci.yml` — backend + qdrant + nginx runtime stack
- `deploy/nginx.conf` — reverse proxy config
- `deploy/DEPLOYMENT.md` — step-by-step runbook

Quick path:

```bash
cd backend
# 1) push image to OCIR
bash deploy/build_and_push_ocir.sh

# 2) on OCI host, after configuring BACKEND_IMAGE and .env
bash deploy/deploy_backend_oci.sh
```
