from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from soberbull import cli, serve, telegram_bot
from soberbull.connectors import ConnectorError
from soberbull.connectors.telegram import MAX_MESSAGE, TelegramChannel, chunks
from soberbull.profile import parse
from soberbull.providers import Providers
from soberbull.store import Store

TOKEN = "123456789:AAH-fake_token_for_tests_0123456789abc"
OWNER = 4242
NOW = 1_800_000_000.0


class FakeTelegram:
    """Stands in for api.telegram.org: records every call, answers from a queue."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.pending: list[dict] = []
        self.fail: Exception | None = None
        self.reply: tuple[int, dict] | None = None

    def __call__(self, url: str, payload: dict, timeout: float):
        assert url.startswith("https://api.telegram.org/bot")
        method = url.rsplit("/", 1)[1]
        self.calls.append((method, payload))
        if self.fail:
            raise self.fail
        if self.reply:
            return self.reply
        if method == "getMe":
            return 200, {"ok": True, "result": {"username": "my_desk_bot", "first_name": "Desk"}}
        if method == "getUpdates":
            out, self.pending = self.pending, []
            return 200, {"ok": True, "result": out}
        return 200, {"ok": True, "result": {"message_id": 1}}

    def sent(self) -> list[str]:
        return [p["text"] for m, p in self.calls if m == "sendMessage"]


def update(text, uid=OWNER, chat=None, kind="private", age=5, update_id=1):
    chat = OWNER if chat is None else chat
    return {
        "update_id": update_id,
        "message": {
            "text": text,
            "date": int(NOW - age),
            "from": {"id": uid, "first_name": "Me"},
            "chat": {"id": chat, "type": kind},
        },
    }


@pytest.fixture
def fake():
    return FakeTelegram()


@pytest.fixture
def channel(fake):
    return TelegramChannel(TOKEN, OWNER, post=fake)


class Offline(Providers):
    def __init__(self, profile_text='[watchlists]\nsemis = ["MU"]\n'):
        self.profile_text = profile_text

    def profile(self):
        return parse(self.profile_text)


@pytest.fixture
def bot(channel, tmp_path, monkeypatch):
    monkeypatch.setenv("SOBERBULL_STORE", str(tmp_path / "bot.sqlite"))
    log: list[str] = []
    b = telegram_bot.Bot(channel, Offline(), clock=lambda: NOW, log=log.append)
    b.messages = log
    return b


def test_chunks_split_at_line_breaks_and_never_exceed_the_limit():
    text = "\n".join(f"line {i} " + "x" * 90 for i in range(200))
    parts = chunks(text, size=500, limit=100)
    assert all(len(p) <= 500 for p in parts) and "\n".join(parts) == text
    assert chunks("short") == ["short"] and chunks("") == []  # Telegram refuses empty messages
    huge = chunks("y" * (MAX_MESSAGE * 2 + 10), limit=10)
    assert [len(p) for p in huge] == [MAX_MESSAGE, MAX_MESSAGE, 10]
    capped = chunks("\n".join("z" * 3000 for _ in range(10)))
    assert len(capped) == 4 and capped[-1].endswith("(shortened)")


def test_a_bad_token_or_chat_id_is_refused_before_any_request(fake):
    for bad in ("", "abc", "123:short", "123456789:" + "a" * 30 + "/../x"):
        with pytest.raises(ConnectorError):
            TelegramChannel(bad, OWNER, post=fake)
    for bad in ("-100123", "me", "12 34"):
        with pytest.raises(ConnectorError, match="numeric"):
            TelegramChannel(TOKEN, bad, post=fake)
    assert fake.calls == []


def test_the_token_never_shows_up_in_errors_or_in_the_repr(fake, channel):
    assert TOKEN not in repr(channel)
    fake.fail = httpx.ConnectError(f"cannot reach https://api.telegram.org/bot{TOKEN}/getMe")
    with pytest.raises(ConnectorError) as err:
        channel.me()
    assert TOKEN not in str(err.value) and "network error (ConnectError)" in str(err.value)
    assert err.value.__cause__ is None and err.value.__suppress_context__
    fake.fail = None
    fake.reply = (401, {"ok": False, "description": "Unauthorized"})
    with pytest.raises(ConnectorError, match="HTTP 401 Unauthorized"):
        channel.me()
    fake.reply = (
        429,
        {"ok": False, "description": "Too Many Requests", "parameters": {"retry_after": 7}},
    )
    with pytest.raises(ConnectorError, match="retry after 7 s"):
        channel.me()


def test_messages_go_out_as_plain_text_to_the_owner_without_link_previews(fake, channel):
    assert channel.send("hello <b>world</b> https://x.test") == 1
    ((method, payload),) = fake.calls
    assert method == "sendMessage" and payload["chat_id"] == OWNER
    assert payload["text"] == "hello <b>world</b> https://x.test" and "parse_mode" not in payload
    assert payload["link_preview_options"] == {"is_disabled": True}
    no_owner = TelegramChannel(TOKEN, None, post=fake)
    with pytest.raises(ConnectorError, match="TELEGRAM_CHAT_ID"):
        no_owner.send("x")


def test_only_the_owners_private_chat_is_answered_and_the_rest_is_counted(bot):
    assert "/brief" in bot.reply_to(update("/help"))
    assert bot.reply_to(update("/help", uid=999, chat=999)) is None
    assert bot.reply_to(update("/help", uid=999, chat=OWNER)) is None  # a stranger in the chat
    assert bot.reply_to(update("/help", chat=-1001, kind="group")) is None
    assert bot.reply_to(update("/help", chat=-1001, kind="supergroup", uid=OWNER)) is None
    assert bot.ignored == 4
    assert bot.reply_to({"update_id": 5, "edited_message": {}}) is None
    assert bot.reply_to(update("/help", age=MAX_AGE_PLUS)) is None  # an old waiting message


MAX_AGE_PLUS = telegram_bot.MAX_AGE_SECONDS + 60


def test_commands_are_matched_loosely_and_unknown_ones_get_a_hint(bot):
    assert bot.reply_to(update("/HELP@my_desk_bot")) == telegram_bot.HELP
    assert bot.reply_to(update("/start")) == telegram_bot.HELP
    assert "Unknown command" in bot.reply_to(update("/buy MU 100"))
    assert "only understand commands" in bot.reply_to(update("sell everything"))
    assert "<" not in bot.reply_to(update("<script>"))  # nothing of the text is echoed


def test_brief_and_status_read_the_store_and_say_when_there_is_none(bot, tmp_path):
    assert "Nothing collected yet" in bot.reply_to(update("/brief"))
    assert "Nothing collected yet" in bot.reply_to(update("/status"))
    now = datetime.now(UTC)
    store = Store(tmp_path / "bot.sqlite")
    run = store.start_run("prices", now.isoformat(timespec="seconds"))
    store.finish_run(run)
    store.close()
    out = bot.reply_to(update("/brief"))
    assert out.startswith("Morning picture") and "Not investment advice" in out
    assert "ok" in bot.reply_to(update("/status")) and "No schedule" in bot.reply_to(
        update("/status")
    )
    assert "Cannot do that" in bot.reply_to(update("/brief ;DROP"))


def test_poll_answers_the_owner_only_and_returns_the_next_offset(bot, fake):
    fake.pending = [
        update("/help", update_id=10),
        update("/help", uid=7, chat=7, update_id=11),
    ]
    assert bot.poll(None, wait=0) == 12
    assert fake.sent() == [telegram_bot.HELP]


def test_run_skips_what_was_waiting_before_the_start_and_survives_failures(bot, fake):
    stop = threading.Event()
    fake.pending = [update("/help", update_id=1)]  # waiting before the bot started
    real = bot.channel.updates
    state = {"n": 0}

    def updates(offset, wait=25):
        state["n"] += 1
        if state["n"] == 1:
            assert offset == -1  # asks for the newest one only, to drop the backlog
            return [update("/help", update_id=77)]
        if state["n"] == 2:
            assert offset == 78
            raise ConnectorError("telegram getUpdates: HTTP 502 Bad Gateway")
        if state["n"] == 3:
            return [update("/help", update_id=79)]
        stop.set()
        return []

    bot.channel.updates = updates
    waits: list[float] = []
    orig_wait = stop.wait
    stop.wait = lambda t=None: waits.append(t) or orig_wait(0)  # type: ignore[method-assign]
    bot.run(stop, wait=0)
    bot.channel.updates = real
    assert fake.sent() == [telegram_bot.HELP]  # the backlog was not answered, the later one was
    assert waits == [5.0] and any("HTTP 502" in m for m in bot.messages)


def test_the_brief_goes_out_after_a_scheduled_collection_and_a_failure_does_not_fail_it(
    monkeypatch,
):
    class Report:
        outcomes = [object()]

        def count(self, status):
            return {"ok": 3}.get(status, 0)

    monkeypatch.setattr(serve.collector, "collect_now", lambda providers: Report())
    ok = serve.collect_job(Offline(), lambda: "brief sent (1 message)")()
    assert ok == "3 ok, 0 failed, 0 skipped; brief sent (1 message)"

    def boom():
        raise ConnectorError("telegram sendMessage: HTTP 403 Forbidden")

    assert (
        "brief not sent (telegram sendMessage: HTTP 403 Forbidden)"
        in serve.collect_job(Offline(), boom)()
    )
    assert serve.collect_job(Offline())() == "3 ok, 0 failed, 0 skipped"


def test_the_profile_decides_whether_the_brief_is_sent():
    assert parse("").telegram.brief is False
    assert parse("[telegram]\nbrief = true\n").telegram.brief is True
    for bad in ('brief = "yes"', "other = 1"):
        with pytest.raises(ValueError):
            parse(f"[telegram]\n{bad}\n")


def test_send_brief_uses_the_store_and_reports_how_many_messages(
    channel, fake, tmp_path, monkeypatch
):
    monkeypatch.setenv("SOBERBULL_STORE", str(tmp_path / "s.sqlite"))
    assert telegram_bot.send_brief(channel, Offline()) == "brief sent (1 message)"
    assert "Nothing collected yet" in fake.sent()[0]


def test_the_cli_commands_talk_to_the_channel_and_print_no_secret(fake, monkeypatch, capsys):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", str(OWNER))
    monkeypatch.setattr("soberbull.connectors.telegram._httpx_post", fake)
    assert cli.main(["telegram", "check"]) == 0
    assert "@my_desk_bot" in capsys.readouterr().out
    assert cli.main(["telegram", "test"]) == 0 and "Sent." in capsys.readouterr().out
    fake.pending = [update("hi", uid=OWNER), update("hi", uid=555)]
    assert cli.main(["telegram", "find-id"]) == 0
    out = capsys.readouterr().out
    assert f"{OWNER}  (Me)" in out and "555" in out and TOKEN not in out
    fake.reply = (401, {"ok": False, "description": "Unauthorized"})
    assert cli.main(["telegram", "check"]) == 2
    assert TOKEN not in capsys.readouterr().err


def test_the_cli_asks_for_the_token_first(monkeypatch, capsys):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    assert cli.main(["telegram", "check"]) == 2
    assert "TELEGRAM_BOT_TOKEN" in capsys.readouterr().err


def test_the_age_limit_uses_message_time_not_arrival_time(bot):
    assert bot.reply_to(update("/help", age=int(timedelta(minutes=9).total_seconds())))
