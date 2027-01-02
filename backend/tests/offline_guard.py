"""Process-wide safeguards for trusted offline tests."""

from __future__ import annotations

import os
import atexit
from contextlib import contextmanager
from pathlib import Path
import platform
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
from threading import get_ident
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
_records: list[tuple[int, str]] = []
_acknowledged: set[int] = set()
_workspace: tempfile.TemporaryDirectory | None = None
_runtime = Path(sys.prefix).resolve()
_protected = tuple(ROOT / path for path in ("backend/data", "backend/private_data", "backend/feedback", "backend/chroma", "backend/tests/test_logs"))


class OfflineViolation(RuntimeError):
    """A test attempted an operation outside its offline boundary."""


def deny(operation: str) -> None:
    # Arguments can contain credentials, API payloads or private filenames.
    _records.append((get_ident(), operation))
    raise OfflineViolation(f"Offline guard blocked {operation}")


def violations() -> tuple[str, ...]:
    return tuple(operation for index, (_, operation) in enumerate(_records) if index not in _acknowledged)


@contextmanager
def expect_denial(operation: str):
    """Acknowledge exactly one matching denial on the calling thread."""
    start = len(_records)
    yield
    if _records[start:] != [(get_ident(), operation)]:
        raise AssertionError("Guard self-test did not record exactly the expected denial")
    _acknowledged.add(start)


def _normalize(target) -> Path:
    value = os.fsdecode(target)
    if not value or "\0" in value:
        deny("ambiguous filesystem path")
    path = Path(value)
    if sys.platform == "win32" and (
        value.startswith(("\\\\", "//"))
        or (path.drive and not path.drive.endswith(":"))
        or bool(path.drive) != bool(path.root)
        or any(":" in part or part.rstrip(" .") != part for part in path.parts if part not in (path.anchor, ".", ".."))
    ):
        deny("ambiguous filesystem path")
    lexical = Path(os.path.abspath(path))
    if any(lexical.is_relative_to(directory) for directory in _protected):
        deny("repository private data access")
    try:
        return path.resolve()
    except (OSError, ValueError, RuntimeError):
        deny("ambiguous filesystem path")


def _check_file(target, *, writing=False):
    path = _normalize(target)
    if writing and not path.is_relative_to(scratch_root()):
        deny("filesystem mutation outside scratch")
    if any(path.is_relative_to(directory) for directory in _protected):
        deny("repository private data access")
    if not path.is_relative_to(scratch_root()):
        parts = {part.casefold() for part in path.parts}
        name = path.name.casefold()
        if (
            name == ".env" or (name.startswith(".env.") and name != ".env.example")
            or parts & {"wallet", ".aws", ".oci", ".ssh", ".azure"}
            or name in {"application_default_credentials.json", "credentials.json", "tnsnames.ora", "sqlnet.ora"}
            or (name.endswith(".json") and "service-account" in name.replace("_", "-"))
            or "firebase-adminsdk" in name
            or path.suffix.casefold() in {".sso", ".p12", ".jks", ".pem", ".key"}
            or name.endswith((".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm", ".db-journal"))
        ):
            deny("private file access")
        if path.is_relative_to(ROOT) and (
                (path.is_relative_to(ROOT / "backend") and name.endswith(".json") and name.startswith("vidhoor-"))
                or path.suffix.casefold() in {".pdf", ".docx", ".pptx"}
        ):
            deny("repository private data access")
    return path


def _check_hardlink(path: Path) -> None:
    # Conda installs immutable runtime files using hard links. Test inputs and
    # outputs have no such exception, including in the scratch directory.
    if path.is_relative_to(_runtime):
        return
    try:
        info = path.stat()
    except FileNotFoundError:
        return
    if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
        deny("hard-linked file access")


def _sqlite_path(target):
    value = os.fsdecode(target)
    if value == ":memory:":
        return
    if not value or value.casefold().startswith("file:"):
        deny("non-disposable SQLite database")
    path = _normalize(value)
    if not path.is_relative_to(scratch_root()):
        deny("non-disposable SQLite database")
    _check_hardlink(_check_file(path, writing=True))
    for suffix in ("-wal", "-shm", "-journal"):
        _check_hardlink(_check_file(str(path) + suffix, writing=True))


class _OfflineConnection(sqlite3.Connection):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        super().set_authorizer(self._authorize)

    @staticmethod
    def _authorize(action, argument, detail, database, source):
        if action == sqlite3.SQLITE_ATTACH:
            try:
                _sqlite_path(argument or "")
            except OfflineViolation:
                return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK

    def set_authorizer(self, callback):
        deny("replacing SQLite offline authorizer")


def _connect(database, *args, **kwargs):
    if len(args) >= 5 or "factory" in kwargs:
        deny("custom SQLite connection factory")
    return _OfflineConnection(database, *args, **kwargs)


def _audit(event: str, args: tuple) -> None:
    if event in {
        "socket.connect", "socket.bind", "socket.sendto", "socket.sendmsg",
        "socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr",
        "socket.getnameinfo", "subprocess.Popen", "os.system", "os.exec",
        "os.spawn", "os.fork", "os.forkpty", "os.posix_spawn", "os.startfile",
        "os.startfile/2", "_winapi.CreateProcess",
    }:
        deny(event)
    if event == "winreg.ConnectRegistry" and args[0] not in (None, ""):
        deny("remote registry connection")
    if event == "sqlite3.connect":
        _sqlite_path(args[0])
    if event in {"sqlite3.enable_load_extension", "sqlite3.load_extension"}:
        deny("SQLite extension loading")
    if event == "open" and not isinstance(args[0], int):
        # The literal null device discards writes. Some dependencies probe its file type.
        if os.fsdecode(args[0]) == os.devnull:
            return
        write = bool(args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
        _check_hardlink(_check_file(args[0], writing=write))
    if event in {"os.scandir", "os.listdir", "os.chdir"}:
        if isinstance(args[0], int):
            deny("descriptor-based directory listing")
        _check_file(args[0] or ".")
    mutations = {
        "os.remove": (1, 1), "os.rmdir": (1, 1), "os.mkdir": (1, 2),
        "os.rename": (2, 2), "os.link": (2, 2), "os.symlink": (2, 3),
        "os.truncate": (1, None), "os.chmod": (1, 2), "os.chown": (1, 3),
        "os.utime": (1, 3), "os.setxattr": (1, None), "os.removexattr": (1, None),
        "os.chflags": (1, None), "os.mkfifo": (1, 2), "os.mknod": (1, 3),
        "shutil.chown": (1, None),
    }
    if event in mutations:
        count, fd_start = mutations[event]
        if (fd_start is not None and any(fd not in (-1, None) for fd in args[fd_start:])) or any(isinstance(target, int) for target in args[:count]):
            deny("descriptor-based filesystem mutation")
        if event == "os.symlink":
            destination = _check_file(args[1], writing=True)
            source = Path(os.fsdecode(args[0]))
            _check_file(destination.parent / source, writing=True)
            return
        for target in args[:count]:
            path = _check_file(target, writing=True)
            if event not in {"os.remove", "os.rename"}:
                _check_hardlink(path)


def _finalize() -> None:
    if violations():
        try:
            print("Offline guard blocked: " + ", ".join(violations()), file=sys.stderr, flush=True)
        finally:
            os._exit(1)


def scratch_root() -> Path:
    if _workspace is None:
        raise RuntimeError("Offline guard must be installed first")
    return Path(_workspace.name)


def install() -> None:
    global _workspace
    if _workspace is not None:
        return
    atexit.register(_finalize)
    _workspace = tempfile.TemporaryDirectory(prefix="vidhoor-offline-")
    root = scratch_root()
    keep = {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "SYSTEMDRIVE", "NUMBER_OF_PROCESSORS", "COMSPEC"}
    for key in list(os.environ):
        if key.upper() not in keep:
            del os.environ[key]
    os.environ.update({key: str(root) for key in (
        "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR", "HF_HOME",
    )})
    os.environ.update(
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_DATASETS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1", PYTHON_DOTENV_DISABLED="1",
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", OTEL_SDK_DISABLED="true",
        RUN_GROQ_INTEGRATION="0", RUN_QDRANT_INTEGRATION="0",
    )
    tempfile.tempdir = str(root)
    sys.dont_write_bytecode = True
    sys.addaudithook(_audit)
    sqlite3.connect = sqlite3.dbapi2.connect = _connect
    sqlite3.Connection = sqlite3.dbapi2.Connection = _OfflineConnection
    # Avoid an import-time IPv6 bind in urllib3 and Windows version shell probe.
    socket.has_ipv6 = False
    if sys.platform == "win32":
        platform._syscmd_ver = lambda system="", release="", version="", **_: (system, release, version)


def block_native_clients() -> None:
    """Close known native transport entry points before collecting tests."""
    import grpc
    import huggingface_hub
    from huggingface_hub import file_download
    import oracledb
    import grpc_stubs  # noqa: F401

    # Keep the guarded driver after the application's Windows compatibility shim.
    sys.modules["oracledb"] = oracledb

    grpc.insecure_channel = grpc.secure_channel = lambda *a, **k: deny("gRPC channel")
    grpc.aio.insecure_channel = grpc.aio.secure_channel = lambda *a, **k: deny("async gRPC channel")
    oracledb.connect = oracledb.connect_async = lambda *a, **k: deny("Oracle connection")
    oracledb.create_pool = oracledb.create_pool_async = lambda *a, **k: deny("Oracle connection pool")
    oracledb.init_oracle_client = lambda *a, **k: deny("Oracle native client initialization")
    huggingface_hub.hf_hub_download = file_download.hf_hub_download = lambda *a, **k: deny("model download")
    huggingface_hub.snapshot_download = lambda *a, **k: deny("model snapshot download")

    def numpy_probe(command, *args, **kwargs):
        if command != "lscpu":
            deny("unexpected subprocess during NumPy initialization")
        raise FileNotFoundError("CPU discovery executable disabled in offline tests")

    # NumPy's test helpers probe for optional ARM SVE support on import.
    with patch.object(subprocess, "run", numpy_probe):
        import numpy.testing  # noqa: F401
