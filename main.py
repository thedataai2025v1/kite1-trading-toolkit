"""
Kite1 — Zerodha KiteConnect trading toolkit.

Usage:
    .venv\\Scripts\\python.exe main.py --action <action> [options]

Actions:
    connect       Verify Kite API connection and show user profile
    holdings      Fetch and display long-term portfolio holdings
    positions     Fetch and display open day + net positions
    portfolio     Holdings + positions in one shot
    market_data   Fetch historical OHLCV candles for given symbols
    indicators    Fetch OHLCV + compute Supertrend and EMA values
    screener      Scan stocks — ST cross/above + above all EMAs
    chartink      14-condition Chartink screener (Cash segment replication)
    vol_expansion Volatility expansion — StdDev ROC% > threshold + acceleration
    rsi_range     RSI range — Wilder RSI between RSI_MIN and RSI_MAX
    vol_rsi       Combined — volatility expansion AND RSI range (both must pass)

Options:
    --symbols  SYM1,SYM2,...   Comma-separated NSE symbols (used by market_data, screener)
    --days     N               Days of history to fetch (default: from config/settings.py)
"""
import argparse
import sys

from dotenv import load_dotenv

load_dotenv()  # must be first — loads .env before any module reads os.environ

from utils.logger import get_logger, init_session_logger


# ── action handlers ───────────────────────────────────────────────────────────

def action_connect(args) -> None:
    from core.kite_client import get_kite, verify_connection
    kite = get_kite()
    verify_connection(kite)


def action_holdings(args) -> None:
    from core.kite_client import get_kite
    from core.portfolio import fetch_holdings
    kite = get_kite()
    fetch_holdings(kite)


def action_positions(args) -> None:
    from core.kite_client import get_kite
    from core.portfolio import fetch_positions
    kite = get_kite()
    fetch_positions(kite)


def action_portfolio(args) -> None:
    from core.kite_client import get_kite
    from core.portfolio import fetch_holdings, fetch_positions
    kite = get_kite()
    fetch_holdings(kite)
    fetch_positions(kite)


def action_market_data(args) -> None:
    from core.kite_client import get_kite
    from core.market_data import fetch_ohlcv_batch
    from core.portfolio import fetch_holdings
    from config.settings import HISTORY_DAYS

    kite = get_kite()

    # Resolve symbol list: --symbols arg takes priority; else use all holdings
    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        log = get_logger("main")
        log.info("No --symbols provided — using all holdings as symbol list")
        holdings = fetch_holdings(kite)
        symbols  = [h["tradingsymbol"] for h in holdings]

    days = args.days if args.days else HISTORY_DAYS

    fetch_ohlcv_batch(kite, symbols, days=days)


def action_indicators(args) -> None:
    from core.kite_client import get_kite
    from core.market_data import fetch_ohlcv_batch
    from core.portfolio import fetch_holdings
    from core.indicators import compute_indicators, log_indicator_summary
    from config.settings import HISTORY_DAYS, SUPERTREND_PERIOD, SUPERTREND_MULTIPLIER, EMA_PERIODS

    log = get_logger("main")
    kite = get_kite()

    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        log.info("No --symbols provided — using all holdings as symbol list")
        holdings = fetch_holdings(kite)
        symbols  = [h["tradingsymbol"] for h in holdings]

    days = args.days if args.days else HISTORY_DAYS
    ohlcv_map = fetch_ohlcv_batch(kite, symbols, days=days)

    log.info(
        "Computing indicators  |  Supertrend(%d, %.1f)  |  EMA %s",
        SUPERTREND_PERIOD, SUPERTREND_MULTIPLIER, EMA_PERIODS,
    )

    signals = []
    for symbol, df in ohlcv_map.items():
        enriched = compute_indicators(df)
        log_indicator_summary(symbol, enriched, tail=3)

        last = enriched.iloc[-1]
        signals.append({
            "symbol":       symbol,
            "close":        last["close"],
            "st_value":     last["st_value"],
            "st_direction": "UP" if last["st_direction"] == 1 else "DN",
            "st_cross":     bool(last["st_cross"]),
            "above_ema_9":  bool(last["above_ema_9"]),
            "above_ema_21": bool(last["above_ema_21"]),
            "above_ema_50": bool(last["above_ema_50"]),
            "above_ema_200":bool(last["above_ema_200"]),
        })

    _log_signals_summary(log, signals)


def _log_signals_summary(log, signals: list) -> None:
    if not signals:
        log.info("INDICATORS SUMMARY — (no results)")
        return

    headers = ["Symbol", "Close", "Supertrend", "Dir", "Cross", ">EMA9", ">EMA21", ">EMA50", ">EMA200"]
    rows = []
    for s in signals:
        rows.append([
            s["symbol"],
            f"{s['close']:.2f}",
            f"{s['st_value']:.2f}",
            s["st_direction"],
            "YES" if s["st_cross"] else "—",
            "Y" if s["above_ema_9"]   else "N",
            "Y" if s["above_ema_21"]  else "N",
            "Y" if s["above_ema_50"]  else "N",
            "Y" if s["above_ema_200"] else "N",
        ])

    col_widths = [
        max(len(h), max(len(str(r[i])) for r in rows))
        for i, h in enumerate(headers)
    ]
    fmt = "  ".join(f"{{:<{w}}}" for w in col_widths)
    sep = "-" * (sum(col_widths) + 2 * (len(headers) - 1))
    lines = [
        f"\n  INDICATORS SUMMARY ({len(rows)} symbols)",
        f"  {sep}",
        f"  {fmt.format(*headers)}",
        f"  {sep}",
    ]
    for row in rows:
        lines.append(f"  {fmt.format(*row)}")
    lines.append(f"  {sep}")

    crosses = sum(1 for s in signals if s["st_cross"])
    all_ema  = sum(1 for s in signals if s["above_ema_9"] and s["above_ema_21"] and s["above_ema_50"] and s["above_ema_200"])
    log.info("\n".join(lines))
    log.info("Signals — ST cross: %d  |  above all 4 EMAs: %d  |  total: %d", crosses, all_ema, len(signals))


def action_screener(args) -> None:
    from core.kite_client import get_kite
    from core.portfolio import fetch_holdings
    from screener.scanner import run_screener
    from config.settings import HISTORY_DAYS, SUPERTREND_SIGNAL_MODE

    log = get_logger("main")
    kite = get_kite()

    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        log.info("No --symbols provided — scanning all holdings")
        holdings = fetch_holdings(kite)
        symbols  = [h["tradingsymbol"] for h in holdings]

    days = args.days if args.days else HISTORY_DAYS
    mode = args.mode if args.mode else SUPERTREND_SIGNAL_MODE

    hits = run_screener(kite, symbols, days=days, mode=mode)
    log.info("Screener done  |  %d hit(s) found", len(hits))


def _resolve_symbols(args, kite) -> list:
    """Return symbol list from --symbols arg, or fall back to all holdings."""
    if args.symbols:
        return [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    log = get_logger("main")
    log.info("No --symbols provided — using all holdings")
    from core.portfolio import fetch_holdings
    return [h["tradingsymbol"] for h in fetch_holdings(kite)]


def action_chartink(args) -> None:
    from core.kite_client import get_kite
    from screener.chartink_screener import run_chartink_screener
    from config.settings import HISTORY_DAYS
    log  = get_logger("main")
    kite = get_kite()
    hits = run_chartink_screener(kite, _resolve_symbols(args, kite),
                                 days=args.days or HISTORY_DAYS)
    log.info("Chartink screener done  |  %d hit(s) found", len(hits))


def action_vol_expansion(args) -> None:
    from core.kite_client import get_kite
    from screener.volatility_screener import run_vol_expansion_screener
    from config.settings import HISTORY_DAYS
    log  = get_logger("main")
    kite = get_kite()
    hits = run_vol_expansion_screener(kite, _resolve_symbols(args, kite),
                                      days=args.days or HISTORY_DAYS)
    log.info("Vol expansion screener done  |  %d hit(s) found", len(hits))


def action_rsi_range(args) -> None:
    from core.kite_client import get_kite
    from screener.volatility_screener import run_rsi_range_screener
    from config.settings import HISTORY_DAYS
    log  = get_logger("main")
    kite = get_kite()
    hits = run_rsi_range_screener(kite, _resolve_symbols(args, kite),
                                  days=args.days or HISTORY_DAYS)
    log.info("RSI range screener done  |  %d hit(s) found", len(hits))


def action_vol_rsi(args) -> None:
    from core.kite_client import get_kite
    from screener.volatility_screener import run_vol_rsi_screener
    from config.settings import HISTORY_DAYS
    log  = get_logger("main")
    kite = get_kite()
    hits = run_vol_rsi_screener(kite, _resolve_symbols(args, kite),
                                days=args.days or HISTORY_DAYS)
    log.info("Vol+RSI combined screener done  |  %d hit(s) found", len(hits))


# ── action registry ───────────────────────────────────────────────────────────

ACTIONS = {
    "connect":       action_connect,
    "holdings":      action_holdings,
    "positions":     action_positions,
    "portfolio":     action_portfolio,
    "market_data":   action_market_data,
    "indicators":    action_indicators,
    "screener":      action_screener,
    "chartink":      action_chartink,
    "vol_expansion": action_vol_expansion,
    "rsi_range":     action_rsi_range,
    "vol_rsi":       action_vol_rsi,
}


# ── CLI ───────────────────────────────────────────────────────────────────────

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="kite1",
        description="Zerodha KiteConnect trading toolkit",
    )
    parser.add_argument(
        "--action", "-a",
        required=True,
        choices=list(ACTIONS.keys()),
        metavar="ACTION",
        help=f"Action to run: {', '.join(ACTIONS.keys())}",
    )
    parser.add_argument(
        "--symbols", "-s",
        default=None,
        help="Comma-separated NSE symbols, e.g. RELIANCE,INFY,TCS  (used by market_data, screener)",
    )
    parser.add_argument(
        "--days", "-d",
        type=int,
        default=None,
        help="Days of history to fetch (default: HISTORY_DAYS in config/settings.py)",
    )
    parser.add_argument(
        "--mode", "-m",
        choices=["cross", "above"],
        default=None,
        help="Screener signal mode: 'cross' (just flipped bullish) or 'above' (currently bullish). "
             "Default: SUPERTREND_SIGNAL_MODE in config/settings.py",
    )
    return parser.parse_args()


# ── entry point ───────────────────────────────────────────────────────────────

def main() -> None:
    args = parse_args()

    init_session_logger("kite1")
    log = get_logger("main")

    log.info("Kite1 started  |  action=%s", args.action)
    if args.symbols:
        log.info("  symbols : %s", args.symbols)
    if args.days:
        log.info("  days    : %d", args.days)
    if args.mode:
        log.info("  mode    : %s", args.mode)

    try:
        ACTIONS[args.action](args)
        log.info("Action '%s' completed successfully.", args.action)
    except KeyboardInterrupt:
        log.warning("Interrupted by user.")
        sys.exit(0)
    except Exception as e:
        log.exception("Action '%s' failed: %s", args.action, e)
        sys.exit(1)


if __name__ == "__main__":
    main()
