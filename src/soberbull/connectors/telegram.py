"""Telegram Bot API client for one private chat: your own.

The bot token is part of every request URL, so nothing that can contain a URL (an exception, a
response) is ever passed on: errors are rebuilt from the method name and Telegram's own short
description. Messages go out as plain text, never as HTML or Markdown, so third-party text such as
a headline cannot inject formatting or links of its own, and link previews are switched off.
"""

from __future__ import annotations

import re
from collections.abc import Callable

import httpx

from ..envvars import env_value
from .base import USER_AGENT, ConnectorError

API = "https://api.telegram.org"
MAX_MESSAGE = 4000  # Telegram's limit is 4096 characters
MAX_CHUNKS = 4
TOKEN = re.compile(r"^\d{5,15}:[A-Za-z0-9_-]{20,80}$")
CHAT_ID = re.compile(r"^\d{1,20}$")  # a person's id; groups and channels have negative ids

Post = Callable[[str, dict, float], tuple[int, dict]]


def chunks(text: str, size: int = MAX_MESSAGE, limit: int = MAX_CHUNKS) -> list[str]:
    """Split a long text at line breaks into messages Telegram accepts."""
    parts: list[str] = []
    current = ""
    for line in text.splitlines() or [""]:
        while len(line) > size:  # one enormous line: cut it
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:size])
            line = line[size:]
        if current and len(current) + len(line) + 1 > size:
            parts.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        parts.append(current)
    if len(parts) > limit:
        parts = parts[:limit]
        parts[-1] = parts[-1][: size - 40].rstrip() + "\n... (shortened)"
    return parts


def _httpx_post(url: str, payload: dict, timeout: float) -> tuple[int, dict]:
    r = httpx.post(url, json=payload, headers={"User-Agent": USER_AGENT}, timeout=timeout)
    try:
        body = r.json()
    except ValueError:
        body = {}
    return r.status_code, body if isinstance(body, dict) else {}


class TelegramChannel:
    name = "telegram"

    def __init__(self, token: str | None = None, chat_id: str | int | None = None, post=None):
        token = token if token is not None else env_value("TELEGRAM_BOT_TOKEN")
        if not token:
            raise ConnectorError("telegram: set TELEGRAM_BOT_TOKEN first (from @BotFather)")
        if not TOKEN.match(token):
            raise ConnectorError("telegram: TELEGRAM_BOT_TOKEN does not look like a bot token")
        chat = chat_id if chat_id is not None else env_value("TELEGRAM_CHAT_ID")
        if chat and not CHAT_ID.match(str(chat).strip()):
            raise ConnectorError(
                "telegram: TELEGRAM_CHAT_ID must be your own numeric Telegram id "
                "(`soberbull telegram find-id` shows it)"
            )
        self._token = token
        self.chat_id: int | None = int(str(chat).strip()) if chat else None
        self._post: Post = post or _httpx_post

    def __repr__(self) -> str:  # never show the token, not even in a traceback
        return f"TelegramChannel(chat_id={self.chat_id})"

    def call(self, method: str, payload: dict | None = None, timeout: float = 30.0):
        try:
            status, body = self._post(
                f"{API}/bot{self._token}/{method}", payload or {}, timeout + 10
            )
        except httpx.HTTPError as exc:
            raise ConnectorError(
                f"telegram {method}: network error ({type(exc).__name__})"
            ) from None
        if status == 200 and body.get("ok"):
            return body.get("result")
        detail = re.sub(r"\s+", " ", str(body.get("description", "")))[:120]
        wait = (body.get("parameters") or {}).get("retry_after")
        extra = f", retry after {wait} s" if wait else ""
        raise ConnectorError(f"telegram {method}: HTTP {status} {detail}{extra}".rstrip())

    def me(self) -> dict:
        return self.call("getMe")

    def send(self, text: str) -> int:
        """Send plain text to the owner's chat; returns how many messages it took."""
        if self.chat_id is None:
            raise ConnectorError(
                "telegram: set TELEGRAM_CHAT_ID first (`soberbull telegram find-id`)"
            )
        parts = chunks(text)
        for part in parts:
            self.call(
                "sendMessage",
                {
                    "chat_id": self.chat_id,
                    "text": part,
                    "link_preview_options": {"is_disabled": True},
                },
            )
        return len(parts)

    def updates(self, offset: int | None = None, wait: int = 25) -> list[dict]:
        """Pending messages (long polling: waits up to `wait` seconds for news)."""
        payload: dict = {"timeout": wait, "allowed_updates": ["message"]}
        if offset is not None:
            payload["offset"] = offset
        return self.call("getUpdates", payload, timeout=wait) or []
