"""Chat with a language model: two wire formats cover the providers.

Most providers speak the OpenAI chat format (OpenAI, Google Gemini's compatible endpoint, xAI Grok,
DeepSeek, Hugging Face's router, Ollama, LM Studio, llama.cpp and any server you point it at);
Anthropic has its own. Nothing here stores or logs a key, and an error message never contains one.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from .. import envvars

TIMEOUT = 120.0
MAX_TOKENS = 1500
ANTHROPIC_VERSION = "2023-06-01"


class AIError(RuntimeError):
    """The assistant could not answer; the message says why in words."""


@dataclass(frozen=True)
class Preset:
    id: str
    name: str
    api: str  # "openai" or "anthropic": the wire format
    base_url: str
    key_setting: str  # the vault setting holding the key; "" when none is needed
    model_hint: str
    local: bool = False  # runs on this machine by default


PRESETS: dict[str, Preset] = {
    p.id: p
    for p in (
        Preset("anthropic", "Claude (Anthropic)", "anthropic", "https://api.anthropic.com",
               "ANTHROPIC_API_KEY", "for example claude-sonnet-5-5"),
        Preset("openai", "ChatGPT (OpenAI)", "openai", "https://api.openai.com/v1",
               "OPENAI_API_KEY", "a model id from your OpenAI account"),
        Preset("gemini", "Gemini (Google)", "openai",
               "https://generativelanguage.googleapis.com/v1beta/openai",
               "GEMINI_API_KEY", "a Gemini model id from Google AI Studio"),
        Preset("grok", "Grok (xAI)", "openai", "https://api.x.ai/v1",
               "XAI_API_KEY", "a Grok model id from your xAI account"),
        Preset("deepseek", "DeepSeek", "openai", "https://api.deepseek.com",
               "DEEPSEEK_API_KEY", "for example deepseek-chat"),
        Preset("huggingface", "Hugging Face", "openai", "https://router.huggingface.co/v1",
               "HF_TOKEN", "owner/model, as on the model's page"),
        Preset("ollama", "Ollama (on this machine)", "openai", "http://localhost:11434/v1",
               "", "a name from `ollama list`", True),
        Preset("lmstudio", "LM Studio (on this machine)", "openai", "http://localhost:1234/v1",
               "", "the model loaded in LM Studio", True),
        Preset("custom", "Other OpenAI-compatible server", "openai", "",
               "", "the model name your server expects"),
    )
}  # fmt: skip
KEY_SETTINGS = tuple(p.key_setting for p in PRESETS.values() if p.key_setting)


@dataclass(frozen=True)
class Config:
    provider: str
    model: str
    base_url: str = ""  # overrides the preset's address (a server of your own)

    @property
    def preset(self) -> Preset:
        try:
            return PRESETS[self.provider]
        except KeyError:
            raise AIError(f"unknown provider {self.provider!r}") from None

    @property
    def url(self) -> str:
        return (self.base_url or self.preset.base_url).rstrip("/")

    @property
    def local(self) -> bool:
        return is_local(self.url)

    @property
    def host(self) -> str:
        return urlsplit(self.url).hostname or ""


def is_local(url: str) -> bool:
    """True only for this machine: a server on the loopback address. A server elsewhere on your
    network is another computer, so it counts as leaving this machine."""
    host = (urlsplit(url).hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1") or host.startswith("127.")


@dataclass
class Reply:
    text: str
    input_tokens: int | None = None
    output_tokens: int | None = None


TRANSPORT: httpx.BaseTransport | None = None  # tests put a recorded transport here


def key_for(cfg: Config) -> str | None:
    setting = cfg.preset.key_setting
    return envvars.env_value(setting) if setting else None


def _clean(text: str, key: str | None) -> str:
    if key:
        text = text.replace(key, "<key>")
    return " ".join(text.split())[:240]


def _error_words(resp: httpx.Response, key: str | None) -> str:
    detail = ""
    try:
        body = resp.json()
        err = body.get("error") if isinstance(body, dict) else None
        detail = (err.get("message") if isinstance(err, dict) else err) or body.get("message", "")
    except ValueError:
        detail = resp.text
    code = resp.status_code
    reason = {
        400: "the provider did not accept the request (check the model name)",
        401: "the key is missing or wrong",
        403: "the provider refused the key or the model",
        404: "the provider does not know that model or address",
        429: "too many requests or no credit left",
    }.get(code, "the provider had a problem; try again later" if code >= 500 else f"HTTP {code}")
    extra = f" It said: {_clean(str(detail), key)}" if detail else ""
    return f"{reason}.{extra}"


def chat(
    cfg: Config,
    system: str,
    messages: list[dict[str, str]],
    key: str | None = None,
    max_tokens: int = MAX_TOKENS,
) -> Reply:
    """One answer. `messages` are `{"role": "user" | "assistant", "content": text}`, oldest first.
    Raises AIError with a plain reason."""
    preset = cfg.preset
    if not cfg.model:
        raise AIError("no model chosen yet")
    if not cfg.url:
        raise AIError("no address chosen yet")
    if preset.key_setting and not key:
        raise AIError(f"no key stored for {preset.name}")
    try:
        with httpx.Client(timeout=TIMEOUT, transport=TRANSPORT) as client:
            if preset.api == "anthropic":
                resp = client.post(
                    f"{cfg.url}/v1/messages",
                    headers={"x-api-key": key or "", "anthropic-version": ANTHROPIC_VERSION},
                    json={
                        "model": cfg.model,
                        "max_tokens": max_tokens,
                        "system": system,
                        "messages": messages,
                    },
                )
            else:
                headers = {"Authorization": f"Bearer {key}"} if key else {}
                resp = client.post(
                    f"{cfg.url}/chat/completions",
                    headers=headers,
                    json={
                        "model": cfg.model,
                        "max_tokens": max_tokens,
                        "messages": [{"role": "system", "content": system}, *messages],
                    },
                )
    except httpx.TimeoutException:
        raise AIError(f"{cfg.host or 'the provider'} did not answer in time") from None
    except httpx.HTTPError as exc:
        raise AIError(
            f"could not reach {cfg.host or 'the provider'}: {_clean(type(exc).__name__, key)}"
        ) from None
    if resp.status_code >= 400:
        raise AIError(_error_words(resp, key))
    try:
        body = resp.json()
        if preset.api == "anthropic":
            text = "".join(b.get("text", "") for b in body["content"] if b.get("type") == "text")
            usage = body.get("usage") or {}
            return Reply(text.strip(), usage.get("input_tokens"), usage.get("output_tokens"))
        text = body["choices"][0]["message"]["content"] or ""
        usage = body.get("usage") or {}
        return Reply(text.strip(), usage.get("prompt_tokens"), usage.get("completion_tokens"))
    except (KeyError, IndexError, TypeError, ValueError):
        raise AIError("the answer did not have the expected shape") from None
