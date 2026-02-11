from __future__ import annotations

import asyncio
import logging
from typing import AsyncGenerator

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings, Settings
from app.logging_config import setup_logging
from app.db.session import make_engine, make_session_factory
from app.db.base import Base
from app.api.routes import router as mail_router
from app.api.health import router as health_router
from app.workers.imap_worker import ImapWorker
from app.workers.agent_dispatcher import AgentDispatcher
from app.workers.smtp_worker import SmtpWorker

logger = logging.getLogger("app")


settings: Settings = get_settings()
setup_logging(settings.log_level)

engine = make_engine(settings)
SessionFactory = make_session_factory(engine)

app = FastAPI(title=settings.app_name)
app.include_router(health_router)
app.include_router(mail_router)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    async with SessionFactory() as session:
        yield session


@app.on_event("startup")
async def on_startup() -> None:
    logger.info("Starting mail_service...")
    if settings.create_tables_on_startup:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    # Workers
    app.state.imap_worker = ImapWorker(settings, SessionFactory)
    app.state.agent_dispatcher = AgentDispatcher(settings, SessionFactory)
    app.state.smtp_worker = SmtpWorker(settings, SessionFactory)

    app.state.tasks = [
        asyncio.create_task(app.state.imap_worker.run(), name="imap_worker"),
        asyncio.create_task(app.state.agent_dispatcher.run(), name="agent_dispatcher"),
        asyncio.create_task(app.state.smtp_worker.run(), name="smtp_worker"),
    ]
    logger.info("mail_service started")


@app.on_event("shutdown")
async def on_shutdown() -> None:
    logger.info("Shutting down mail_service...")
    for w in [app.state.imap_worker, app.state.agent_dispatcher, app.state.smtp_worker]:
        w.stop()

    tasks: list[asyncio.Task] = app.state.tasks
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)

    await engine.dispose()
    logger.info("mail_service stopped")
