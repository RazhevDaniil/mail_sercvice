from __future__ import annotations

import logging
import smtplib
import ssl
import socket
from dataclasses import dataclass
from email.message import EmailMessage

from app.config import Settings

logger = logging.getLogger("services.smtp_client")


class SmtpPermanentError(RuntimeError):
    pass


@dataclass
class SmtpSendResult:
    ok: bool
    smtp_code: int | None = None
    smtp_response: str | None = None


class SmtpAuthenticator:
    def __init__(self, settings: Settings):
        self.settings = settings

    def authenticate(self, server: smtplib.SMTP) -> None:
        if self.settings.auth_mode == "LOGIN":
            if not self.settings.login_username or not self.settings.login_password:
                raise SmtpPermanentError("LOGIN выбран, но не заданы MAIL_LOGIN_USERNAME/MAIL_LOGIN_PASSWORD")
            server.login(self.settings.login_username, self.settings.login_password)
            return

        # KERBEROS mode
        try:
            import gssapi  # type: ignore  # noqa
        except Exception as e:
            raise SmtpPermanentError("KERBEROS выбран, но библиотека gssapi недоступна (установите python-gssapi и зависимости)") from e

        # TODO: Реальная реализация SMTP AUTH GSSAPI (SASL).
        raise SmtpPermanentError("TODO: Реализовать SMTP AUTH GSSAPI под вашу инфраструктуру (SASL, service principal, realm)")


class SmtpClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.auth = SmtpAuthenticator(settings)

    def send_message_starttls(self, msg: EmailMessage) -> SmtpSendResult:
        """
        Одна попытка отправки:
          - port 25
          - EHLO
          - STARTTLS (обязателен по требованиям)
          - AUTH (Kerberos)
          - send_message
        """
        try:
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=30) as server:
                server.ehlo()
                if not server.has_extn("starttls"):
                    raise SmtpPermanentError("SMTP сервер не поддерживает STARTTLS (по требованиям TLS обязателен)")

                ctx = ssl.create_default_context()
                server.starttls(context=ctx)
                server.ehlo()

                # AUTH
                self.auth.authenticate(server)

                server.send_message(msg)
                return SmtpSendResult(ok=True)

        except smtplib.SMTPResponseException as e:
            # e.smtp_code / e.smtp_error
            try:
                resp = e.smtp_error.decode("utf-8", errors="replace") if isinstance(e.smtp_error, (bytes, bytearray)) else str(e.smtp_error)
            except Exception:
                resp = str(e.smtp_error)
            return SmtpSendResult(ok=False, smtp_code=int(e.smtp_code), smtp_response=resp)

        except (EOFError, OSError, socket.error) as e:
            # network / EOF -> caller должен retry + “перерезолвить” (новое подключение = новый DNS resolve)
            raise e
