# Vidhoor 2.0 progress

**Baseline** 68aa203 on main, plus the architecture work below. **Runtime** Existing Windows vidhoor environment. **Target** 7 January 2027 synthetic interview demo.

| Milestone | Status |
| --- | --- |
| 0A test and auth foundation | C1–C4, C6 and C7 self-reviewed. Canonical fresh Stage A export passed 133 tests, 6 deselected, 1 documented expected failure. The current auth regression passes and the route matrix rejects invalid credentials. |
| 0A storage, privacy and confidentiality | Integrated the existing privacy worktree diff after verifying all staged base blobs match main. The resulting security code includes mount allowlisting, private SQLite paths, masked egress, bounded uploads, and removal of client identity headers and confidence labels. |
| 0A sharing and delivery | Added redacted immutable snapshots, durable storage, owner revocation, deletion cleanup and single-use content-bound approvals. The frontend previews the content and recipient. External delivery is disabled by default. Previously issued live share links have been retired. Set APP_PUBLIC_BASE_URL to the intended frontend origin to enable new links. |
| Phase 0 | Added offline replay with exact Act, reference and optional version matching, explicit abstention and outage outcomes, failure exit codes, a synthetic fixture and a SQLite backup/restore test. The six historical legal labels still need qualified review. |
| Phase 1 foundations | Added authenticated HTTPS Qdrant configuration and optional bounded Oracle Thin pooling. Oracle-only and partially configured Oracle storage fail closed. Health is local liveness and exposes no datastore details. Dependencies, entitlements and remote connectivity remain open. |
| Gateway, OCR and drafting | General fallbacks use separate guarded model instances without changing the primary model. GPT-OSS 120B remains fixed for critical work. OCR rejects missing or oversized page sets, preserves readable short text and labels untranslated pages. Draft export preserves required-field markers and directs unsupported PDF text to DOCX. |
| Other architecture modules | Existing RAG, legal chat, history and drafting components remain in use. Full Redis, quota gateway, memory, WAG, orchestration, distributed execution, performance optimization, MLOps and deployment gates remain open. |

## Verification

- Main before privacy integration. **182 passed, 6 deselected.**
- Canonical after the privacy patch. **360 passed, 6 deselected.**
- Approval, auth, privacy and persistence selection. **237 passed.**
- Infrastructure and offline evaluation selection. **12 passed.** Frozen replay **4/4**.
- Model and privacy selection. **191 passed.** OCR and legal selection **203 passed, 3 deselected.**
- Frontend TypeScript check, production build and **6 Vitest tests passed** using byte-identical cached lockfile dependencies and blocked network.
- Final canonical checkout and 78-file fresh integrated export each passed **380 tests, 6 deselected, exit 0**. The final export included only allowlisted source, fixtures and deployment configuration. The first integrated export omitted configuration needed by three tests. Adding those files resolved the export failures.
- Targeted Stage A checks confirmed that a caught late denial exits 1 and operational script collection exits 4. Docker Compose parses without resolving environment credentials. The local Docker daemon is unavailable.

## Files and handoff

- Backend boundaries and data in main.py, database.py, sqlite_chat_repo.py, qdrant_manager.py, llm_engine.py, pii_vault.py, pii_patterns.py and services for public corpus, share snapshots, delivery approval, egress, OCR, translation and export.
- Backend tests in test_sprint_*.py, test_privacy_*.py, test_infrastructure_foundation.py, test_eval_replay.py and test_draft_export.py. Run python -B -m backend.tests.run_offline and python -B -m backend.tests.run_eval from the repository root.
- Frontend integration in Index.tsx, SharedConversation.tsx, ChatArea.tsx, VidhoorSidebar.tsx and the backend URL and API error modules. Deployment configuration lives under backend/deploy, backend/Dockerfile and backend/docker-compose.qdrant.yml.

## Remaining decisions and next task

- Release gates still require a qualified legal baseline, owner review of tracked artifact provenance and possible prior exposure, and a name/address recall threshold. Never use real client files while these gates are open.
- Verify Oracle transactions, TLS and restore against an authorized disposable ADB target. Provision or connect only after confirming approved quotas, regions, credentials, and processor terms for Firebase, Groq and Qdrant. No live service was used in these tests.
- The next infrastructure step was isolated Redis and shared admission control. Its offline implementation and outstanding runtime checks are listed below. Redis, Celery, LiteLLM and MLflow are absent in vidhoor, and the local Docker daemon is unavailable. The synthetic interview API workflow passed through authenticated chat, draft generation and export, sharing, cross-user denial and session deletion. A live browser walkthrough and real provider validation remain pending.
- Verification used the existing environment and made no live provider calls or deployments. The current review is self-verification against the existing audit.

## Architecture work after 68aa203

- Oracle chat schema now uses versioned SQL and a checksum ledger. Startup uses read-only version verification. Apply pending DDL separately as the approved schema owner with python -m scripts.migrate_oracle --apply from backend. Existing tables are adopted through narrowly allowed Oracle duplicate codes and a baseline column check. Runtime can set ORACLE_SCHEMA when using a separate granted account. Remote checks are pending.
- Cloud Qdrant now verifies a nonempty BGE-M3 collection with named float32 dense and sparse vectors and cosine distance before enabling it. No cloud calls were made. Datastore and Qdrant regression selection passed **36 tests, 2 live tests deselected**.
- Isolated Redis roles, shared Groq quota admission and Celery inventory outbox are implemented with offline adapters. Approved Groq budgets and a coordination Redis endpoint are required for live inference. SDK automatic retries are disabled so fallback calls reserve independently. Compose overlay and pinned worker dependencies are declared. The Docker daemon and live Redis/Celery verification remain unavailable.
- Bounded draft context reads the current owner's recent user messages only and masks complete messages with the same request vault. Assistant-generated assertions are excluded from the factual background.

- Worker wiring uses an Oracle-backed outbox in deployment and opaque job IDs only. Disposable SQLite and mocked Celery exercised publish failure, redelivery, expiry, and lease takeover. The implemented job inventories the approved public corpus. Heavy queues, public job endpoints, and SSE are pending.
- Explicit multi-reference legal requests abstain before judging when accepted evidence misses a reference. The optional stateless LangGraph adapter runs the same existing router, retriever, and judge, including on the real route with synthetic responses. Linear remains the default. Persistent Oracle checkpoints and resumable agent tools are pending.
- WAG has fixed-vocabulary DDGS discovery and a bounded Crawl4AI result adapter. They are not wired into live chat. Use requires authorized domains, an isolated crawler with outbound policy, and dependency/runtime and legal quality verification.
- Draft creation and edits capture immutable owner-scoped revisions atomically. Export accepts an owned revision ID, and email approval binds the current revision. OCR now compares ordered numeric fields across decimal scripts. Public corpus listing reads the approved manifest once per listing.
- Offline evaluation reports carry a frozen case-manifest hash. The comparison gate rejects missing cases and per-case evidence regressions. The current replay is synthetic and does not establish legal accuracy or production latency.

### Architecture verification

- Final checkout canonical suite passed **414**, with **6 live tests deselected**, including the extra Oracle checkout and real LangGraph route cases. An earlier **98-file fresh export passed 406**, with **6 deselected** and no bytecode artifacts.
- Redis, gateway, and durable worker contracts were tested with fake transports and disposable SQLite. The merged Compose configuration with isolated Redis roles, Celery worker/outbox, and optional cloud Qdrant parsed offline. Docker service startup and Redis Lua execution remain unverified.
- Reference and candidate replays each passed **4/4**. Their frozen case comparison reported **zero failing cases**. The frontend was unchanged. The last verified frontend result remains 6 tests, a successful type check and production build.

### Next eligible work and release gates

- Validate migrations and runtime grants against an authorized disposable ADB target, including session reset, scoped access, and restore. Verify cloud collection contents and cutover against the approved Qdrant account. Runtime Oracle now refuses an unmigrated schema.
- Verify Redis ACLs, quota accounting against actual approved limits, Redis persistence and broker recovery, then expand the worker from public inventory to durable heavy workflows. Redis, Celery, DDGS and Crawl4AI were not installed in vidhoor during this pass. Docker remains unavailable. Live Groq inference now requires explicit free-tier authorization, Redis coordination, and an approved completion budget.
- Keep live WAG and durable LangGraph checkpointing gated until their runtime boundaries are validated. A qualified VidhoorBench corpus, real multilingual/legal accuracy runs, and MLflow/LiteLLM integration remain pending.
- No dependencies installed, external services called, or changes staged, committed, pushed or deployed. No production verification claimed.
