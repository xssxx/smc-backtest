from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class Swing:
    idx: int
    price: float


def atr(df: pd.DataFrame, period: int = 14) -> np.ndarray:
    prev_close = df["close"].shift()
    tr = pd.concat(
        [df["high"] - df["low"], (df["high"] - prev_close).abs(), (df["low"] - prev_close).abs()], axis=1
    ).max(axis=1)
    return tr.rolling(period).mean().to_numpy()


def fvg_at(i: int, high: np.ndarray, low: np.ndarray, min_size: float):
    """3-candle gap ending at bar i: returns (direction, top, bottom) or None."""
    if i < 2:
        return None
    if low[i] - high[i - 2] >= min_size:
        return 1, low[i], high[i - 2]
    if low[i - 2] - high[i] >= min_size:
        return -1, low[i - 2], high[i]
    return None


def equal_levels(swings: list[Swing], tol: float, side: int) -> list[tuple[float, Swing, Swing]]:
    """Liquidity pools where 2 swings sit within tol (fraction of price): (level, swing_a, swing_b).
    side=1 for equal highs (level = the higher of the pair), -1 for equal lows (the lower)."""
    ss = sorted(swings, key=lambda s: s.price)
    return [(b.price if side == 1 else a.price, a, b) for a, b in zip(ss, ss[1:]) if b.price - a.price <= tol * a.price]


class StructureTracker:
    """Incremental swing/BOS tracker. Call update(i) once per closed bar, in order.
    A pivot at bar j is only known at bar j + right, so there is no lookahead.
    highs/lows hold untaken swings (liquidity) no older than max_age bars."""

    def __init__(self, df, left: int = 3, right: int = 3, max_age: int = 200):
        self.high = np.asarray(df["high"])
        self.low = np.asarray(df["low"])
        self.close = np.asarray(df["close"])
        self.left, self.right, self.max_age = left, right, max_age
        self.highs: list[Swing] = []
        self.lows: list[Swing] = []
        self.last_high: Swing | None = None
        self.last_low: Swing | None = None
        self.bias = 0
        self.last_bos = None  # (direction, bar index, level, broken swing index)
        self._high_broken = True
        self._low_broken = True

    @property
    def equilibrium(self) -> float | None:
        if self.last_high is None or self.last_low is None:
            return None
        return (self.last_high.price + self.last_low.price) / 2

    def update(self, i: int) -> int:
        """Returns +1/-1 on a bullish/bearish BOS at bar i, else 0."""
        j = i - self.right
        if j >= self.left:
            window = slice(j - self.left, i + 1)
            if self.high[j] == self.high[window].max():
                self.last_high = Swing(j, self.high[j])
                self.highs.append(self.last_high)
                self._high_broken = False
            if self.low[j] == self.low[window].min():
                self.last_low = Swing(j, self.low[j])
                self.lows.append(self.last_low)
                self._low_broken = False

        oldest = i - self.max_age
        self.highs = [s for s in self.highs if s.idx >= oldest and not (s.idx < i and self.high[i] > s.price)]
        self.lows = [s for s in self.lows if s.idx >= oldest and not (s.idx < i and self.low[i] < s.price)]

        if not self._high_broken and self.close[i] > self.last_high.price:
            self._high_broken = True
            self.bias = 1
            self.last_bos = (1, i, self.last_high.price, self.last_high.idx)
            return 1
        if not self._low_broken and self.close[i] < self.last_low.price:
            self._low_broken = True
            self.bias = -1
            self.last_bos = (-1, i, self.last_low.price, self.last_low.idx)
            return -1
        return 0


class SmcStructure:
    """Market structure following the SMC rules (rule numbers refer to docs/slides):

    1. BOS/CHoCH need a candle CLOSE beyond the level, not a wick.
    2. A new leg extreme is unconfirmed until price sweeps the IDM or retraces > 50% of the leg;
       breaking an unconfirmed extreme just extends the leg (no BOS, range does not move).
    3. True swing = the most extreme counter-price between the broken swing and the BOS candle.
    4. IDM = first pullback (1-bar fractal) after the BOS.
    5. CHoCH = close beyond the TRUE swing only; minor swings don't flip the trend. After a CHoCH
       the old leg's extreme becomes the new true swing on the other side.
    6. Premium/discount range = true swing -> current leg extreme, split at 50%.

    Same interface as StructureTracker (bias, equilibrium, last_high, last_low, last_bos, update).
    Call update(i) once per closed bar, in order; no lookahead.
    """

    def __init__(self, df, warmup: int = 24, idm_mode: str = "first", max_age: int = 0):
        # idm_mode "first": IDM stays the first pullback after the BOS (rule 4 as written). In strong trends that
        # pullback is never swept, so the structure grows to a much higher scale.
        # "latest": each new unconfirmed leg extreme re-anchors the IDM to the next pullback, keeping the scale local.
        self.idm_mode = idm_mode
        self.max_age = max_age  # bars; 0 = a true swing never expires
        self.high = np.asarray(df["high"])
        self.low = np.asarray(df["low"])
        self.close = np.asarray(df["close"])
        self.warmup = warmup
        self.bias = 0
        self.swing: Swing | None = None  # protected true swing (low in uptrend, high in downtrend)
        self.leg: Swing | None = None  # current leg extreme (highest high in uptrend)
        self.leg_start = 0
        self.confirmed = False
        self.confirm_how: str | None = None  # "IDM" or "50%"
        self.idm: Swing | None = None
        self.idm_swept_at: int | None = None
        self.last_bos = None  # (direction, bar index, level, broken swing index)
        self.last_event: dict | None = None

    @property
    def last_high(self) -> Swing | None:
        return self.leg if self.bias == 1 else self.swing

    @property
    def last_low(self) -> Swing | None:
        return self.swing if self.bias == 1 else self.leg

    @property
    def equilibrium(self) -> float | None:
        return None if self.swing is None else (self.swing.price + self.leg.price) / 2

    def _ext(self, i: int, d: int) -> float:  # extreme in direction d
        return self.high[i] if d == 1 else self.low[i]

    def _counter(self, lo: int, hi: int, d: int) -> Swing:  # most counter-extreme bar in [lo, hi]
        seg = self.low[lo : hi + 1] if d == 1 else self.high[lo : hi + 1]
        j = lo + int(seg.argmin() if d == 1 else seg.argmax())
        return Swing(j, float(seg[j - lo]))

    def _start_leg(self, i: int) -> None:
        self.leg_start, self.confirmed, self.confirm_how = i, False, None
        self.idm = self.idm_swept_at = None

    def update(self, i: int) -> int:
        """Returns +1/-1 on a bullish/bearish BOS or CHoCH at bar i, else 0."""
        h, l, c = self.high, self.low, self.close
        # Intraday use: a structure anchored on a swing older than max_age is stale, so start over from recent bars.
        if self.bias and self.max_age and i - self.swing.idx > self.max_age:
            self.bias, self.swing, self.leg = 0, None, None
        if self.bias == 0:
            if i < self.warmup:
                return 0
            hi, lo = h[i - self.warmup : i].max(), l[i - self.warmup : i].min()
            d = 1 if c[i] > hi else -1 if c[i] < lo else 0
            if d:
                self.bias = d
                self.swing = self._counter(i - self.warmup, i, d)
                self.leg = Swing(i, float(self._ext(i, d)))
                self._start_leg(i)
                self.last_bos = (d, i, float(hi if d == 1 else lo), i - 1)
                self.last_event = {"kind": "BOS", "d": d, "bar": i, "level": self.last_bos[2], "level_idx": i - 1}
            return d

        d = self.bias
        # rule 5: CHoCH only on a close beyond the true swing
        if (self.swing.price - c[i]) * d > 0:
            broken = self.swing
            self.bias = -d
            self.swing = self.leg  # old leg extreme = new true swing (highest high before a bearish CHoCH)
            j = self._counter(broken.idx, i, d)  # new leg extreme so far, in the new direction
            self.leg = j
            self._start_leg(i)
            self.last_bos = (-d, i, broken.price, broken.idx)
            self.last_event = {"kind": "CHoCH", "d": -d, "bar": i, "level": broken.price, "level_idx": broken.idx}
            return -d

        if (self._ext(i, d) - self.leg.price) * d > 0:
            if self.confirmed and (c[i] - self.leg.price) * d > 0:
                # BOS through a confirmed extreme; rule 3: new true swing
                broken, how, idm, swept = self.leg, self.confirm_how, self.idm, self.idm_swept_at
                self.swing = self._counter(broken.idx, i, d)
                self.leg = Swing(i, float(self._ext(i, d)))
                self._start_leg(i)
                self.last_bos = (d, i, broken.price, broken.idx)
                self.last_event = {"kind": "BOS", "d": d, "bar": i, "level": broken.price, "level_idx": broken.idx,
                                   "confirm": how, "idm": idm, "idm_swept_at": swept}
                return d
            if not self.confirmed:
                self.leg = Swing(i, float(self._ext(i, d)))  # rule 2: unconfirmed high just extends the leg
                if self.idm_mode == "latest":
                    self.leg_start, self.idm = i, None

        if not self.confirmed:
            j = i - 1
            counter = l if d == 1 else h
            if self.idm is None:
                if j - 1 >= self.leg_start and (counter[j - 1] - counter[j]) * d > 0 and (counter[i] - counter[j]) * d > 0:
                    self.idm = Swing(j, float(counter[j]))  # rule 4: first pullback after the BOS
            elif i > self.idm.idx + 1 and (self.idm.price - counter[i]) * d > 0:
                self.confirmed, self.confirm_how, self.idm_swept_at = True, "IDM", i
            if not self.confirmed and (self.equilibrium - counter[i]) * d > 0:
                self.confirmed, self.confirm_how = True, "50%"
        return 0

    def snapshot(self) -> dict:
        """Copy of the state that explains the current bias/range (for trade annotations)."""
        return {"bias": self.bias, "swing": self.swing, "leg": self.leg, "confirmed": self.confirmed,
                "confirm_how": self.confirm_how, "idm": self.idm, "idm_swept_at": self.idm_swept_at,
                "event": dict(self.last_event) if self.last_event else None, "idm_mode": self.idm_mode}


def make_structure(kind: str, df, pivot: int, max_age: int = 200, swing_age: int = 0):
    """'smc' (slide rules, first IDM), 'smc_fast' (IDM re-anchors) or 'pivot' (n-bar pivots)."""
    if kind == "pivot":
        return StructureTracker(df, pivot, pivot, max_age)
    return SmcStructure(df, idm_mode="latest" if kind == "smc_fast" else "first", max_age=swing_age)
