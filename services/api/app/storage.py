"""Storage adapter: put_file / get_url / local_path. Backends: local filesystem and MinIO (S3)."""
from __future__ import annotations

import shutil
from abc import ABC, abstractmethod
from pathlib import Path

from .config import settings


class Storage(ABC):
    name = "abstract"

    @abstractmethod
    def put_file(self, local_path: str | Path, key: str) -> str:
        """Store file under key (idempotent). Returns the key."""

    @abstractmethod
    def get_url(self, key: str, expires: int = 3600, download_name: str | None = None) -> str:
        """URL the browser can fetch (presigned for MinIO, API file route for local)."""

    @abstractmethod
    def exists(self, key: str) -> bool: ...

    def local_path(self, key: str) -> Path | None:
        return None


class LocalStorage(Storage):
    name = "local"

    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or settings.storage_root / "published").resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root != p and self.root not in p.parents:
            raise ValueError("invalid storage key")
        return p

    def put_file(self, local_path, key):
        dst = self._safe(key)
        src = Path(local_path).resolve()
        if src != dst:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        return key

    def get_url(self, key, expires=3600, download_name=None):
        return f"{settings.api_public_url}/api/v1/files/{key}"

    def exists(self, key):
        try:
            return self._safe(key).is_file()
        except ValueError:
            return False

    def local_path(self, key):
        try:
            p = self._safe(key)
        except ValueError:
            return None
        return p if p.is_file() else None


class MinioStorage(Storage):
    name = "minio"

    def __init__(self) -> None:
        from minio import Minio  # lazy import

        self.bucket = settings.minio_bucket
        self.client = Minio(settings.minio_endpoint, access_key=settings.minio_access_key,
                            secret_key=settings.minio_secret_key, secure=settings.minio_secure)
        # separate client for presigning with the browser-reachable host
        self.public = Minio(settings.minio_public_endpoint, access_key=settings.minio_access_key,
                            secret_key=settings.minio_secret_key, secure=settings.minio_secure, region="us-east-1")
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)

    def put_file(self, local_path, key):
        ctype = "video/mp4" if str(key).endswith(".mp4") else None
        self.client.fput_object(self.bucket, key, str(local_path), content_type=ctype)
        return key

    def get_url(self, key, expires=3600, download_name=None):
        from datetime import timedelta

        headers = {"response-content-disposition": f'attachment; filename="{download_name}"'} if download_name else None
        return self.public.presigned_get_object(self.bucket, key, expires=timedelta(seconds=expires),
                                                response_headers=headers)

    def exists(self, key):
        try:
            self.client.stat_object(self.bucket, key)
            return True
        except Exception:  # noqa: BLE001
            return False


_instance: Storage | None = None


def get_storage() -> Storage:
    global _instance
    if _instance is None:
        _instance = MinioStorage() if settings.storage_backend == "minio" else LocalStorage()
    return _instance
