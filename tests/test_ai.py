"""The optional assistant: providers on recorded transports, the pack, proposals and the page."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest
from starlette.testclient import TestClient

from soberbull import demo, profile
from soberbull.ai import chat as ai_chat
from soberbull.ai import context, providers, settings
from soberbull.store import Store

from .test_dashboard import BASE, ORIGIN, TOKEN, OfflineProviders, csrf_of


def transport(handler):
    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def _clean(monkeypatch, tmp_path):
    monkeypatch.setenv("SOBERBULL_ASSISTANT", str(tmp_path / "assistant.json"))
    monkeypatch.setattr(providers, "TRANSPORT", None)
    for name in providers.KEY_SETTINGS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SOBERBULL_NO_KEYRING", "1")


# ── providers ────────────────────────────────────────────────────────────────────────────────


def test_an_openai_style_answer_is_read_and_the_key_goes_in_the_header_only(monkeypatch):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "  Hello  "}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3},
            },
        )

    monkeypatch.setattr(providers, "TRANSPORT", transport(handler))
    reply = providers.chat(
        providers.Config("deepseek", "deepseek-chat"),
        "SYSTEM",
        [{"role": "user", "content": "Hi"}],
        "sk-secret",
    )
    assert reply.text == "Hello" and (reply.input_tokens, reply.output_tokens) == (12, 3)
    assert seen["url"] == "https://api.deepseek.com/chat/completions"
    assert seen["auth"] == "Bearer sk-secret" and "sk-secret" not in json.dumps(seen["body"])
    assert seen["body"]["messages"][0] == {"role": "system", "content": "SYSTEM"}


def test_an_anthropic_answer_uses_its_own_format(monkeypatch):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["key"] = str(request.url), request.headers.get("x-api-key")
        seen["version"] = request.headers.get("anthropic-version")
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "Hallo"}],
                "usage": {"input_tokens": 5, "output_tokens": 2},
            },
        )

    monkeypatch.setattr(providers, "TRANSPORT", transport(handler))
    reply = providers.chat(
        providers.Config("anthropic", "claude-sonnet-5-5"),
        "SYS",
        [{"role": "user", "content": "x"}],
        "k",
    )
    assert reply.text == "Hallo" and reply.output_tokens == 2
    assert seen["url"] == "https://api.anthropic.com/v1/messages" and seen["key"] == "k"
    assert seen["version"] and seen["body"]["system"] == "SYS" and "model" in seen["body"]


def test_errors_are_plain_and_never_contain_the_key(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "bad key sk-secret"}})

    monkeypatch.setattr(providers, "TRANSPORT", transport(handler))
    with pytest.raises(providers.AIError) as exc:
        providers.chat(
            providers.Config("openai", "m"), "s", [{"role": "user", "content": "x"}], "sk-secret"
        )
    text = str(exc.value)
    assert "key is missing or wrong" in text and "sk-secret" not in text and "<key>" in text
    with pytest.raises(providers.AIError, match="no key stored"):
        providers.chat(providers.Config("openai", "m"), "s", [], None)
    with pytest.raises(providers.AIError, match="no model"):
        providers.chat(providers.Config("openai", ""), "s", [], "k")

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    monkeypatch.setattr(providers, "TRANSPORT", transport(boom))
    with pytest.raises(providers.AIError, match="could not reach api.openai.com"):
        providers.chat(
            providers.Config("openai", "m"), "s", [{"role": "user", "content": "x"}], "k"
        )


def test_only_the_loopback_address_counts_as_this_machine():
    assert providers.Config("ollama", "m").local and providers.Config("lmstudio", "m").local
    assert not providers.Config("openai", "m").local
    assert providers.Config("custom", "m", "http://127.0.0.1:8080/v1").local
    assert not providers.Config("custom", "m", "http://192.168.1.20:8080/v1").local
    assert providers.Config("ollama", "m").preset.key_setting == ""  # no key for a local model


def test_the_choice_is_validated_and_kept_without_any_key(tmp_path):
    assert settings.config() is None
    data = settings.save("anthropic", "claude-sonnet-5-5")
    assert data == {"provider": "anthropic", "model": "claude-sonnet-5-5", "base_url": ""}
    assert settings.config() == providers.Config("anthropic", "claude-sonnet-5-5")
    for args, why in (
        (("nope", "m"), "Pick one"),
        (("openai", "bad model!"), "model name"),
        (("openai", "m", "ftp://x"), "address"),
        (("custom", "m"), "needs its address"),
    ):
        with pytest.raises(ValueError, match=why):
            settings.save(*args)
    text = (tmp_path / "assistant.json").read_text()
    assert "key" not in text.lower() or '"key' not in text


# ── proposals ────────────────────────────────────────────────────────────────────────────────


def test_proposals_are_validated_and_stripped_from_the_text():
    raw = (
        "Look at MU.\n\n```proposals\n"
        '[{"type":"add_ticker","symbol":"mu"},'
        '{"type":"draft_thesis","symbol":"NVDA","text":"Orders recover",'
        '"rules":["below:70","evil:1"]},'
        '{"type":"delete_everything","symbol":"X"},{"type":"add_ticker","symbol":"a b"}]\n```'
    )
    text, props = ai_chat.parse_proposals(raw)
    assert text == "Look at MU."
    assert [(p.kind, p.symbol) for p in props] == [("add_ticker", "MU"), ("draft_thesis", "NVDA")]
    assert props[1].rules == ("below:70",) and props[1].text == "Orders recover"
    assert ai_chat.parse_proposals("plain") == ("plain", [])
    assert ai_chat.parse_proposals("x ```proposals\nnot json\n```")[1] == []


# ── what is sent ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def demo_store(tmp_path):
    folder = tmp_path / "demo"
    demo.build(folder)
    return folder


def test_the_pack_holds_only_the_chosen_sections_and_no_amounts_by_default(demo_store):
    prof = profile.parse((demo_store / "config.toml").read_text())
    st = Store(demo_store / "store.sqlite")
    try:
        now = datetime.now(UTC)
        bare = context.build(st, prof, now, set())
        assert [t for t, _ in bare.sections] == ["About this data"]
        pack = context.build(st, prof, now, {"watchlist", "theses", "portfolio"}, False, "acme")
        titles = [t for t, _ in pack.sections]
        assert titles == [
            "About this data", "Watchlist and what changed", "Your theses, tripwires and notes",
            "Your portfolio (weights and percentages)",
        ]  # fmt: skip
        assert (
            "ACMEX" in pack.text
            and "the user wrote:" in pack.text
            and "% of the invested" in pack.text
        )
        assert "shares at cost" not in pack.text  # amounts stay home unless asked for
        exact = context.build(st, prof, now, {"portfolio"}, True)
        assert "shares at cost" in exact.text
        assert (
            "api" not in pack.text.lower().replace("capital", "") or "key" not in pack.text.lower()
        )
        assert pack.tokens == pack.chars // 4 and pack.chars > 500
    finally:
        st.close()


def test_matching_headlines_are_found_by_words_without_any_model(demo_store):
    st = Store(demo_store / "store.sqlite")
    try:
        found = context.retrieve(st, "why did Acme guidance fall?")
        assert found and any("guidance" in line.lower() for line in found)
        assert context.retrieve(st, "the and of") == []
        assert (
            "guidance"
            in context.build(
                st,
                profile.parse((demo_store / "config.toml").read_text()),
                None,
                {"logs"},
                False,
                "guidance",
            ).text.lower()
        )
    finally:
        st.close()


# ── the page ─────────────────────────────────────────────────────────────────────────────────


def make_client(tmp_path, monkeypatch, demo_store):
    from soberbull.dashboard import create_app

    monkeypatch.setenv("SOBERBULL_UI", str(tmp_path / "ui.json"))
    monkeypatch.setenv("SOBERBULL_STORE", str(demo_store / "store.sqlite"))
    prov = OfflineProviders(tmp_path)
    prov.profile_text = (demo_store / "config.toml").read_text()
    c = TestClient(create_app(TOKEN, 8765, prov), base_url=BASE, follow_redirects=False)
    assert c.get(f"/?token={TOKEN}").status_code == 303
    return c


def test_the_page_says_off_until_a_provider_is_chosen_and_where_questions_go(
    tmp_path, monkeypatch, demo_store
):
    c = make_client(tmp_path, monkeypatch, demo_store)
    page = c.get("/assistant").text
    assert (
        "The assistant is off until you choose a provider" in page
        and "Preview what would be sent" in page
    )
    settings.save("openai", "some-model")
    page = c.get("/assistant").text
    assert (
        "Not local anymore." in page
        and "api.openai.com" in page
        and "No key stored for ChatGPT" in page
    )
    settings.save("ollama", "llama3")
    page = c.get("/assistant").text
    assert "On this machine." in page and "stay on this computer" in page


def test_a_question_is_answered_stored_and_proposals_become_buttons(
    tmp_path, monkeypatch, demo_store
):
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    settings.save("deepseek", "deepseek-chat")
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent["body"] = json.loads(request.content)
        answer = (
            "ACMEX needs a look: it fell 5.2%.\n\n```proposals\n"
            '[{"type":"add_ticker","symbol":"NVDA"}]\n```'
        )
        return httpx.Response(200, json={"choices": [{"message": {"content": answer}}]})

    monkeypatch.setattr(providers, "TRANSPORT", transport(handler))
    c = make_client(tmp_path, monkeypatch, demo_store)
    token = csrf_of(c)
    r = c.post(
        "/assistant/ask",
        data={"q": "What needs my attention?", "s": ["watchlist", "ledger"], "csrf": token},
        headers=ORIGIN,
    )
    assert r.status_code == 303 and r.headers["location"].startswith("/assistant")
    system = sent["body"]["messages"][0]["content"]
    assert "Watchlist and what changed" in system and "Ledger of looks" in system
    assert "Your theses" not in system and "sk-test" not in system  # unchosen sections stay home
    assert sent["body"]["messages"][-1] == {"role": "user", "content": "What needs my attention?"}
    page = c.get("/assistant").text
    assert "ACMEX needs a look" in page and "written by an AI" in page
    assert "```" not in page and 'name="symbol" value="NVDA"' in page and "Add ticker" in page
    assert 'name="s" value="watchlist" checked' in page and 'value="theses" checked' not in page
    # a second question carries the first one as history
    c.post(
        "/assistant/ask", data={"q": "and more?", "s": ["watchlist"], "csrf": token}, headers=ORIGIN
    )
    roles = [m["role"] for m in sent["body"]["messages"]]
    assert roles == ["system", "user", "assistant", "user"]
    c.post("/assistant/new", data={"csrf": token}, headers=ORIGIN)
    assert "Nothing asked yet" in c.get("/assistant").text


def test_the_preview_shows_exactly_the_text_and_asking_fails_plainly(
    tmp_path, monkeypatch, demo_store
):
    monkeypatch.setenv("SOBERBULL_DEMO", "0")
    settings.save("openai", "m")
    c = make_client(tmp_path, monkeypatch, demo_store)
    page = c.get("/assistant?preview=1&s=watchlist&s=theses&q=hello").text
    assert "What would be sent" in page and "would be sent to ChatGPT (OpenAI)" in page
    assert "Watchlist and what changed" in page and "Your portfolio" in page  # the checkbox label
    assert "the user wrote:" in page and "No key and no file path is part of it." in page
    token = csrf_of(c)
    r = c.post("/assistant/ask", data={"q": "hi", "s": "watchlist", "csrf": token}, headers=ORIGIN)
    assert r.status_code == 502 and "no key stored for ChatGPT (OpenAI)" in r.text
    r = c.post(
        "/assistant/settings",
        data={"provider": "nope", "model": "m", "csrf": token},
        headers=ORIGIN,
    )
    assert r.status_code == 400 and "Pick one" in r.text
    r = c.post("/assistant/ask", data={"q": "hi", "csrf": "bad"}, headers=ORIGIN)
    assert r.status_code == 403


def test_demo_mode_never_calls_a_provider(tmp_path, monkeypatch, demo_store):
    monkeypatch.setenv("SOBERBULL_DEMO", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    settings.save("openai", "m")

    def handler(request: httpx.Request) -> httpx.Response:  # pragma: no cover
        raise AssertionError("a provider was called in demo mode")

    monkeypatch.setattr(providers, "TRANSPORT", transport(handler))
    c = make_client(tmp_path, monkeypatch, demo_store)
    r = c.post(
        "/assistant/ask", data={"q": "hi", "s": "watchlist", "csrf": csrf_of(c)}, headers=ORIGIN
    )
    assert r.status_code == 400 and "switched off" in r.text
    assert "Preview what would be sent" in c.get("/assistant").text


def test_a_draft_thesis_opens_in_the_journal_prefilled_and_labelled(
    tmp_path, monkeypatch, demo_store
):
    c = make_client(tmp_path, monkeypatch, demo_store)
    page = c.get("/journal?draft=1&symbol=nvda&text=Orders+recover&rules=below%3A70").text
    assert (
        'value="NVDA"' in page
        and "Orders recover</textarea>" in page
        and "below:70</textarea>" in page
    )
    assert "draft suggested by the assistant" in page
    plain = c.get("/journal?symbol=NVDA&text=x").text
    assert "draft suggested by the assistant" not in plain and 'value="NVDA"' not in plain


def test_ai_keys_can_be_stored_on_setup_and_say_they_leave_the_machine(
    tmp_path, monkeypatch, demo_store
):
    c = make_client(tmp_path, monkeypatch, demo_store)
    page = c.get("/setup").text
    assert 'id="key-ANTHROPIC_API_KEY"' in page and "Claude key (Anthropic)" in page
    assert "hosted, so your questions leave this machine" in page
