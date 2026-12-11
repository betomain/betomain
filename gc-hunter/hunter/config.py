import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def _bool(v: str | None, default=False) -> bool:
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "sim", "on")


@dataclass
class Settings:
    model: str = os.getenv("HUNTER_MODEL", "claude-opus-5-5")
    company_site: str = os.getenv("COMPANY_SITE", "")
    sender_name: str = os.getenv("SENDER_NAME", "Equipe")
    sender_title: str = os.getenv("SENDER_TITLE", "UGC Brasil")
    meeting_link: str = os.getenv("MEETING_LINK", "")

    smtp_host: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    imap_host: str = os.getenv("IMAP_HOST", "imap.gmail.com")
    email_user: str = os.getenv("EMAIL_USER", "")
    email_password: str = os.getenv("EMAIL_PASSWORD", "")

    cycle_minutes: int = int(os.getenv("CYCLE_MINUTES", "15"))
    daily_send_limit: int = int(os.getenv("DAILY_SEND_LIMIT", "30"))
    send_hours: str = os.getenv("SEND_HOURS", "8-19")
    timezone: str = os.getenv("TIMEZONE", "America/Sao_Paulo")
    min_score: int = int(os.getenv("MIN_SCORE", "60"))
    target_pipeline: int = int(os.getenv("TARGET_PIPELINE", "25"))
    discover_batch: int = int(os.getenv("DISCOVER_BATCH", "12"))
    followup_days: list[int] = field(
        default_factory=lambda: [int(x) for x in os.getenv("FOLLOWUP_DAYS", "4,9").split(",") if x.strip()]
    )
    autopilot: bool = _bool(os.getenv("AUTOPILOT"), False)
    # AUTO_LOOP=false (padrão): modo manual, só roda quando você clica/roda um comando.
    auto_loop: bool = _bool(os.getenv("AUTO_LOOP"), False)
    db_path: Path = ROOT / os.getenv("DB_PATH", "data/hunter.db")

    @property
    def email_ready(self) -> bool:
        return bool(self.email_user and self.email_password)


settings = Settings()
