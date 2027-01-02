"""Synthetic fixtures for exercising FastAPI routes in-process."""

import asyncio
from io import BytesIO
import selectors
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


class _PollingSelector(selectors.SelectSelector):
    """Wake for cross-thread test requests without a Windows TCP self-pipe."""

    def select(self, timeout=None):
        delay = 0.01 if timeout is None else min(timeout, 0.01)
        if not self.get_map():
            time.sleep(delay)
            return []
        return super().select(delay)


class _InProcessEventLoop(asyncio.SelectorEventLoop):
    def __init__(self):
        super().__init__(_PollingSelector())

    def _make_self_pipe(self):
        self._csock = None

    def _close_self_pipe(self):
        pass

@pytest.fixture
def synthetic_users():
    return {
        "alice-token": {"uid": "synthetic-alice", "email": "alice@example.invalid", "email_verified": True},
        "bob-token": {"uid": "synthetic-bob", "email": "bob@example.invalid", "email_verified": True},
    }


@pytest.fixture
def guest_headers():
    return {}


@pytest.fixture
def firebase_verifier(synthetic_users):
    def verify(token, **kwargs):
        if token not in synthetic_users:
            from firebase_admin.auth import InvalidIdTokenError

            raise InvalidIdTokenError("Unknown synthetic token")
        return dict(synthetic_users[token])

    return Mock(side_effect=verify)


@pytest.fixture
def legal_evidence():
    return {"doc_id": "synthetic-act-1", "title": "Synthetic Act", "source": "synthetic.txt",
            "snippet": "Section 1 defines a fictional procedure.", "section": "1",
            "source_url": "https://example.invalid/synthetic", "confidence": 0.8}


@pytest.fixture
def qdrant_stub(legal_evidence):
    return Mock(
        retrieve_context_with_metadata=Mock(return_value={"documents": [legal_evidence["snippet"]], "citations": [legal_evidence]}),
        get_status=Mock(return_value={"status": "synthetic"}),
    )


@pytest.fixture
def synthetic_fir_text():
    return "Synthetic training record. A fictional report describes a missing bicycle."


@pytest.fixture
def synthetic_fir_document(tmp_path, synthetic_fir_text):
    from reportlab.pdfgen.canvas import Canvas

    output = BytesIO()
    pdf = Canvas(output)
    pdf.drawString(40, 720, synthetic_fir_text)
    pdf.save()
    path = tmp_path / "synthetic-fir.pdf"
    path.write_bytes(output.getvalue())
    return path


@pytest.fixture
def provider_stubs(synthetic_fir_text):
    return SimpleNamespace(
        groq=Mock(
            generate_general_response=Mock(return_value="Synthetic answer."),
            generate_legal_response=Mock(return_value="Synthetic legal answer."),
            generate_enhanced_prompt=Mock(return_value="Synthetic enhanced prompt."),
            generate_session_title=Mock(return_value="Synthetic session"),
            generate_follow_up_questions=Mock(return_value=[]),
        ),
        ocr=Mock(extract_pages_from_bytes=Mock(return_value=[{"page": 1, "text": synthetic_fir_text}])),
        translate=Mock(return_value=[{"page": 1, "text_en": synthetic_fir_text, "detected_language": "en"}]),
        search=Mock(return_value=[]),
        mail=Mock(return_value=(True, "Synthetic delivery recorded")),
    )


@pytest.fixture
def sqlite_repo(tmp_path):
    from sqlite_chat_repo import SQLiteChatHistoryRepository

    repo = SQLiteChatHistoryRepository(tmp_path / "synthetic.sqlite3")
    try:
        yield repo
    finally:
        repo._conn.close()


@pytest.fixture(scope="session")
def synthetic_public_root(tmp_path_factory):
    return tmp_path_factory.mktemp("synthetic-public")


@pytest.fixture
def app_client(monkeypatch, sqlite_repo, provider_stubs, qdrant_stub, firebase_verifier, synthetic_public_root):
    from fastapi.staticfiles import StaticFiles
    from fastapi.testclient import TestClient
    from starlette.routing import Mount

    import main

    routes = main.app.router.routes
    legal_routes = [route for route in routes if getattr(route, "path", None) == "/legal"]
    if len(legal_routes) > 1 or any(not isinstance(route, Mount) for route in legal_routes):
        pytest.fail("Cannot safely replace an unexpected /legal route")
    synthetic_mount = Mount("/legal", app=StaticFiles(directory=synthetic_public_root), name="legal")
    isolated_routes = [synthetic_mount if route in legal_routes else route for route in routes]
    if not legal_routes:
        isolated_routes.append(synthetic_mount)
    monkeypatch.setattr(main.app.router, "routes", isolated_routes)

    # Synthetic fixtures are the only confidential input these tests process.
    monkeypatch.setenv("EGRESS_LLM_CONFIDENTIAL_APPROVED", "true")
    monkeypatch.setattr(main, "get_chat_repo", lambda: sqlite_repo)
    monkeypatch.setattr(main, "get_llm_engine", lambda: provider_stubs.groq)
    monkeypatch.setattr(main, "get_ocr_service", lambda: provider_stubs.ocr)
    monkeypatch.setattr(main, "get_qdrant_manager", lambda: qdrant_stub)
    monkeypatch.setattr(main, "translate_pages_to_english", provider_stubs.translate)
    monkeypatch.setattr(main, "fetch_indian_kanoon_case_links", provider_stubs.search)
    monkeypatch.setattr(main, "send_legal_draft_email", provider_stubs.mail)
    monkeypatch.setattr(main, "_initialize_firebase_auth_if_configured", lambda: True)
    monkeypatch.setattr(main.firebase_auth, "verify_id_token", firebase_verifier)
    options = {"loop_factory": _InProcessEventLoop} if sys.platform == "win32" else {}
    with TestClient(main.app, backend_options=options) as client:
        yield client


@pytest.fixture
def synthetic_admission(monkeypatch):
    """Allow stub inference only in tests that explicitly request this fixture."""
    from unittest.mock import Mock
    from services import llm_gateway

    admission = Mock()
    monkeypatch.setattr(llm_gateway, "groq_admission", lambda: admission)
    monkeypatch.setenv("GROQ_COMPLETION_TOKEN_BUDGET", "4096")
    return admission
