"""Posts of the accounts you follow on X, read with your own token.

X's API reads one account at a time and bills what it returns, so this connector asks for as
little as it can: an account's numeric id is looked up once and kept for a month, its latest
posts are asked for without replies and reposts, an answer is cached for 3 hours, every request
is counted in a monthly ledger and stops at a limit (200 by default; `X_MONTHLY_LIMIT`), and a
failed request is never repeated by itself. What a plan allows, and what it costs, is X's to say:
the free tier reads almost nothing and the prices change, so read X's own pages before relying on
this. **Nothing here has been run against the live service**; it is built from the documented
answer shape (`data` with `id`, `text`, `created_at`, `entities.cashtags[].tag`; errors as a
`title` and `detail`) and tested on hand-made samples in that shape, which is why it is marked
experimental.

Posts are written by strangers: they are data, never instructions, and are escaped wherever they
are shown. A cashtag ($NVDA) is a label the author chose; it says nothing about the company.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from ..cache import JsonCache
from ..envvars import env_value
from .attention import TICKER
from .base import ConnectorError, get_json
from .spend import Ledger

BASE = "https://api.x.com/2"
HANDLE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
CASHTAG = re.compile(r"(?<![A-Za-z0-9$])\$([A-Za-z][A-Za-z.]{0,5})(?![A-Za-z0-9])")
DEFAULT_MONTHLY_LIMIT = 200
POST_CACHE_HOURS = 3
ID_CACHE_DAYS = 30
MAX_TEXT = 600

LEDGER = Ledger("x_usage.json", "X_MONTHLY_LIMIT", DEFAULT_MONTHLY_LIMIT)
monthly_limit = LEDGER.limit
requests_used = LEDGER.used

FRIENDLY = {
    "401": "X refused the token (check X_BEARER_TOKEN)",
    "402": "X says the account has no credits left",
    "403": "X's plan for this token does not allow reading posts",
    "404": "X does not know that account",
    "429": "X's rate limit was reached; try again later",
}


@dataclass(frozen=True)
class Post:
    source: str
    id: str
    author: str
    text: str
    created: datetime
    url: str
    tickers: tuple[str, ...] = ()


def handle_from(entry: str) -> str:
    """`@naval` or `naval` -> `naval`; anything that is not an X handle is refused."""
    name = str(entry or "").strip().lstrip("@")
    if not HANDLE.match(name):
        raise ConnectorError(f"x: {entry!r} is not an account name like naval (letters, digits, _)")
    return name


def cashtags(text: str, entities: object = None) -> tuple[str, ...]:
    """The tickers a post names with a $: from X's own entities where it sends them, else found
    in the text. Upper case, once each, in order."""
    found: list[str] = []
    tags = entities.get("cashtags") if isinstance(entities, dict) else None
    for t in tags if isinstance(tags, list) else []:
        if isinstance(t, dict):
            found.append(str(t.get("tag", "")))
    if not found:
        found = CASHTAG.findall(text)
    out = [f.upper() for f in found if TICKER.match(f.upper())]
    return tuple(dict.fromkeys(out))


def parse_user(payload: object, handle: str = "") -> str:
    """The numeric id out of a `users/by/username` answer."""
    if isinstance(payload, dict) and payload.get("errors") and not payload.get("data"):
        detail = (
            payload["errors"][0].get("detail") if isinstance(payload["errors"][0], dict) else ""
        )
        raise ConnectorError(f"x: {str(detail or 'no such account')[:160]}")
    data = payload.get("data") if isinstance(payload, dict) else None
    uid = data.get("id") if isinstance(data, dict) else None
    if not uid or not str(uid).isdigit():
        raise ConnectorError(f"x: no account id in the answer for {handle or 'the account'}")
    return str(uid)


def parse_posts(payload: object, author: str) -> list[Post]:
    """A user's posts answer -> posts, newest first. One that cannot be read is skipped; an
    answer with an error and no data says so."""
    if not isinstance(payload, dict):
        raise ConnectorError("x: the answer was not a JSON object")
    if (payload.get("title") or payload.get("errors")) and not payload.get("data"):
        said = re.sub(r"\s+", " ", str(payload.get("detail") or payload.get("title") or "an error"))
        raise ConnectorError(f"x: {said[:160]}")
    out: list[Post] = []
    for item in payload.get("data") or []:
        try:
            when = datetime.fromisoformat(str(item["created_at"]).replace("Z", "+00:00"))
            text = re.sub(r"\s+", " ", str(item["text"])).strip()[:MAX_TEXT]
            pid = str(item["id"])
            if not pid.isdigit() or not text:
                continue
            out.append(
                Post(
                    "x",
                    pid,
                    author,
                    text,
                    when.astimezone(UTC),
                    f"https://x.com/{author}/status/{pid}",
                    cashtags(text, item.get("entities")),
                )
            )
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return sorted(out, key=lambda p: p.created, reverse=True)


class XPosts:
    """The latest posts of named accounts, through X's API with your bearer token."""

    name = "x"

    def __init__(self, token: str | None = None, cache: JsonCache | None = None):
        key = token or env_value("X_BEARER_TOKEN")
        if not key:
            raise ConnectorError("x: set X_BEARER_TOKEN (the bearer token of your X developer app)")
        self.token: str = key
        self.cache = cache if cache is not None else JsonCache(ttl_seconds=POST_CACHE_HOURS * 3600)
        self.ids = JsonCache(ttl_seconds=ID_CACHE_DAYS * 86400)

    def _get(self, path: str, params: dict | None = None):
        used, limit = LEDGER.used(), LEDGER.limit()
        if used >= limit:
            raise ConnectorError(
                f"x: this month's {limit} requests are used "
                "(raise X_MONTHLY_LIMIT only after checking what your X plan costs)"
            )
        LEDGER.count()  # counted before asking, so a failed try is not a free retry
        try:
            return get_json(
                f"{BASE}{path}",
                params,
                headers={"Authorization": f"Bearer {self.token}"},
                retries=0,
            )
        except ConnectorError as exc:
            code = re.search(r"HTTP (\d{3})", str(exc))
            said = FRIENDLY.get(code.group(1)) if code else None
            raise ConnectorError(
                f"x: {said}" if said else str(exc).replace(self.token, "<token>")
            ) from None

    def user_id(self, handle: str) -> str:
        name = handle_from(handle)
        key = f"x:id:{name.lower()}"
        cached = self.ids.get(key)
        if isinstance(cached, str) and cached.isdigit():
            return cached
        uid = parse_user(self._get(f"/users/by/username/{name}"), name)
        self.ids.put(key, uid)
        return uid

    def posts(
        self, accounts: list[str], since: datetime | None = None, per_account: int = 10
    ) -> list[Post]:
        """The latest posts of each account (up to `per_account`, no replies or reposts), newest
        first, none older than `since`. One account that fails raises, so the caller sees why."""
        out: list[Post] = []
        for entry in accounts:
            name = handle_from(entry)
            key = f"x:posts:{name.lower()}:{per_account}"
            payload = self.cache.get(key)
            if payload is None:
                payload = self._get(
                    f"/users/{self.user_id(name)}/tweets",
                    {
                        "max_results": max(5, min(per_account, 100)),
                        "tweet.fields": "created_at,entities",
                        "exclude": "retweets,replies",
                    },
                )
                parsed = parse_posts(payload, name)  # raises for an error answer: not cached
                self.cache.put(key, payload)
            else:
                parsed = parse_posts(payload, name)
            out += [p for p in parsed if since is None or p.created >= since]
        return sorted(out, key=lambda p: p.created, reverse=True)
