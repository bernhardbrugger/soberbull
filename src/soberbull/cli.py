from __future__ import annotations

import argparse
import getpass
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import (
    DISCLAIMER,
    __version__,
    ask,
    basket,
    collector,
    commands,
    daily,
    demo_sources,
    envvars,
    hypotheses,
    ideas,
    industry_news,
    industry_setup,
    journal,
    keystore,
    morning,
    onboard,
    outlook,
    peers,
    profile,
    registry,
    scheduler,
    today,
    voices,
)
from . import (
    demo as demo_mod,
)
from . import scan as scan_mod
from .ai import hypotheses as ai_hypotheses
from .ai import outlook as ai_outlook
from .ai import settings
from .ai.providers import AIError
from .analytics import hypothesis as hyp
from .checks import check_symbol
from .connectors import ConnectorError, price_provider
from .explain import explain_move
from .render import format_events, format_markets, format_series
from .store import Store, default_path


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="soberbull", description=DISCLAIMER)
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--config", help="profile file (default: ~/.soberbull/config.toml)")
    sub = p.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser(
        "explain-move",
        help="what do the data say about a move on one day?",
        description="Settings you leave out come from your profile "
        "(`soberbull config show SYMBOL` shows them and where they come from).",
    )
    e.add_argument("symbol")
    e.add_argument("--date", help="YYYY-MM-DD (default: last bar)")
    e.add_argument(
        "--provider",
        choices=[s.id for s in registry.specs("prices")] + ["csv"],
        help="price source (see `soberbull connectors`)",
    )
    e.add_argument("--csv-dir")
    e.add_argument("--benchmark")
    e.add_argument("--peers", help="comma separated symbols (at most 4)")
    e.add_argument("--query", help="search text for news (default: the symbol)")
    e.add_argument(
        "--news",
        choices=[s.id for s in registry.specs("news")] + ["none"],
        help="news source (see `soberbull connectors`)",
    )
    e.add_argument("--no-news", action="store_true", help="same as --news none")
    e.add_argument(
        "--filings", action=argparse.BooleanOptionalAction, help="SEC EDGAR filings (US tickers)"
    )
    e.add_argument("--json", action="store_true")
    e.add_argument(
        "--store",
        nargs="?",
        const=str(default_path()),
        help="remember what was fetched, with first-seen times "
        "(default path: ~/.soberbull/store.sqlite)",
    )
    e.add_argument(
        "--no-store", action="store_true", help="do not remember, even if the profile says so"
    )

    cfg = sub.add_parser("config", help="your profile: watchlists and defaults per symbol")
    cs = cfg.add_subparsers(dest="config_cmd", required=True)
    cs.add_parser("path", help="where the profile file is")
    cs.add_parser("init", help="write a commented starter profile")
    cs.add_parser("validate", help="check the profile and list every problem")
    show = cs.add_parser(
        "show", help="the profile, or the settings for one symbol and their origin"
    )
    show.add_argument("symbol", nargs="?")
    add = cs.add_parser("add-symbol", help="append a [symbols.X] block (never rewrites the file)")
    add.add_argument("symbol")
    add.add_argument("--provider", choices=[s.id for s in registry.specs("prices")])
    add.add_argument("--benchmark")
    add.add_argument("--peers", help="comma separated symbols (at most 4)")
    add.add_argument("--news", choices=[s.id for s in registry.specs("news")] + ["none"])
    add.add_argument("--filings", action=argparse.BooleanOptionalAction)
    add.add_argument("--query")
    pos = cs.add_parser(
        "add-position", help="add a holding to [portfolio.positions] (never rewrites the file)"
    )
    pos.add_argument("symbol")
    pos.add_argument("shares", type=float)
    pos.add_argument("--cost", type=float, help="average price paid per share (for gains)")
    tick = cs.add_parser(
        "add-ticker",
        help="set a ticker up completely (settings, watchlist, optional position) and fetch "
        "its prices, news, filings and insider trades",
    )
    tick.add_argument("symbols", nargs="+", help="one or more symbols, e.g. MU NVDA BTCUSDT")
    tick.add_argument("--shares", type=float, help="shares held (single symbol only)")
    tick.add_argument("--cost", type=float, help="average price paid per share (for gains)")
    tick.add_argument("--watchlist", default="portfolio", help="watchlist to put them on")
    tick.add_argument(
        "--no-fetch", action="store_true", help="only set up, do not fetch anything yet"
    )

    k = sub.add_parser(
        "keys", help="API keys and contact settings in your operating system's vault"
    )
    ks = k.add_subparsers(dest="keys_cmd", required=True)
    ks.add_parser("status", help="where each needed setting is found (never shows values)")
    kset = ks.add_parser("set", help="store one value in the vault (typed hidden)")
    kset.add_argument("name")
    kset.add_argument("--stdin", action="store_true", help="read one line from stdin instead")
    kimp = ks.add_parser("import-env", help="copy plain-text settings (environment) into the vault")
    kimp.add_argument("names", nargs="*")
    kimp.add_argument("--force", action="store_true", help="overwrite a different vault value")
    krm = ks.add_parser("remove", help="delete one value from the vault")
    krm.add_argument("name")

    ev = sub.add_parser("events", help="earthquakes, storms, wildfires: what happened where")
    ev.add_argument("--source", choices=[s.id for s in registry.specs("events")], default="usgs")
    ev.add_argument("--days", type=int, default=7, help="look back this many days (1-60)")
    ev.add_argument("--min-magnitude", type=float)
    ev.add_argument("--limit", type=int, default=20)
    ev.add_argument("--json", action="store_true")
    ma = sub.add_parser(
        "macro",
        help="a time series: EXR/D.USD.EUR.SP00.A (ECB), nyfed:SOFR, treasury:10Y-2Y, fng:crypto, "
        "wikipedia:Micron_Technology",
    )
    ma.add_argument("series")
    ma.add_argument(
        "--source",
        choices=[s.id for s in registry.specs("macro")],
        help="source, when the series id has no 'source:' prefix (default: ecb)",
    )
    ma.add_argument("--last", type=int, default=10, help="show the latest N observations")
    ma.add_argument("--json", action="store_true")
    dem = sub.add_parser(
        "demo",
        help="try the dashboard with invented data: no key, none of your own data is touched",
    )
    dem.add_argument("--port", type=int, default=8765)
    dem.add_argument("--no-open", action="store_true", help="do not open the browser")
    dem.add_argument("--dir", help="where to put the demo data (default: ~/.soberbull/demo)")
    dem.add_argument("--no-serve", action="store_true", help="only create the demo data")
    dash = sub.add_parser("dashboard", help="the local dashboard (this machine only)")
    dash.add_argument("--port", type=int, default=8765)
    dash.add_argument("--no-open", action="store_true", help="do not open the browser")
    srv = sub.add_parser(
        "serve", help="the dashboard plus a built-in schedule that collects, on any system"
    )
    srv.add_argument("--port", type=int, default=8765)
    srv.add_argument("--no-open", action="store_true", help="do not open the browser")
    srv.add_argument("--at", help="collect every day at HH:MM local time (default: [collect] at)")
    srv.add_argument("--weekdays", action="store_true", help="Monday to Friday only")
    srv.add_argument("--no-schedule", action="store_true", help="no built-in schedule")
    srv.add_argument("--no-telegram", action="store_true", help="do not start the Telegram bot")
    tg = sub.add_parser("telegram", help="your private Telegram bot (read-only, answers you only)")
    tgs = tg.add_subparsers(dest="telegram_cmd", required=True)
    tgs.add_parser("check", help="is the token valid, is your chat id set (sends nothing)")
    tgs.add_parser("find-id", help="show who wrote to the bot, to find your own numeric id")
    tgs.add_parser("test", help="send one short test message to your chat")
    tgs.add_parser("send-brief", help="send the morning picture to your chat now")
    tgs.add_parser("run", help="answer your chat until you press Ctrl+C (without the dashboard)")
    co = sub.add_parser(
        "collect", help="fetch your watchlist's data into the local store (what the schedule runs)"
    )
    co.add_argument("--symbols", help="comma separated symbols (default: from your profile)")
    co.add_argument("--list", dest="lists", help="comma separated watchlist names")
    co.add_argument("--what", help="comma separated kinds: " + ", ".join(collector.KINDS))
    co.add_argument("--dry-run", action="store_true", help="show what would be fetched")
    co.add_argument("--json", action="store_true")
    br = sub.add_parser("brief", help="the morning picture from the local store (no requests)")
    br.add_argument("--symbols", help="comma separated symbols (default: your whole profile)")
    br.add_argument("--z", type=float, default=morning.ALERT_Z, help="large-move threshold")
    br.add_argument("--store", default=str(default_path()))
    br.add_argument("--json", action="store_true")
    aq = sub.add_parser(
        "ask", help="ask your desk a question in plain words (stored data only, no AI, no request)"
    )
    aq.add_argument("question", nargs="+", help='e.g. "what changed since yesterday?"')
    aq.add_argument("--store", default=str(default_path()))
    td = sub.add_parser(
        "today", help="the morning look: how your portfolio moved, why, what is coming up"
    )
    td.add_argument("--store", default=str(default_path()))
    pe = sub.add_parser(
        "peers", help="similar companies of a stock: propose them (SEC industry) or set them"
    )
    pe.add_argument("symbol")
    pe.add_argument("--set", dest="chosen", help="comma separated symbols (at most 4) to use")
    pe.add_argument("--store", default=str(default_path()))
    ide = sub.add_parser(
        "ideas", help="names you do not follow, by seven fixed checks, and how past ideas did"
    )
    ide.add_argument("--store", default=str(default_path()))
    hy = sub.add_parser(
        "hypotheses", help="your guesses, tested on the past and on every day after you wrote them"
    )
    hy.add_argument("--add", nargs=2, metavar=("SYMBOL", "EVENT"), help="write a guess down")
    hy.add_argument("--events", action="store_true", help="list the events a guess can start with")
    hy.add_argument("--x", help="with --add: the size, level or multiple")
    hy.add_argument("--n", help="with --add: the number of days")
    hy.add_argument("--expect", choices=hyp.EXPECT, default="better")
    hy.add_argument("--days", default="5", help="trading days afterwards (default: 5)")
    hy.add_argument("--against", choices=hyp.AGAINST, default="usual")
    hy.add_argument("--say", metavar="TEXT", help="your guess in your own words (asks your AI)")
    hy.add_argument("--suggest", action="store_true", help="let your AI propose three guesses")
    hy.add_argument("--test", action="store_true", help="with --say or --suggest: test them too")
    hy.add_argument("--away", type=int, metavar="ID", help="put a guess away (it stays counted)")
    hy.add_argument("--store", default=str(default_path()))
    nx = sub.add_parser(
        "next", help="what followed days like a stock's last one, and an AI's reading of the news"
    )
    nx.add_argument("symbol", nargs="?", help="leave out to see how all readings turned out")
    nx.add_argument("--ask", action="store_true", help="ask your AI (one request, once per day)")
    nx.add_argument("--store", default=str(default_path()))
    vo = sub.add_parser(
        "voices", help="what others said or traded in your stocks, and how often they were right"
    )
    vo.add_argument("symbol", nargs="?", help="only this stock")
    vo.add_argument("--store", default=str(default_path()))
    ind = sub.add_parser(
        "industries", help="news of whole industries: which themes last, how much you hold of it"
    )
    ind.add_argument(
        "--find", action="store_true", help="propose the industries of your stocks (SEC)"
    )
    ind.add_argument("--add", metavar="NAME", help="follow an industry, or change it")
    ind.add_argument("--query", help="with --add: the text to search the news for")
    ind.add_argument("--symbols", help="with --add: comma separated stocks it concerns")
    ind.add_argument("--remove", metavar="NAME", help="stop following an industry")
    ind.add_argument("--store", default=str(default_path()))
    mk = sub.add_parser(
        "markets",
        help="prediction markets: search Polymarket by words, or list a Kalshi series (KXFED)",
    )
    mk.add_argument("query")
    mk.add_argument(
        "--source", choices=[s.id for s in registry.specs("markets")], default="polymarket"
    )
    mk.add_argument("--limit", type=int, default=8)
    ck = sub.add_parser(
        "checks", help="descriptive checks on a symbol from the local store (no requests)"
    )
    ck.add_argument("symbol")
    ck.add_argument("--store", default=str(default_path()))
    po = sub.add_parser(
        "portfolio", help="your holdings: value, weights, risk, gains against cost (local store)"
    )
    po.add_argument("--store", default=str(default_path()))
    stu = sub.add_parser(
        "study",
        help="return beyond the market after past insider purchases or filings (local store)",
    )
    stu.add_argument("symbol")
    stu.add_argument("what", choices=commands.STUDY_KINDS)
    stu.add_argument("--match", help="filings only: the title must contain this text, e.g. 8-K")
    stu.add_argument("--store", default=str(default_path()))
    th = sub.add_parser(
        "thesis",
        help="write down why you hold a symbol and what would make you look again (local)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=journal.RULE_HELP,
    )
    ths = th.add_subparsers(dest="thesis_cmd", required=True)
    tadd = ths.add_parser("add", help="write a thesis (it is never edited, only noted or closed)")
    tadd.add_argument("symbol")
    tadd.add_argument("text", help="why you hold or watch it, in your own words")
    tadd.add_argument(
        "--entry", type=float, help="your entry price (default: your position's cost)"
    )
    tadd.add_argument("--review", metavar="YYYY-MM-DD", help="when to look at it again")
    tadd.add_argument("--rule", action="append", default=[], metavar="KIND:VALUE")
    tlist = ths.add_parser("list", help="your theses with their tripwires and what happened since")
    tlist.add_argument("which", nargs="?", choices=("open", "closed", "all"), default="open")
    tshow = ths.add_parser("show", help="one thesis by id, or the theses of a symbol")
    tshow.add_argument("ref", help="an id such as 3, or a symbol such as MU")
    tnote = ths.add_parser(
        "note", help="add a dated note to a thesis (the thesis stays as written)"
    )
    tnote.add_argument("id", type=int)
    tnote.add_argument("text")
    tclose = ths.add_parser("close", help="close a thesis and score it against its benchmark")
    tclose.add_argument("id", type=int)
    tclose.add_argument("--exit", type=float, help="the price you sold at (default: last close)")
    tclose.add_argument("--outcome", default="", help="what happened and what you learned")
    for p_ in (tadd, tlist, tshow, tnote, tclose):
        p_.add_argument("--store", default=str(default_path()))
    sc = sub.add_parser(
        "scan",
        help="insider buying across the whole US market (Form 4 from the EDGAR daily index)",
    )
    sc.add_argument(
        "what", nargs="?", default="cluster-buy", choices=[*scan_mod.PRESETS, "sync", "status"],
        help="a filter to run on what was read, `sync` to read more filings, or `status`",
    )  # fmt: skip
    sc.add_argument("--days", type=int, default=scan_mod.SYNC_DAYS, help="sync: business days back")
    sc.add_argument(
        "--max-filings", type=int, default=scan_mod.SYNC_MAX, help="sync: filings to read"
    )
    sc.add_argument("--min-insiders", type=int, help="exploratory: change the preset's number")
    sc.add_argument("--window", type=int, help="exploratory: days to look back")
    sc.add_argument("--min-value", type=float, help="exploratory: total value in dollars")
    sc.add_argument("--store", default=str(default_path()))
    led = sub.add_parser(
        "ledger", help="every study you looked at and how many pass by chance alone (local)"
    )
    led.add_argument("--days", type=int, default=journal.LEDGER_DAYS)
    led.add_argument("--store", default=str(default_path()))
    ins = sub.add_parser(
        "insiders", help="insider trades from SEC Form 4, from the local store (no requests)"
    )
    ins.add_argument("symbol")
    ins.add_argument("--days", type=int, default=90)
    ins.add_argument(
        "--all", action="store_true", help="include awards, tax withholding, exercises"
    )
    ins.add_argument("--store", default=str(default_path()))
    bk = sub.add_parser(
        "basket", help="everything about one stock over time: notes, thesis, analyses, insiders"
    )
    bk.add_argument("symbol")
    bk.add_argument("--note", help="add a dated note to the basket (it is never edited)")
    bk.add_argument("--store", default=str(default_path()))
    da = sub.add_parser(
        "daily", help="a yes or no a day about the next close, kept and settled by stored prices"
    )
    da.add_argument("symbol", nargs="?", help="the stock to answer for (leave out to list)")
    da.add_argument("answer", nargs="?", choices=("yes", "no"), help="will it close higher?")
    da.add_argument("--store", default=str(default_path()))
    ru = sub.add_parser("runs", help="what was collected, when, and what failed")
    ru.add_argument("--last", type=int, default=5)
    ru.add_argument("--store", default=str(default_path()))
    sc = sub.add_parser("schedule", help="run `collect` on a schedule (only when you ask for it)")
    scs = sc.add_subparsers(dest="schedule_cmd", required=True)
    for name in ("print", "install"):
        sp = scs.add_parser(
            name, help="show what would be set up" if name == "print" else "set it up"
        )
        sp.add_argument("--at", default="07:30", help="time of day, HH:MM (default 07:30)")
        sp.add_argument("--weekdays", action="store_true", help="Monday to Friday only")
        if name == "install":
            sp.add_argument("--yes", action="store_true", help="confirm that you want this")
    scs.add_parser("status", help="is a schedule set up?")
    scs.add_parser("uninstall", help="remove the schedule")
    c = sub.add_parser("connectors", help="which sources exist, which are ready, their terms")
    c.add_argument("--kind", choices=list(registry.KINDS))
    c.add_argument("--verbose", action="store_true", help="show terms and limits")
    c.add_argument("--json", action="store_true")
    i = sub.add_parser("store-info", help="what is in the local store?")
    i.add_argument("--store", default=str(default_path()))
    return p


def _spec_dict(s: registry.ConnectorSpec) -> dict:
    missing = registry.missing_settings(s)
    return {
        "id": s.id,
        "kind": s.kind,
        "title": s.title,
        "ready": not missing,
        "missing": missing,
        "needs": list(s.needs),
        "terms": s.terms,
        "limits": s.limits,
        "status": s.status,
    }


def news_provider(choice: str, off: bool):
    if off or choice == "none":
        return None
    return registry.create("news", choice)


def _split(value: str | None) -> list[str] | None:
    return None if value is None else [s.strip() for s in value.split(",") if s.strip()]


def _config(args) -> int:
    path = args.config
    cmd = args.config_cmd
    if cmd == "path":
        p = Path(path) if path else profile.default_path()
        note = "exists" if p.exists() else "does not exist yet; run `soberbull config init`"
        print(f"{p} ({note})")
    elif cmd == "init":
        print(f"Wrote {profile.init(path)}. Edit it, then run `soberbull config validate`.")
    elif cmd == "validate":
        prof = profile.load(path)
        if prof.path is None:
            print("No profile file yet. Run `soberbull config init`.")
        else:
            counts = f"{len(prof.symbols)} symbol(s), {len(prof.watchlists)} watchlist(s)"
            print(f"OK: {prof.path} ({counts})")
    elif cmd == "show":
        prof = profile.load(path)
        if args.symbol:
            print(profile.render_resolved(profile.resolve(prof, args.symbol)))
        else:
            print(profile.render(prof))
    elif cmd == "add-symbol":
        written = profile.add_symbol(
            args.symbol,
            path,
            provider=args.provider,
            benchmark=args.benchmark,
            peers=_split(args.peers),
            news=args.news,
            filings=args.filings,
            query=args.query,
        )
        print(f"Added {args.symbol.upper()} to {written}.")
    elif cmd == "add-position":
        written = profile.add_position(args.symbol, args.shares, args.cost, path)
        print(f"Added {args.symbol.upper()} to [portfolio.positions] in {written}.")
    elif cmd == "add-ticker":
        from .providers import Providers

        symbols = onboard.split_symbols(" ".join(args.symbols))
        if args.shares is not None and len(symbols) != 1:
            raise profile.ProfileError("--shares belongs to a single symbol")
        for sym in symbols:
            setup = onboard.ensure_ticker(
                sym,
                shares=args.shares,
                cost=args.cost,
                watchlist=args.watchlist,
                path=path,
            )
            print(setup.describe() + ".")
            if not args.no_fetch:
                print(onboard.collect_ticker(Providers(path), sym).describe())
    return 0


def _known_settings() -> list[str]:
    return sorted({n for spec in registry.specs() for n in spec.needs})


def _keys(args) -> int:
    cmd = args.keys_cmd
    known = _known_settings()
    if cmd == "status":
        print(f"Vault: {keystore.backend_label()}")
        for name in known:
            source = envvars.source_of(name)
            note = {
                None: "missing",
                "vault": "in the vault",
                "environment": "in the environment (plain text)",
                "user environment": "in your Windows user environment (plain text)",
            }[source]
            print(f"  {name:<24} {note}")
        if any(envvars.source_of(n) in ("environment", "user environment") for n in known):
            print("Move plain-text values into the vault with `soberbull keys import-env`.")
        return 0
    if cmd in ("set", "remove") and args.name not in known:
        raise ValueError(f"unknown setting {args.name!r} (known: {', '.join(known)})")
    if cmd == "set":
        if args.stdin:
            value = sys.stdin.readline()
        elif sys.stdin.isatty():
            value = getpass.getpass(f"{args.name} (hidden): ")
        else:
            raise ValueError("not a terminal: run this in a terminal or use --stdin")
        keystore.put(args.name, value)
        print(f"Stored {args.name} in the {keystore.backend_label()}.")
    elif cmd == "remove":
        gone = keystore.remove(args.name)
        print(
            f"Removed {args.name} from the vault." if gone else f"{args.name} was not in the vault."
        )
    elif cmd == "import-env":
        names = [n.upper() for n in args.names] or known
        for name in names:
            if name not in known:
                raise ValueError(f"unknown setting {name!r} (known: {', '.join(known)})")
        moved = 0
        for name in names:
            value, source = envvars.plaintext_value(name)
            if not value:
                print(f"  {name}: nothing to import")
                continue
            current = keystore.get(name)
            if current == value:
                print(f"  {name}: already in the vault")
            elif current and not args.force:
                print(f"  {name}: the vault holds a different value; use --force to replace it")
            else:
                keystore.put(name, value)
                moved += 1
                print(f"  {name}: imported from the {source}")
        if moved:
            print(
                "The plain-text copies are still there. Remove them yourself when you are happy, "
                "for example in PowerShell:\n"
                '  [Environment]::SetEnvironmentVariable("NAME", $null, "User")'
            )
    return 0


def _events(args) -> int:
    days = max(1, min(args.days, 60))
    until = datetime.now(UTC)
    found = registry.create("events", args.source).events(
        until - timedelta(days=days), until, limit=args.limit, min_magnitude=args.min_magnitude
    )
    if args.json:
        print(json.dumps([{**e.__dict__, "time": e.time.isoformat()} for e in found], indent=2))
    else:
        print(format_events(found, f"Events from {args.source}, last {days} days"))
    return 0


def _macro(args) -> int:
    source, name = registry.split_series(args.series)
    if args.source and ":" not in args.series:
        source = args.source
    df = registry.create("macro", source).series(name)
    if args.json:
        rows = [{"date": f"{t:%Y-%m-%d}", "value": float(v)} for t, v in df["value"].items()]
        print(json.dumps(rows[-max(1, args.last) :], indent=2))
    else:
        print(format_series(name, df, args.last, source))
    return 0


def _split_opt(value: str | None) -> list[str] | None:
    return None if not value else [x.strip() for x in value.split(",") if x.strip()]


def _collect(args) -> int:
    what = tuple(_split_opt(args.what) or collector.KINDS)
    prof = profile.load(args.config)
    targets = collector.plan(prof, _split_opt(args.symbols), _split_opt(args.lists), what)
    if args.dry_run or not targets:
        lines = [t.label for t in targets]
        print(
            json.dumps(lines, indent=2)
            if args.json
            else (
                f"Would fetch {len(lines)} target(s):\n  " + "\n  ".join(lines)
                if lines
                else "Nothing to collect. Add symbols or watchlists to your profile "
                "(soberbull config)."
            )
        )
        return 0
    from .providers import Providers

    report = collector.collect_now(
        Providers(args.config), _split_opt(args.symbols), _split_opt(args.lists), what
    )
    if args.json:
        print(
            json.dumps(
                [
                    {
                        "target": o.target.label,
                        "status": o.status,
                        "detail": o.detail,
                        "new_rows": o.new_rows,
                    }
                    for o in report.outcomes
                ],
                indent=2,
            )
        )
    else:
        print(report.render())
    return 1 if report.count("failed") and not report.count("ok") else 0


def _brief(args) -> int:
    path = Path(args.store)
    if not path.exists():
        print("Nothing collected yet. Run `soberbull collect`.")
        return 0
    prof = profile.load(args.config)
    st = Store(path)
    try:
        digest = morning.build(st, prof, alert_z=args.z, symbols=_split_opt(args.symbols))
    finally:
        st.close()
    print(json.dumps(digest.to_dict(), indent=2) if args.json else digest.render())
    return 0


def _ask(args) -> int:
    path = Path(args.store)
    prof = profile.load(args.config)
    st = Store(path) if path.exists() else None
    try:
        print(ask.answer(st, prof, " ".join(args.question)).render())
    finally:
        if st is not None:
            st.close()
    return 0


def _today(args) -> int:
    path = Path(args.store)
    prof = profile.load(args.config)
    if not path.exists():
        print("Nothing collected yet. Run `soberbull collect`.")
        return 0
    st = Store(path)
    try:
        print(today.text(today.build(st, prof)))
    finally:
        st.close()
    return 0


def _peers(args) -> int:
    sym = check_symbol(args.symbol)
    if args.chosen is not None:
        path = profile.set_peers(sym, _split(args.chosen) or [], args.config)
        print(f"Similar companies of {sym} written to {path}.")
        return 0
    prof = profile.load(args.config)
    found = None if onboard.is_crypto(sym) else registry.create("industry", "sec").industry(sym)
    st = Store(Path(args.store)) if Path(args.store).exists() else None
    try:
        print(peers.text(peers.suggest(st, prof, sym, found)))
    finally:
        if st is not None:
            st.close()
    return 0


def _ideas(args) -> int:
    st = Store(Path(args.store))
    try:
        print(ideas.text(ideas.build(st, profile.load(args.config))))
    finally:
        st.close()
    return 0


def _hypotheses(args) -> int:
    if args.events:
        print(ai_hypotheses.vocabulary())
        return 0
    prof = profile.load(args.config)
    st = Store(Path(args.store))
    try:
        if args.away is not None:
            found = st.guess_put_away(args.away)
            print(f"Guess #{args.away} {'put away' if found else 'is not on the list'}.")
            return 0 if found else 1
        rows: list[tuple[hyp.Guess, str, str]] = []
        if args.add:
            g = hyp.make(check_symbol(args.add[0]), args.add[1], args.x, args.n, args.expect,
                         args.days, args.against)  # fmt: skip
            rows = [(g, args.say or "", "you")]
        elif args.say or args.suggest:
            cfg = settings.config()
            if cfg is None:
                raise ValueError("Choose an AI provider first (dashboard, Assistant page).")
            facts = hypotheses.facts(st, prof, datetime.now(UTC))
            if args.say:
                draft = ai_hypotheses.translate(cfg, facts, args.say)
                rows = [(draft.guess, args.say, "ai")]
                print(f"Read as: {draft.guess.sentence} {draft.words}")
            else:
                kept = st.guesses() + st.guesses("away")
                done = [hypotheses.guess_of(r).sentence for r in kept]
                drafts = ai_hypotheses.suggest(cfg, facts, done)
                rows = [(d.guess, d.words, "idea") for d in drafts]
                print("\n".join(f"- {d.guess.sentence} {d.words}" for d in drafts))
            if not args.test:
                print("Nothing was tested. Add --test to write it down and test it.")
                return 0
            print()
        for g, words, author in rows:
            hypotheses.add(st, prof, g, words, author)
        print(hypotheses.text(hypotheses.build(st, prof)))
    except (AIError, ai_hypotheses.CannotTest) as exc:
        print(f"The AI could not help: {exc}", file=sys.stderr)
        return 1
    finally:
        st.close()
    return 0


def _next(args) -> int:
    prof = profile.load(args.config)
    st = Store(Path(args.store))
    now = datetime.now(UTC)
    try:
        if args.symbol is None:
            found = outlook.readings(st, prof, now)
            for r in found:
                print(f"{r.symbol}, {r.start}: " + "\n".join(outlook.reading_lines(r)) + "\n")
            print(outlook.score_words(outlook.score(found)))
            return 0
        sym = check_symbol(args.symbol)
        if args.ask:
            cfg = settings.config()
            if cfg is None:
                raise ValueError("Choose an AI provider first (dashboard, Assistant page).")
            if not ai_outlook.ask_and_keep(cfg, st, prof, sym, now):
                print("The AI already answered for this day; the first answer stands.\n")
        o = outlook.build(st, prof, sym, now)
        if o is None:
            raise ValueError(f"No prices of {sym} are stored yet. Run a collection first.")
        print(outlook.text(o, outlook.score(outlook.readings(st, prof, now))))
    except AIError as exc:
        print(f"The AI could not help: {exc}", file=sys.stderr)
        return 1
    finally:
        st.close()
    return 0


def _voices(args) -> int:
    prof = profile.load(args.config)
    sym = check_symbol(args.symbol) if args.symbol else None
    st = Store(Path(args.store))
    try:
        print(voices.text(voices.build(st, prof, symbol=sym), sym))
    finally:
        st.close()
    return 0


def _industries(args) -> int:
    if args.remove:
        path = industry_setup.remove(args.remove, args.config)
        print(f"You no longer follow {args.remove}. Written to {path}.")
        return 0
    if args.add:
        symbols = [check_symbol(s) for s in _split(args.symbols or "") or []]
        path = industry_setup.save(args.add, args.query or args.add, symbols, args.config)
        print(f"{args.add} written to {path}. Its news arrive with the next `soberbull collect`.")
        return 0
    prof = profile.load(args.config)
    if args.find:
        found = industry_setup.propose(prof, registry.create("industry", "sec"), True)
        print(industry_setup.text(found))
        return 0
    st = Store(Path(args.store))
    try:
        print(industry_news.text(industry_news.build(st, prof)))
    finally:
        st.close()
    return 0


def _markets(args) -> int:
    found = registry.create("markets", args.source).search(args.query, max(1, min(args.limit, 20)))
    print(format_markets(found, f"{args.source}: {args.query}"))
    return 0


def _insiders(args) -> int:
    path = Path(args.store)
    if not path.exists():
        print("Nothing collected yet. Run `soberbull collect`.")
        return 0
    st = Store(path)
    try:
        sym = check_symbol(args.symbol)
        print(commands.insider_text(st, sym, datetime.now(UTC), args.days, args.all))
    finally:
        st.close()
    return 0


def _basket(args) -> int:
    path = Path(args.store)
    if not path.exists() and not args.note:
        print("Nothing collected yet. Run `soberbull collect`.")
        return 0
    st = Store(path)
    try:
        sym = check_symbol(args.symbol)
        if args.note:
            try:
                kept = basket.add_note(st, sym, args.note)
            except ValueError as exc:
                print(str(exc))
                return 2
            print("Note added." if kept else "The same note is already the latest one.")
        print(basket.basket_text(st, sym, datetime.now(UTC), prof=profile.load(args.config)))
    finally:
        st.close()
    return 0


def _daily(args) -> int:
    path = Path(args.store)
    if not path.exists():
        print("Nothing collected yet. Run `soberbull collect`.")
        return 0
    prof = profile.load(args.config)
    now = datetime.now(UTC)
    st = Store(path)
    try:
        if args.symbol and args.answer:
            try:
                kept = daily.answer(st, prof, check_symbol(args.symbol), args.answer, now)
            except ValueError as exc:
                print(str(exc))
                return 2
            print(
                f"Kept: {kept.symbol} {args.answer.upper()} against {kept.day}. "
                "It cannot be changed."
            )
        elif args.symbol:
            print("Say yes or no: `soberbull daily SYMBOL yes|no`.")
            return 2
        print(daily.daily_text(st, prof, now))
    finally:
        st.close()
    return 0


def _checks(args) -> int:
    path = Path(args.store)
    if not path.exists():
        print("Nothing collected yet. Run `soberbull collect`.")
        return 0
    prof = profile.load(args.config)
    st = Store(path)
    try:
        print(commands.checks_text(st, prof, check_symbol(args.symbol), datetime.now(UTC)))
    finally:
        st.close()
    return 0


def _portfolio(args) -> int:
    path = Path(args.store)
    if not path.exists():
        print("Nothing collected yet. Run `soberbull collect`.")
        return 0
    prof = profile.load(args.config)
    st = Store(path)
    try:
        print(commands.portfolio_text(st, prof, datetime.now(UTC)))
    finally:
        st.close()
    return 0


def _study(args) -> int:
    path = Path(args.store)
    if not path.exists():
        print("Nothing collected yet. Run `soberbull collect`.")
        return 0
    prof = profile.load(args.config)
    st = Store(path)
    try:
        print(
            commands.study_text(
                st, prof, check_symbol(args.symbol), args.what, datetime.now(UTC), args.match
            )
        )
    finally:
        st.close()
    return 0


def _thesis(args) -> int:
    now = datetime.now(UTC)
    prof = profile.load(args.config)
    st = Store(args.store)  # a journal can be started before the first collection
    try:
        if args.thesis_cmd == "add":
            sym = check_symbol(args.symbol)
            entry = args.entry
            held = prof.portfolio.positions.get(sym)
            if entry is None and held is not None and held.cost:
                entry = held.cost
            tid = journal.write_thesis(st, sym, args.text, entry, args.review, args.rule, now)
            print(
                f"Thesis #{tid} written for {sym}. It stays as written; add notes with "
                f'`soberbull thesis note {tid} "..."`.'
            )
            print(journal.thesis_text(st, prof, now, str(tid)))
        elif args.thesis_cmd == "list":
            print(journal.theses_text(st, prof, now, args.which))
        elif args.thesis_cmd == "show":
            print(journal.thesis_text(st, prof, now, args.ref))
        elif args.thesis_cmd == "note":
            text = journal.clean_text(args.text, "note")
            if not st.add_thesis_note(args.id, text, journal.stamp(now)):
                raise ValueError(f"No thesis #{args.id}.")
            print(f"Note added to thesis #{args.id}.")
        elif args.thesis_cmd == "close":
            print(journal.close_thesis(st, prof, args.id, args.exit, args.outcome, now))
    finally:
        st.close()
    return 0


def _demo(args) -> int:
    folder = Path(args.dir) if args.dir else demo_mod.default_dir()
    try:
        counts = demo_mod.build(folder)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    demo_mod.use(folder)
    print(f"Demo data written to {folder} (invented companies; your own data is not touched).")
    print(
        f"  {counts['symbols']} symbols, {counts['price_observations']} price observations, "
        f"{counts['filings']} filings, {counts['insider_trades']} insider trades, "
        f"{counts['scan_trades']} market-wide trade lines, 1 thesis."
    )
    if args.no_serve:
        print("To look at it: set SOBERBULL_STORE, SOBERBULL_CONFIG and SOBERBULL_UI to the files")
        print(f"in that folder, then run `soberbull dashboard`. Delete {folder} when done.")
        return 0
    try:
        from . import dashboard
    except ImportError:
        print(
            'error: install the extra first: pip install "soberbull[dashboard]"',
            file=sys.stderr,
        )
        return 2
    dashboard.run(args.port, not args.no_open, demo_sources.DemoProviders())
    return 0


def _scan(args) -> int:
    now = datetime.now(UTC)
    path = Path(args.store)
    if args.what == "sync":
        from .providers import Providers

        connector = Providers(args.config).scan()
        with collector.collect_lock(path.with_name("collect.lock")):
            st = Store(path)
            try:
                print(scan_mod.sync(connector, st, now, args.days, args.max_filings).text())
            finally:
                st.close()
        return 0
    if not path.exists():
        print("Nothing read yet. Run `soberbull scan sync` (needs SOBERBULL_CONTACT).")
        return 0
    prof = profile.load(args.config)
    st = Store(path)
    try:
        if args.what == "status":
            print(scan_mod.status_text(st, now))
        else:
            print(
                scan_mod.scan_text(
                    st, prof, now, args.what, args.min_insiders, args.window, args.min_value
                )
            )
    finally:
        st.close()
    return 0


def _ledger(args) -> int:
    path = Path(args.store)
    if not path.exists():
        print("Nothing collected yet. Run `soberbull collect`.")
        return 0
    st = Store(path)
    try:
        print(journal.ledger_text(st, datetime.now(UTC), min(max(args.days, 1), 365)))
    finally:
        st.close()
    return 0


def _runs(args) -> int:
    path = Path(args.store)
    if not path.exists():
        print("Nothing collected yet. Run `soberbull collect`.")
        return 0
    st = Store(path)
    try:
        runs = st.recent_runs(args.last)
        if not runs:
            print("No runs recorded yet.")
        for r in runs:
            print(
                f"#{r['id']}  {r['started']}  {r['what']}: {r['ok']} ok, {r['failed']} failed, "
                f"{r['skipped']} skipped"
            )
            for it in st.run_items(r["id"]):
                if it["status"] != "ok":
                    print(
                        f"    {it['status']:<8} {it['kind']}/{it['source']}:{it['target']}"
                        f"  {it['detail']}"
                    )
    finally:
        st.close()
    return 0


def _serve(args) -> int:
    try:
        from . import serve
    except ImportError:
        print('error: install the extra first: pip install "soberbull[dashboard]"', file=sys.stderr)
        return 2
    if args.at:
        scheduler.check_time(args.at)
    serve.run(
        args.port,
        not args.no_open,
        args.at,
        args.weekdays,
        not args.no_schedule,
        not args.no_telegram,
    )
    return 0


def _telegram(args) -> int:
    import threading

    from . import telegram_bot
    from .connectors.telegram import TelegramChannel
    from .providers import Providers

    channel = TelegramChannel()
    cmd = args.telegram_cmd
    if cmd == "check":
        me = channel.me()
        who = f"@{me.get('username')}" if me.get("username") else str(me.get("first_name", "?"))
        owner = (
            "set" if channel.chat_id is not None else "NOT set (run `soberbull telegram find-id`)"
        )
        print(f"Bot {who} is reachable. Your chat id: {owner}. Nothing was sent.")
    elif cmd == "find-id":
        seen: dict[int, str] = {}
        for update in channel.updates(None, 0):
            sender = (update.get("message") or {}).get("from") or {}
            if isinstance(sender.get("id"), int):
                name = sender.get("username") or sender.get("first_name") or "?"
                seen[sender["id"]] = str(name)[:40]
        if not seen:
            print("Nobody has written to the bot yet. Send it /start, then run this again.")
        for uid, name in seen.items():
            print(f"{uid}  ({name})")
        if seen:
            print("Set your own number: soberbull keys set TELEGRAM_CHAT_ID")
    elif cmd == "test":
        channel.send("soberbull is connected. Read-only; /help lists what I can do.")
        print("Sent.")
    elif cmd == "send-brief":
        print(telegram_bot.send_brief(channel, Providers(args.config)).capitalize() + ".")
    elif cmd == "run":
        stop = threading.Event()
        bot = telegram_bot.Bot(channel, Providers(args.config))
        print("Answering your chat (Ctrl+C to stop).")
        try:
            bot.run(stop)
        except KeyboardInterrupt:
            stop.set()
    return 0


def _schedule(args) -> int:
    cmd = args.schedule_cmd
    if cmd == "print":
        print(scheduler.describe(args.at, args.weekdays))
    elif cmd == "install":
        if not args.yes:
            print(scheduler.describe(args.at, args.weekdays))
            print("Nothing was set up. Run the same command with --yes to set it up.")
            return 0
        scheduler.install(args.at, args.weekdays)
        print(f"Set up. {scheduler.describe(args.at, args.weekdays)}")
    elif cmd == "status":
        print(scheduler.status())
    elif cmd == "uninstall":
        scheduler.uninstall()
        print("Removed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    if args.cmd == "connectors":
        items = registry.specs(args.kind)
        if args.json:
            print(json.dumps([_spec_dict(s) for s in items], indent=2))
        else:
            print(registry.format_connectors(items, verbose=args.verbose))
            for problem in registry.plugin_errors():
                print(f"plugin problem: {problem}", file=sys.stderr)
        return 0
    if args.cmd == "dashboard":
        try:
            from . import dashboard
        except ImportError:
            print(
                'error: install the extra first: pip install "soberbull[dashboard]"',
                file=sys.stderr,
            )
            return 2
        dashboard.run(args.port, not args.no_open)
        return 0
    if args.cmd == "demo":
        return _demo(args)
    if args.cmd == "runs":
        return _runs(args)
    if args.cmd == "store-info":
        print(json.dumps(Store(args.store).info(), indent=2))
        return 0
    try:
        if args.cmd == "config":
            return _config(args)
        if args.cmd == "keys":
            return _keys(args)
        if args.cmd == "serve":
            return _serve(args)
        if args.cmd == "brief":
            return _brief(args)
        if args.cmd == "ask":
            return _ask(args)
        if args.cmd == "peers":
            return _peers(args)
        if args.cmd == "ideas":
            return _ideas(args)
        if args.cmd == "hypotheses":
            return _hypotheses(args)
        if args.cmd == "next":
            return _next(args)
        if args.cmd == "voices":
            return _voices(args)
        if args.cmd == "industries":
            return _industries(args)
        if args.cmd == "today":
            return _today(args)
        if args.cmd == "checks":
            return _checks(args)
        if args.cmd == "study":
            return _study(args)
        if args.cmd == "thesis":
            return _thesis(args)
        if args.cmd == "ledger":
            return _ledger(args)
        if args.cmd == "scan":
            return _scan(args)
        if args.cmd == "portfolio":
            return _portfolio(args)
        if args.cmd == "insiders":
            return _insiders(args)
        if args.cmd == "basket":
            return _basket(args)
        if args.cmd == "daily":
            return _daily(args)
        if args.cmd == "markets":
            return _markets(args)
        if args.cmd == "telegram":
            return _telegram(args)
        if args.cmd == "collect":
            return _collect(args)
        if args.cmd == "schedule":
            return _schedule(args)
        if args.cmd == "events":
            return _events(args)
        if args.cmd == "macro":
            return _macro(args)
        prof = profile.load(args.config)
        r = profile.resolve(
            prof,
            args.symbol,
            provider=args.provider,
            benchmark=args.benchmark.upper() if args.benchmark else None,
            peers=_split(args.peers),
            news="none" if args.no_news else args.news,
            filings=args.filings,
            query=args.query,
        )
        prices = price_provider(r.provider, args.csv_dir)
        store = None
        if not args.no_store:
            if args.store:
                store = Store(args.store)
            elif prof.store:
                store = Store()
        brief = explain_move(
            args.symbol,
            prices,
            day=args.date,
            benchmark=r.benchmark,
            peers=list(r.peers),
            news=news_provider(r.news, False),
            query=r.query or args.symbol,
            filings=registry.create("filings", "sec") if r.filings else None,
            store=store,
        )
    except (
        ConnectorError,
        ValueError,
        keystore.KeystoreError,
        collector.CollectorBusy,
        scheduler.ScheduleError,
    ) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(brief.to_dict(), indent=2) if args.json else brief.render())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
