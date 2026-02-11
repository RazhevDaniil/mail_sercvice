import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, Integer, Text, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.base import Base


class AgentOutbox(Base):
    __tablename__ = "agent_outbox"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    email_log_id: Mapped[str] = mapped_column(String, ForeignKey("email_logs.id", ondelete="CASCADE"), index=True)

    status: Mapped[str] = mapped_column(String, index=True, default="NEW")  # NEW/RETRYING/SENT/FAILED_PERMANENT
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    email_log = relationship("EmailLog", lazy="joined")

    __table_args__ = (
        Index("ix_agent_outbox_status_next", "status", "next_retry_at"),
    )


class SmtpOutbox(Base):
    __tablename__ = "smtp_outbox"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    email_log_id: Mapped[str] = mapped_column(String, ForeignKey("email_logs.id", ondelete="CASCADE"), index=True)

    status: Mapped[str] = mapped_column(String, index=True, default="NEW")  # NEW/RETRYING/SENT/FAILED_PERMANENT
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    smtp_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    smtp_response: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    email_log = relationship("EmailLog", lazy="joined")

    __table_args__ = (
        Index("ix_smtp_outbox_status_next", "status", "next_retry_at"),
    )
