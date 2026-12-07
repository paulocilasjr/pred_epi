"""Validated local configuration; no anonymous production fallback."""
from dataclasses import dataclass, field
import json
import os
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str
    data_dir: Path
    registry_path: Path
    tokens: dict[str, str] = field(repr=False)
    max_active_jobs: int = 4
    max_stored_bytes: int = 1024 * 1024 * 1024
    lease_seconds: int = 120
    task_timeout_seconds: int = 1800
    max_attempts: int = 2

    @classmethod
    def from_env(cls):
        root = Path(__file__).resolve().parents[2]
        tokens = json.loads(os.environ.get("PRED_EPI_TOKENS", "{}"))
        if not isinstance(tokens, dict) or not tokens or any(not isinstance(owner, str) or not owner or not isinstance(token, str) or len(token) < 32 for owner, token in tokens.items()):
            raise ValueError("PRED_EPI_TOKENS must map owner IDs to unique bearer tokens of at least 32 characters")
        if len(set(tokens.values())) != len(tokens):
            raise ValueError("Owner tokens must be unique")
        database = os.environ.get("PRED_EPI_DATABASE_URL", "")
        if not database.startswith("postgresql+psycopg://"):
            raise ValueError("PRED_EPI_DATABASE_URL must use postgresql+psycopg://")
        return cls(database_url=database, redis_url=os.environ.get("PRED_EPI_REDIS_URL", "redis://redis:6379/0"),
                   data_dir=Path(os.environ.get("PRED_EPI_DATA_DIR", "/data/pred-epi")),
                   registry_path=Path(os.environ.get("PRED_EPI_REGISTRY_PATH", str(root / "registry/tools.yaml"))), tokens=tokens)
