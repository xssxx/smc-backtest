"""System 2: 1H bias + FVG POI in discount/premium -> 5M sweep + MSS -> 5M FVG retest (or close)."""

from collections import Counter
from dataclasses import dataclass

from smc import annotate as an
from smc.backtest import Trade, check_exit, close_trade, open_trade, try_fill
from smc.ltf import Bars, LtfSetup, h1_index_of
from smc.structure import SmcStructure, fvg_at, make_structure

NAME = "System 2 · 1H POI + 5M confirmation"
DESCRIPTION = "1H BOS bias and FVG point of interest in discount/premium; on touch, 5M sweep + MSS, enter on 5M FVG retest."
TIMEFRAMES = ("h1", "m5")
CHART_TF = "m5"


@dataclass(frozen=True)
class Params:
    structure: str = "smc_fast"  # 1H structure: smc | smc_fast | pivot
    bias_pivot: int = 10  # pivot structure only: 1H bars each side for bias swings
    min_fvg_atr: float = 0.3  # 1H POI FVG min size, x 1H ATR(14)
    poi_age: int = 72  # 1H bars a POI stays valid
    ltf_pivot: int = 3  # 5M pivot bars each side
    ltf_age: int = 72  # 5M bars a swing stays eligible as liquidity
    ltf_warmup: int = 100  # 5M bars of history loaded when a POI is touched
    sweep_window: int = 36  # 5M bars after POI touch to see a sweep
    mss_window: int = 36  # 5M bars after the sweep to see an MSS
    fvg_window: int = 12  # 5M bars after the MSS to see an FVG
    min_ltf_fvg_atr: float = 0.2  # 5M FVG min size, x 5M ATR(14)
    fill_window: int = 36  # 5M bars the FVG limit order stays open
    entry_mode: str = "fvg"  # "fvg" (limit at 5M FVG) or "close" (MSS candle close)
    rr: float = 2.0
    spread: float = 0.30


OPTIONS = {"structure": ["smc", "smc_fast", "pivot"], "entry_mode": ["fvg", "close"]}

HELP = {
    "structure": "1H structure: smc = slide rules (true swing, IDM, CHoCH); smc_fast = IDM moves to the latest pullback; pivot = old n-bar pivots",
    "bias_pivot": "Only for structure=pivot: 1H bars each side for bias swings",
    "min_fvg_atr": "Smallest 1H FVG accepted as a POI, × 1H ATR(14)",
    "poi_age": "1H bars a POI stays valid before it is dropped",
    "ltf_pivot": "5M bars each side for 5M swings (sweep and MSS)",
    "ltf_age": "5M bars a 5M swing stays eligible to be swept",
    "ltf_warmup": "5M bars of history scanned when price reaches the POI",
    "sweep_window": "5M bars after the POI touch to see a 5M sweep",
    "mss_window": "5M bars after the sweep to see a market structure shift",
    "fvg_window": "5M bars after the MSS to see a 5M FVG",
    "min_ltf_fvg_atr": "Smallest 5M FVG accepted, × 5M ATR(14)",
    "fill_window": "5M bars the FVG limit order stays open",
    "entry_mode": "fvg = limit at 5M FVG retest · close = enter at MSS candle close",
    "rr": "Target as a multiple of risk",
    "spread": "Round-trip spread + commission per trade ($)",
}

GRID = {
    "structure": ["smc", "smc_fast", "pivot"],
    "min_fvg_atr": [0.2, 0.5],
    "ltf_pivot": [2, 3, 5],
    "mss_window": [24, 48],
    "entry_mode": ["fvg", "close"],
    "rr": [1.5, 2.0, 3.0],
}


EXPIRED = ["x no 5M sweep", "x no 5M MSS", "x no 5M FVG"]


def run(data: dict, p: Params, funnel: Counter | None = None) -> list[Trade]:
    funnel = Counter() if funnel is None else funnel
    h1, m5 = Bars(data["h1"]), Bars(data["m5"])
    h1_of = h1_index_of(data["m5"], data["h1"])
    st = make_structure(p.structure, h1.arrays, p.bias_pivot)

    trades: list[Trade] = []
    pois: list[dict] = []
    trade = order = setup = None
    hp = 0

    for i in range(len(m5)):
        # H1 bars that closed before this M5 bar opened
        while hp < h1_of[i]:
            bos = st.update(hp)
            if bos:
                pois = [x for x in pois if x["direction"] == bos]
                if setup and setup.d != bos:
                    setup = None
                if order and order["direction"] != bos:
                    order = None
                if trade and trade.direction == -bos:
                    close_trade(trade, m5.times[i - 1], h1.c[hp], "opposite_bos", p.spread)
                    trades.append(trade)
                    trade = None
            pois = [x for x in pois if hp - x["created"] <= p.poi_age
                    and not ((h1.c[hp] < x["bottom"]) if x["direction"] == 1 else (h1.c[hp] > x["top"]))]
            gap = fvg_at(hp, h1.h, h1.l, p.min_fvg_atr * h1.atr[hp])
            eq = st.equilibrium
            if gap and gap[0] == st.bias and eq is not None:
                d, top, bottom = gap
                if ((top + bottom) / 2 < eq) if d == 1 else ((top + bottom) / 2 > eq):
                    pois.append(dict(direction=d, top=top, bottom=bottom, created=hp, bos=st.last_bos,
                                     snap=st.snapshot() if isinstance(st, SmcStructure) else None,
                                     sh=st.last_high, sl=st.last_low, min_size=p.min_fvg_atr * h1.atr[hp]))
                    funnel["1. 1H POI found"] += 1
            hp += 1

        if trade and trade.entry_time != m5.times[i] and check_exit(trade, m5.times[i], m5.h[i], m5.l[i], p.spread):
            trades.append(trade)
            trade = None

        if order and not trade:
            filled = try_fill(order, m5.times[i], m5.o[i], m5.h[i], m5.l[i], p.rr, p.spread)
            if filled:
                funnel["6. order filled"] += 1
                trade, closed = filled
                order = None
                if closed:
                    trades.append(trade)
                    trade = None
            elif i - order["created"] > p.fill_window or (
                (m5.c[i] < order["invalid"]) if order["direction"] == 1 else (m5.c[i] > order["invalid"])
            ):
                order = None

        if not (trade or order or setup):
            for x in pois:
                if (m5.l[i] <= x["top"]) if x["direction"] == 1 else (m5.h[i] >= x["bottom"]):
                    setup = LtfSetup(m5, x["direction"], i, p, need_sweep=True, zone=(x["top"], x["bottom"]),
                                     funnel=funnel)
                    setup.poi, setup.touch = x, i
                    pois.remove(x)
                    funnel["2. price reached POI"] += 1
                    break

        if setup and not (trade or order):
            res = setup.step(i)
            if res == "expired":
                funnel[EXPIRED[(setup.sweep_idx is not None) + (setup.mss_idx is not None)]] += 1
                setup = None
            elif res:
                res["context"] = _explain(h1, m5, setup, res, p)
                setup = None
                funnel["5. entry signal"] += 1
                if res["market"]:
                    funnel["6. order filled"] += 1
                    trade, _ = open_trade(res, m5.times[i], res["entry"], p.rr, p.spread)
                else:
                    order = res
    return trades


def _explain(h1: Bars, m5: Bars, setup: LtfSetup, order: dict, p: Params) -> dict:
    x, d = setup.poi, setup.d
    ex = an.Explainer()
    if x["snap"]:
        an.smc_structure(ex, h1.times, x["snap"], h1.c, "1H")
    else:
        an.bos(ex, h1.times, x["bos"], h1.c, "1H", p.bias_pivot)
    an.fvg(ex, h1.times, x["created"], x["top"], x["bottom"], d, x["min_size"], "1H",
           f"1H {'bullish' if d == 1 else 'bearish'} FVG = จุดสนใจ (POI)")
    an.premium_discount(ex, h1.times, x["sh"], x["sl"], d, (x["top"] + x["bottom"]) / 2, "POI", "1H",
                        points=x["snap"] is None)
    t = setup.touch
    edge = x["top"] if d == 1 else x["bottom"]
    s = ex.step("ราคากลับมาแตะ POI",
                f"แท่ง 5M {an.fmt_t(m5.times, t)} {'ลง' if d == 1 else 'ขึ้น'}ไปถึง {(m5.l[t] if d == 1 else m5.h[t]):.2f} แตะขอบ POI "
                f"{edge:.2f} → เริ่มรอสัญญาณยืนยันบน 5M.")
    ex.add(an.point(an.ts(m5.times, t), m5.l[t] if d == 1 else m5.h[t], "touch", "POI touch", s))
    an.ltf_confirmation(ex, m5, setup.info, d, p)
    an.risk(ex, d, order["entry"], order["stop"], p.rr, "เลยไส้ของ 5M sweep")
    return ex.done()
