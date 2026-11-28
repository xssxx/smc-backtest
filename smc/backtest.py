from dataclasses import asdict, dataclass

import pandas as pd

BAD_DATA = (pd.Timestamp("2023-02-01", tz="UTC"), pd.Timestamp("2023-08-01", tz="UTC"))


@dataclass
class Trade:
    direction: int
    entry_time: pd.Timestamp
    entry: float
    stop: float
    target: float
    exit_time: pd.Timestamp | None = None
    exit: float | None = None
    reason: str = ""
    r: float = 0.0
    zone_hi: float | None = None  # POI / range drawn on the trade chart
    zone_lo: float | None = None
    context: dict | None = None  # annotations + checklist explaining the setup


def close_trade(t: Trade, time: pd.Timestamp, price: float, reason: str, spread: float) -> None:
    t.exit_time, t.exit, t.reason = time, price, reason
    risk = abs(t.entry - t.stop)
    t.r = ((price - t.entry) * t.direction - spread) / risk


def check_exit(t: Trade, time: pd.Timestamp, high: float, low: float, spread: float) -> bool:
    """Intrabar stop/target; stop wins when a bar touches both. Returns True if closed."""
    d = t.direction
    if (low <= t.stop) if d == 1 else (high >= t.stop):
        close_trade(t, time, t.stop, "stop", spread)
    elif (high >= t.target) if d == 1 else (low <= t.target):
        close_trade(t, time, t.target, "target", spread)
    return t.exit_time is not None


def try_fill(order: dict, time: pd.Timestamp, open_: float, high: float, low: float, rr: float, spread: float):
    """Limit order at order['entry']. Returns (trade, closed_same_bar) or None if not touched."""
    d, entry = order["direction"], order["entry"]
    if not ((low <= entry) if d == 1 else (high >= entry)):
        return None
    fill = min(open_, entry) if d == 1 else max(open_, entry)
    return open_trade(order, time, fill, rr, spread, high, low)


def open_trade(order: dict, time, fill: float, rr: float, spread: float, high=None, low=None):
    d, stop = order["direction"], order["stop"]
    target = fill + d * rr * abs(fill - stop)
    if order.get("target_level") is not None:
        target = max(target, order["target_level"]) if d == 1 else min(target, order["target_level"])
    zone = order.get("zone", (None, None))
    t = Trade(d, time, fill, stop, target, zone_hi=zone[0], zone_lo=zone[1], context=order.get("context"))
    closed = high is not None and ((low <= stop) if d == 1 else (high >= stop))
    if closed:
        close_trade(t, time, stop, "stop", spread)
    return t, closed


def trades_frame(trades: list[Trade], risk_pct: float = 1.0) -> pd.DataFrame:
    df = pd.DataFrame([asdict(t) for t in trades], columns=list(Trade.__dataclass_fields__))
    df["bad_data"] = df.entry_time.between(*BAD_DATA, inclusive="left") if len(df) else []
    df["equity"] = (1 + df.r * risk_pct / 100).cumprod()
    return df


def summarize(df: pd.DataFrame, risk_pct: float = 1.0) -> dict:
    wins, losses = df.r[df.r > 0], df.r[df.r <= 0]
    n = len(df)
    return {
        "trades": n,
        "longs": int((df.direction == 1).sum()),
        "shorts": int((df.direction == -1).sum()),
        "win_rate": len(wins) / n if n else 0.0,
        "avg_r": df.r.mean() if n else 0.0,
        "total_r": df.r.sum(),
        "profit_factor": wins.sum() / -losses.sum() if losses.sum() else None,
        "max_drawdown": (1 - df.equity / df.equity.cummax()).max() if n else 0.0,
        "final_equity": df.equity.iloc[-1] if n else 1.0,
        "risk_pct": risk_pct,
        "exit_reasons": df.reason.value_counts().to_dict(),
        "bad_data_trades": int(df.bad_data.sum()),
        "bad_data_r": df.r[df.bad_data].sum() if n else 0.0,
    }


def by_year(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(df.entry_time.dt.year).r
    out = g.agg(trades="count", total_r="sum", avg_r="mean")
    out["win_rate"] = g.apply(lambda r: (r > 0).mean())
    return out


def report(trades: list[Trade], risk_pct: float = 1.0) -> pd.DataFrame:
    df = trades_frame(trades, risk_pct)
    if df.empty:
        print("No trades.")
        return df
    s = summarize(df, risk_pct)
    pf = f"{s['profit_factor']:.2f}" if s["profit_factor"] is not None else "inf"
    print(f"Trades:         {s['trades']}  (long {s['longs']}, short {s['shorts']})")
    print(f"Win rate:       {s['win_rate']:.1%}")
    print(f"Avg R:          {s['avg_r']:+.2f}")
    print(f"Total R:        {s['total_r']:+.1f}")
    print(f"Profit factor:  {pf}")
    print(f"Max DD ({risk_pct}%/trade): {s['max_drawdown']:.1%}")
    print(f"Final equity:   {s['final_equity']:.2f}x")
    print(f"Exit reasons:   {s['exit_reasons']}")
    print(f"Trades in Feb-Jul 2023 (data holes): {s['bad_data_trades']}  R={s['bad_data_r']:+.1f}")
    print("\nBy year:")
    print(by_year(df).round(2).to_string())
    return df
