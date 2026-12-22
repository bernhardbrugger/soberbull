"""A small Telegram shell around the morning picture: yours alone, read-only, no inbound port.

Who may talk to it: only the one private chat whose id is in TELEGRAM_CHAT_ID. Messages from
anyone else are dropped without an answer (only a counter goes up). What it can do: show the brief
and the state of the data. It cannot change anything, place an order or fetch from the internet on
request, and it never passes your text to a model or a shell. Telegram is reached by polling, so
nothing listens on your machine.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable

from . import morning
from .checks import check_symbol
from .connectors import ConnectorError
from .connectors.telegram import TelegramChannel
from .providers import Providers
from .store import Store, default_path

MAX_AGE_SECONDS = 600  # an old message that was waiting is not acted on
MAX_SYMBOLS = 10
HELP = (
    "soberbull, read-only. Not investment advice.\n"
    "/brief - the morning picture of your watchlist\n"
    "/brief MU AMD - the same for these symbols only\n"
    "/status - how fresh the data is and when the next collection runs\n"
    "/help - this text"
)


def build_brief(providers: Providers, symbols: list[str] | None = None) -> str:
    """The morning picture as text, from the local store (no request is made)."""
    path = default_path()
    if not path.exists():
        return "Nothing collected yet. Run `soberbull collect` on the computer first."
    store = Store(path)
    try:
        return morning.build(store, providers.profile(), symbols=symbols).render()
    finally:
        store.close()


def send_brief(channel: TelegramChannel, providers: Providers) -> str:
    n = channel.send(build_brief(providers))
    return f"brief sent ({n} message{'s' if n != 1 else ''})"


class Bot:
    def __init__(
        self,
        channel: TelegramChannel,
        providers: Providers,
        schedule=None,
        clock: Callable[[], float] = time.time,
        log: Callable[[str], None] = print,
    ):
        if channel.chat_id is None:
            raise ConnectorError(
                "telegram: set TELEGRAM_CHAT_ID first (`soberbull telegram find-id`)"
            )
        self.channel = channel
        self.providers = providers
        self.schedule = schedule
        self.clock = clock
        self.log = log
        self.ignored = 0

    def _is_owner(self, message: dict) -> bool:
        chat = message.get("chat") or {}
        sender = message.get("from") or {}
        owner = self.channel.chat_id
        return (
            chat.get("type") == "private" and chat.get("id") == owner and sender.get("id") == owner
        )

    def reply_to(self, update: dict) -> str | None:
        """The answer to one update, or None when it must not be answered."""
        message = update.get("message")
        if not isinstance(message, dict):
            return None
        if not self._is_owner(message):
            self.ignored += 1
            return None
        if self.clock() - float(message.get("date") or 0) > MAX_AGE_SECONDS:
            return None
        text = str(message.get("text") or "").strip()
        if not text.startswith("/"):
            return "I only understand commands. Try /help."
        parts = text.split()
        command, args = parts[0].split("@")[0].lower(), parts[1:]
        if command in ("/start", "/help"):
            return HELP
        if command == "/status":
            return self._status()
        if command == "/brief":
            return self._brief(args)
        return "Unknown command. Try /help."

    def _brief(self, args: list[str]) -> str:
        try:
            symbols = [check_symbol(a) for a in args[:MAX_SYMBOLS]] or None
            return build_brief(self.providers, symbols)
        except ValueError as exc:  # a bad symbol or a profile with errors
            return f"Cannot do that: {str(exc)[:200]}"

    def _status(self) -> str:
        path = default_path()
        lines = []
        if path.exists():
            store = Store(path)
            try:
                digest = morning.build(store, self.providers.profile())
            except ValueError as exc:
                return f"Profile problem: {str(exc)[:200]}"
            finally:
                store.close()
            lines.append(digest.run_summary or "No collection yet.")
            lines += [f"! {w}" for w in digest.warnings]
        else:
            lines.append("Nothing collected yet.")
        if self.schedule:
            lines.append(
                f"Schedule: {self.schedule.describe()}; next {self.schedule.next_run():%a %H:%M}."
            )
        else:
            lines.append("No schedule is running in this process.")
        return "\n".join(lines)

    def poll(self, offset: int | None, wait: int = 25) -> int | None:
        """One round: fetch, answer, return the next offset."""
        for update in self.channel.updates(offset, wait):
            offset = int(update["update_id"]) + 1
            reply = self.reply_to(update)
            if reply:
                self.channel.send(reply)
        return offset

    def run(self, stop: threading.Event, wait: int = 25) -> None:
        """Answer until `stop` is set. Whatever was waiting before the start is dropped, and a
        failing network or Telegram only makes the loop wait longer; it never ends it."""
        offset: int | None = None
        pause = 5.0
        started = False
        while not stop.is_set():
            try:
                if not started:
                    pending = self.channel.updates(-1, 0)  # only the last one: skip the backlog
                    offset = int(pending[-1]["update_id"]) + 1 if pending else None
                    started = True
                offset = self.poll(offset, wait)
                pause = 5.0
            except ConnectorError as exc:
                self.log(f"telegram: {exc}")
                stop.wait(pause)
                pause = min(pause * 2, 300.0)
            except Exception as exc:  # a bug must not silence the bot for good
                self.log(f"telegram: {type(exc).__name__}")
                stop.wait(pause)
                pause = min(pause * 2, 300.0)
        if self.ignored:
            self.log(f"telegram: ignored {self.ignored} message(s) from other chats")

    def start(self, stop: threading.Event) -> threading.Thread:
        thread = threading.Thread(
            target=self.run, args=(stop,), name="soberbull-telegram", daemon=True
        )
        thread.start()
        return thread
