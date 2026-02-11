# mail_service

FastAPI сервис для работы с корпоративной почтой:
- IMAP polling (port 993) -> дедуп по UID -> EmailLog + AgentOutbox
- AgentDispatcher -> POST Agent (idempotency) -> retry
- Agent -> POST /api/v1/send_reply -> EmailLog + SmtpOutbox
- SmtpWorker -> SMTP send (port 25 + STARTTLS + Kerberos) -> retry по 4xx/EOF, 5xx permanent

## Run
export MAIL_DATABASE_URL="postgresql+asyncpg://user:pass@localhost:5432/mail_db"
export MAIL_AGENT_URL="http://agent-service:8000/process_email"
export MAIL_IMAP_HOST="imap.company.ru"
export MAIL_SMTP_HOST="smtp.company.ru"
export MAIL_SMTP_FROM_ADDRESS="robot@company.ru"
uvicorn app.main:app --host 0.0.0.0 --port 8000
