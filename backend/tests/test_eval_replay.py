import json

import pytest

from backend.tests.run_eval import DEFAULT_REPLAY, evaluate, run_replay


@pytest.fixture
def replay():
    return json.loads(DEFAULT_REPLAY.read_text(encoding="utf-8"))


def test_frozen_contract_replay(replay, tmp_path):
    output = tmp_path / "summary.json"
    assert run_replay(DEFAULT_REPLAY, output) == 0
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["dataset"] == "synthetic-contract-v1"
    assert report["summary"]["passed"] == len(replay["cases"])
    assert set(report["summary"]["by_language"]) == {"en", "hi", "mr"}


@pytest.mark.parametrize("mutation", [
    {"title": "Different Synthetic Act"},
    {"section": "7"},
    {"section": "7(3)", "snippet": "This mentions 7(2) but is not an exact citation."},
    {"version": "superseded-version"},
])
def test_wrong_act_subsection_or_version_fails_even_with_same_numeral(replay, mutation):
    response = replay["responses"]["exact-citation"]
    response["citations"][0].update(mutation)
    report = evaluate(replay["cases"], lambda case: replay["responses"][case["id"]])
    assert report["summary"]["failed"] == 1
    assert report["results"][0]["recall"] == 0


def test_outage_and_transport_error_do_not_count_as_insufficient_evidence(replay, tmp_path):
    response = replay["responses"]["missing-evidence"]
    response["legal_status"] = "retrieval_unavailable"
    replay["responses"].pop("judge-unavailable")
    path = tmp_path / "failed.json"
    path.write_text(json.dumps(replay), encoding="utf-8")
    report = evaluate(replay["cases"], lambda case: replay["responses"][case["id"]])
    assert report["summary"]["failed"] == 2
    assert report["summary"]["errors"] == 1
    assert run_replay(path) == 1


def test_extra_citations_cannot_turn_grounded_output_into_an_abstention(replay):
    response = replay["responses"]["missing-evidence"]
    response["citations"] = replay["responses"]["exact-citation"]["citations"]
    report = evaluate(replay["cases"], lambda case: replay["responses"][case["id"]])
    assert report["summary"]["failed"] == 1


def test_replay_comparison_rejects_missing_cases_and_per_case_evidence_loss(tmp_path):
    from copy import deepcopy
    from backend.tests.check_eval import compare_reports

    output = tmp_path / "reference.json"
    assert run_replay(DEFAULT_REPLAY, output) == 0
    baseline = json.loads(output.read_text(encoding="utf-8"))
    candidate = deepcopy(baseline)
    assert compare_reports(baseline, candidate) == []
    candidate["results"][0]["recall"] = 0
    assert compare_reports(baseline, candidate) == ["exact-citation"]
    candidate["results"].pop()
    with pytest.raises(ValueError, match="unique cases"):
        compare_reports(baseline, candidate)
    candidate = deepcopy(baseline)
    candidate["cases_sha256"] = "changed"
    with pytest.raises(ValueError, match="frozen"):
        compare_reports(baseline, candidate)
