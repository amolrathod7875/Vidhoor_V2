"""Read the aggregate result of a Vidhoor offline evaluation report."""

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        summary = json.loads(args.report.read_text(encoding="utf-8"))["summary"]
        counts = [summary[name] for name in ("total_cases", "passed", "failed", "errors")]
        if any(type(value) is not int or value < 0 for value in counts):
            raise ValueError("Invalid count")
        total, passed, failed, errors = counts
        if not total or passed + failed != total or errors > failed:
            raise ValueError("Inconsistent summary")
    except (OSError, ValueError, KeyError, TypeError):
        print("Invalid offline evaluation report")
        return 2
    print(f"{passed}/{total} passed, {failed} failed, {errors} errors")
    return int(failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
