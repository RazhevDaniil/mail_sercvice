from pydantic import BaseModel, Field


class SendReplyRequest(BaseModel):
    original_email_id: str = Field(..., description="EmailLog.id входящего письма")
    recipient_email: str
    subject: str
    reply_body: str


class SendReplyResponse(BaseModel):
    status: str
    outgoing_email_id: str
    smtp_outbox_id: str


class HealthResponse(BaseModel):
    status: str
