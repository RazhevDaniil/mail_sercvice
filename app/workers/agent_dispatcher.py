import asyncio
import logging
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy import select
from sqlalchemy.orm import joinedload

import httpx

from app.config import Settings
from app.models import AgentOutbox, EmailLog
from app.services.agent_client import AgentClient
from app.utils.backoff import next_retry_time
from app.utils.time import utcnow

logger = logging.getLogger("workers.agent_dispatcher")


class AgentDispatcher:
    def __init__(self, settings: Settings, session_factory: async_sessionmaker[AsyncSession]):
        self.settings = settings
        self.session_factory = session_factory
        self.client = AgentClient(settings)
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    async def run(self) -> None:
        logger.info("Agent dispatcher started")
        while not self._stop.is_set():
            try:
                await self._tick()
            except Exception as e:
                logger.exception("Agent dispatcher error: %s", e)

            await asyncio.sleep(1)

        logger.info("Agent dispatcher stopped")

    async def _tick(self) -> None:
        now = utcnow()
        async with self.session_factory() as db:
            # Берём пачку задач, блокируя строки (SKIP LOCKED), чтобы можно было масштабировать воркеры
            stmt = (
                select(AgentOutbox)
                .options(joinedload(AgentOutbox.email_log))
                .where(
                    (AgentOutbox.status.in_(["NEW", "RETRYING"]))
                    & ((AgentOutbox.next_retry_at.is_(None)) | (AgentOutbox.next_retry_at <= now))
                )
                .order_by(AgentOutbox.created_at.asc())
                .with_for_update(skip_locked=True)
                .limit(self.settings.agent_batch_size)
            )
            rows = (await db.execute(stmt)).scalars().all()
            if not rows:
                return

            for item in rows:
                await self._process_one(db, item)

            await db.commit()

    async def _process_one(self, db: AsyncSession, item: AgentOutbox) -> None:
        email_log: EmailLog = item.email_log

        payload = {
            "email_id": email_log.id,
            "thread_root_message_id": email_log.thread_root_message_id,
            "message_id": email_log.message_id,
            "sender_email": email_log.sender_email,
            "sender_name": email_log.sender_name,
            "subject": email_log.subject,
            "body": (email_log.body_text or email_log.body_html or ""),
        }

        item.attempts += 1
        item.updated_at = utcnow()

        try:
            await self.client.post_incoming_email(payload=payload, idempotency_key=item.id)
            item.status = "SENT"
            item.next_retry_at = None
            item.last_error = None

            email_log.agent_notified = True
            email_log.agent_notify_error = None

        except httpx.HTTPStatusError as e:
            # retry only for 429/5xx; 4xx считаем permanent (кроме 429)
            status = e.response.status_code if e.response else 0
            msg = str(e)

            email_log.agent_notified = False
            email_log.agent_notify_error = msg

            if status == 429 or (500 <= status < 600):
                if item.attempts >= self.settings.max_attempts:
                    item.status = "FAILED_PERMANENT"
                    item.last_error = msg
                    return

                item.status = "RETRYING"
                item.last_error = msg
                item.next_retry_at = next_retry_time(item.attempts, self.settings.backoff_min_seconds, self.settings.backoff_max_seconds)
                return

            # 4xx (кроме 429) -> permanent
            item.status = "FAILED_PERMANENT"
            item.last_error = msg

        except Exception as e:
            msg = str(e)
            email_log.agent_notified = False
            email_log.agent_notify_error = msg

            if item.attempts >= self.settings.max_attempts:
                item.status = "FAILED_PERMANENT"
                item.last_error = msg
                return

            item.status = "RETRYING"
            item.last_error = msg
            item.next_retry_at = next_retry_time(item.attempts, self.settings.backoff_min_seconds, self.settings.backoff_max_seconds)
