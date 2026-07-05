"""
screener/chartink_screener.py

Replicates the Chartink "Cash segment" screener (screener1.png) via Kite API.

All 14 conditions (evaluated on the LAST completed daily candle):

  #   Chartink condition                                 Variable / formula
  ─── ────────────────────────────────────────────────── ──────────────────────────────────────
   1  Daily Close Crossed above Daily Supertrend(10,1)   st_cross == True
   2  Daily Close > 1 day ago Close                      close  > prev_close
   3  Daily Close > 1 day ago Open                       close  > prev_open
   4  Daily Close > Daily Open                           close  > open   (bullish candle)
   5  Daily Close > Daily EMA(Close, 13)                 close  > ema_13
   6  Daily Close > Daily EMA(Close, 21)                 close  > ema_21
   7  Daily Close > Daily EMA(Close, 50)                 close  > ema_50
   8  Daily Close > 50                                   close  > CHARTINK_MIN_PRICE
   9  Daily Volume > 1000                                volume > CHARTINK_MIN_VOLUME
  10  Daily Close > Daily EMA(Close, 200)                close  > ema_200
  11  Daily %Change <= 8                                 pct_change <= CHARTINK_MAX_PCT_CHANGE
  12  Daily %Change >= 1                                 pct_change >= CHARTINK_MIN_PCT_CHANGE
  13  (Close − Open) > (High − Close)                   body   > upper_wick
  14  EMA(prev_close, 20) < EMA(close, 20)              ema_20 is rising (yesterday < today)

All thresholds are configurable in config/settings.py.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
from kiteconnect import KiteConnect

from config.settings import (
    CANDLE_INTERVAL,
    CHARTINK_EMA_PERIODS,
    CHARTINK_EMA_RISING_PERIOD,
    CHARTINK_MAX_PCT_CHANGE,
    CHARTINK_MIN_PCT_CHANGE,
    CHARTINK_MIN_PRICE,
    CHARTINK_MIN_VOLUME,
    DEFAULT_EXCHANGE,
    HISTORY_DAYS,
    SUPERTREND_MULTIPLIER,
    SUPERTREND_PERIOD,
)
from core.indicators import compute_indicators
from core.market_data import fetch_ohlcv_batch
from utils.logger import get_logger

log = get_logger("chartink")

# Human-readable label for each condition — used in per-symbol rejection logging
_CONDITION_LABELS = {
    "c01_st_cross":      "ST(10,1) crossed above",
    "c02_close_gt_prev_close":  "Close > prev Close",
    "c03_close_gt_prev_open":   "Close > prev Open",
    "c04_bullish_candle":       "Close > Open (bullish candle)",
    "c05_close_gt_ema13":       "Close > EMA-13",
    "c06_close_gt_ema21":       "Close > EMA-21",
    "c07_close_gt_ema50":       "Close > EMA-50",
    "c08_min_price":            f"Close > {CHARTINK_MIN_PRICE}",
    "c09_min_volume":           f"Volume > {CHARTINK_MIN_VOLUME:,}",
    "c10_close_gt_ema200":      "Close > EMA-200",
    "c11_max_pct_change":       f"% Change <= {CHARTINK_MAX_PCT_CHANGE}%",
    "c12_min_pct_change":       f"% Change >= {CHARTINK_MIN_PCT_CHANGE}%",
    "c13_body_gt_upper_wick":   "Body (C-O) > Upper wick (H-C)",
    "c14_ema20_rising":         "EMA-20 rising (prev < today)",
}


# ── condition evaluator ────────────────────────────────────────────────────────

def _evaluate_conditions(df: pd.DataFrame) -> Tuple[bool, Dict[str, bool], Dict[str, Any]]:
    """
    Evaluates all 14 conditions against the last two rows of an enriched DataFrame.

    Returns:
        passed    : True if ALL conditions are met
        checks    : {condition_key: bool}  — individual pass/fail per condition
        values    : key metrics for the results table
    """
    if len(df) < 2:
        checks = {k: False for k in _CONDITION_LABELS}
        return False, checks, {}

    today = df.iloc[-1]
    prev  = df.iloc[-2]

    close      = float(today["close"])
    open_      = float(today["open"])
    high       = float(today["high"])
    volume     = float(today["volume"])
    prev_close = float(prev["close"])
    prev_open  = float(prev["open"])

    pct_change  = (close - prev_close) / prev_close * 100 if prev_close else 0.0
    body        = close - open_
    upper_wick  = high - close

    ema13  = float(today.get("ema_13",  0))
    ema20  = float(today.get("ema_20",  0))
    ema21  = float(today.get("ema_21",  0))
    ema50  = float(today.get("ema_50",  0))
    ema200 = float(today.get("ema_200", 0))
    prev_ema20 = float(prev.get("ema_20", float("inf")))

    checks = {
        "c01_st_cross":           bool(today.get("st_cross", False)),
        "c02_close_gt_prev_close": close  > prev_close,
        "c03_close_gt_prev_open":  close  > prev_open,
        "c04_bullish_candle":      close  > open_,
        "c05_close_gt_ema13":      close  > ema13,
        "c06_close_gt_ema21":      close  > ema21,
        "c07_close_gt_ema50":      close  > ema50,
        "c08_min_price":           close  > CHARTINK_MIN_PRICE,
        "c09_min_volume":          volume > CHARTINK_MIN_VOLUME,
        "c10_close_gt_ema200":     close  > ema200,
        "c11_max_pct_change":      pct_change <= CHARTINK_MAX_PCT_CHANGE,
        "c12_min_pct_change":      pct_change >= CHARTINK_MIN_PCT_CHANGE,
        "c13_body_gt_upper_wick":  body   > upper_wick,
        "c14_ema20_rising":        prev_ema20 < ema20,
    }

    passed = all(checks.values())

    values = {
        "date":        str(today["date"])[:10],
        "close":       round(close,      2),
        "open":        round(open_,      2),
        "high":        round(high,       2),
        "volume":      int(volume),
        "prev_close":  round(prev_close, 2),
        "prev_open":   round(prev_open,  2),
        "pct_change":  round(pct_change, 2),
        "body":        round(body,       2),
        "upper_wick":  round(upper_wick, 2),
        "st_value":    round(float(today.get("st_value", 0)), 2),
        "st_cross":    bool(today.get("st_cross", False)),
        "ema_13":      round(ema13,  2),
        "ema_20":      round(ema20,  2),
        "ema_21":      round(ema21,  2),
        "ema_50":      round(ema50,  2),
        "ema_200":     round(ema200, 2),
        "prev_ema_20": round(prev_ema20, 2),
    }

    return passed, checks, values


# ── per-symbol rejection logger ────────────────────────────────────────────────

def _log_rejection(symbol: str, checks: Dict[str, bool], values: Dict) -> None:
    """Logs which specific condition(s) caused a symbol to be rejected."""
    failed = [_CONDITION_LABELS[k] for k, v in checks.items() if not v]
    log.debug(
        "  MISS  %-12s  close=%.2f  pct=%.2f%%  vol=%d  failed_conditions=[%s]",
        symbol,
        values.get("close", 0),
        values.get("pct_change", 0),
        values.get("volume", 0),
        ", ".join(failed),
    )


# ── main screener ──────────────────────────────────────────────────────────────

def run_chartink_screener(
    kite: KiteConnect,
    symbols: List[str],
    exchange: str = DEFAULT_EXCHANGE,
    interval: str = CANDLE_INTERVAL,
    days: int     = HISTORY_DAYS,
    ohlcv_map: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Runs the 14-condition Chartink screener on a list of NSE symbols.

    Pass *ohlcv_map* to skip the fetch step (useful when data was already
    downloaded via fetch_ohlcv_batch_yf for a large universe).

    Returns a list of hit dicts for symbols that passed all conditions.
    Each dict contains symbol, all key values, and individual condition results.
    """
    scan_start = datetime.now()

    log.info("=" * 70)
    log.info("CHARTINK SCREENER START")
    log.info("  Exchange : %s  |  Interval: %s  |  History: %d days", exchange, interval, days)
    log.info("  Supertrend(%d, %.1f)  |  EMAs: %s", SUPERTREND_PERIOD, SUPERTREND_MULTIPLIER, CHARTINK_EMA_PERIODS)
    log.info("  Filters  : price>%g  vol>%d  pct=[%g%%, %g%%]",
             CHARTINK_MIN_PRICE, CHARTINK_MIN_VOLUME,
             CHARTINK_MIN_PCT_CHANGE, CHARTINK_MAX_PCT_CHANGE)
    log.info("  Symbols  : %d", len(symbols))
    log.info("=" * 70)

    # ── fetch OHLCV (skip if caller pre-fetched) ──────────────────────────────
    if ohlcv_map is None:
        ohlcv_map = fetch_ohlcv_batch(kite, symbols, exchange=exchange, interval=interval, days=days)

    if not ohlcv_map:
        log.warning("No OHLCV data — screener cannot proceed.")
        return []

    # ── compute indicators + evaluate ─────────────────────────────────────────
    hits:   List[Dict] = []
    misses: int = 0
    failed: List[str] = [s for s in symbols if s not in ohlcv_map]

    total = len(ohlcv_map)
    log.info("Computing indicators + evaluating 14 conditions for %d symbols ...", total)

    for idx, (symbol, df) in enumerate(ohlcv_map.items(), start=1):
        enriched = compute_indicators(
            df,
            supertrend_period=SUPERTREND_PERIOD,
            supertrend_mult=SUPERTREND_MULTIPLIER,
            ema_periods=CHARTINK_EMA_PERIODS,
        )

        passed, checks, values = _evaluate_conditions(enriched)

        # One INFO line per symbol — compact progress row
        cond_summary = "".join("✓" if v else "✗" for v in checks.values())
        log.info(
            "[%d/%d]  %-12s  close=%7.2f  pct=%+5.2f%%  vol=%8d  conds=[%s]  →  %s",
            idx, total,
            symbol,
            values.get("close",      0),
            values.get("pct_change", 0),
            values.get("volume",     0),
            cond_summary,
            "HIT" if passed else "miss",
        )

        if passed:
            hits.append({"symbol": symbol, **values, "checks": checks})
        else:
            misses += 1
            _log_rejection(symbol, checks, values)

    # ── log results ───────────────────────────────────────────────────────────
    elapsed = (datetime.now() - scan_start).total_seconds()
    _log_hits_table(hits, failed, misses, elapsed)

    return hits


# ── results table ──────────────────────────────────────────────────────────────

def _log_hits_table(
    hits: List[Dict],
    failed: List[str],
    misses: int,
    elapsed: float,
) -> None:
    log.info("=" * 70)
    log.info(
        "CHARTINK SCREENER RESULTS  |  hits=%d  |  misses=%d  |  no-data=%d  |  time=%.1fs",
        len(hits), misses, len(failed), elapsed,
    )

    if failed:
        log.warning("No data for: %s", ", ".join(failed))

    if not hits:
        log.info("No stocks matched all 14 conditions.")
        log.info("Tip: check DEBUG log for per-symbol rejection reasons.")
        log.info("=" * 70)
        return

    # ── compact hits table ────────────────────────────────────────────────────
    headers = [
        "Symbol", "Date", "Close", "% Chg", "Volume",
        "ST", "EMA13", "EMA20", "EMA21", "EMA50", "EMA200",
        "Body", "UWick",
    ]
    rows = []
    for h in hits:
        rows.append([
            h["symbol"],
            h["date"],
            f"{h['close']:.2f}",
            f"{h['pct_change']:+.2f}%",
            f"{h['volume']:,}",
            f"{h['st_value']:.2f}",
            f"{h['ema_13']:.2f}",
            f"{h['ema_20']:.2f}",
            f"{h['ema_21']:.2f}",
            f"{h['ema_50']:.2f}",
            f"{h['ema_200']:.2f}",
            f"{h['body']:.2f}",
            f"{h['upper_wick']:.2f}",
        ])

    col_w = [max(len(str(h)), max(len(str(r[i])) for r in rows)) for i, h in enumerate(headers)]
    fmt   = "  ".join(f"{{:<{w}}}" for w in col_w)
    sep   = "-" * (sum(col_w) + 2 * (len(headers) - 1))

    lines = [
        f"\n  *** CHARTINK SCREENER HITS — {len(hits)} stock(s) ***",
        f"  {sep}",
        f"  {fmt.format(*headers)}",
        f"  {sep}",
    ]
    for row in rows:
        lines.append(f"  {fmt.format(*[str(c) for c in row])}")
    lines.append(f"  {sep}")
    log.info("\n".join(lines))

    # ── per-hit condition checklist ────────────────────────────────────────────
    for h in hits:
        checks = h.get("checks", {})
        check_str = "  ".join(
            f"{'✓' if v else '✗'} {_CONDITION_LABELS[k]}"
            for k, v in checks.items()
        )
        log.info("  %s: %s", h["symbol"], check_str)

    log.info("=" * 70)
