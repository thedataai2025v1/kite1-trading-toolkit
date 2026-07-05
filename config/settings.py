from pathlib import Path

# ── Paths ─────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).parent.parent
LOGS_DIR = BASE_DIR / "logs"

# ── Kite API ──────────────────────────────────────────────────────────────────
# All values are loaded from .env at runtime; these are just documented defaults.
KITE_LOGIN_URL_TEMPLATE = "https://kite.zerodha.com/connect/login?api_key={api_key}&v=3"

# ── Exchange ───────────────────────────────────────────────────────────────────
DEFAULT_EXCHANGE = "NSE"            # NSE | BSE
DEFAULT_SEGMENT  = "NSE"

# ── Historical data ────────────────────────────────────────────────────────────
# Interval for OHLCV candles fetched from Kite
CANDLE_INTERVAL   = "day"          # day | 60minute | 30minute | 15minute | 5minute | minute
# How many calendar days of history to fetch (EMA-200 needs ≥ 200 trading days ≈ 300 calendar)
HISTORY_DAYS      = 365

# ── Technical indicators ───────────────────────────────────────────────────────
# Supertrend parameters
SUPERTREND_PERIOD     = 10
SUPERTREND_MULTIPLIER = 1.0        # tight multiplier for more sensitive signals

# EMA periods to compute and filter on
EMA_PERIODS = [9, 21, 50, 200]

# Screener logic:
# "cross"  → stock price just crossed ABOVE supertrend (prev below, now above)
# "above"  → stock price is currently above supertrend (broader filter)
SUPERTREND_SIGNAL_MODE = "cross"   # cross | above

# ── Chartink screener filters ─────────────────────────────────────────────────
# All 14 conditions replicated from Chartink "Cash segment" screener.
# Change these values here without touching screener code.

CHARTINK_EMA_PERIODS       = [13, 20, 21, 50, 200]   # EMAs computed for this screener
CHARTINK_MIN_PRICE         = 50.0       # Close > this (filters penny stocks)
CHARTINK_MIN_VOLUME        = 1000       # Volume > this (filters illiquid stocks)
CHARTINK_MIN_PCT_CHANGE    = 1.0        # Daily % change >= this
CHARTINK_MAX_PCT_CHANGE    = 8.0        # Daily % change <= this (avoids circuit hits)
CHARTINK_EMA_RISING_PERIOD = 20         # Period for the "EMA is rising" check

# ── Volatility Expansion screener ─────────────────────────────────────────────
# Replicates ThinkScript volatility expansion scan.
# sd = StdDev(close, length); sdS = SMA(sd, smoothLen)
# roc = sdS - sdS[1];  rocPct = roc / sdS[1] * 100
# accelOK = roc > accelMult * Average(|roc|, accelLen)
# signal  = rocPct > greenPct AND accelOK

VOL_PRICE_LENGTH   = 14      # StdDev lookback period
VOL_SMOOTH_LEN     = 3       # SMA smoothing length for StdDev
VOL_ACCEL_LEN      = 5       # lookback for average absolute ROC
VOL_GREEN_PCT      = 3.0     # ROC% threshold to trigger (>= this = expanding)
VOL_ACCEL_MULT     = 1.5     # roc must exceed this multiple of avgAbsRoc

# ── RSI Range screener ─────────────────────────────────────────────────────────
# Wilder's RSI — signal when RSI is in [overSoldLevel, overBoughtLevel].
# Stocks in this range are strong but not yet overbought.

RSI_LENGTH          = 14     # Wilder's RSI period
RSI_MIN             = 50     # RSI >= this  (momentum threshold)
RSI_MAX             = 75     # RSI <= this  (not yet overbought)

# ── Logging ────────────────────────────────────────────────────────────────────
LOG_LEVEL_FILE    = "DEBUG"
LOG_LEVEL_CONSOLE = "INFO"
LOG_FORMAT        = "%(asctime)s  %(levelname)-8s  %(name)-20s  %(message)s"
LOG_DATE_FORMAT   = "%Y-%m-%d %H:%M:%S"
