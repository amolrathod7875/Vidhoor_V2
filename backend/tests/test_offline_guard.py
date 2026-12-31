import socket
import sqlite3
import subprocess

import pytest

from backend.tests import offline_guard


@pytest.mark.parametrize(
    ("operation", "event"),
    [
        (lambda: socket.getaddrinfo("offline-probe.invalid", 443), "socket.getaddrinfo"),
        (lambda: subprocess.run(["offline-probe-never-execute"], check=True), "subprocess.Popen"),
        (lambda: sqlite3.connect(offline_guard.ROOT / "synthetic-outside-scratch.sqlite3"), "non-disposable SQLite connection"),
        (lambda: (offline_guard.ROOT / "test-guard-fixture" / ".env").open(), "private file access"),
    ],
)
def test_guard_blocks_and_records_operation(monkeypatch, operation, event):
    recorded = []
    monkeypatch.setattr(offline_guard, "VIOLATIONS", recorded)
    with pytest.raises(offline_guard.OfflineViolation):
        operation()
    assert recorded == [event]


def test_guard_blocks_socket_connection(monkeypatch):
    recorded = []
    monkeypatch.setattr(offline_guard, "VIOLATIONS", recorded)
    with socket.socket() as client, pytest.raises(offline_guard.OfflineViolation):
        client.connect(("127.0.0.1", 9))
    assert recorded == ["socket.connect"]


def test_guard_accepts_disposable_sqlite(tmp_path):
    assert tmp_path.resolve().is_relative_to(offline_guard.scratch_root())
    with sqlite3.connect(tmp_path / "example.db") as connection:
        assert connection.execute("SELECT 1").fetchone() == (1,)
    connection.close()


def test_native_provider_and_model_entry_points_are_blocked(monkeypatch):
    import grpc
    import huggingface_hub
    import oracledb

    recorded = []
    monkeypatch.setattr(offline_guard, "VIOLATIONS", recorded)
    for attempt in (grpc.secure_channel, oracledb.connect, huggingface_hub.hf_hub_download):
        with pytest.raises(offline_guard.OfflineViolation):
            attempt("offline-probe.invalid")
    assert recorded == ["gRPC channel", "Oracle connection", "model download"]


def test_caught_violation_fails_session(monkeypatch, pytestconfig):
    from types import SimpleNamespace

    session = SimpleNamespace(exitstatus=pytest.ExitCode.OK)
    monkeypatch.setattr(offline_guard, "VIOLATIONS", ["synthetic denial"])
    plugin = pytestconfig.pluginmanager.get_plugin(str(offline_guard.ROOT / "conftest.py"))
    plugin.pytest_sessionfinish(session, session.exitstatus)
    assert session.exitstatus == pytest.ExitCode.TESTS_FAILED
