"""
core/indicators.py

Pure-pandas technical indicator calculations — no external TA library required.

Indicators implemented:
  - ATR  : Wilder's smoothed Average True Range (matches TradingView default)
  - Supertrend(period, multiplier) : dynamic support/resistance with trend direction
  - EMA(periods)  : Exponential Moving Averages for any list of lengths

All functions accept a DataFrame with columns [date, open, high, low, close, volume]
and return an enriched copy (original df is never mutated).
"""
from typing import List

import numpy as np
import pandas as pd

from config.settings import EMA_PERIODS, SUPERTREND_MULTIPLIER, SUPERTREND_PERIOD
from utils.logger import get_logger

log = get_logger("indicators")


# ── ATR ────────────────────────────────────────────────────────────────────────

def compute_atr(df: pd.DataFrame, period: int = SUPERTREND_PERIOD) -> pd.Series:
    """
    Wilder's smoothed ATR (RMA with alpha = 1/period).
    Matches the ATR used by TradingView's built-in Supertrend.
    """
    high  = df["high"]
    low   = df["low"]
    close = df["close"]

    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low  - prev_close).abs(),
    ], axis=1).max(axis=1)

    # Wilder's RMA = EWM with alpha=1/period, no bias adjustment
    atr = tr.ewm(alpha=1 / period, adjust=False).mean()
    return atr


# ── Supertrend ─────────────────────────────────────────────────────────────────

def compute_supertrend(
    df: pd.DataFrame,
    period: int = SUPERTREND_PERIOD,
    multiplier: float = SUPERTREND_MULTIPLIER,
) -> pd.DataFrame:
    """
    Computes Supertrend and appends three columns to a copy of df:
      st_value     : float  — the Supertrend line value (upper or lower band)
      st_direction : int    — 1 = bullish (green), -1 = bearish (red)
      st_cross     : bool   — True on the candle where direction flips -1 → 1 (buy signal)

    Algorithm matches TradingView pine-script Supertrend v3.
    """
    df = df.copy()

    atr   = compute_atr(df, period)
    hl2   = (df["high"] + df["low"]) / 2
    close = df["close"]

    basic_upper = hl2 + multiplier * atr
    basic_lower = hl2 - multiplier * atr

    n = len(df)
    final_upper = np.zeros(n)
    final_lower = np.zeros(n)
    supertrend  = np.zeros(n)
    direction   = np.zeros(n, dtype=int)

    # Seed the first valid row (after ATR warm-up)
    final_upper[0] = basic_upper.iloc[0]
    final_lower[0] = basic_lower.iloc[0]
    supertrend[0]  = final_upper[0]
    direction[0]   = -1

    bu = basic_upper.to_numpy()
    bl = basic_lower.to_numpy()
    cl = close.to_numpy()

    for i in range(1, n):
        # Upper band: ratchet down only
        if bu[i] < final_upper[i - 1] or cl[i - 1] > final_upper[i - 1]:
            final_upper[i] = bu[i]
        else:
            final_upper[i] = final_upper[i - 1]

        # Lower band: ratchet up only
        if bl[i] > final_lower[i - 1] or cl[i - 1] < final_lower[i - 1]:
            final_lower[i] = bl[i]
        else:
            final_lower[i] = final_lower[i - 1]

        # Trend direction
        prev_st = supertrend[i - 1]
        if prev_st == final_upper[i - 1]:
            # Was bearish
            if cl[i] > final_upper[i]:
                direction[i] = 1
                supertrend[i] = final_lower[i]   # flipped to bullish
            else:
                direction[i] = -1
                supertrend[i] = final_upper[i]
        else:
            # Was bullish
            if cl[i] < final_lower[i]:
                direction[i] = -1
                supertrend[i] = final_upper[i]   # flipped to bearish
            else:
                direction[i] = 1
                supertrend[i] = final_lower[i]

    df["st_value"]     = supertrend
    df["st_direction"] = direction
    # Cross = direction just turned bullish this candle
    df["st_cross"] = (df["st_direction"] == 1) & (df["st_direction"].shift(1) == -1)

    return df


# ── EMA ───────────────────────────────────────────────────────────────────────

def compute_emas(
    df: pd.DataFrame,
    periods: List[int] = EMA_PERIODS,
) -> pd.DataFrame:
    """
    Appends EMA columns and above-EMA boolean columns for each period.
    Column names: ema_9, ema_21, ema_50, ema_200  and  above_ema_9, etc.
    Uses pandas ewm(adjust=False) which matches TradingView EMA.
    """
    df = df.copy()
    for p in periods:
        col = f"ema_{p}"
        df[col]            = df["close"].ewm(span=p, adjust=False).mean()
        df[f"above_{col}"] = df["close"] > df[col]
    return df


# ── master function ────────────────────────────────────────────────────────────

def compute_indicators(
    df: pd.DataFrame,
    supertrend_period: int   = SUPERTREND_PERIOD,
    supertrend_mult: float   = SUPERTREND_MULTIPLIER,
    ema_periods: List[int]   = EMA_PERIODS,
) -> pd.DataFrame:
    """
    Runs all indicators on a raw OHLCV DataFrame.
    Returns enriched DataFrame with columns:
      st_value, st_direction, st_cross,
      ema_9, ema_21, ema_50, ema_200,
      above_ema_9, above_ema_21, above_ema_50, above_ema_200
    Requires at least max(ema_periods) rows for EMA to stabilise.
    """
    min_rows = max(ema_periods) if ema_periods else supertrend_period
    if len(df) < min_rows:
        log.warning(
            "Only %d candles — need at least %d for EMA-%d to stabilise.",
            len(df), min_rows, max(ema_periods),
        )

    df = compute_supertrend(df, supertrend_period, supertrend_mult)
    df = compute_emas(df, ema_periods)
    return df


# ── logging helpers ────────────────────────────────────────────────────────────

def log_indicator_summary(symbol: str, df: pd.DataFrame, tail: int = 3) -> None:
    """
    Logs the last *tail* rows of indicator values for a symbol — useful for
    verifying calculations and spotting signals.
    """
    if df.empty:
        log.info("%s — no data to display", symbol)
        return

    last = df.tail(tail)
    ema_cols = [c for c in df.columns if c.startswith("ema_")]

    header_parts = ["Date", "Close", "Supertrend", "Dir", "Cross"] + ema_cols + [f">{c}" for c in ema_cols]
    rows = []
    for _, row in last.iterrows():
        r = [
            str(row["date"])[:10],
            f"{row['close']:.2f}",
            f"{row['st_value']:.2f}",
            "UP" if row["st_direction"] == 1 else "DN",
            "YES" if row.get("st_cross", False) else "—",
        ]
        for c in ema_cols:
            r.append(f"{row[c]:.2f}")
        for c in ema_cols:
            r.append("Y" if row.get(f"above_{c}", False) else "N")
        rows.append(r)

    col_widths = [
        max(len(str(h)), max(len(str(r[i])) for r in rows))
        for i, h in enumerate(header_parts)
    ]
    fmt = "  ".join(f"{{:<{w}}}" for w in col_widths)
    sep = "-" * (sum(col_widths) + 2 * (len(header_parts) - 1))

    lines = [
        f"\n  {symbol}  — last {tail} candles",
        f"  {sep}",
        f"  {fmt.format(*header_parts)}",
        f"  {sep}",
    ]
    for row in rows:
        lines.append(f"  {fmt.format(*row)}")
    lines.append(f"  {sep}")
    log.info("\n".join(lines))
