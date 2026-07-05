# Kite1 — Zerodha KiteConnect Trading Toolkit

Industry-level, modularised Python project for connecting to Zerodha Kite,
fetching portfolio data, and scanning stocks using Supertrend + EMA indicators.

> See [PROGRESS.md](PROGRESS.md) for the full step-by-step build log and resume guide.
> See [KITE_API_SETUP.md](KITE_API_SETUP.md) for credential setup instructions.

---

## Project Structure

```
Kite1/
├── main.py                    # Entry point — run with --action <name>
├── generate_token.py          # Daily access-token refresh utility
├── run.bat                    # Activates venv and runs main.py (pass args through)
├── generate_token.bat         # Activates venv and runs generate_token.py
│
├── config/
│   └── settings.py            # All tunable parameters (indicators, exchange, logging)
│
├── core/
│   ├── kite_client.py         # KiteConnect auth + session               [Step 2 ✅]
│   ├── portfolio.py           # Holdings and positions                   [Step 3 ✅]
│   ├── market_data.py         # Historical OHLCV — Kite + yfinance       [Step 4 ✅]
│   └── indicators.py          # Supertrend(10,1) + EMA 9/21/50/200      [Step 5 ✅]
│
├── screener/
│   ├── scanner.py             # ST cross/above + all EMAs screener         [Step 6 ✅]
│   └── chartink_screener.py   # 14-condition Chartink Cash segment screener [Step 7 ✅]
│
├── utils/
│   └── logger.py              # Timestamped file + console logger (UTF-8)
│
├── data/                      # Auto-created — instruments CSV cached daily
│   └── instruments_NSE_YYYY-MM-DD.csv
│
├── logs/                      # Auto-created — one timestamped log per run
│   └── kite1_YYYY-MM-DD_HH-MM-SS.log
│
├── .env                       # Your credentials (never share/commit this)
├── .env.template              # Template — shows which keys are needed
├── KITE_API_SETUP.md          # Step-by-step guide to get API credentials
├── PROGRESS.md                # Build tracker — read this to resume after interruption
└── requirements.txt           # Python dependencies
```

---

## First-time Setup

```bat
REM 1. Create virtual environment
python -m venv .venv

REM 2. Install all dependencies
.venv\Scripts\pip install -r requirements.txt

REM 3. Create credentials file
copy .env.template .env
REM Open .env and fill in KITE_API_KEY, KITE_API_SECRET, KITE_ACCESS_TOKEN
```

See [KITE_API_SETUP.md](KITE_API_SETUP.md) for step-by-step instructions to get all keys.

---

## How to Run — Command Reference

### Using run.bat (simplest — handles venv automatically)

```bat
run.bat --action connect
run.bat --action holdings
run.bat --action positions
run.bat --action portfolio
run.bat --action market_data  --symbols "RELIANCE,INFY,TCS"  --days 365
run.bat --action indicators   --symbols "RELIANCE,INFY,TCS"  --days 365
run.bat --action screener     --symbols "RELIANCE,INFY,TCS"  --days 365 --mode cross
run.bat --action screener     --days 365 --mode above
run.bat --action chartink     --symbols "RELIANCE,INFY,TCS"  --days 365
run.bat --action chartink     --days 365
run.bat --action vol_expansion --symbols "GREENPLY,SBIN,TATACOMM" --days 365
run.bat --action rsi_range     --symbols "GREENPLY,SBIN,TATACOMM" --days 365
run.bat --action vol_rsi       --days 365
```

---

### Using Command Prompt (cmd.exe) with .venv

Open `cmd.exe`, navigate to the project folder, then:

```cmd
cd C:\Lak-Learn\Lak_AI\Kite1

REM Activate virtual environment
.venv\Scripts\activate.bat

REM Now 'python' points to the venv python
python main.py --action connect
python main.py --action holdings
python main.py --action screener --symbols "RELIANCE,INFY,SBIN" --days 365 --mode above

REM Deactivate when done
deactivate
```

Or without activating (use full path to venv python):

```cmd
cd C:\Lak-Learn\Lak_AI\Kite1
.venv\Scripts\python.exe main.py --action connect
.venv\Scripts\python.exe main.py --action screener --symbols "RELIANCE,INFY" --days 365
```

---

### Using PowerShell with .venv

```powershell
cd C:\Lak-Learn\Lak_AI\Kite1

# Activate virtual environment
.\.venv\Scripts\Activate.ps1

# Now 'python' points to the venv python
python main.py --action connect
python main.py --action holdings
python main.py --action screener --symbols "RELIANCE,INFY,SBIN" --days 365 --mode above

# Deactivate when done
deactivate
```

Or without activating (use full path):

```powershell
cd C:\Lak-Learn\Lak_AI\Kite1
.\.venv\Scripts\python.exe main.py --action connect
.\.venv\Scripts\python.exe main.py --action screener --symbols "RELIANCE,INFY" --days 365
```

> **PowerShell execution policy note:** If you get a script execution error on `Activate.ps1`, run once:
> ```powershell
> Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
> ```

---

### Token Refresh (every morning before trading hours)

```cmd
REM Command Prompt
generate_token.bat
REM or
.venv\Scripts\python.exe generate_token.py
```

```powershell
# PowerShell
.\generate_token.bat
# or
.\.venv\Scripts\python.exe generate_token.py
```

---

## Available Actions

| Action | Description |
|---|---|
| `connect` | Verify Kite login + show user name, ID, broker |
| `holdings` | Portfolio stocks with Qty, Avg Price, LTP, P&L ₹ and % |
| `positions` | Open intraday (day) + carry-forward (net) positions |
| `portfolio` | Holdings + positions in one shot |
| `market_data` | Fetch and display OHLCV candles per symbol |
| `indicators` | Fetch OHLCV + compute Supertrend and EMA values, show last 3 candles |
| `screener` | ST cross/above + above all EMAs scan |
| `chartink` | 14-condition Chartink Cash segment screener |
| `vol_expansion` | Volatility expanding — StdDev ROC% > threshold + acceleration |
| `rsi_range` | Wilder RSI in [RSI_MIN, RSI_MAX] — momentum without overbought |
| `vol_rsi` | Both volatility expansion AND RSI range simultaneously |

## CLI Options

| Flag | Short | Used by | Description |
|---|---|---|---|
| `--action` | `-a` | all | Action to run (required) |
| `--symbols` | `-s` | market_data, indicators, screener, chartink | Comma-separated NSE symbols. Omit to use all holdings. |
| `--days` | `-d` | market_data, indicators, screener, chartink | Days of history. Default: `HISTORY_DAYS` in settings.py |
| `--mode` | `-m` | screener | `cross` = just flipped bullish. `above` = currently bullish. Default: `SUPERTREND_SIGNAL_MODE` in settings.py |

---

## Chartink Screener — 14 Conditions (Cash Segment)

Replicates the Chartink screener from `sample_screenshots/screener1.png`. All conditions are evaluated on the **last completed daily candle**.

| # | Condition | What it checks |
|---|---|---|
| 1 | ST(10,1) crossed above | Direction flipped bearish → bullish today |
| 2 | Close > prev Close | Price higher than yesterday |
| 3 | Close > prev Open | Price closed above yesterday's open |
| 4 | Close > Open | Bullish (green) candle today |
| 5 | Close > EMA-13 | Above short-term EMA |
| 6 | Close > EMA-21 | Above short-term EMA |
| 7 | Close > EMA-50 | Above medium-term EMA |
| 8 | Close > 50 | Minimum price filter (configurable) |
| 9 | Volume > 1000 | Minimum liquidity filter (configurable) |
| 10 | Close > EMA-200 | Above long-term EMA |
| 11 | % Change ≤ 8% | Not a pump / circuit hit (configurable) |
| 12 | % Change ≥ 1% | Minimum daily momentum (configurable) |
| 13 | (Close−Open) > (High−Close) | Candle body > upper wick (strong bull candle) |
| 14 | EMA-20 rising | Yesterday's EMA-20 < today's EMA-20 |

**Configurable thresholds** in `config/settings.py`:

```python
CHARTINK_EMA_PERIODS       = [13, 20, 21, 50, 200]
CHARTINK_MIN_PRICE         = 50.0
CHARTINK_MIN_VOLUME        = 1000
CHARTINK_MIN_PCT_CHANGE    = 1.0
CHARTINK_MAX_PCT_CHANGE    = 8.0
CHARTINK_EMA_RISING_PERIOD = 20
```

**Run commands:**

```bat
REM Scan specific symbols
run.bat --action chartink --symbols "AJAXENGG,BLISSGVS,GREENPLY,SENORES" --days 365

REM Scan all your holdings (no --symbols needed)
run.bat --action chartink --days 365
```

**Per-symbol log format:**

```
[4/17]  GREENPLY  close=291.79  pct=+5.91%  vol=1161053  conds=[✗✓✓✓✓✓✓✓✓✓✓✓✓✓]  →  miss
```

Each `✓/✗` maps to conditions 1–14 in order. In this example only condition 1 (ST cross) failed.

**Hits table** (printed when any stock passes all 14):

```
*** CHARTINK SCREENER HITS — 1 stock(s) ***
Symbol   Date        Close   % Chg   Volume   ST      EMA13  EMA20  EMA21  EMA50  EMA200
AJAXENGG 2026-06-05  601.75  +2.30%  89,450   590.12  565.4  572.1  575.3  548.2  498.5
```

---

## Screener Logic

Two modes, controlled by `--mode` flag or `SUPERTREND_SIGNAL_MODE` in `config/settings.py`:

| Mode | Condition | Use case |
|---|---|---|
| `cross` | ST just flipped -1 → 1 **AND** close > EMA-9, 21, 50, 200 | Strict — catches the exact entry candle |
| `above` | ST currently bullish **AND** close > EMA-9, 21, 50, 200 | Broader — catches stocks already in uptrend |

Per-symbol log line (one per stock scanned):
```
[6/10]  SBIN  close=977.70  ST=960.37  dir=UP  cross=N  >EMA9=Y  >EMA21=Y  >EMA50=N  >EMA200=Y  →  miss
```

Final hits table (only stocks that passed all filters):
```
*** SCREENER HITS — 2 stock(s) matched (mode=CROSS) ***
Symbol    Date        Close    Supertrend  Dir  Cross  EMA-9   EMA-21  EMA-50  EMA-200  >EMA9  >EMA21  >EMA50  >EMA200
AJAXENGG  2026-06-05  601.75   598.20      UP   YES    589.10  572.30  560.10  498.50   Y      Y       Y       Y
```

---

## Configuration

All parameters in [config/settings.py](config/settings.py):

| Parameter | Default | Description |
|---|---|---|
| `SUPERTREND_PERIOD` | `10` | ATR period for Supertrend |
| `SUPERTREND_MULTIPLIER` | `1.0` | Band multiplier (tight = more signals) |
| `SUPERTREND_SIGNAL_MODE` | `cross` | Default screener mode |
| `EMA_PERIODS` | `[9, 21, 50, 200]` | EMA lengths |
| `CANDLE_INTERVAL` | `day` | OHLCV candle size (`day`, `60minute`, etc.) |
| `HISTORY_DAYS` | `365` | Calendar days of history to fetch |
| `DEFAULT_EXCHANGE` | `NSE` | Exchange (`NSE` or `BSE`) |

---

## Credentials (.env)

```env
KITE_API_KEY=your_api_key_here
KITE_API_SECRET=your_api_secret_here
KITE_ACCESS_TOKEN=your_access_token_here
GROQ_API_KEY=your_groq_key_here
```

| Key | Expires | Where to get |
|---|---|---|
| `KITE_API_KEY` | Never | [developers.kite.trade](https://developers.kite.trade) → Create app |
| `KITE_API_SECRET` | Never | Same page → Show secret |
| `KITE_ACCESS_TOKEN` | 6:30 AM IST next day | Run `generate_token.bat` each morning |
| `GROQ_API_KEY` | Never | [console.groq.com](https://console.groq.com) |

---

## Build Progress

| Step | Module | Description | Status |
|---|---|---|---|
| 1 | `config/`, `utils/logger.py` | Project scaffold + timestamped logger | ✅ Done |
| 2 | `core/kite_client.py` | KiteConnect auth + connection verify | ✅ Done |
| 3 | `core/portfolio.py` | Holdings (46 stocks) + open positions | ✅ Done |
| 4 | `core/market_data.py` | OHLCV candles — Kite API + yfinance fallback | ✅ Done |
| 5 | `core/indicators.py` | Supertrend(10,1) + EMA 9/21/50/200 (pure pandas) | ✅ Done |
| 6 | `screener/scanner.py` | Screener — cross/above mode, full results table | ✅ Done |
| 7 | `screener/chartink_screener.py` | 14-condition Chartink Cash segment screener | ✅ Done |
| 8 | `screener/volatility_screener.py` | Volatility Expansion + RSI Range screeners (ThinkScript port) | ✅ Done |

---

## Volatility Expansion Screener

Translated from the ThinkScript / TOS Stock Hacker volatility expansion study.

**Signal:** The stock's price standard deviation is expanding — *and* that expansion is accelerating beyond its recent pace.

| ThinkScript | Python equivalent |
|---|---|
| `StdDev(close, 14)` | `df["close"].rolling(14).std(ddof=0)` — population std (matches TOS) |
| `Average(sd, 3)` | `df["sd"].rolling(3).mean()` |
| `roc = sdS - sdS[1]` | `df["sdS"].diff(1)` |
| `rocPct = roc/sdS[1]*100` | `df["roc"] / df["sdS"].shift(1) * 100` |
| `Average(AbsValue(roc), 5)` | `df["roc"].abs().rolling(5).mean()` |
| `accelOK = roc > 1.5 * avgAbsRoc` | `df["roc"] > (accel_mult * df["avg_abs_roc"])` |

**Configurable thresholds** in `config/settings.py`:

```python
VOL_PRICE_LENGTH = 14      # StdDev lookback
VOL_SMOOTH_LEN   = 3       # SMA smoothing length
VOL_ACCEL_LEN    = 5       # Lookback for average absolute ROC
VOL_GREEN_PCT    = 3.0     # ROC% must exceed this (expansion threshold)
VOL_ACCEL_MULT   = 1.5     # ROC must exceed this multiple of avg ROC (acceleration)
```

**Run commands:**

```bat
run.bat --action vol_expansion --symbols "GREENPLY,SBIN,TATACOMM" --days 365
run.bat --action vol_expansion --days 365
```

---

## RSI Range Screener

Wilder's RSI port from ThinkScript `RSI(close, 14, WILDERS)`.

**Signal:** RSI in [50, 75] — stock has momentum (above neutral) but is not yet overbought.

```python
RSI_LENGTH = 14    # Wilder's RSI period
RSI_MIN    = 50    # RSI must be >= this
RSI_MAX    = 75    # RSI must be <= this
```

**Run commands:**

```bat
run.bat --action rsi_range    --symbols "GREENPLY,INFY,SBIN" --days 365
run.bat --action rsi_range    --days 365
```

---

## Combined Vol + RSI Screener

Requires **both** volatility expansion AND RSI range to pass simultaneously. Best for stocks with confirmed momentum that are just starting a volatility burst.

```bat
run.bat --action vol_rsi --days 365
```

**Per-symbol log format (all three screeners):**

```
[1/13]  INFY        close=1197.50  rsi= 50.7  roc%=  -9.73  accel=N  vol=✗  rsi_range=✓  →  HIT
[2/13]  GREENPLY    close= 291.79  rsi= 72.2  roc%=+49.38  accel=Y  vol=✓  rsi_range=✓  →  HIT
```

---

## Data Sources

| Source | When used | How to enable |
|---|---|---|
| **Kite historical API** | Primary | Enable "Historical data" in app at [developers.kite.trade](https://developers.kite.trade) → App → Edit |
| **yfinance (Yahoo Finance)** | Auto fallback if Kite returns permission error | No setup needed — works out of the box |

**Instrument cache:** `data/instruments_NSE_YYYY-MM-DD.csv` — 9,833 NSE instruments, downloaded once per day.

---

## Logging

Every run creates a timestamped log file in `logs/`:

```
logs/kite1_2026-06-06_21-42-17.log
```

Log format:
```
2026-06-06 21:42:28  INFO      kite1.screener        [3/10]  INFY  close=1197.50  ST=1241.23  dir=DN  →  miss
2026-06-06 21:42:29  INFO      kite1.screener        SCREENER RESULTS  |  scanned=10  |  hits=0  |  time=10.3s
```

| Level | Where | What is included |
|---|---|---|
| DEBUG | File only | Token IDs, raw API responses, data source used |
| INFO | File + console | Tables, per-symbol progress, summaries, session start/end |
| WARNING | File + console | Kite permission fallback, missing symbols, low candle count |
| ERROR | File + console | API failures, missing credentials |

---

## Troubleshooting

| Error | Cause | Fix |
|---|---|---|
| `ModuleNotFoundError: No module named 'dotenv'` | Running system Python | Use `run.bat` or `.venv\Scripts\python.exe main.py` |
| `TokenException: Incorrect api_key or access_token` | Access token expired | Run `generate_token.bat` |
| `EnvironmentError: KITE_API_KEY is not set` | Missing `.env` entry | Check `.env` has all 4 keys |
| `Insufficient permission` on historical data | Kite app missing permission | yfinance fallback activates automatically; or enable in app at developers.kite.trade |
| `Set-ExecutionPolicy` error (PowerShell) | PS script execution disabled | Run: `Set-ExecutionPolicy RemoteSigned -Scope CurrentUser` |
| Screener returns 0 hits | Market is bearish / EMA-200 is above price | Normal in down market; try `--mode above` or scan with your holdings |
| yfinance returns empty | Symbol not on NSE or market closed | Verify symbol exists; yfinance uses `.NS` suffix internally |

---

## Dependencies

| Package | Version | Purpose |
|---|---|---|
| `kiteconnect` | 5.0.1 | Official Zerodha KiteConnect SDK |
| `pandas` | 2.2.2 | OHLCV DataFrames, instrument cache |
| `numpy` | 1.26.4 | ATR and Supertrend calculation |
| `yfinance` | 0.2.54 | Free fallback OHLCV data source |
| `python-dotenv` | 1.0.1 | Load credentials from `.env` |
| `requests` | 2.32.3 | HTTP calls |
| `pandas-ta` | 0.3.14b | Reserved for future indicators |
