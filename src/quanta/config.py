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
    # Address users reach the app at; used for links in e-mails and calendar feeds.
    public_url: str = "http://127.0.0.1:8642"
    # Lab-wide time zone for e-mails and calendar text (the API itself is always UTC).
    timezone: str = "America/Sao_Paulo"
    # Outgoing e-mail (notifications). Disabled when smtp_host is empty.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_security: str = "starttls"  # starttls | ssl | none
    max_upload_mb: int = 200
    # allow mail servers on private/loopback addresses (e.g. the institute's internal server)
    mail_allow_private_hosts: bool = False
    # OAuth apps for calendar sync (see README). Empty = that option is hidden.
    google_client_id: str = ""
    google_client_secret: str = ""
    microsoft_client_id: str = ""
    microsoft_client_secret: str = ""
    microsoft_tenant: str = "common"
    # RFC 3161 time-stamping authority for signatures (e.g. https://freetsa.org/tsr). Empty = no trusted timestamp.
    tsa_url: str = ""
    # Where to ask about new versions. Empty = never ask.
    updates_url: str = ""

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)

    @property
    def attachments_dir(self) -> Path:
        return self.data_dir / "attachments"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")


UPDATES_URL = "https://api.github.com/repos/Mey3rnery/quanta/releases/latest"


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
        public_url=os.environ.get("QUANTA_PUBLIC_URL", "http://127.0.0.1:8642").rstrip("/"),
        timezone=os.environ.get("QUANTA_TIMEZONE", "America/Sao_Paulo"),
        smtp_host=os.environ.get("QUANTA_SMTP_HOST", ""),
        smtp_port=int(os.environ.get("QUANTA_SMTP_PORT", "587")),
        smtp_user=os.environ.get("QUANTA_SMTP_USER", ""),
        smtp_password=os.environ.get("QUANTA_SMTP_PASSWORD", ""),
        smtp_from=os.environ.get("QUANTA_SMTP_FROM", ""),
        smtp_security=os.environ.get("QUANTA_SMTP_SECURITY", "starttls"),
        max_upload_mb=int(os.environ.get("QUANTA_MAX_UPLOAD_MB", "200")),
        mail_allow_private_hosts=_bool("QUANTA_MAIL_ALLOW_PRIVATE_HOSTS", False),
        google_client_id=os.environ.get("QUANTA_GOOGLE_CLIENT_ID", ""),
        google_client_secret=os.environ.get("QUANTA_GOOGLE_CLIENT_SECRET", ""),
        microsoft_client_id=os.environ.get("QUANTA_MICROSOFT_CLIENT_ID", ""),
        microsoft_client_secret=os.environ.get("QUANTA_MICROSOFT_CLIENT_SECRET", ""),
        microsoft_tenant=os.environ.get("QUANTA_MICROSOFT_TENANT", "common"),
        tsa_url=os.environ.get("QUANTA_TSA_URL", "").strip(),
        updates_url=os.environ.get("QUANTA_UPDATES_URL", UPDATES_URL).strip(),
    )
