"""Serve only reviewed legal sources from a directory that holds nothing private.

A file is public when it is in backend/public_legal and its exact relative path is listed
in backend/public_corpus_manifest.txt. Both the listing and the file route use this check.
"""

from __future__ import annotations

import os
from pathlib import Path, PurePosixPath

from starlette.staticfiles import StaticFiles


PUBLIC_CORPUS = Path(__file__).resolve().parents[1] / "public_legal"
MANIFEST = Path(__file__).resolve().parents[1] / "public_corpus_manifest.txt"
PUBLIC_SUFFIXES = {".pdf", ".txt", ".md"}


def approved_files(manifest: Path | None = None) -> set[str]:
    try:
        lines = (manifest or MANIFEST).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return set()
    return {line.strip() for line in lines if line.strip() and not line.lstrip().startswith("#")}


def public_file(root: Path, name: str, manifest: Path | None = None) -> Path | None:
    if name not in approved_files(manifest):
        return None
    return _resolve_public_file(root, name)


def _resolve_public_file(root: Path, name: str) -> Path | None:
    if "\\" in name or ":" in name:
        return None
    relative = PurePosixPath(name)
    if relative.is_absolute() or relative.as_posix() != name or any(part.startswith(".") for part in relative.parts):
        return None
    if relative.suffix.casefold() not in PUBLIC_SUFFIXES:
        return None
    candidate = root.joinpath(*relative.parts)
    try:
        # Links could point an approved name at private storage.
        if candidate.resolve() != root.resolve().joinpath(*relative.parts):
            return None
        if not candidate.is_file() or candidate.stat().st_nlink != 1:
            return None
    except (OSError, RuntimeError):
        return None
    return candidate


def list_public_files(root: Path, manifest: Path | None = None) -> list[tuple[str, Path]]:
    found = ((name, _resolve_public_file(root, name)) for name in sorted(approved_files(manifest), key=str.lower))
    return [(name, path) for name, path in found if path is not None]


class PublicCorpusFiles(StaticFiles):
    """StaticFiles restricted to the manifest. The directory may be created later."""

    def __init__(self, directory: Path, manifest: Path | None = None) -> None:
        super().__init__(directory=directory, check_dir=False)
        self._root = Path(directory)
        self._manifest = manifest

    def lookup_path(self, path: str) -> tuple[str, os.stat_result | None]:
        file = public_file(self._root, path.replace(os.sep, "/"), self._manifest)
        return (str(file), file.stat()) if file else ("", None)
