import pytest


def test_preimported_application_serves_only_synthetic_public_files(request, monkeypatch, tmp_path, synthetic_public_root):
    import main
    from starlette.routing import Mount
    from starlette.staticfiles import StaticFiles

    (tmp_path / "private-sentinel.txt").write_text("synthetic private sentinel", encoding="utf-8")
    (synthetic_public_root / "public-sentinel.txt").write_text("synthetic public sentinel", encoding="utf-8")
    routes = [route for route in main.app.router.routes if getattr(route, "path", None) != "/legal"]
    routes.append(Mount("/legal", app=StaticFiles(directory=tmp_path), name="legal"))
    monkeypatch.setattr(main.app.router, "routes", routes)

    client = request.getfixturevalue("app_client")
    mount, = [route for route in main.app.router.routes if getattr(route, "path", None) == "/legal"]
    assert mount.app.all_directories == [synthetic_public_root]
    assert client.get("/legal/public-sentinel.txt").text == "synthetic public sentinel"
    assert client.get("/legal/private-sentinel.txt").status_code == 404


def test_history_uses_verified_identity_and_disposable_storage(app_client, sqlite_repo, guest_headers):
    sqlite_repo.save_chat_turn("synthetic-alice", "alice-session", "Synthetic question", "Synthetic answer", {})

    guest = app_client.get("/api/history/sessions", headers=guest_headers)
    alice = app_client.get("/api/history/sessions", headers={"Authorization": "Bearer alice-token"})
    bob = app_client.get("/api/history/sessions", headers={"Authorization": "Bearer bob-token"})

    assert guest.status_code == 401
    assert alice.status_code == 200
    assert [entry["session_id"] for entry in alice.json()] == ["alice-session"]
    assert bob.status_code == 200
    assert bob.json() == []


def test_fir_fixture_pdf_routes_through_provider_stubs(app_client, synthetic_fir_document, provider_stubs):
    result = app_client.post(
        "/api/fir/analyze",
        headers={"Authorization": "Bearer alice-token"},
        files={"file": (synthetic_fir_document.name, synthetic_fir_document.read_bytes(), "application/pdf")},
        data={"is_temporary_chat": "true"},
    )

    assert result.status_code == 200
    provider_stubs.ocr.extract_pages_from_bytes.assert_called_once()
    provider_stubs.translate.assert_called_once()
    provider_stubs.groq.generate_general_response.assert_called_once()


class _UnverifiedEmailPersisted(Exception):
    pass


@pytest.mark.xfail(strict=True, raises=_UnverifiedEmailPersisted, reason="Open Phase 0A finding: verified identity trusts a client email header when the claim is absent")
def test_verified_identity_ignores_client_email(app_client, synthetic_users, sqlite_repo, monkeypatch):
    synthetic_users["alice-token"].pop("email")
    from unittest.mock import Mock

    save_feedback = Mock()
    monkeypatch.setattr(sqlite_repo, "save_user_feedback", save_feedback)
    response = app_client.post(
        "/api/feedback",
        headers={"Authorization": "Bearer alice-token", "X-User-Email": "unverified@example.invalid"},
        json={"message": "Synthetic feedback for the isolation test"},
    )
    if response.status_code != 200:
        pytest.fail(f"Fixture route returned HTTP {response.status_code}")
    save_feedback.assert_called_once()
    stored_email = save_feedback.call_args.kwargs["user_email"]
    if stored_email == "unverified@example.invalid":
        raise _UnverifiedEmailPersisted("Client-supplied email was persisted without a verified claim")
    assert stored_email is None
