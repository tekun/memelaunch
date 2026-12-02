"""Merge base features with the 24h OHLCV backfill and write the public dataset.

Inputs : data_raw/base.parquet, data_raw/ohlcv_cache.db
Outputs: data/memelaunch_v1.parquet, data/memelaunch_v1.csv.gz

Usage:
    python scripts/build_dataset.py
"""
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

H24 = 24 * 3600

# Columns dropped from the public release (internal bookkeeping of the recorder).
DROP = ["seen_ts", "px_ref_sol", "liq_ref", "tick_first_s", "tick_last_s", "created_ts"]


def h24_features(grad_ts, usd_ref, candles_json):
    """Return (ret_24h, max_ret_24h, last_trade_h, n_active_hours) from hourly candles.

    Candle format: [open_ts, open, high, low, close, volume_usd]. Hours without
    trades have no candle, so the last observed close is carried forward.
    """
    if not candles_json or not usd_ref:
        return (np.nan,) * 4
    c = [x for x in json.loads(candles_json) if x[0] < grad_ts + H24]
    if not c:
        return (np.nan,) * 4
    c.sort(key=lambda x: x[0])
    close_24h = c[-1][4]
    max_high = max(x[2] for x in c if x[0] >= grad_ts - 3600)
    last_trade_h = (c[-1][0] + 3600 - grad_ts) / 3600
    return close_24h / usd_ref - 1, max_high / usd_ref - 1, min(last_trade_h, 24.0), len(c)


def outcome(r):
    if pd.isna(r):
        return None
    if r <= -0.9:
        return "dead (<=-90%)"
    if r <= -0.5:
        return "heavy loss (-90..-50%)"
    if r < 0:
        return "loss (-50..0%)"
    if r < 1:
        return "gain (0..+100%)"
    return "2x+ (>=+100%)"


def main():
    root = Path(__file__).resolve().parent.parent
    df = pd.read_parquet(root / "data_raw/base.parquet")
    cache_path = root / "data_raw/ohlcv_cache.db"
    if cache_path.exists():
        cache = pd.read_sql("select mint, status, candles from ohlcv", sqlite3.connect(cache_path))
        df = df.merge(cache, on="mint", how="left")
    else:
        df["status"], df["candles"] = np.nan, None
    feats = [h24_features(g, u, c) if s == 200 else (np.nan,) * 4
             for g, u, c, s in zip(df.grad_ts, df.usd_price_at_seen, df.candles, df.status)]
    df[["ret_24h", "max_ret_24h", "last_trade_h", "active_hours_24h"]] = pd.DataFrame(feats, index=df.index)
    df["in_24h_sample"] = (df["status"] == 200).astype(int)
    df = df.drop(columns=["status", "candles"])

    df["grad_time_utc"] = pd.to_datetime(df["grad_ts"], unit="s", utc=True).dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    df["buy_sell_ratio5m"] = df["buy_vol5m"] / df["sell_vol5m"].replace(0, np.nan)
    df["organic_share5m"] = df["buy_organic_vol5m"] / df["buy_vol5m"].replace(0, np.nan)
    df["liq_change_1h"] = df["liq_1h"] / df["liq_ref"] - 1
    df["survived_1h"] = np.where(df["ret_1h"].isna(), np.nan, (df["ret_1h"] > -0.5).astype(float))
    df["survived_24h"] = np.where(df["ret_24h"].isna(), np.nan, (df["ret_24h"] > -0.5).astype(float))
    df["outcome_1h"] = df["ret_1h"].map(outcome)
    df["outcome_24h"] = df["ret_24h"].map(outcome)
    df = df.drop(columns=[c for c in DROP if c in df.columns])
    df = df.sort_values("grad_ts").reset_index(drop=True)

    out = root / "data"
    out.mkdir(exist_ok=True)
    df.to_parquet(out / "memelaunch_v1.parquet", index=False, engine="fastparquet", compression="zstd")
    df.to_csv(out / "memelaunch_v1.csv.gz", index=False, compression="gzip", float_format="%.6g")
    print(f"rows={len(df)} with_1h={df.ret_1h.notna().sum()} with_24h={df.ret_24h.notna().sum()}")
    print(df.dtypes.to_string())


if __name__ == "__main__":
    main()
