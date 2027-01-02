from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from legal_status import RetrievalUnavailable
from services.oracle_migrations import SchemaNotReady, apply_migrations, load_migrations, verify_schema


class OracleError(Exception):
    pass


def test_oracle_runtime_checks_versions_without_ddl(monkeypatch):
    import database

    versions = load_migrations()
    connection = MagicMock()
    cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    repo = object.__new__(database.OracleChatHistoryRepository)
    monkeypatch.setattr(repo, "_connect", lambda: connection)

    cursor.fetchall.return_value = [(item.version, item.checksum) for item in versions]
    repo.initialize_schema()
    cursor.execute.assert_called_once_with("SELECT version, checksum FROM vidhoor_schema_migrations ORDER BY version")

    cursor.fetchall.return_value = [(versions[0].version, "different-checksum")]
    with pytest.raises(SchemaNotReady, match="history"):
        repo.initialize_schema()
    cursor.fetchall.return_value = []
    with pytest.raises(SchemaNotReady, match="pending"):
        repo.initialize_schema()


def test_oracle_migration_adopts_existing_tables_and_records_checksums_once():
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    rows = []

    def execute(statement, params=None):
        if statement.startswith(("CREATE TABLE", "CREATE INDEX")):
            raise OracleError(SimpleNamespace(code=955))
        if statement.startswith("ALTER TABLE"):
            raise OracleError(SimpleNamespace(code=1430))
        if statement.startswith("INSERT INTO"):
            rows.append((params["version"], params["checksum"]))

    cursor.execute.side_effect = execute
    cursor.fetchall.side_effect = lambda: list(rows)
    versions = load_migrations()
    assert apply_migrations(connection) == tuple(migration.version for migration in versions)
    assert rows == [(item.version, item.checksum) for item in versions]
    assert apply_migrations(connection) == ()
    verify_schema(cursor)
    assert any("WHERE 1 = 0" in call.args[0] for call in cursor.execute.call_args_list)


def test_oracle_migration_never_records_drifted_legacy_schema():
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = []

    def execute(statement, params=None):
        if "WHERE 1 = 0" in statement:
            raise OracleError(SimpleNamespace(code=904))

    cursor.execute.side_effect = execute
    with pytest.raises(OracleError):
        apply_migrations(connection)
    assert not any("INSERT INTO" in call.args[0] for call in cursor.execute.call_args_list)
    connection.commit.assert_not_called()


@pytest.mark.parametrize("drift", [None, "dimension", "distance", "dtype", "sparse", "empty"])
def test_qdrant_cloud_read_only_contract(monkeypatch, drift):
    import qdrant_manager

    dense = SimpleNamespace(
        size=768 if drift == "dimension" else 1024,
        distance="Dot" if drift == "distance" else "Cosine",
        datatype="uint8" if drift == "dtype" else None,
    )
    params = SimpleNamespace(
        vectors={"dense": dense}, sparse_vectors={} if drift == "sparse" else {"sparse": object()},
    )
    client = Mock()
    client.get_collection.return_value = SimpleNamespace(
        config=SimpleNamespace(params=params), points_count=0 if drift == "empty" else 12,
    )
    monkeypatch.setattr(
        qdrant_manager, "_lazy_import_qdrant_client", lambda: SimpleNamespace(QdrantClient=Mock(return_value=client)),
    )
    manager = qdrant_manager.QdrantManager(cloud_url="https://vectors.example.invalid", api_key="synthetic")
    if drift:
        with pytest.raises(RetrievalUnavailable):
            manager.verify_cloud_collection()
    else:
        manager.verify_cloud_collection()
    client.get_collection.assert_called_once_with(manager.collection_name)
    assert len(client.mock_calls) == 1


def test_oracle_runtime_schema_is_reset_on_checkout(monkeypatch):
    import database

    for name, value in {
        "ORACLE_USER": "synthetic_runtime",
        "ORACLE_PASSWORD": "synthetic",
        "ORACLE_DSN": "synthetic",
        "ORACLE_SCHEMA": "synthetic_owner",
    }.items():
        monkeypatch.setenv(name, value)
    repo = database.OracleChatHistoryRepository()
    connection = MagicMock()
    monkeypatch.setattr(repo, "_acquire", lambda: connection)
    assert repo._connect() is connection
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.execute.assert_called_once_with("ALTER SESSION SET CURRENT_SCHEMA = SYNTHETIC_OWNER")
    with pytest.raises(PermissionError):
        repo.migrate_schema()

    cursor.execute.side_effect = RuntimeError("synthetic checkout failure")
    with pytest.raises(RuntimeError):
        repo._connect()
    connection.close.assert_called_once()
