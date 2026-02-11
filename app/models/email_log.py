import uuid
from datetime import datetime
from sqlalchemy import (
    String, Text, DateTime, Boolean, Integer,
    UniqueConstraint, Index
)
from sqlalchemy.orm import Mapped, mapped_column
from app.db.base import Base


class EmailLog(Base):
    __tablename__ = "email_logs"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))

    # IMAP dedup keys
    mailbox: Mapped[str | None] = mapped_column(String, nullable=True)
    imap_uidvalidity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    imap_uid: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Message threading
    message_id: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    in_reply_to: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    references: Mapped[str | None] = mapped_column(Text, nullable=True)
    thread_root_message_id: Mapped[str | None] = mapped_column(String, index=True, nullable=True)

    # Routing
    direction: Mapped[str] = mapped_column(String, index=True)  # INCOMING / OUTGOING

    sender_name: Mapped[str | None] = mapped_column(String, nullable=True)
    sender_email: Mapped[str | None] = mapped_column(String, index=True, nullable=True)

    recipient_email: Mapped[str | None] = mapped_column(String, index=True, nullable=True)
    reply_to_email: Mapped[str | None] = mapped_column(String, nullable=True)

    subject: Mapped[str | None] = mapped_column(String, nullable=True)
    body_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_html: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Statuses
    is_seen_on_imap: Mapped[bool] = mapped_column(Boolean, default=False)

    # Agent handling (incoming path)
    agent_notified: Mapped[bool] = mapped_column(Boolean, default=False)
    agent_notify_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # SMTP handling (outgoing path)
    smtp_sent: Mapped[bool] = mapped_column(Boolean, default=False)
    smtp_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Timestamps
    received_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # when parsed from IMAP
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        # strong dedup for IMAP: (mailbox, uidvalidity, uid)
        UniqueConstraint("mailbox", "imap_uidvalidity", "imap_uid", name="uq_imap_uid"),
        Index("ix_email_direction_created", "direction", "created_at"),
    )
