# Phase 0A.0 independent review

**Reviewed:** commit `5731c78` against baseline `6ac910c`. The working tree was clean, so the committed diff is the whole change.
**Environment:** existing `vidhoor` Conda environment, Windows, Python 3.11, pytest 8.4.2.

## 1. Executive summary

**Verdict: APPROVED WITH CONDITIONS. Do not start Phase 0A.1 until the four conditions in section 9 are met and re-checked on a fresh checkout.**

The design is sound and the expected numbers reproduce on this machine. Isolation starts before collection, ordinary network, subprocess and provider calls are blocked, caught denials still fail the run, and no application source changed.

Passing here is not the whole picture, however:

1. **The suite fails on a fresh checkout (P1).** The guard mistakes `backend/database.py` for private data. This machine passes only because an old compiled copy of that file exists. A fresh export gave 110 passed and **3 errors, exit 1**. Any edit to `database.py`, which Phase 0A.2 requires, causes the same failure.
2. **Private files can still be reached without being recorded (P1).** SQLite `ATTACH`, a `\\?\` path and a hard link all read synthetic protected files. Deletes and renames are not checked at all.
3. **The static-mount protection depends on test order (P1).** If any earlier test imports `main`, `/legal` points at the real `backend/data`.
4. **The expected failure can hide a broken route (P2).** It does represent the real vulnerability, but it also stays "expected" if feedback stops being saved.

## 2. Actual diff review

Twelve files changed: eight added, four modified. The report's description of the file set is accurate.

| File | Change | Assessment |
|---|---|---|
| [pytest.ini](pytest.ini) | Added | Correct discovery limits and markers |
| [conftest.py](conftest.py) | Added | Installs the guard before importing pytest; see F5 |
| [offline_guard.py](backend/tests/offline_guard.py) | Added | Good core approach; see F1, F2, F6, F7 |
| [run_offline.py](backend/tests/run_offline.py) | Added | Sound; accepts no caller-supplied arguments |
| [tests/conftest.py](backend/tests/conftest.py) | Added | Useful fixtures; see F3, F8, F9 |
| [test_offline_guard.py](backend/tests/test_offline_guard.py) | Added | Mostly exact assertions; see F5 |
| [test_offline_routes.py](backend/tests/test_offline_routes.py) | Added | Real routes exercised; see F4 |
| [test_agentic_rag_parsing.py](backend/tests/test_agentic_rag_parsing.py) | Modified | Logs moved to scratch only |
| [test_groq_integration.py](backend/tests/test_groq_integration.py) | Modified | `integration` marker added |
| [test_qdrant_hybrid.py](backend/tests/test_qdrant_hybrid.py) | Modified | Unused model import removed; marker added |
| [test_qdrant_migration.py](backend/tests/test_qdrant_migration.py) | Modified | Module stubs now restored after each test |
| [PHASE_0A_0_REPORT.md](PHASE_0A_0_REPORT.md) | Added | Accurate for this machine; two claims need correction (section 5.3) |

**Application source:** no change to backend modules, services, frontend, deployment or requirements.

**Existing assertions:** none weakened or removed. Assertion counts in the four modified files are unchanged (19, 1, 60 and 20), and the diffs touch no assertion.

## 3. Independent test results

| Check | Result | Exit |
|---|---|---:|
| Canonical suite, this checkout | **112 passed, 0 failed, 6 deselected, 1 xfailed** | 0 |
| Canonical suite, fresh export with compiled files | 112 passed, 6 deselected, 1 xfailed | 0 |
| **Canonical suite, fresh export as cloned** | **110 passed, 6 deselected, 3 errors** | **1** |
| Fresh export with the guard path corrected | 112 passed, 6 deselected, 1 xfailed | 0 |
| **Route tests after adding a comment to `database.py`** | **3 errors** | **1** |
| Whole suite in reverse order | 112 passed, 6 deselected, 1 xfailed | 0 |

Of the 112 passes, 10 are new (8 guard, 2 route), leaving the 102 legacy passes intact.

### Controlled denial probes

Each probe attempted a synthetic DNS lookup and swallowed the exception.

| Where the denied call happened | Exit | Correct? |
|---|---:|---|
| In a test, through the canonical runner | 1 | Yes |
| In a test, direct pytest | 1 | Yes |
| In a background thread | 1 | Yes |
| During module collection | 1 | Yes |
| In pytest's final cleanup | **0** | **No** |
| In an `atexit` handler | **0** | **No** |
| While a test had swapped the violation list | **0** | **No** |

## 4. Confirmed acceptance criteria

| # | Review task | Result |
|---|---|---|
| 1 | Inspect infrastructure files | **Done** |
| 2 | Guard active before collection and app imports | **Confirmed.** Canonical: [run_offline.py:18-20](backend/tests/run_offline.py#L18). Direct pytest: [conftest.py:7](conftest.py#L7), but after pytest and any autoloaded plugins |
| 3 | Isolation by category | **Mostly confirmed.** Network, DNS, subprocess and model downloads hold on ordinary paths; filesystem and database do not fully (F2) |
| 4 | Protected paths cannot be bypassed | **Not met.** See section 5.1 |
| 5 | Oracle and gRPC blocked after app imports | **Confirmed for public entry points.** See section 5.2 |
| 6 | Mocks do not leak | **Confirmed for current tests**, forward and reverse. Latent order problem: F3 |
| 7 | Operational scripts not collectable | **Confirmed.** Explicit path, `--pyargs` and running inside `backend/scripts` all exit 4; `pytest .` collected no script |
| 8 | Caught denials remain fatal | **Confirmed up to session finish**, not after it (F5) |
| 9 | Self-tests cannot conceal other activity | **Partly.** Most assert the exact list. One does not (F5) |
| 10 | Fixtures inspected | **Done.** All synthetic; gaps in F8 and F9 |
| 11 | Assertions preserved | **Confirmed** |
| 12 | Expected failure is the real vulnerability | **Confirmed, with a gap** (F4) |
| 13 | Polling workaround reviewed | **Acceptable for tests** (section 5.4) |
| 14 | Canonical suite run | **Matches on this machine; fails on a fresh checkout** (F1) |
| 15 | Nonzero exits verified | **Confirmed**, with three exceptions above |

## 5. Security and isolation findings

### 5.1 Path and database bypass tests

All targets were synthetic files in a scratch export. No real protected file was opened.

| Attempt | Result |
|---|---|
| Absolute, relative, `..`, different case, bytes path | Blocked |
| 8.3 short name, trailing dot or space, `\\.\` prefix, `::$DATA` stream | Blocked |
| Symbolic link; directory junction | Blocked |
| File copy; direct SQLite connection; folder listing | Blocked |
| **`\\?\` prefix to a file in `backend/data`** | **Read, not recorded** |
| **Hard link created in scratch** | **Read, not recorded** |
| **SQLite `ATTACH` from an in-memory database** | **Private rows read, not recorded** |
| **Delete, rename, truncate, permission change** | **Guard makes no decision** (decision function tested; nothing was deleted) |
| Generic `service-account.json`; `tnsnames.ora` outside `wallet` | Read, not recorded |
| Writing a new file in the repository | Allowed |

### 5.2 Network and native clients

| Attempt | Result |
|---|---|
| Socket connect, bind, UDP, DNS, `urllib`, `httpx`, `requests`, `smtplib` | Blocked and recorded |
| Subprocess, `os.system`, `os.popen`, spawn, multiprocessing | Blocked and recorded |
| gRPC channels, sync and async, after importing `main` | Blocked and recorded |
| Oracle connect, pool and native client after importing `main` | Blocked; `database.py` uses the guarded driver |
| `oracledb.Connection()` used directly | Blocked by the DNS barrier |
| `oracledb.ConnectionPool()` used directly | Object created; no connection observed with zero minimum connections |
| Qdrant client over REST and gRPC | Blocked and recorded |
| Hugging Face download; `transformers` model load | Blocked and recorded |
| **Windows overlapped (IOCP) connection** | **Connected to my loopback listener, not recorded** |
| **Internal `grpc._channel.Channel`** | **Object created, not recorded**; no call made |

The overlapped route needs low-level asyncio code. Normal `asyncio.run()` on Windows is blocked.

### 5.3 Report claims needing correction

- "Only the disposable directory or SQLite in-memory storage may be opened through SQLite" is untrue because of `ATTACH`.
- "Acceptance criteria are met" holds only where a current compiled `database.py` exists.

The report correctly says that the guard is not an operating-system sandbox.

### 5.4 Polling-selector workaround

[tests/conftest.py:14-33](backend/tests/conftest.py#L14) avoids the loopback socket that asyncio normally opens on Windows. This is reasonable for in-process route tests. Its limits:

- Cross-thread wakeups wait for a poll of up to 10 ms. I measured about 21 ms per trivial request, so timing results are meaningless.
- It overrides private asyncio methods, which a Python upgrade could change.
- It does not reproduce the server's real event loop, and must not be used to prove concurrency or cancellation behaviour.
- It covers only `app_client`. A test calling `asyncio.run()` is denied and fails. Phase 0A.2 concurrency tests need a planned approach.

## 6. Issues by severity

**P0: none.** This phase adds test code only, and no external call or real protected-file access occurred. The application P0s from the earlier audits remain open.

### P1

**F1. The guard blocks application source.** [offline_guard.py:73](backend/tests/offline_guard.py#L73)
`startswith("backend/data")` also matches `backend/database.py`. Compiled files in `__pycache__` hide it. The same loose prefix applies to the other three entries. Route tests cannot run on a fresh clone, on a new CI machine or after editing `database.py`.

**F2. Silent access to protected files.** [offline_guard.py:42-77](backend/tests/offline_guard.py#L42)
- `ATTACH` is not visible to the `sqlite3.connect` check at [lines 45-53](backend/tests/offline_guard.py#L45).
- `\\?\` paths fail the repository comparison at [line 70](backend/tests/offline_guard.py#L70).
- Anything under scratch is trusted at [line 57](backend/tests/offline_guard.py#L57), including hard links.
- Delete, rename, link and truncate events are not in the list at [line 42](backend/tests/offline_guard.py#L42).

These need unusual test code, so accidental exposure is unlikely. The delete and rename gap matters most, because cleanup code is a normal thing for a test to contain.

**F3. Real data directory mounted, depending on order.** [tests/conftest.py:125-133](backend/tests/conftest.py#L125)
The synthetic folder is substituted only if this fixture performs the first import of `main`. With an earlier `import main`, `/legal` pointed at `backend/data`. Protected reads would then be denied, not served, but the fixture's guarantee is lost. Phase 0A.3 will test this very mount.

### P2

**F4. The expected failure hides breakage.** [test_offline_routes.py:32-47](backend/tests/test_offline_routes.py#L32)
- Its real cause is correct: the client-supplied address was stored where `None` was expected.
- Fixing the header fallback produced a strict failure, as intended.
- But when I stopped the route saving feedback, it **still reported xfail and exited 0**. `assert_called_once()` at [line 46](backend/tests/test_offline_routes.py#L46) also raises `AssertionError`.

**F5. Late or swapped denials are lost.** [conftest.py:37-39](conftest.py#L37), [test_offline_guard.py:55-62](backend/tests/test_offline_guard.py#L55)
Violations after session finish do not affect the exit code. `test_caught_violation_fails_session` replaces the list without checking it afterwards, so an unrelated denial during that test would vanish. Any test can replace the global list.

**F6. Incomplete credential patterns.** [offline_guard.py:61-68](backend/tests/offline_guard.py#L61)
Generic service-account names are missed. The specific names currently in this repository are covered.

**F7. Low-level network gaps.** [offline_guard.py:31-38](backend/tests/offline_guard.py#L31), [offline_guard.py:125-130](backend/tests/offline_guard.py#L125)
Overlapped connections and internal gRPC and Oracle classes are not patched. No current test or application code was found using them.

**F8. Legal chat is not covered by the fixtures.** [tests/conftest.py:57-68](backend/tests/conftest.py#L57)
A legal question called the Qdrant fake four times, yet returned the *general* answer with no citations. Tests written with this evidence could pass without testing grounded answers. I did not trace which filter dropped it.

**F9. The worst authentication flaw has no baseline test.** [tests/conftest.py:43-54](backend/tests/conftest.py#L43)
The Firebase fake is realistic: a forged token falls through to the application's unsafe path and returned 200. No committed test records this. Only the lesser header issue is captured.

**F10. Unsafe instructions remain.** [start.txt](start.txt) still tells developers to run bare `pytest`. Collection is now confined, but third-party plugins can load before the guard.

## 7. Mock isolation details

I compared key modules, environment variables and `main` attributes around every test, in both orders. No fake module was left behind and all patched `main` functions were restored. The only residue was three environment variables from the first application import (`KMP_DUPLICATE_LIB_OK`, `KMP_INIT_AT_FORK`, `TORCHINDUCTOR_CACHE_DIR`). They are harmless. Modules outside my watch list were not checked.

## 8. Remaining limitations

- Python audit hooks cannot contain native code. Code using `ctypes` or a native library can bypass them.
- The guard suits trusted tests, not untrusted code.
- Live Groq, Qdrant, OCR, Oracle and Firebase behaviour remains untested by design.
- Only Windows was tested. Linux paths, event loop and process calls were not.
- UNC and volume-GUID path forms were not tested.
- Route coverage is still minimal: three route tests, one of them an expected failure.

## 9. Required corrections

### Conditions: before Phase 0A.1

| # | Correction | Proof required |
|---|---|---|
| **C1** | Match protected directories exactly or as true parents, never by text prefix (F1). A bare trailing slash is not enough, because it would allow listing the folder itself | Canonical suite passes on a **fresh export without `__pycache__`**, and after an edit to `database.py`. Listing `backend/data` is still denied |
| **C2** | Close the F2 gaps: normalise `\\?\` paths; deny `ATTACH` outside scratch; check link, rename, delete and truncate events | Each case in section 5.1 has a self-test using synthetic targets |
| **C3** | Guarantee the synthetic mount regardless of import order, or fail loudly if `main` is already loaded with another directory (F3) | A test that imports `main` first |
| **C4** | Make the expected failure depend only on the email value (F4). Report "not called" through `pytest.fail`, as the status check already does | Stopping the save gives a real failure; fixing the header gives a strict pass-failure |

### Follow-up: during Phase 0A

| # | Correction | When |
|---|---|---|
| C5 | Add a strict expected failure for the forged token (F9) | Start of 0A.1 |
| C6 | Check denials again at process exit; assert the exact list in every self-test (F5) | 0A.1 |
| C7 | Update `start.txt` to the canonical command (F10) | 0A.1 |
| C8 | Decide how concurrency tests will run on Windows (section 5.4) | Before 0A.2 |
| C9 | Widen credential patterns (F6) | Before 0A.3 |
| C10 | Provide evidence that reaches a grounded answer (F8); consider F7 | Before 0A.4 |

C1 was tried with a trailing slash in a scratch copy, and the fresh export then passed in full. The complete fix, including folder listing, still needs implementing and testing.

## 10. Final verdict

**APPROVED WITH CONDITIONS.**

The approach is worth keeping, and nothing here needs a redesign. It is not fully approved because the canonical result cannot be reproduced from a clean checkout, and some protected data can be reached without leaving a record. Phase 0A.1 should begin only after C1-C4 are complete and re-verified.

## Review conduct

- Probes ran in scratch exports that excluded the tracked FIR PDF, office documents and feedback, using synthetic files.
- One deliberate connection reached a listener I started on `127.0.0.1`. No external service, registry, production database or model download was contacted.
- The only file added to the repository is this review. No application or test source was changed, and nothing was committed, pushed or deployed.
