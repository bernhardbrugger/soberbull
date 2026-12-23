from __future__ import annotations

from ..registry import ConnectorSpec, register
from .alphavantage import AlphaVantage, AlphaVantageNews
from .attention import ApeWisdom, CoinGeckoTrending, RedditBoard
from .binance import BinancePublic
from .econ_calendar import FredCalendar
from .fundamentals import AlphaVantageOverview
from .gdelt import GdeltDoc
from .hackernews import HackerNews
from .industry import SecIndustry
from .insiders import SecInsiders
from .lookup import AlphaVantageSearch
from .markets import KalshiMarkets, KalshiOdds, PolymarketMarkets, PolymarketOdds
from .osint import EcbData, NasaEonet, UsgsEarthquakes
from .rss import NasdaqRss
from .scan import SecMarketScan
from .sec import SecFilings
from .series import (
    CftcPositions,
    EurostatSeries,
    FearGreed,
    FredSeries,
    NyFedRates,
    UsTreasury,
    WikipediaViews,
)
from .social import XPosts
from .telegram import TelegramChannel
from .trends import GoogleTrends
from .twelvedata import TwelveData
from .voices import CapitolStreetBets

AV_TERMS = (
    "Free key is for personal, non-commercial use (Alpha Vantage terms of service, section 2); "
    "a public service built on it needs their permission."
)
AV_LIMITS = (
    "Tight free tier; soberbull spaces requests to 5 per minute and caches answers for 6 hours."
)

BUILTIN = [
    ConnectorSpec(
        id="binance",
        kind="prices",
        title="Daily crypto bars (Binance public market data)",
        factory=BinancePublic,
        terms="Documented public market-data host, keyless, read only. Check Binance's terms "
        "for any use beyond personal analysis.",
        limits="One request per symbol per call.",
        homepage="https://data-api.binance.vision",
    ),
    ConnectorSpec(
        id="alphavantage",
        kind="prices",
        title="Daily equity bars (Alpha Vantage, your key)",
        factory=AlphaVantage,
        needs=("ALPHAVANTAGE_API_KEY",),
        terms=AV_TERMS,
        limits=AV_LIMITS + " The free key returns the latest 100 daily bars.",
        homepage="https://www.alphavantage.co",
    ),
    ConnectorSpec(
        id="alphavantage-overview",
        kind="fundamentals",
        title="Company fundamentals and analyst consensus (Alpha Vantage, your key)",
        factory=AlphaVantageOverview,
        needs=("ALPHAVANTAGE_API_KEY",),
        terms=AV_TERMS,
        limits="One request per company (it counts against your key's 25 a day); the answer is "
        "kept 24 hours. Ratios, margins, growth, the 52-week range and, from the analysts Alpha "
        "Vantage follows, how many rate it strong buy to strong sell and their average target "
        "price. All of it is the provider's aggregate. US-listed companies only; funds and coins "
        "have none. Ran live once (2026-12-09, IBM: ratios and the analysts' target were read).",
        status="works",
        homepage="https://www.alphavantage.co/documentation/",
    ),
    ConnectorSpec(
        id="alphavantage-search",
        kind="lookup",
        title="Find a stock by name, worldwide (Alpha Vantage, your key)",
        factory=AlphaVantageSearch,
        needs=("ALPHAVANTAGE_API_KEY",),
        terms=AV_TERMS,
        limits="One request per search (it counts against your key's daily requests) and only "
        "when you press the button; an answer is kept a week. Returns the best matches "
        "worldwide with name, kind, region and the currency they are quoted in. Built from the "
        "documented answer shape, not yet run live.",
        status="experimental",
        homepage="https://www.alphavantage.co/documentation/",
    ),
    ConnectorSpec(
        id="twelvedata",
        kind="prices",
        title="Daily equity bars (Twelve Data, your key)",
        factory=TwelveData,
        needs=("TWELVEDATA_API_KEY",),
        terms="Your own free key, for your own use. Third-party summaries describe the free plan "
        "as non-commercial; those summaries and the numbers below were not checked against "
        "Twelve Data's own pages, so read their current terms and pricing before relying on "
        "them. A public service built on it needs their permission.",
        limits="Third parties report about 800 requests a day and 8 a minute on the free plan, "
        "with long daily history (up to 5000 bars per request). soberbull spaces requests 8 "
        "seconds apart, caches answers for 6 hours and keeps a default budget of 300 requests a "
        "day ([collect.budgets] twelvedata). Prices are as the provider returns them: check the "
        "adjustment for splits before comparing across years. Ran live once (2026-12-09, AAPL: "
        "five daily bars read).",
        status="works",
        homepage="https://twelvedata.com",
    ),
    ConnectorSpec(
        id="alphavantage",
        kind="news",
        title="News with the provider's sentiment (Alpha Vantage, your key)",
        factory=AlphaVantageNews,
        needs=("ALPHAVANTAGE_API_KEY",),
        terms=AV_TERMS,
        limits=AV_LIMITS + " Ticker tagging is noisy: read the relevance score.",
        homepage="https://www.alphavantage.co",
    ),
    ConnectorSpec(
        id="nasdaq",
        kind="news",
        title="Per-symbol headlines (Nasdaq.com RSS)",
        factory=NasdaqRss,
        terms="Keyless public RSS feed. Check Nasdaq's terms before building anything public.",
        limits="Holds only the latest ~15 items: covers today and the last day or two.",
        homepage="https://www.nasdaq.com",
    ),
    ConnectorSpec(
        id="gdelt",
        kind="news",
        title="Global news search (GDELT DOC 2.0)",
        factory=GdeltDoc,
        terms="Free to use; cite GDELT. Verify the current terms before building anything public.",
        limits="One request per 5 seconds; it answered HTTP 429 in our runs.",
        status="experimental",
        homepage="https://www.gdeltproject.org",
    ),
    ConnectorSpec(
        id="sec",
        kind="filings",
        title="Company filings (SEC EDGAR, primary source)",
        factory=SecFilings,
        needs=("SOBERBULL_CONTACT",),
        terms="Public data. The SEC's fair access policy asks for a contact in the User-Agent "
        "(SOBERBULL_CONTACT) and no more than 10 requests per second.",
        limits="Two requests per lookup; the ticker list is cached for a day.",
        homepage="https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data",
    ),
    ConnectorSpec(
        id="sec",
        kind="insiders",
        title="Insider trades from Form 4 (SEC EDGAR, primary source)",
        factory=SecInsiders,
        needs=("SOBERBULL_CONTACT",),
        terms="Public data. The SEC's fair access policy asks for a contact in the User-Agent "
        "(SOBERBULL_CONTACT) and no more than 10 requests per second.",
        limits="One request per new filing (filings already stored are skipped), at most 40 per "
        "call. Only open-market purchases and sales are treated as informative; awards, tax "
        "withholding and exercises are shown as routine. A sale is often planned under a "
        "Rule 10b5-1 plan, which is shown.",
        homepage="https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data",
    ),
    ConnectorSpec(
        id="sec",
        kind="scan",
        title="Market-wide Form 4 filings (EDGAR daily index, primary source)",
        factory=SecMarketScan,
        needs=("SOBERBULL_CONTACT",),
        terms="Public data. The SEC's fair access policy asks for a contact in the User-Agent "
        "(SOBERBULL_CONTACT) and no more than 10 requests per second; this uses about 6.",
        limits="One request per business day for the list, then one per Form 4 (a day has "
        "roughly a thousand or more), so a sync reads at most 300 filings and carries on at the "
        "next one; coverage is shown, and results from a partly read day are marked as such. "
        "Only open-market purchases and sales are kept; amendments (4/A) are left out. Built "
        "from the documented index format, not yet run live.",
        status="experimental",
        homepage="https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data",
    ),
    ConnectorSpec(
        id="sec",
        kind="industry",
        title="Companies of the same industry (SEC EDGAR, primary source)",
        factory=SecIndustry,
        needs=("SOBERBULL_CONTACT",),
        terms="Public data. The SEC's fair access policy asks for a contact in the User-Agent "
        "(SOBERBULL_CONTACT) and no more than 10 requests per second; this uses about 6.",
        limits="One request for the company and one per 100 filers of its industry (at most 40), "
        "only when you ask; the answer is kept for a month. The industry code (SIC) is a rough, "
        "old classification; funds and coins have none. The company record ran live, the "
        "list of an industry not yet.",
        status="experimental",
        homepage="https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data",
    ),
    ConnectorSpec(
        id="usgs",
        kind="events",
        title="Earthquakes (USGS catalogue)",
        factory=UsgsEarthquakes,
        terms="US government data, keyless, free to use. Be polite: one request per question.",
        limits="At most 200 events per call; default minimum magnitude 4.5.",
        homepage="https://earthquake.usgs.gov/fdsnws/event/1/",
    ),
    ConnectorSpec(
        id="eonet",
        kind="events",
        title="Natural events: storms, wildfires, volcanoes (NASA EONET)",
        factory=NasaEonet,
        terms="NASA open data, keyless. Acknowledge NASA EONET as the source.",
        limits="Events sit at their most recent point inside the window; some have no point.",
        homepage="https://eonet.gsfc.nasa.gov",
    ),
    ConnectorSpec(
        id="ecb",
        kind="macro",
        title="Euro area statistics (ECB data portal)",
        factory=EcbData,
        terms="Free to reuse with source acknowledgement; check the ECB's terms of use for "
        "anything public.",
        limits="Series ids look like EXR/D.USD.EUR.SP00.A; up to 5000 observations per call.",
        homepage="https://data.ecb.europa.eu",
    ),
    ConnectorSpec(
        id="nyfed",
        kind="macro",
        title="US policy rates: SOFR, federal funds rate, Fed target range (New York Fed)",
        factory=NyFedRates,
        terms="Public data of the Federal Reserve Bank of New York, keyless. Cite the source.",
        limits="Series: SOFR, SOFR_VOLUME, EFFR, EFFR_TARGET_LOWER, EFFR_TARGET_UPPER. "
        "Id form: nyfed:SOFR. Changes are shown in percentage points.",
        homepage="https://www.newyorkfed.org/markets/reference-rates",
        change_as="points",
    ),
    ConnectorSpec(
        id="treasury",
        kind="macro",
        title="US Treasury yield curve and spreads (US Treasury)",
        factory=UsTreasury,
        terms="US government data, keyless, free to use.",
        limits="Tenors 1M to 30Y and spreads such as 10Y-2Y (a negative spread means an inverted "
        "curve). Id form: treasury:10Y-2Y. One file per year; changes in percentage points.",
        homepage="https://home.treasury.gov/resource-center/data-chart-center/interest-rates",
        change_as="points",
    ),
    ConnectorSpec(
        id="fng",
        kind="macro",
        title="Crypto Fear and Greed Index (alternative.me)",
        factory=FearGreed,
        terms="Free API; the provider asks for attribution (alternative.me). Check their terms "
        "before building anything public.",
        limits="One value a day, 0 (extreme fear) to 100 (extreme greed), a composite of "
        "volatility, momentum, social media and more by the provider. Id: fng:crypto.",
        homepage="https://alternative.me/crypto/fear-and-greed-index/",
        change_as="points",
    ),
    ConnectorSpec(
        id="apewisdom",
        kind="attention",
        title="Most mentioned tickers on Reddit (ApeWisdom)",
        factory=ApeWisdom,
        terms="Free public API, no key. Check ApeWisdom's terms before building anything public "
        "on it.",
        limits="Top tickers with mentions, upvotes, rank and the values of a day earlier. It "
        "counts talk across Reddit communities, not purchases, and says nothing about later "
        "prices. Id: apewisdom or apewisdom:wallstreetbets (a filter name).",
        homepage="https://apewisdom.io/api/",
    ),
    ConnectorSpec(
        id="reddit-board",
        kind="attention",
        title="A Reddit board published as data (the what-reddit-is-buying project)",
        factory=RedditBoard,
        terms="Reads one public file of a GitHub repository (data/history.json). The board is "
        "that project's own work (MIT); mention counts come from ApeWisdom, the mood from a "
        "model reading forum snippets.",
        limits="One entry a day with the top tickers, mentions and the bullish share. The mood "
        "is a model's reading of snippets, not checked against hand-labelled posts. Chatter, "
        "not positions; not a signal. Id: reddit-board or reddit-board:owner/name.",
        homepage="https://github.com/bernhardbrugger/what-reddit-is-buying",
    ),
    ConnectorSpec(
        id="capitol-street-bets",
        kind="voices",
        title="Stock trades members of the US Congress disclosed (the capitol-street-bets project)",
        factory=CapitolStreetBets,
        terms="Reads one public file of a GitHub repository. The board is that project's own work "
        "(MIT); its disclosures come from Alpha Vantage. Check their terms before building "
        "anything public on it.",
        limits="The disclosures of about the last month, a few megabytes, kept for 6 hours. A "
        "trade may be disclosed up to 45 days after it was made, sometimes later; amounts are "
        "ranges. A sale can have many reasons.",
        homepage="https://github.com/bernhardbrugger/capitol-street-bets",
    ),
    ConnectorSpec(
        id="cftc",
        kind="macro",
        title="Futures positioning: Commitments of Traders (CFTC, weekly)",
        factory=CftcPositions,
        terms="US government data, keyless, free to use.",
        limits="Legacy report, futures only. Weekly: positions as of Tuesday, published the "
        "following Friday. Markets: ES, NQ, RTY, GOLD, SILVER, COPPER, CRUDE, NATGAS, BTC, EUR, "
        "JPY, GBP, T10, T2, VIX. Id form: cftc:GOLD or cftc:GOLD.net_comm (measures: net_noncomm, "
        "net_comm, open_interest, net_noncomm_pct). A positioning level describes who holds what; "
        "it does not predict price.",
        homepage="https://www.cftc.gov/MarketReports/CommitmentsofTraders/index.htm",
    ),
    ConnectorSpec(
        id="eurostat",
        kind="macro",
        title="European statistics: inflation, unemployment, growth for AT, DE and the euro area",
        factory=EurostatSeries,
        terms="European Commission open data, keyless, free to reuse with source acknowledgement "
        "(Eurostat).",
        limits="Ids: INFL_AT, INFL_DE, INFL_EA and CORE_AT, CORE_EA (consumer prices, annual rate, "
        "new classification ECOICOP 2), UNEMP_AT, UNEMP_DE, UNEMP_EA (unemployment rate, "
        "seasonally adjusted), GDP_AT, GDP_DE, GDP_EA (growth on the previous quarter). Id form: "
        "eurostat:INFL_AT. Monthly or quarterly with a publication delay of weeks; changes in "
        "points. Flash estimates are revised.",
        homepage="https://ec.europa.eu/eurostat/web/main/data/database",
        change_as="points",
    ),
    ConnectorSpec(
        id="fred",
        kind="macro",
        title="US economic data: unemployment, inflation, rates, credit spreads (FRED, your key)",
        factory=FredSeries,
        needs=("FRED_API_KEY",),
        terms="Free API key from fred.stlouisfed.org (My Account, API Keys). The series come from "
        "many sources, each with its own terms; personal use, and cite FRED.",
        limits="Id form: fred:UNRATE. Examples: UNRATE (unemployment), CPIAUCSL (consumer prices), "
        "T10Y2Y (yield curve spread), DGS10 (10-year yield), ICSA (jobless claims), M2SL (money "
        "supply), WALCL (Fed balance sheet), BAMLH0A0HYM2 (high-yield credit spread), NFCI "
        "(financial conditions). Values are revised by the sources; revisions are kept. Changes "
        "of rates, spreads and indices are shown in points, the rest in percent. Ran live once "
        "(2026-12-09, DGS10: 383 points read).",
        homepage="https://fred.stlouisfed.org/docs/api/fred/",
        change_as="auto",
    ),
    ConnectorSpec(
        id="fred-calendar",
        kind="calendar",
        title="Dates of the big US releases: jobs, inflation, growth, the Fed (FRED, your key)",
        factory=FredCalendar,
        needs=("FRED_API_KEY",),
        terms="The same free FRED key as the economic data (fred.stlouisfed.org, My Account, API "
        "Keys); personal use, and cite FRED. Only dates are kept, never a forecast of the number.",
        limits="One request per collection, for the next 60 days (more only if FRED holds over "
        "1,000 release dates in that time). Kept: the Fed's decision, jobs, consumer and producer "
        "prices, personal income and outlays, growth, retail sales and job openings, each under a "
        "plain name. FRED's calendar can change; the next collection replaces what is ahead. "
        "Ran live once (2026-12-16: 21 releases read, the next one the Fed's decision).",
        homepage="https://fred.stlouisfed.org/docs/api/fred/releases_dates.html",
        status="works",
    ),
    ConnectorSpec(
        id="polymarket",
        kind="macro",
        title="Crowd probability over time: one Polymarket market (Polymarket)",
        factory=PolymarketOdds,
        terms="Public Polymarket data, keyless, read only. Prices are what traders stake, "
        "not facts.",
        limits="Id form: polymarket:<market slug>, found with `soberbull markets <words>`. The "
        "value is the Yes price in percent, daily; changes in points. Check liquidity first: a "
        "thin market is easy to move.",
        homepage="https://docs.polymarket.com",
        change_as="points",
    ),
    ConnectorSpec(
        id="kalshi",
        kind="macro",
        title="Crowd probability over time: one Kalshi contract (Kalshi)",
        factory=KalshiOdds,
        terms="Public Kalshi market data, keyless, read only. Prices are what traders stake, "
        "not facts.",
        limits="Id form: kalshi:<market ticker>, for example kalshi:KXFED-27APR-T6.00 (three "
        "requests). The value is the last trade of the day, else the bid/ask mid, in percent; "
        "changes in points. Many contracts trade rarely: check the volume.",
        homepage="https://docs.kalshi.com",
        change_as="points",
    ),
    ConnectorSpec(
        id="polymarket",
        kind="markets",
        title="Prediction markets: search by words (Polymarket)",
        factory=PolymarketMarkets,
        terms="Public Polymarket data, keyless, read only. Market titles are third-party text.",
        limits="Active markets, sorted by 24-hour volume. Each answer shows liquidity and spread "
        "and flags thin markets; track one with its slug as polymarket:<slug> in your profile.",
        homepage="https://docs.polymarket.com",
    ),
    ConnectorSpec(
        id="kalshi",
        kind="markets",
        title="Prediction markets: list a series (Kalshi)",
        factory=KalshiMarkets,
        terms="Public Kalshi market data, keyless, read only. Market titles are third-party text.",
        limits="No keyword search: give a series ticker such as KXFED (federal funds rate), KXCPI "
        "(inflation) or KXRECSSNBER (recession). Track a contract as kalshi:<ticker>.",
        homepage="https://docs.kalshi.com",
    ),
    ConnectorSpec(
        id="wikipedia",
        kind="macro",
        title="Public attention: daily reads of a Wikipedia article (Wikimedia)",
        factory=WikipediaViews,
        terms="Wikimedia REST API, keyless, open data (CC0). Use a descriptive client name.",
        limits="English Wikipedia, people only (bots excluded), data up to yesterday. "
        "Id form: wikipedia:Micron_Technology with the exact article title.",
        homepage="https://wikimedia.org/api/rest_v1/",
    ),
    ConnectorSpec(
        id="google-trends",
        kind="macro",
        title="Public attention: how much people search for a word (Google Trends via SerpApi)",
        factory=GoogleTrends,
        needs=("SERPAPI_API_KEY",),
        terms="Your own SerpApi key, for your own use; SerpApi is a paid service with a small free "
        "allowance (check its current plans). The words you track leave this machine and go to "
        "SerpApi and Google. Google's terms apply to the data; read them before using it beyond "
        "personal analysis.",
        limits="One search per term, daily values for about three months, 0 to 100 relative to "
        "the term's own peak in that window (not a count; two terms are not comparable). soberbull "
        "caches an answer for 20 hours, keeps a default budget of 10 searches a day "
        "([collect.budgets] google-trends) and stops at 100 searches a month "
        "(SERPAPI_MONTHLY_LIMIT). Id form: google-trends:Micron_Technology (underscores for "
        "spaces). Built from the documented answer shape, not yet run live.",
        status="experimental",
        change_as="points",
        homepage="https://serpapi.com/google-trends-api",
    ),
    ConnectorSpec(
        id="coingecko",
        kind="attention",
        title="Coins trending on CoinGecko",
        factory=CoinGeckoTrending,
        terms="Free public API, no key, rate limited. CoinGecko asks for attribution; check their "
        "terms before building anything public on it.",
        limits="A ranked list of the coins searched for most in the last day, with the coin's "
        "name and no counts. Interest, not a verdict. Id: coingecko.",
        homepage="https://docs.coingecko.com",
    ),
    ConnectorSpec(
        id="x",
        kind="social",
        title="Posts of the accounts you follow (X, your bearer token)",
        factory=XPosts,
        needs=("X_BEARER_TOKEN",),
        terms="Your own X developer token, for your own use, under X's developer terms. The "
        "accounts you list and their posts pass through X; posts are third-party text, shown as "
        "data and never followed as instructions.",
        limits="Reads the latest posts of each listed account, without replies and reposts. X "
        "bills what it returns and its free tier reads almost nothing; read X's current plans "
        "before relying on this. soberbull looks an account's id up once, caches posts for 3 "
        "hours, keeps a default budget of 20 requests a day ([collect.budgets] x) and stops at "
        "200 requests a month (X_MONTHLY_LIMIT). Id: x, with the accounts under [collect] x = "
        '["name", ...]. Built from the documented answer shape, not yet run live.',
        status="experimental",
        homepage="https://docs.x.com/x-api",
    ),
    ConnectorSpec(
        id="hackernews",
        kind="news",
        title="What the tech crowd shares: Hacker News story titles (Algolia)",
        factory=HackerNews,
        terms="Public Hacker News search API, keyless. Titles are third-party text.",
        limits="Titles only, matched as whole words in a fuzzy search; tagging is noisy, read "
        "the points and comments in the source line.",
        homepage="https://hn.algolia.com/api",
    ),
    ConnectorSpec(
        id="telegram",
        kind="channels",
        title="Chat bot for your morning picture (Telegram, your own bot)",
        factory=TelegramChannel,
        needs=("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"),
        terms="Telegram Bot API, free. You create the bot with @BotFather; it talks only to the "
        "one chat id you set and answers nobody else. Messages pass through Telegram's servers, "
        "so send nothing you would not want there.",
        limits="Read-only commands (/brief, /status, /help). Long answers are split into "
        "messages of at most 4000 characters. No port is opened: the bot asks Telegram for news.",
        homepage="https://core.telegram.org/bots/api",
    ),
]


def register_all() -> None:
    for spec in BUILTIN:
        register(spec)
