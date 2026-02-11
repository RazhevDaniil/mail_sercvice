from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, AnyUrl
from typing import Literal


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="MAIL_", extra="ignore")

    # App
    app_name: str = "Mail Gateway Service"
    log_level: str = "INFO"

    # DB
    database_url: str = Field(..., description="SQLAlchemy async URL, e.g. postgresql+asyncpg://user:pass@host:5432/db")

    # Agent
    agent_url: AnyUrl = Field(..., description="Agent endpoint to receive incoming emails")
    agent_timeout_seconds: int = 30

    # IMAP
    imap_host: str
    imap_port: int = 993
    imap_mailbox: str = "INBOX"
    imap_poll_seconds: int = 10
    imap_use_idle: bool = False  # optional (not implemented here; polling default)

    # SMTP
    smtp_host: str
    smtp_port: int = 25  # per internal requirement
    smtp_from_address: str = Field(..., description="Robot mailbox address")

    # Auth (per internal rules: Kerberos allowed; LOGIN is for dev only)
    auth_mode: Literal["KERBEROS", "LOGIN"] = "KERBEROS"

    # LOGIN creds (dev only)
    login_username: str | None = None
    login_password: str | None = None

    # Retry policies
    max_attempts: int = 20
    backoff_min_seconds: int = 1
    backoff_max_seconds: int = 120

    # Batching
    agent_batch_size: int = 20
    smtp_batch_size: int = 20

    # Startup behavior (dev convenience; in prod лучше alembic)
    create_tables_on_startup: bool = True


def get_settings() -> Settings:
    return Settings()
