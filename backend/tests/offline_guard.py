"""Process-wide safeguards for trusted offline tests."""

from __future__ import annotations

import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
import tempfile
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
VIOLATIONS: list[str] = []
_workspace: tempfile.TemporaryDirectory | None = None


class OfflineViolation(RuntimeError):
    """A test attempted an operation outside its offline boundary."""


def deny(operation: str) -> None:
    # Arguments can contain credentials, API payloads or private filenames.
    VIOLATIONS.append(operation)
    raise OfflineViolation(f"Offline guard blocked {operation}")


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

    if event not in {"open", "os.scandir", "os.listdir", "sqlite3.connect"}:
        return
    target = args[0]
    if event == "sqlite3.connect":
        value = os.fsdecode(target)
        if value == ":memory:":
            return
        if value.startswith("file:") or not value:
            deny("non-disposable SQLite connection")
        if not Path(value).resolve().is_relative_to(scratch_root()):
            deny("non-disposable SQLite connection")
        return
    if not isinstance(target, (str, bytes, os.PathLike)):
        return
    path = Path(os.fsdecode(target)).resolve()
    if path.is_relative_to(scratch_root()):
        return
    parts = {part.casefold() for part in path.parts}
    name = path.name.casefold()
    if (
        name == ".env" or (name.startswith(".env.") and name != ".env.example")
        or parts & {"wallet", ".aws", ".oci", ".ssh", ".azure"}
        or name in {"application_default_credentials.json", "credentials.json"}
        or "firebase-adminsdk" in name
        or path.suffix.casefold() in {".sso", ".p12", ".jks", ".pem", ".key"}
        or name.endswith((".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm", ".db-journal"))
    ):
        deny("private file access")
    if path.is_relative_to(ROOT):
        relative = path.relative_to(ROOT).as_posix().casefold()
        if (
            relative.startswith(("backend/data", "backend/feedback", "backend/chroma", "backend/tests/test_logs"))
            or relative.startswith("backend/") and name.endswith(".json") and name.startswith("vidhoor-")
            or path.suffix.casefold() in {".pdf", ".docx", ".pptx"}
        ):
            deny("repository private data access")


def scratch_root() -> Path:
    if _workspace is None:
        raise RuntimeError("Offline guard must be installed first")
    return Path(_workspace.name)


def install() -> None:
    global _workspace
    if _workspace is not None:
        return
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
