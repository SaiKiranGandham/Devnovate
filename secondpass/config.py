"""Runtime settings. The Hindsight key never leaves the server process."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    db_path: str
    backend: str
    bank_id: str
    base_url: str
    api_key: str

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv(ROOT / ".env")
        data_dir = ROOT / "data"
        return cls(
            db_path=os.environ.get("SECOND_PASS_DB", str(data_dir / "secondpass.db")),
            backend=os.environ.get("MEMORY_BACKEND", "auto"),
            bank_id=os.environ.get("HINDSIGHT_BANK_ID", "secondpass-ap"),
            base_url=os.environ.get("HINDSIGHT_BASE_URL", "https://api.hindsight.vectorize.io"),
            api_key=os.environ.get("HINDSIGHT_API_KEY", "").strip(),
        )
