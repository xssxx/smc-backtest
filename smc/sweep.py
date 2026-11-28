"""Grid search: tune on 2020-2023, check on 2024+.  uv run python -m smc.sweep system2"""

import itertools
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

import pandas as pd

from build_data import load
from smc.systems import SYSTEMS

SPLIT = pd.Timestamp("2024-01-01", tz="UTC")

_data = None
_module = None


def _init(name: str):
    global _data, _module
    _module = SYSTEMS[name]
    _data = {tf: load(tf) for tf in _module.TIMEFRAMES}


def _stats(r: pd.Series, prefix: str) -> dict:
    losses = -r[r <= 0].sum()
    return {
        f"{prefix}_n": len(r),
        f"{prefix}_win": (r > 0).mean() if len(r) else 0.0,
        f"{prefix}_avg_r": r.mean() if len(r) else 0.0,
        f"{prefix}_total_r": r.sum(),
        f"{prefix}_pf": r[r > 0].sum() / losses if losses else float("nan"),
    }


def evaluate(values: tuple) -> dict:
    p = replace(_module.Params(), **dict(zip(_module.GRID, values)))
    trades = _module.run(_data, p)
    times = pd.Series([t.entry_time for t in trades], dtype="datetime64[ns, UTC]")
    r = pd.Series([t.r for t in trades], dtype=float)
    return asdict(p) | _stats(r[times < SPLIT], "train") | _stats(r[times >= SPLIT], "test")


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "system1"
    grid = SYSTEMS[name].GRID
    combos = list(itertools.product(*grid.values()))
    print(f"{name}: running {len(combos)} combinations...")
    with ProcessPoolExecutor(initializer=_init, initargs=(name,)) as pool:
        rows = list(pool.map(evaluate, combos, chunksize=2))

    res = pd.DataFrame(rows)
    Path("results").mkdir(exist_ok=True)
    res.to_csv(f"results/{name}_sweep.csv", index=False)

    cols = list(grid) + ["train_n", "train_win", "train_avg_r", "train_pf", "test_n", "test_win", "test_avg_r", "test_pf"]
    pd.set_option("display.width", 250)
    eligible = res[res.train_n >= 30].sort_values("train_avg_r", ascending=False)
    print(f"\nTop 15 by train avg R (train trades >= 30, {len(eligible)} eligible):")
    print(eligible[cols].head(15).to_string(index=False, float_format=lambda x: f"{x:.3g}"))

    print("\nCombos with positive avg R:")
    print(f"  train: {(res.train_avg_r > 0).mean():.0%}   test: {(res.test_avg_r > 0).mean():.0%}")
    print(f"  train-positive that stay positive in test: "
          f"{((res.train_avg_r > 0) & (res.test_avg_r > 0)).sum()} / {(res.train_avg_r > 0).sum()}")
    print(f"\nCorrelation of train vs test avg R: {res.train_avg_r.corr(res.test_avg_r):.2f}")
    print(f"Trade counts: median train {res.train_n.median():.0f}, test {res.test_n.median():.0f}, max total {(res.train_n + res.test_n).max()}")
