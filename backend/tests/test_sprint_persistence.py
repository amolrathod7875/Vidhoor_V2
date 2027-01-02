from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from chat_persistence import SessionOwnershipError


ALICE = "synthetic-alice"
BOB = "synthetic-bob"
TURN = {"user_message": "Synthetic question", "assistant_message": "Synthetic answer", "masked_entities": {}}


def test_cross_owner_writes_and_links_do_not_modify_session(sqlite_repo):
    sqlite_repo.save_chat_turn(ALICE, "session", **TURN, session_title="First title")
    assert sqlite_repo.update_session(ALICE, "session", title="Owner's title")
    before = sqlite_repo.list_sessions(ALICE)
    with pytest.raises(SessionOwnershipError):
        sqlite_repo.save_chat_turn(BOB, "session", **TURN)
    with pytest.raises(SessionOwnershipError):
        sqlite_repo.save_user_draft(BOB, "draft", None, "custom", "Draft", "Text", session_id="session")
    with pytest.raises(SessionOwnershipError):
        sqlite_repo.save_encrypted_evidence(
            BOB, "evidence", "fake.pdf", ".pdf", "abc", "def", "synthetic", None,
            "Summary", "Analysis", session_id="session",
        )
    assert not sqlite_repo.delete_session(BOB, "session")
    assert sqlite_repo.list_sessions(ALICE) == before
    assert len(sqlite_repo.get_session_messages(ALICE, "session")) == 2
    assert sqlite_repo.get_session_messages(BOB, "session") == []
    assert sqlite_repo.list_user_drafts(BOB) == []
    assert sqlite_repo.list_user_evidence(BOB) == []

    sqlite_repo.save_chat_turn(ALICE, "session", **TURN, session_title="Replacement")
    assert sqlite_repo.list_sessions(ALICE)[0]["title"] == "Owner's title"
    assert len(sqlite_repo.get_session_messages(ALICE, "session")) == 4


def test_sqlite_rollback_covers_messages_and_associated_resources(sqlite_repo):
    import sqlite3

    sqlite_repo._conn.execute("""
        CREATE TRIGGER fail_assistant BEFORE INSERT ON vidhoor_chat_messages
        WHEN NEW.role = 'assistant' BEGIN SELECT RAISE(ABORT, 'synthetic'); END
    """)
    with pytest.raises(sqlite3.IntegrityError):
        sqlite_repo.save_chat_turn(ALICE, "failed-session", **TURN)
    assert sqlite_repo.list_sessions(ALICE) == []
    assert sqlite_repo._conn.execute("SELECT COUNT(*) FROM vidhoor_chat_messages").fetchone()[0] == 0

    sqlite_repo._conn.execute("DROP TRIGGER fail_assistant")
    sqlite_repo.save_user_draft(ALICE, "duplicate", None, "custom", "Draft", "Text")
    with pytest.raises(sqlite3.IntegrityError):
        sqlite_repo.save_user_draft(
            ALICE, "duplicate", None, "custom", "Draft", "Text", session_id="draft-session", chat_turn=TURN,
        )
    assert sqlite_repo.list_sessions(ALICE) == []
    assert len(sqlite_repo.list_user_drafts(ALICE)) == 1

    sqlite_repo.save_encrypted_evidence(ALICE, "duplicate", "fake.pdf", ".pdf", "abc", "def", "test", None, "", "")
    with pytest.raises(sqlite3.IntegrityError):
        sqlite_repo.save_encrypted_evidence(
            ALICE, "duplicate", "fake.pdf", ".pdf", "abc", "def", "test", None, "", "",
            session_id="evidence-session", chat_turn=TURN,
        )
    assert sqlite_repo.list_sessions(ALICE) == []
    assert sqlite_repo._conn.execute("SELECT COUNT(*) FROM vidhoor_chat_messages").fetchone()[0] == 0
    sqlite_repo.save_chat_turn(ALICE, "retry", **TURN)
    assert len(sqlite_repo.get_session_messages(ALICE, "retry")) == 2


def test_sqlite_two_connections_compete_for_new_session(sqlite_repo):
    from sqlite_chat_repo import SQLiteChatHistoryRepository

    other = SQLiteChatHistoryRepository(sqlite_repo._db_path)
    barrier = Barrier(2)

    def claim(repo, principal):
        barrier.wait(timeout=5)
        try:
            repo.save_chat_turn(principal, "contended", **TURN)
        except SessionOwnershipError:
            return False
        return True

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            alice = pool.submit(claim, sqlite_repo, ALICE)
            bob = pool.submit(claim, other, BOB)
            assert alice.result(timeout=10) != bob.result(timeout=10)
        winner, loser = (ALICE, BOB) if alice.result() else (BOB, ALICE)
        assert len(sqlite_repo.get_session_messages(winner, "contended")) == 2
        assert sqlite_repo.get_session_messages(loser, "contended") == []
    finally:
        other._conn.close()


def test_oracle_ownership_and_rollback_use_same_cursor(monkeypatch):
    import database

    repo = object.__new__(database.OracleChatHistoryRepository)
    connection = MagicMock()
    connection.__enter__.return_value = connection
    cursor = connection.cursor.return_value.__enter__.return_value
    monkeypatch.setattr(repo, "_connect", lambda: connection)

    class SyntheticIntegrityError(Exception):
        pass

    monkeypatch.setattr(database.oracledb, "IntegrityError", SyntheticIntegrityError, raising=False)

    def reject_foreign_session(sql, params):
        cursor.rowcount = 0
        if "INSERT INTO vidhoor_chat_sessions" in sql:
            raise SyntheticIntegrityError(SimpleNamespace(code=1))
        assert "WHERE session_id = :session_id AND user_id = :user_id" in sql
        assert params == {"session_id": "session", "user_id": BOB}

    cursor.execute.side_effect = reject_foreign_session
    with pytest.raises(SessionOwnershipError):
        repo.save_chat_turn(BOB, "session", **TURN)
    assert cursor.execute.call_count == 3
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()

    cursor.reset_mock()
    connection.rollback.reset_mock()

    def fail_assistant(sql, params):
        cursor.rowcount = 1
        if "'assistant'" in sql:
            raise RuntimeError("synthetic statement failure")

    cursor.execute.side_effect = fail_assistant
    with pytest.raises(RuntimeError, match="synthetic statement failure"):
        repo.save_chat_turn(ALICE, "session", **TURN)
    assert cursor.execute.call_count == 3
    connection.rollback.assert_called_once()
    connection.commit.assert_not_called()


def test_routes_reject_cross_user_associations_before_provider_calls(app_client, sqlite_repo, provider_stubs):
    sqlite_repo.save_chat_turn(ALICE, "alice-session", **TURN)
    headers = {"Authorization": "Bearer bob-token"}
    assert app_client.post("/api/chat", headers=headers, json={"message": "Hello", "session_id": "alice-session"}).status_code == 404
    assert app_client.post(
        "/api/drafts/generate", headers=headers, json={"case_facts": "Synthetic", "session_id": "alice-session"},
    ).status_code == 404
    assert app_client.post(
        "/api/fir/analyze", headers=headers, files={"file": ("fake.pdf", b"synthetic", "application/pdf")},
        data={"session_id": "alice-session"},
    ).status_code == 404
    provider_stubs.groq.generate_general_response.assert_not_called()
    provider_stubs.ocr.extract_pages_from_bytes.assert_not_called()


def test_chat_reports_save_failure_without_leaking_details(app_client, sqlite_repo, monkeypatch):
    def fail_save(**kwargs):
        raise RuntimeError("synthetic internal database diagnostic")

    monkeypatch.setattr(sqlite_repo, "save_chat_turn", fail_save)
    result = app_client.post(
        "/api/chat", headers={"Authorization": "Bearer alice-token"}, json={"message": "Hello"},
    )
    assert result.status_code == 503
    assert result.json() == {"detail": "Chat turn could not be saved"}
    assert sqlite_repo.list_sessions(ALICE) == []


def test_draft_first_turn_commits_with_its_session(app_client, sqlite_repo):
    result = app_client.post(
        "/api/drafts/generate", headers={"Authorization": "Bearer alice-token"},
        json={"case_facts": "Synthetic facts", "session_id": "new-draft-session"},
    )
    assert result.status_code == 200
    assert len(sqlite_repo.get_session_messages(ALICE, "new-draft-session")) == 2
    draft = sqlite_repo.get_user_draft(ALICE, result.json()["draft_id"])
    assert draft["session_id"] == "new-draft-session"
    assert sqlite_repo.delete_session(ALICE, "new-draft-session")
    assert sqlite_repo.get_user_draft(ALICE, result.json()["draft_id"])["session_id"] == ""


def test_temporary_fir_writes_neither_history_nor_evidence(app_client, sqlite_repo, synthetic_fir_document):
    result = app_client.post(
        "/api/fir/analyze", headers={"Authorization": "Bearer alice-token"},
        files={"file": ("synthetic.pdf", synthetic_fir_document.read_bytes(), "application/pdf")},
        data={
            "session_id": "temporary-fir", "is_temporary_chat": "true",
            "encrypted_payload_b64": "abc", "iv_b64": "def", "encryption_alg": "test",
        },
    )
    assert result.status_code == 200
    assert result.json()["evidence_id"] is None
    assert result.json()["encrypted_stored"] is False
    assert sqlite_repo.list_sessions(ALICE) == []
    assert sqlite_repo.list_user_evidence(ALICE) == []
