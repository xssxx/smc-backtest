"""System 1: 1H equal highs/lows sweep -> FVG retest, filtered by BOS bias and premium/discount."""

from collections import Counter
from dataclasses import dataclass

from smc import annotate as an
from smc.backtest import Trade, close_trade
from smc.structure import SmcStructure, StructureTracker, atr, equal_levels, fvg_at, make_structure

NAME = "System 1 · Equal-level sweep + FVG"
DESCRIPTION = "Single timeframe (15M by default): equal highs/lows sweep, then FVG retest, filtered by SMC trend and premium/discount."
TIMEFRAMES = ("h1", "m15", "m5")
TF_LABEL = {"h1": "1H", "m15": "15M", "m5": "5M"}
BARS_PER_DAY = {"h1": 24, "m15": 96, "m5": 288}
CHART_TF = "m15"


@dataclass(frozen=True)
class Params:
    timeframe: str = "m15"  # h1 | m15 | m5 — all windows/pivots below are in bars of this timeframe
    structure: str = "smc"  # smc (slide rules) | smc_fast (IDM re-anchors) | pivot (n-bar pivots)
    bias_pivot: int = 10  # pivot structure only: bars each side for bias swings
    pool_pivot: int = 3  # internal structure: equal highs/lows
    pool_age: int = 200  # bars a swing stays eligible as liquidity
    eq_tol: float = 0.001  # equal highs/lows tolerance, fraction of price
    min_fvg_atr: float = 0.2  # min FVG size as multiple of ATR(14)
    fvg_window: int = 12  # bars after the sweep to find an FVG
    fill_window: int = 48  # bars an FVG limit order stays open
    max_swing_days: float = 5.0  # SMC structure resets when its true swing is older than this; 0 = never
    stop_buffer_atr: float = 1.0  # extra stop distance beyond the sweep extreme, x ATR(14)
    rr: float = 2.0
    spread: float = 0.30  # round-trip cost in price units


OPTIONS = {"timeframe": list(TF_LABEL), "structure": ["smc", "smc_fast", "pivot"]}

HELP = {
    "timeframe": "Chart timeframe the whole strategy runs on; windows and pivots are counted in its bars",
    "structure": "smc = slide rules (true swing, IDM, CHoCH); smc_fast = same but IDM moves to the latest pullback; pivot = old n-bar pivots",
    "bias_pivot": "Only for structure=pivot: bars each side for bias swings",
    "pool_pivot": "Bars each side for internal swings (equal highs/lows)",
    "pool_age": "Bars a swing stays valid as liquidity",
    "eq_tol": "Max gap between equal highs/lows, fraction of price",
    "min_fvg_atr": "Smallest FVG accepted, as a multiple of ATR(14)",
    "fvg_window": "Bars after the sweep to find an FVG",
    "fill_window": "Bars the FVG limit order stays open",
    "max_swing_days": "Day-trade lookback: if the SMC true swing is older than this many days, the structure restarts from recent price. 0 = never (slide rules as written)",
    "stop_buffer_atr": "Extra stop room beyond the sweep extreme, × ATR(14); the target stays at RR × the un-buffered distance. The sweep low is itself liquidity that often gets tapped by a small wick",
    "rr": "Target as a multiple of risk",
    "spread": "Round-trip spread + commission per trade ($)",
}

GRID = {
    "structure": ["smc", "smc_fast"],
    "pool_pivot": [2, 3, 5],
    "eq_tol": [0.001, 0.002, 0.003],
    "min_fvg_atr": [0.1, 0.2],
    "fvg_window": [12, 24],
    "rr": [1.5, 2.0, 3.0],
}

# Larger grid for smc.optimize (cross-validated search). 1H is left out: too few trades per year to score.
OPT_GRID = {
    "timeframe": ["m15", "m5"],
    "structure": ["smc", "smc_fast"],
    "pool_pivot": [2, 3, 5],
    "eq_tol": [0.001, 0.002, 0.003],
    "min_fvg_atr": [0.1, 0.2, 0.3],
    "fvg_window": [12, 24],
    "fill_window": [24, 48],
    "stop_buffer_atr": [0.0, 0.5, 1.0],
    "rr": [1.5, 2.0, 3.0],
}


def run(data: dict, p: Params, funnel: Counter | None = None) -> list[Trade]:
    funnel = Counter() if funnel is None else funnel
    df = data[p.timeframe]
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    times = df.index
    atr14 = atr(df)
    # A sweep of internal equal lows usually breaks the latest internal low, so bias
    # must come from larger swings or every long sweep would flip it bearish.
    st = make_structure(p.structure, df, p.bias_pivot, p.pool_age, round(p.max_swing_days * BARS_PER_DAY[p.timeframe]))
    pools = StructureTracker(df, p.pool_pivot, p.pool_pivot, p.pool_age)

    trades: list[Trade] = []
    trade: Trade | None = None
    sweep = None  # (direction, bar index, (pool level, swing a, swing b))
    order = None  # dict(direction, entry, stop, bottom/top invalidation, created)

    for i in range(len(df)):
        # 1. manage open trade intrabar (stop assumed first when both are touched)
        if trade and trade.entry_time != times[i]:
            d = trade.direction
            if (l[i] <= trade.stop) if d == 1 else (h[i] >= trade.stop):
                close_trade(trade, times[i], trade.stop, "stop", p.spread)
            elif (h[i] >= trade.target) if d == 1 else (l[i] <= trade.target):
                close_trade(trade, times[i], trade.target, "target", p.spread)
            if trade.exit_time is not None:
                trades.append(trade)
                trade = None

        # 2. pending FVG limit order
        if order and not trade:
            d, entry = order["direction"], order["entry"]
            if (l[i] <= entry) if d == 1 else (h[i] >= entry):
                fill = min(o[i], entry) if d == 1 else max(o[i], entry)
                # target from the un-buffered stop: the buffer only gives the stop room, it doesn't move the target
                risk = abs(fill - order["stop_raw"])
                trade = Trade(d, times[i], fill, order["stop"], fill + d * p.rr * risk, context=order["context"])
                funnel["3. order filled"] += 1
                order = None
                if (l[i] <= trade.stop) if d == 1 else (h[i] >= trade.stop):
                    close_trade(trade, times[i], trade.stop, "stop", p.spread)
                    trades.append(trade)
                    trade = None
            elif i - order["created"] > p.fill_window or (c[i] < order["invalid"] if d == 1 else c[i] > order["invalid"]):
                order = None

        # 3. sweep of equal highs/lows, using liquidity known before this bar
        if not trade and not order and not sweep and st.bias != 0:
            pool = None
            if st.bias == 1:
                pool = next((x for x in equal_levels(pools.lows, p.eq_tol, -1) if l[i] < x[0] < c[i]), None)
            elif st.bias == -1:
                pool = next((x for x in equal_levels(pools.highs, p.eq_tol, 1) if c[i] < x[0] < h[i]), None)
            if pool:
                sweep = (st.bias, i, pool)
                funnel["1. equal lows/highs swept"] += 1

        # 4. structure update at bar close
        pools.update(i)
        bos = st.update(i)
        if trade and bos == -trade.direction:
            close_trade(trade, times[i], c[i], "opposite_bos", p.spread)
            trades.append(trade)
            trade = None
        if bos and sweep and sweep[0] != bos:
            funnel["x bias flipped"] += 1
            sweep = None
        if bos and order and order["direction"] != bos:
            order = None

        # 5. FVG after the sweep, in discount (longs) / premium (shorts)
        if sweep and not order and not trade:
            d, s_idx, pool = sweep
            if i - s_idx > p.fvg_window:
                funnel["x no FVG in zone"] += 1
                sweep = None
            elif i - 2 >= s_idx:
                gap = fvg_at(i, h, l, p.min_fvg_atr * atr14[i])
                eq = st.equilibrium
                if gap and gap[0] == d and eq is not None:
                    _, top, bottom = gap
                    mid = (top + bottom) / 2
                    if (mid < eq) if d == 1 else (mid > eq):
                        stop_raw = l[s_idx : i + 1].min() if d == 1 else h[s_idx : i + 1].max()
                        stop = stop_raw - d * p.stop_buffer_atr * atr14[i]
                        entry = top if d == 1 else bottom
                        funnel["2. FVG in zone (order)"] += 1
                        ctx = _explain(times, h, l, c, st, pool, s_idx, i, top, bottom, entry, stop, d, p, atr14[i])
                        order = dict(direction=d, entry=entry, stop=stop, stop_raw=stop_raw, created=i,
                                     invalid=bottom if d == 1 else top, context=ctx)
                        sweep = None
    return trades



def _explain(times, h, l, c, st, pool, s_idx, i, top, bottom, entry, stop, d, p, atr_i) -> dict:
    ex = an.Explainer()
    tf = TF_LABEL[p.timeframe]
    if isinstance(st, SmcStructure):
        an.smc_structure(ex, times, st.snapshot(), c, tf)
    else:
        an.bos(ex, times, st.last_bos, c, tf, p.bias_pivot)

    level, a, b = pool
    side = "lows" if d == 1 else "highs"
    gap = abs(a.price - b.price)
    s = ex.step(f"Equal {side} = liquidity pool",
                f"Pivot {side[:-1]} ({p.pool_pivot} แท่งซ้าย-ขวา) 2 จุด: {a.price:.2f} ({an.fmt_t(times, a.idx)}) และ "
                f"{b.price:.2f} ({an.fmt_t(times, b.idx)}) ห่างกัน {gap:.2f} ({gap / a.price:.3%}) ≤ {p.eq_tol:.2%} "
                f"→ นับเป็น equal {side} = pool ที่ {level:.2f}. Stop ของคนที่{'ซื้อ' if d == 1 else 'ขาย'}มักกองอยู่"
                f"{'ใต้' if d == 1 else 'เหนือ'}ระดับนี้.")
    ex.add(an.point(an.ts(times, a.idx), a.price, "pool", "EQ", s, f"{a.price:.2f}"),
           an.point(an.ts(times, b.idx), b.price, "pool", "EQ", s, f"{b.price:.2f}"),
           an.line(an.ts(times, min(a.idx, b.idx)), an.ts(times, s_idx), level, "pool", f"Equal {side}", s,
                   f"Liquidity ที่ {level:.2f}"))

    ext = l[s_idx] if d == 1 else h[s_idx]
    s = ex.step("กวาด liquidity (sweep)",
                f"แท่ง {an.fmt_t(times, s_idx)} ไส้{'ลง' if d == 1 else 'ขึ้น'}ไปถึง {ext:.2f} เลย pool {level:.2f} ไป "
                f"{abs(ext - level):.2f} แล้วปิดกลับ{'ขึ้น' if d == 1 else 'ลง'}มาที่ {c[s_idx]:.2f} "
                f"{'เหนือ' if d == 1 else 'ใต้'} pool → กวาด stop แล้วกลับตัว (ถ้าปิด{'ใต้' if d == 1 else 'เหนือ'} pool จะไม่นับ). "
                f"ตอนนั้นเทรนด์ต้องเป็น{'ขาขึ้น' if d == 1 else 'ขาลง'}.")
    ex.add(an.point(an.ts(times, s_idx), ext, "sweep", "Sweep", s, f"ไส้ {ext:.2f}, ปิด {c[s_idx]:.2f}"))

    an.fvg(ex, times, i, top, bottom, d, p.min_fvg_atr * atr_i, tf,
           f"{'Bullish' if d == 1 else 'Bearish'} FVG ภายใน {i - s_idx} แท่งหลัง sweep (≤ {p.fvg_window})")
    an.premium_discount(ex, times, st.last_high, st.last_low, d, (top + bottom) / 2, "FVG", tf,
                        points=not isinstance(st, SmcStructure))
    buffer = f" + buffer {p.stop_buffer_atr}×ATR ({p.stop_buffer_atr * atr_i:.2f})" if p.stop_buffer_atr else ""
    an.risk(ex, d, entry, stop, p.rr, f"{'ต่ำ' if d == 1 else 'สูง'}สุดตั้งแต่ sweep{buffer}",
            "ของระยะ stop ก่อนบวก buffer" if p.stop_buffer_atr else "")
    return ex.done()
