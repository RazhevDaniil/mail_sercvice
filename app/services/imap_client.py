from __future__ import annotations

import imaplib
import ssl
import logging
from dataclasses import dataclass
from typing import Iterable, Tuple

from app.config import Settings

logger = logging.getLogger("services.imap_client")


@dataclass(frozen=True)
class ImapMessageEnvelope:
    uid: int
    uidvalidity: int
    raw_bytes: bytes


class ImapAuthError(RuntimeError):
    pass


class ImapAuthenticator:
    """
    Плагин авторизации IMAP.
    В проде: Kerberos (GSSAPI). В dev: LOGIN.
    """
    def __init__(self, settings: Settings):
        self.settings = settings

    def authenticate(self, client: imaplib.IMAP4_SSL) -> None:
        if self.settings.auth_mode == "LOGIN":
            if not self.settings.login_username or not self.settings.login_password:
                raise ImapAuthError("LOGIN выбран, но не заданы MAIL_LOGIN_USERNAME/MAIL_LOGIN_PASSWORD")
            client.login(self.settings.login_username, self.settings.login_password)
            return

        # KERBEROS mode
        # imaplib поддерживает AUTHENTICATE, но GSSAPI требует формирования ответов.
        # Обычно это делается через python-gssapi. Здесь — каркас.
        try:
            import gssapi  # type: ignore  # noqa
        except Exception as e:
            raise ImapAuthError("KERBEROS выбран, но библиотека gssapi недоступна (установите python-gssapi и зависимости)") from e

        # TODO: Реальная реализация GSSAPI для IMAP (SASL).
        # В разных инфраструктурах отличается service principal (обычно 'imap@REALM' или 'imap/host@REALM').
        # Здесь оставляем явный fail, чтобы не “молча” логиниться паролем.
        raise ImapAuthError("TODO: Реализовать IMAP AUTH GSSAPI под вашу инфраструктуру (service principal, realm, SASL)")


class ImapClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.auth = ImapAuthenticator(settings)

    def _connect(self) -> imaplib.IMAP4_SSL:
        ctx = ssl.create_default_context()
        client = imaplib.IMAP4_SSL(self.settings.imap_host, self.settings.imap_port, ssl_context=ctx)
        self.auth.authenticate(client)
        return client

    def fetch_unseen(self) -> Iterable[ImapMessageEnvelope]:
        """
        Возвращает набор непрочитанных писем как (uid, uidvalidity, raw_bytes).
        """
        client = None
        try:
            client = self._connect()
            typ, _ = client.select(self.settings.imap_mailbox, readonly=False)
            if typ != "OK":
                raise RuntimeError(f"IMAP select failed: {typ}")

            # UIDVALIDITY
            uidvalidity = int(client.response("UIDVALIDITY")[1][0])  # type: ignore

            # Search unseen by UID
            typ, data = client.uid("search", None, "UNSEEN")
            if typ != "OK":
                return []

            uids = [int(x) for x in (data[0] or b"").split() if x]
            for uid in uids:
                typ, msg_data = client.uid("fetch", str(uid), "(RFC822)")
                if typ != "OK" or not msg_data or not msg_data[0]:
                    continue
                raw = msg_data[0][1]
                if not raw:
                    continue
                yield ImapMessageEnvelope(uid=uid, uidvalidity=uidvalidity, raw_bytes=raw)

        finally:
            if client is not None:
                try:
                    client.logout()
                except Exception:
                    pass

    def mark_seen(self, uid: int) -> None:
        client = None
        try:
            client = self._connect()
            client.select(self.settings.imap_mailbox, readonly=False)
            # Mark as \Seen
            client.uid("store", str(uid), "+FLAGS", r"(\Seen)")
        finally:
            if client is not None:
                try:
                    client.logout()
                except Exception:
                    pass
