"""Offline coverage of the declared route policies."""

import pytest


PRIVATE_ROUTES = {
    ("POST", "/api/fir/analyze"),
    ("GET", "/api/evidence"),
    ("GET", "/api/evidence/{evidence_id}"),
    ("POST", "/api/drafts/generate"),
    ("GET", "/api/drafts"),
    ("GET", "/api/drafts/{draft_id}"),
    ("PATCH", "/api/drafts/{draft_id}"),
    ("GET", "/api/drafts/{draft_id}/export"),
    ("POST", "/api/drafts/{draft_id}/email"),
    ("POST", "/api/drafts/{draft_id}/email/preview"),
    ("GET", "/api/history/sessions"),
    ("GET", "/api/history/sessions/{session_id}"),
    ("PATCH", "/api/history/sessions/{session_id}"),
    ("DELETE", "/api/history/sessions/{session_id}"),
    ("POST", "/api/history/sessions/{session_id}/share"),
    ("POST", "/api/history/sessions/{session_id}/share/preview"),
    ("DELETE", "/api/shared/{share_id}"),
}
GUEST_ROUTES = {
    ("POST", "/api/chat"),
    ("POST", "/api/prompt/enhance"),
    ("POST", "/api/feedback"),
}
PUBLIC_ROUTES = {
    ("GET", "/"),
    ("GET", "/api/connected-documents"),
    ("GET", "/api/shared/{share_id}"),
}


def test_every_application_route_declares_its_policy(app_client):
    import main
    from fastapi.routing import APIRoute

    policies = {main.require_user: set(), main.verify_optional_user: set(), None: set()}
    for route in main.app.routes:
        if isinstance(route, APIRoute):
            dependencies = [item.call for item in route.dependant.dependencies if item.call in policies]
            assert len(dependencies) <= 1
            policies[dependencies[0] if dependencies else None].update(
                (method, route.path) for method in route.methods
            )
    assert policies[main.require_user] == PRIVATE_ROUTES
    assert policies[main.verify_optional_user] == GUEST_ROUTES
    assert policies[None] == PUBLIC_ROUTES


@pytest.mark.parametrize("method,path", sorted(PRIVATE_ROUTES | GUEST_ROUTES))
def test_identity_aware_routes_reject_rejected_tokens(app_client, firebase_verifier, method, path):
    from firebase_admin.auth import ExpiredIdTokenError, InvalidIdTokenError, RevokedIdTokenError

    path = path.format(evidence_id="synthetic", draft_id="synthetic", session_id="synthetic", share_id="synthetic")
    if (method, path) not in GUEST_ROUTES:
        assert app_client.request(method, path).status_code == 401

    for token, error in (
        ("forged-token", InvalidIdTokenError("Rejected signature")),
        ("expired-token", ExpiredIdTokenError("Expired", None)),
        ("wrong-audience-token", InvalidIdTokenError("Wrong audience")),
        ("revoked-token", RevokedIdTokenError("Revoked")),
    ):
        firebase_verifier.side_effect = error
        result = app_client.request(method, path, headers={"Authorization": f"Bearer {token}"})
        assert result.status_code == 401
        assert result.headers["WWW-Authenticate"] == "Bearer"
        firebase_verifier.assert_called_with(token, check_revoked=True)


def test_bad_credentials_never_become_guest_and_outage_is_sanitized(app_client, firebase_verifier, monkeypatch):
    import main

    payload = {"message": "Synthetic feedback"}
    for headers in (
        {"Authorization": ""},
        {"Authorization": "Basic synthetic"},
        [("Authorization", "Bearer alice-token"), ("Authorization", "Bearer bob-token")],
    ):
        assert app_client.post("/api/feedback", headers=headers, json=payload).status_code == 401
    firebase_verifier.assert_not_called()

    firebase_verifier.side_effect = RuntimeError("synthetic internal diagnostic")
    headers = {"Authorization": "Bearer alice-token"}
    result = app_client.post("/api/feedback", json=payload, headers=headers)
    assert result.status_code == 503
    assert result.json() == {"detail": "Authentication temporarily unavailable"}
    monkeypatch.setattr(main, "_initialize_firebase_auth_if_configured", lambda: False)
    result = app_client.post("/api/feedback", json=payload, headers=headers)
    assert result.status_code == 503
    assert app_client.post("/api/feedback", json=payload).status_code == 200


def test_draft_delivery_uses_current_verified_owner_email(
    app_client, sqlite_repo, synthetic_users, provider_stubs, monkeypatch
):
    monkeypatch.setenv("EGRESS_EMAIL_APPROVED", "true")
    sqlite_repo.save_user_draft("synthetic-alice", "draft-1", "old@example.invalid", "custom", "Draft", "Text")
    route = "/api/drafts/draft-1/email"
    alice = {"Authorization": "Bearer alice-token", "X-User-Email": "other@example.invalid"}
    bob = {"Authorization": "Bearer bob-token"}
    assert app_client.post(route, headers=bob, json={}).status_code == 404
    assert app_client.post(route, headers=alice, json={"recipient_email": "other@example.invalid"}).status_code == 403
    synthetic_users["alice-token"]["email_verified"] = False
    assert app_client.post(route, headers=alice, json={}).status_code == 403
    provider_stubs.mail.assert_not_called()

    synthetic_users["alice-token"]["email_verified"] = True
    assert app_client.post(route, headers=alice, json={}).status_code == 409
    preview = app_client.post(route + "/preview", headers=alice).json()
    assert preview["recipient_email"] == "alice@example.invalid"
    assert preview["draft_content"] == "Text"
    sqlite_repo.update_user_draft("synthetic-alice", "draft-1", draft_content="Updated draft")
    assert app_client.post(route, headers=alice, json={"approval_id": preview["approval_id"]}).status_code == 409
    provider_stubs.mail.assert_not_called()
    preview = app_client.post(route + "/preview", headers=alice).json()
    approved = {"approval_id": preview["approval_id"]}
    sent = app_client.post(route, headers=alice, json=approved)
    assert app_client.post(route, headers=alice, json=approved).status_code == 409
    provider_stubs.mail.assert_called_once()
    assert provider_stubs.mail.call_args.kwargs["draft_content"] == "Updated draft"
    assert sent.status_code == 200
    assert sent.json()["recipient_email"] == "alice@example.invalid"
    assert provider_stubs.mail.call_args.kwargs["recipient_email"] == "alice@example.invalid"
