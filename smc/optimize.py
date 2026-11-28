"""GridSearchCV-style optimisation with time-series folds.

    uv run python -m smc.optimize system3          # run the grid, then analyse
    uv run python -m smc.optimize system3 --report # analyse an existing results/<system>_cv.csv

Folds are calendar years. Each combo is scored per year (avg R per trade); the CV score is the
mean across CV years, like sklearn's mean_test_score. The last year is a holdout never used to
choose. Walk-forward re-selects the best combo using only past years and trades it the next year,
which estimates how well "optimise then trade" actually works out of sample.
"""

import itertools
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
import pandas as pd

from build_data import load
from smc.systems import SYSTEMS

YEARS = list(range(2020, 2027))
HOLDOUT = 2026
CV_YEARS = [y for y in YEARS if y != HOLDOUT]
MIN_TRADES_PER_YEAR = 15  # combos below this in any scored year are not eligible

_data = _module = None


def _init(name: str):
    global _data, _module
    _module = SYSTEMS[name]
    _data = {tf: load(tf) for tf in _module.TIMEFRAMES}


def evaluate(values: tuple) -> dict:
    p = replace(_module.Params(), **dict(zip(_module.OPT_GRID, values)))
    trades = _module.run(_data, p)
    row = asdict(p)
    years = np.array([t.entry_time.year for t in trades])
    r = np.array([t.r for t in trades])
    for y in YEARS:
        mask = years == y
        row[f"n_{y}"] = int(mask.sum())
        row[f"r_{y}"] = float(r[mask].sum())
    return row


def avg_r(df: pd.DataFrame, years) -> pd.DataFrame:
    """Per-year avg R per trade (NaN when no trades)."""
    return pd.DataFrame({y: df[f"r_{y}"] / df[f"n_{y}"].replace(0, np.nan) for y in years})


def cv_scores(df: pd.DataFrame, years) -> pd.DataFrame:
    a = avg_r(df, years)
    n = df[[f"n_{y}" for y in years]]
    return pd.DataFrame({
        "mean_score": a.mean(axis=1),
        "std_score": a.std(axis=1),
        "worst_year": a.min(axis=1),
        "positive_years": (a > 0).sum(axis=1),
        "trades": n.sum(axis=1),
        "eligible": (n >= MIN_TRADES_PER_YEAR).all(axis=1),
    })


RULES = {
    "mean": ("Highest mean score (GridSearchCV default)", lambda s: s.mean_score),
    "mean_minus_std": ("Mean minus std (prefer consistency)", lambda s: s.mean_score - s.std_score),
    "worst_year": ("Best worst year", lambda s: s.worst_year),
    "total_r": ("Highest total R", lambda s: s.mean_score * s.trades),
}


def walk_forward(df: pd.DataFrame, first_test: int = 2022, rule: str = "mean") -> pd.DataFrame:
    rows = []
    for y in [y for y in YEARS if y >= first_test]:
        train = [t for t in YEARS if t < y]
        s = cv_scores(df, train)
        s = s[s.eligible]
        best = RULES[rule][1](s).idxmax()
        n, r = df.at[best, f"n_{y}"], df.at[best, f"r_{y}"]
        all_avg = (df[f"r_{y}"] / df[f"n_{y}"].replace(0, np.nan))
        rows.append({
            "test_year": y, "train": f"{train[0]}-{train[-1]}", "picked": best,
            "train_score": s.at[best, "mean_score"], "test_trades": n, "test_avg_r": r / n if n else np.nan,
            "test_total_r": r, "all_combos_median_avg_r": all_avg.median(),
            "pick_percentile_in_test": (all_avg < (r / n if n else -np.inf)).mean(),
        })
    return pd.DataFrame(rows)


def results(name: str, df: pd.DataFrame, top: int = 25) -> dict:
    """Everything the dashboard's optimizer tab shows, as plain data."""
    keys = list(SYSTEMS[name].OPT_GRID)
    s = cv_scores(df, CV_YEARS)
    yearly = avg_r(df, YEARS).add_prefix("avg_")
    res = pd.concat([df[keys], s, yearly, df[[f"n_{y}" for y in YEARS]]], axis=1)
    ranked = res[res.eligible].sort_values("mean_score", ascending=False)
    hold = ranked[f"avg_{HOLDOUT}"]

    rules = []
    for key, (label, _) in RULES.items():
        wf = walk_forward(df, rule=key)
        n, r = wf.test_trades.sum(), wf.test_total_r.sum()
        rules.append({"rule": key, "label": label, "trades": int(n), "total_r": r, "avg_r": r / n if n else None,
                      "years": wf.drop(columns="picked").to_dict("records")})

    importance = {
        k: [{"value": v, "mean": g.mean(), "best": g.max(), "count": len(g)} for v, g in ranked.groupby(k).mean_score]
        for k in keys
    }
    best = ranked.iloc[0]
    n_cv = int(sum(best[f"n_{y}"] for y in CV_YEARS))
    pooled = sum(best[f"avg_{y}"] * best[f"n_{y}"] for y in CV_YEARS) / n_cv
    return {
        "keys": keys,
        "years": YEARS,
        "cv_years": CV_YEARS,
        "holdout": HOLDOUT,
        "min_trades_per_year": MIN_TRADES_PER_YEAR,
        "summary": {
            "combos": len(df),
            "eligible": len(ranked),
            "positive_mean": int((ranked.mean_score > 0).sum()),
            "positive_all_years": int((ranked.positive_years == len(CV_YEARS)).sum()),
            "median_score": ranked.mean_score.median(),
            "best_score": best.mean_score,
            "best_t_stat": pooled / (1.6 / np.sqrt(n_cv)),  # rough: per-trade R sd ~1.6
            "holdout_median": hold.median(),
            "holdout_positive_share": (hold > 0).mean(),
            "score_holdout_corr": ranked.mean_score.corr(hold),
        },
        "top": ranked.head(top).reset_index(names="combo").to_dict("records"),
        "walk_forward": rules,
        "importance": importance,
    }


def report(name: str, df: pd.DataFrame) -> None:
    module = SYSTEMS[name]
    keys = list(module.OPT_GRID)
    pd.set_option("display.width", 250)
    fmt = lambda x: f"{x:.3g}"  # noqa: E731

    s = cv_scores(df, CV_YEARS)
    res = pd.concat([df[keys], s], axis=1)
    res["holdout_n"] = df[f"n_{HOLDOUT}"]
    res["holdout_avg_r"] = df[f"r_{HOLDOUT}"] / df[f"n_{HOLDOUT}"].replace(0, np.nan)
    ranked = res[res.eligible].sort_values("mean_score", ascending=False)

    print(f"{len(df)} combos, {len(ranked)} eligible (>= {MIN_TRADES_PER_YEAR} trades in every CV year {CV_YEARS[0]}-{CV_YEARS[-1]})")
    print(f"Combos with mean CV score > 0: {(ranked.mean_score > 0).sum()}   positive in all {len(CV_YEARS)} CV years: "
          f"{(ranked.positive_years == len(CV_YEARS)).sum()}")
    print("\nTop 10 by mean CV score (avg R/trade averaged over years):")
    cols = keys + ["mean_score", "std_score", "worst_year", "positive_years", "trades", "holdout_n", "holdout_avg_r"]
    print(ranked[cols].head(10).to_string(index=False, float_format=fmt))

    best = ranked.index[0]
    print("\nBest combo, year by year (avg R/trade, trades):")
    for y in YEARS:
        n = df.at[best, f"n_{y}"]
        tag = "  <- holdout" if y == HOLDOUT else ""
        print(f"  {y}: {df.at[best, f'r_{y}'] / n if n else float('nan'):+.3f}  ({n}){tag}")

    print("\nHow much does each parameter matter? Mean CV score by value (eligible combos):")
    for k in keys:
        g = ranked.groupby(k).mean_score.agg(["mean", "max", "count"])
        print(f"  {k}: " + "   ".join(f"{v}: mean {r['mean']:+.3f} / best {r['max']:+.3f}" for v, r in g.iterrows()))

    wf = walk_forward(df)
    print("\nWalk-forward (pick best on past years only, trade it blind next year):")
    print(wf.drop(columns="picked").to_string(index=False, float_format=fmt))
    total_n, total_r = wf.test_trades.sum(), wf.test_total_r.sum()
    print(f"  Out-of-sample total: {total_n} trades, {total_r:+.1f}R, avg {total_r / total_n:+.3f}R/trade")
    print(f"  Picks per year: {[int(i) for i in wf.picked]}")

    out = Path("results") / f"{name}_cv_ranked.csv"
    ranked.to_csv(out)
    wf.to_csv(Path("results") / f"{name}_walkforward.csv", index=False)
    print(f"\nSaved {out} and results/{name}_walkforward.csv")


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "system3"
    path = Path("results") / f"{name}_cv.csv"
    if "--report" not in sys.argv:
        grid = SYSTEMS[name].OPT_GRID
        combos = list(itertools.product(*grid.values()))
        print(f"{name}: {len(combos)} combinations on {len(CV_YEARS)} CV years + {HOLDOUT} holdout...", flush=True)
        with ProcessPoolExecutor(initializer=_init, initargs=(name,)) as pool:
            rows = list(pool.map(evaluate, combos, chunksize=8))
        Path("results").mkdir(exist_ok=True)
        pd.DataFrame(rows).to_csv(path, index=False)
    report(name, pd.read_csv(path))
