# Vidhoor 2.0 progress

**Baseline** 1ce5dc6 on main, plus uncommitted work. **Runtime** Existing Windows vidhoor environment. **Target** 7 January 2027 synthetic interview demo.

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
- The next infrastructure step is the isolated Redis roles and shared admission control, followed by WAG and memory in the master plan order. Redis, Celery, LiteLLM and MLflow are absent in vidhoor, and the local Docker daemon is unavailable. The synthetic interview API workflow passed through authenticated chat, draft generation and export, sharing, cross-user denial and session deletion. A live browser walkthrough and real provider validation remain pending.
- Verification used the existing environment and made no live provider calls or deployments. The current review is self-verification against the existing audit.
