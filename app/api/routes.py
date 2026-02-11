from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.schemas.api import SendReplyRequest, SendReplyResponse
from app.models import EmailLog, SmtpOutbox
from app.utils.time import utcnow
from app.main import get_db_session

router = APIRouter(prefix="/api/v1", tags=["mail"])


@router.post("/send_reply", response_model=SendReplyResponse)
async def send_reply(req: SendReplyRequest, db: AsyncSession = Depends(get_db_session)) -> SendReplyResponse:
    # 1) Найти оригинал
    orig = await db.get(EmailLog, req.original_email_id)
    if not orig:
        raise HTTPException(status_code=404, detail="Original email not found")

    # 2) Создать OUTGOING EmailLog (привязываем threading)
    out = EmailLog(
        direction="OUTGOING",
        sender_email=None,  # from settings на уровне SMTP builder
        recipient_email=req.recipient_email,
        subject=req.subject,
        body_text=req.reply_body,

        # threading
        in_reply_to=orig.message_id,
        references=orig.references,
        thread_root_message_id=orig.thread_root_message_id or orig.message_id,

        created_at=utcnow(),
    )
    db.add(out)
    await db.flush()  # получим out.id

    # 3) Поставить в SMTP outbox
    smtp_item = SmtpOutbox(
        email_log_id=out.id,
        status="NEW",
        attempts=0,
        next_retry_at=None,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(smtp_item)
    await db.commit()

    return SendReplyResponse(status="queued", outgoing_email_id=out.id, smtp_outbox_id=smtp_item.id)
