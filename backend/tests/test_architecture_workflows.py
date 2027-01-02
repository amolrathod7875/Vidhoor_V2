from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from docx import Document

from services.public_wag import PublicEvidence, discover_public_evidence, extract_public_evidence
from services.session_context import masked_recent_user_context


def test_draft_context_only_contains_whole_owned_user_statements(sqlite_repo):
    alice = "synthetic-alice"
    sqlite_repo.save_chat_turn(alice, "s", "Earlier user detail", "Invented detail", {})
    sqlite_repo.save_chat_turn(alice, "s", "Latest correction", "Another assistant claim", {})
    assert masked_recent_user_context(sqlite_repo, str.upper, alice, "s") == '["EARLIER USER DETAIL","LATEST CORRECTION"]'
    assert masked_recent_user_context(sqlite_repo, str.upper, alice, "s", max_chars=24) == '["LATEST CORRECTION"]'
    assert masked_recent_user_context(sqlite_repo, str.upper, "synthetic-bob", "s") == "[]"


def test_draft_revisions_are_immutable_and_exports_are_owner_scoped(app_client, sqlite_repo):
    owner = "synthetic-alice"
    draft_id = "synthetic-revisions"
    sqlite_repo.save_user_draft(owner, draft_id, None, "custom", "Test", "Original [MISSING]")
    before = sqlite_repo.get_user_draft(owner, draft_id)["revision_id"]
    sqlite_repo.update_user_draft(owner, draft_id, draft_content="Amended [MISSING]")
    second = sqlite_repo.get_user_draft(owner, draft_id)["revision_id"]
    sqlite_repo.update_user_draft(owner, draft_id, draft_content="Original [MISSING]")
    assert len({before, second, sqlite_repo.get_user_draft(owner, draft_id)["revision_id"]}) == 3
    assert sqlite_repo.get_draft_revision(owner, draft_id, before)["draft_content"] == "Original [MISSING]"
    assert sqlite_repo.get_draft_revision("synthetic-bob", draft_id, before) is None

    url = f"/api/drafts/{draft_id}/export?format=docx&revision_id={second}"
    assert app_client.get(url, headers={"Authorization": "Bearer bob-token"}).status_code == 404
    response = app_client.get(url, headers={"Authorization": "Bearer alice-token"})
    assert response.status_code == 200
    assert "Amended [MISSING]" in [p.text for p in Document(BytesIO(response.content)).paragraphs]


def test_wag_discovery_discloses_only_fixed_terms_and_refuses_unapproved_hosts():
    search = Mock(return_value=[
        {"href": "https://other.invalid/legal", "title": "Outside the policy"},
        {"href": "https://law.example.invalid/statute#section", "title": "Synthetic law"},
    ])
    domains = frozenset({"law.example.invalid"})
    query = "BNS Section 64 involving alice@example.invalid"
    assert discover_public_evidence(query, approved=False, domains=domains, search=search) == []
    search.assert_not_called()
    results = discover_public_evidence(query, approved=True, domains=domains, search=search)
    search.assert_called_once_with("Bharatiya Nyaya Sanhita section 64 site:law.example.invalid", max_results=5)
    assert results == [PublicEvidence("https://law.example.invalid/statute", "Synthetic law")]


def test_crawl4ai_boundary_drops_unapproved_redirect():
    domain = frozenset({"law.example.invalid"})
    candidate = PublicEvidence("https://law.example.invalid/statute", "Synthetic law")
    crawler = SimpleNamespace(arun=AsyncMock(return_value=SimpleNamespace(
        success=True, url="https://other.invalid/redirect", markdown="Synthetic untrusted content",
    )))
    # The mocked coroutine completes without sockets or an event loop.
    with pytest.raises(StopIteration) as response:
        extract_public_evidence(candidate, domains=domain, isolated_crawler=crawler, approved=True).send(None)
    assert response.value.value is None
    crawler.arun.assert_awaited_once_with(url=candidate.url)


def test_langgraph_runs_the_same_linear_pipeline_and_never_skips_judge():
    pytest.importorskip("langgraph")
    from agentic_rag import AgenticRagResult, AgenticRagRunner, RouterDecision
    from services.legal_graph import run_legal_graph

    runner = AgenticRagRunner.__new__(AgenticRagRunner)
    runner._route = Mock(return_value=(RouterDecision([None], []), False))
    runner._retrieve = Mock(return_value={"insufficient": False})
    runner._answer_with_retrieval = Mock(return_value=AgenticRagResult(response="Synthetic grounded answer"))
    params = {"masked_query": "Synthetic", "masked_document_context": ""}
    assert run_legal_graph(runner, **params) == runner.run(**params)
    assert runner._route.call_count == 2
    assert runner._retrieve.call_count == 2
    assert runner._answer_with_retrieval.call_count == 2


def test_retrieval_must_cover_every_requested_reference_before_judging():
    from agentic_rag import AgenticRagRunner

    runner = AgenticRagRunner.__new__(AgenticRagRunner)
    runner._helpers = SimpleNamespace(
        citation_matches_requested_references=lambda citation, refs: citation in refs,
    )
    runner._judge = Mock()
    result = runner.judge_evidence(
        masked_query="Synthetic Sections 7 and 8", requested_refs=["7", "8"],
        context_blocks=["Synthetic evidence for 7"], citations=["7"], overall_confidence=1.0,
    )
    assert result.legal_status == "insufficient_evidence"
    runner._judge.assert_not_called()


def test_translation_accepts_digit_script_changes_but_refuses_reordered_numbers():
    from services.translate_helsinki import preserves_numeric_fields

    source = "२०२७ ०१ ०७"
    assert preserves_numeric_fields(source, "2027 01 07")
    assert not preserves_numeric_fields(source, "01 2027 07")
    assert not preserves_numeric_fields(source, "2027 01")


def test_manifest_listing_reads_the_allowlist_once(tmp_path, monkeypatch):
    from services import public_corpus

    for name in ("first.txt", "second.txt", "unlisted.txt"):
        (tmp_path / name).write_text("Synthetic", encoding="utf-8")
    manifest = Mock(return_value={"first.txt", "second.txt"})
    monkeypatch.setattr(public_corpus, "approved_files", manifest)
    assert [name for name, _ in public_corpus.list_public_files(tmp_path)] == ["first.txt", "second.txt"]
    manifest.assert_called_once()
