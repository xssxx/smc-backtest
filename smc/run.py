"""Run one system with default params: uv run python -m smc.run system2"""

import sys
from collections import Counter
from pathlib import Path

from build_data import load
from smc.backtest import report
from smc.systems import SYSTEMS

if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "system1"
    module = SYSTEMS[name]
    data = {tf: load(tf) for tf in module.TIMEFRAMES}
    funnel = Counter()
    trades = module.run(data, module.Params(), funnel)
    print(module.NAME)
    print("Funnel:", dict(sorted(funnel.items())), "\n")
    result = report(trades)
    Path("results").mkdir(exist_ok=True)
    result.to_csv(f"results/{name}_trades.csv", index=False)
    print(f"\nSaved {len(result)} trades to results/{name}_trades.csv")
