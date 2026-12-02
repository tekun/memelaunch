"""Backfill hourly OHLCV (USD) for the first ~26h after graduation of each token.

Source: GeckoTerminal public API (no key). Results are cached in
data_raw/ohlcv_cache.db so the script is resumable and polite (~27 req/min).

Usage:
    python scripts/backfill_ohlcv.py --base data_raw/base.parquet [--sample 2000]
"""
import argparse
import json
import sqlite3
import time
import urllib.error
import urllib.request

import pandas as pd

API = ("https://api.geckoterminal.com/api/v2/networks/solana/pools/{pool}/ohlcv/hour"
       "?aggregate=1&before_timestamp={before}&limit=30&currency=usd&token={token}")
HEADERS = {"Accept": "application/json", "User-Agent": "memelaunch-open-dataset/0.1"}


def fetch(url, tries=6):
    delay = 10
    for _ in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=30) as r:
                return 200, json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return 404, None
            if e.code == 429 or e.code >= 500:
                time.sleep(delay)
                delay = min(delay * 2, 120)
                continue
            return e.code, None
        except Exception:
            time.sleep(delay)
            delay = min(delay * 2, 120)
    return -1, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="data_raw/base.parquet")
    ap.add_argument("--sample", type=int, default=0, help="random subset size (0 = all)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--cache", default="data_raw/ohlcv_cache.db")
    ap.add_argument("--sleep", type=float, default=1.6)
    args = ap.parse_args()

    cache = sqlite3.connect(args.cache)
    cache.execute("create table if not exists ohlcv(mint text primary key, pool text, status int, "
                  "fetched_ts real, candles text)")
    done = {m for (m,) in cache.execute("select mint from ohlcv where status in (200, 404)")}
    base = pd.read_parquet(args.base, columns=["mint", "grad_ts", "pool"])
    if args.sample:
        base = base.sample(n=min(args.sample, len(base)), random_state=args.seed)
    rows = list(base.itertuples(index=False, name=None))
    todo = [r for r in rows if r[0] not in done]
    print(f"{len(rows)} tokens, {len(todo)} to fetch", flush=True)
    for i, (mint, grad_ts, pool) in enumerate(todo, 1):
        if not pool:
            cache.execute("insert or replace into ohlcv values(?,?,?,?,?)", (mint, None, 404, time.time(), None))
            cache.commit()
            continue
        url = API.format(pool=pool, before=int(grad_ts + 26 * 3600), token=mint)
        status, data = fetch(url)
        candles = None
        if status == 200:
            candles = json.dumps(((data or {}).get("data") or {}).get("attributes", {}).get("ohlcv_list", []))
        cache.execute("insert or replace into ohlcv values(?,?,?,?,?)", (mint, pool, status, time.time(), candles))
        cache.commit()
        if i % 100 == 0:
            print(f"{i}/{len(todo)} last status {status}", flush=True)
        time.sleep(args.sleep)
    print("done", flush=True)


if __name__ == "__main__":
    main()
