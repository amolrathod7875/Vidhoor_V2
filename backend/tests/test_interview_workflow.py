"""Synthetic interview workflow against the real ASGI routes and disposable storage."""

from io import BytesIO

from docx import Document


def test_authenticated_chat_draft_export_share_and_delete(app_client, sqlite_repo, monkeypatch):
    headers = {"Authorization": "Bearer alice-token"}
    other = {"Authorization": "Bearer bob-token"}
    monkeypatch.setenv("APP_PUBLIC_BASE_URL", "http://localhost:8080")
    chat = app_client.post("/api/chat", headers=headers, json={"message": "Hello, this is a synthetic demo."})
    assert chat.status_code == 200
    session = chat.json()["session_id"]
    route = f"/api/history/sessions/{session}"
    assert app_client.get(route, headers=other).status_code == 404

    draft = app_client.post(
        "/api/drafts/generate", headers=headers,
        json={"case_facts": "A fictional report needs a draft.", "session_id": session, "application_type": "custom"},
    )
    assert draft.status_code == 200
    draft_id = draft.json()["draft_id"]
    assert len(sqlite_repo.get_session_messages("synthetic-alice", session)) == 4
    export = app_client.get(f"/api/drafts/{draft_id}/export?format=docx", headers=headers)
    assert export.status_code == 200
    paragraphs = Document(BytesIO(export.content)).paragraphs
    assert draft.json()["draft_content"] in [item.text for item in paragraphs]
    assert app_client.get(f"/api/drafts/{draft_id}/export?format=docx", headers=other).status_code == 404

    preview = app_client.post(route + "/share/preview", headers=headers)
    assert preview.status_code == 200
    share = app_client.post(route + "/share", headers=headers, json={"approval_id": preview.json()["approval_id"]})
    assert share.status_code == 200
    public_route = "/api/shared/" + share.json()["share_id"]
    assert app_client.get(public_route).json()["messages"] == preview.json()["messages"]

    assert app_client.delete(route, headers=headers).status_code == 200
    assert app_client.get(public_route).status_code == 404
    assert app_client.get(route, headers=headers).status_code == 404
