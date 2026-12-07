import os
from dataclasses import dataclass
from pathlib import Path


def _bool(name: str, default: bool) -> bool:
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    database_url: str
    # Set to true when served over HTTPS (cloud), so cookies are never sent in clear text.
    cookie_secure: bool = False
    session_days: int = 14

    @property
    def attachments_dir(self) -> Path:
        return self.data_dir / "attachments"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


def load_settings(data_dir: str | Path | None = None, database_url: str | None = None) -> Settings:
    root = Path(
        data_dir
        or os.environ.get("QUANTA_DATA_DIR")
        or Path.home() / ".local" / "share" / "quanta"
    ).expanduser()
    root.mkdir(parents=True, exist_ok=True)
    (root / "attachments").mkdir(exist_ok=True)
    url = (
        database_url
        or os.environ.get("QUANTA_DATABASE_URL")
        or f"sqlite:///{root / 'quanta.sqlite3'}"
    )
    return Settings(
        data_dir=root,
        database_url=url,
        cookie_secure=_bool("QUANTA_COOKIE_SECURE", False),
        session_days=int(os.environ.get("QUANTA_SESSION_DAYS", "14")),
    )
