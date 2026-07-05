"""
core/market_data.py

Responsibilities:
  1. Fetch the Kite instruments list and cache it locally (refreshed once per day).
  2. Resolve tradingsymbol + exchange  ->  instrument_token.
  3. Fetch historical OHLCV candles — Kite first, yfinance fallback if Kite
     returns "Insufficient permission" (historical data add-on not enabled).
  4. Rate-limit API calls to stay within Kite's limits.

Data source priority:
  KITE  — requires "Historical Data" permission enabled in your Kite app at
           https://developers.kite.trade  (App -> Edit -> enable Historical data)
  YFINANCE — free fallback; uses Yahoo Finance (NSE suffix ".NS").
             Supports full history needed for EMA-200.
"""
import io
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
from kiteconnect import KiteConnect

from config.settings import (
    CANDLE_INTERVAL,
    DEFAULT_EXCHANGE,
    HISTORY_DAYS,
)
from utils.logger import get_logger

log = get_logger("market_data")

_DATA_DIR       = Path(__file__).parent.parent / "data"
_CACHE_DATE_FMT = "%Y-%m-%d"
_API_CALL_DELAY = 0.35          # seconds between calls (~3 req/s safe limit)
_KITE_PERM_ERR  = "Insufficient permission"   # substring that flags the add-on issue


# ── instrument list ────────────────────────────────────────────────────────────

def _cache_path(exchange: str) -> Path:
    today = datetime.now().strftime(_CACHE_DATE_FMT)
    return _DATA_DIR / f"instruments_{exchange}_{today}.csv"


def load_instruments(kite: KiteConnect, exchange: str = DEFAULT_EXCHANGE) -> pd.DataFrame:
    """
    Returns a DataFrame of all tradable instruments for *exchange*.
    Downloaded from Kite once per calendar day; served from CSV cache after that.
    """
    cache = _cache_path(exchange)
    _DATA_DIR.mkdir(parents=True, exist_ok=True)

    if cache.exists():
        log.info("Instruments cache hit  |  file: %s", cache.name)
        df = pd.read_csv(cache, dtype={"instrument_token": int})
        log.info("Loaded %d instruments from cache", len(df))
        return df

    log.info("Downloading %s instruments from Kite ...", exchange)
    instruments: List[Dict] = kite.instruments(exchange)
    df = pd.DataFrame(instruments)
    df.to_csv(cache, index=False)
    log.info("Cached %d instruments  ->  %s", len(df), cache.name)
    return df


def resolve_tokens(
    instruments: pd.DataFrame,
    symbols: List[str],
    exchange: str = DEFAULT_EXCHANGE,
) -> Dict[str, int]:
    """Resolves tradingsymbols -> instrument_tokens. Warns for any not found."""
    subset = instruments[
        (instruments["exchange"] == exchange) &
        (instruments["tradingsymbol"].isin(symbols))
    ][["tradingsymbol", "instrument_token"]].drop_duplicates("tradingsymbol")

    token_map: Dict[str, int] = dict(
        zip(subset["tradingsymbol"], subset["instrument_token"])
    )

    missing = [s for s in symbols if s not in token_map]
    log.info(
        "Token resolution  |  found: %d  |  missing: %d",
        len(token_map), len(missing),
    )
    for s in missing:
        log.warning("Symbol not found in %s instruments: %s", exchange, s)

    return token_map


# ── single-symbol OHLCV fetch (Kite + yfinance fallback) ──────────────────────

def _fetch_via_kite(
    kite: KiteConnect,
    instrument_token: int,
    symbol: str,
    interval: str,
    days: int,
) -> Tuple[Optional[pd.DataFrame], bool]:
    """
    Tries Kite historical_data.
    Returns (df, True) on success, (None, False) on failure.
    Sets a flag if the failure is a permission error so the caller knows to fallback.
    """
    to_date   = datetime.now()
    from_date = to_date - timedelta(days=days)

    try:
        records = kite.historical_data(
            instrument_token=instrument_token,
            from_date=from_date.strftime("%Y-%m-%d"),
            to_date=to_date.strftime("%Y-%m-%d"),
            interval=interval,
            continuous=False,
            oi=False,
        )
    except Exception as e:
        if _KITE_PERM_ERR in str(e):
            log.warning(
                "Kite historical data not permitted for %s — "
                "enable 'Historical data' in your app at developers.kite.trade. "
                "Falling back to yfinance.",
                symbol,
            )
            return None, False   # False = permission issue, try fallback
        log.error("Kite historical_data error for %s: %s", symbol, e)
        return None, True        # True = non-permission error, don't try fallback

    if not records:
        log.warning("Kite returned 0 candles for %s", symbol)
        return None, True

    df = pd.DataFrame(records)
    df["date"] = pd.to_datetime(df["date"])
    df = df.sort_values("date").reset_index(drop=True)
    return df, True


def _fetch_via_yfinance(symbol: str, days: int) -> Optional[pd.DataFrame]:
    """
    Fetches OHLCV via Yahoo Finance (NSE suffix '.NS').
    Returns a DataFrame with columns [date, open, high, low, close, volume] or None.
    """
    try:
        import yfinance as yf
    except ImportError:
        log.error("yfinance not installed. Run: pip install yfinance")
        return None

    ticker = f"{symbol}.NS"
    end    = datetime.now()
    start  = end - timedelta(days=days)

    log.info("  yfinance: fetching %s from %s to %s ...", ticker, start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"))
    try:
        raw = yf.download(ticker, start=start.strftime("%Y-%m-%d"), end=end.strftime("%Y-%m-%d"), progress=False, auto_adjust=True)
    except Exception as e:
        log.error("yfinance download failed for %s: %s", ticker, e)
        return None

    if raw is None or raw.empty:
        log.warning("yfinance returned no data for %s", ticker)
        return None

    # Flatten multi-level columns if present (yfinance sometimes nests them)
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)

    df = raw.rename(columns=str.lower).reset_index()
    df = df.rename(columns={"index": "date", "Date": "date"})
    df["date"] = pd.to_datetime(df["date"])
    df = df[["date", "open", "high", "low", "close", "volume"]].sort_values("date").reset_index(drop=True)
    return df


def fetch_ohlcv(
    kite: KiteConnect,
    instrument_token: int,
    symbol: str,
    interval: str = CANDLE_INTERVAL,
    days: int = HISTORY_DAYS,
) -> Optional[pd.DataFrame]:
    """
    Fetches OHLCV for a single symbol.
    Tries Kite first; falls back to yfinance if Kite reports a permission error.
    """
    df, kite_ok = _fetch_via_kite(kite, instrument_token, symbol, interval, days)

    if df is not None:
        log.debug("Source: Kite  |  %s  |  %d candles", symbol, len(df))
        return df

    if not kite_ok:
        # Permission error — try yfinance
        df = _fetch_via_yfinance(symbol, days)
        if df is not None:
            log.debug("Source: yfinance  |  %s  |  %d candles", symbol, len(df))
        return df

    return None   # non-permission Kite error, no fallback


# ── batch fetch ────────────────────────────────────────────────────────────────

def fetch_nse_equity_symbols(
    kite: KiteConnect,
    exchange: str = DEFAULT_EXCHANGE,
) -> List[str]:
    """
    Returns tradingsymbols for real NSE equity stocks only.
    Three-way filter eliminates bonds, indices, and SME-lot instruments:
      - instrument_type == 'EQ'
      - segment         == exchange  ('NSE') → removes indices + bond segments
      - lot_size        == 1         → removes govt bonds (lot=100) and SME lots
    Yields ~4800 clean NSE equity tickers.
    """
    df = load_instruments(kite, exchange)
    mask = (
        (df["exchange"]        == exchange) &
        (df["instrument_type"] == "EQ") &
        (df["segment"]         == exchange) &  # 'NSE' only — excludes bond/index segments
        (df["lot_size"]        == 1)            # drops govt bonds (lot=100) and SME blocks
    )
    symbols = df[mask]["tradingsymbol"].dropna().unique().tolist()
    log.info("NSE equity universe: %d symbols (segment=%s, type=EQ, lot=1)", len(symbols), exchange)
    return sorted(symbols)


_NSE_INDEX_URLS = {
    "nifty50":  "https://archives.nseindia.com/content/indices/ind_nifty50list.csv",
    "nifty100": "https://archives.nseindia.com/content/indices/ind_nifty100list.csv",
    "nifty200": "https://archives.nseindia.com/content/indices/ind_nifty200list.csv",
    "nifty500": "https://archives.nseindia.com/content/indices/ind_nifty500list.csv",
}

# Fallback used only when NSE website is unreachable (rebalanced quarterly)
_NIFTY50_FALLBACK = [
    "ADANIENT", "ADANIPORTS", "APOLLOHOSP", "ASIANPAINT", "AXISBANK",
    "BAJAJ-AUTO", "BAJAJFINSV", "BAJFINANCE", "BEL", "BHARTIARTL",
    "BPCL", "BRITANNIA", "CIPLA", "COALINDIA", "DRREDDY",
    "EICHERMOT", "GRASIM", "HCLTECH", "HDFCBANK", "HDFCLIFE",
    "HEROMOTOCO", "HINDALCO", "HINDUNILVR", "ICICIBANK", "INDUSINDBK",
    "INFY", "ITC", "JSWSTEEL", "KOTAKBANK", "LT",
    "M&M", "MARUTI", "NESTLEIND", "NTPC", "ONGC",
    "POWERGRID", "RELIANCE", "SBILIFE", "SBIN", "SHRIRAMFIN",
    "SUNPHARMA", "TATACONSUM", "TATAMOTORS", "TATASTEEL", "TCS",
    "TECHM", "TITAN", "TRENT", "ULTRACEMCO", "WIPRO",
]


def fetch_nifty_symbols(index_name: str) -> List[str]:
    """
    Downloads NSE index composition (Nifty 50 / 100 / 200 / 500) with daily caching.
    Falls back to embedded Nifty-50 list if NSE is unreachable (only for nifty50).
    """
    key   = index_name.lower().replace(" ", "")
    today = datetime.now().strftime(_CACHE_DATE_FMT)
    cache = _DATA_DIR / f"index_{key}_{today}.csv"
    _DATA_DIR.mkdir(parents=True, exist_ok=True)

    # ── cache hit ─────────────────────────────────────────────────────────────
    if cache.exists():
        df  = pd.read_csv(cache)
        col = next((c for c in df.columns if "symbol" in c.lower()), None)
        if col:
            syms = sorted(df[col].dropna().str.strip().unique().tolist())
            log.info("Index cache hit: %s → %d symbols", key, len(syms))
            return syms

    # ── live download ─────────────────────────────────────────────────────────
    url = _NSE_INDEX_URLS.get(key)
    if not url:
        raise ValueError(
            f"Unknown index '{index_name}'. Valid: nifty50, nifty100, nifty200, nifty500"
        )

    try:
        import requests as _req
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept":     "text/csv,*/*",
            "Referer":    "https://www.nseindia.com/",
        }
        resp = _req.get(url, headers=headers, timeout=20)
        resp.raise_for_status()

        df  = pd.read_csv(io.StringIO(resp.text))
        df.to_csv(cache, index=False)
        col = next((c for c in df.columns if "symbol" in c.lower()), None)
        if col:
            syms = sorted(df[col].dropna().str.strip().unique().tolist())
            log.info("Downloaded %s: %d symbols", key, len(syms))
            return syms
        raise ValueError(f"No 'Symbol' column found in {key} CSV from NSE")

    except Exception as e:
        log.warning("NSE %s download failed (%s). Using fallback.", key, e)
        if key == "nifty50":
            log.info("Using embedded Nifty-50 fallback (%d stocks)", len(_NIFTY50_FALLBACK))
            return sorted(_NIFTY50_FALLBACK)
        raise RuntimeError(
            f"Failed to download {index_name} index composition from NSE. "
            f"Check internet access or try again later."
        ) from e


def fetch_ohlcv_batch_yf(
    symbols: List[str],
    days: int = HISTORY_DAYS,
) -> Dict[str, pd.DataFrame]:
    """
    Downloads OHLCV for many NSE symbols in one yfinance session (parallel threads).
    Far faster than per-symbol calls for large universes (e.g., all 1700+ NSE EQ).
    Returns {symbol: DataFrame} with columns [date, open, high, low, close, volume].
    """
    try:
        import yfinance as yf
    except ImportError:
        log.error("yfinance not installed. Run: pip install yfinance")
        return {}

    end   = datetime.now()
    start = end - timedelta(days=days)
    ns_tickers = [f"{s}.NS" for s in symbols]

    log.info(
        "yfinance batch download: %d symbols  %s → %s",
        len(symbols), start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d"),
    )

    try:
        raw = yf.download(
            ns_tickers,
            start=start.strftime("%Y-%m-%d"),
            end=end.strftime("%Y-%m-%d"),
            group_by="ticker",
            progress=False,
            auto_adjust=True,
            threads=True,
        )
    except Exception as e:
        log.error("yfinance batch download failed: %s", e)
        return {}

    if raw is None or raw.empty:
        log.warning("yfinance batch returned empty DataFrame")
        return {}

    results: Dict[str, pd.DataFrame] = {}
    multi = isinstance(raw.columns, pd.MultiIndex)

    for symbol, ns_sym in zip(symbols, ns_tickers):
        try:
            if multi:
                lvl0 = raw.columns.get_level_values(0)
                if ns_sym not in lvl0:
                    continue
                df_sym = raw[ns_sym].copy()
            else:
                df_sym = raw.copy()

            df_sym = df_sym.rename(columns=str.lower).reset_index()
            for col in df_sym.columns:
                if col.lower() in ("date", "datetime"):
                    df_sym = df_sym.rename(columns={col: "date"})
                    break

            needed = ["date", "open", "high", "low", "close", "volume"]
            cols   = [c for c in needed if c in df_sym.columns]
            if "date" not in cols or "close" not in cols:
                continue

            df_sym["date"] = pd.to_datetime(df_sym["date"])
            df_sym = df_sym[cols].dropna(subset=["close"])
            df_sym = df_sym.sort_values("date").reset_index(drop=True)

            if not df_sym.empty:
                results[symbol] = df_sym
        except Exception as exc:
            log.warning("yfinance batch: failed to process %s: %s", symbol, exc)

    log.info("yfinance batch complete: %d/%d symbols with data", len(results), len(symbols))
    return results


def fetch_ohlcv_batch(
    kite: KiteConnect,
    symbols: List[str],
    exchange: str = DEFAULT_EXCHANGE,
    interval: str = CANDLE_INTERVAL,
    days: int = HISTORY_DAYS,
) -> Dict[str, pd.DataFrame]:
    """
    Fetches OHLCV for a list of symbols with progress logging and a summary table.
    Returns {symbol: DataFrame}. Failed symbols are omitted from the result.
    """
    instruments = load_instruments(kite, exchange)
    token_map   = resolve_tokens(instruments, symbols, exchange)

    log.info(
        "Fetching OHLCV batch  |  %d symbols  |  interval=%s  |  days=%d  |  exchange=%s",
        len(token_map), interval, days, exchange,
    )

    results: Dict[str, pd.DataFrame] = {}
    success = failed = 0
    total   = len(token_map)

    for idx, (symbol, token) in enumerate(token_map.items(), start=1):
        log.info("[%d/%d] %s  (token=%d)", idx, total, symbol, token)

        df = fetch_ohlcv(kite, token, symbol, interval, days)

        if df is not None and not df.empty:
            results[symbol] = df
            log.info(
                "  OK  |  %d candles  |  %s to %s  |  last close: %.2f",
                len(df),
                df["date"].iloc[0].strftime("%Y-%m-%d"),
                df["date"].iloc[-1].strftime("%Y-%m-%d"),
                df["close"].iloc[-1],
            )
            success += 1
        else:
            log.warning("  FAILED — no data returned for %s", symbol)
            failed += 1

        if idx < total:
            time.sleep(_API_CALL_DELAY)

    _log_ohlcv_summary(symbols, results, token_map)
    log.info(
        "Batch complete  |  requested: %d  |  resolved: %d  |  success: %d  |  failed: %d",
        len(symbols), len(token_map), success, failed + (len(symbols) - len(token_map)),
    )

    return results


# ── summary table ──────────────────────────────────────────────────────────────

def _log_ohlcv_summary(
    symbols: List[str],
    results: Dict[str, pd.DataFrame],
    token_map: Dict[str, int],
) -> None:
    headers = ["Symbol", "Token", "Candles", "From", "To", "Last Close", "Status"]
    rows: List[List] = []

    for sym in symbols:
        token = token_map.get(sym, "—")
        df    = results.get(sym)
        if df is not None and not df.empty:
            rows.append([
                sym, token, len(df),
                df["date"].iloc[0].strftime("%Y-%m-%d"),
                df["date"].iloc[-1].strftime("%Y-%m-%d"),
                f"{df['close'].iloc[-1]:.2f}",
                "OK",
            ])
        elif sym not in token_map:
            rows.append([sym, "—", "—", "—", "—", "—", "NOT FOUND"])
        else:
            rows.append([sym, token, "—", "—", "—", "—", "FAILED"])

    if not rows:
        log.info("OHLCV SUMMARY — (empty)")
        return

    col_widths = [
        max(len(str(h)), max(len(str(r[i])) for r in rows))
        for i, h in enumerate(headers)
    ]
    fmt = "  ".join(f"{{:<{w}}}" for w in col_widths)
    sep = "-" * (sum(col_widths) + 2 * (len(headers) - 1))

    lines = [
        f"\n  OHLCV SUMMARY ({len(rows)} symbols)",
        f"  {sep}",
        f"  {fmt.format(*headers)}",
        f"  {sep}",
    ]
    for row in rows:
        lines.append(f"  {fmt.format(*[str(c) for c in row])}")
    lines.append(f"  {sep}")
    log.info("\n".join(lines))
