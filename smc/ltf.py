"""Shared multi-timeframe plumbing and the 5M confirmation sequence used by Systems 2 and 3."""

import numpy as np
import pandas as pd

from smc.structure import StructureTracker, atr, fvg_at


class Bars:
    def __init__(self, df: pd.DataFrame):
        self.times = df.index
        self.o, self.h, self.l, self.c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
        self.atr = atr(df)
        self.arrays = {"high": self.h, "low": self.l, "close": self.c}

    def __len__(self):
        return len(self.c)


def h1_index_of(m5: pd.DataFrame, h1: pd.DataFrame) -> np.ndarray:
    """For each M5 bar, the position of the H1 bar it belongs to."""
    return h1.index.get_indexer(m5.index.floor("1h"))


class LtfSetup:
    """Walks M5 bars after a HTF trigger: [sweep] -> MSS -> FVG limit order (or close entry).

    step(i) is called once per closed M5 bar and returns None (keep going), "expired", or an
    order dict ({direction, entry, stop, invalid, created, market}).
    """

    def __init__(self, m5: Bars, direction: int, start: int, p, need_sweep: bool, stop_floor: float | None = None,
                 zone=(None, None), target_level=None, funnel=None):
        self.m5, self.d, self.p = m5, direction, p
        self.start, self.need_sweep = start, need_sweep
        self.stop_floor, self.zone, self.target_level = stop_floor, zone, target_level
        self.sweep_idx = None if need_sweep else start
        self.mss_idx = None
        self.funnel = {} if funnel is None else funnel
        self.info: dict = {}  # what happened, for the trade explanation
        self.tracker = StructureTracker(m5.arrays, p.ltf_pivot, p.ltf_pivot, p.ltf_age)
        for k in range(max(0, start - p.ltf_warmup), start):
            self.tracker.update(k)

    def _swept(self, i: int):
        m, d = self.m5, self.d
        if d == 1:
            return next((s for s in self.tracker.lows if m.l[i] < s.price < m.c[i]), None)
        return next((s for s in self.tracker.highs if m.c[i] < s.price < m.h[i]), None)

    def _stop(self, i: int) -> float:
        m, d = self.m5, self.d
        lo = self.sweep_idx if self.need_sweep else self.start
        ext = m.l[lo : i + 1].min() if d == 1 else m.h[lo : i + 1].max()
        if self.stop_floor is not None:
            ext = min(ext, self.stop_floor) if d == 1 else max(ext, self.stop_floor)
        return ext

    def step(self, i: int):
        m, d, p = self.m5, self.d, self.p
        if self.sweep_idx is None:
            swept = self._swept(i)
            if swept:
                self.sweep_idx = i
                self.info["sweep"] = (i, swept.price, swept.idx)
                self.funnel["3. 5M sweep"] = self.funnel.get("3. 5M sweep", 0) + 1
            elif i - self.start >= p.sweep_window:
                self.tracker.update(i)
                return "expired"

        bos = self.tracker.update(i)
        if self.sweep_idx is None:
            return None

        if self.mss_idx is None:
            after_sweep = i > self.sweep_idx or not self.need_sweep
            if bos == d and after_sweep:
                self.mss_idx = i
                self.info["mss"] = self.tracker.last_bos
                self.funnel["4. 5M MSS"] = self.funnel.get("4. 5M MSS", 0) + 1
            elif bos == -d and after_sweep:
                return "expired"  # sweep failed: structure broke the other way
            elif i - self.sweep_idx >= p.mss_window:
                return "expired"
            if self.mss_idx is None:
                return None

        base = dict(direction=d, created=i, zone=self.zone, target_level=self.target_level)
        if p.entry_mode == "close":
            self.info["close"] = i
            return base | dict(entry=m.c[i], stop=self._stop(i), invalid=None, market=True)

        if i - self.mss_idx > p.fvg_window:
            return "expired"
        gap = fvg_at(i, m.h, m.l, p.min_ltf_fvg_atr * m.atr[i])
        if gap and gap[0] == d and i - 2 >= self.sweep_idx:
            _, top, bottom = gap
            self.info["fvg"] = (i, top, bottom, p.min_ltf_fvg_atr * m.atr[i])
            return base | dict(entry=top if d == 1 else bottom, stop=self._stop(i),
                               invalid=bottom if d == 1 else top, market=False)
        return None
