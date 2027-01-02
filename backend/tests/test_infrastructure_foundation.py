from contextlib import closing
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from services.share_snapshots import ShareService


def test_vector_cloud_configuration_requires_tls_and_key(monkeypatch):
    import qdrant_manager

    client = Mock()
    monkeypatch.setattr(qdrant_manager, "_lazy_import_qdrant_client", lambda: SimpleNamespace(QdrantClient=client))
    for url, key in (
        ("http://vector.example.invalid", "synthetic"),
        ("https://user@vector.example.invalid", "synthetic"),
        ("https://vector.example.invalid?token=synthetic", "synthetic"),
        ("https://vector.example.invalid", None),
        (None, "synthetic"),
    ):
        with pytest.raises(ValueError):
            qdrant_manager.QdrantManager(cloud_url=url, api_key=key)
    client.assert_not_called()

    qdrant_manager.QdrantManager(cloud_url="https://vector.example.invalid", api_key="synthetic")
    client.assert_called_once_with(
        url="https://vector.example.invalid", api_key="synthetic", prefer_grpc=False, timeout=10,
    )


def test_partial_oracle_configuration_never_becomes_local_storage(monkeypatch):
    import database

    monkeypatch.setattr(database, "_chat_repo", None)
    monkeypatch.setenv("VIDHOOR_STORAGE_BACKEND", "oracle")
    with pytest.raises(EnvironmentError, match="incomplete"):
        database.get_chat_repo()
    monkeypatch.setenv("VIDHOOR_STORAGE_BACKEND", "auto")
    monkeypatch.setenv("ORACLE_USER", "synthetic")
    with pytest.raises(EnvironmentError, match="incomplete"):
        database.get_chat_repo()
    assert database._chat_repo is None


def test_oracle_reuses_a_bounded_thin_pool(monkeypatch):
    import database

    for variable, value in {
        "ORACLE_USER": "synthetic",
        "ORACLE_PASSWORD": "synthetic",
        "ORACLE_DSN": "synthetic",
        "ORACLE_POOL_MAX": "2",
    }.items():
        monkeypatch.setenv(variable, value)

    pool = Mock()
    driver = SimpleNamespace(
        is_thin_mode=lambda: True,
        POOL_GETMODE_TIMEDWAIT="timed",
        create_pool=Mock(return_value=pool),
        connect=Mock(),
    )
    monkeypatch.setattr(database, "oracledb", driver)
    repo = database.OracleChatHistoryRepository()
    assert repo._connect() is pool.acquire.return_value
    assert repo._connect() is pool.acquire.return_value
    driver.create_pool.assert_called_once()
    driver.connect.assert_not_called()
    limits = driver.create_pool.call_args.kwargs
    assert limits["min"] == 0
    assert limits["max"] == 2
    assert limits["wait_timeout"] == 3000
    assert limits["ssl_server_dn_match"]
    assert pool.acquire.call_count == 2


def test_disposable_sqlite_backup_restores_owned_history_and_snapshot(sqlite_repo, tmp_path):
    from sqlite_chat_repo import SQLiteChatHistoryRepository

    owner = "synthetic-alice"
    session = "synthetic-restore"
    sqlite_repo.save_chat_turn(owner, session, "Synthetic question", "Synthetic answer", {})
    messages = ({"role": "assistant", "content": "Synthetic snapshot", "created_at": ""},)
    share = ShareService(sqlite_repo).publish(owner, "Synthetic title", messages, session_id=session)
    destination = tmp_path / "synthetic-backup.sqlite3"
    with closing(sqlite3.connect(destination)) as backup:
        sqlite_repo._conn.backup(backup)
    restored = SQLiteChatHistoryRepository(destination)
    try:
        assert restored.get_session_messages(owner, session) == sqlite_repo.get_session_messages(owner, session)
        assert restored.get_session_messages("synthetic-bob", session) == []
        assert ShareService(restored).open(share)["messages"] == list(messages)
        assert restored.delete_session(owner, session)
        assert ShareService(restored).open(share) is None
    finally:
        restored._conn.close()


def test_public_health_exposes_only_liveness_and_uses_no_provider(app_client, qdrant_stub):
    result = app_client.get("/")
    assert result.status_code == 200
    assert result.json() == {"status": "ok"}
    qdrant_stub.get_status.assert_not_called()
    assert app_client.get("/openapi.json").status_code == 404
