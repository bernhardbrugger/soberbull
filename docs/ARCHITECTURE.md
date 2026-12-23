# Architecture

How the code is laid out, for someone reading it for the first time, and the rules behind it.

## Principles

1. **One contract for every source.** A connector declares what it is, what it needs, its terms and its limits. The platform, not the connector, handles keys, caching, rate limits, storage and exposure to tools.
2. **Local first.** Your data, your watchlists and your keys stay on your machine. Nothing is sent anywhere except the requests to the sources you enable, and the questions you ask a hosted AI provider if you turn one on.
3. **Provenance on every number.** Source, time fetched, time first seen. Answers say what is known, what is not, and never claim a cause from a statistical match.
4. **Read only.** No order placement, no signals, no real-money automation. The one conscious exception to "no signals" is the AI analysis or reading you ask for on one symbol: labelled as an opinion, never an order, never an invented price target, and stored with its date and price so it can be held against what happened.
5. **Untrusted text stays data.** Headlines, filing titles and posts are labelled and never treated as instructions.
6. **Respect the terms.** Each connector states its licence and limits. No bypassing bot checks. The project ships code, never data.
7. **Grow by batches, not by sprawl.** A connector is added only with a question it answers ([USE_CASES.md](USE_CASES.md)), a fixture test and a note on its terms.

```
sources (connectors)  ->  local store  ->  analytics  ->  plain-text builders  ->  interfaces
 prices, news, filings,    SQLite, with     pure          morning, commands,        CLI, MCP server,
 insiders, macro, ...      first-seen       functions     journal, scan, explain    dashboard, Telegram
                           times
```

## Layers

- **`connectors/`** one module per source family, each declaring what it is, what it needs and its terms in `builtin.py`; `registry.py` holds them (and plugins through the `soberbull.connectors` entry point). Connectors fetch and parse; they know nothing about the store or the screens. The `calendar` kind (`connectors/econ_calendar.py`, FRED release dates) lists only dates; `collector.py` stores them in `calendar_events` and `glance.coming_up` reads them next to your thesis reviews and the estimated results.
- **`store.py`** the local SQLite memory: prices as observations (so data can be read as it looked earlier), news and filings with first-seen times, insider trades, the market-wide scan, your theses and the ledger of looks.
- **`analytics/`** pure functions of prices and dates (moves, checks, event study, portfolio, dynamic time warping, `technicals.py` for RSI and range position). No I/O.
- **Plain-text builders** turn store and analytics into words: `morning.py` (the brief, in three tiers), `readable.py` (names, units and plain readings of series and filings), `commands.py` (portfolio, insiders, checks, event studies), `portfolio_import.py` (positions out of a broker's export, with currency and rows that still need a ticker, before anything is written), `journal.py` (theses, tripwires, the ledger), `scan.py` (the market-wide insider scan), `explain.py` (why did it move). The CLI, the MCP server, Telegram and the dashboard all call these, so every interface says the same thing.
- **Interfaces** `cli.py`, `mcp_server.py` (read-only tools), `telegram_bot.py`, `serve.py` (dashboard plus the built-in schedule) and the dashboard package.
- **`search.py`** finds a stock by name: ranking only (your own symbols, the SEC list, Alpha Vantage matches); the SEC list is `SecFilings.companies()`, the worldwide lookup is the `lookup` connector kind (`connectors/lookup.py`, one request per search, cached a week, counted against the daily budget only when it really asked). The page is `dashboard/pages/search.py`, the header box is in the page frame.
- **`ai/`** the optional assistant: `providers.py` (two wire formats cover every provider; a key only ever goes in a header), `settings.py` (the provider and model choice, never a key), `context.py` (the text a question may carry, built from your data, chosen per question and previewed), `chat.py` (the instructions, and the proposals it may make), `analysis.py` (the fixed stock dossier, the instruction that asks for scenarios and a tendency, and the stance it parses), `needs.py` (the checklist of what is missing before an analysis can be written, pure: it is handed facts and changes nothing). It is the only part that can send your data off this machine, and only when you ask a question with a hosted provider.
- **`basket.py`** is the basket of one stock: a dated timeline gathered from what is already stored (your notes and answers to "Why did it move?" in `basket_entries`, add-only; theses and their notes; AI analyses; open-market insider trades) with a plain-text form for the CLI. The page is `dashboard/pages/basket.py` and `basket_view.py`.
- **`daily.py`** is the daily yes/no question: one fixed question per stock and day, your answer kept in `daily_calls` (never changed) and settled by the first stored close after its day, the score beside what chance gives (coin, always-yes, an exact binomial chance from 20 answers). The page is `dashboard/pages/daily.py` and `daily_view.py`; its answers are also on the basket timeline.
- **`fx.py`** is currencies: the quote currency of a symbol (position setting, else a guess from the exchange suffix), the ECB series ids (`EXR/D.<CUR>.EUR.SP00.A`, stored through the macro path), the rate between any two currencies via the euro, and which rates a profile needs. `analytics/portfolio.py` converts closes per day with them before any analysis, so the builders and every interface see one currency; a symbol without a rate is listed as unconverted and left out of the sums. The page part is `dashboard/currency_view.py`.
- **Around them** `profile.py` (your settings), `keystore.py` and `envvars.py` (keys in the operating system's vault), `collector.py` and `scheduler.py` (filling the store), `providers.py` (where interfaces get their sources, replaceable in tests), `demo.py` (invented data for `soberbull demo`).

## The dashboard package

```
dashboard/
  app.py        create_app and run: the shared context, the pages, the guard
  context.py    the frame every page shares: form token, page layout, notes, flash messages
  guard.py      host check, token cookie, origin check, no caching, a policy that allows only this server's own two scripts, and only on the pages that name them
  pages/        one module per page, each with routes(ctx): overview, brief, setup, profile,
                explore, assistant, glossary, runs, portfolio, scan, journal, symbol
  parts.py      pieces of HTML several pages share (tiers, context table, checks, insiders, ...)
  widgets.py    small pure pieces: escaping, chips, KPI cards, charts, heat tiles
  style.py      the CSS
  probe.py      the one small request behind the Test button on Setup
```

To add a page: write `pages/<name>.py` with `routes(ctx)` returning its `Route`s, add the module to the list in `app.py`, and put the link in `NAV` in `context.py`. A handler reads the data with `ctx.prov`, builds its HTML from the helpers in `parts.py` and `widgets.py` (everything third parties wrote goes through `esc`), and returns `ctx.page(...)`. Tests in `tests/test_dashboard_structure.py` keep the URLs, the one-module-per-page rule, the module size (600 lines) and the import order honest.

## The desk

```
dashboard/desk/
  model.py     the widget registry (each widget belongs to a page: overview or symbol), your layout per page and view (desk.json: widgets and widths in columns of 12; Main is the original list, other views sit under `views`; a file from before version 4 is upgraded when read) and the editing functions
  data.py      DeskData: the digest, verdicts, what is coming up and the portfolio, read once per request
  catalog.py   the Overview's widgets: each one a function DeskData -> HTML, registered with a decorator; drawn as cards (`.desk.cards`) that adapt to their own width (container queries), an empty one gives its room to its neighbour (`render._filled`)
  symbol.py    the symbol page's widgets and SymbolData (one symbol's chart, checks, news, filings, insiders, chatter), read once per request; cards like the Overview's
dashboard/symbol_view.py  pieces of that page from plain values: the price in a sentence, the key figures, the year's days by size, the thesis, the company's own filings first
  render.py    the grid, the edit frames and the toolbox, for either page (`Where` says which desk and which symbol)
dashboard/static/desk.js   the edit mode's direct manipulation (pointer events, FLIP animation, undo history, keyboard and touch); one file, no dependencies, loaded only on the edit pages (/?edit=1 and /s/SYMBOL?edit=1)
dashboard/static/live.js   progress without a reload: while a page waits for a collection or a fetch it asks its own address every few seconds, swaps the parts marked `data-live` (the new-ticker progress), reloads once when `data-working` is gone, waits while the tab is hidden and stops after five failed asks; loaded on pages with `refresh=` and, in `data-live-stay` mode, on any page while a collection runs (there it only swaps the freshness line and offers a reload link at the end; the plain `<meta refresh>` stays in `<noscript>`)
analytics/timeseries.py  the lab's arithmetic: decomposition (21-day trend, weekday pattern, noise, each against pure noise), the walk-forward test of three simple models against "tomorrow is like today" (and of two of them over the next five days, `predictions_ahead`) with shuffled histories as the luck baseline and every guess counted, and the spread of history over 1 to 5 days; numpy and pandas only, fixed seed
analytics/backtest.py      the lab's backtests: six fixed rules (long or flat, decided at a close, earning the next day, 0.1% per switch) against buy and hold, luck from 1,000 circular shifts of the in/out pattern, counted over the rules, both halves; numpy and pandas only, fixed seed
ask.py                     "ask your desk": fixed rules read a plain question and build one of seven answers (one symbol, what changed or moved, what is coming up, the portfolio, insiders, headlines, filings) from the digest, the glance and the portfolio builders; no AI, no request; the CLI `ask`, the MCP tool `ask_desk` and `/ask` all call it
ask_window.py              the time words of a question (since Monday, last 3 weeks) as a dated window and the move of a close series over it; pure functions
dashboard/ask_view.py      the question box, the answer card and the list of questions; dashboard/pages/ask.py is `/ask` and `/search` hands questions to it
today.py                   the morning look as data and text: the portfolio's day with who is behind it, the part of each holding, the market that day, headlines that name your stocks, what is coming up (grouped by distance), what to keep an eye on and new names (insider scan, chatter boards, only names you do not follow); built from the digest, the glance, the portfolio and the scan, makes no request; `soberbull today` and `/today` call it
reasons.py                 what fits a move, from the store only: the split into benchmark part and rest (`returns.abnormal_return`), the peers' day, volume, and filings, headlines and insider reports timed against the closing bell (`us_close`, computed so Windows needs no time zone data; exchanges outside the US and dates without a time are "around that day"); used by `today.py`
peers.py                   similar companies: turns the SEC's industry list (`connectors/industry.py`) into a short proposal (already collected first, then similar size, co-movement from stored prices); used by `/peers` and `soberbull peers`; `profile.set_peers` writes the one line you chose
demo_sources.py            the demo's sources: answer from the invented data of `demo.py`, refuse everything live
hypotheses.py            your guesses: kept in `guesses` with the last close known when written, judged by `analytics/hypothesis.py` (the 18 events, cases that never overlap, random days as the yardstick, past and later days apart, `calibrate` for the false-alarm rate), each one logged as a look; `ai/hypotheses.py` words a guess or proposes some from symbols and amounts of data only and never sees a result; used by `/hypotheses`, Today, `soberbull hypotheses`, MCP `get_hypotheses` and `test_hypothesis`
outlook.py               what could come next: earlier days that moved the same way at least half as far, and what followed over 1, 5 and 20 days (tested with `analytics/hypothesis.py`, six looks counted, `false_alarms` for the false-alarm rate); stored AI readings (`outlooks`, one per stock and day) held against the later prices and a coin; `count_from` decides from which close a reading counts so that it is never credited for a move it could see; `ai/outlook.py` builds what is sent (`facts_text`), refuses answers outside the form and names numbers it was not given; used by `/next`, Today, `soberbull next`, MCP `get_outlook` (reads only)
voices.py                what others said or traded: rows of the store table `voices` (connector `connectors/voices.py`: Capitol Street Bets), each measured from the first close after the day it became public over 20 trading days against the benchmark; same person, stock, side and day count once; the record per show and for Congress against a coin, corrected for how many records are shown; used by `/voices`, the `sym_voices` widget, Today, `soberbull voices` and MCP `get_voices`; `dashboard/voices_view.py` is its HTML, `profile.set_voice` the switch, `demo_voices.py` the invented demo
ideas.py                  names you do not follow, from the stored insider scan: seven fixed checks (yes, no, not known), and the record: names are noted once in `idea_log` and compared with their benchmark 20 trading days after the next close; used by Today, `/ideas`, `soberbull ideas` and MCP `get_ideas`; the collector's last step (`ideas/prices`, `ideas/list`) fetches the prices it needs within half of a daily budget
dashboard/ideas_view.py   one idea as HTML (check segments, price against what insiders paid, what speaks against it first), the record as bars with one half marked
industry_news.py           news of whole industries from the store: sorts headlines into themes by their words, counts days and outlets per theme, merges copies of one report, group move of the stocks and their peers, part of the portfolio; used by Today, `/industries` and `soberbull industries`
industry_setup.py          choosing industries: proposals from the SEC codes of your stocks (code -> plain name and search text), writes and removes `[industries.NAME]` in the profile
dashboard/industries_view.py  one industry as HTML (strip with one square per day), short for Today, long for its page
pulse.py                   what matters now: at most three facts by a fixed order (`RANK`, then the share of the portfolio) and each stock's last day in its own usual days
dashboard/pulse_view.py    the first row of Overview and Today (fact cards, the scale of usual days), the small scale on a symbol page
dashboard/today_view.py    the Today page as a grid of cards (bars, small lines and monograms in CSS and SVG, no script; `page(..., wide=True)` lifts the 1080 px width); dashboard/pages/today.py is `/today` (the first page after the token link), dashboard/pages/more.py is `/more`; `context.NAV` holds the five header places and `context.MORE` the pages behind "More" with one sentence each
lab.py                     the lab report for one stock from stored prices (bullets, what is missing, text render) and the looks it adds to the ledger
analytics/compare.py         several histories rebased to 100 on their shared start day, short ones left out and named
dashboard/compare_view.py  the Compare card of a symbol page: a GET form, chips, the chart by date and the list
dashboard/indicators.py    the chart lines you switch on (50- and 200-day average, Bollinger band, RSI strip): checkboxes the style sheet reads, no script
dashboard/lab_view.py      the lab as page parts: bullets, model cards, backtest curves and rule cards, trend chart, share bar, weekday bars and the range chart; dashboard/pages/lab.py is `/lab/{symbol}`
lab_scripts.py             your uploaded lab scripts: the opt-in switch (a marker file, never in the demo), names, size limits and the `lab_scripts` folder next to the profile
script_runner.py           runs one script in its own `python -I` process (temp folder with `prices.csv`, scrubbed environment, time limit, output cap, killed process group) and the look-ahead check on shortened histories; no network or file block: it is the owner's own code
script_report.py           judges a script's positions with the backtest engine (luck, trials counted over every script and edit, both halves, clean or not) and records the look
dashboard/script_view.py   the Setup card, the scripts page and the result cards; dashboard/pages/lab_scripts.py has `/lab/scripts` and the POST routes (switch, save, delete, run), all with token, origin and CSRF checks
move_report.py             the numbers behind "Why did it move?": the day's size in typical swings, the benchmark-implied part, how broad it was across what you follow, the rebased price window; reads the bars the question just stored (no extra request)
dashboard/move_view.py     the report as page parts: bullets, the SVG chart (price, benchmark, peers, volume), the split bar, the movers bars and what is missing
dashboard/freshness.py     the line at the top of every page: when the data were collected (local clock, "old" from 12 h), the Refresh data button (posts to `/runs/start` with a local `next`), and the helpers that keep that return address on this server
dashboard/desk_css.py      the 12-column grid, the edit frames, the toolbox, the drag preview and the guides
dashboard/pages/desk.py    the editing routes (/desk/add, remove, move, size, reset, save) and the script
```

To add a widget: write a function in `catalog.py` with `@widget(id, title, category, blurb)`; it appears in the toolbox by itself. Adding a data source is a connector first (registry, terms, fixture, tests), then a widget.

## Where things are kept

Nothing leaves the machine except the requests to the sources you enable and, if you turn on the assistant with a hosted provider, the questions you ask with the sections you tick. The profile is `~/.soberbull/config.toml`, the store `~/.soberbull/store.sqlite`, the layout `ui.json`, the desk `desk.json` and the assistant's choice `assistant.json` next to them, keys in the operating system's vault. `soberbull demo` points a process at a separate folder instead and refuses every live request.
