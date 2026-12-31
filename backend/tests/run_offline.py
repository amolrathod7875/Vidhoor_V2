"""Run the protected backend test suite with the existing Python environment."""

from __future__ import annotations

import os
from pathlib import Path
import sys

from backend.tests import offline_guard


def main() -> int:
    if Path(sys.prefix).name.casefold() != "vidhoor":
        print("Run this command with the existing vidhoor Conda environment.", file=sys.stderr)
        return 2
    os.chdir(offline_guard.ROOT)
    offline_guard.install()

    import pytest

    # No caller-controlled pytest plugins or collection arguments.
    return int(pytest.main(["-c", "pytest.ini", "-q", "--tb=short", "-rxXs", "backend/tests"]))


if __name__ == "__main__":
    raise SystemExit(main())
