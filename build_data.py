import io
import sys
import zipfile
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).parent / "data"
RAW_DIR = DATA_DIR / "raw"
SYMBOL = "xauusd"
TIMEFRAMES = {"m5": "5min", "m15": "15min", "h1": "1h"}


def read_histdata_zip(path: Path) -> pd.DataFrame:
    with zipfile.ZipFile(path) as zf:
        csv_name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        df = pd.read_csv(
            io.BytesIO(zf.read(csv_name)),
            sep=";",
            header=None,
            names=["time", "open", "high", "low", "close", "volume"],
        )
    # HistData timestamps are EST with no DST (fixed UTC-5)
    df["time"] = pd.to_datetime(df["time"], format="%Y%m%d %H%M%S") + pd.Timedelta(hours=5)
    return df.drop(columns="volume")


def resample(m1: pd.DataFrame, rule: str) -> pd.DataFrame:
    agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
    return m1.resample(rule, label="left", closed="left").agg(agg).dropna()


def build() -> None:
    zips = sorted(RAW_DIR.glob("*.zip"))
    if not zips:
        sys.exit(f"No zip files in {RAW_DIR}")

    m1 = pd.concat([read_histdata_zip(z) for z in zips])
    m1 = m1.drop_duplicates("time").set_index("time").sort_index()
    m1.index = m1.index.tz_localize("UTC")

    m1.to_parquet(DATA_DIR / f"{SYMBOL}_m1.parquet")
    print(f"m1: {len(m1):>9,} bars  {m1.index[0]} -> {m1.index[-1]}")
    for name, rule in TIMEFRAMES.items():
        bars = resample(m1, rule)
        bars.to_parquet(DATA_DIR / f"{SYMBOL}_{name}.parquet")
        print(f"{name}: {len(bars):>9,} bars")
    # CSV copies for the API: avoids shipping pyarrow to serverless
    resample(m1, "1h").to_csv(DATA_DIR / f"{SYMBOL}_h1.csv", float_format="%.3f")
    resample(m1, "5min").to_csv(DATA_DIR / f"{SYMBOL}_m5.csv.gz", float_format="%.3f")


def load(timeframe: str) -> pd.DataFrame:
    return pd.read_parquet(DATA_DIR / f"{SYMBOL}_{timeframe}.parquet")


if __name__ == "__main__":
    build()
