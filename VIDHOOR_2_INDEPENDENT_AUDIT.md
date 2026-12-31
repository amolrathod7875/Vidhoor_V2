# Vidhoor 2.0 independent audit

**Baseline:** commit `8c3f551`, branch `main`. **Validates:** `VIDHOOR_2_AUDIT.md` ("the Codex audit"). **Requirements:** `plans/Vidhoor_2.0_Final_13_Module_Implementation_Plan.txt` ("the plan").

## 1. Executive summary

**Recommendation: go for Phase 0A only. No-go for every later phase, and for any use with real client data, until the Phase 0A gates in section 8 pass.**

- **The Codex audit is reliable.** Every P0 and P1 traces to real code, and I found no outright false positive. Several need a narrower scope, a different severity or a correction (section 3).
- **It is incomplete.** Four additional issues are serious enough to block exposure:
  1. The Vercel configuration forwards API traffic, including login tokens and FIR uploads, to the backend over unencrypted HTTP (N1).
  2. The PII masker misses single names, ALL-CAPS names, Devanagari names, vehicle numbers, bank accounts and hyphenated Aadhaar numbers. The "masked" path therefore still sends identifiers to Groq (N2).
  3. After a saved document is reloaded, its old placeholders can be restored as **a different person** from the new question (N3).
  4. A small-talk message containing "know" sends the raw message to Indian Kanoon, even for a guest in temporary mode (N4).
- **Legal answers can look better supported than they are.** In a synthetic run, the judge replied that the context did not contain the answer. The user would see that reply with a citation and confidence of **1.0** (N7).
- **The passing tests do not cover the risk.** Codex's 101 passes reproduce exactly, but no test exercises an API route, authentication, ownership, PII masking or outbound data.
- **The Phase 0A checklist has the right shape** but needs the additions in section 8.

### How to read the evidence

| Label | Meaning |
|---|---|
| **Reproduced** | Run offline against a scratch copy of the code, with synthetic data and stubbed providers |
| **Source** | Established by reading the code or configuration; not executed |
| **Inferred** | Follows from source plus an analogue or documented behaviour; not run on the real component |
| **Hypothesis** | Plausible, not demonstrated |
| **Unverified** | Depends on production state that was not inspected |

**Severity:** P0 blocks exposure or real data. P1 blocks confidential workflows or the affected feature. P2 is hardening or operational. These match the Codex definitions.

## 2. Confirmed Codex findings

| Codex finding | Verdict | Independent evidence |
|---|---|---|
| **P0 Fail-open Firebase authentication** | **Confirmed, reproduced** | A forged, unsigned token returned 200 on a protected route, both with no Firebase configuration and when Firebase rejected the token. No token and a malformed token returned 401. [main.py:1385-1400](backend/main.py#L1385), [main.py:1445-1462](backend/main.py#L1445) |
| **P0 Ownership missing at writes** | **Confirmed, reproduced on SQLite; severity adjusted in section 3** | Another user's write changed the owner's session title and timestamp. Reads stayed scoped: neither user saw the other's messages. [sqlite_chat_repo.py:253-264](backend/sqlite_chat_repo.py#L253), [database.py:262-277](backend/database.py#L262) |
| **P0 Public static mount includes private storage** | **Confirmed, reproduced** | A dummy database in `data/` was listed by the unauthenticated endpoint and downloaded through `/legal` with HTTP 200. [main.py:40-43](backend/main.py#L40), [main.py:2392-2421](backend/main.py#L2392) |
| **P0 Raw ancillary LLM and search egress** | **Confirmed, reproduced** | Stubs captured the raw name and phone in Kanoon and follow-up calls, the raw name in title calls (chat and draft), and the raw filename in the document-grounded prompt. [main.py:1480-1490](backend/main.py#L1480), [main.py:1774](backend/main.py#L1774), [main.py:1787](backend/main.py#L1787), [main.py:1810](backend/main.py#L1810), [main.py:1901](backend/main.py#L1901) |
| **P0 Confidential FIR egress and temporary storage** | **Confirmed, reproduced** | A guest upload succeeded and reached the OCR adapter. A temporary upload stored evidence, linked to an arbitrary session ID. The caller's "focus" entered the legal prompt unmasked when citations were found. [main.py:2154-2175](backend/main.py#L2154), [main.py:2199-2210](backend/main.py#L2199), [main.py:2300-2323](backend/main.py#L2300). Raw translation egress is **Source**: [translate_helsinki.py:28-46](backend/services/translate_helsinki.py#L28) |
| **P0 PII identity collision** | **Confirmed, reproduced** | Query and document numbering both start at 1, so one person was restored as another. Drafting discards the history map and restores against the facts map alone. [main.py:1765](backend/main.py#L1765), [main.py:1857-1859](backend/main.py#L1857), [pii_vault.py:222-262](backend/pii_vault.py#L222) |
| **P0 pending provenance: tracked possibly confidential data** | **Confirmed; provenance still unknown** | See section 5.4 |
| **P1 Live shares and origin trust** | **Confirmed, reproduced** | The share URL followed a client-supplied `X-Frontend-Origin`, and later messages were visible through an old link. [main.py:1061-1091](backend/main.py#L1061), [main.py:2543-2572](backend/main.py#L2543) |
| **P1 Delivery controls** | **Confirmed, reproduced** | API defaults auto-email the restored draft ([main.py:215](backend/main.py#L215), [main.py:1923](backend/main.py#L1923)). The email route accepted several arbitrary recipients in one string ([main.py:1975](backend/main.py#L1975)) |
| **P1 Data at rest and recovery** | **Confirmed (Source)** | Chat rows, drafts and PII maps are stored readable by the application. Session deletion does not cover evidence or drafts. [main.py:1815-1825](backend/main.py#L1815), [database.py:430-451](backend/database.py#L430) |
| **P1 Weak input and egress controls** | **Confirmed; error disclosure reproduced** | Provider exception text was returned to the client in a 500 response. Upload is read fully into memory. [main.py:1839](backend/main.py#L1839), [main.py:2154](backend/main.py#L2154), [main.py:71](backend/main.py#L71) |
| **P1 Model and evidence policies silently degrade** | **Confirmed, reproduced; worse than described** | See N5-N8 |
| **P1 Build context and datastore exposure** | **Confirmed (Source)** | A local credential-looking JSON at [backend/.gitignore:14](backend/.gitignore#L14) is matched by no [.dockerignore](backend/.dockerignore#L16) pattern, and the image uses `COPY . .` ([Dockerfile:15](backend/Dockerfile#L15)). Standalone Qdrant publishes both ports with no key ([docker-compose.qdrant.yml:6-8](backend/docker-compose.qdrant.yml#L6)) |
| **P2 Operational disclosure and browser privacy** | **Confirmed (Source)** | Public health output; Nominatim lookup and local storage in [VidhoorSidebar.tsx:217-275](frontend/src/components/VidhoorSidebar.tsx#L217) |

## 3. Incorrect or partially correct findings

No P0 or P1 should be withdrawn. These points need correction before they drive work.

| Codex statement | Assessment |
|---|---|
| Ownership at writes is P0 | **Real defect; I rate it P1 on its own.** It needs the victim's session ID. The frontend uses random UUIDs, so guessing is impractical, but every share link reveals the ID. The harm shown is integrity, not disclosure. It must still be fixed in 0A. |
| Draft and evidence creation accept foreign session IDs | **Correct, lower impact.** The row remains owned by the caller, and I found no read path that exposes the victim's data. This is a P2 integrity issue today, but it becomes serious once cases and tenants depend on these links. |
| The 20B fallback can affect critical tasks | **Correct, but the mechanism needs precision.** Each engine call restarts at 120B. However, `_switch_model` changes shared state ([llm_engine.py:292-300](backend/llm_engine.py#L292)). A router or judge built while 20B is active uses 20B ([agentic_rag.py:110](backend/agentic_rag.py#L110), [agentic_rag.py:154](backend/agentic_rag.py#L154)). Concurrent requests can affect each other. The response never says which model answered. |
| A general answer follows insufficient evidence | **Correct for empty retrieval, incomplete otherwise.** If the *judge* says insufficient, the code normally writes a **legal answer with citations** ([agentic_rag.py:187-206](backend/agentic_rag.py#L187)). |
| Draft generation has no temporary-mode check | **True of the API.** The UI does block it ([Index.tsx:901](frontend/src/pages/Index.tsx#L901)), but that is not a security control. |
| Feedback has two email-shaped values | **Imprecise.** There is one distinct address, repeated in two records, plus a user identifier. |
| Signed shares and browser encryption are security starting components (module 10) | **Overstated.** Share tokens are signed but readable, and the public response includes the PII map (N9). The server receives the original file alongside its encrypted copy. |
| 101 tests pass | **Reproduced exactly.** It omits a constructor test that makes no connection. The full non-network selection is 102 passed and 3 skipped. |

**Assumption to correct in the RAG plan:** Codex notes that k=60 is not configured. It cannot be set through the pinned Qdrant client 1.12.1, which has no RRF parameter type. Meeting the plan value means fusing in application code or a separately approved upgrade. The server's own constant is unverified.

## 4. Newly discovered issues

"New" means absent from the Codex audit or materially extending it.

### 4.1 P0

**N1. Unencrypted hop between Vercel and the backend.** *Source; live use Unverified.*
[frontend/vercel.json:3-4](frontend/vercel.json#L3) rewrites `/api` and `/legal` to a public IP over `http://`. Nginx listens only on port 80 ([nginx.conf:5](backend/deploy/nginx.conf#L5)). Bearer tokens, chats and FIR files would cross the internet unencrypted on that leg, even though the browser shows HTTPS.

**N2. PII masking misses common Indian formats.** *Reproduced with Presidio active.*

| Synthetic input | Result |
|---|---|
| Single name; ALL-CAPS name; lower-case name; Devanagari name | **Not masked** |
| Hyphenated Aadhaar; vehicle number; 15-digit bank account | **Not masked** |
| Four-word name | Partly masked; the surname leaked |
| Street address | Locality tagged as a person; flat, city and PIN leaked |
| FIR number | Mislabelled as a phone number |
| Two- or three-word name, spaced Aadhaar, phone, PAN | Masked |

FIRs commonly use capitals, single names and vehicle numbers. Closing the raw paths alone will not satisfy the plan. Heuristics: [pii_vault.py:101-178](backend/pii_vault.py#L101).

**N3. Stale placeholders restore as the wrong person.** *Backend behaviour Reproduced; UI path Source.*
Reloaded evidence supplies `masked_summary` or `masked_analysis` as context ([Index.tsx:422](frontend/src/pages/Index.tsx#L422)), but its original map is gone. An old `<PERSON_1>` is then restored using the new query's map. In the probe, the FIR complainant became the person named in the question. Altered tokens such as `<Person_1>` pass through unchecked ([pii_vault.py:265-275](backend/pii_vault.py#L265)).

**N4. Indian Kanoon is triggered by unrelated messages.** *Reproduced.*
Recency hints are matched as substrings, so "know" contains "now" ([main.py:729](backend/main.py#L729)). [main.py:772](backend/main.py#L772) has no legal-query guard and ignores temporary mode. "Do you know [name] [phone]", sent by a guest in temporary mode, reached the Kanoon adapter raw.

### 4.2 P1

**N5. A retrieval failure is presented as an ordinary answer.** *Reproduced.* Qdrant query errors are swallowed and returned as "no results" ([qdrant_manager.py:749-760](backend/qdrant_manager.py#L749)). The user then gets an uncited general answer to a legal question ([main.py:1737](backend/main.py#L1737)), not the outage notice at [main.py:1743-1755](backend/main.py#L1743).

**N6. The reranker does not affect the default answer.** *Reproduced.*
- One "BNS section 64" question ran **four retrievals and one rerank**. The agentic path discards the reranked list and retrieves again ([main.py:1642-1699](backend/main.py#L1642), [agentic_rag.py:284-302](backend/agentic_rag.py#L284)).
- The stub reranker scored the source 0.01. The user would see **1.0**.
- FIR analysis has no reranker at all ([main.py:1341-1383](backend/main.py#L1341)).
- Results are cut to 8 before reranking, against a planned 40 fused, 15 reranked and 8 final ([qdrant_manager.py:116-123](backend/qdrant_manager.py#L116)).
- The installed reranker defaults to 512 tokens. The code never passes `RERANKER_MAX_LENGTH`, so longer passages are truncated ([legal_reranker.py:166-170](backend/services/legal_reranker.py#L166)). The embedder also defaults to 512.

**N7. The evidence judge fails open.** *Reproduced.* Any non-JSON reply counts as "sufficient" and becomes the answer ([agentic_rag.py:554-556](backend/agentic_rag.py#L554)). `clarifying_question` is always returned as `None`, so users are never asked for missing detail.

**N8. "Confidence" is not confidence.** *Reproduced.* It is a rank-fusion score with keyword bonuses ([qdrant_manager.py:789-832](backend/qdrant_manager.py#L789)). Using the client's in-memory fusion, a deliberately opposite query scored 0.67-0.75. The UI labels it "Confidence" ([ChatArea.tsx:319](frontend/src/components/ChatArea.tsx#L319)). Plan §104 prohibits this. Real server values are Unverified.

**N9. Public shares disclose more than the conversation.** *Reproduced.* The response includes `masked_entities`, a structured list of the identifiers in the chat ([main.py:182-190](backend/main.py#L182), [main.py:2563](backend/main.py#L2563)). The link itself contains the readable user ID and session ID ([main.py:1103-1157](backend/main.py#L1103)). **Combined with forged tokens, one share link is enough to act as that user.** Links also return 404 once the session leaves the owner's newest 50.

**N10. Mandatory legal filters are relaxed or incomplete.** *Reproduced.*
- If an Act filter finds nothing, the search repeats across all Acts without telling the user ([agentic_rag.py:296-302](backend/agentic_rag.py#L296)). In a direct test, an IT Act passage entered the evidence for a BNS question with zero citations. This conflicts with plan §100.
- Asking to compare sections 64 and 65 retrieved only 64. Asking for a section and an article together retrieved nothing ([qdrant_manager.py:735-739](backend/qdrant_manager.py#L735)).

**N11. Keyword rules add wrong offence guidance.** *Reproduced.* An FIR about a *car accident* received "Vehicle Theft" guidance, because the word "car" triggers it ([main.py:368-434](backend/main.py#L368)).

**N12. Cross-user writes can block deletion on Oracle.** *Inferred.* The owner's deletion removes only the owner's messages, then the session ([database.py:430-451](backend/database.py#L430)). With an equivalent foreign key in SQLite, the leftover message made deletion fail. Oracle was not tested.

**N13. SQLite failures leave partial writes.** *Reproduced.* There is no rollback on the shared connection ([sqlite_chat_repo.py:253-294](backend/sqlite_chat_repo.py#L253)). A later unrelated write committed half of a failed turn. Save failures are logged but reported to the user as success ([main.py:1826-1834](backend/main.py#L1826)).

**N14. The deployment guide copies private data to the server.** *Source; actual state Unverified.* [DEPLOYMENT.md:62](backend/deploy/DEPLOYMENT.md#L62) says to copy all of `backend/data`. Locally that folder holds the chat database, so following the guide places it under the public mount.

**N15. Exports corrupt Hindi and Marathi.** *Reproduced.* Devanagari became black squares in PDF; DOCX was fine ([draft_exporter.py:56-93](backend/services/draft_exporter.py#L56)). Both formats dropped `[COURT NAME]`, `[DATE]` and `[FIR NUMBER]`, confirming Codex.

**N16. Email identity is not verified.** *Reproduced.* Tokens with `email_verified=false` are accepted.

### 4.3 P2

| ID | Issue | Evidence |
|---|---|---|
| N17 | Bare `pytest`, as suggested by `start.txt`, also collects `backend/scripts/test_*.py`. These connect to Qdrant on import, 13 point at a different checkout, and one deletes a collection named `test_pilot`. **Do not run bare `pytest` where local Qdrant is active.** | Source. [test_payload_indexes.py:5-20](backend/scripts/test_payload_indexes.py#L5) |
| N18 | On SQLite, a user's own title resets to "New Chat" on the second turn | Reproduced. [sqlite_chat_repo.py:258](backend/sqlite_chat_repo.py#L258) |
| N19 | With Oracle variables set on Windows, the stub breaks startup. The broken repository is cached, with no SQLite fallback | Reproduced. [database.py:1328-1368](backend/database.py#L1328), [grpc_stubs.py:43-89](backend/grpc_stubs.py#L43) |
| N20 | The container runs as root and installs no spaCy model. `feedback/` and `scripts/` are not excluded from the image. Whether Presidio degrades in the container is Unverified | Source. [Dockerfile:1-19](backend/Dockerfile#L1), [.dockerignore](backend/.dockerignore#L1) |
| N21 | A missing OCR key silently falls back to the public "helloworld" demo key | Source. [ocr_vision.py:28-29](backend/services/ocr_vision.py#L28) |
| N22 | Uploaded document context is added twice to the agentic query | Reproduced. [main.py:1677-1684](backend/main.py#L1677), [agentic_rag.py:270-275](backend/agentic_rag.py#L270) |
| N23 | Frontend dependencies reported 20 advisories (3 critical, 13 high, 4 moderate). Reachability was not analysed | `npm audit`, run before this brief |
| N24 | An evaluation case labels BNSS 436 as the bail provision. The local corpus shows 436 is a reference to the High Court; bail is 478 | Source. [eval_cases.json](backend/tests/eval_cases.json) |
| N25 | The authoritative plan is ignored by Git, so changes to it are neither versioned nor reviewable | Source. [.gitignore:1](.gitignore#L1) |
| N26 | Act matching depends on filenames such as `BNS.pdf`. The current names work; a source whose filename lacks the abbreviation would lose its citations | Reproduced; latent. [agentic_rag.py:731-760](backend/agentic_rag.py#L731) |

### 4.4 Hypotheses, not findings

- **Image-based data leak:** chat Markdown appears to render remote images, and no content security policy was found. Injected text could make a browser request an attacker's URL. Not tested in a browser.
- **Prompt injection:** retrieved, OCR and history text all enter prompts. No attack was attempted.
- **Quota pooling:** the local environment has many numbered Groq and Cohere key *names*. Tracked code does not use them. Pooling them would conflict with the plan.

## 5. Severity classification and focused reviews

### 5.1 Classification

| Severity | Issues |
|---|---|
| **P0** | Fail-open authentication; public mount; raw egress; FIR egress and temporary storage; PII collision; N1; N2; N3; N4; tracked data pending provenance |
| **P1** | Write ownership; sharing and origin trust; N9; delivery; N16; data at rest; input controls; model and evidence degradation; N5-N8; N10-N15; build and datastore exposure |
| **P2** | Foreign-session links on drafts and evidence; operational disclosure; N17-N26 |

Exact paths and lines are given with each finding in sections 2 and 4.

### 5.2 API authentication and authorization

"User ID required" is only as strong as the verifier, which accepts forged tokens. **Every row marked † is currently bypassable.**

| Route | Line in `backend/main.py` | Access | Object check |
|---|---|---|---|
| `GET /` | [1512](backend/main.py#L1512) | Public | None |
| `POST /api/feedback` | [1530](backend/main.py#L1530) | Guest allowed | None |
| `POST /api/prompt/enhance` | [1566](backend/main.py#L1566) | Guest allowed | None |
| `POST /api/chat` | [1596](backend/main.py#L1596) | Guest allowed † | **Session ownership missing** |
| `POST /api/drafts/generate` | [1842](backend/main.py#L1842) | User ID † | **Session link unchecked** |
| `POST /api/drafts/{id}/email` | [1962](backend/main.py#L1962) | User ID † | Draft scoped; **recipient unrestricted** |
| `GET /api/drafts` | [2003](backend/main.py#L2003) | User ID † | Scoped |
| `GET /api/drafts/{id}` | [2022](backend/main.py#L2022) | User ID † | Scoped |
| `PATCH /api/drafts/{id}` | [2043](backend/main.py#L2043) | User ID † | Scoped |
| `GET /api/drafts/{id}/export` | [2083](backend/main.py#L2083) | User ID † | Scoped |
| `POST /api/fir/analyze` | [2125](backend/main.py#L2125) | Guest allowed † | **Session link unchecked** |
| `GET /api/evidence` | [2353](backend/main.py#L2353) | User ID † | Scoped |
| `GET /api/evidence/{id}` | [2373](backend/main.py#L2373) | User ID † | Scoped |
| `GET /api/connected-documents` | [2392](backend/main.py#L2392) | Public | **Lists private files** |
| `GET /api/history/sessions` | [2424](backend/main.py#L2424) | User ID † | Scoped |
| `GET /api/history/sessions/{id}` | [2441](backend/main.py#L2441) | User ID † | Scoped |
| `PATCH /api/history/sessions/{id}` | [2460](backend/main.py#L2460) | User ID † | Scoped |
| `DELETE /api/history/sessions/{id}` | [2488](backend/main.py#L2488) | User ID † | Scoped; see N12 |
| `POST /api/history/sessions/{id}/share` | [2507](backend/main.py#L2507) | User ID † | Scoped |
| `GET /api/shared/{share_id}` | [2543](backend/main.py#L2543) | Signed link | Signature and expiry; no revocation |

Also public: the `/legal` mount, `/docs`, `/redoc` and `/openapi.json`. No route checks token revocation, tenant, role or case, because those concepts do not exist yet.

### 5.3 Outbound data map

| Destination | What is sent | Masked? |
|---|---|---|
| Groq: main, router and judge prompts | Query, context, excerpts | Yes, subject to N2; **filename raw** |
| Groq: follow-up questions | Query and restored answer | **No** |
| Groq: session title | Query and answer; restored draft; restored FIR summary and filename | **No** |
| Groq: translation | OCR text, when translation runs through the LLM | **No** |
| Groq: FIR legal prompt | Document text; caller's focus | Text yes; **focus no** |
| Groq: prompt enhancement | User prompt | Yes, subject to N2 |
| Indian Kanoon | Chat query | **No** |
| OCR.Space | Original file and filename | **No** |
| SMTP | Restored draft | No, by design; needs approval |
| Gmail compose | Draft inside a URL | **No** |
| Nominatim | Browser coordinates | Not applicable |
| Embedding and reranking | Run locally; model weights may download | No provider call found |
| Qdrant | Query vectors and filters | Self-hosted; no TLS or key configured ([qdrant_manager.py:285-303](backend/qdrant_manager.py#L285)) |

### 5.4 Artifacts and confidentiality (counts only)

| Tracked file | Shapes found | Position |
|---|---|---|
| `FIR.pdf` | 1 Aadhaar-shaped, 1 mobile-shaped, 1 vehicle-shaped value | Treat as confidential until the owner proves it is synthetic |
| `backend/feedback/feedback.jsonl` | 1 distinct email address, plus user identifiers | Personal data; remove from tracking |
| `backend/tests/test_ocr_fir.py` | 1 vehicle-shaped value and name fragments | Repeats fixture data; Codex did not flag this |
| `backend/pii_vault.py` | Tokens tied to that fixture | Test data embedded in production logic |
| `frontend/vercel.json` | 1 public server address | Infrastructure disclosure |

No tracked `.env`, wallet or service-account file was found. The only secret-pattern match was the Firebase web key, which is a public client identifier, not a secret by itself. Removing a file from the current commit does not remove it from Git history. The local, untracked `backend/data` holds the chat database and more than 1,300 OCR files, all beneath the public mount.

## 6. Independent assessment of test coverage

| Check | Result |
|---|---|
| Codex's test selection | 101 passed, 6 deselected; no network attempts |
| All tests except `network` | 102 passed, 3 skipped, 3 deselected; no network attempts |
| Bare `pytest` | **Fails:** 2 collection errors from operational scripts |
| Frontend | Type check and build pass. Lint: 5 errors, 11 warnings. The only test asserts `true` |

**What the passes do not show**

- No test imports `main.py`, the PII vault, Kanoon, exporter, mailer or Oracle repository. **Application-level security coverage is effectively zero.**
- `test_ocr_fir.py` looks for the PDF in `backend/`, but it is in the repository root. Its network tests would always skip ([test_ocr_fir.py:14-21](backend/tests/test_ocr_fir.py#L14)).
- [test_agentic_rag_parsing.py:197-218](backend/tests/test_agentic_rag_parsing.py#L197) asserts that insufficient evidence yields a general answer. **It protects the defect and must change with the fix.**
- [test_qdrant_migration.py:164-169](backend/tests/test_qdrant_migration.py#L164) deliberately skips `main.py`.
- Isolation depends on the command used. There is no pytest configuration, network block or registered marker.
- The evaluation set has six cases, one mislabelled. The runner returns success regardless of score and matches section numbers without the Act. Past scores (0.6 to 1.0) are not a usable quality baseline.

## 7. Recommended remediation sequence

Containment comes first. The order then avoids building ownership and sharing fixes on an identity that can be forged.

| Step | Work | Why here |
|---|---|---|
| **0. Owner decisions** | Confirm whether an instance is live. Decide on `FIR.pdf` and feedback. If live, authorise taking private routes offline and reviewing logs | Code cannot answer these |
| **1. Safe test base** | Limit pytest to `backend/tests`; block network by default; add route-test fixtures with two synthetic users | Makes each later fix provable and removes N17 |
| **2. Identity** | Remove unverified decoding and the email header; fail closed; check revocation for sensitive actions; require verified email for delivery | Every scoped route depends on it |
| **3. Storage and transport** | Move the database out of `data/`; serve an explicit public list; require TLS end to end; fix build exclusions and the deployment guide | Removes direct exposure |
| **4. Egress and PII** | One mandatory outbound gateway; one map per request; reject unknown placeholders; improve detection; disable raw Kanoon, title and follow-up calls until masked | N2-N4 must be solved together |
| **5. Ownership and transactions** | Owner condition inside each write; rollback; correct titles; honest save status | Needs trusted identity |
| **6. Uploads, temporary mode, sharing, delivery** | Limits before reading; no temporary persistence; snapshot shares with random revocable IDs and no map; explicit email approval | Needs steps 2-5 |
| **7. Fail-closed legal answers** | Handle outage, insufficient evidence and malformed judge output honestly; remove the confidence label; no unlabelled 20B legal answers; remove the "car" rule | Prevents misleading output |
| **8. Closure** | Run all gates, review, obtain owner sign-off | |

Leave retrieval tuning (budgets, k=60, reranker length, Act logic) to the later retrieval phase, **after** a corrected evaluation set exists. Changing it now would make any accuracy change impossible to measure.

**Cost and accuracy:** nothing above inherently needs a paid service. Better masking may need local model or rule work and must be measured, because over-masking also harms answers. Without a permitted provider, confidential OCR should be deferred or run locally with a visible limitation. It should not silently switch to a weaker method.

## 8. Acceptance criteria for Phase 0A

### 8.1 Evaluation of the Codex checklist

| Task | Assessment | Required change |
|---|---|---|
| **0A.1 Identity** | Sound | Add `email_verified`; disable API docs in production |
| **0A.2 Ownership** | Sound | Add rollback, title preservation, repair of existing cross-owner rows, and Oracle deletion |
| **0A.3 Storage** | Good, incomplete | Add TLS, the deployment-guide copy step, `feedback/`, and a non-root container |
| **0A.4 Egress and PII** | Right goal, not measurable enough | Add a detection test set, stale placeholders, and unrelated-message and temporary-mode Kanoon tests |
| **0A.5 Uploads, sharing, delivery** | Broad; should be split | Add removal of the PII map and user ID from shares, one validated recipient, and default-off auto-email |
| **0A.6 Regression gates** | Placed too late | Move test isolation to the start |
| **Missing** | No task covers failure honesty | Add **0A.7** for N5, N7, N8, N11 and the 20B policy |

### 8.2 Gates

All must pass offline with synthetic data. Oracle checks also need an authorised non-production database.

**Identity and ownership**
1. Forged, expired, wrong-audience and revoked tokens return 401 on every protected route. An unavailable verifier returns 401 or 503, never a user.
2. `X-User-Email` has no effect on identity or recipient.
3. An automated matrix covers **every** route with guest, user A and user B. A new route without a declared policy fails the build.
4. User B cannot change user A's title, timestamp, messages, drafts or evidence links, including under concurrent requests.
5. A forced mid-write failure leaves no partial row, and the response states that saving failed.
6. The owner can always delete a session. Verified on SQLite and on the authorised Oracle target.

**Storage and transport**

7. Databases, journals, OCR text, credential-like files and private PDFs cannot be listed or downloaded. Approved public law files still open.
8. An image file listing contains no credentials, private data or feedback. The container does not run as root.
9. No deployed route carries tokens or documents over plain HTTP. Qdrant is not publicly reachable.

**Egress and PII**

10. Captured outbound requests contain none of the seeded identifiers or filenames, for all destinations in section 5.3 and in normal, guest and temporary modes. Approved delivery is the only exception.
11. A labelled synthetic set covers every format in N2, in English, Hindi and Marathi. **Zero leaks for Aadhaar, PAN, phone, email, bank and vehicle numbers.** Name and address recall meets an owner-approved threshold set before implementation, and over-masking is reported.
12. Two different people never share a placeholder across query, document, history and draft. Unknown, stale or altered placeholders block output; they are never guessed.
13. A non-legal message makes zero Kanoon calls. "know" is a regression case.

**Uploads, sharing and delivery**

14. Oversized, malformed and guest FIR uploads are rejected before any provider call, and scratch files are removed.
15. Temporary mode writes nothing to chat, evidence, drafts or logs.
16. A share is an approved snapshot with a random, revocable, expiring ID. It exposes no user ID, session ID or PII map. Link origin comes only from server configuration.
17. No email is sent without explicit approval of that draft version and one validated recipient. Draft text never appears in a URL.

**Honest failure**

18. Retrieval outage, insufficient evidence and malformed judge output each give a clear limitation, not an uncited or falsely supported legal answer.
19. A critical legal answer from 20B is blocked or clearly labelled. Concurrent requests cannot change each other's model.
20. No similarity score is shown as confidence. A car accident does not produce theft guidance.

**Closure**

21. The default test command runs with no network access. The test that asserts the unsafe fallback has been replaced.
22. Quality on a corrected evaluation set is no worse than the recorded pre-change baseline. Any answer now withheld for lack of evidence is reported separately, not hidden.
23. The owner has recorded decisions on fixture provenance, Git history, credential rotation and prior exposure.

## 9. Final recommendation

**Conditional go.** The Codex audit is a sound basis for work, once corrected by section 3 and extended by section 4.

| Scope | Decision |
|---|---|
| Phase 0A with the additions in section 8 | **Go, after owner approval** |
| Phase 0 measurement on synthetic data (evaluation set, test isolation) | **Go alongside 0A**, if it adds no exposed features |
| Phase 1 and later: drafting, agents, memory, tenants | **No-go** until every gate passes |
| Real client documents, public access or a pilot | **No-go** |
| Any instance already live | **Treat as urgent.** The owner should decide on containment now, without waiting for 0A |

**Decisions needed from the owner**

1. Is any instance live, and was `backend/data` copied to it?
2. Is `FIR.pdf` synthetic, and may it and the feedback file be removed from Git history?
3. Should guests be allowed to upload documents? I recommend no.
4. Which providers, if any, may receive confidential text under their current terms?
5. What name and address detection threshold is acceptable (gate 11)?

## 10. Method and limits

- Read the plan's relevant sections, the Codex audit and the source. Ran probes on scratch copies using the existing `vidhoor` environment, stubs, synthetic data and a guard that blocked network access.
- **Not verified:** production deployment, live Oracle, Firebase rules, Qdrant server behaviour, provider terms or retention, browser behaviour, image builds, real model quality, and access logs. No conclusion is drawn about whether anyone has exploited these issues.
- **Disclosure:** during the general review *before* this brief, `npm ci` and `npm audit` contacted the npm registry and a pip dry run contacted PyPI. In the same review, a bare `pytest` run on a scratch copy attempted a local Qdrant connection, which was refused, and fixture and feedback content was displayed in the local session. No application provider or production database was contacted, and none of those values are repeated here.
- No application code was changed. Nothing was committed, pushed or deployed.
