# Stage A verification

**APPROVED** for the staged Windows offline test workflow. I reviewed `git diff --cached` against `5731c78` and reran the tests from a 53-file disposable export built directly from Git index blobs. The export contained no bytecode or cache directories before or after the run. This is a targeted staged-diff verification by Codex. The existing Claude Code review remains the separate, earlier review of `5731c78`.

| Correction | Verdict and evidence |
| --- | --- |
| C1 | Pass. Cold import works from the index export, `database.py` is readable, and `backend/data` listing is denied. |
| C2 | Pass within the trusted-test boundary. The 28 guard tests covered Windows aliases, hard links, protected mutations, SQLite attachments and `VACUUM INTO`. Test scratch operations also passed. |
| C3 | Pass. The pre-import test replaced the existing mount, served a synthetic public file and returned `404` for the synthetic private file. |
| C4 | Pass. Existing behavior produced one XFAIL. Suppressing persistence produced an ordinary missing-save assertion failure. Simulating a corrected identity produced `XPASS(strict)` and exit 1. |
| C6 | Pass. Cleanup and `atexit` each preserved the recorded denial and exited 1. An overlapping denial from a second thread left both records unacknowledged and exited 1. |
| C7 | Pass. `start.txt` and the backend README specify `python -B -m backend.tests.run_offline`. Explicit operational-script collection exited 4. |

Canonical suite: **133 passed, 6 deselected, 1 expected failure, exit 0**. No failures, errors or skips. No staged files changed during verification. No external services, production data, model downloads, new dependencies or spending were involved.

No release-blocking defect was found in the verified Stage A scope. This approves the test infrastructure for trusted tests. Application exposure remains blocked by the open authentication and privacy findings, and the guard does not constitute an OS sandbox. [Review conditions](PHASE_0A_0_INDEPENDENT_REVIEW.md) · [Remediation scope and evidence](PHASE_0A_0_REMEDIATION_REPORT.md)
