"""Paired test of structural filters: does a filter improve the SAME base combo, across many combos and years?

    uv run python -m smc.filters system3            # run, then analyse
    uv run python -m smc.filters system3 --report   # analyse results/<system>_filters.csv
"""

import itertools
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pandas as pd

from build_data import load
from smc.optimize import YEARS
from smc.systems import SYSTEMS

N_BASE = 150
EARLY, LATE = [2020, 2021, 2022, 2023], [2024, 2025, 2026]
VARIANTS = {
    "baseline": {},
    "session=london": {"session": "london"},
    "session=ny": {"session": "ny"},
    "session=london_ny": {"session": "london_ny"},
    "trend=with": {"trend": "with"},
    "trend=against": {"trend": "against"},
    "vol=low": {"vol": "low"},
    "vol=high": {"vol": "high"},
}

_data = _module = None


def _init(name: str):
    global _data, _module
    _module = SYSTEMS[name]
    _data = {tf: load(tf) for tf in _module.TIMEFRAMES}


def evaluate(job: tuple) -> dict:
    base_id, base, variant = job
    p = replace(_module.Params(), **base, **VARIANTS[variant])
    trades = _module.run(_data, p)
    row = {"base": base_id, "variant": variant}
    years = np.array([t.entry_time.year for t in trades])
    r = np.array([t.r for t in trades])
    for y in YEARS:
        row[f"n_{y}"] = int((years == y).sum())
        row[f"r_{y}"] = float(r[years == y].sum())
    return row


def _avg(df: pd.DataFrame, years) -> pd.Series:
    n = sum(df[f"n_{y}"] for y in years)
    return sum(df[f"r_{y}"] for y in years) / n.replace(0, np.nan)


def analyse(df: pd.DataFrame) -> pd.DataFrame:
    base = df[df.variant == "baseline"].set_index("base")
    rows = []
    for v, g in df.groupby("variant", sort=False):
        g = g.set_index("base").loc[base.index]
        diff_all = _avg(g, YEARS) - _avg(base, YEARS)
        per_year = [(_avg(g, [y]) - _avg(base, [y])).mean() for y in YEARS]
        n = sum(g[f"n_{y}"] for y in YEARS)
        nb = sum(base[f"n_{y}"] for y in YEARS)
        rows.append({
            "variant": v,
            "trades_kept": (n / nb).median(),
            "avg_r": _avg(g, YEARS).median(),
            "avg_r_2020_23": _avg(g, EARLY).median(),
            "avg_r_2024_26": _avg(g, LATE).median(),
            "improves_combos": (diff_all > 0).mean(),
            "mean_gain": diff_all.mean(),
            "gain_2020_23": (_avg(g, EARLY) - _avg(base, EARLY)).mean(),
            "gain_2024_26": (_avg(g, LATE) - _avg(base, LATE)).mean(),
            "years_improved": sum(x > 0 for x in per_year),
            "positive_combos": (_avg(g, YEARS) > 0).mean(),
            **{f"gain_{y}": x for y, x in zip(YEARS, per_year)},
        })
    return pd.DataFrame(rows)


def report(name: str, df: pd.DataFrame) -> None:
    a = analyse(df)
    pd.set_option("display.width", 250)
    fmt = lambda x: f"{x:+.3f}" if isinstance(x, float) else str(x)  # noqa: E731
    print(f"{df.base.nunique()} base combos x {df.variant.nunique()} variants. "
          "Gains are avg R/trade vs the SAME combo without the filter.\n")
    cols = ["variant", "trades_kept", "avg_r", "avg_r_2020_23", "avg_r_2024_26", "improves_combos",
            "mean_gain", "gain_2020_23", "gain_2024_26", "years_improved", "positive_combos"]
    print(a[cols].to_string(index=False, formatters={c: fmt for c in cols[2:] if c not in ("years_improved",)}
                            | {"trades_kept": lambda x: f"{x:.0%}", "improves_combos": lambda x: f"{x:.0%}",
                               "positive_combos": lambda x: f"{x:.0%}"}))
    print("\nMean gain by year:")
    print(a[["variant"] + [f"gain_{y}" for y in YEARS]].to_string(index=False, float_format=lambda x: f"{x:+.3f}"))
    a.to_csv(Path("results") / f"{name}_filters_summary.csv", index=False)


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "system3"
    path = Path("results") / f"{name}_filters.csv"
    if "--report" not in sys.argv:
        module = SYSTEMS[name]
        grid = list(itertools.product(*module.OPT_GRID.values()))
        bases = [dict(zip(module.OPT_GRID, v)) for v in random.Random(0).sample(grid, N_BASE)]
        jobs = [(i, b, v) for i, b in enumerate(bases) for v in VARIANTS]
        print(f"{name}: {len(jobs)} backtests ({N_BASE} base combos x {len(VARIANTS)} variants)...", flush=True)
        with ProcessPoolExecutor(initializer=_init, initargs=(name,)) as pool:
            rows = list(pool.map(evaluate, jobs, chunksize=4))
        pd.DataFrame(rows).to_csv(path, index=False)
    report(name, pd.read_csv(path))
