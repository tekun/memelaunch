"""Extract a slim, analysis-ready snapshot from the LULUS recorder database.

The recorder DB is opened strictly read-only (sqlite `mode=ro`). Nothing is
written to it. Output: data_raw/base.parquet (one row per token) with
token-level features observed at detection time and post-graduation price /
liquidity features derived from ~20s price ticks (first ~90 minutes).

Usage:
    python scripts/extract_base.py --source <path/to/lulus.db>
"""
import argparse
import json
from datetime import datetime
from pathlib import Path
import sqlite3

import pandas as pd

HORIZONS = {"5m": 300, "15m": 900, "1h": 3600}


def iso_ts(s):
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def token_rows(con):
    cols = ("mint symbol name launchpad grad_ts seen_ts lag_s liq mcap holders organic top_holders "
            "dev_pct dev_migrations mint_off freeze_off buys5m sells5m vol5m traders5m chg5m raw").split()
    for row in con.execute(f"select {','.join(cols)} from token"):
        d = dict(zip(cols, row))
        raw = json.loads(d.pop("raw") or "{}") or {}
        s5 = raw.get("stats5m") or {}
        audit = raw.get("audit") or {}
        created = iso_ts(raw.get("createdAt"))
        tags = raw.get("tags") or []
        d.update(
            pool=raw.get("graduatedPool"),
            dev_wallet=raw.get("dev"),
            token_program="token-2022" if "token-2022" in tags else "spl-token",
            has_twitter=int(bool(raw.get("twitter"))),
            has_website=int(bool(raw.get("website"))),
            twitter_is_status_link=int("/status/" in (raw.get("twitter") or "")),
            organic_label=raw.get("organicScoreLabel"),
            usd_price_at_seen=raw.get("usdPrice"),
            fdv=raw.get("fdv"),
            created_ts=created,
            time_to_grad_s=(d["grad_ts"] - created) if created and d["grad_ts"] else None,
            dev_mints=audit.get("devMints"),
            buy_vol5m=s5.get("buyVolume"),
            sell_vol5m=s5.get("sellVolume"),
            buy_organic_vol5m=s5.get("buyOrganicVolume"),
            net_buyers5m=s5.get("numNetBuyers"),
            holder_change5m=s5.get("holderChange"),
        )
        yield d


def tick_features(con):
    """Stream ticks ordered by (mint, ts) via the existing index."""
    grad = dict(con.execute("select mint, grad_ts from token"))
    cur_mint, buf = None, []

    def flush(mint, ticks):
        g = grad.get(mint)
        if g is None or not ticks:
            return None
        ticks = [t for t in ticks if t[1] and t[1] > 0]
        if not ticks:
            return None
        ts0, px0, liq0 = ticks[0]
        out = {"mint": mint, "n_ticks": len(ticks), "tick_first_s": ts0 - g,
               "tick_last_s": ticks[-1][0] - g, "px_ref_sol": px0, "liq_ref": liq0}
        for name, h in HORIZONS.items():
            upto = [t for t in ticks if t[0] <= g + h]
            if upto and ticks[-1][0] >= g + h - 60:  # require coverage up to the horizon
                out[f"ret_{name}"] = upto[-1][1] / px0 - 1
                out[f"liq_{name}"] = upto[-1][2]
            else:
                out[f"ret_{name}"] = None
                out[f"liq_{name}"] = None
        w = [t for t in ticks if t[0] <= g + 3600]
        out["max_ret_1h"] = max(t[1] for t in w) / px0 - 1
        out["min_ret_1h"] = min(t[1] for t in w) / px0 - 1
        # time of peak within first hour (seconds after graduation)
        pk = max(w, key=lambda t: t[1])
        out["peak_s_1h"] = pk[0] - g
        return out

    for mint, ts, px, liq in con.execute("select mint, ts, px, liq from tick order by mint, ts"):
        if mint != cur_mint:
            if cur_mint is not None:
                r = flush(cur_mint, buf)
                if r:
                    yield r
            cur_mint, buf = mint, []
        buf.append((ts, px, liq))
    if cur_mint is not None:
        r = flush(cur_mint, buf)
        if r:
            yield r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True, help="path to lulus.db (opened read-only)")
    ap.add_argument("--out", default="data_raw/base.parquet")
    args = ap.parse_args()
    con = sqlite3.connect(f"file:{Path(args.source).as_posix()}?mode=ro", uri=True)
    tok = pd.DataFrame(token_rows(con))
    tf = pd.DataFrame(tick_features(con))
    df = tok.merge(tf, on="mint", how="left")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(args.out, index=False, engine="fastparquet", compression="zstd")
    print(f"wrote {args.out}: {len(df)} rows, {df['n_ticks'].notna().sum()} with ticks")


if __name__ == "__main__":
    main()
