# Vidhoor 2.0 Phase 0A.0 implementation report

This is the original Phase 0A.0 report. The independent review found cold-import and isolation gaps in the original run. See [the remediation report](PHASE_0A_0_REMEDIATION_REPORT.md) for current results and the supported boundary.

Reviewed the [v9 master plan](plans/Vidhoor_2.0_Final_13_Module_Implementation_Plan.txt), [repository audit](VIDHOOR_2_AUDIT.md) and [independent audit](VIDHOOR_2_INDEPENDENT_AUDIT.md). The working tree started clean on local `main` at `6ac910c` (`plan finalized`), aligned with the locally recorded `origin/main`. Validation used Python 3.11.15 and pytest 8.4.2 in the existing `vidhoor` Conda environment on Windows.

## Run the offline suite

From the repository root, with `vidhoor` active:

```powershell
conda activate vidhoor
python -B -m backend.tests.run_offline
```

Use this entry point for routine backend execution. It disables third-party pytest plugin autoload before importing pytest. The root pytest configuration also confines normal discovery to `backend/tests`. The root conftest rejects explicitly selected operational scripts before collection, and the offline policy excludes tests marked `network` or `integration` even if selected by name. There is no live mode in this runner. Test failures, collection errors, strict unexpected passes and recorded prohibited operations produce nonzero exits.

## Files and implementation

| Files | Change |
| --- | --- |
| `pytest.ini`, `conftest.py` | Set discovery, register markers, enforce scope and temporary directories, install the provider blocks before collection and turn recorded violations into a failing session. |
| `backend/tests/run_offline.py`, `backend/tests/offline_guard.py` | Bootstrap isolation before pytest imports. Use a CPython audit hook for Python networking, DNS, socket binding, subprocesses and protected paths. Clear inherited provider settings, disable dotenv, relocate home/cache/temp paths and enable offline model flags. Only the disposable directory or SQLite in-memory storage may be opened through SQLite. |
| `backend/tests/conftest.py` | Add two verified test identities and a guest, controllable Firebase verifier, Groq/OCR/translation/search/email mocks, a Qdrant fake with synthetic evidence, disposable SQLite and filesystem roots, and a generated FIR PDF. Exercise the real FastAPI routing and lifespan in-process. The static mount points to a synthetic directory. On Windows, the ASGI client uses a polling selector to avoid asyncio's loopback TCP wakeup socket. |
| `backend/tests/test_offline_guard.py`, `backend/tests/test_offline_routes.py` | Verify guard denials, disposable storage, sticky failure, guest and user-scoped history, and FIR upload through provider stubs. Record one strict expected failure for the client email header fallback. |
| Four existing test files | Mark live Groq and Qdrant coverage explicitly, remove an unused eager FlagEmbedding import, restore temporary Qdrant module stubs after each test and move parser log files into per-test scratch directories. Existing regression assertions and the real Qdrant manager constructor test are retained. |

The guard blocks known native entry points for gRPC and Oracle and reinstates the guarded Oracle driver after the application's Windows compatibility shim. It also blocks Hugging Face download entry points. Direct Python HTTP and SMTP traffic is covered by the connection/DNS barrier. In route tests, dependencies are mocked before requests and startup runs with the disposable repository. Imports cannot use the checkout's real database or `.env`. During development, the guard exposed dependency startup probes and Windows event-loop TCP initialization. The runner avoids the probes without executing shell programs or opening a listening socket. There were no application-source, deployment or dependency manifest changes.

## Verification and baseline comparison

All commands below were executed using the Python executable in the existing `vidhoor` environment. Direct pytest commands also set `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` before startup. The `-B` flag disables bytecode writes.

| Command | Passed | Failed | Skipped | Deselected | Expected failures | Exit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `python -B -m backend.tests.run_offline` | 112 | 0 | 0 | 6 | 1 | 0 |
| `python -B -m pytest -q --tb=short @legacy` | 102 | 0 | 0 | 6 | 0 | 0 |
| `python -B -m pytest -q --tb=short backend/tests/test_offline_guard.py` | 8 | 0 | 0 | 0 | 0 | 0 |
| `python -B -m pytest -q --tb=short -rxX backend/tests/test_offline_routes.py` | 2 | 0 | 0 | 0 | 1 | 0 |
| `python -B -m pytest -q --collect-only backend/scripts/test_payload_indexes.py` | 0 | 0 | 0 | 0 | 0 | 4 (target rejected before collection) |
| Caught-denial process probe described below | 1 | 0 | 0 | 0 | 0 | 1 (offline guard) |

For the legacy-only row, the exact PowerShell test selection was:

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$legacy = Get-ChildItem backend/tests/test_*.py |
    Where-Object { $_.Name -notlike 'test_offline_*' } |
    ForEach-Object { $_.FullName }
python -B -m pytest -q --tb=short @legacy
```

For the negative process probe, a fresh `python -B -` process installed the guard, attempted `socket.getaddrinfo('offline-probe.invalid', 443)`, caught `OfflineViolation`, then exited with the return value of `pytest.main(['-q', 'backend/tests/test_offline_guard.py::test_guard_accepts_disposable_sqlite'])`. The denied DNS lookup never ran and the otherwise passing test session exited 1. Guard self-tests intentionally probe DNS, loopback connect, subprocess, production-like path/SQLite and known native provider/download entry points. Each self-test isolates its expected denial record to keep genuine suite violations fatal.

The 102 legacy passes equal the independent audit pass count. The earlier Codex run omitted the Qdrant manager constructor test and did not collect the Groq integration module. Phase 0A.0 retains the constructor test, collects the Groq module, and deselects the three FIR network cases, two Qdrant integration cases and one Groq case. The independent run instead reported three live cases as skipped and three as deselected. Neither comparison implies real retrieval, inference or provider connectivity was tested.

## Open findings and limitations

- The strict expected failure documents that a verified synthetic user without an email claim can still supply `X-User-Email`. It remains open. The unsigned-token fallback, ownership gaps on session writes, sensitive storage under the public mount, PII collisions and raw provider egress remain open, as do temporary evidence persistence and sharing/delivery risks. The two-user smoke test proves one scoped read path only.
- This guard protects trusted tests and the repository's known provider paths. It is not an OS sandbox for arbitrary native code or untrusted plugins. Use the canonical runner to prevent pytest plugin autoload before isolation. The Windows polling loop is a test-only ASGI transport accommodation, not a performance or concurrency benchmark.
- Live services, actual models, cloud entitlements, legal accuracy and production behavior were outside this phase. The existing framework reports deprecation warnings for the lifecycle API and TestClient's HTTP dependency. Those versions were left untouched.
- All fixtures and negative probes used synthetic data or synthetic paths. No actual credential/wallet or confidential document contents were inspected. No new environment, installs, upgrades, paid activity, commits, pushes or deployments occurred.

## Acceptance and diff summary

Phase 0A.0 acceptance criteria are met for the supported offline workflow. The final canonical run completed in 39.68 seconds, with zero unexpected prohibited activity, zero failures and one known security expected failure. The legacy assertion baseline is preserved. The separate denied-operation and script-selection probes verified nonzero exits. The diff contains eight new test infrastructure, test and report files and four modified existing test files. Application source is untouched. Phase 0A remediation and later architecture work remain pending.
