"""Your holdings, valued and described from the local store.

Pure functions of positions and closing prices. Everything here describes what is held and how
it has behaved: value, weights, gains against cost, how risk is spread, how the holdings move
together. It does not say what to buy or sell; that is not what this tool does.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

ANNUAL_DAYS = 252
WINDOW = 120  # days of returns for volatility, risk shares and correlations
MIN_RETURNS = 30  # fewer aligned daily returns than this: no risk figures
RISK_RATIO = 1.3  # a risk share this many times its weight is called out


@dataclass(frozen=True)
class Holding:
    symbol: str
    shares: float
    cost: float | None
    price: float
    day: str  # date of the last bar
    value: float
    weight: float  # share of the invested value
    day_pnl: float
    day_ret: float
    ret5: float | None
    pnl: float | None  # against cost, in currency
    pnl_pct: float | None
    vol: float | None  # annualised, over the last WINDOW days
    risk_share: float | None  # share of the portfolio's variance
    stale: bool = False  # its last bar is older than the newest one of the portfolio
    currency: str = ""  # what its price is quoted in, when that is not the portfolio's currency
    local_price: float | None = None  # the last price in that currency


@dataclass(frozen=True)
class PortfolioView:
    holdings: list[Holding]
    cash: float
    invested: float
    total: float
    day: str
    day_pnl: float
    day_ret: float
    ret5: float | None
    pnl: float | None  # against cost, over the holdings that have a cost
    pnl_pct: float | None
    pnl_covered: float  # share of the invested value that has a cost
    vol: float | None
    worst_day: tuple[str, float] | None
    drawdown_now: float | None
    max_drawdown: float | None
    effective_n: float
    corr: pd.DataFrame | None
    history: pd.Series | None  # invested value over time, with today's shares
    missing: list[str] = field(default_factory=list)  # held, but no usable prices in the store
    window: int = 0
    unconverted: list[str] = field(default_factory=list)  # quoted in another currency, no rate
    conversions: list[tuple[str, float, str]] = field(default_factory=list)  # (currency, rate, day)


def convert(close: pd.Series, rate: pd.Series) -> pd.Series:
    """A close series in another currency: each day at that day's rate (the last known one when
    the rate series has no value for the day). Days before the first rate are dropped."""
    r = rate.dropna().sort_index()
    aligned = r.reindex(r.index.union(close.index)).ffill().reindex(close.index)
    return (close * aligned).dropna()


def analyse(
    positions: dict,
    closes: dict[str, pd.Series],
    cash: float = 0.0,
    currency: str = "USD",
    quotes: dict[str, str] | None = None,
    rates: dict[str, pd.Series] | None = None,
) -> PortfolioView:
    """Value the `positions` ({symbol: Position}) with the closes of the store, in `currency`.
    A symbol quoted in another currency (`quotes`) is converted with its `rates` series
    (base per quote unit); without a rate it is listed under `unconverted` and left out, as is a
    held symbol without at least two closes (`missing`). Cost is converted at the latest rate, so
    the gain in percent is the one in the symbol's own currency."""
    usable: dict[str, pd.Series] = {}
    missing: list[str] = []
    unconverted: list[str] = []
    quoted: dict[str, tuple[str, float, float]] = {}  # symbol -> (currency, last price, factor)
    conversions: dict[str, tuple[str, float, str]] = {}
    for sym in positions:
        s = closes.get(sym)
        s = s.dropna().astype(float).sort_index() if s is not None else None
        if s is None or len(s) < 2:
            missing.append(sym)
            continue
        cur = (quotes or {}).get(sym, currency)
        if cur != currency:
            rate = (rates or {}).get(sym)
            converted = convert(s, rate) if rate is not None else s.iloc[:0]
            if len(converted) < 2:
                unconverted.append(sym)
                continue
            factor = float(converted.iloc[-1] / s.loc[converted.index[-1]])
            quoted[sym] = (cur, float(s.iloc[-1]), factor)
            conversions[cur] = (cur, factor, f"{converted.index[-1]:%Y-%m-%d}")
            s = converted
        usable[sym] = s
    if not usable:
        return PortfolioView(
            [], cash, 0.0, cash, "", 0.0, 0.0, None, None, None, 0.0, None, None, None, None, 0.0,
            None, None, missing, 0, unconverted, [],
        )  # fmt: skip

    newest = max(s.index[-1] for s in usable.values())
    rows: dict[str, dict] = {}
    for sym, s in usable.items():
        pos = positions[sym]
        price, prev = float(s.iloc[-1]), float(s.iloc[-2])
        rows[sym] = {
            "price": price,
            "value": pos.shares * price,
            "day_pnl": pos.shares * (price - prev),
            "day_ret": price / prev - 1 if prev else 0.0,
            "ret5": float(price / s.iloc[-6] - 1) if len(s) >= 6 and s.iloc[-6] else None,
            "day": f"{s.index[-1]:%Y-%m-%d}",
            "stale": bool(s.index[-1] < newest),
        }
    invested = sum(r["value"] for r in rows.values())
    weights = {k: (r["value"] / invested if invested else 0.0) for k, r in rows.items()}

    frame = pd.DataFrame(usable).sort_index().ffill().dropna()
    shares = pd.Series({k: positions[k].shares for k in frame.columns})
    history = (frame * shares).sum(axis=1) if len(frame) >= 2 else None
    rets = frame.pct_change().dropna().tail(WINDOW) if len(frame) >= 2 else frame.iloc[:0]
    vols: dict[str, float] = {}
    risk: dict[str, float] = {}
    corr = None
    vol = None
    if len(rets) >= MIN_RETURNS:
        vols = {c: float(rets[c].std(ddof=1) * math.sqrt(ANNUAL_DAYS)) for c in rets.columns}
        w = np.array([weights[c] for c in rets.columns])
        cov = rets.cov().to_numpy()
        var = float(w @ cov @ w)
        if var > 0:
            vol = math.sqrt(var * ANNUAL_DAYS)
            contrib = w * (cov @ w) / var
            risk = {c: float(contrib[i]) for i, c in enumerate(rets.columns)}
        if len(rets.columns) >= 2:
            corr = rets.corr()

    worst = drawdown_now = max_dd = None
    ret5 = None
    if history is not None:
        pr = history.pct_change().dropna()
        if len(pr):
            worst = (f"{pr.idxmin():%Y-%m-%d}", float(pr.min()))
        peak = history.cummax()
        dd = history / peak - 1
        drawdown_now, max_dd = float(dd.iloc[-1]), float(dd.min())
        if len(history) >= 6:
            ret5 = float(history.iloc[-1] / history.iloc[-6] - 1)

    holdings = []
    for sym, r in rows.items():
        pos = positions[sym]
        cur, local, factor = quoted.get(sym, ("", None, 1.0))
        cost = pos.cost * factor if pos.cost else None  # in the portfolio's currency
        pnl = pos.shares * (r["price"] - cost) if cost else None
        holdings.append(
            Holding(
                symbol=sym, shares=pos.shares, cost=pos.cost, price=r["price"], day=r["day"],
                value=r["value"], weight=weights[sym], day_pnl=r["day_pnl"], day_ret=r["day_ret"],
                ret5=r["ret5"], pnl=pnl,
                pnl_pct=(r["price"] / cost - 1) if cost else None,
                vol=vols.get(sym), risk_share=risk.get(sym), stale=r["stale"],
                currency=cur, local_price=local,
            )
        )  # fmt: skip
    holdings.sort(key=lambda h: -h.value)

    day_pnl = sum(h.day_pnl for h in holdings)
    base = invested - day_pnl
    priced = [h for h in holdings if h.pnl is not None]
    cost_base = sum(h.shares * (h.price - (h.pnl or 0.0) / h.shares) for h in priced)
    pnl = sum((h.pnl or 0.0) for h in priced) if priced else None
    return PortfolioView(
        holdings=holdings,
        cash=cash,
        invested=invested,
        total=invested + cash,
        day=f"{newest:%Y-%m-%d}",
        day_pnl=day_pnl,
        day_ret=day_pnl / base if base else 0.0,
        ret5=ret5,
        pnl=pnl,
        pnl_pct=(pnl / cost_base) if pnl is not None and cost_base else None,
        pnl_covered=sum(h.value for h in priced) / invested if invested else 0.0,
        vol=vol,
        worst_day=worst,
        drawdown_now=drawdown_now,
        max_drawdown=max_dd,
        effective_n=1 / sum(w * w for w in weights.values()) if weights else 0.0,
        corr=corr,
        history=history,
        missing=missing,
        window=len(rets),
        unconverted=unconverted,
        conversions=sorted(conversions.values()),
    )


def summary_lines(view: PortfolioView, currency: str = "USD") -> list[str]:
    """The few sentences to read first, in plain words. Descriptive only."""
    if not view.holdings:
        return []
    cur = currency
    out: list[str] = []
    verb = "rose" if view.day_ret >= 0 else "fell"
    line = (
        f"On {view.day} the portfolio {verb} {abs(view.day_ret) * 100:.1f}% "
        f"({view.day_pnl:+,.0f} {cur})"
    )
    if len(view.holdings) >= 2:
        base = view.invested - view.day_pnl
        top = max(view.holdings, key=lambda h: abs(h.day_pnl))
        points = top.day_pnl / base * 100 if base else 0.0
        line += f"; {top.symbol} moved it most ({points:+.1f} points)"
    out.append(line + ".")

    lead = view.holdings[0]
    share = f"{lead.symbol} is {lead.weight * 100:.0f}% of the invested value"
    if lead.risk_share is not None:
        share += f" and {lead.risk_share * 100:.0f}% of its risk"
    out.append(
        share
        + (
            f"; it behaves like {view.effective_n:.1f} equal-sized holdings out of "
            f"{len(view.holdings)} (effective positions)"
            if len(view.holdings) >= 2
            else ""
        )
        + "."
    )
    heavier = [
        h for h in view.holdings
        if h.risk_share is not None and h.weight > 0 and h.risk_share / h.weight >= RISK_RATIO
        and h.risk_share >= 0.10
    ]  # fmt: skip
    if heavier:
        top = max(heavier, key=lambda h: (h.risk_share or 0.0) / h.weight)
        out.append(
            f"{top.symbol} carries {(top.risk_share or 0.0) * 100:.0f}% of the risk for "
            f"{top.weight * 100:.0f}% of the value: it moves more than its size suggests."
        )

    if view.vol is not None:
        line = (
            f"Its volatility (how much it typically swings) is {view.vol * 100:.0f}% a year "
            f"over the last {view.window} days"
        )
        if view.worst_day:
            line += f"; the worst day in the stored history was {view.worst_day[1] * 100:+.1f}%"
        if view.drawdown_now is not None:
            line += f"; it stands {abs(view.drawdown_now) * 100:.1f}% below its peak"
        out.append(line + " (today's holdings, past prices).")

    if view.corr is not None and len(view.corr) >= 2:
        c = view.corr.to_numpy().copy()
        np.fill_diagonal(c, -2)
        i, j = (int(k) for k in np.unravel_index(np.argmax(c), c.shape))
        out.append(
            f"{view.corr.index[i]} and {view.corr.columns[j]} move together most "
            f"(correlation {c[i, j]:.2f}): holding both is less diversified than it looks."
            if c[i, j] >= 0.7
            else f"The pair that moves most alike is {view.corr.index[i]} and "
            f"{view.corr.columns[j]} (correlation {c[i, j]:.2f}; 1 would mean in lockstep, 0 "
            "unrelated)."
        )

    if view.pnl is not None:
        priced = [h for h in view.holdings if h.pnl_pct is not None]
        line = f"Against your cost: {view.pnl:+,.0f} {cur} ({(view.pnl_pct or 0.0) * 100:+.1f}%)"
        if len(priced) >= 2:
            best = max(priced, key=lambda h: h.pnl_pct or 0.0)
            worst = min(priced, key=lambda h: h.pnl_pct or 0.0)
            line += (
                f"; best {best.symbol} {(best.pnl_pct or 0.0) * 100:+.1f}%, "
                f"worst {worst.symbol} {(worst.pnl_pct or 0.0) * 100:+.1f}%"
            )
        if view.pnl_covered < 0.999:
            line += f"; {view.pnl_covered * 100:.0f}% of the value has a cost entered"
        out.append(line + ".")
    if view.conversions:
        out.append(conversion_words(view, cur))
    if view.missing:
        out.append(
            f"No prices stored yet for {', '.join(view.missing)}: left out until the next "
            "collection."
        )
    if view.unconverted:
        out.append(
            f"No exchange rate stored yet for {', '.join(view.unconverted)}: left out until the "
            f"next collection fetches the ECB's rates (they are quoted in another currency "
            f"than {cur})."
        )
    return out


def conversion_words(view: PortfolioView, base: str) -> str:
    """How the foreign-currency holdings were converted, with the rate of the last day."""
    parts = [f"1 {cur} = {rate:.4f} {base} ({day})" for cur, rate, day in view.conversions]
    return (
        f"Prices quoted in other currencies are converted into {base} at the ECB's reference "
        f"rate of each day ({'; '.join(parts)}); the gain against your cost is the one in each "
        "stock's own currency."
    )
