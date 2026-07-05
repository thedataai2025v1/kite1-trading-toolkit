"""
screener/volatility_screener.py

Two screeners translated from ThinkScript (TOS / Stock Hacker format):

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SCREENER A — Volatility Expansion
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
ThinkScript original:
    sd     = StdDev(close, 14)
    sdS    = Average(sd, 3)           # smoothed StdDev
    roc    = sdS - sdS[1]             # day-over-day change in smoothed StdDev
    rocPct = roc / sdS[1] * 100       # % change
    avgAbsRoc = Average(AbsValue(roc), 5)
    accelOK   = roc > (1.5 * avgAbsRoc)
    scan = rocPct > 3.0 AND accelOK

Signal: volatility is EXPANDING faster than its recent average rate.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SCREENER B — RSI Range
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
ThinkScript original:
    rsi  = RSI(close, length=14, averageType=WILDERS)
    scan = rsi >= 50 AND rsi <= 75

Signal: stock has momentum (above 50) but is not yet overbought (below 75).

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
SCREENER C — Combined (vol_rsi)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Requires BOTH Screener A AND Screener B to be true simultaneously.
Best for finding stocks with momentum + freshly expanding volatility.

All parameters configurable in config/settings.py.
"""
from datetime import datetime
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
from kiteconnect import KiteConnect

from config.settings import (
    CANDLE_INTERVAL,
    DEFAULT_EXCHANGE,
    HISTORY_DAYS,
    RSI_LENGTH,
    RSI_MAX,
    RSI_MIN,
    VOL_ACCEL_LEN,
    VOL_ACCEL_MULT,
    VOL_GREEN_PCT,
    VOL_PRICE_LENGTH,
    VOL_SMOOTH_LEN,
)
from core.market_data import fetch_ohlcv_batch
from utils.logger import get_logger

log = get_logger("vol_screener")


# ════════════════════════════════════════════════════════════════════════
# Indicator computations
# ════════════════════════════════════════════════════════════════════════

def compute_volatility_expansion(
    df: pd.DataFrame,
    length:     int   = VOL_PRICE_LENGTH,
    smooth_len: int   = VOL_SMOOTH_LEN,
    accel_len:  int   = VOL_ACCEL_LEN,
    green_pct:  float = VOL_GREEN_PCT,
    accel_mult: float = VOL_ACCEL_MULT,
) -> pd.DataFrame:
    """
    Translates the ThinkScript Volatility Expansion study to pandas.

    Added columns:
        sd          StdDev(close, length)  — population std dev (ddof=0, matches TOS)
        sdS         SMA(sd, smooth_len)
        roc         sdS - sdS[1]
        roc_pct     roc / sdS[1] * 100
        avg_abs_roc Average(|roc|, accel_len)
        accel_ok    roc > accel_mult * avg_abs_roc
        vol_signal  rocPct > green_pct AND accel_ok  (the scan condition)
    """
    df = df.copy()

    # StdDev — population (ddof=0) to match ThinkScript's StdDev function
    df["sd"] = df["close"].rolling(window=length, min_periods=length).std(ddof=0)

    # Smoothed StdDev
    df["sdS"] = df["sd"].rolling(window=smooth_len, min_periods=smooth_len).mean()

    # Rate of change of smoothed StdDev
    df["roc"] = df["sdS"].diff(1)

    # % rate of change — sdS[1] is the PREVIOUS bar's sdS
    prev_sdS = df["sdS"].shift(1)
    df["roc_pct"] = df["roc"] / prev_sdS * 100
    df["roc_pct"] = df["roc_pct"].where(prev_sdS != 0, other=0.0).fillna(0.0)

    # Acceleration: average absolute ROC over accel_len bars
    df["avg_abs_roc"] = df["roc"].abs().rolling(window=accel_len, min_periods=accel_len).mean()

    # Acceleration condition
    df["accel_ok"] = df["roc"] > (accel_mult * df["avg_abs_roc"])

    # Final signal
    df["vol_signal"] = (df["roc_pct"] > green_pct) & df["accel_ok"].fillna(False)

    return df


def compute_rsi_wilder(
    df: pd.DataFrame,
    length: int = RSI_LENGTH,
    price_col: str = "close",
) -> pd.DataFrame:
    """
    Wilder's RSI — matches ThinkScript RSI(averageType=WILDERS).
    Uses EWM with alpha = 1/length and adjust=False.

    Added columns:
        rsi   float in [0, 100]
    """
    df = df.copy()
    delta = df[price_col].diff()

    gain = delta.clip(lower=0)
    loss = (-delta).clip(lower=0)

    alpha = 1.0 / length
    avg_gain = gain.ewm(alpha=alpha, adjust=False).mean()
    avg_loss = loss.ewm(alpha=alpha, adjust=False).mean()

    # Avoid divide-by-zero — when avg_loss == 0 RSI = 100
    rs  = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    df["rsi"] = rsi.fillna(100)

    return df


# ════════════════════════════════════════════════════════════════════════
# Internal helpers
# ════════════════════════════════════════════════════════════════════════

def _enrich(df: pd.DataFrame) -> pd.DataFrame:
    """Compute both sets of indicators on a single OHLCV DataFrame."""
    df = compute_volatility_expansion(df)
    df = compute_rsi_wilder(df)
    return df


def _last_values(symbol: str, df: pd.DataFrame) -> Dict[str, Any]:
    """Extract the last-row metrics needed for display and filtering."""
    row = df.iloc[-1]
    return {
        "symbol":      symbol,
        "date":        str(row["date"])[:10],
        "close":       round(float(row["close"]),        2),
        "volume":      int(row["volume"]),
        "sd":          round(float(row.get("sd",       0)), 4),
        "sdS":         round(float(row.get("sdS",      0)), 4),
        "roc":         round(float(row.get("roc",      0)), 4),
        "roc_pct":     round(float(row.get("roc_pct",  0)), 2),
        "avg_abs_roc": round(float(row.get("avg_abs_roc", 0)), 4),
        "accel_ok":    bool(row.get("accel_ok",   False)),
        "vol_signal":  bool(row.get("vol_signal", False)),
        "rsi":         round(float(row.get("rsi", 0)),   2),
        "rsi_signal":  RSI_MIN <= float(row.get("rsi", 0)) <= RSI_MAX,
    }


def _progress_line(idx: int, total: int, v: Dict) -> str:
    return (
        f"[{idx}/{total}]  {v['symbol']:<12}  "
        f"close={v['close']:>8.2f}  "
        f"rsi={v['rsi']:>5.1f}  "
        f"roc%={v['roc_pct']:>+6.2f}  "
        f"accel={'Y' if v['accel_ok'] else 'N'}  "
        f"vol={'✓' if v['vol_signal'] else '✗'}  "
        f"rsi_range={'✓' if v['rsi_signal'] else '✗'}"
    )


# ════════════════════════════════════════════════════════════════════════
# Results table
# ════════════════════════════════════════════════════════════════════════

def _log_results(title: str, hits: List[Dict], elapsed: float, scanned: int) -> None:
    log.info("=" * 70)
    log.info(
        "%s  |  hits=%d  |  scanned=%d  |  time=%.1fs",
        title, len(hits), scanned, elapsed,
    )

    if not hits:
        log.info("No stocks matched the criteria.")
        log.info("=" * 70)
        return

    headers = ["Symbol", "Date", "Close", "Volume", "StdDev", "SdSmooth",
               "ROC%", "AccelOK", "RSI"]
    rows = [[
        h["symbol"], h["date"],
        f"{h['close']:.2f}",
        f"{h['volume']:,}",
        f"{h['sd']:.4f}",
        f"{h['sdS']:.4f}",
        f"{h['roc_pct']:+.2f}%",
        "Y" if h["accel_ok"] else "N",
        f"{h['rsi']:.1f}",
    ] for h in hits]

    col_w = [max(len(str(h)), max(len(str(r[i])) for r in rows))
             for i, h in enumerate(headers)]
    fmt   = "  ".join(f"{{:<{w}}}" for w in col_w)
    sep   = "-" * (sum(col_w) + 2 * (len(headers) - 1))

    lines = [
        f"\n  *** {title} — {len(hits)} hit(s) ***",
        f"  {sep}",
        f"  {fmt.format(*headers)}",
        f"  {sep}",
    ]
    for row in rows:
        lines.append(f"  {fmt.format(*[str(c) for c in row])}")
    lines.append(f"  {sep}")
    log.info("\n".join(lines))
    log.info("=" * 70)


# ════════════════════════════════════════════════════════════════════════
# Public screener runners
# ════════════════════════════════════════════════════════════════════════

def _run(
    kite:     KiteConnect,
    symbols:  List[str],
    filter_fn,
    label:    str,
    exchange: str = DEFAULT_EXCHANGE,
    interval: str = CANDLE_INTERVAL,
    days:     int = HISTORY_DAYS,
) -> List[Dict]:
    """
    Shared fetch-enrich-filter loop used by all three screener variants.
    filter_fn(values_dict) -> bool
    """
    start = datetime.now()

    log.info("=" * 70)
    log.info(
        "%s START  |  exchange=%s  |  interval=%s  |  days=%d  |  symbols=%d",
        label, exchange, interval, days, len(symbols),
    )
    log.info(
        "  Vol params : StdDev(%d) → SMA(%d) → ROC%%>%.1f  accel_mult=%.1f  accel_len=%d",
        VOL_PRICE_LENGTH, VOL_SMOOTH_LEN, VOL_GREEN_PCT,
        VOL_ACCEL_MULT, VOL_ACCEL_LEN,
    )
    log.info(
        "  RSI params : Wilder RSI(%d)  range=[%g, %g]",
        RSI_LENGTH, RSI_MIN, RSI_MAX,
    )
    log.info("=" * 70)

    ohlcv_map = fetch_ohlcv_batch(kite, symbols, exchange=exchange, interval=interval, days=days)
    if not ohlcv_map:
        log.warning("No OHLCV data — screener cannot proceed.")
        return []

    hits:   List[Dict] = []
    total   = len(ohlcv_map)
    failed  = [s for s in symbols if s not in ohlcv_map]

    for idx, (symbol, df) in enumerate(ohlcv_map.items(), start=1):
        enriched = _enrich(df)
        v = _last_values(symbol, enriched)

        passed = filter_fn(v)
        log.info("%s  →  %s", _progress_line(idx, total, v), "HIT" if passed else "miss")

        if passed:
            hits.append(v)

    if failed:
        log.warning("No data for: %s", ", ".join(failed))

    elapsed = (datetime.now() - start).total_seconds()
    _log_results(label, hits, elapsed, total)
    return hits


def run_vol_expansion_screener(
    kite: KiteConnect,
    symbols: List[str],
    exchange: str = DEFAULT_EXCHANGE,
    interval: str = CANDLE_INTERVAL,
    days: int     = HISTORY_DAYS,
) -> List[Dict]:
    """
    Screener A — Volatility Expansion only.
    Signal: rocPct > VOL_GREEN_PCT  AND  accelOK
    """
    return _run(
        kite, symbols,
        filter_fn=lambda v: v["vol_signal"],
        label="VOL EXPANSION SCREENER",
        exchange=exchange, interval=interval, days=days,
    )


def run_rsi_range_screener(
    kite: KiteConnect,
    symbols: List[str],
    exchange: str = DEFAULT_EXCHANGE,
    interval: str = CANDLE_INTERVAL,
    days: int     = HISTORY_DAYS,
) -> List[Dict]:
    """
    Screener B — RSI Range only.
    Signal: RSI_MIN <= rsi <= RSI_MAX  (Wilder's RSI)
    """
    return _run(
        kite, symbols,
        filter_fn=lambda v: v["rsi_signal"],
        label="RSI RANGE SCREENER",
        exchange=exchange, interval=interval, days=days,
    )


def run_vol_rsi_screener(
    kite: KiteConnect,
    symbols: List[str],
    exchange: str = DEFAULT_EXCHANGE,
    interval: str = CANDLE_INTERVAL,
    days: int     = HISTORY_DAYS,
) -> List[Dict]:
    """
    Screener C — Volatility Expansion AND RSI Range combined.
    Signal: vol_signal AND rsi_signal
    Best for stocks with momentum + freshly expanding volatility.
    """
    return _run(
        kite, symbols,
        filter_fn=lambda v: v["vol_signal"] and v["rsi_signal"],
        label="VOL + RSI COMBINED SCREENER",
        exchange=exchange, interval=interval, days=days,
    )
