"""Read the aggregate result of a Vidhoor offline evaluation report."""

import argparse
import json
from pathlib import Path


def compare_reports(baseline: dict, candidate: dict) -> list[str]:
    if (
        not baseline.get("cases_sha256")
        or baseline.get("cases_sha256") != candidate.get("cases_sha256")
        or baseline.get("dataset") != candidate.get("dataset")
    ):
        raise ValueError("Reports must use the same frozen case manifest")
    before = {row["id"]: row for row in baseline["results"]}
    after = {row["id"]: row for row in candidate["results"]}
    if not before or before.keys() != after.keys() or len(before) != len(baseline["results"]) or len(after) != len(candidate["results"]):
        raise ValueError("Reports must cover the same unique cases")
    return [
        case_id for case_id, previous in before.items()
        if not after[case_id]["passed"]
        or previous.get("expected_status") != after[case_id].get("expected_status")
        or any(
            previous.get(metric) is not None
            and (after[case_id].get(metric) is None or after[case_id][metric] < previous[metric])
            for metric in ("precision", "recall")
        )
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--candidate", type=Path, help="Compare the same frozen cases against the reference report")
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        if args.candidate:
            candidate = json.loads(args.candidate.read_text(encoding="utf-8"))
            regressions = compare_reports(report, candidate)
            print(f"{len(regressions)} cases failed the synthetic comparison")
            return int(bool(regressions))
        summary = report["summary"]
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
