<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/logo-dark.svg">
    <img src="docs/brand/logo-light.svg" alt="SoberBull" width="420">
  </picture>
</p>

<p align="center"><b>Stock research without the hype.</b></p>

SoberBull is a local research desk for retail investors: it tells you what changed in plain words, and it counts its own looks.
Prices, filings, insider trades, macro data and prediction markets on your own machine, read-only, with a source on every number. Not investment advice.

![Today, in the demo: how the portfolio moved, what moved it, the world around it, what is coming up, what to keep an eye on, and ideas to read about](docs/screenshots/today.png)

<sub>`soberbull demo`: invented companies (ACMEX, HOOLI, PIEDP); every page says so in a banner.</sub>

> **Status: pre-alpha (0.0.1), work in progress.** Commands, twenty-three MCP tools and a local dashboard work end to end. Some sources are built from their documentation and **have not run against the live service yet** (the market-wide insider scan, Google Trends and X, for example; each says so in the connector table).

## Why it is different

1. **It counts its own looks.** Every study carries how often chance alone would produce it, and a **ledger** corrects for how many things you (or an AI assistant) have looked at. A lot of "signals" are what luck does when you try enough things.
2. **It holds what you believed at the time against the data.** A **thesis journal** keeps your reasons and your tripwires; a thesis is never edited, and a tripwire only counts evidence dated after you wrote it, so hindsight cannot rewrite it.
3. **It says how much it read.** The market-wide **insider scan** shows how much of the market was actually read and marks a partly read period as such; its filters are fixed before you look, and every variant you try is counted.
4. **Plain words, on your machine, read-only.** One sentence first, then what needs a look, what is for information and what is routine. Nothing is sent anywhere except the requests to the sources you enable; there are no orders and no signals.

The questions it is built for are in [docs/USE_CASES.md](docs/USE_CASES.md), the principles and how the code is laid out in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## The question it is built for

*"Why did Micron drop today?"* One command, one answer with its sources:

```bash
soberbull explain-move MU --provider alphavantage --benchmark SMH --peers NVDA,AMD --filings --news alphavantage
```

(That one asks live sources, so it needs your Alpha Vantage key and `SOBERBULL_CONTACT`, see Keys below.) It sizes the move against the symbol's own volatility, asks how much the benchmark implies, compares the peers, checks the volatility regime and lists similar past price paths, plus the filings and headlines of the day. It never claims a cause. Here is the same code answering the question for the demo's invented ACMEX, in the dashboard (the demo can do this offline because its prices, headlines and filings are invented):

![Why did it move? The brief for the demo's ACMEX: size of the move, benchmark, peers, regime, similar paths, filings](docs/screenshots/why.png)

The answer starts with **In short**, a few bullet points (how big the move was for this stock, how much of it its benchmark accounts for or that the benchmark went the other way, how broad it was across everything you follow, trading volume, how many headlines and filings sit around that day), followed by three pictures: the price against its benchmark and its peers on one scale with the day shaded and the volume below, one bar splitting the move into the part the benchmark accounts for and the rest, and a bar for every name you follow on the same day (strong bars: unusual for that name). It reads the prices the question has just stored, so it costs no extra quota. Where something is missing (no benchmark, too few other names, no headline source, which crypto has by default) it says so with one next step. It describes the past; a headline near a move is timing, never a cause.

On the dashboard's overview every large move links to this question (**Why did it move?**) with the symbol already filled in; asking is one click, and with your own sources it asks live data and uses your quota.

## Try it in a minute, without a key

```bash
pip install -e ".[dev]"
soberbull demo
```

![A tour of the demo: today, your desk, why a stock moved, one symbol, portfolio, insider scan, hypotheses, what could come next](docs/screenshots/tour.gif)

This builds a separate folder (`~/.soberbull/demo`, or `--dir PATH`) with **invented** companies, prices, filings, insider trades, a thesis with a fired tripwire, a market-wide insider scan and a ledger, and opens the dashboard on it. Every page carries a banner saying the data is invented. Live collection, live questions and connection tests are switched off, so it needs no key and spends none; your own profile, store, layout and keys are not touched. `--port N` and `--no-open` work as for `soberbull dashboard`, `--no-serve` only writes the folder. It is rebuilt on every start (the dates follow today) and only ever removes its own files: a folder that is not a demo folder is refused.

## Your own data in five minutes, without a key

The demo is invented. To see **real** data with nothing to sign up for, use crypto: Binance's public market-data host needs no key, and a pair knows its own defaults (Binance prices, the other pair as benchmark, no news or filings).

```bash
pip install -e ".[dashboard]"
soberbull config add-ticker BTCUSDT ETHUSDT
soberbull brief
soberbull dashboard
```

`add-ticker` writes a profile block for each symbol, puts both on the watchlist `portfolio` and fetches their daily bars into the local store right away; the morning brief and the dashboard then read from that store (no further requests). Add `--shares 0.5 --cost 60000` to a single symbol to see it in the Portfolio with gains. Run `soberbull collect` (or `soberbull serve`, which does it on a schedule) to keep it current.

World data that also needs nothing, one command each:

```bash
soberbull macro treasury:10Y-2Y            # is the US yield curve inverted?
soberbull macro fng:crypto                 # crypto fear and greed, 0 to 100
soberbull markets "fed rate"                 # what prediction markets price for the Fed
soberbull events --source usgs --days 3    # earthquakes of the last days
```

If a source cannot be reached (a firewall, a proxy), the answer names the address and the reason, and the brief says which targets failed; nothing is invented to fill the gap.

**What a key adds, in order of effort.**

- US filings and insider trades need no key, only your contact for the SEC: `soberbull keys set SOBERBULL_CONTACT` (see Keys). With it set, `soberbull config add-ticker MU` also fetches that company's filings and insider trades (its prices stay missing until you add a price key), and the market-wide insider scan (`soberbull scan sync`, experimental) can run.
- US equity prices need a free key from Alpha Vantage or Twelve Data (`soberbull keys set ALPHAVANTAGE_API_KEY`). `soberbull keys status` shows what is missing and what each setting unlocks.
- FRED economic series need a free FRED key.

## Set it up with your real portfolio

On Windows (PowerShell), once:

```bash
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -e ".[dashboard,keys]"
soberbull dashboard
```

The dashboard opens in your browser. Then, in this order:

1. **Setup:** paste the keys you have; each card says what it unlocks. For **US stock prices** you need one of two free keys: *Alpha Vantage* (works, live-tested; 25 requests a day, the latest 100 daily bars) or *Twelve Data* (800 requests a day, long history; works, live-tested). **SEC filings and insider trades** need no key, only your name and email as the contact (SEC rule). Crypto (Binance), CoinGecko, ApeWisdom and the Reddit board need nothing. Keys go into your operating system's vault, never into a file.
2. **Portfolio:** *Import your positions from a file* (your broker's CSV export, or paste the table) or add them by hand. You see what would be imported before anything is written; positions you already hold are kept unless you ask for the file to replace them. A currency column is read; a file that names securities only by ISIN or name is fine too: each row gets a "Find the ticker" link to the search that carries its shares, price and currency along.
3. **Fetch the prices now.** The first collection takes a while; the page reloads itself (without replaying its animations) and each new ticker's card shows how far it is. Several tickers are fetched in one run: a shared benchmark once, every ticker's prices before any news, and a card says *partly fetched* with the reason when a daily budget ran out. Answers from the local cache do not count against a budget. Then the Overview, the Portfolio and the symbol pages show your own data.
4. Optional: `soberbull serve` runs the dashboard and a daily collection in one process (`[collect] at = "07:30"`).

**Know the limits of a free key.** With Alpha Vantage's 25 requests a day (soberbull spends at most 20), each stock costs two requests (its prices and its news) and the benchmark one more for all of them, so roughly 9 stocks refresh per day and the rest wait for the next day. For a longer list use Twelve Data's free plan or turn news off per symbol (`news = "none"` in its profile block). Everything is read-only: soberbull never places an order.

## A look around

**One symbol, in plain words.** The page starts with the price, one sentence that says how unusual the move was and what the benchmark did, and beside it what changed. Then come the key figures (five days and a year against the benchmark, the place in the year's range, the usual swing, what you hold) and a picture of the last 250 days by size with the last one marked, so you see at once whether it was an ordinary day. The statistical checks read as sentences, your thesis shows which tripwires fired, the insider trades are a table, and every event study opens with one sentence that says when it has too few events to mean anything.

![One symbol: the price in a sentence, the chart with filings and insider trades marked, what changed, the key figures](docs/screenshots/symbol.png)

**Your portfolio.** What needs a look comes first, then a few plain sentences, then value and risk side by side (a holding that is 30% of the money but 50% of the risk is visible at a glance), the table, the value over time and how the holdings move together.

![The portfolio: what needs a look, the headline numbers, value and risk](docs/screenshots/portfolio.png)

**Who is buying across the market.** Four fixed filters over the insider reports (Form 4) of the whole US market. The page starts with the companies that match, each with who bought or sold and how much, and says plainly how much of the market was read and which days were never listed, so a partly read period is never mistaken for a quiet one.

![The insider scan: the companies that match, then how much was read](docs/screenshots/scan.png)

**What you believed, and what the data say now.** Your thesis as you wrote it, how the stock did against its benchmark since, and each tripwire as tripped, quiet or not yet known (a tripped one says look again, never sell). Below sits the ledger: every study you ran, counted, so the answers that look good by luck are not mistaken for findings.

![The journal: a thesis with two tripped tripwires](docs/screenshots/journal.png)

## What works today

```bash
soberbull explain-move BTCUSDT --provider binance --benchmark ETHUSDT --peers SOLUSDT,BNBUSDT --query bitcoin

# US equity, with filings from the SEC (needs ALPHAVANTAGE_API_KEY and SOBERBULL_CONTACT in your environment)
soberbull explain-move MU --provider alphavantage --benchmark SMH --peers NVDA,AMD --filings --news alphavantage
```

For one symbol and one day it reports, using only data from before that day to judge the move:

- how large the move was against recent volatility, and how it ranks in the instrument's own history,
- whether volume was unusual,
- how much of the move is consistent with a benchmark (single-factor market model, beta fitted on the previous 120 days) and whether peers moved alike,
- the recent volatility regime,
- the past price paths most similar to the last 20 days (dynamic time warping) and what followed, as a description and never a forecast,
- filings the company made around the day (SEC EDGAR) and headlines from the window. Sentiment, where a provider supplies it, is shown as the provider's score and never as ours; no cause is claimed.

Every output carries its sources and a disclaimer. Sources that fail are reported as warnings, not hidden.

## Connectors

`soberbull connectors --verbose` shows what is ready on your machine, what is missing and each source's terms and limits (the MCP server has the same as `list_connectors`). New sources plug in through a registry and an entry point (`soberbull.connectors`); see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the rules every source follows.

| Connector | What | Key | Status |
|---|---|---|---|
| `binance` | Daily crypto bars from the public market-data host | none | works |
| `alphavantage` | Daily equity bars (free key returns the latest 100 bars; answers are cached for 6 hours and requests are spaced for the free tier) | your own, `ALPHAVANTAGE_API_KEY` | works (live-tested) |
| `twelvedata` | Daily equity bars with a long history (up to 5000 bars per request, against Alpha Vantage's 100), your own free key; answers cached for 6 hours, requests spaced 8 seconds apart, default budget 300 requests a day (`[collect.budgets] twelvedata`). Set it as `provider = "twelvedata"` under `[defaults]` or per symbol | your own, `TWELVEDATA_API_KEY` | works (live-tested 2026-12-09 with the free key: five daily bars of one stock read; the tests still use a hand-made sample). The plan's limits and licence (third parties say about 800 requests a day, 8 a minute, non-commercial) were **not checked against Twelve Data's own pages**; read them first |
| `csv` | Daily bars from local CSV files | none | works |
| `sec` | Filings of a US-listed company from SEC EDGAR (8-K items in words, Form 4, 10-K), the primary source | none, but a contact in `SOBERBULL_CONTACT` (the SEC requires it) | works (live-tested) |
| `alphavantage-news` (`--news alphavantage`) | News with the provider's own per-ticker sentiment and relevance scores; tagging is noisy, read the relevance | your own key (same as above) | works (live-tested) |
| `alphavantage-overview` (the **Analysis** page) | Company fundamentals (ratios, margins, growth, 52-week range) and the analysts' consensus (rating counts, average target price) in one request per company, answers kept 24 hours, counted against your Alpha Vantage budget. All of it is the provider's aggregate. US-listed companies only | your own key (same as above) | works (live-tested 2026-12-09 with the free key: one company, IBM, ratios and the analysts' target read; the tests still use a hand-made sample) |
| `nasdaq-rss` (`--news nasdaq`) | Nasdaq.com per-symbol RSS: headline, publisher, time. Holds only the latest ~15 items, so it covers today and the last day or two. Check Nasdaq's terms before building anything public on it | none | works (parsing tested on a real feed) |
| `usgs` (`soberbull events --source usgs`) | Earthquakes: time, place, magnitude | none | works (live-tested) |
| `eonet` (`soberbull events --source eonet`) | NASA natural events: storms, wildfires, volcanoes, with size where given | none | works (live-tested) |
| `ecb` (`soberbull macro EXR/D.USD.EUR.SP00.A`) | ECB data portal series: reference rates, policy rate, inflation | none | works (live-tested) |
| `telegram` (`soberbull telegram ...`) | Your private chat bot: the morning picture and `/brief`, `/status`, `/help`, to you only | your own bot token and chat id | works (tested with a recorded transport; set up in the section Telegram) |
| `nyfed` (`soberbull macro nyfed:SOFR`) | US policy rates: SOFR, the effective federal funds rate and the Fed's target range (`nyfed:EFFR_TARGET_UPPER`), changes in percentage points | none | works (live-tested) |
| `treasury` (`soberbull macro treasury:10Y-2Y`) | US Treasury yield curve: any tenor (1M to 30Y) or a spread such as `10Y-2Y`, where a negative value means an inverted curve | none | works (live-tested) |
| `fng` (`soberbull macro fng:crypto`) | Crypto Fear and Greed Index (alternative.me), 0 extreme fear to 100 extreme greed, one value a day; the provider asks for attribution | none | works (live-tested) |
| `wikipedia` (`soberbull macro wikipedia:Micron_Technology`) | Daily reads of an English Wikipedia article as a rough measure of public attention (people only, up to yesterday) | none | works (live-tested) |
| `hackernews` (`--news hackernews`, or `extra_news` in the profile) | Hacker News story titles that mention a name as a whole word, with points and comments; the search is fuzzy, so titles are checked again | none | works (live-tested) |
| `cftc` (`soberbull macro cftc:GOLD`) | CFTC Commitments of Traders, weekly positioning of large speculators and commercial hedgers for ES, NQ, RTY, GOLD, SILVER, COPPER, CRUDE, NATGAS, BTC, EUR, JPY, GBP, T10, T2 and VIX (measures: `net_noncomm`, `net_comm`, `open_interest`, `net_noncomm_pct`); positions as of Tuesday, published Friday | none | works (live-tested) |
| `sec` as insiders (`soberbull insiders MU`) | Insider trades parsed from SEC Form 4: who, role, open-market purchase or sale, shares, price, value, Rule 10b5-1 plan flag and the disclosure delay | `SOBERBULL_CONTACT` (as for filings) | works (live-tested) |
| `fred` (`soberbull macro fred:UNRATE`) | FRED, the St. Louis Fed's economic data (UNRATE, CPIAUCSL, T10Y2Y, DGS10, ICSA, M2SL, WALCL, credit spreads and hundreds of thousands more); rates and spreads change in points, the rest in percent | your own free key, `FRED_API_KEY` | works (live-tested 2026-12-09 with a key: DGS10, 383 points read; the tests still use a hand-made sample and the real error answer) |
| `fred-calendar` | The dates of the big US releases from FRED's release calendar: the Fed's decision, jobs, consumer and producer prices, spending (PCE), growth, retail sales, job openings; dates only, never a forecast of the number. Collected on its own when a FRED key is set (`calendar = false` under `[collect]` turns it off); shown on Today and in "what is coming up" | your own free key, `FRED_API_KEY` (the same one) | works (live-tested 2026-12-16 with the free key: 21 releases read, the next one the Fed's decision; the tests still use a hand-made sample) |
| `eurostat` (`soberbull macro eurostat:INFL_AT`) | Eurostat: euro-area and Austrian/German inflation (`INFL_AT`, `INFL_DE`, `INFL_EA`, core `CORE_AT`, `CORE_EA`; HICP, ECOICOP 2, annual rate), unemployment (`UNEMP_AT`, `UNEMP_DE`, `UNEMP_EA`) and GDP growth on the previous quarter (`GDP_AT`, `GDP_DE`, `GDP_EA`); changes show in points | none | works (live-tested, all 11 series) |
| `polymarket` (`soberbull markets "fed rate"`, `soberbull macro polymarket:<slug>`) | Prediction markets: search by words, and the Yes probability of one market over time; each line shows 24-hour volume, end date and a warning when the market is thin | none | works (live-tested) |
| `kalshi` (`soberbull markets KXFED --source kalshi`, `soberbull macro kalshi:<ticker>`) | Prediction markets: list a series (no keyword search) and the probability history of one contract; far-apart quotes are never turned into a value | none | works (live-tested) |
| `sec` as scan (`soberbull scan`) | Market-wide Form 4 filings from the EDGAR daily index: who bought or sold across the US market, under fixed filters, with how much was read | `SOBERBULL_CONTACT` | experimental: built from the documented index format and tested on a hand-made sample; **not yet run live** |
| `sec` as industry (`soberbull peers MU`, page **Similar companies**) | Which listed companies share a stock's SEC industry code (SIC), as a proposal for its peers; asked only on request, kept for a month | `SOBERBULL_CONTACT` | experimental: the company record ran live (2026-12-22), the list of an industry is tested on a hand-made sample and has **not yet run live** (`python scripts/live_check.py --only sec --include sec`) |
| `google-trends` (`soberbull macro google-trends:Micron_Technology`; the **What people search for** widget; `macro = ["google-trends:Micron_Technology"]` under `[collect]`) | How much people search Google for a word: daily relative interest, 0 to 100 against the word's own busiest day in the last three months (not a count, and not comparable between two words). Through [SerpApi](https://serpapi.com/google-trends-api): your words leave this machine, and every search counts against your plan, so answers are cached 20 hours, a default budget of 10 searches a day and a limit of 100 a month apply | `SERPAPI_API_KEY` (optional `SERPAPI_MONTHLY_LIMIT`) | experimental: built from the documented answer and tested on a hand-made sample; **not yet run live** |
| `x` (the **Traders you follow on X** widget; `x = ["naval", ...]` under `[collect]`) | The latest posts of accounts you follow, without replies and reposts, with the tickers they name (`$NVDA`). Posts are other people's words, shown as data. Through X's own API with your bearer token: X bills what it returns and its free tier reads almost nothing, so an account's id is looked up once, posts are cached 3 hours, a default budget of 20 requests a day and a limit of 200 a month apply | `X_BEARER_TOKEN` (optional `X_MONTHLY_LIMIT`) | experimental: built from the documented answer and tested on hand-made samples; **not yet run live** |
| `coingecko` (the **Trending coins** widget; `attention = ["coingecko"]`) | The coins searched for most on CoinGecko today: a ranked list with names, no counts. Interest, not a verdict | none | works (live-tested 2026-11-29) |
| `apewisdom` (the **What Reddit is talking about** widget; `attention = ["apewisdom"]` under `[collect]`) | The most mentioned tickers on Reddit: mentions, upvotes, rank and the values of a day earlier. Counts of talk, not purchases, and no test that they say anything about prices | none | works (live-tested 2026-11-29: the first page, 100 tickers, read; names the service sends HTML-escaped are decoded) |
| `reddit-board` (`attention = ["reddit-board"]`, or `reddit-board:owner/name`) | The daily board a repository publishes in `data/history.json` (top tickers, measured mentions, a model-scored bullish share), read as one public file. The default is the owner's [what-reddit-is-buying](https://github.com/bernhardbrugger/what-reddit-is-buying), whose real file is a test fixture; its scoring runs in that project's own schedule | none | works (live-tested 2026-11-25: the real file was fetched and read, 4 days, 10 tickers each) |
| `capitol-street-bets` (the **Voices** page; `voices = ["capitol-street-bets"]` under `[collect]`) | Stock trades that members of the US Congress disclosed in about the last month, read as one public file of the owner's [capitol-street-bets](https://github.com/bernhardbrugger/capitol-street-bets). Counted from the day of the disclosure, which may come 45 days after the trade. Its invented sample league is refused | none | works (live-tested 2026-12-23: 188 disclosures read) |
| `gdelt` (`--news gdelt`) | News article search (GDELT DOC 2.0) | none, rate limited | experimental: one question was read live on 2026-12-22 (75 articles), but most of our runs were answered with HTTP 429 (too many requests). Also the default source for your industries (`[collect] industry_news = "none"` turns it off); questions are spaced 5.5 seconds apart, and only articles that name one of your words in the headline are kept. Check from your own connection: `python scripts/live_check.py --only gdelt --include gdelt` |

Equity prices need a key because the free sources with clear terms ask for one. Keys live in your operating system's vault (see Keys) and are never stored in files or logged.

**Checking a source that never ran live.** `python scripts/live_check.py` asks each keyless source that is still marked experimental one real question (CoinGecko, ApeWisdom, the Reddit board), says in words what came back and writes the raw answers to `live-check/` (git-ignored). `--include twelvedata,fred,fred-calendar` adds sources with your own free key; `--include x,google-trends` asks the billed ones, one request each. It changes no status: you read the answer, then lift the status in `connectors/builtin.py` and the table above. Run it on your own machine; the first run found the Reddit board working (2026-11-25), a run on a normal connection found ApeWisdom and CoinGecko working and StockTwits refusing scripts (2026-11-29).

## Collecting on a schedule

**The portable way: one process that serves the dashboard and collects by itself.** It works the same on Windows, macOS and Linux, with no task scheduler or cron:

```bash
soberbull serve                  # dashboard on 127.0.0.1 plus the schedule from your profile
soberbull serve --at 07:30       # or give the time here; --weekdays for Monday to Friday only
soberbull serve --no-schedule    # dashboard only
```

Set the time once in your profile (`at = "07:30"` under `[collect]`, local clock time). The Runs screen shows the next run and the result of the last one. A computer that was off or asleep at that time collects once as soon as `serve` is running again, not once per missed day; a collection you started by hand counts as that day's run. The schedule runs only while the process runs, so leave it open in a terminal, or run it as a service on a machine that stays on (there is no container recipe yet). A failed run is logged and never stops the schedule.

The other ways to collect, if you prefer the operating system's scheduler:

```bash
soberbull collect --dry-run          # what would be fetched, from your profile
soberbull collect                    # prices, news, filings, world events and macro series into the local store
soberbull collect --symbols MU --what filings,news
soberbull runs                       # what was collected when, and what failed
soberbull schedule print --at 07:30  # shows what a schedule would run; installs nothing
soberbull schedule install --at 07:30 --yes   # only when you ask for it (Windows Task Scheduler)
```

The plan comes from your profile: every watchlist and symbol (its price source, benchmark and peers, news source, filings) plus the world-event sources and macro series listed under `[collect]`. Each run is logged. A failing source never stops the others. Free-tier request budgets (`[collect.budgets]`, 20 requests a day for Alpha Vantage by default) are counted in the store across runs, so repeated runs cannot overspend them. Only one collection runs at a time (a lock that expires after two hours). Prices and macro observations are written again only when a provider changes a value, which is why the still-forming daily candle of a crypto pair shows as "revised" on the next run: the store keeps both versions and can read the data as it looked earlier.

The Windows task runs the Python of this environment with `-m soberbull.cli collect` and nothing else; keys come from the vault. On other systems `schedule print` gives a crontab line. Use either this or `soberbull serve`, not both; if both run, the collection lock keeps them from overlapping.

## Time series from many sources

Numeric series share one id form, `source:series`, in the profile (`[collect] macro = [...]`), on the command line (`soberbull macro nyfed:SOFR`), in the MCP tool `get_macro` and in the dashboard; an id without a source is an ECB series. They are collected, stored (with revisions), shown in the brief and available to every interface. `extra_news = ["hackernews"]` asks more news sources with each symbol's search text (a crypto pair or a ticker shorter than three letters is skipped unless you set a `query`).

## Prediction markets and FRED

```bash
soberbull markets "fed rate"                    # Polymarket, by words
soberbull markets KXFED --source kalshi         # Kalshi, by series (KXFED, KXCPI, KXRECSSNBER)
soberbull macro polymarket:another-fed-rate-hike-in-2026   # the probability over time
soberbull keys set FRED_API_KEY                 # a free key from fred.stlouisfed.org
soberbull macro fred:UNRATE
```

**Prediction markets** (also on the dashboard's Explore page, "What does the crowd expect?": a list with the chance, the volume, a warning chip for thin markets and the series id to track) show what traders currently pay for "this will happen"; read as a probability, but it is only what they stake. Every line therefore carries the 24-hour volume and a warning when the market is **thin** (little money on the order book, few trades in a day, or bid and ask far apart): a thin market is easy to move and says little. Kalshi contracts that did not trade are not given a made-up value: a bid of 1 cent and an ask of 93 cents are not turned into 47 percent. Put a market in `[collect] macro = ["polymarket:<slug>"]` to keep its daily history; the brief shows it with the change in points. Titles are third-party text. Read-only: nothing here places a bet.

**FRED** needs your own free key (My Account, API Keys at fred.stlouisfed.org), stored with `soberbull keys set FRED_API_KEY` or on the Setup screen. The key travels in the request address, so error messages are rebuilt without it. Series ids are FRED's own (`fred:UNRATE`, `fred:CPIAUCSL`, `fred:T10Y2Y`); changes of rates, spreads and indices are shown in points, other series in percent, and revisions by the sources are kept. The connector ran live with a real key on 2026-12-09.

## Insiders and positioning

```bash
soberbull insiders MU            # open-market trades of the last 90 days, from the local store
soberbull insiders MU --days 365 --all   # longer, with awards, tax withholding and exercises
soberbull macro cftc:GOLD        # weekly futures positioning
```

`soberbull collect` reads SEC Form 4 filings of every US symbol with `filings = true` and stores the transactions as data: who (name and role), what (SEC transaction code), how many shares at what price, whether the filing marks it as made under a Rule 10b5-1 plan, and the **disclosure delay** (days from trade to filing). Only **open-market purchases and sales** are treated as informative; awards, shares withheld for tax and option exercises are routine, are left out of the brief and are shown on request. Most sales are scheduled long ahead under such a plan, so a sale says much less than a purchase; the brief shows the share of sales the filings mark as plan trades (a filing without the checkbox is not proof that no plan existed). A purchase in the last two weeks appears under "worth a look". Names come from public filings; nothing here says what a trade means. The weekly CFTC Commitments of Traders series show the net position of large speculators and commercial hedgers; a level says who holds what, it does not predict price.

## Insider scan: who is buying across the whole market

```bash
soberbull scan sync                    # read the Form 4 filings of the last 5 business days (needs SOBERBULL_CONTACT)
soberbull scan                         # cluster-buy: 3 or more insiders bought within 14 days, $100,000 or more
soberbull scan officer-buy             # the CEO or CFO bought, $100,000 or more
soberbull scan large-buy               # one purchase of $500,000 or more
soberbull scan cluster-sell            # 3 or more insiders sold, none under a Rule 10b5-1 plan, $1,000,000 or more
soberbull scan status                  # how much of each day was read
```

The watchlist-based insider data above covers only your own symbols. The scan reads **every** Form 4 from EDGAR's daily index (one request for the day's list, one per filing, about six a second, newest first, 300 per run so the next run carries on) and keeps the open-market purchases and sales. Set `scan = true` under `[collect]` in your profile and every collection, and `soberbull serve`, reads more.

Three things keep it honest:

- **Coverage is part of every answer.** A day has a thousand or more filings and a run reads only some, so each result says how many of the listed filings were read and which business days were never listed, and marks itself **PARTIAL** when it is not all of them. A match can then be missing, and the counts are lower bounds.
- **The filters are fixed before you look.** The four presets have definitions in code. Naming the same numbers changes nothing; changing one (`--min-insiders`, `--window`, `--min-value`) makes the result an **exploratory variant**, labelled as such, and counted: the scan and the ledger say how many variants you tried in the last 30 days, because a match from the fifth variant means less than one from the first.
- **A match is a place to look.** The scan holds no prices, so it measures no outcome and says so. Each answer also shows how rare a match is (matches against issuers with purchases against issuers with any open-market trade) and marks names you hold, watch or wrote a thesis for. To test a name, `soberbull config add-ticker SYMBOL`, then `soberbull study SYMBOL insiders`, which is counted in the ledger of looks.

Amendments (Form 4/A) are left out because they repeat trades already reported; filings without a ticker (funds, private companies) are skipped; a filing that cannot be read is retried twice on later runs and then left. The **Scan** page of the dashboard shows all four filters with their coverage; the MCP tool is `get_insider_scan` (local store only, no request). Names and amounts are as filed. Not live-tested yet: the connector follows the documented daily-index layout and the real Form 4 documents already in the tests, but the machine that wrote it could not reach sec.gov.

## Checks

```bash
soberbull checks MU        # from the local store, no request
```

Four descriptive checks on a symbol's closing prices, in one registry (`soberbull.analytics.checks`): a **change in the average return** (the best of all split points, and the answer says that a scan makes a large t less rare than it looks), a **change in the link to the benchmark** (Fisher z of the last 20 days against the 120 before), the **volatility regime** (the last 20 days against every earlier 20-day window) and the **distribution of daily moves** over the past year. "Unusual" only means unusual against the symbol's own history. What counts as unusual is not guessed: each threshold is the point where pure noise (independent daily returns, normal and fat-tailed) trips that check in about **5%** of series, measured by `soberbull.analytics.checks.calibrate()` and held by a test. My first round numbers flagged noise in 0.3%, 1% and 23% of series, which made the labels meaningless. So the brief ends with a line such as "Checks: 40 run, 3 flagged; about 2.0 flags are expected by chance alone": a few flags among many checks are what noise does. They describe the past; they are not a forecast and not a signal, they say so in every answer, and with too little history they say that instead of guessing. The brief lists only the unusual ones; the MCP tool `get_checks` uses the same function.

## Event study

```bash
soberbull study MU insiders       # after past open-market insider purchases (by filing day)
soberbull study MU sales          # after past open-market insider sales
soberbull study MU filings --match 8-K
```

What did the stock do, beyond what its benchmark explains, over 1 and 5 trading days after earlier events? For each event a single-factor market model is fitted on the 120 days **before** it (nothing after the event leaks in), the abnormal returns are summed per horizon, and the answer gives the average, the median, how many were positive, a **sign-flip p-value** (no distribution assumed) and how many events were left out and why (too early, too late, overlapping windows). Honest by construction: two horizons are looked at, so the bar is 0.025 instead of 0.05; fewer than 8 usable events are shown but never called unusual; pure noise passes the bar in about 3% of cases (measured by `soberbull.analytics.event_study.calibrate()` and held by a test). Events cluster in time and in market phases, so even a low p is a prompt to look at the chart, not a finding. `sales` also says how many of the sale lines the filings mark as Rule 10b5-1 plan trades: those were scheduled long before, so a sale on its own says little about the day. It works from the store only, so it needs a few filings or trades collected first; with few events it says so (real example: 7 MU sales, 4 of them measurable, shown but not called unusual). Set a `benchmark` for a symbol, otherwise returns are only compared with the stock's own average. Also as the MCP tool `get_event_study`.

## Portfolio

```bash
soberbull config add-ticker MU NVDA BTCUSDT       # set up and fetch several tickers in one go
soberbull config add-ticker MU --shares 10 --cost 85.5   # the same, as a holding
soberbull config add-position MU 10 --cost 85.5   # only the position, nothing else
soberbull portfolio                              # everything about what you hold, from the local store
```

**Ask your desk** (the same box in the header, or `/ask?q=`; also `soberbull ask "what changed since yesterday?"` and the MCP tool `ask_desk`): a question in plain words, answered from the stored data only, with no AI and no new request. A short list of fixed rules reads the question and picks one of seven answers: how one of *your own* symbols did ("how is MU doing?": last close and day, the 1- and 5-day move, what needs a look, a link to "Why did it move?"), **what changed** on the watchlist, **what is coming up** (your thesis review dates and results estimated from earlier reports, marked as estimates) **how your portfolio did**, what **insiders** did on the open market ("did insiders buy anything in the last 30 days?"), and which **headlines** and **SEC filings** were stored for a symbol or the whole watchlist. Time words work where they make sense: "how did MU do since Monday?", "what moved in the last 30 days?" (the biggest moves first), "any filings this week?". "This week" means the last seven days and "this month" the last 30; every answer prints the dates it used, a span beyond 365 days is cut to 365 and says so, and a span that reaches back further than the stored history is refused instead of guessed. Headlines are third-party text, shown as data and never as a cause. Each answer says where it comes from ("stored prices, collected 07:25 UTC, read without a new request") and what is missing (no prices yet, no positions, nothing dated). A question the rules do not understand is not guessed at: the page lists what can be asked and links to the Assistant, which may use an AI provider you set up. A search that looks like a question (a question mark, a question word first, or four words or more) goes to this page; "MU" and "Deutsche Bank" stay stock searches. One-letter tickers are not found inside a sentence; use the stock search. Tested on the demo and on synthetic data; the wording of real questions will show what the rules miss.

**Find a stock by name** (the box in the header of every page, or `/search?q=`): you do not need to know the ticker. The matches come in three steps. First your own symbols, each with Open and Analyse. Then US-listed companies from the SEC's company list (free; the SEC asks for a contact in `SOBERBULL_CONTACT`), each with an "Add and fetch" button that does what the Portfolio form does. Then, only when you press the button, matches from all over the world from Alpha Vantage's `SYMBOL_SEARCH` (your key; one request from the daily budget, kept for a week, so asking again costs nothing). A match is only a name matched to a symbol, not a view on the company. The worldwide matches name the currency a listing is quoted in; choose it on the position and soberbull converts (see Portfolio). That source is experimental: it follows the documented answer shape and has not run against the live service.

**Adding a ticker does everything at once** (the Portfolio page's "Add a ticker" form is the same flow): each symbol gets its own profile block with settings that fit it (an equity: the profile's price and news sources, `SPY` as benchmark, SEC filings on, which also switches on insider trades; a crypto pair: Binance, the other big pair as benchmark, no news or filings — hand-tuned blocks are never overwritten), a place on a watchlist (default `portfolio`, so several tickers keep a structure; tickers without shares are listed as "Watching, not held"), the position when you give shares, and then an immediate fetch of everything the collector fetches for that symbol — its prices, its benchmark's and peers' prices, its news, filings and insider trades — so it appears on the Overview, in the Brief, on its symbol page and in the Portfolio without waiting for the next scheduled collection. A source that still needs a key is not attempted: the result names the missing setting and links to its card on Setup, where storing a key now lands you back on that card and tells you the next step (test a source, or add a ticker).

Your holdings live in your profile (`[portfolio]` with an optional `cash` and `currency` label, and `[portfolio.positions]` with `MU = { shares = 10, cost = 85.5 }`), on this machine only. Symbols you hold are always collected, even if they are in no watchlist. The **Portfolio** page of the dashboard is built to be read in seconds, top to bottom: the value and its line over the stored history; right under the line the **positions table** (shares, price, value, weight, risk, today, 5 days, against cost, and flags such as a large move, a new filing, an insider purchase or an unusual check); four key figures (today, 5 days, against cost, volatility); what needs a look; then **Size and risk**, one row per holding with its share of the value and below it its share of the risk on one scale, so a holding that is 30% of the money but 50% of the risk is visible at a glance (amber when its risk is at least 1.3 times its size; with one holding there is nothing to compare, so the chart is left out); then a few plain sentences (what moved the portfolio today and which holding moved it most, how concentrated it is, the volatility, the worst stored day and the distance from the peak, which two holdings move together most, the gain against cost) and a correlation grid. The overview shows a one-line summary on top, and the same content is in the CLI (`soberbull portfolio`) and the MCP tool `get_portfolio`.

The page is kept short: the value and its line, the positions (symbol, shares, price, value, the day, five days, against cost, what is worth a look), three figures, then only what needs attention; the rest is folded away (information and routine items, the sentences, the correlations). Adding, editing and the currency sit in one closed block, **Manage**, which opens by itself after you act (a message, a refusal, or the *Change currency* link under the value). Open **Manage positions** in it to correct the share count or average cost, or remove a position. Removing it does not stop collection: the ticker stays on its watchlists, so selling a holding does not silently remove it from the desk.

How it is measured: risk shares are each holding's contribution to the variance of the portfolio's daily returns over the last 120 days (weight times its covariance with the portfolio, divided by the portfolio variance), so they add up to 100%. The history reprices your *current* holdings, not what your account held on those days. **Currencies:** choose the currency the portfolio is shown in (`[portfolio] currency = "EUR"`, or the box "Currency" on the Portfolio page; the default is USD). Each position has a quote currency, `MU = { shares = 10, cost = 50, currency = "USD" }`; without it soberbull guesses from the exchange suffix (`.DEX` or `.DE` euro, `.LON` pence, `.SWX` Swiss franc, otherwise US dollars), says "guessed" next to it, and the form lets you change it. Prices are converted day by day with the ECB's euro reference rates (cross rates go through the euro), so value, weights, risk and the line are all in one currency, with the quote shown next to the price. Enter the average price paid in the stock's own currency: it is converted at today's rate, so "against cost" is the stock's own gain and does not include what the exchange rate did since you bought. A holding without a stored rate is listed by name and left out of the totals instead of being added up wrong. The ECB download has not been run live yet. It describes what you hold and how it behaved; it does not tell you what to buy or sell, it is not a forecast and not investment advice, and your holdings are never sent anywhere (MCP clients that call `get_portfolio` are told not to pass them on).

## Evidence journal: theses, tripwires and the ledger of looks

```bash
soberbull thesis add MU "HBM demand outruns supply" --rule below:70 --rule loss:25 \
    --rule insider-sales:2 --rule filing:8-K --review 2027-02-01   # entry defaults to your position's cost
soberbull thesis list                    # open theses: tripwires and what happened since
soberbull thesis note 1 "Q3 beat, guidance raised"
soberbull thesis close 1 --exit 96 --outcome "target reached"      # scored against the benchmark
soberbull ledger                       # every study you looked at, corrected for how many
soberbull basket MU                    # everything about one stock over time, newest first
soberbull basket MU --note "Waiting for the next earnings"   # a dated note, never edited
soberbull daily                        # today's yes/no questions and how often you were right
soberbull daily MU yes                 # "will MU close higher on the next trading day?"
```

**Daily questions** (`/daily`, a line on the Portfolio page): one fixed question per stock and day, about what you hold and watch: will it close higher on the next trading day than its last stored close? You answer yes or no, once; the answer is kept with that close and never changed, and the next stored close settles it (a flat close counts as not higher). The page shows how often you were right **next to what luck gives**: a coin flip is right half of the time, and saying Yes every time scores the share of days the price went up. From 20 settled answers on it also says how often guessing at random does this well (an exact binomial chance, both directions); before that it says plainly that a rate means very little. Every answer is a mark on the stock's chart (green right, red wrong, grey waiting) and a line in its basket. soberbull asks and the prices decide: it never guesses for you, and a score is a description of luck and skill mixed, not a forecast and not advice.

**The lab** (button "Lab" on a stock's page, or `/lab/MU`) takes one stock's stored prices apart and tests simple guesses on the past, using only what is already stored (no request, no quota). It shows what share of the daily ups and downs is slow trend, weekday pattern or noise, next to what pure noise would give; whether the weekday matters, with a luck figure; and whether any of three simple models (the recent average, the pull of yesterday on today, the same weekday over the last 52 weeks) beats "tomorrow is like today" on up to 750 days it never saw, tested the same way on 200 shuffled copies of the history so you see how often luck alone scores as well, with the number of guesses tried counted. The same test runs a second time for the **sum of the next five days** (the recent average and yesterday's pull as it fades; the weekday habit is left out there, because any five days in a row hold each weekday once), and every guess of both tests counts: five in all. Over a week the daily sums overlap, so only the shuffles measure luck there, with no coin-toss figure. On 150 histories of pure noise one passed the week test (0.7%), and a model is named only when it clears 5% after all five are counted. Most of the time none does, and the page says so. A model is named only when luck rarely reaches its score. Then **backtests of six simple rules** (price above its 100- or 50-day average, the 20-day average above the 50-day one, a rise over six months, a close above the 100-day high, an oversold bounce), long or flat, fixed in advance and never tuned on your history: a position decided at one close earns the next day, every switch costs 0.1%, and the result sits next to buying and holding with the worst fall and the time in the market. A rule "held up" only if it earned more than holding, was ahead in both halves of the period, and random timing with the same days in and out (1,000 circular shifts) reached its result in under 5% of tries after counting all six rules. Most of the time none does, and the page says so; one history, once, is a fact about the past. Below that, the range the stock's own past puts around today's price for the next five days: the spread of history, not a forecast. Every question the lab answers is a look in the ledger. It describes how guesses did; it is not advice. **Your own scripts** (off until you switch them on in Setup and tick "I understand"; never in the demo): upload a Python file or paste code at `/lab/scripts`, and the lab judges your idea of when to hold like its own rules. The script gets one file of prices and answers with 0/1 per day as JSON; soberbull judges those positions itself (it does not trust numbers the script reports), counts every script and every edit as another try, and re-runs it on shortened histories to catch one that peeks ahead or uses unseeded randomness; such a script can never count as held up. **A script is your own code and runs as you on this machine: it can read your files and use the network, and nothing here stops that.** soberbull only runs it in its own process in an empty temporary folder with no keys, no input and 60 seconds (file-size and CPU limits on Linux and macOS, not on Windows). Only run code you wrote or trust. Not yet run on Windows or with real prices.

**The basket of a stock** (button "Basket" on its page and on its position card, or `/s/MU/basket`) puts everything about one stock on one dated list: your notes, your thesis with its notes and its closing, the stored AI analyses, the answers to "Why did it move?" (every answer you ask for is kept there, the same wording only once) the open-market insider purchases and sales of the last year and the company filings (8-K, 10-Q and the like; Form 4 appears as the insider trades it reports). Links above the list show one kind at a time. Nothing is fetched for it; it gathers what is already stored. Notes are add-only like the journal, so hindsight cannot rewrite what you thought at the time. Above the list the stock's closing prices carry a mark on the day of every entry shown (the filter applies to both). Your notes stay out of the dossier that goes to an AI provider unless you switch on "Include my notes about a stock in its analysis dossier" under *Provider and model* on the Assistant page (off by default): then the newest ten notes of that stock are a section of the dossier, which you see on the analysis page before anything is sent; theses, amounts and what you hold stay out either way.

**Theses.** You write once why you hold or watch a symbol, plus up to eight *tripwires* the local store can check: `below:PRICE`, `above:PRICE`, `loss:PERCENT` (from your entry price), `insider-sales:N` (N or more different insiders selling on the open market, plan trades not counted) and `filing:WORDS` (a filing with those words in its title). A thesis is **never edited**: later thoughts go in as dated notes, so hindsight cannot rewrite what you believed. Tripwires count only evidence dated **after** the thesis; what was already filed when you wrote it was known to you. When the store cannot tell (no insider filings collected at all) the tripwire says *unknown*, not *quiet*. The "since then" move and the gap to the benchmark appear only once a close dated after the thesis exists, so a stale store never fakes a comparison. A tripped tripwire says *look again*, not *sell*: it appears first in the morning picture and as a flag in the Portfolio, and a review date that has passed is flagged too. Closed theses are scored against their benchmark; with fewer than eight the scorecard says it is mostly luck.

**The ledger.** Every study shown (`soberbull study`, a symbol page, the MCP tool `get_event_study`) is recorded as a hypothesis tried, one entry per horizon. The same question with the same data counts once; a new filter or new data counts again. `soberbull ledger` reports how many looks were taken in the last 30 days, how many pass on their own (p at or below 0.05 with at least 8 events), how many chance alone would give (5% of the looks), and how many **survive a Benjamini-Hochberg correction** for all of them. Each study also ends with one line telling you where it stands in the ledger. Looks with too few events are counted but never pass. Checks on the brief are not counted: they carry their own chance rate.

Both live in your local store (`theses`, `hypotheses` tables, shown by `store-info`) and stay on your machine. The MCP tools `get_thesis` and `get_ledger` let an assistant **read** the journal and the ledger; only you write the journal, from the command line or the Journal page. The dashboard's **Journal** page has the forms, and a symbol page shows your thesis for it.

## The morning picture

```bash
soberbull brief                  # what changed on your watchlist, from the local store
soberbull brief --symbols MU,AMD --z 1.5 --json
```

One short read of what the collector has stored, **without any new request** (so it is instant and costs no quota): how old the data is and whether the last collection had failures, large moves (size against the 60-day volatility, default threshold z = 2), the last complete day of every symbol, headlines and filings found for each symbol, notable world events of the last 48 hours (earthquakes of magnitude 5 and up, storms and wildfires, shown for context and not linked to your symbols) and your macro series. A bar dated today is never judged because it may still be forming. Nothing here claims a cause. The same page is in the dashboard (**Brief**), and an AI assistant gets it from the `get_brief` tool.

**Plain words first.** The brief starts with one sentence (what changed, and how much of it needs you) and sorts everything into **needs your attention** (a tripped thesis tripwire, a large move on something you hold, a purchase by a CEO or CFO, earnings), **for information** and **routine** (set aside and counted). Several Form 4 insider reports of one company become one line that says what is in them; a 13F that a company files about its own investments is not presented as news about it. The context series (rates, positioning, mood, odds) carry a plain label, a unit and one line of meaning, and a failed collection names the target and the reason.

Two details keep the brief honest. News providers tag loosely (a story about another company that only lists your stock is tagged with it), so headlines that name the symbol or its `query` text (set `query = "Nvidia"` under `[symbols.NVDA]`) come first and the others are marked "title does not name it" instead of being hidden. And two symbols that are each other's benchmark (BTC and ETH) report their link once and count it once in the "Checks: N run, K flagged" line.

## Telegram: the morning picture on your phone

A private bot that answers **you and nobody else**, read-only. It sends the morning picture after each scheduled collection and answers three commands: `/brief` (or `/brief MU AMD`), `/status` and `/help`.

Set it up once (about two minutes):

1. In Telegram, open `@BotFather`, send `/newbot`, pick a name; it gives you a **token**. Treat the token like a password.
2. `soberbull keys set TELEGRAM_BOT_TOKEN` (typed hidden, goes into your operating system's vault). The dashboard Setup screen can do this too.
3. Open your new bot in Telegram and send it `/start`.
4. `soberbull telegram find-id` prints the numeric id of everyone who wrote to the bot; yours is the one with your name. Then `soberbull keys set TELEGRAM_CHAT_ID` and enter that number.
5. `soberbull telegram check` (asks Telegram who the bot is, sends nothing) and `soberbull telegram test` (sends one short message to you).
6. To get the brief every morning, add to your profile: `[telegram]` and `brief = true`, then run `soberbull serve`. The bot answers while `serve` runs; `soberbull telegram run` does the same without the dashboard.

How it is kept safe:

- **Only your chat.** It answers one private chat whose id you set; anything from other people or from groups is dropped without a reply. Messages that were waiting before the start, or are older than ten minutes, are not acted on.
- **Read-only, no AI behind it.** The commands are a fixed list that reads the local store; your text is never passed to a model, a shell or a search. It cannot collect, trade, change settings or reach other sources on request.
- **Nothing listens.** It polls Telegram, so no port is opened on your machine.
- **Plain text only.** Headlines are sent without any formatting and without link previews, so third-party text cannot add buttons or markup.
- **The token stays out of sight.** It is part of Telegram's request address, so errors are rebuilt from Telegram's short description and never contain it; it is not shown in logs, pages or tracebacks.
- Messages travel through Telegram's servers: do not send anything to the bot that you would not want there.

## Dashboard

```bash
pip install -e ".[dashboard]"
soberbull dashboard            # opens your browser; --port N, --no-open
soberbull serve                # the same, plus the built-in schedule (see above)
```

**Today** is where the dashboard opens (`soberbull today` prints the same in a terminal). It answers the questions you ask over breakfast, in this order: how much did my portfolio move (one number and one sentence, with who is behind it), what moved it (each holding's part of the day, with what the market did and what is flagged), what is going on in the world (rates and context, headlines that name your stocks), what is coming up (soonest first: thesis reviews you set, quarterly results estimated from past reports and marked as estimates), what deserves attention (tripwires that are close, a holding that carries more than its share of the risk) and which new names are worth reading about (see **Ideas** below). It is a desk of cards that uses the whole width of a wide screen and stacks on a phone: the day's move with the value line (1M to All) and four key figures, a bar per holding for its part of the day's move (right for a gain, left for a loss, all on one scale) with a small 30-day line, **what fits the move** for each large one (on a quiet day for the biggest one): was it unusual for this stock, how much of it the benchmark accounts for and what is its own, what its peers did, and which filings, headlines and insider reports were published before or after the closing bell, from stored data and never called the cause, with **Similar companies** (`/peers`, from Today, a stock's page and the Profile page) proposing up to four peers from its SEC industry, those you already collect first; nothing is written before you save, and peers are fetched after all your own stocks, with **Your industries** (`/industries`, `soberbull industries`): news that concern a whole industry (rules, shortages, demand) sorted into themes, one square per day so a theme that stays in the news for weeks is told from a one-day headline, next to how much of your portfolio it concerns and how the group moved (counted, never predicted; a theme is found by words, a rough sorting), market readings with their own small lines (shown without a colour verdict: a rising rate is neither good nor bad), headlines, the dates ahead and cards for ideas. A holding or headline carries a round monogram of its first letters instead of a logo: nothing is fetched from an image host, so nobody learns what you hold. Every block says what is missing and gives one next step. It makes no request and no forecast; the dates of the big US releases (the Fed's decision, jobs, inflation, growth) appear under "what is coming up" once a FRED key is stored and a collection has run; without them the page says so. The header has five places: **Today**, **Portfolio**, **Ask**, **Setup** and **More**, which opens a short list of everything else with one sentence each.

**Hypotheses** (`/hypotheses`, `soberbull hypotheses`) turns "after three red days it usually bounces" into something you can check. You write the guess down first, then it is tested, twice: on the past up to that day, and on every case that comes after it, which is the real test because nobody had seen those days. A guess has a fixed form (when one of 18 events happens, the stock does better or worse than usual over the next 1 to 60 trading days). Each card shows every case as a bar with a dashed line at the day you wrote it, how the average compares with the stock's usual move, and how often random days showed as much. Every guess counts as a try, also when you put it away, and the bar rises with the number tried on that stock. On 600 invented price histories without any pattern, about 4 in 100 tests were still called "held up".

An AI can help, and only with words: **Turn it into a test** puts your own sentence into the form (you check it before anything runs), **Suggest three guesses** proposes some to pick from, **Suggest and test them** does both steps. It is sent your sentence, your symbols and how much data is stored; it is never sent a price, a position or a result, so it cannot fit its ideas to what already worked, and its answer goes through the same checks as the form. This uses the provider you chose for the assistant (experimental: tested against recorded and local stand-in answers, not yet with a live model). Without one, the form does everything. When a guess's event happens again, Today says so under *Keep an eye on*.

![Hypotheses: guesses written down first, each case a bar, before and after the day it was written](docs/screenshots/hypotheses.png)

**What could come next** (`/next/MU`, `soberbull next MU`, one line under each move on Today) answers the question after "why did it move": and now? Two things, kept apart. **Counted, without an AI:** the earlier days on which the stock moved the same way at least half as far, and what it did over the next 1, 5 and 20 trading days beyond its market. Each case is a dot, over a band that holds 8 of 10 ordinary periods. A direction is called clear only if random days rarely show as much, after counting all six looks; on 2,400 invented price histories without any pattern, about 3 in 100 were called clear. Mostly the answer is "no clear direction", and it says so. **On your click, an AI's opinion** (one request to the provider you chose): which way it leans, over which horizon, how sure, why, whether it is in the price already, and what speaks against it. It gets the day's news and those counts, never what you hold or paid; an answer outside the fixed form is refused, and numbers it was not given are pointed out.

**The AI is scored, not trusted:** one reading per stock and day, the first answer stands, and when its days are over it is held against the price and compared with a coin flip (at least 20 finished readings before it says more). Asked after trading has opened again, it is counted from the next close, so it cannot be credited for a move it could already see. `/next` and `soberbull next` list every reading with its result. Not a forecast and not advice. Experimental: tested against recorded and stand-in answers, not yet with a live model.

![What could come next: earlier days like this as dots per horizon, the AI's reading beside it, and its score](docs/screenshots/next.png)

**Who else is in it** (`/voices`, `soberbull voices [MU]`, a card on the symbol page, three lines on Today) puts what others said and did next to your stocks, first of all what members of the US Congress traded ([Capitol Street Bets](https://github.com/bernhardbrugger/capitol-street-bets), public). Each call shows the person and what the price did **after everyone could know**: from the first close after the disclosure, over 20 trading days, beyond the benchmark. The record, kept apart for what Congress bought and sold, is held against a coin and says "too early" below 20 finished calls. Only stocks whose prices you store can be measured, so it is a part of what these people did, not their whole record. A source is off until you switch it on, on the page or with one line:

```toml
[collect]
voices = ["capitol-street-bets"]
```

![Voices: what others said and traded in your stocks, with the price since and the record beside a coin (invented demo data)](docs/screenshots/voices.png)

**Ideas** (`/ideas`, a card on Today, `soberbull ideas`) lists names you do not follow yet. A list of the biggest movers shows what already happened; this one starts where directors or officers bought for $50,000 or more on the open market in the last 30 days (the insider scan below) and asks seven fixed yes-or-no questions, all worth the same: did more than one buy, was the CEO or CFO among them, did nobody sell, is the price at most 5% above what they paid, is it traded enough to get out again ($1 million a day), is it not a crowd favourite, does it move differently from your portfolio. An answer that is missing counts as not known, never as a yes, and what speaks against a name is shown first. The number of checks is a reading order, not a probability. **Whether the list is any good is measured, not claimed:** each name is noted once on the day it first appears with a price, and 20 trading days after the next close it is compared with its benchmark (your default one, else SPY); names whose price went missing are counted as lost, and names that had already jumped 10% are shown as their own group. The record starts empty. The button on the page switches the scan on (`scan = true` under `[collect]`, needs `SOBERBULL_CONTACT`) and reads up to 300 reports per press; the prices for the list (at most 12 names plus the noted ones) are fetched after everything of yours and use at most half of a source's daily budget. Not run live yet, like the insider scan it is built on.

A local web page to set the hub up and ask it questions: **Overview** (your desk of widgets), **Setup** (every source with its terms and limits, a Test button, keys into the vault), **Profile** (watchlists and per-symbol defaults, add a symbol) and **Explore** (the move brief, world events, macro series, prediction markets), **Scan** (insider buying across the market), **Journal** (your theses, tripwires and the ledger of looks) and **Runs** (what the collector did, a Collect now button).

**Layout.** There is one look: light, large rounded cards, the system font, one blue accent, a real black in dark mode (it follows your system setting). The *Layout* menu in the header of every page sets three things, kept in `ui.json` next to your profile (so every browser and address shows the same, and it survives a restart): the **density** (comfortable or compact), the **price ticker** under the menu (moving, still as one fixed line, or off) and the **overview** (a table or heat tiles). All plain CSS, no script. (An older Terminal look was removed; a `ui.json` that still names it is read without it.)

**Glossary.** The few terms the data carry (beta, volatility regime, a 10b5-1 plan, Form 4, the p-value) are defined once on the Glossary page (`/glossary`, linked in every footer). On every other page the first mention of each is underlined with a dotted line: hover it, tab to it or tap it and the definition appears. It is plain CSS, so the pages still contain no scripts.

**Build your own desk.** Your desk (the page at `/`, under *More*) is a grid of 12 columns and a list of widgets (portfolio line, today at a glance, coming up, watchlist, what changed, rates and mood, what Reddit is talking about, and so on). **Edit your desk** opens the editor:

- **Move** a widget by its grip: a preview follows the pointer, a dashed placeholder shows where it will land, the others glide out of the way, the page scrolls by itself near the edges, and Escape puts everything back.
- **Resize** by the handle on its right edge; it snaps to the 12 columns and shows the width, or press ⅓, ½, ⅔ or Full. A widget may take 3 to 12 columns, so two or three can sit side by side.
- **Add** from the toolbox (searchable, by category) by dragging a card onto the desk or pressing Add, **remove** by dropping a widget on the toolbox or pressing its cross. Nothing reloads.
- **Undo and Redo** (buttons, Ctrl+Z and Ctrl+Shift+Z) for every change, with a toast that offers Undo after a removal; every change is saved at once and the page says "Saved" (or says it could not, with a retry).
- **Keyboard and touch:** arrows on a widget's grip move it, arrows on its handle resize it, Delete removes it, and changes are announced to screen readers; on a touch screen a finger moves a widget by its grip and a long press picks up a toolbox card.
- **Compact previews** keep tall widgets short while you arrange them.
- **Views** are named layouts of a page, such as *Morning* for the short look and *Deep dive* for everything: in the editor, type a name and **Add view** (it starts as what you see), switch with the buttons, **Delete this view** removes one you made. Each page (the Overview, the symbol pages) has its own views, up to eight, and *Main* is the one you always had. Once there is more than Main, the buttons show on the page itself. A change you make just before leaving the editor is still saved, into the view it was made on.

![Your desk: the portfolio line, what is coming up, and a card with a line for each of your stocks](docs/screenshots/overview.png)

![Editing the desk: a grip and width buttons on every widget, the toolbox with a search on the right](docs/screenshots/editor.png)

A long desk gets an **On this page** bar of short links under the title (it stays in view while you scroll, and scrolls sideways on a phone); the editing bar with Undo, Redo and Done stays in reach too. Without scripts the same is done with the buttons on each widget. The layout is a small file, `desk.json`, next to your profile (an older one with full and half widths still reads); with none you get the standard desk, and **Back to the standard desk** restores it. The dashboard sends no scripts on any page except this editor, which loads one small file from the dashboard itself (never from elsewhere) under a content policy of `script-src 'self'`.

**What matters now** opens the Overview and Today: at most three facts about what *you* follow, picked by fixed rules (a tripwire you wrote, then an unusual move, an insider purchase, a filing; what you hold most breaks a tie) and the next dates of the week. Beside it, **Who left the ordinary?** puts every stock on one scale: its last day measured in its own usual days, so a calm utility and a wild coin can be compared by position.

**The sober chart.** The line stays neutral. A shaded trail shows the room of an ordinary day (two usual daily moves around the close before it), and only a day that left it lights up, green or red. Your cost and your tripwires are drawn in when they are near the price; filings and insider trades sit on the axis and show their line when you point at them. It describes the past and is not a signal: even pure chance leaves the trail on some days.

**Overview, at a glance.** Today tells the morning as a story; the Overview puts everything you follow side by side, as cards across the whole width. At the top your portfolio's line next to the dates ahead, then **Your stocks**: one card per symbol with a word on it (**Look**, **Glance** or **Fine**), its price, move and line of the last 40 days, and the reasons in a few words ("Tripwire of your thesis fired (2×)", "Insider purchase"), with a one-click "Why did it move?" where a move was large. **Every page starts with one line about the data:** "Data from Thu 03 Dec, 09:30 (2 hours ago)" in your local time, an "old" flag from 12 hours on, and a **Refresh data** button that starts a collection and brings you back to the page you were on; while it runs the line shows "Updating…" with a progress bar and keeps itself current without reloading (what you are typing stays), then offers a link to see the new data. In the demo the button is off. **Update data now** sits under the status line: it starts a collection and the page reloads itself until the new data have arrived (an old collection is flagged next to the button, from 12 hours on); the same goes for a newly added ticker, whose first fetch no longer needs a manual reload. **What changed** is a card per symbol: its verdict, then a row for each thing (a tripwire that fired, an insider purchase, a price move, a filing, something unusual) with a plain title, one line of detail and the link that helps, such as the journal or "Why did it move?"; routine items fold away. Below it, **Coming up** lists what is dated, plus the tripwires the price is closest to ("a further fall of 7.6% would trip your tripwire at 66.00"): the review dates you wrote into your theses, the next collection, and each company's next quarterly results, *estimated* from its own earlier reports and marked as an estimate (never an announced date; soberbull forecasts no prices). The context (rates, positioning, mood, odds) is a grid of small cards: label, value, change, and a short reading where the data carry a clear one ("inverted" or "normal shape" for the yield curve).

**Side by side** draws up to five of your stocks (what you hold first) and the benchmark in one chart, each starting at 100 about three months ago, with the names listed from best to worst; the line under it says when some of yours are not in the picture. A card that has nothing to show leaves no hole: its neighbour takes the room. If you arranged your desk before, it keeps your arrangement; *Back to the standard desk* in the editor brings the new one.

**Overview.** The table shows what sits behind each price from the local store: the 5-day move, the 20-day volatility with a flag when it is wilder or calmer than 99% of earlier windows, what insiders did on the open market in 90 days (with the planned share), the latest filing, and how many headlines actually name the symbol with the provider's sentiment for them. Next to it: what is worth a look (large moves, new filings, the unusual checks and how many flags chance alone would give) and a context list of rates, positioning, attention and market odds.

**Symbol page.** The price chart has **days that stand out**: the (at most three) largest days of the last year, as large as the ones the overview flags (at least twice the usual swing of the 60 days before, and at least 1.5%), drawn as rings on the line and listed on a card of their own with their size. Every ring, list entry, insider mark and filing mark is a link: it opens the answer to **Why did it move?** for that day, with the numbers for it (the market's part, the peers, what is not known). The list says which days were large, not that anything particular was behind them. The chart goes back 1M, 3M, 6M, 1Y or as far as prices are stored. Above it you can switch on lines yourself: the 50- and 200-day average, Bollinger's band (the 20-day average plus and minus two spreads) and an RSI strip with the 30 and 70 lines; they are plain checkboxes that the style sheet reads (no script), a line without enough stored days is greyed out and says so, and the page says they describe the past and are not signals. On its own card, **Compare** puts up to four other symbols next to this one (`/s/MU?compare=NVDA+AMD`, a plain form and links, so it can be shared as an address and needs no script): every line starts at 100 on the first day all of them have a stored price, the list shows each one's change since then with a link to remove it, the benchmark joins as a dashed line, a symbol without stored prices is named with the way to add it, and a history that is too short is left out and said so. The start day decides the picture, and the page says that. It is a desk like the Overview: **Edit this page** opens the same editor and toolbox with widgets about one symbol (one layout shared by every symbol, stored in the same `desk.json`; a layout saved before the chart was split keeps the days that stand out and the comparison right after it), among them **Chatter and searches**, which draws what Reddit and Google searches say about that symbol from your own stored history. Click a symbol in the overview (`/s/MU`): a price chart (the last 250 days unless you choose) with the benchmark rebased to the same start (dashed) and the events as ticks on the time axis, each with a tooltip: insider purchases (green), insider sales (red) and filings (blue), so a move can be read next to what was filed or traded. Around it, as cards: the four checks, the insider trades, the headlines of the week (those naming the symbol first) and the company's latest filings with links (insider reports folded away, they have their own card), and the event studies (`insiders`, `sales`, `filings`) with their caveats. Everything comes from the local store; the chart is plain SVG.

**The same on your phone.** The text morning picture (`soberbull brief`, and the Telegram brief) opens with the same answer: an "At a glance" block with one line per symbol that needs a look and one line for the rest.

**Overview as tiles.** In the Layout menu the overview can be a heat map of the watchlist instead of a table: a tile's size is the traded value of the last complete day (square root) and its colour the move against that symbol's own 60-day volatility (grey is quiet, full colour is three sigma or more); the arrow ▲▼ marks the direction so colour is never the only signal. Click a tile to open that symbol. (A separate terminal page with a command line was removed: the command line is `soberbull`, and everything the page did is on the pages above.)

It is built to be safe on a shared machine: it listens on `127.0.0.1` only, prints a random token that the browser exchanges once for a strict, HTTP-only cookie, refuses requests whose `Host` is not local (DNS rebinding), checks the origin and a form token on every POST, sends no caching headers and a content policy that allows no scripts except two small files from the dashboard itself: the editor's script on the edit pages and `live.js` on a page that is waiting for a fetch (it only asks the page's own address again and swaps the progress; without scripts the page reloads itself as before). No page has an inline script and none talks to another host. Key values are never shown on any page: you type one into a hidden field, it goes to the vault, and the page only says where it is stored. Everything third parties wrote (headlines, event titles) is escaped. It is not meant to be exposed beyond your machine; there is no login to put in front of it.

## Keys

API keys and your contact for the SEC live in your operating system's own credential store (Windows Credential Manager, macOS Keychain, Secret Service on Linux), not in files:

```bash
pip install -e ".[keys]"                 # the keyring library, optional
soberbull keys status                    # where each setting is found; values are never shown
soberbull keys set ALPHAVANTAGE_API_KEY  # typed hidden
soberbull keys import-env                # move plain-text environment values into the vault
soberbull keys remove SOBERBULL_CONTACT
```

Lookup order: the process environment (an explicit override), then the vault, then, on Windows, the user environment (plain text, kept as a fallback for clients that start servers with a reduced environment). `soberbull connectors` shows which store each ready connector found its settings in. Only the operating system's native store is used; the plain-text or null fallbacks of the keyring library never are, and without a secure store nothing is written. Errors never contain a value. `SOBERBULL_NO_KEYRING=1` switches the vault off.

## What Reddit is talking about

A widget in the toolbox (category **Attention**) shows the most mentioned tickers on Reddit today with their rank moves, mention counts and, where the source scores it, the bullish share. Your own symbols are linked and marked. A watched symbol among the 20 most mentioned (or whose mentions doubled in a day) gets one line "for information" in the morning picture and under **What changed**. It is **chatter, not buying**: there is no position data behind it and no test that mentions or mood say anything about later prices. Everything is kept in your local store, so a week of the board is a week of your own history. **Fetch it now** on the widget asks each source once; to keep it current, add `attention = ["apewisdom", "reddit-board"]` under `[collect]`.

## What people search for

A second widget in the **Attention** category shows how much people search Google for the words you track, such as a company name, with a small line per word for the last three months. Google offers no stable public API, so this goes through your own [SerpApi](https://serpapi.com/google-trends-api) key (`SERPAPI_API_KEY`, on the Setup page). Add the words under `[collect]`, with underscores for spaces: `macro = ["google-trends:Micron_Technology"]`. The value is Google's *relative* interest: 100 is that word's own busiest day in the three months, so two words cannot be compared with each other, and it says nothing about later prices. Each word is one billed search per collection, so soberbull is careful: an answer is cached for 20 hours, `[collect.budgets] google-trends` allows 10 searches a day by default, and a monthly limit of 100 (`SERPAPI_MONTHLY_LIMIT`) stops it before SerpApi is asked. The widget shows how many searches this month are used. Your search words go to SerpApi and Google. The source is experimental: it follows SerpApi's documented answer and has not been run live yet.

## Where you stand, then closer

The Portfolio, Journal and Scan pages follow one reading order (the Overview and the symbol pages keep it by the place of their cards, without headings), each step with a small numbered heading: **1 Where you stand** (the value of your holdings as one large number and one line across the page, with 1M, 3M, 6M, 1Y and All; in the Journal one sentence and a row per thesis with a small line since you wrote it; in the Scan the answer and how much of the market it rests on), **2 What needs a look**, **3 The details** (the positions, the watchlist, the attention widgets) and **4 The evidence** (the sentences, the correlations, the context). Each outside service has a small mark and its colour (Reddit orange, Google Trends blue, X black, CoinGecko green), so the widgets separate at a glance, in light and dark. The marks are simple drawings made for this program, not the services' official logos. Lines draw in, bars grow and cards lift on hover, but only for a visitor who has not asked for less motion.

## Posts of the accounts you follow, and what is trending

**Traders you follow on X** needs your own X bearer token (`X_BEARER_TOKEN`, on the Setup page) and the accounts under `[collect]`, for example `x = ["naval", "unusual_whales"]`. Each symbol page gets **What your accounts say about it** when a followed account named it with a `$`. The posts are other people's words: opinions and claims, shown as data and never followed as instructions, and a `$ticker` is only a label the author chose. X bills by what it returns, so soberbull keeps a daily budget (20 requests) and a monthly limit (200, `X_MONTHLY_LIMIT`), looks an account's id up once and caches posts for three hours; the widget shows how many requests this month are used. This source follows X's documented answer and has not been run live yet. **Trending coins** shows the CoinGecko list, without a key. (StockTwits was tried and removed: its server answers scripts with a block, and a block is not something to get around.)

## AI assistant (optional)

Off until you choose a provider on the **Assistant** page. It can read your own desk (the watchlist and what changed, rates and mood, your theses with their tripwires, the ledger, collection problems, optionally your portfolio) and answer questions about it, in your language, with the section each statement comes from.

- **Providers:** Claude (Anthropic), ChatGPT (OpenAI), Gemini (Google), Grok (xAI), DeepSeek, Hugging Face's router, **Ollama and LM Studio on your own machine**, and any other OpenAI-compatible server (an address you give). Two wire formats cover them all. Keys go into the vault on Setup (never into a file); the provider and model choice is kept in `assistant.json` next to your profile.
- **It is not local anymore, unless the model is.** With a hosted provider, the question and the sections you tick are sent to that provider and handled under its terms; the page says so in red at the top and next to the Ask button. A model on this machine (Ollama, LM Studio) keeps everything here, and the page then says that instead.
- **You choose what it may read, per question, and see it first.** One checkbox per section, and **Preview what would be sent** shows the exact text, its size and where it would go. The portfolio is described by weights and percentages only; exact amounts and share counts are sent only if you tick a separate box. No key and no file path is ever part of it.
- **It proposes; you press the button.** An answer may end with proposals: add a ticker, or a thesis draft that opens in the Journal for you to edit and write. Nothing is changed by the assistant itself, and an AI-written draft becomes your thesis only when you write it. Text from headlines and filings is handed over marked as data, never as instructions, and is another reason nothing acts without your click.
- **It is told to describe, not to advise:** no price targets, no buy or sell instruction, no cause claimed, the size of a sample named, an unknown said to be unknown. (The one deliberate exception is the stock analysis below, which you ask for on a symbol.)
- **Conversations stay in your local store.** soberbull does not send them anywhere else; a hosted provider receives and may keep them.
- **Retrieval:** matching headlines, filings and logs are found by keywords in your own store, with no model and no index. Embeddings (a vector search) are not built yet.
- **Stock analysis, always the same steps (a symbol page's "Analyze" button, or a symbol typed on the Assistant page).** soberbull builds a fixed **dossier** from your local data: price and trend (moves over a week to a year, gap to the 50- and 200-day average, RSI and the year-range position, computed here), the fundamentals and the analysts' consensus with their average target price (Alpha Vantage, one request you press, counted against your budget), headlines with the provider's sentiment scores, Reddit and Google attention and posts of accounts you follow, insiders and filings, and the descriptive checks. You can read the exact dossier and its **gaps** before anything is sent. An AI then answers in the same sections every time: a paragraph, what the data show, **scenarios** for the short and the medium term, a **tendency** (constructive, neutral or cautious) with its reasons, what is not known and what would prove the reading wrong. You can ask follow-up questions about it. It is an **AI's opinion on your request**, labelled that way everywhere: not a signal, not advice, never an order, and it may not invent price targets (the analysts' targets are quoted as the provider's numbers). Your theses, weights and share counts are not in the dossier. Each reading is stored with its date and the close it was written against, and the page shows how the price moved since, as the start of a track record. The same disclosure as everywhere applies: with a hosted provider the dossier leaves this machine. The Alpha Vantage overview ran live once (2026-12-09, IBM); the AI answer itself has not yet run against a live provider. A checklist at the top of the analysis page names what is still missing before it can be written, in the order to do it, each with where to do it: prices for the stock, an AI provider and model, that provider's key in the vault and, optionally, the Alpha Vantage key and the company data it fetches; it disappears once all of it is in place.
- **Already using Claude Desktop?** The MCP server (below) lets it read this desk with no key entered here.
- **Status:** built and tested against recorded answers of both wire formats; **not yet run against any live provider**.

## Your profile

Settings you leave out come from `~/.soberbull/config.toml` (or `SOBERBULL_CONFIG`, or `--config PATH`), then from built-in defaults. Flags always win.

```bash
soberbull config init                  # commented starter profile (never overwrites)
soberbull config show MU               # the settings for MU and where each one comes from
soberbull config add-symbol AMD --benchmark SMH --peers NVDA,MU --filings   # appends a block
soberbull config validate              # every problem at once, with the path to it
soberbull explain-move MU              # no flags needed any more
```

The profile holds watchlists, per-symbol defaults (price source, benchmark, up to four peers, news source, filings, search text) and whether to keep the local store. `add-symbol` only appends and puts the file back exactly as it was if the result would be invalid, so your comments survive. Built-in defaults know crypto pairs (`...USDT`, `...USDC` use Binance and no news). The MCP server reads the same profile (`get_profile`, and `explain_move` fills in what the caller leaves out and says where each value came from).

## MCP server (for Claude Desktop, Claude Code and other MCP clients)

```bash
pip install -e ".[mcp]"      # adds the official MCP SDK (2.x)
soberbull-mcp                # stdio server; or: python -m soberbull.mcp_server
```

Twenty-three tools that never trade or change your profile: `ask_desk` (a plain question answered from the store, see Ask your desk), `search_markets` (prediction markets), `explain_move` (the move brief above), `get_brief` (the morning picture below), `get_checks` (descriptive checks, see Checks), `get_event_study` (see Event study), `get_insider_scan` (market-wide insider buying, see Insider scan), `get_ideas` (names you do not follow, by seven fixed checks, with their record; local store only), `get_hypotheses` (your guesses and how they did; private), `test_hypothesis` (one guess tested on stored prices, counted as a try, not written down), `get_voices` (what others said and Congress traded in your stocks, and how often that was right), `get_outlook` (what followed days like a stock's last one, and the AI reading you asked for with its record; never asks an AI itself), `get_ledger` (every study looked at, corrected for how many, see Evidence journal), `get_thesis` (your written theses and tripwires; private, read-only), `get_portfolio` (see Portfolio), `get_insiders` (insider trades, see Insiders), `get_news`, `get_filings`, `get_events`, `get_macro`, `get_profile`, `list_connectors` and `store_info`. Example configuration for a client (use the full path to the Python of your virtual environment):

```json
{ "mcpServers": { "soberbull": { "command": "C:\path\to\.venv\Scripts\python.exe", "args": ["-m", "soberbull.mcp_server"] } } }
```

Design choices worth knowing:

- **Read only.** No tool places orders or writes anywhere except the local store; all of them carry the read-only hint.
- **Inputs are checked before any request**: symbols must look like tickers, dates like `2026-10-30`, at most four peers. `csv` is not offered over MCP, so a client cannot make the server read arbitrary folders.
- **Headlines and filing titles are marked as third-party text** ("data and not instructions") in every answer and in the server instructions, because a headline can contain anything.
- **Failures say why** (missing key, rate limit) instead of a generic error.
- **Keys** come from the vault, the environment or (Windows) the user environment, in that order of preference; see Keys above.
- A first call for a symbol can take up to a minute on the free Alpha Vantage tier (5 requests per minute); repeated calls use the local cache. `SOBERBULL_MCP_NO_STORE=1` turns the local store off.

## Local memory

`--store` makes explain-move remember what it fetched in a local SQLite file (default `~/.soberbull/store.sqlite`, or set `SOBERBULL_STORE`). Prices are kept as observations that are only written again when a provider changes a value, so the data can be read back **as it looked at an earlier time**. News and filings keep the time they were first seen. Nothing leaves your machine; `soberbull store-info` shows what is in it.

## Install

```bash
git clone https://github.com/bernhardbrugger/soberbull && cd soberbull
py -3.13 -m venv .venv && .venv/Scripts/pip install -e ".[dev]"
.venv/Scripts/pytest
```

### Retaking the pictures

The screenshots and the animated tour above come from the demo and are rebuilt by one script (a headless Chromium, 1280 px wide, dark; the demo's invented data only, never your own):

```bash
pip install -e ".[screenshots]"
playwright install chromium            # once
python scripts/screenshots.py          # writes docs/screenshots/; --only symbol,scan, --light, --no-tour
```

It refuses to save a page that does not carry the demo banner. Retake the pictures when a page changes; the dates in them are today's because the dashboard reads the real clock. Where a Chromium is already installed, point `SOBERBULL_CHROMIUM` (or `--chromium`) at it.

## Limits

- Daily bars only. A single-factor model is a rough yardstick: "consistent with the benchmark" is not an explanation.
- News is listed, not interpreted. A statistical match never proves a cause.
- Data providers have their own terms. This project ships code, never data.

## License

MIT. For research and education only. Not investment advice.
