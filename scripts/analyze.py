"""Compute summary statistics and render the single-file offline dashboard.

Inputs : data/memelaunch_v1.parquet, vendor/*.min.js (Vega, Vega-Lite, Vega-Embed)
Outputs: dashboard/index.html, analysis/summary.json

Usage:
    python scripts/analyze.py
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent

# Features observable at (or within seconds of) graduation detection, i.e. ex-ante.
FEATURES = {
    "organic": "Jupiter organic score (0-100)",
    "holders": "Holder count",
    "top_holders": "Top holders share (%)",
    "dev_migrations": "Dev wallet: prior graduations",
    "dev_mints": "Dev wallet: tokens minted",
    "time_to_grad_s": "Seconds from mint to graduation",
    "mcap": "Market cap at detection (USD)",
    "liq": "Liquidity at detection (USD)",
    "traders5m": "Unique traders, first 5 min",
    "buy_sell_ratio5m": "Buy/sell volume ratio, 5 min",
    "organic_share5m": "Organic share of buy volume, 5 min",
    "chg5m": "Price change in first 5 min (%)",
    "holder_change5m": "Holder growth, 5 min (%)",
    "has_website": "Has website (0/1)",
    "lag_s": "Detection lag (s)",
}


def auc(score, label):
    """Rank-based ROC AUC (Mann-Whitney). 0.5 = no signal."""
    m = ~(np.isnan(score) | np.isnan(label))
    s, y = score[m], label[m]
    pos, neg = (y == 1).sum(), (y == 0).sum()
    if pos == 0 or neg == 0:
        return np.nan, int(m.sum())
    ranks = pd.Series(s).rank().to_numpy()
    return (ranks[y == 1].sum() - pos * (pos + 1) / 2) / (pos * neg), int(m.sum())


def quintile_rates(df, feat, label):
    d = df[[feat, label]].dropna()
    if d[feat].nunique() < 5:
        g = d.groupby(feat)[label]
        return [{"bin": str(k), "rate": float(v.mean()), "n": int(v.size)} for k, v in g]
    d = d.assign(q=pd.qcut(d[feat].rank(method="first"), 5, labels=[f"Q{i}" for i in range(1, 6)]))
    out = []
    for q, v in d.groupby("q", observed=True):
        out.append({"bin": f"{q} ({v[feat].min():.3g}-{v[feat].max():.3g})", "rate": float(v[label].mean()),
                    "n": int(len(v))})
    return out


def main():
    df = pd.read_parquet(ROOT / "data/memelaunch_v1.parquet")
    df["day"] = pd.to_datetime(df["grad_ts"], unit="s", utc=True).dt.strftime("%Y-%m-%d")
    s24 = df[df.ret_24h.notna()]
    s1 = df[df.ret_1h.notna()]

    def pct(x):
        return round(100 * float(x), 1)

    summary = {
        "n_tokens": int(len(df)),
        "n_pumpfun": int((df.launchpad == "pump.fun").sum()),
        "first_utc": df.grad_time_utc.min(),
        "last_utc": df.grad_time_utc.max(),
        "n_with_1h": int(len(s1)),
        "n_with_24h": int(len(s24)),
        "median_ret": {h: round(float(df[f"ret_{h}"].median()), 4) for h in ["5m", "15m", "1h", "24h"]},
        "share_above_entry": {h: pct((df[f"ret_{h}"].dropna() > 0).mean()) for h in ["5m", "15m", "1h", "24h"]},
        "share_loss_50": {h: pct((df[f"ret_{h}"].dropna() <= -0.5).mean()) for h in ["5m", "15m", "1h", "24h"]},
        "share_dead_90": {h: pct((df[f"ret_{h}"].dropna() <= -0.9).mean()) for h in ["5m", "15m", "1h", "24h"]},
        "share_2x": {h: pct((df[f"ret_{h}"].dropna() >= 1).mean()) for h in ["5m", "15m", "1h", "24h"]},
        "share_peak_2x_1h": pct((s1.max_ret_1h >= 1).mean()),
        "median_peak_s_1h": float(s1.peak_s_1h.median()),
        "share_no_trades_last_12h": pct((s24.last_trade_h < 12).mean()) if len(s24) else None,
        "share_liq_drop_80_1h": pct((s1.liq_change_1h <= -0.8).mean()),
        "outcome_1h": s1.outcome_1h.value_counts().to_dict(),
        "outcome_24h": s24.outcome_24h.value_counts().to_dict(),
    }

    # Predictors: AUC for survival (not losing >50%) at 1h (full) and 24h (sample),
    # plus stability across the two halves of the period.
    mid = df.grad_ts.median()
    rows = []
    for f, label in FEATURES.items():
        a1, n1 = auc(df[f].to_numpy(float), df.survived_1h.to_numpy(float))
        a24, n24 = auc(df[f].to_numpy(float), df.survived_24h.to_numpy(float))
        e = df[df.grad_ts < mid]
        late = df[df.grad_ts >= mid]
        ae, _ = auc(e[f].to_numpy(float), e.survived_1h.to_numpy(float))
        al, _ = auc(late[f].to_numpy(float), late.survived_1h.to_numpy(float))
        rows.append({"feature": f, "label": label, "auc_1h": a1, "n_1h": n1, "auc_24h": a24, "n_24h": n24,
                     "auc_1h_first_half": ae, "auc_1h_second_half": al})
    pred = pd.DataFrame(rows)
    pred["strength_1h"] = (pred.auc_1h - 0.5).abs()
    pred = pred.sort_values("strength_1h", ascending=False)
    summary["predictors"] = json.loads(pred.round(3).to_json(orient="records"))
    top = pred.feature.head(4).tolist()
    summary["quintiles_1h"] = {f: quintile_rates(df, f, "survived_1h") for f in top}

    # Chart data -------------------------------------------------------------
    horizon_rows = []
    for h, lab in [("5m", "5 min"), ("15m", "15 min"), ("1h", "1 hour"), ("24h", "24 hours")]:
        r = df[f"ret_{h}"].dropna()
        for k, name in [("above entry", r > 0), ("lost >=50%", r <= -0.5), ("lost >=90%", r <= -0.9)]:
            horizon_rows.append({"horizon": lab, "order": ["5m", "15m", "1h", "24h"].index(h), "metric": k,
                                 "share": float(name.mean()), "n": int(len(r))})
    daily = df.groupby("day").agg(n=("mint", "size"), surv=("survived_1h", "mean")).reset_index()
    hist = np.clip(s1.ret_1h * 100, -100, 300)
    bins = np.arange(-100, 310, 10)
    counts, edges = np.histogram(hist, bins=bins)
    hist_rows = [{"from": float(a), "to": float(b), "count": int(c)} for a, b, c in zip(edges[:-1], edges[1:], counts)]
    quint_rows = [dict(r, feature=FEATURES[f]) for f, lst in summary["quintiles_1h"].items() for r in lst]
    pred_rows = [{"label": r["label"], "auc": r["auc_1h"], "n": r["n_1h"], "auc24": r["auc_24h"],
                  "first": r["auc_1h_first_half"], "second": r["auc_1h_second_half"]} for r in rows]

    (ROOT / "analysis").mkdir(exist_ok=True)
    (ROOT / "analysis/summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8", newline="\n")
    pred.round(3).to_csv(ROOT / "analysis/predictors.csv", index=False)

    data = {"horizon": horizon_rows, "daily": json.loads(daily.to_json(orient="records")), "hist": hist_rows,
            "quint": quint_rows, "pred": json.loads(pd.DataFrame(pred_rows).round(3).to_json(orient="records")),
            "summary": summary}
    vendor = "\n".join((ROOT / "vendor" / f).read_text(encoding="utf-8")
                       for f in ["vega.min.js", "vega-lite.min.js", "vega-embed.min.js"])
    tpl = (ROOT / "scripts/dashboard_template.html").read_text(encoding="utf-8")
    html = tpl.replace("/*__VENDOR__*/", vendor).replace("__DATA__", json.dumps(data, default=str))
    (ROOT / "dashboard").mkdir(exist_ok=True)
    (ROOT / "dashboard/index.html").write_text(html, encoding="utf-8", newline="\n")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("predictors", "quintiles_1h")}, indent=1,
                     default=str))
    print(pred[["feature", "auc_1h", "n_1h", "auc_24h", "n_24h", "auc_1h_first_half", "auc_1h_second_half"]]
          .round(3).to_string(index=False))


if __name__ == "__main__":
    main()
