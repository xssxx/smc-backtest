import json
import sys
from collections import Counter
from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from smc.backtest import by_year, summarize, trades_frame  # noqa: E402
from smc.systems import SYSTEMS, params_from  # noqa: E402

DATA = {
    "h1": pd.read_csv(ROOT / "data" / "xauusd_h1.csv", index_col="time", parse_dates=["time"]),
    "m5": pd.read_csv(ROOT / "data" / "xauusd_m5.csv.gz", index_col="time", parse_dates=["time"]),
}
OHLC = {"open": "first", "high": "max", "low": "min", "close": "last"}
DATA["m15"] = DATA["m5"].resample("15min").agg(OHLC).dropna()
CANDLES = {**DATA, "h4": DATA["h1"].resample("4h").agg(OHLC).dropna()}  # h4 = overview chart only
MAX_CANDLES = 20000

app = FastAPI(title="SMC Backtest API")


def _records(df: pd.DataFrame) -> list[dict]:
    return json.loads(df.to_json(orient="records", date_format="iso"))


def _clean(d: dict) -> dict:
    return json.loads(pd.Series(d, dtype=object).to_json())


def _module(system: str):
    if system not in SYSTEMS:
        raise HTTPException(404, f"Unknown system {system}")
    return SYSTEMS[system]


@lru_cache(maxsize=64)
def _run_cached(system: str, p) -> dict:
    module = SYSTEMS[system]
    funnel = Counter()
    df = trades_frame(module.run(DATA, p, funnel))
    years = by_year(df).reset_index(names="year") if len(df) else pd.DataFrame()
    h1 = DATA["h1"].index
    return {
        "params": asdict(p),
        "summary": _clean(summarize(df)),
        "funnel": dict(sorted(funnel.items())),
        "by_year": _records(years),
        "trades": _records(df),
        "data_range": [h1[0].isoformat(), h1[-1].isoformat()],
    }


@app.get("/api/systems")
def systems() -> list[dict]:
    return [{"id": k, "name": m.NAME, "description": m.DESCRIPTION, "chart_tf": m.CHART_TF} for k, m in SYSTEMS.items()]


@app.get("/api/{system}/defaults")
def defaults(system: str) -> dict:
    m = _module(system)
    options = getattr(m, "OPTIONS", {"entry_mode": ["fvg", "close"]})
    return {"params": asdict(m.Params()), "help": m.HELP, "options": options}


@app.post("/api/{system}/run")
def run(system: str, values: dict) -> dict:
    m = _module(system)
    try:
        p = params_from(m, values)
    except (TypeError, ValueError) as e:
        raise HTTPException(422, str(e))
    ints = [v for v in asdict(p).values() if type(v) is int]
    options = getattr(m, "OPTIONS", {"entry_mode": ["fvg", "close"]})
    bad = [k for k, allowed in options.items() if hasattr(p, k) and getattr(p, k) not in allowed]
    if min(ints, default=1) < 1 or p.rr <= 0 or bad:
        raise HTTPException(422, f"pivots/windows must be >= 1, rr > 0; invalid choice for {bad}")
    return _run_cached(system, p)


@app.get("/api/{system}/sweep")
def sweep(system: str) -> list[dict]:
    _module(system)
    path = ROOT / "results" / f"{system}_sweep.csv"
    if not path.exists():
        raise HTTPException(404, f"Run `uv run python -m smc.sweep {system}` first")
    return _records(pd.read_csv(path))


def _plain(o):
    if isinstance(o, dict):
        return {str(k): _plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_plain(v) for v in o]
    if hasattr(o, "item"):  # numpy scalar
        o = o.item()
    if isinstance(o, float) and o != o:
        return None
    return o


@lru_cache(maxsize=8)
def _optimize_cached(system: str, mtime: float) -> dict:
    from smc.optimize import results

    return _plain(results(system, pd.read_csv(ROOT / "results" / f"{system}_cv.csv")))


@app.get("/api/{system}/optimize")
def optimize(system: str) -> dict:
    m = _module(system)
    path = ROOT / "results" / f"{system}_cv.csv"
    if not hasattr(m, "OPT_GRID") or not path.exists():
        raise HTTPException(404, f"No optimisation results yet. Add OPT_GRID to the system and run "
                                 f"`uv run python -m smc.optimize {system}`")
    return _optimize_cached(system, path.stat().st_mtime)


@app.get("/api/candles")
def candles(start: str, end: str, tf: str = "h1", limit: int = 6000) -> list[dict]:
    if tf not in CANDLES:
        raise HTTPException(422, f"tf must be one of {list(CANDLES)}")
    lo, hi = (pd.Timestamp(t) for t in (start, end))
    lo, hi = (t.tz_localize("UTC") if t.tz is None else t for t in (lo, hi))
    bars = CANDLES[tf].loc[lo:hi].iloc[-min(limit, MAX_CANDLES):]  # keep the bars nearest `end`
    bars = bars.assign(time=bars.index.as_unit("s").asi8)
    return _records(bars)
