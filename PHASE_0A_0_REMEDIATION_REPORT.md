# Vidhoor 2.0 Phase 0A.0 remediation

**Baseline:** `5731c78` (`phase 0A`) on `main`, using Python 3.11.15 and pytest 8.4.2 in the existing `vidhoor` Conda environment on Windows. The independent review was already present as an untracked document. This work addresses C1, C2, C3, C4, C6 and C7 from that review. [Independent review](PHASE_0A_0_INDEPENDENT_REVIEW.md) · [Original Phase 0A.0 report](PHASE_0A_0_REPORT.md) · [v9 master plan](plans/Vidhoor_2.0_Final_13_Module_Implementation_Plan.txt)

## Findings and changes

| Finding | Root cause | Correction |
| --- | --- | --- |
| C1 / F1 · Cold imports | A string prefix for `backend/data` also matched `backend/database.py` and the cached bytecode hid the problem. | Check normalized path components, including each protected directory itself. The guard accepts the database module source. |
| C2 / F2 · Files and SQLite | Extended path forms could miss the repository comparison. Scratch location alone did not identify hard links. `ATTACH` used an already-open SQLite connection. Mutation events were outside the guard. | Reject Windows device, extended, UNC, alternate-stream, drive-relative and trailing-character aliases. Resolve existing paths and refuse multiply linked test files. Guard write opens and audited mutators, including both endpoints of links and renames. Confine SQLite opens and an authorizer's `ATTACH`/`VACUUM INTO` targets to approved disposable storage, and block authorizer replacement and extension loading through the guarded API. |
| C3 / F3 · Static mount | Replacing the constructor affected only a first import of `main`. | Replace the effective route on the actual app for the fixture lifetime. Fail if `/legal` has an unexpected route shape or more than one exact entry. The pre-import test checks the mounted directory and verifies that a synthetic private sentinel cannot be served. |
| C4 / F4 · Expected failure | Any `AssertionError`, including a missing save call, matched the expected failure. | Only persisting the seeded unverified email raises a dedicated exception. HTTP failures, failed save expectations and other values remain ordinary failures. Strict unexpected-pass handling remains enabled. |
| C6 / F5 · Denial accounting | Self-tests replaced the violation list. Pytest's session-finish hook ran before cleanup and interpreter exit. | Keep an internal ledger with immutable snapshots. Self-tests acknowledge exactly one denial matching the expected operation and thread. Recheck after `pytest.main()` and use a process-exit callback to enforce late denials. |
| C7 / F10 · Instructions | `start.txt` recommended unrestricted bare pytest. | Point development instructions to `python -B -m backend.tests.run_offline` from the root. Document the supported boundary in the backend README. |

**Files changed:** `conftest.py`, `backend/tests/offline_guard.py`, `backend/tests/run_offline.py`, `backend/tests/conftest.py`, `backend/tests/test_offline_guard.py`, `backend/tests/test_offline_routes.py`, `start.txt`, `backend/README.md`, `PHASE_0A_0_REPORT.md` and this report. Existing legacy assertions were preserved. The disposable verification export alone receives a comment in `backend/database.py`. The application checkout does not change.

## Verification commands

Commands use the existing `vidhoor` Python executable. Targeted direct pytest probes set `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1` before startup.

```powershell
python -B -m backend.tests.run_offline
python -B -m pytest -q --tb=short backend/tests/test_offline_guard.py
python -B -m pytest -q --tb=short -rxX backend/tests/test_offline_routes.py
python -B -m pytest -q --tb=short --ignore=backend/tests/test_offline_guard.py --ignore=backend/tests/test_offline_routes.py backend/tests
python -B -m pytest -q --collect-only backend/scripts/test_payload_indexes.py
python -B -m pytest -q --collect-only --pyargs backend.scripts.test_payload_indexes
# From backend/scripts, verify discovery is rejected there too:
python -B -m pytest -q --collect-only .
```

For the fresh export, an outer `python -B -` harness obtains paths with `git ls-files -z`. It copies current `backend/**/*.py`, root `conftest.py` and `pytest.ini` to a disposable directory. It checks for `__pycache__`, `*.pyc` and `*.pyo` before and after running the canonical command there. It excludes credentials, databases, PDFs, wallets and other data. It then appends a comment to the exported `backend/database.py` and runs the route command in that export again.

The other isolated subprocesses use `python -B -`. They install the guard before pytest and execute these exact pytest arguments:

- Reversed suite: `pytest.main(['-q', '--tb=short', 'backend/tests'], plugins=[Reverse()])`, with `pytest_collection_modifyitems` reversing collected items.
- Email cases: `pytest.main(['-q', '--tb=short', 'backend/tests/test_offline_routes.py::test_verified_identity_ignores_client_email'], plugins=[Mutate()])`, with the real behavior, a suppressed save, or a test-only verified dependency override without a client email.
- Lifecycle cases: `pytest.main(['-q', '--tb=short', 'backend/tests/test_offline_guard.py::test_database_source_remains_readable'], plugins=[Lifecycle()])`. Each case catches a denied `socket.getaddrinfo('isolated-probe.invalid', 443)` during `pytest_unconfigure`, in `atexit`, or during an expected-denial scope overlapped with another thread. The overlap case checks that exactly two unrelated/unacknowledged records remain.

## Verified results

| Check | Passed | Failed | Errors | Skipped | Deselected | Expected failures | Exit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Current checkout, canonical | 133 | 0 | 0 | 0 | 6 | 1 | 0 |
| Fresh source export, canonical | 133 | 0 | 0 | 0 | 6 | 1 | 0 |
| Reversed order, full suite | 133 | 0 | 0 | 0 | 6 | 1 | 0 |
| Targeted isolation suite | 28 | 0 | 0 | 0 | 0 | 0 | 0 |
| Legacy-only selection | 102 | 0 | 0 | 0 | 6 | 0 | 0 |
| Fresh source export, route suite after editing disposable `database.py` | 3 | 0 | 0 | 0 | 0 | 1 | 0 |
| Caught denial during pytest cleanup | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| Caught denial in `atexit` | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| Overlapping denial from another thread | 1 | 0 | 0 | 0 | 0 | 0 | 1 |
| Email probe, existing behavior | 0 | 0 | 0 | 0 | 0 | 1 | 0 |
| Email probe, save suppressed | 0 | 1 | 0 | 0 | 0 | 0 | 1 |
| Email probe, verified dependency supplies no client email | 0 | 1 strict unexpected pass | 0 | 0 | 0 | 0 | 1 |
| Operational collection (explicit file, `--pyargs`, working in scripts) | 0 | 0 | 0 | 0 | 0 | 0 | 4 each |

The targeted isolation suite exercises configured protected directory boundaries, Windows path aliases, guarded mutations, a pre-existing synthetic hard link, disposable SQLite, outside/protected attachment denial and `VACUUM INTO`. The full runs produced three framework deprecation warnings and reported no unexpected guard denials. The detailed email runs used `--disable-warnings -rxX` and confirmed the missing-save assertion and `[XPASS(strict)]` separately. The cleanup result was also reproduced with the actual runner entry point by injecting the synthetic cleanup plugin via `pytest.main`. No denial probe reached an external service or production store. A Git blob comparison confirmed that the checkout's `backend/database.py` still matches `HEAD`.

## Scope and follow-up

- The guard applies to trusted Python tests and the known provider entry points already guarded by Phase 0A.0. It is not an OS sandbox. Native libraries and low-level IOCP/gRPC/Oracle internals, externally changed files between a check and a native open, inherited descriptors, and deliberate policy mutation are outside the verified boundary. Conda runtime files are trusted because Conda itself uses hard links. Windows extended and UNC paths are rejected rather than interpreted. The Windows path and in-process route checks do not establish macOS/Linux compatibility.
- The exit enforcement covers ordinary pytest teardown and interpreter shutdown callbacks registered after guard installation. Callbacks registered before installation may run later. Forced exit, fatal native faults and OS termination can bypass Python cleanup. The canonical runner installs the guard before pytest or application imports.
- SQLite guards standard connections and checks authoritative literal attachment filenames. SQL forms whose filename the authorizer cannot resolve, and SQLite URI paths, fail closed. Native SQLite APIs and deliberately bypassing the guarded connection subclass remain outside this boundary.
- **C5** still needs the forged-token baseline during Phase 0A.1. **C8** still needs a Windows concurrency-test approach before Phase 0A.2. **C9** still needs broader credential-pattern coverage before Phase 0A.3. **C10** still needs grounded-answer fixture coverage and a review of native I/O gaps before Phase 0A.4. The `X-User-Email` vulnerability and other application findings remain open.
- No external API or registry calls, production database access, model downloads, package installs or upgrades, commits, pushes, deployments or additional expenditure. No real confidential documents or credentials were inspected. Phase 0A.1 was not started.
