import httpx
from app.config import Settings


class AgentClient:
    def __init__(self, settings: Settings):
        self.settings = settings

    async def post_incoming_email(self, payload: dict, idempotency_key: str) -> None:
        timeout = httpx.Timeout(self.settings.agent_timeout_seconds)
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                str(self.settings.agent_url),
                json=payload,
                headers={
                    "Content-Type": "application/json",
                    "Idempotency-Key": idempotency_key,
                },
            )
            # Любой не-2xx считаем ошибкой; ретраи решит dispatcher
            if resp.status_code // 100 != 2:
                raise httpx.HTTPStatusError(
                    f"Agent returned {resp.status_code}: {resp.text}",
                    request=resp.request,
                    response=resp,
                )
