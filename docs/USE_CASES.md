# soberbull use cases

The hub can connect an almost unlimited number of sources. To keep it from turning into a pile, every source and every dashboard screen has to serve one of the use cases below. A new source is added when it makes one of them better; a use case is added when none of these fit.

Each use case names the question, the sources it needs, what comes out, and where it stands.

## UC1. Why did this move?
**Question:** "Why did Micron do badly today?"
**Sources:** prices, benchmark and peers, news, filings, later macro and events.
**Output:** a short brief: how unusual the move was, how much the sector explains, similar past paths, filings and headlines, with sources and what is not known.
**Status:** works (CLI and MCP `explain_move`).

## UC2. What is happening in the world that touches what I follow?
**Question:** "Is anything going on near the places and supply chains my holdings depend on?"
**Sources (OSINT first):** earthquakes (USGS), natural events (NASA EONET), global news events (GDELT), weather, later shipping and aviation where terms allow.
**Output:** a timeline and a map of events, linked to watchlist symbols where there is a documented link (headquarters, plants), clearly marked as "mentioned near", never as "causes".
**Status:** first sources arriving (USGS, EONET); the company-to-place mapping and the map view are later steps.

## UC3. Macro context
**Question:** "What did the central banks and the data releases do this week, and how did markets react?"
**Sources:** ECB (keyless), Eurostat (keyless), FRED (free key), US Treasury, central bank releases.
**Output:** series with dates and revisions, release calendar, a "macro" section in the brief.
**Status:** works with the ECB, weekly futures positioning from the CFTC, the New York Fed (SOFR, funds rate, target range) and the US Treasury yield curve and spreads; two attention and sentiment series (crypto fear and greed, Wikipedia page views) sit beside them. Eurostat (inflation, unemployment and GDP growth for Austria, Germany and the euro area, keyless) works. FRED works with your own free key.

## UC3b. What does the crowd expect?
**Question:** "What are traders paying for a Fed move, a recession or an election, and has it changed?"
**Sources:** Polymarket and Kalshi (keyless, read only), set beside the rates and positioning of UC3.
**Output:** the probability now and over time, with volume, end date and a warning when the market is thin; a tracked market shows its change in points in the brief.
**Status:** works (`soberbull markets`, `polymarket:` and `kalshi:` series, MCP `search_markets`). A price is a stake, not a fact.

## UC4. Filings and insiders
**Question:** "What did the company or its insiders just file?"
**Sources:** SEC EDGAR (filings works; insider forms next), later European directors' dealings where machine-readable.
**Output:** filings in plain words, insider buys and sells with the disclosure delay as its own number.
**Status:** works: filings, and insider trades from Form 4 with the disclosure delay and the Rule 10b5-1 flag (`soberbull insiders MU`, the brief, MCP `get_insiders`). `soberbull study MU insiders` shows what the stock did beyond its benchmark after earlier purchases, with the caveats attached. The market-wide scan (`soberbull scan`) finds who is buying across the whole US market under fixed filters and says how much of the market it has read. European directors' dealings are not covered yet.

## UC5. Law and politics
**Question:** "Which bills or rulings could matter for a sector, and where do they stand?"
**Sources:** the parlament-at-mcp and RIS servers as bridges, EU official journal.
**Output:** upcoming and passed items with procedure and vote, linked to sectors by hand-curated rules.
**Status:** planned.

## UC6. Morning picture
**Question:** "What do I need to know about my watchlist today?"
**Sources:** all of the above, collected on a schedule.
**Output:** one short brief per day and alerts on large moves or new filings, delivered to the dashboard and a chat bot.
**Status:** works in the dashboard, on the command line and over MCP (`soberbull brief`, Brief screen, `get_brief`), fed by the collector and the built-in schedule (`soberbull collect`, `soberbull serve`). Chat delivery works through a private Telegram bot (`soberbull telegram`, `soberbull serve`): the brief after each scheduled collection and `/brief`, `/status` on request, to you only.

## UC7. Is this real, and was I right for the right reasons?
**Question:** "Do insider purchases in my holdings precede outperformance? Is that still standing after everything else I looked at? Did my thesis hold, and what would have told me it did not?"
**Sources:** the local store (prices, Form 4 insider trades, filings), your own written theses.
**Output:** event studies with sign-flip p-values, the ledger of looks that corrects them for how many studies were run (Benjamini-Hochberg), theses with tripwires counted only on evidence dated after they were written, closed theses scored against their benchmark.
**Status:** works (`soberbull study`, `soberbull ledger`, `soberbull thesis`, the Journal page, MCP `get_ledger` and `get_thesis`). The thesis text is your own writing and is read-only for assistants.

## The dashboard serves the same cases

1. **Setup:** which sources exist, which are ready, their terms, enter keys (into the operating system's vault), switch sources on or off, test a connection.
2. **Profile:** watchlists and per-symbol defaults.
3. **Explore:** run a use case (UC1 first), see the brief, events on a timeline.
4. **Brief:** the morning picture of your watchlist, from the local store.
5. **Runs:** what was collected when, what failed.
6. **Journal:** your theses with their tripwires, closed ones scored, and the ledger of looks.

It runs on your machine only, bound to the local address, behind a random token, read-only except for setup actions you trigger yourself.
