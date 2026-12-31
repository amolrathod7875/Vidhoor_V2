import os
import socket
import sqlite3
import subprocess
import sys

import pytest

from backend.tests import offline_guard as guard


@pytest.mark.parametrize(("operation", "event"), [
    (lambda: socket.getaddrinfo("offline-probe.invalid", 443), "socket.getaddrinfo"),
    (lambda: subprocess.run(["offline-probe-never-execute"], check=True), "subprocess.Popen"),
    (lambda: sqlite3.connect(guard.ROOT / "synthetic-outside-scratch.sqlite3"), "non-disposable SQLite database"),
    (lambda: (guard.ROOT / "test-guard-fixture" / ".env").open(), "private file access"),
    (lambda: os.listdir(guard.ROOT / "backend/data"), "repository private data access"),
])
def test_guard_blocks_and_records_operation(operation, event):
    with guard.expect_denial(event), pytest.raises(guard.OfflineViolation):
        operation()


def test_guard_blocks_socket_connection():
    with socket.socket() as client, guard.expect_denial("socket.connect"), pytest.raises(guard.OfflineViolation):
        client.connect(("127.0.0.1", 9))


def test_database_source_remains_readable():
    assert "OracleChatHistoryRepository" in (guard.ROOT / "backend/database.py").read_text(encoding="utf-8")


@pytest.fixture
def protected_file(tmp_path, monkeypatch):
    directory = tmp_path / "synthetic-protected"
    directory.mkdir()
    path = directory / "example.db"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE synthetic(value)")
    connection.close()
    monkeypatch.setattr(guard, "_protected", (*guard._protected, directory))
    return path


@pytest.mark.parametrize("action", [
    lambda path, destination: path.read_bytes(),
    lambda path, destination: os.listdir(path.parent),
    lambda path, destination: path.unlink(),
    lambda path, destination: path.rename(destination),
    lambda path, destination: destination.replace(path),
    lambda path, destination: os.link(path, path.parent.parent / "alias.db"),
    lambda path, destination: os.truncate(path, 0),
    lambda path, destination: os.chmod(path, 0o600),
    lambda path, destination: path.open("wb"),
])
def test_synthetic_protected_paths_deny_access_and_mutation(protected_file, action):
    destination = protected_file.parent.parent / "synthetic-rename-source.txt"
    destination.write_text("synthetic", encoding="utf-8")
    with guard.expect_denial("repository private data access"), pytest.raises(guard.OfflineViolation):
        action(protected_file, destination)
    assert protected_file.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows path aliases")
@pytest.mark.parametrize("alias", [
    lambda path: "\\\\?\\" + str(path),
    lambda path: "\\\\.\\" + str(path),
    lambda path: str(path) + "::$DATA",
    lambda path: str(path) + ".",
    lambda path: str(path) + " ",
    lambda path: path.drive + "relative.db",
])
def test_windows_ambiguous_paths_are_rejected(protected_file, alias):
    with guard.expect_denial("ambiguous filesystem path"), pytest.raises(guard.OfflineViolation):
        open(alias(protected_file), "rb")


def test_existing_hardlink_cannot_read_synthetic_protected_file(tmp_path, monkeypatch):
    directory = tmp_path / "synthetic-protected"
    directory.mkdir()
    original = directory / "source.txt"
    original.write_text("synthetic", encoding="utf-8")
    alias = tmp_path / "alias.txt"
    os.link(original, alias)
    with monkeypatch.context() as scoped:
        scoped.setattr(guard, "_protected", (*guard._protected, directory))
        with guard.expect_denial("hard-linked file access"), pytest.raises(guard.OfflineViolation):
            alias.read_bytes()
    alias.unlink()
    assert original.read_text(encoding="utf-8") == "synthetic"


def test_disposable_files_and_sqlite_attachment_work(tmp_path):
    path = tmp_path / "scratch.txt"
    path.write_text("synthetic", encoding="utf-8")
    os.truncate(path, 0)
    path.rename(tmp_path / "renamed.txt").unlink()
    connection = sqlite3.connect(":memory:")
    target = (tmp_path / "attached.db").as_posix().replace("'", "''")
    try:
        connection.execute(f"ATTACH DATABASE '{target}' AS synthetic")
        connection.execute("CREATE TABLE synthetic.evidence (value TEXT)")
        assert connection.execute("SELECT count(*) FROM synthetic.evidence").fetchone() == (0,)
    finally:
        connection.close()


def test_sqlite_denies_protected_attachment(protected_file):
    connection = sqlite3.connect(":memory:")
    try:
        target = protected_file.as_posix().replace("'", "''")
        with guard.expect_denial("repository private data access"), pytest.raises(sqlite3.DatabaseError, match="not authorized"):
            connection.execute(f"ATTACH DATABASE '{target}' AS synthetic")
        assert [record[1] for record in connection.execute("PRAGMA database_list")] == ["main"]
    finally:
        connection.close()


@pytest.mark.parametrize("statement", ["ATTACH DATABASE '{}' AS synthetic", "VACUUM INTO '{}'"])
def test_sqlite_denies_non_disposable_targets(statement):
    connection = sqlite3.connect(":memory:")
    try:
        target = (guard.ROOT / "synthetic-outside-scratch.db").as_posix().replace("'", "''")
        with guard.expect_denial("non-disposable SQLite database"), pytest.raises(sqlite3.DatabaseError, match="not authorized|authorization denied"):
            connection.execute(statement.format(target))
    finally:
        connection.close()


def test_native_provider_and_model_entry_points_are_blocked():
    import grpc
    import huggingface_hub
    import oracledb

    for attempt, event in ((grpc.secure_channel, "gRPC channel"), (oracledb.connect, "Oracle connection"), (huggingface_hub.hf_hub_download, "model download")):
        with guard.expect_denial(event), pytest.raises(guard.OfflineViolation):
            attempt("offline-probe.invalid")
