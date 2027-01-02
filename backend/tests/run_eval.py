"""Score legal workflow replay without reading credentials or making network calls."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import Any

DEFAULT_REPLAY = Path(__file__).with_name("eval_replay.json")

_ACT_NAMES = {
    "bns": "bharatiyanyayasanhita",
    "bnss": "bharatiyanagariksurakshasanhita",
    "bsa": "bharatiyasakshyaadhiniyam",
    "ipc": "indianpenalcode",
    "constitution": "constitutionofindia",
    "itact": "informationtechnologyact2000",
    "itact2000": "informationtechnologyact2000",
    "informationtechnologyact": "informationtechnologyact2000",
}
_EXPECTED_STATUSES = {"grounded", "insufficient_evidence", "retrieval_unavailable", "verification_unavailable"}


def _act(value: str) -> str:
    name = re.sub(r"[^a-z0-9]", "", value.casefold().removesuffix(".pdf"))
    return _ACT_NAMES.get(name, name)


def _reference(value: str) -> str:
    reference = re.sub(r"^(?:section|sec\.?|article|art\.?)\s+", "", value.strip(), flags=re.I)
    return re.sub(r"\s+", "", reference).casefold()


def _citation_matches(citation: dict[str, Any], act: str, reference: str, version: str | None) -> bool:
    labels = [citation.get("title"), citation.get("source"), citation.get("act")]
    sources = {_act(label) for label in labels if isinstance(label, str)}
    label = citation.get("section") or citation.get("article")
    return (
        act in sources
        and isinstance(label, str)
        and _reference(label) == reference
        and (version is None or citation.get("version") == version)
    )


def _score(case: dict[str, Any], body: Any) -> dict[str, Any]:
    if not isinstance(body, dict):
        raise ValueError("Expected a response object")
    status = body.get("legal_status")
    citations = body.get("citations")
    if not isinstance(status, str) or status not in _EXPECTED_STATUSES:
        raise ValueError("Missing or invalid legal status")
    if not isinstance(citations, list) or any(not isinstance(item, dict) for item in citations):
        raise ValueError("Invalid citation list")
    text = body.get("response")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Missing response text")

    expected = case["expected_status"]
    pairs = [
        (_act(item["act"]), _reference(item["reference"]), item.get("version"))
        for item in case.get("expected_evidence", [])
    ]
    hits = [
        any(_citation_matches(citation, act, ref, version) for citation in citations)
        for act, ref, version in pairs
    ]
    relevant = sum(
        any(_citation_matches(citation, act, ref, version) for act, ref, version in pairs)
        for citation in citations
    )
    return {
        "status": status,
        "expected_status": expected,
        "precision": relevant / len(citations) if citations else (0.0 if pairs else None),
        "recall": sum(hits) / len(hits) if hits else None,
        "passed": status == expected and all(hits) and relevant == len(citations),
    }


def evaluate(cases: list[dict[str, Any]], respond: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
    if not cases:
        raise ValueError("Evaluation requires at least one case")
    ids = [case["id"] for case in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("Case IDs must be unique")

    results = []
    for case in cases:
        expected = case["expected_status"]
        evidence = case.get("expected_evidence", [])
        if expected not in _EXPECTED_STATUSES or (expected == "grounded") != bool(evidence):
            raise ValueError(f"Invalid expected status or evidence for {case['id']}")
        language = case.get("language", "unspecified")
        try:
            outcome = _score(case, respond(case))
        except Exception as exc:
            outcome = {"passed": False, "error": type(exc).__name__, "expected_status": expected}
        results.append({"id": case["id"], "language": language, **outcome})

    languages: dict[str, dict[str, int]] = {}
    for result in results:
        group = languages.setdefault(result["language"], {"cases": 0, "passed": 0})
        group["cases"] += 1
        group["passed"] += int(result["passed"])
    passed = sum(result["passed"] for result in results)
    return {
        "summary": {
            "total_cases": len(results),
            "passed": passed,
            "failed": len(results) - passed,
            "errors": sum("error" in result for result in results),
            "by_language": languages,
        },
        "results": results,
    }


def run_replay(path: Path, output: Path | None = None) -> int:
    fixture = json.loads(path.read_text(encoding="utf-8"))
    report = evaluate(fixture["cases"], lambda case: fixture["responses"][case["id"]])
    report["dataset"] = fixture["dataset"]
    canonical_cases = json.dumps(fixture["cases"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    report["cases_sha256"] = sha256(canonical_cases.encode()).hexdigest()
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    if output is None:
        print(rendered)
    else:
        output.write_text(rendered + "\n", encoding="utf-8")
        print(json.dumps(report["summary"], ensure_ascii=False))
    return int(report["summary"]["failed"] > 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, default=DEFAULT_REPLAY)
    parser.add_argument("--output", type=Path)
    options = parser.parse_args()
    try:
        return run_replay(options.replay, options.output)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Unable to evaluate replay ({type(exc).__name__})")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
