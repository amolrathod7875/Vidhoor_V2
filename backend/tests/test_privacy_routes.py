"""Privacy behaviour of the real routes, with every provider replaced by a recorder."""

import json

import pytest

ALICE = {"Authorization": "Bearer alice-token"}
SECRETS = ("ASHA", "9876543210", "2345 6789 0123", "asha@example.invalid", "MH 12 AB 1234", "asha-patil")
FACTS = "Name: ASHA\nPhone 9876543210, Aadhaar 2345 6789 0123, asha@example.invalid, vehicle MH 12 AB 1234"


def assert_nothing_leaked(provider_stubs):
    calls = [*provider_stubs.groq.mock_calls, *provider_stubs.translate.mock_calls, *provider_stubs.search.mock_calls]
    assert calls
    sent = repr(calls)
    assert [item for item in SECRETS if item in sent] == []


def upload(client, name="asha-patil.pdf", content=b"synthetic", **data):
    return client.post("/api/fir/analyze", headers=ALICE, files={"file": (name, content, "application/pdf")}, data=data)


@pytest.mark.parametrize("headers", [ALICE, {}], ids=["user", "guest"])
@pytest.mark.parametrize("temporary", [False, True])
def test_chat_sends_no_identifiers_to_any_provider(app_client, provider_stubs, monkeypatch, headers, temporary):
    monkeypatch.setenv("ENABLE_INDIAN_KANOON_LINKS", "true")
    provider_stubs.groq.generate_general_response.return_value = "Hello <PERSON_1>"
    provider_stubs.groq.generate_follow_up_questions.return_value = ["Ask <PERSON_1>?", "Ask <PERSON_9>?"]
    provider_stubs.groq.generate_session_title.return_value = "Call with <PERSON_1>"
    response = app_client.post("/api/chat", headers=headers, json={
        "message": f"Do you know this person?\n{FACTS}", "is_temporary_chat": temporary,
        "document_contexts": [FACTS, "Name: BILAL"], "document_names": ["asha-patil.pdf", "b.pdf"],
    })
    assert response.status_code == 200
    assert response.json()["response"] == "Hello ASHA"
    assert "<PERSON_9>" not in response.text
    assert_nothing_leaked(provider_stubs)
    provider_stubs.search.assert_not_called()


def test_saved_chat_has_restored_title_and_no_identity_map(app_client, provider_stubs, sqlite_repo):
    provider_stubs.groq.generate_session_title.return_value = "Question from <PERSON_1>"
    session = app_client.post("/api/chat", headers=ALICE, json={"message": "Name: ASHA"}).json()["session_id"]
    assert [item["title"] for item in sqlite_repo.list_sessions("synthetic-alice")] == ["Question from ASHA"]
    assert all(item["masked_entities"] == {} for item in sqlite_repo.get_session_messages("synthetic-alice", session))


def test_people_in_question_and_document_are_never_swapped(app_client, provider_stubs):
    provider_stubs.groq.generate_general_response.return_value = "<PERSON_1> asked about <PERSON_2>"
    response = app_client.post("/api/chat", json={"message": "Name: ASHA", "document_contexts": ["Name: BILAL"]})
    assert response.json()["response"] == "ASHA asked about BILAL"


def test_stale_document_placeholder_is_not_restored_as_the_new_person(app_client, provider_stubs):
    provider_stubs.groq.generate_general_response.side_effect = (
        lambda prompt, **_: prompt.split("Document context:\n")[1].split("User question:")[0]
    )
    response = app_client.post("/api/chat", json={
        "message": "Name: ASHA", "document_contexts": ["<PERSON_1> is the complainant"],
    })
    assert "[unresolved identity A] is the complainant" in response.json()["response"]


def test_altered_placeholder_withholds_the_answer_and_saves_nothing(app_client, provider_stubs, sqlite_repo):
    provider_stubs.groq.generate_general_response.return_value = "The person is <PERSON_7>"
    response = app_client.post("/api/chat", headers=ALICE, json={"message": "Name: ASHA"})
    assert response.status_code == 502
    assert "withheld" in response.json()["detail"]
    assert sqlite_repo.list_sessions("synthetic-alice") == []


def test_legal_search_uses_fixed_terms_and_respects_temporary_mode(app_client, provider_stubs, monkeypatch):
    monkeypatch.setenv("ENABLE_INDIAN_KANOON_LINKS", "true")
    import main

    grounded = ("grounded", "Answer")
    monkeypatch.setattr(main, "_build_agentic_rag_runner", lambda *_: type("Runner", (), {
        "run": lambda self, **_: type("Result", (), {
            "response": grounded[1], "citations": [], "overall_confidence": None, "legal_status": grounded[0],
        })(),
    })())
    body = {"message": "Recent offence of murder by ASHA 9876543210"}
    assert app_client.post("/api/chat", json={**body, "is_temporary_chat": True}).status_code == 200
    provider_stubs.search.assert_not_called()
    assert app_client.post("/api/chat", json=body).status_code == 200
    provider_stubs.search.assert_called_once()
    assert provider_stubs.search.call_args.kwargs["query"] == "murder"


def test_confidential_processing_is_refused_by_default_before_any_provider(app_client, provider_stubs, monkeypatch):
    monkeypatch.delenv("EGRESS_LLM_CONFIDENTIAL_APPROVED")
    responses = [
        app_client.post("/api/drafts/generate", headers=ALICE, json={"case_facts": FACTS}),
        upload(app_client),
        app_client.post("/api/chat", json={"message": "Summarise", "document_context": FACTS}),
    ]
    assert [item.status_code for item in responses] == [403, 403, 403]
    assert provider_stubs.groq.mock_calls == []
    provider_stubs.ocr.extract_pages_from_bytes.assert_not_called()
    provider_stubs.translate.assert_not_called()


def test_documents_need_full_detection(app_client, provider_stubs, monkeypatch):
    import main

    monkeypatch.setattr(main.get_pii_vault(), "_analyzer", None)
    assert upload(app_client).status_code == 403
    provider_stubs.ocr.extract_pages_from_bytes.assert_not_called()


def test_document_is_masked_before_translation_and_every_later_call(app_client, provider_stubs, sqlite_repo):
    provider_stubs.ocr.extract_pages_from_bytes.return_value = [{"page": 1, "text": FACTS}]
    provider_stubs.translate.side_effect = lambda pages, **_: [
        {"page": 1, "text_en": pages[0]["text"] + "\nWitness: BILAL", "detected_language": "mr"}
    ]
    provider_stubs.groq.generate_general_response.return_value = "<PERSON_1> and <PERSON_2>"
    response = upload(app_client, query="Focus on ASHA", session_id="fir-1")
    assert response.status_code == 200
    assert response.json()["summary"] == "ASHA and BILAL"
    assert FACTS in response.json()["extracted_pages"][0]["text_en"]
    assert_nothing_leaked(provider_stubs)
    assert "BILAL" not in repr(provider_stubs.groq.mock_calls)


def test_translation_that_changes_a_placeholder_falls_back_to_the_masked_original(app_client, provider_stubs):
    provider_stubs.ocr.extract_pages_from_bytes.return_value = [{"page": 1, "text": "Name: ASHA filed this report"}]
    provider_stubs.translate.side_effect = lambda pages, **_: [
        {"page": 1, "text_en": "Name: <Person 1> filed", "detected_language": "mr"}
    ]
    response = upload(app_client)
    assert response.status_code == 200
    assert response.json()["extracted_pages"][0]["text_en"] == "Name: ASHA filed this report"


def test_oversized_upload_is_rejected_before_processing(app_client, provider_stubs, monkeypatch):
    import main

    monkeypatch.setattr(main, "_MAX_UPLOAD_BYTES", 10)
    assert upload(app_client, content=b"%PDF-" + b"x" * 20).status_code == 413
    provider_stubs.ocr.extract_pages_from_bytes.assert_not_called()


def test_draft_uses_one_identity_map_and_is_never_emailed_unread(app_client, provider_stubs, sqlite_repo):
    sqlite_repo.save_chat_turn("synthetic-alice", "s-1", "Name: BILAL", "Noted, BILAL", {})
    provider_stubs.groq.generate_general_response.return_value = "<PERSON_1> against <PERSON_2>"
    response = app_client.post("/api/drafts/generate", headers=ALICE, json={
        "case_facts": FACTS, "session_id": "s-1", "auto_email_to_user": True,
    })
    assert response.status_code == 200
    assert response.json()["draft_content"] == "ASHA against BILAL"
    assert response.json()["email_sent"] is False
    provider_stubs.mail.assert_not_called()
    assert "BILAL" not in repr(provider_stubs.groq.mock_calls)
    assert_nothing_leaked(provider_stubs)


def test_temporary_chat_cannot_create_a_saved_draft(app_client, provider_stubs, sqlite_repo):
    response = app_client.post(
        "/api/drafts/generate", headers=ALICE, json={"case_facts": FACTS, "is_temporary_chat": True},
    )
    assert response.status_code == 409
    assert sqlite_repo.list_user_drafts("synthetic-alice") == []
    assert provider_stubs.groq.mock_calls == []


def test_share_is_a_revocable_approved_snapshot(app_client, sqlite_repo, monkeypatch):
    sqlite_repo.save_chat_turn("synthetic-alice", "s-1", "Hi", "Hello", {"<PERSON_1>": "ASHA"})
    route = "/api/history/sessions/s-1/share"
    assert app_client.post(route, headers={**ALICE, "Origin": "http://localhost:8080"}, json={}).status_code == 503

    monkeypatch.setenv("APP_PUBLIC_BASE_URL", "http://localhost:8080")
    assert app_client.post(route, headers=ALICE, json={}).status_code == 409
    preview = app_client.post(route + "/preview", headers=ALICE).json()
    approval = {"approval_id": preview["approval_id"]}
    sqlite_repo.save_chat_turn("synthetic-alice", "s-1", "Changed after preview", "Second turn", {})
    assert app_client.post(route, headers=ALICE, json=approval).status_code == 409

    preview = app_client.post(route + "/preview", headers=ALICE).json()
    approval = {"approval_id": preview["approval_id"]}
    published = app_client.post(route, headers={**ALICE, "Origin": "https://other.example.invalid"}, json=approval)
    assert published.status_code == 200
    created = published.json()
    assert created["share_url"].startswith("http://localhost:8080/shared/")
    assert app_client.post(route, headers=ALICE, json=approval).status_code == 409
    snapshot_url = f"/api/shared/{created['share_id']}"
    sqlite_repo.save_chat_turn("synthetic-alice", "s-1", "After publishing", "Private turn", {})

    shared = app_client.get(snapshot_url)
    assert shared.status_code == 200
    assert shared.headers["Cache-Control"] == "no-store"
    assert shared.json()["messages"] == preview["messages"]
    for value in ("ASHA", "session_id", "owner_id", "After publishing", "masked_entities"):
        assert value not in json.dumps(shared.json())

    bob = {"Authorization": "Bearer bob-token"}
    assert app_client.delete(snapshot_url, headers=bob).status_code == 404
    assert app_client.get(snapshot_url).status_code == 200
    assert app_client.delete(snapshot_url, headers=ALICE).status_code == 204
    assert app_client.get(snapshot_url).status_code == 404

    preview = app_client.post(route + "/preview", headers=ALICE).json()
    created = app_client.post(route, headers=ALICE, json={"approval_id": preview["approval_id"]}).json()
    assert app_client.delete("/api/history/sessions/s-1", headers=ALICE).status_code == 200
    assert app_client.get(f"/api/shared/{created['share_id']}").status_code == 404


def test_unlisted_origins_get_no_cors_access(app_client):
    for origin, expected in (("https://other.vercel.app", None), ("http://localhost:8080", "http://localhost:8080")):
        response = app_client.get("/", headers={"Origin": origin})
        assert response.headers.get("access-control-allow-origin") == expected


def test_application_serves_legal_files_only_through_the_manifest():
    import main
    from services.public_corpus import PUBLIC_CORPUS, PublicCorpusFiles

    mount, = [route for route in main.app.router.routes if getattr(route, "path", None) == "/legal"]
    assert isinstance(mount.app, PublicCorpusFiles)
    assert mount.app.all_directories == [PUBLIC_CORPUS]
    assert PUBLIC_CORPUS.name == "public_legal"
