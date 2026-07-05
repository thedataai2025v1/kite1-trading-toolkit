# Kite1 — Build Progress Tracker

**Read this first when resuming after any interruption.**
Check the first step that is not ✅ DONE and continue from there.

Working directory : `c:\Lak-Learn\Lak_AI\Kite1\`
Python interpreter: `.venv\Scripts\python.exe`  (never use system `python`)
Run commands      : `run.bat --action <action>` or `.venv\Scripts\python.exe main.py --action <action>`

---

## Step 1 — Project Scaffold ✅ DONE

**What was built**
- `config/settings.py` — all configurable constants (supertrend params, EMA periods, intervals, paths)
- `utils/logger.py` — timestamped file + UTF-8 console logger; call `init_session_logger()` once at startup, then `get_logger(name)` everywhere
- `main.py` — argparse CLI entry point with `--action`, `--symbols`, `--days`
- `run.bat` / `generate_token.bat` — venv-aware launcher scripts
- `logs/` and `data/` directories

**Test command**
```bat
run.bat --action connect
```
Expected: session log file created in `logs/`, no errors.

---

## Step 2 — Kite Authentication ✅ DONE

**What was built**
- `core/kite_client.py`
  - `get_kite()` — reads `KITE_API_KEY` + `KITE_ACCESS_TOKEN` from `.env`, returns authenticated `KiteConnect`
  - `verify_connection(kite)` — calls `kite.profile()`, logs user name/ID/broker; raises `TokenException` with clear message if token expired

**Test command**
```bat
run.bat --action connect
```
Expected output:
```
INFO  kite1.kite_client  Connected  |  user: Lakshminarayana Udutha (TRA837)  |  broker: ZERODHA
```

**Token refresh** — access token expires at 6:30 AM IST each day.
Run `generate_token.bat` every morning to get a fresh token. It auto-updates `.env`.

---

## Step 3 — Portfolio (Holdings + Positions) ✅ DONE

**What was built**
- `core/portfolio.py`
  - `fetch_holdings(kite)` — returns list of holding dicts, logs aligned table with P&L ₹ and %
  - `fetch_positions(kite)` — returns `{day: [...], net: [...]}`, logs day + net position tables

**Test commands**
```bat
run.bat --action holdings
run.bat --action positions
run.bat --action portfolio
```
Expected: 46 holdings table + portfolio summary (₹9,32,508 invested, +6.08% P&L).

---

## Step 4 — Market Data (OHLCV) ✅ DONE

**What was built**
- `core/market_data.py`
  - `load_instruments(kite, exchange)` — downloads all NSE instruments from Kite, caches as `data/instruments_NSE_YYYY-MM-DD.csv` (auto-refreshes daily)
  - `resolve_tokens(instruments, symbols, exchange)` — maps symbol list → instrument token dict
  - `fetch_ohlcv(kite, token, symbol, interval, days)` — single-symbol fetch; tries Kite first, falls back to yfinance on "Insufficient permission"
  - `fetch_ohlcv_batch(kite, symbols, ...)` — batch fetch with `[N/Total]` progress logging + summary table

**Data source logic**
1. Kite `historical_data` API (primary) — requires "Historical data" permission in app at developers.kite.trade
2. yfinance fallback — automatic, no config, uses `SYMBOL.NS` Yahoo Finance ticker

**Test command**
```bat
run.bat --action market_data --symbols "RELIANCE,INFY,TCS,HDFCBANK" --days 30
```
Expected: 22 candles per symbol, summary table with OK status, last close prices.
If Kite permission missing: WARNING logged, yfinance used transparently.

**To enable Kite historical data** (faster, supports intraday):
developers.kite.trade → your app → Edit → tick "Historical data" → re-login to get fresh token.

---

## Step 5 — Technical Indicators ✅ DONE  (tested 2026-06-06)

**What was built**
- `core/indicators.py`
  - `compute_atr(df, period)` — Wilder's smoothed ATR (same as TradingView)
  - `compute_supertrend(df, period, multiplier)` — full Supertrend with upper/lower bands, direction (1=bullish, -1=bearish), cross flag (True when direction flips -1 → 1)
  - `compute_emas(df, periods)` — EMA for all periods using pandas `ewm(adjust=False)`; adds `above_ema_N` boolean columns
  - `compute_indicators(df, ...)` — master function: runs ATR → Supertrend → all EMAs on a raw OHLCV DataFrame

**Test command**
```bat
run.bat --action indicators --symbols "RELIANCE,INFY,TCS" --days 365
```
Expected: per-symbol table showing last close, supertrend value, direction, cross flag, EMA values and above/below status.

**Supertrend parameters**: `SUPERTREND_PERIOD=10`, `SUPERTREND_MULTIPLIER=1.0` (config/settings.py)
**EMA periods**: `[9, 21, 50, 200]` (config/settings.py)

---

## Step 6 — Screener ✅ DONE  (tested 2026-06-06)

**What was built**
- `screener/scanner.py`
  - `run_screener(kite, symbols, exchange, days, mode)` → list of hit dicts
  - Per-symbol log line: close, ST value, direction, cross, all EMA flags, HIT/miss
  - Final `SCREENER RESULTS` table with full detail for every hit
  - `mode` param: `"cross"` (direction just flipped -1→1) or `"above"` (currently bullish)
- `main.py` — `action_screener` + `--mode cross|above` CLI arg

**Test commands**
```bat
REM Cross mode (default) — strict: only stocks that just flipped bullish AND above all 4 EMAs
run.bat --action screener --symbols "RELIANCE,INFY,TCS,HDFCBANK,SBIN,ICICIBANK" --days 365

REM Above mode — broader: currently bullish AND above all 4 EMAs
run.bat --action screener --symbols "RELIANCE,INFY,TCS,HDFCBANK,SBIN,ICICIBANK" --days 365 --mode above

REM Scan all your holdings (no --symbols needed)
run.bat --action screener --days 365 --mode above
```

**Expected output** — per-symbol progress + final table:
```
[6/10]  SBIN  close=977.70  ST=960.37  dir=UP  cross=N  >EMA9=Y  >EMA21=Y  >EMA50=N  >EMA200=Y  →  miss
SCREENER RESULTS  |  scanned=10  |  hits=0  |  misses=10  |  failed=0  |  time=10.3s
```

**Notes**
- No hits on 2026-06-06 for large-cap stocks — all in bearish ST (typical in a down market)
- ICICIBANK had ST cross but was below EMA-50 and EMA-200 → correctly filtered out
- Needs 365 days of data to properly compute EMA-200

---

## Step 7 — Chartink Screener (14 conditions) ✅ DONE  (tested 2026-06-06)

**What was built**
- `screener/chartink_screener.py`
  - `run_chartink_screener(kite, symbols, exchange, interval, days)` → list of hit dicts
  - `_evaluate_conditions(df)` → evaluates all 14 conditions, returns `(passed, checks, values)`
  - Per-symbol log: compact `conds=[✓✗✓✓...]` pattern + HIT/miss label
  - Hits table: Symbol, Date, Close, %Chg, Volume, ST, EMA13/20/21/50/200, Body, UpperWick
  - Per-hit condition checklist with ✓/✗ and human-readable label
  - Rejection detail at DEBUG level (which specific conditions failed)

**All 14 conditions (from screener1.png)**
```
 1  ST(10,1) crossed above               st_cross == True
 2  Close > prev Close                    momentum check
 3  Close > prev Open                     gap / strength check
 4  Close > Open (bullish candle)         green candle today
 5  Close > EMA-13                        short-term trend
 6  Close > EMA-21                        short-term trend
 7  Close > EMA-50                        medium-term trend
 8  Close > 50  (price filter)            filters penny stocks
 9  Volume > 1000                         filters illiquid stocks
10  Close > EMA-200                       long-term trend
11  % Change <= 8%                        avoids circuit breakers / pumps
12  % Change >= 1%                        minimum momentum
13  (Close−Open) > (High−Close)           strong body, small upper wick
14  EMA-20 rising (prev < today)          EMA slope is upward
```

**Configurable thresholds** — `config/settings.py`:
- `CHARTINK_EMA_PERIODS = [13, 20, 21, 50, 200]`
- `CHARTINK_MIN_PRICE = 50.0`
- `CHARTINK_MIN_VOLUME = 1000`
- `CHARTINK_MIN_PCT_CHANGE = 1.0`
- `CHARTINK_MAX_PCT_CHANGE = 8.0`
- `CHARTINK_EMA_RISING_PERIOD = 20`

**Test command**
```bat
run.bat --action chartink --symbols "AJAXENGG,BLISSGVS,GREENPLY,VENUSREM,SENORES" --days 365
run.bat --action chartink --days 365
```

**Notes**
- GREENPLY and VENUSREM passed 13/14 conditions — only ST cross (condition 1) missed on 2026-06-06
- Condition 1 (ST cross) is the tightest — it requires the exact candle of the crossover
- Needs 365 days of history for EMA-200 to stabilise (200 trading days ≈ 280+ calendar days)
- The `conds=[✓✗✓✓...]` row format is: 14 chars, one per condition in order 1–14

---

## Step 8 — Volatility Expansion + RSI Range Screeners ✅ DONE  (tested 2026-06-06)

**Source**: ThinkScript / TOS Stock Hacker — two scripts shared by user.

**What was built**
- `screener/volatility_screener.py`
  - `compute_volatility_expansion(df)` — translates ThinkScript StdDev→SMA→ROC%→accel chain
  - `compute_rsi_wilder(df)` — Wilder's RSI (alpha=1/length, adjust=False, matches TOS)
  - `run_vol_expansion_screener()` — Screener A: rocPct > VOL_GREEN_PCT AND accelOK
  - `run_rsi_range_screener()` — Screener B: RSI_MIN ≤ rsi ≤ RSI_MAX
  - `run_vol_rsi_screener()` — Screener C: both A AND B simultaneously
- `config/settings.py` — 7 new configurable params (VOL_* and RSI_*)
- `main.py` — three new actions: `vol_expansion`, `rsi_range`, `vol_rsi`

**ThinkScript → Python translation**
| ThinkScript | Python equivalent |
|---|---|
| `StdDev(close, 14)` | `df["close"].rolling(14).std(ddof=0)` (population std dev) |
| `Average(sd, 3)` | `df["sd"].rolling(3).mean()` |
| `roc = sdS - sdS[1]` | `df["sdS"].diff(1)` |
| `rocPct = roc/sdS[1]*100` | `df["roc"] / df["sdS"].shift(1) * 100` |
| `Average(AbsValue(roc), 5)` | `df["roc"].abs().rolling(5).mean()` |
| `RSI(close, 14, WILDERS)` | `gain/loss.ewm(alpha=1/14, adjust=False).mean()` |

**Configurable thresholds** — `config/settings.py`:
- `VOL_PRICE_LENGTH = 14`, `VOL_SMOOTH_LEN = 3`, `VOL_ACCEL_LEN = 5`
- `VOL_GREEN_PCT = 3.0`, `VOL_ACCEL_MULT = 1.5`
- `RSI_LENGTH = 14`, `RSI_MIN = 50`, `RSI_MAX = 75`

**Test commands**
```bat
run.bat --action vol_expansion --symbols "GREENPLY,AJAXENGG,SBIN" --days 365
run.bat --action rsi_range     --symbols "GREENPLY,AJAXENGG,SBIN" --days 365
run.bat --action vol_rsi       --symbols "GREENPLY,AJAXENGG,SBIN" --days 365
run.bat --action rsi_range     --days 365
```

**Test results 2026-06-06**
- RSI range: 8/13 holdings in RSI [50,75] — INFY, SANDHAR, TATACOMM, GREENPLY, RATEGAIN, HIRECT, SENORES, AJAXENGG
- Vol expansion: 1/8 hit — GREENPLY (ROC%=+49.4%, accel=Y, RSI=72.2) — also a vol_rsi hit

---

## File Map (quick reference)

```
main.py                  CLI entry point — all actions registered here
config/settings.py       Supertrend/EMA params, exchange, intervals, log levels
utils/logger.py          init_session_logger() + get_logger(name)
core/kite_client.py      get_kite(), verify_connection()
core/portfolio.py        fetch_holdings(), fetch_positions()
core/market_data.py      load_instruments(), fetch_ohlcv_batch()
core/indicators.py       compute_indicators(), compute_supertrend(), compute_emas()
screener/scanner.py            run_screener()          Step 6
screener/chartink_screener.py  run_chartink_screener()      Step 7
screener/volatility_screener.py run_vol_expansion/rsi/vol_rsi Step 8
generate_token.py        interactive token refresh, auto-updates .env
run.bat                  venv-aware launcher: run.bat --action X
generate_token.bat       venv-aware token refresh launcher
data/                    instruments CSV cache (auto-created)
logs/                    one .log file per run (auto-created)
.env                     KITE_API_KEY, KITE_API_SECRET, KITE_ACCESS_TOKEN, GROQ_API_KEY
```

---

## Common Commands

```bat
REM Refresh token (every morning)
generate_token.bat

REM Verify connection
run.bat --action connect

REM Portfolio snapshot
run.bat --action portfolio

REM Fetch OHLCV for specific stocks
run.bat --action market_data --symbols "RELIANCE,INFY,TCS" --days 365

REM Compute indicators
run.bat --action indicators --symbols "RELIANCE,INFY,TCS" --days 365

REM Run ST+EMA screener (Step 6)
run.bat --action screener --symbols "RELIANCE,INFY,TCS" --days 365

REM Run Chartink 14-condition screener (Step 7)
run.bat --action chartink --symbols "RELIANCE,INFY,TCS" --days 365
run.bat --action chartink --days 365
```
