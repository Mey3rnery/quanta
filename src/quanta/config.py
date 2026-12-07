import getpass
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    author: str

    @property
    def db_path(self) -> Path:
        return self.data_dir / "quanta.sqlite3"

    @property
    def attachments_dir(self) -> Path:
        return self.data_dir / "attachments"


def load_settings(data_dir: str | Path | None = None) -> Settings:
    root = Path(
        data_dir
        or os.environ.get("QUANTA_DATA_DIR")
        or Path.home() / ".local" / "share" / "quanta"
    ).expanduser()
    author = os.environ.get("QUANTA_AUTHOR") or getpass.getuser()
    root.mkdir(parents=True, exist_ok=True)
    (root / "attachments").mkdir(exist_ok=True)
    return Settings(data_dir=root, author=author)
