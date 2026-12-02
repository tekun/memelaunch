# memelaunch: an open dataset of Solana memecoin graduations

**What happens to a Solana memecoin after it "graduates" from pump.fun?** This repository answers that with numbers. It holds an open, reproducible dataset of **5,417 token graduations** (Oct 16 – Nov 30, 2026; 93% from pump.fun), a short analysis, and a single-file offline dashboard.

- Dataset: `data/memelaunch_v1.parquet` and `data/memelaunch_v1.csv.gz`. Column meanings are in [`DATA_DICTIONARY.md`](DATA_DICTIONARY.md).
- Dashboard: `dashboard/index.html`. It is one self-contained file that works offline.
- Summary numbers: `analysis/summary.json`. Predictor table: `analysis/predictors.csv`.

## The problem

Every day, hundreds of tokens graduate from Solana launchpads into AMM pools, and retail traders buy them at that moment. Public discussion of how these launches turn out is mostly anecdote: screenshots of 100x winners and stories of rugs. As far as we know, there is no open, documented, per-token dataset of what happens after graduation that anyone can download, audit and build on. Wallets, launchpads, researchers and journalists all need one, and so do the people who buy.

## Key findings

![Share of tokens above entry, down 50%+ and down 90%+ by horizon](analysis/figures/horizon.svg)

1. **Most graduations lose most of their value within an hour.** Measured from the first observed price after graduation (n = 5,193):

   | horizon | median return | above entry | down >=50% | down >=90% |
   |---|---|---|---|---|
   | 5 min | -6% | 43.1% | 19.6% | 1.4% |
   | 15 min | -46% | 29.2% | 47.6% | 14.0% |
   | 1 hour | -81% | 16.2% | 70.3% | 33.7% |
   | 24 hours (random sample, n = 262) | -92% | 8.4% | 85.9% | 59.5% |

   With n = 262, the 24-hour shares carry a 95% margin of about ±4–6 percentage points.
2. **The upside is real but short-lived.**
   - 28.8% of tokens touch 2x at some point within the first hour.
   - The median first-hour peak comes **about 5 minutes** after graduation.
   - Only 7.7% are still at 2x or more at the 1-hour mark, and 3.4% at 24 hours.
3. **Hype at graduation predicts a worse first hour.**
   - The more unique traders in the first 5 minutes, the *lower* the survival rate. Survival means staying above -50% after 1 h.
   - By quintile of first-5-minute traders, survival falls from 47% to 33%, 26%, 22% and 20% (AUC 0.37).
   - The same holds for holder growth (AUC 0.41) and the early price jump (AUC 0.43).
4. **Slow, organic launches survive better.**
   - **Time from mint to graduation** is the strongest positive signal (AUC 0.63). Tokens that took more than about 50 minutes to graduate survive the first hour 48% of the time, against 22% for those that graduated within about 2 minutes.
   - Tokens that graduated less than 60 s after mint (14%, likely bundled or sniped) survive 23% of the time, against 31% for the rest.
   - A higher top-holder share (AUC 0.60) and a higher Jupiter organic score (AUC 0.57) also point to better survival.
5. **The signals are stable but weak.**
   - Every AUC is about the same in the first and second half of the period (see `analysis/predictors.csv`).
   - None exceeds 0.63, so no single field separates winners from losers.
   - The base rate dominates: **about 70% of graduations are down 50% or more within an hour.**
6. **Launchpad matters.** First-hour survival by launchpad:

   | launchpad | survived 1 h | n |
   |---|---|---|
   | raydium-launchlab | 53% | 180 |
   | stonkfun | 40% | 115 |
   | pump.fun | 28% | 4,834 |

![What predicts surviving the first hour](analysis/figures/pred.svg)

These are descriptive statistics, not trading advice. See the limitations below.

## Methodology

1. **Detection.**
   - A recorder polls Jupiter's public token lists every few seconds: top traded, top trending and top organic score over 5 minutes.
   - It logs every token whose `graduatedAt` is within the last few minutes.
   - At that moment it stores Jupiter's full token snapshot: liquidity, market cap, holders, organic score, audit fields and 5-minute stats.
   - Median detection lag is about 30 s after graduation.
2. **Price path.**
   - The recorder samples the Jupiter Price API about every 20 s for about 90 minutes after detection.
   - Prices are converted to SOL, so SOL's own moves do not distort returns.
   - Returns at 5 min, 15 min and 1 h are measured from the first sample.
3. **24-hour outcome.**
   - For a **random sample** of tokens (fixed seed), hourly OHLCV candles for the graduated pool come from the public GeckoTerminal API.
   - `ret_24h` compares the last close before graduation + 24 h with the USD price at detection.
4. **Predictors.**
   - Each feature observed at detection is scored by ROC AUC against "still above -50% after 1 hour".
   - Scores are also computed separately for the first and second half of the period to check stability.
   - AUC is rank-based and assumption-free. It is a screening tool, not a trading model.

## Honest limitations

- **Selection bias.** Tokens enter the dataset only if they appear in Jupiter's top-traded, trending or organic lists around graduation. This is not every graduation. It is skewed toward tokens with early activity, and quiet graduations are under-represented.
- **Recorder gaps.** A few days have partial or no coverage (Oct 24–25, Nov 17–20) because of downtime. Daily counts reflect the recorder, not the market.
- **Entry price.** Returns use the first observed price (about 30–90 s after graduation), not the graduation price. The first seconds of the move are missed.
- **24 h horizon is a sample.** API rate limits (about 5 requests per minute in practice) allowed only a random subset of **262 tokens** (`in_24h_sample = 1`). That is the first 262 of a planned 700. The backfill is resumable, so v1.1 can extend it. Hours without trades carry the previous close forward.
- **USD and SOL mix.** Returns at 1 h and shorter are SOL-denominated. The 24 h return is USD-denominated against the USD price at detection. SOL's 24 h move adds noise of a few percent, which is small next to memecoin moves.
- **"Rug" is not labelled directly.** Graduated pump.fun pools have burned LP, so classic liquidity pulls are rare. Most collapses are holders dumping. The dataset reports price and liquidity outcomes and does not claim intent.
- **Third-party scores.** `organic`, `top_holders`, `dev_*` and `createdAt` are as reported by Jupiter at detection, and their definitions may change.
- **Not advice.** Nothing here is a recommendation to buy or sell anything.

## Reproduce

Requires Python 3.11+ and `pip install -r requirements.txt`.

```bash
# 1. Extract features from a recorder database. Opened read-only, never modified.
python scripts/extract_base.py --source path/to/lulus.db          # -> data_raw/base.parquet
# 2. Backfill 24h hourly candles. Resumable and rate-limit friendly.
python scripts/backfill_ohlcv.py --sample 700                      # -> data_raw/ohlcv_cache.db
# 3. Build the public dataset.
python scripts/build_dataset.py                                    # -> data/memelaunch_v1.*
# 4. Analysis and dashboard.
python scripts/analyze.py                                          # -> analysis/, dashboard/index.html
```

The recorder that produced the raw database uses public Jupiter endpoints only. It needs no keys, holds no wallet and sends no transactions.

## Roadmap

- **Live feed.** Publish the dataset daily, and let the 24 h backfill cover every token instead of a sample.
- **On-chain risk attestations.** Write a compact per-launch risk summary to a Solana program, so wallets and launchpads can read it on-chain.
- **"Check before you buy".** Expose the same summary through Solana Actions/Blinks and a small public API.

## License

- Code: MIT (see [`LICENSE`](LICENSE)).
- Data and analysis: CC BY 4.0 (see [`data/LICENSE-DATA.md`](data/LICENSE-DATA.md)).
- Vendored Vega libraries: BSD-3-Clause (see [`vendor/NOTICE.md`](vendor/NOTICE.md)).
