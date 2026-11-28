"""System 3: 1H trading range -> sweep of one side -> 5M MSS -> 5M FVG retest."""

from collections import Counter
from dataclasses import dataclass

import numpy as np
import pandas as pd

from smc import annotate as an
from smc.backtest import Trade, check_exit, close_trade, open_trade, try_fill
from smc.ltf import Bars, LtfSetup, h1_index_of
from smc.structure import StructureTracker

NAME = "System 3 · 1H range sweep + 5M FVG"
DESCRIPTION = "1H trading range; a wick through one side that closes back inside, then 5M MSS and entry on 5M FVG retest."
TIMEFRAMES = ("h1", "m5")
CHART_TF = "m5"


@dataclass(frozen=True)
class Params:
    range_pivot: int = 5  # 1H pivot bars each side for range boundaries
    min_range_atr: float = 2.0  # range height limits, x 1H ATR(14)
    max_range_atr: float = 8.0
    min_range_bars: int = 8  # 1H bars price must have spent inside the range
    ltf_pivot: int = 3
    ltf_age: int = 72
    ltf_warmup: int = 100
    mss_window: int = 48  # 5M bars after the 1H sweep to see an MSS
    fvg_window: int = 12
    min_ltf_fvg_atr: float = 0.2
    fill_window: int = 36
    entry_mode: str = "fvg"
    target_range: bool = True  # aim for the opposite range boundary when it beats rr
    exit_on_ltf_mss: bool = True  # exit if 5M structure shifts against the trade
    rr: float = 2.0
    spread: float = 0.30
    # structural filters (defaults = off)
    session: str = "all"  # all | london | ny | london_ny  (entry hour, UTC)
    trend: str = "none"  # none | with | against  (1H EMA200)
    vol: str = "all"  # all | low | high  (1H ATR vs its 20-day median)


SESSIONS = {"all": range(24), "london": range(7, 11), "ny": range(12, 16), "london_ny": range(7, 16)}
OPTIONS = {
    "entry_mode": ["fvg", "close"],
    "session": list(SESSIONS),
    "trend": ["none", "with", "against"],
    "vol": ["all", "low", "high"],
}

HELP = {
    "range_pivot": "1H bars each side for the swing high/low that bound the range",
    "min_range_atr": "Minimum range height, × 1H ATR(14) (too narrow = poor reward)",
    "max_range_atr": "Maximum range height, × 1H ATR(14) (too wide = unclear structure)",
    "min_range_bars": "1H bars price must have closed inside the range before a sweep counts",
    "ltf_pivot": "5M bars each side for 5M swings (MSS)",
    "ltf_age": "5M bars a 5M swing stays in memory",
    "ltf_warmup": "5M bars of history scanned when the 1H sweep closes",
    "mss_window": "5M bars after the 1H sweep to see a market structure shift",
    "fvg_window": "5M bars after the MSS to see a 5M FVG",
    "min_ltf_fvg_atr": "Smallest 5M FVG accepted, × 5M ATR(14)",
    "fill_window": "5M bars the FVG limit order stays open",
    "entry_mode": "fvg = limit at 5M FVG retest · close = enter at MSS candle close",
    "target_range": "Target the opposite range boundary when it is further than rr",
    "exit_on_ltf_mss": "Exit early when 5M structure breaks against the trade",
    "rr": "Minimum target as a multiple of risk",
    "spread": "Round-trip spread + commission per trade ($)",
    "session": "Only enter during these UTC hours: london 07-11, ny 12-16, london_ny 07-16",
    "trend": "with = only trade in the direction of 1H EMA200; against = only fade it",
    "vol": "low/high = only trade when 1H ATR is below/above its 20-day median",
}

GRID = {
    "range_pivot": [3, 5, 10],
    "min_range_atr": [1.0, 2.0],
    "max_range_atr": [6.0, 12.0],
    "ltf_pivot": [2, 3, 5],
    "entry_mode": ["fvg", "close"],
    "exit_on_ltf_mss": [True, False],
    "rr": [1.5, 2.0, 3.0],
}
# Larger grid for smc.optimize (cross-validated search)
OPT_GRID = {
    "range_pivot": [3, 5, 10],
    "min_range_atr": [1.5, 3.0],
    "max_range_atr": [6.0, 12.0],
    "min_range_bars": [4, 8, 16],
    "ltf_pivot": [2, 3, 5],
    "mss_window": [24, 72],
    "entry_mode": ["fvg", "close"],
    "exit_on_ltf_mss": [True, False],
    "target_range": [True, False],
    "rr": [1.5, 2.0, 3.0],
}
EXPIRED = ["x no 5M sweep", "x no 5M MSS", "x no 5M FVG"]


def _regime_ok(p: Params, d: int, close: float, ema: float, atr: float, atr_med: float) -> bool:
    if p.trend != "none" and (close > ema) != ((d == 1) ^ (p.trend == "against")):
        return False
    if p.vol != "all" and (np.isnan(atr_med) or (atr < atr_med) != (p.vol == "low")):
        return False
    return True


def run(data: dict, p: Params, funnel: Counter | None = None) -> list[Trade]:
    funnel = Counter() if funnel is None else funnel
    h1, m5 = Bars(data["h1"]), Bars(data["m5"])
    h1_of = h1_index_of(data["m5"], data["h1"])
    st = StructureTracker(h1.arrays, p.range_pivot, p.range_pivot)
    ema = data["h1"].close.ewm(span=200, adjust=False).mean().to_numpy()
    atr_med = pd.Series(h1.atr).rolling(480, min_periods=100).median().to_numpy()
    hours = set(SESSIONS[p.session])

    trades: list[Trade] = []
    trade = order = setup = None
    hp = 0

    for i in range(len(m5)):
        while hp < h1_of[i]:
            hi, lo = st.last_high, st.last_low
            if not (trade or order or setup) and hi and lo:
                upper, lower = hi.price, lo.price
                first = min(hi.idx, lo.idx)
                width = upper - lower
                closes = h1.c[first:hp]
                valid = (p.min_range_atr * h1.atr[hp] <= width <= p.max_range_atr * h1.atr[hp]
                         and hp - first >= p.min_range_bars
                         and closes.min() >= lower and closes.max() <= upper)
                d = 1 if h1.l[hp] < lower < h1.c[hp] else -1 if h1.c[hp] < upper < h1.h[hp] else 0
                if valid and d and not _regime_ok(p, d, h1.c[hp], ema[hp], h1.atr[hp], atr_med[hp]):
                    funnel["x filtered (trend/vol)"] += 1
                    d = 0
                if valid and d:
                    funnel["1. 1H range swept"] += 1
                    setup = LtfSetup(m5, d, i, p, need_sweep=False, stop_floor=h1.l[hp] if d == 1 else h1.h[hp],
                                     zone=(upper, lower), target_level=(upper if d == 1 else lower) if p.target_range else None,
                                     funnel=funnel)
                    setup.range = dict(hi=hi, lo=lo, hp=hp, first=first, atr=h1.atr[hp])
            st.update(hp)
            hp += 1

        if trade and trade.entry_time != m5.times[i] and check_exit(trade, m5.times[i], m5.h[i], m5.l[i], p.spread):
            trades.append(trade)
            trade = setup = None

        if order and not trade:
            filled = try_fill(order, m5.times[i], m5.o[i], m5.h[i], m5.l[i], p.rr, p.spread)
            if filled:
                funnel["6. order filled"] += 1
                trade, closed = filled
                order = None
                if closed:
                    trades.append(trade)
                    trade = setup = None
            elif i - order["created"] > p.fill_window or (
                (m5.c[i] < order["invalid"]) if order["direction"] == 1 else (m5.c[i] > order["invalid"])
            ):
                order = setup = None

        if trade and setup:
            # setup.tracker keeps following 5M structure during the trade for the early exit
            if setup.tracker.update(i) == -trade.direction and p.exit_on_ltf_mss and trade.entry_time != m5.times[i]:
                close_trade(trade, m5.times[i], m5.c[i], "opposite_mss", p.spread)
                trades.append(trade)
                trade = setup = None
        elif order and setup:
            setup.tracker.update(i)
        elif setup:
            res = setup.step(i)
            if res == "expired":
                funnel[EXPIRED[1 + (setup.mss_idx is not None)]] += 1
                setup = None
            elif res and m5.times[i].hour not in hours:
                funnel["x outside session"] += 1
                setup = None
            elif res:
                res["context"] = _explain(h1, m5, setup, res, p)
                funnel["5. entry signal"] += 1
                if res["market"]:
                    funnel["6. order filled"] += 1
                    trade, _ = open_trade(res, m5.times[i], res["entry"], p.rr, p.spread)
                else:
                    order = res
    return trades


def _explain(h1: Bars, m5: Bars, setup: LtfSetup, order: dict, p: Params) -> dict:
    r, d, t = setup.range, setup.d, h1.times
    hi, lo, hp = r["hi"], r["lo"], r["hp"]
    width = hi.price - lo.price
    ex = an.Explainer()
    s = ex.step("กรอบ sideway 1H",
                f"Swing high {hi.price:.2f} ({an.fmt_t(t, hi.idx)}) และ swing low {lo.price:.2f} ({an.fmt_t(t, lo.idx)}), "
                f"pivot {p.range_pivot} แท่ง. สูง {width:.2f} = {width / r['atr']:.1f}× ATR "
                f"(อนุญาต {p.min_range_atr}–{p.max_range_atr}×); ทุกแท่งปิดอยู่ในกรอบมา {hp - r['first']} แท่ง "
                f"(ขั้นต่ำ {p.min_range_bars}).")
    ex.add(an.box(an.ts(t, r["first"]), an.ts(t, hp), hi.price, lo.price, "range", "1H range", s,
                  f"{lo.price:.2f} – {hi.price:.2f}"),
           an.point(an.ts(t, hi.idx), hi.price, "swing", "Range high", s, f"{hi.price:.2f}"),
           an.point(an.ts(t, lo.idx), lo.price, "swing", "Range low", s, f"{lo.price:.2f}"))
    edge = lo.price if d == 1 else hi.price
    ext = h1.l[hp] if d == 1 else h1.h[hp]
    s = ex.step(f"1H กวาดขอบ{'ล่าง' if d == 1 else 'บน'}ของกรอบ",
                f"แท่ง 1H {an.fmt_t(t, hp)} ไส้{'ลง' if d == 1 else 'ขึ้น'}ไปถึง {ext:.2f} เลยขอบ {edge:.2f} ไป {abs(ext - edge):.2f} "
                f"แล้วปิดกลับเข้ากรอบที่ {h1.c[hp]:.2f} → หา {'long' if d == 1 else 'short'} บน 5M.")
    ex.add(an.point(an.ts(t, hp), ext, "sweep", "1H sweep", s, f"ไส้ {ext:.2f}, ปิด {h1.c[hp]:.2f}"))
    filters = [f"{k}={getattr(p, k)}" for k, off in (("session", "all"), ("trend", "none"), ("vol", "all")) if getattr(p, k) != off]
    if filters:
        ex.step("ผ่าน filter", ", ".join(filters))
    an.ltf_confirmation(ex, m5, setup.info, d, p)
    target = f"หรือขอบกรอบฝั่งตรงข้าม {(hi.price if d == 1 else lo.price):.2f} ถ้าไกลกว่า" if p.target_range else ""
    an.risk(ex, d, order["entry"], order["stop"], p.rr, "เลยไส้ของแท่ง 1H ที่กวาด", target)
    return ex.done()
