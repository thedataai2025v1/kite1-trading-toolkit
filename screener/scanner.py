"""
screener/scanner.py

Scans a list of NSE symbols and returns those that match the entry criteria:

  CROSS mode (default):
    - Supertrend direction just flipped from bearish → bullish on the last candle  (st_cross == True)
    - Close is above EMA-9, EMA-21, EMA-50, and EMA-200

  ABOVE mode (broader):
    - Supertrend is currently bullish  (st_direction == 1)
    - Close is above EMA-9, EMA-21, EMA-50, and EMA-200

Mode is controlled by SUPERTREND_SIGNAL_MODE in config/settings.py.
"""
import time
from datetime import datetime
from typing import Any, Dict, List

from kiteconnect import KiteConnect

from config.settings import (
    CANDLE_INTERVAL,
    DEFAULT_EXCHANGE,
    EMA_PERIODS,
    HISTORY_DAYS,
    SUPERTREND_MULTIPLIER,
    SUPERTREND_PERIOD,
    SUPERTREND_SIGNAL_MODE,
)
from core.indicators import compute_indicators
from core.market_data import fetch_ohlcv_batch
from utils.logger import get_logger

log = get_logger("screener")


# ── signal check ──────────────────────────────────────────────────────────────

def _passes_filter(row: Any, mode: str) -> bool:
    """
    Returns True if the last candle of a symbol passes the screener criteria.
    row: last row of the enriched DataFrame (pandas Series).
    """
    above_all_emas = all(
        row.get(f"above_ema_{p}", False) for p in EMA_PERIODS
    )
    if not above_all_emas:
        return False

    if mode == "cross":
        return bool(row.get("st_cross", False))
    else:  # "above"
        return int(row.get("st_direction", -1)) == 1


# ── main screener ─────────────────────────────────────────────────────────────

def run_screener(
    kite: KiteConnect,
    symbols: List[str],
    exchange: str        = DEFAULT_EXCHANGE,
    interval: str        = CANDLE_INTERVAL,
    days: int            = HISTORY_DAYS,
    mode: str            = SUPERTREND_SIGNAL_MODE,
) -> List[Dict[str, Any]]:
    """
    Runs the full screener pipeline:
      1. Fetch OHLCV for all symbols (batch, with yfinance fallback)
      2. Compute Supertrend + EMAs for each symbol
      3. Apply signal filter on the last candle
      4. Log per-symbol result, then a final RESULTS table

    Returns list of hit dicts (empty if no signals found).
    """
    scan_start = datetime.now()

    log.info("=" * 70)
    log.info(
        "SCREENER START  |  mode=%s  |  ST(%d, %.1f)  |  EMA %s  |  symbols=%d",
        mode.upper(), SUPERTREND_PERIOD, SUPERTREND_MULTIPLIER, EMA_PERIODS, len(symbols),
    )
    log.info("=" * 70)

    # ── Step A: fetch OHLCV ───────────────────────────────────────────────────
    ohlcv_map = fetch_ohlcv_batch(kite, symbols, exchange=exchange, interval=interval, days=days)

    if not ohlcv_map:
        log.warning("No OHLCV data retrieved — screener cannot proceed.")
        return []

    # ── Step B: compute indicators + filter ───────────────────────────────────
    hits:   List[Dict] = []
    misses: List[Dict] = []
    failed: List[str]  = [s for s in symbols if s not in ohlcv_map]

    total = len(ohlcv_map)
    log.info("Computing indicators for %d symbols ...", total)

    for idx, (symbol, df) in enumerate(ohlcv_map.items(), start=1):
        enriched = compute_indicators(df)
        last     = enriched.iloc[-1]

        passed = _passes_filter(last, mode)
        status = "HIT" if passed else "miss"

        log.info(
            "[%d/%d]  %-12s  close=%-9.2f  ST=%-9.2f  dir=%-3s  cross=%-3s"
            "  >EMA9=%s  >EMA21=%s  >EMA50=%s  >EMA200=%s  →  %s",
            idx, total, symbol,
            last["close"],
            last["st_value"],
            "UP" if last["st_direction"] == 1 else "DN",
            "Y"  if last.get("st_cross", False)  else "N",
            "Y"  if last.get("above_ema_9",   False) else "N",
            "Y"  if last.get("above_ema_21",  False) else "N",
            "Y"  if last.get("above_ema_50",  False) else "N",
            "Y"  if last.get("above_ema_200", False) else "N",
            status,
        )

        record = {
            "symbol":       symbol,
            "date":         str(last["date"])[:10],
            "close":        round(float(last["close"]), 2),
            "st_value":     round(float(last["st_value"]), 2),
            "st_direction": "UP" if last["st_direction"] == 1 else "DN",
            "st_cross":     bool(last.get("st_cross", False)),
            "ema_9":        round(float(last["ema_9"]),   2),
            "ema_21":       round(float(last["ema_21"]),  2),
            "ema_50":       round(float(last["ema_50"]),  2),
            "ema_200":      round(float(last["ema_200"]), 2),
            "above_ema_9":  bool(last.get("above_ema_9",   False)),
            "above_ema_21": bool(last.get("above_ema_21",  False)),
            "above_ema_50": bool(last.get("above_ema_50",  False)),
            "above_ema_200":bool(last.get("above_ema_200", False)),
        }
        if passed:
            hits.append(record)
        else:
            misses.append(record)

    # ── Step C: log results ───────────────────────────────────────────────────
    elapsed = (datetime.now() - scan_start).total_seconds()

    _log_results_table(hits, misses, failed, mode, elapsed)

    return hits


# ── results logging ────────────────────────────────────────────────────────────

def _log_results_table(
    hits:    List[Dict],
    misses:  List[Dict],
    failed:  List[str],
    mode:    str,
    elapsed: float,
) -> None:

    total_scanned = len(hits) + len(misses)

    log.info("=" * 70)
    log.info(
        "SCREENER RESULTS  |  scanned=%d  |  hits=%d  |  misses=%d  |  failed=%d  |  time=%.1fs",
        total_scanned, len(hits), len(misses), len(failed), elapsed,
    )

    if failed:
        log.warning("Symbols with no data: %s", ", ".join(failed))

    if not hits:
        log.info("No stocks matched the screener criteria (mode=%s).", mode.upper())
        log.info("=" * 70)
        return

    # ── hits table ────────────────────────────────────────────────────────────
    headers = [
        "Symbol", "Date", "Close", "Supertrend", "Dir", "Cross",
        "EMA-9", "EMA-21", "EMA-50", "EMA-200",
        ">EMA9", ">EMA21", ">EMA50", ">EMA200",
    ]
    rows = []
    for h in hits:
        rows.append([
            h["symbol"],
            h["date"],
            f"{h['close']:.2f}",
            f"{h['st_value']:.2f}",
            h["st_direction"],
            "YES" if h["st_cross"] else "—",
            f"{h['ema_9']:.2f}",
            f"{h['ema_21']:.2f}",
            f"{h['ema_50']:.2f}",
            f"{h['ema_200']:.2f}",
            "Y" if h["above_ema_9"]   else "N",
            "Y" if h["above_ema_21"]  else "N",
            "Y" if h["above_ema_50"]  else "N",
            "Y" if h["above_ema_200"] else "N",
        ])

    col_widths = [
        max(len(str(h)), max(len(str(r[i])) for r in rows))
        for i, h in enumerate(headers)
    ]
    fmt = "  ".join(f"{{:<{w}}}" for w in col_widths)
    sep = "-" * (sum(col_widths) + 2 * (len(headers) - 1))

    lines = [
        f"\n  *** SCREENER HITS — {len(hits)} stock(s) matched (mode={mode.upper()}) ***",
        f"  {sep}",
        f"  {fmt.format(*headers)}",
        f"  {sep}",
    ]
    for row in rows:
        lines.append(f"  {fmt.format(*[str(c) for c in row])}")
    lines.append(f"  {sep}")
    log.info("\n".join(lines))
    log.info("=" * 70)
