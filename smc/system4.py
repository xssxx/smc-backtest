"""System 4: port of LudoGH68's "SMC Structures and FVG" TradingView indicator (MPL-2.0) plus entry rules.

The indicator only draws structure, FVGs and fibs; the trade rules (fib-zone FVG limit) are ours.
"""

from collections import Counter
from dataclasses import dataclass

import numpy as np

from smc import annotate as an
from smc.backtest import Trade, close_trade
from smc.structure import atr

NAME = "System 4 · LudoGH68 structure + FVG"
DESCRIPTION = ("Port of the TradingView indicator 'SMC Structures and FVG' (LudoGH68): after a BOS/CHoCH, "
               "limit at an unfilled FVG inside the structure's fib zone, stop beyond the structure.")
TIMEFRAMES = ("h1", "m15", "m5")
TF_LABEL = {"h1": "1H", "m15": "15M", "m5": "5M"}
CHART_TF = "m15"


@dataclass(frozen=True)
class Params:
    timeframe: str = "m15"
    lookback: int = 10  # indicator's fixed 10-bar window for the new structure extreme after a break
    body_break: bool = True  # indicator default: break needs a candle close, not a wick
    fvg_history: int = 5  # indicator's "Number of FVG to show": older FVGs are forgotten
    min_fvg_atr: float = 0.0
    zone_min: float = 0.618  # FVG entry must sit between these retracements of the current structure
    zone_max: float = 0.786
    target: str = "structure"  # structure = opposite end of the structure | rr = rr x risk
    rr: float = 2.0
    stop_buffer_atr: float = 0.0
    exit_on_choch: bool = True
    spread: float = 0.30


OPTIONS = {"timeframe": list(TF_LABEL), "target": ["structure", "rr"]}

HELP = {
    "timeframe": "Chart timeframe the indicator runs on",
    "lookback": "Bars searched for the new structure high/low after a break (indicator uses 10)",
    "body_break": "BOS/CHoCH needs a candle close beyond the level (indicator default) instead of a wick",
    "fvg_history": "How many recent FVGs the indicator keeps (older ones are dropped)",
    "min_fvg_atr": "Smallest FVG accepted, × ATR(14). 0 = indicator behaviour (any gap)",
    "zone_min": "Shallowest retracement of the current structure the FVG entry may sit at (0.618)",
    "zone_max": "Deepest retracement allowed (0.786)",
    "target": "structure = take profit at the structure high (longs) / low (shorts); rr = fixed multiple of risk",
    "rr": "Target multiple when target = rr",
    "stop_buffer_atr": "Extra stop room beyond the structure low/high, × ATR(14); target unaffected",
    "exit_on_choch": "Close the trade at market when the indicator prints an opposite CHoCH",
    "spread": "Round-trip spread + commission per trade ($)",
}

GRID = {
    "zone_min": [0.5, 0.618],
    "zone_max": [0.786, 0.9],
    "min_fvg_atr": [0.0, 0.2],
    "target": ["structure", "rr"],
    "rr": [1.5, 2.0, 3.0],
    "stop_buffer_atr": [0.0, 0.5],
}

OPT_GRID = {
    "timeframe": ["m15", "m5"],
    "zone_min": [0.5, 0.618],
    "zone_max": [0.786, 1.0],
    "min_fvg_atr": [0.0, 0.3],
    "target": ["structure", "rr"],
    "rr": [2.0, 3.0],
    "stop_buffer_atr": [0.0, 0.5, 1.0],
}


class LudoStructure:
    """Bar-by-bar port of the indicator's STRUCTURES PROCESSING block. dir: 0 none, 1 bearish, 2 bullish."""

    def __init__(self, h, l, c, lookback: int, body_break: bool):
        self.h, self.l, self.c, self.n, self.body = h, l, c, lookback, body_break
        self.high, self.low = h[0], l[0]
        self.high_idx = self.low_idx = 0
        self.dir = 0
        self.event = None  # last break: dict(kind, dir, level, level_idx, bar)
        self._hi_off = self._lo_off = 0  # Pine `var int idx` in get_structure_*_bar keeps its old value

    def _extreme_bar(self, i, up: bool) -> int:
        x = self.h if up else self.l
        n = min(self.n, i + 1)
        win = x[i - n + 1: i + 1]
        best = (int(np.argmax(win[::-1])) if up else int(np.argmin(win[::-1])))  # offset back from i, most recent on ties
        off = self._hi_off if up else self._lo_off
        for k in range(self.n):
            if i - k - 2 < 0:
                break
            a, b, cur = x[i - k - 1], x[i - k - 2], x[i - k]
            pivot = (a > b and cur <= a) if up else (a < b and cur >= a)
            if pivot and k + 1 <= best:
                off = k + 1
        off = best if off == 0 else off
        if up:
            self._hi_off = off
        else:
            self._lo_off = off
        return i - off

    def update(self, i: int) -> str | None:
        h, l, c = self.h, self.l, self.c
        max_bar, min_bar = self._extreme_bar(i, True), self._extreme_bar(i, False)
        lo_px = c if self.body else l
        hi_px = c if self.body else h
        quiet = lambda px, ok: i >= 3 and all(ok(px[i - k]) for k in (1, 2, 3))  # noqa: E731
        low_broken = (lo_px[i] < self.low and quiet(lo_px, lambda v: v >= self.low) and i - 3 > self.low_idx) \
            or (self.dir == 2 and lo_px[i] < self.low)
        high_broken = (hi_px[i] > self.high and quiet(hi_px, lambda v: v <= self.high) and i - 3 > self.high_idx) \
            or (self.dir == 1 and hi_px[i] > self.high)
        if low_broken:
            kind = "BOS" if self.dir == 1 else "CHoCH"
            self.event = dict(kind=kind, dir=-1, level=self.low, level_idx=self.low_idx, bar=i)
            self.dir, self.high_idx, self.low_idx = 1, max_bar, i
            self.high, self.low = h[max_bar], l[i]
            return kind
        if high_broken:
            kind = "BOS" if self.dir == 2 else "CHoCH"
            self.event = dict(kind=kind, dir=1, level=self.high, level_idx=self.high_idx, bar=i)
            self.dir, self.high_idx, self.low_idx = 2, i, min_bar
            self.high, self.low = h[i], l[min_bar]
            return kind
        if h[i] > self.high and self.dir in (0, 2):
            if not self.body or i - 3 <= self.high_idx:
                self.high, self.high_idx = h[i], i
        elif l[i] < self.low and self.dir in (0, 1):
            if not self.body or i - 3 <= self.low_idx:
                self.low, self.low_idx = l[i], i
        return None

    def fib(self, f: float) -> float:
        rng = abs(self.high - self.low)
        return self.low + rng * f if self.dir == 1 else self.high - rng * f


def run(data: dict, p: Params, funnel: Counter | None = None) -> list[Trade]:
    funnel = Counter() if funnel is None else funnel
    df = data[p.timeframe]
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    times = df.index
    atr14 = atr(df)
    st = LudoStructure(h, l, c, p.lookback, p.body_break)
    fvgs: list[dict] = []  # dict(d, top, bottom, bar, mitigated)
    trades: list[Trade] = []
    trade: Trade | None = None
    order = None

    for i in range(len(df)):
        if trade and trade.entry_time != times[i]:
            d = trade.direction
            if (l[i] <= trade.stop) if d == 1 else (h[i] >= trade.stop):
                close_trade(trade, times[i], trade.stop, "stop", p.spread)
            elif (h[i] >= trade.target) if d == 1 else (l[i] <= trade.target):
                close_trade(trade, times[i], trade.target, "target", p.spread)
            if trade.exit_time is not None:
                trades.append(trade)
                trade = None

        if order and not trade:
            d, entry = order["direction"], order["entry"]
            fill = min(o[i], entry) if d == 1 else max(o[i], entry)
            # skip fills that gapped onto the stop (near-zero risk)
            if ((l[i] <= entry) if d == 1 else (h[i] >= entry)) and (fill - order["stop"]) * d > 0.1 * order["atr"]:
                target = order["target"] if p.target == "structure" else fill + d * p.rr * abs(fill - order["stop_raw"])
                trade = Trade(d, times[i], fill, order["stop"], target, context=_explain(times, c, order, p))
                funnel["3. order filled"] += 1
                if (l[i] <= trade.stop) if d == 1 else (h[i] >= trade.stop):
                    close_trade(trade, times[i], trade.stop, "stop", p.spread)
                    trades.append(trade)
                    trade = None
        order = None

        # FAIR VALUE GAP FINDER: gap between bars i-3 and i-1 (indicator is one bar late by design)
        if i >= 3 and (h[i - 3] < l[i - 1] or l[i - 3] > h[i - 1]):
            up = h[i - 3] < l[i - 1]
            top, bottom = (l[i - 1], h[i - 3]) if up else (l[i - 3], h[i - 1])
            fvgs.append(dict(d=1 if up else -1, top=top, bottom=bottom, bar=i, mitigated=False))
            if len(fvgs) > p.fvg_history + 1:
                fvgs.pop(0)
        keep = []
        for g in fvgs:
            if (l[i] <= g["bottom"]) if g["d"] == 1 else (h[i] >= g["top"]):
                continue  # fully filled -> indicator deletes it
            if (l[i] < g["top"]) if g["d"] == 1 else (h[i] > g["bottom"]):
                g["mitigated"] = True
            keep.append(g)
        fvgs = keep

        brk = st.update(i)
        if brk:
            funnel[f"0. {brk} printed"] += 1
        if trade and p.exit_on_choch and brk == "CHoCH" and st.event["dir"] == -trade.direction:
            close_trade(trade, times[i], c[i], "opposite_choch", p.spread)
            trades.append(trade)
            trade = None

        if trade or st.dir == 0 or i < 30:
            continue
        d = 1 if st.dir == 2 else -1
        rng = st.high - st.low
        if rng <= 0:
            continue
        best = None
        for g in fvgs:
            if g["d"] != d or g["mitigated"] or g["top"] - g["bottom"] < p.min_fvg_atr * atr14[i]:
                continue
            entry = g["top"] if d == 1 else g["bottom"]
            retrace = (st.high - entry) / rng if d == 1 else (entry - st.low) / rng
            # zone_max near 1 can put the entry on the stop: zero risk -> infinite R
            if p.zone_min <= retrace <= p.zone_max and retrace < 1 - 0.1 * atr14[i] / rng and (best is None or (entry > best[0] if d == 1 else entry < best[0])):
                best = (entry, g)
        if best:
            entry, g = best
            stop_raw = st.low if d == 1 else st.high
            order = dict(direction=d, entry=entry, stop=stop_raw - d * p.stop_buffer_atr * atr14[i], stop_raw=stop_raw,
                         target=st.high if d == 1 else st.low, fvg=g, atr=atr14[i], created=i,
                         s=dict(high=st.high, low=st.low, high_idx=st.high_idx, low_idx=st.low_idx, dir=st.dir,
                                event=st.event, fibs={f: st.fib(f) for f in (0.382, 0.5, 0.618, 0.705, 0.786)},
                                zone=(st.fib(p.zone_min), st.fib(p.zone_max))))
            if not g.get("armed"):
                g["armed"] = True
                funnel["1. FVG in fib zone (order)"] += 1
    return trades


def _explain(times, c, order, p) -> dict:
    ex = an.Explainer()
    tf = TF_LABEL[p.timeframe]
    s_, e, d, g = order["s"], order["s"]["event"], order["direction"], order["fvg"]
    up = d == 1
    arrow = "↑" if up else "↓"
    s = ex.step(f"{tf} structure {'bullish' if up else 'bearish'} — last {e['kind']} {arrow}",
                f"Candle {an.fmt_t(times, e['bar'])} {'closed' if p.body_break else 'traded'} "
                f"{'above' if up else 'below'} the structure {'high' if up else 'low'} {e['level']:.2f} "
                f"({an.fmt_t(times, e['level_idx'])}). Current structure: high {s_['high']:.2f} "
                f"({an.fmt_t(times, s_['high_idx'])}), low {s_['low']:.2f} ({an.fmt_t(times, s_['low_idx'])}).")
    ex.add(an.line(an.ts(times, e["level_idx"]), an.ts(times, e["bar"]), e["level"], "bos", f"{e['kind']} {arrow}", s,
                   f"Broke {e['level']:.2f}"),
           an.line(an.ts(times, s_["high_idx"]), None, s_["high"], "range", "Structure high", s, f"{s_['high']:.2f}"),
           an.line(an.ts(times, s_["low_idx"]), None, s_["low"], "range", "Structure low", s, f"{s_['low']:.2f}"))

    z1, z2 = s_["zone"]
    start = an.ts(times, s_["high_idx"] if not up else s_["low_idx"])
    s = ex.step(f"Fib zone {p.zone_min}–{p.zone_max} ({'discount' if up else 'premium'})",
                f"Retracement {p.zone_min} = {z1:.2f}, {p.zone_max} = {z2:.2f} of the current structure; "
                f"0.5 = {s_['fibs'][0.5]:.2f}.")
    ex.add(an.box(start, None, max(z1, z2), min(z1, z2), "discount" if up else "premium", f"Fib {p.zone_min}–{p.zone_max}", s,
                  f"{min(z1, z2):.2f} – {max(z1, z2):.2f}"),
           an.line(start, None, s_["fibs"][0.5], "eq", "0.5", s, f"{s_['fibs'][0.5]:.2f}", dashed=True))

    an.fvg(ex, times, g["bar"] - 1, g["top"], g["bottom"], d, p.min_fvg_atr * order["atr"], tf,
           f"Unfilled {'bullish' if up else 'bearish'} FVG inside the zone")
    buffer = f" + {p.stop_buffer_atr}×ATR ({p.stop_buffer_atr * order['atr']:.2f})" if p.stop_buffer_atr else ""
    if p.target == "structure":
        rr = abs(order["target"] - order["entry"]) / abs(order["entry"] - order["stop"])
        an.risk(ex, d, order["entry"], order["stop"], round(rr, 2),
                f"structure {'low' if up else 'high'}{buffer}", f"(target = structure {'high' if up else 'low'} {order['target']:.2f})")
    else:
        an.risk(ex, d, order["entry"], order["stop"], p.rr, f"structure {'low' if up else 'high'}{buffer}",
                "of the un-buffered stop distance" if p.stop_buffer_atr else "")
    return ex.done()
