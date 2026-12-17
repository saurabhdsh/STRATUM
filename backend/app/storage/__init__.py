"""Object storage abstraction. Default: local filesystem (content-addressed). S3/Azure adapters implement the same API."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings


class ObjectStore(Protocol):
    def put(self, data: bytes, suffix: str = "") -> tuple[str, str]: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalObjectStore:
    def __init__(self, root: str | None = None):
        self.root = Path(root or get_settings().storage_dir)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not str(p).startswith(str(self.root.resolve())):
            raise ValueError("invalid storage key")
        return p

    def put(self, data: bytes, suffix: str = "") -> tuple[str, str]:
        sha = hashlib.sha256(data).hexdigest()
        safe_suffix = "".join(ch for ch in suffix.lower() if ch.isalnum() or ch == ".")[:10]
        key = f"{sha[:2]}/{sha}{safe_suffix}"
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            tmp = p.with_suffix(p.suffix + ".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, p)
        return key, sha

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def delete(self, key: str) -> None:
        p = self._path(key)
        if p.exists():
            p.unlink()


def get_store() -> ObjectStore:
    return LocalObjectStore()
