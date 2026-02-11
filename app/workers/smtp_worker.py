import asyncio
import logging
import socket
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.config import Settings
from app.models import SmtpOutbox, EmailLog
from app.services.smtp_client import SmtpClient, SmtpPermanentError
from app.services.email_builder import build_reply_email
from app.utils.backoff import next_retry_time
from app.utils.time import utcnow

logger = logging.getLogger("workers.smtp")


class SmtpWorker:
    def __init__(self, settings: Settings, session_factory: async_sessionmaker[AsyncSession]):
        self.settings = settings
        self.session_factory = session_factory
        self.smtp = SmtpClient(settings)
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    async def run(self) -> None:
        logger.info("SMTP worker started")
        while not self._stop.is_set():
            try:
                await self._tick()
            except Exception as e:
                logger.exception("SMTP worker error: %s", e)

            await asyncio.sleep(1)

        logger.info("SMTP worker stopped")

    async def _tick(self) -> None:
        now = utcnow()
        async with self.session_factory() as db:
            stmt = (
                select(SmtpOutbox)
                .options(joinedload(SmtpOutbox.email_log))
                .where(
                    (SmtpOutbox.status.in_(["NEW", "RETRYING"]))
                    & ((SmtpOutbox.next_retry_at.is_(None)) | (SmtpOutbox.next_retry_at <= now))
                )
                .order_by(SmtpOutbox.created_at.asc())
                .with_for_update(skip_locked=True)
                .limit(self.settings.smtp_batch_size)
            )
            rows = (await db.execute(stmt)).scalars().all()
            if not rows:
                return

            for item in rows:
                await self._process_one(db, item)

            await db.commit()

    async def _process_one(self, db: AsyncSession, item: SmtpOutbox) -> None:
        email_log: EmailLog = item.email_log

        item.attempts += 1
        item.updated_at = utcnow()

        try:
            if not email_log.recipient_email:
                raise SmtpPermanentError("recipient_email is empty")

            msg = build_reply_email(
                from_addr=self.settings.smtp_from_address,
                to_addr=email_log.recipient_email,
                subject=email_log.subject or "",
                body_text=email_log.body_text or "",
                original_message_id=email_log.in_reply_to,
                original_references=email_log.references,
            )

            # Блокирующий smtplib -> в thread
            result = await asyncio.to_thread(lambda: self.smtp.send_message_starttls(msg))

            if result.ok:
                item.status = "SENT"
                item.smtp_code = result.smtp_code
                item.smtp_response = result.smtp_response
                item.last_error = None
                item.next_retry_at = None

                email_log.smtp_sent = True
                email_log.smtp_error = None
                email_log.sent_at = utcnow()
                return

            # Не ok: разбираем SMTP code
            item.smtp_code = result.smtp_code
            item.smtp_response = result.smtp_response
            msg_err = f"SMTP error {result.smtp_code}: {result.smtp_response}"
            item.last_error = msg_err

            code = result.smtp_code or 0
            if 400 <= code < 500:
                # временная ошибка -> retry по правилу
                if item.attempts >= self.settings.max_attempts:
                    item.status = "FAILED_PERMANENT"
                    email_log.smtp_sent = False
                    email_log.smtp_error = msg_err
                    return

                item.status = "RETRYING"
                item.next_retry_at = next_retry_time(item.attempts, self.settings.backoff_min_seconds, self.settings.backoff_max_seconds)
                email_log.smtp_sent = False
                email_log.smtp_error = msg_err
                return

            if 500 <= code < 600:
                # постоянная ошибка
                item.status = "FAILED_PERMANENT"
                email_log.smtp_sent = False
                email_log.smtp_error = msg_err
                return

            # неизвестно -> retry
            if item.attempts >= self.settings.max_attempts:
                item.status = "FAILED_PERMANENT"
                email_log.smtp_sent = False
                email_log.smtp_error = msg_err
                return

            item.status = "RETRYING"
            item.next_retry_at = next_retry_time(item.attempts, self.settings.backoff_min_seconds, self.settings.backoff_max_seconds)
            email_log.smtp_sent = False
            email_log.smtp_error = msg_err

        except (EOFError, OSError, socket.error) as e:
            # network/EOF -> повторить с backoff (новый connect => новый DNS resolve)
            msg_err = f"Network/EOF SMTP error: {e}"
            item.last_error = msg_err
            email_log.smtp_sent = False
            email_log.smtp_error = msg_err

            if item.attempts >= self.settings.max_attempts:
                item.status = "FAILED_PERMANENT"
                return

            item.status = "RETRYING"
            item.next_retry_at = next_retry_time(item.attempts, self.settings.backoff_min_seconds, self.settings.backoff_max_seconds)

        except SmtpPermanentError as e:
            msg_err = str(e)
            item.last_error = msg_err
            item.status = "FAILED_PERMANENT"
            email_log.smtp_sent = False
            email_log.smtp_error = msg_err

        except Exception as e:
            msg_err = str(e)
            item.last_error = msg_err
            email_log.smtp_sent = False
            email_log.smtp_error = msg_err

            if item.attempts >= self.settings.max_attempts:
                item.status = "FAILED_PERMANENT"
                return

            item.status = "RETRYING"
            item.next_retry_at = next_retry_time(item.attempts, self.settings.backoff_min_seconds, self.settings.backoff_max_seconds)
