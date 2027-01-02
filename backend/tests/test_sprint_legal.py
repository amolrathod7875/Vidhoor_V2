"""Synthetic checks for legal failure outcomes and the critical model policy."""

import json
from unittest.mock import Mock, patch

import pytest

from legal_status import RetrievalUnavailable


@pytest.mark.parametrize("down", [False, True])
def test_chat_distinguishes_empty_search_from_outage(app_client, provider_stubs, qdrant_stub, down):
    search = qdrant_stub.retrieve_context_with_metadata
    search.return_value = {"documents": [], "citations": []}
    if down:
        search.side_effect = RetrievalUnavailable("Synthetic connectivity failure")

    result = app_client.post("/api/chat", json={"message": "Explain BNS Section 64"})
    assert result.status_code == 200
    payload = result.json()
    assert payload["legal_status"] == ("retrieval_unavailable" if down else "insufficient_evidence")
    assert payload["citations"] == []
    assert payload["follow_ups"] == []
    assert "Synthetic connectivity failure" not in payload["response"]
    provider_stubs.groq.generate_general_response.assert_not_called()
    provider_stubs.groq.generate_legal_response.assert_not_called()


@pytest.mark.parametrize(("use_agentic", "workflow"), [("true", "linear"), ("false", "linear"), ("true", "langgraph")])
@pytest.mark.parametrize(
    "judge_output,expected",
    [
        (json.dumps({"status": "sufficient", "final_answer": "Synthetic grounded answer"}), "grounded"),
        (json.dumps({"status": "insufficient", "clarifying_question": "Which Act?"}), "insufficient_evidence"),
        ('{"status":"sufficient","final_answer":{"made_up":"answer"}}', "verification_unavailable"),
        ('{"status":"sufficient","status":"sufficient","final_answer":"unverified"}', "verification_unavailable"),
        ('{"status":"insufficient","clarifying_question":"?", "final_answer":"unverified"}', "verification_unavailable"),
        ('{"status":"sufficient","final_answer":"unverified"} trailing', "verification_unavailable"),
        ("Free-form answer from a failed judge", "verification_unavailable"),
    ],
)
def test_grounded_route_passes_real_judge_schema(
    app_client, provider_stubs, qdrant_stub, monkeypatch, judge_output, expected, use_agentic, workflow
):
    import main
    from langchain_core.runnables import RunnableLambda
    from llm_engine import LLMEngine

    monkeypatch.setenv("ENABLE_AGENTIC_RAG", use_agentic)
    monkeypatch.setenv("VIDHOOR_LEGAL_WORKFLOW", workflow)
    monkeypatch.setenv("AGENTIC_RAG_USE_ROUTER_LLM", "false")
    monkeypatch.setenv("ENABLE_INDIAN_KANOON_LINKS", "false")
    monkeypatch.setattr(main, "rerank_candidates", lambda *, query, candidates: candidates)
    judge = Mock(return_value=judge_output)
    provider_stubs.groq.legal_llm = RunnableLambda(judge)
    provider_stubs.groq._enforce_subheading_bullets = LLMEngine._enforce_subheading_bullets
    provider_stubs.groq._bold_legal_labels = LLMEngine._bold_legal_labels
    provider_stubs.groq._normalize_summary_table = LLMEngine._normalize_summary_table
    qdrant_stub.retrieve_context_with_metadata.return_value = {
        "documents": ["Synthetic statutory excerpt"],
        "citations": [{
            "doc_id": "synthetic-bns-64",
            "title": "Bharatiya Nyaya Sanhita (BNS)",
            "source": "Bharatiya Nyaya Sanhita BNS.pdf",
            "source_url": "https://example.invalid/example",
            "section": "64",
            "snippet": "Synthetic statutory excerpt",
            "confidence": 0.8,
        }],
    }

    result = app_client.post("/api/chat", json={"message": "Explain BNS Section 64"})
    assert result.status_code == 200
    payload = result.json()
    assert payload["legal_status"] == expected
    judge.assert_called_once()
    if expected == "grounded":
        assert "Synthetic grounded answer" in payload["response"]
        assert payload["citations"][0]["doc_id"] == "synthetic-bns-64"
    else:
        assert payload["citations"] == []
        assert "unverified" not in payload["response"]
    provider_stubs.groq.generate_general_response.assert_not_called()
    provider_stubs.groq.generate_legal_response.assert_not_called()


def test_hybrid_failure_does_not_look_like_no_results(monkeypatch):
    from qdrant_manager import QdrantManager

    manager = object.__new__(QdrantManager)
    monkeypatch.setattr(manager, "_build_qdrant_filter", Mock())
    query = Mock(return_value=[])
    monkeypatch.setattr(manager, "_run_hybrid_query", query)
    assert manager.retrieve_context_with_metadata("Synthetic query") == {"documents": [], "citations": []}
    query.side_effect = RuntimeError("Synthetic embedding or database failure")
    with pytest.raises(RetrievalUnavailable):
        manager.retrieve_context_with_metadata("Synthetic query")


def test_critical_chains_stay_on_original_model_after_general_switch(monkeypatch, synthetic_admission):
    from llm_engine import LEGAL_MODEL, LLMEngine
    from langchain_core.runnables import RunnableLambda

    primary = Mock(side_effect=RuntimeError("model_not_found"))
    fallback = Mock(return_value="Fallback response")
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-key")
    monkeypatch.setenv("GROQ_FALLBACK_MODEL", "openai/gpt-oss-20b")

    def build(_self, model):
        return RunnableLambda(primary if model == LEGAL_MODEL else fallback)

    with patch.object(LLMEngine, "_create_llm", build):
        engine = LLMEngine()
        assert engine.generate_general_response("Hello") == "Fallback response"
        assert engine._primary_model == LEGAL_MODEL
        assert "openai/gpt-oss-20b" in engine._models

        with pytest.raises(RuntimeError, match="Failed to generate legal response"):
            engine.generate_legal_response("Synthetic question", ["Synthetic source"])
        with pytest.raises(RuntimeError, match="Critical legal generation failed"):
            engine.generate_general_response("Synthetic FIR summary", critical=True)
        assert fallback.call_count == 1
        assert primary.call_count == 3


def test_fir_summary_survives_index_outage(app_client, synthetic_fir_document, qdrant_stub, provider_stubs):
    qdrant_stub.retrieve_context_with_metadata.side_effect = RetrievalUnavailable("Synthetic outage")
    response = app_client.post(
        "/api/fir/analyze", headers={"Authorization": "Bearer alice-token"},
        files={"file": ("synthetic.pdf", synthetic_fir_document.read_bytes(), "application/pdf")},
        data={"is_temporary_chat": "true"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["legal_status"] == "retrieval_unavailable"
    assert payload["summary"] == "Synthetic answer."
    assert payload["citations"] == []
    provider_stubs.groq.generate_legal_response.assert_not_called()


def test_vehicle_name_alone_does_not_trigger_theft_guidance():
    from main import _detect_offence_rule

    assert _detect_offence_rule("A car was involved in a collision.") is None
    assert _detect_offence_rule("A motorcycle was involved in a collision.") is None
    assert _detect_offence_rule("The motorcycle was stolen.") is not None
