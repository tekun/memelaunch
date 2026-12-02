# Data dictionary: `memelaunch_v1`

One row per token, detected shortly after it **graduated** (left its launchpad bonding curve and migrated to an AMM pool).
Files: `data/memelaunch_v1.parquet` (zstd) and `data/memelaunch_v1.csv.gz` (same content).

Conventions:
- Times are Unix seconds (UTC) unless noted.
- Returns are fractions: `-0.5` means -50%, `1.0` means +100%.
- "Detection" is the moment the recorder first saw the token, a median of ~30 s after graduation.
- Empty or NaN means not observed. It never means zero.

## Identity

| column | type | description |
|---|---|---|
| `mint` | str | Token mint address (Solana). |
| `symbol`, `name` | str | Token metadata as reported by Jupiter. These are user-chosen and may contain any text. |
| `launchpad` | str | Launchpad of origin: `pump.fun`, `raydium-launchlab`, `stonkfun`, `bags.fun`, ... |
| `pool` | str | Address of the AMM pool the token graduated into. |
| `dev_wallet` | str | Creator wallet as reported by Jupiter. This is a public on-chain address. |
| `token_program` | str | `token-2022` or `spl-token`. |
| `grad_ts` | float | Graduation time (Jupiter `graduatedAt`). |
| `grad_time_utc` | str | `grad_ts` as ISO-8601 UTC. |
| `lag_s` | float | Seconds from graduation to detection. |
| `time_to_grad_s` | float | Seconds from token creation (Jupiter `createdAt`) to graduation. Very small values usually mean a bundled or sniped launch. |

## Snapshot at detection (ex-ante features)

| column | type | description |
|---|---|---|
| `liq` | float | Pool liquidity, USD. |
| `mcap`, `fdv` | float | Market cap and fully diluted value, USD. |
| `usd_price_at_seen` | float | Token price in USD at detection. This is the reference price for the 24h metrics. |
| `holders` | int | Holder count. |
| `organic`, `organic_label` | float, str | Jupiter organic score (0-100) and its label (`low`/`medium`/`high`). |
| `top_holders` | float | % of supply held by the largest holders (Jupiter audit `topHoldersPercentage`). |
| `dev_pct` | float | % of supply held by the dev wallet. Often missing. |
| `dev_migrations` | int | Number of earlier tokens by this dev that graduated. |
| `dev_mints` | int | Number of tokens minted by this dev. |
| `mint_off`, `freeze_off` | int | 1 if mint authority / freeze authority is disabled. |
| `has_twitter`, `has_website` | int | 1 if the metadata has an X/Twitter or website link. |
| `twitter_is_status_link` | int | 1 if the "twitter" link points to a single post rather than a profile. |
| `buys5m`, `sells5m` | int | Number of buys and sells in the first 5-minute stats window. |
| `vol5m`, `buy_vol5m`, `sell_vol5m` | float | Volume, USD, same window. |
| `buy_organic_vol5m` | float | Jupiter's "organic" share of buy volume, USD. |
| `traders5m`, `net_buyers5m` | int | Unique traders and net buyers, same window. |
| `holder_change5m`, `chg5m` | float | Holder growth % and price change %, same window. |
| `buy_sell_ratio5m` | float | `buy_vol5m / sell_vol5m`. |
| `organic_share5m` | float | `buy_organic_vol5m / buy_vol5m`. |

## Post-graduation path (outcomes)

Prices are sampled about every 20 s for about 90 minutes from the Jupiter Price API (USD price divided by the SOL price, so in SOL). The reference is the first sample.

| column | type | description |
|---|---|---|
| `n_ticks` | int | Number of price samples. |
| `ret_5m`, `ret_15m`, `ret_1h` | float | Return from reference to the last sample at or before graduation + 5 min / 15 min / 1 h. NaN if tracking did not reach the horizon. |
| `liq_5m`, `liq_15m`, `liq_1h` | float | Pool liquidity (USD) at the same points. |
| `liq_change_1h` | float | Liquidity change, reference to 1 h. |
| `max_ret_1h`, `min_ret_1h` | float | Best and worst return within the first hour. |
| `peak_s_1h` | float | Seconds after graduation at which the first-hour peak occurred. |
| `in_24h_sample` | int | 1 if the token was in the random sample backfilled with hourly candles. |
| `ret_24h` | float | Close of the last hourly candle before graduation + 24 h, divided by `usd_price_at_seen`, minus 1. Hours with no trades carry the previous close forward. Source: GeckoTerminal OHLCV. |
| `max_ret_24h` | float | Highest hourly high within 24 h, relative to the reference price. |
| `last_trade_h` | float | Hours after graduation of the last hour that had any trade (capped at 24). |
| `active_hours_24h` | int | Number of hours with at least one trade within 24 h. |
| `survived_1h`, `survived_24h` | float | 1 if the return at that horizon is above -50%, 0 otherwise, NaN if unknown. |
| `outcome_1h`, `outcome_24h` | str | Bucket: `dead (<=-90%)`, `heavy loss (-90..-50%)`, `loss (-50..0%)`, `gain (0..+100%)`, `2x+ (>=+100%)`. |
