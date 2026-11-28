# SMC Backtest

Backtests of the Smart Money Concepts strategies in `docs/` on XAUUSD.

## Data

Put HistData XAUUSD M1 zips (Generic ASCII) in `data/raw/`, then:

```
uv run python build_data.py
```

## Backtest from the terminal

```
uv run python -m smc.run system2     # report + funnel + results/system2_trades.csv
uv run python -m smc.sweep system2   # parameter sweep -> results/system2_sweep.csv
```

Cross-validated optimisation (years as folds, 2026 holdout, walk-forward check):

```
uv run python -m smc.optimize system3            # runs OPT_GRID, writes results/system3_cv*.csv
uv run python -m smc.optimize system3 --report   # re-analyse without re-running
```

Paired test of structural filters (session / trend / volatility) across 150 random base combos:

```
uv run python -m smc.filters system3
```

Systems live in `smc/system1.py`, `smc/system2.py` and `smc/system3.py`. Each one defines `Params`, `HELP`,
`GRID` (the sweep grid) and `run(data, params, funnel)`, and is registered in `smc/systems.py`.

## Dashboard

Two terminals:

```
uv run uvicorn api.index:app --port 8000
npm --prefix web install
npm --prefix web run dev
```

Open http://localhost:5173. Vite proxies `/api` to the FastAPI server.

## Deploying to Vercel

`vercel.json` builds `web/` as the static site and serves `api/index.py` as a Python function.
The function only needs `data/xauusd_h1.csv`, `data/xauusd_m5.csv.gz`, `results/*_sweep.csv` and `smc/`, and installs
`requirements.txt` (no pyarrow, to stay under the function size limit). Both CSVs must be committed.
