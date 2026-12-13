"""Environment-driven settings. Reads repo-root .env (if present) without overriding real env vars."""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


def _load_dotenv() -> None:
    p = REPO_ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.split(" #", 1)[0].strip().strip('"').strip("'")
        os.environ.setdefault(k.strip(), v)


_load_dotenv()


def _b(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


class Settings:
    def __init__(self) -> None:
        env = os.environ.get
        self.repo_root = REPO_ROOT
        self.storage_root = Path(env("STORAGE_LOCAL_ROOT", "storage"))
        if not self.storage_root.is_absolute():
            self.storage_root = REPO_ROOT / self.storage_root
        self.database_url = env("DATABASE_URL") or f"sqlite:///{(self.storage_root / 'dev.db').as_posix()}"
        self.redis_url = env("REDIS_URL", "redis://localhost:6379/0")
        self.storage_backend = env("STORAGE_BACKEND", "local").lower()
        self.minio_endpoint = env("MINIO_ENDPOINT", "localhost:9000")
        self.minio_public_endpoint = env("MINIO_PUBLIC_ENDPOINT", self.minio_endpoint)
        self.minio_access_key = env("MINIO_ACCESS_KEY", "syntaxis")
        self.minio_secret_key = env("MINIO_SECRET_KEY", "syntaxis-secret")
        self.minio_bucket = env("MINIO_BUCKET", "clips")
        self.minio_secure = _b("MINIO_SECURE", False)
        self.api_public_url = env("API_PUBLIC_URL", "http://localhost:8000").rstrip("/")
        self.cors_origins = [o.strip() for o in env("CORS_ORIGINS", "*").split(",") if o.strip()]
        self.celery_eager = _b("CELERY_EAGER", False)
        self.ingest_dir = self.storage_root / "ingest"
        self.clips_dir = self.storage_root / "clips"
        self.secrets_dir = self.storage_root / "secrets"  # gitignored; tokens + admin token


settings = Settings()
