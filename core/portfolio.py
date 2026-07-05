"""
core/portfolio.py

Fetches holdings (long-term portfolio) and positions (intraday / short-term)
from the Zerodha Kite API and logs them in a readable table.
"""
import logging
from typing import Any, Dict, List

from kiteconnect import KiteConnect

from utils.logger import get_logger

log = get_logger("portfolio")


# ── internal helpers ──────────────────────────────────────────────────────────

def _log_table(logger: logging.Logger, title: str, headers: List[str], rows: List[List[str]]) -> None:
    if not rows:
        logger.info("%s — (none)", title)
        return

    col_widths = [max(len(h), max((len(str(r[i])) for r in rows), default=0)) for i, h in enumerate(headers)]
    fmt = "  ".join(f"{{:<{w}}}" for w in col_widths)

    sep = "-" * sum(col_widths + [2 * (len(headers) - 1)])
    lines = [
        f"\n  {title} ({len(rows)} rows)",
        f"  {sep}",
        f"  {fmt.format(*headers)}",
        f"  {sep}",
    ]
    for row in rows:
        lines.append(f"  {fmt.format(*[str(c) for c in row])}")
    lines.append(f"  {sep}")
    logger.info("\n".join(lines))


def _pnl_str(value: float) -> str:
    sign = "+" if value >= 0 else ""
    return f"{sign}{value:,.2f}"


# ── public API ────────────────────────────────────────────────────────────────

def fetch_holdings(kite: KiteConnect) -> List[Dict[str, Any]]:
    """
    Returns the user's long-term equity holdings (demat portfolio).
    Each dict contains tradingsymbol, quantity, average_price, last_price, pnl, etc.
    """
    log.info("Fetching holdings ...")
    holdings: List[Dict] = kite.holdings()
    log.info("Holdings fetched — %d stocks", len(holdings))

    if not holdings:
        log.info("No holdings found.")
        return []

    rows = []
    for h in holdings:
        qty       = h.get("quantity", 0)
        avg       = h.get("average_price", 0.0)
        ltp       = h.get("last_price", 0.0)
        pnl       = h.get("pnl", 0.0)
        pnl_pct   = ((ltp - avg) / avg * 100) if avg else 0.0
        rows.append([
            h.get("tradingsymbol", ""),
            h.get("exchange", ""),
            qty,
            f"{avg:,.2f}",
            f"{ltp:,.2f}",
            _pnl_str(pnl),
            f"{'+' if pnl_pct >= 0 else ''}{pnl_pct:.2f}%",
        ])

    _log_table(
        log, "HOLDINGS",
        ["Symbol", "Exchange", "Qty", "Avg Price", "LTP", "P&L (₹)", "P&L (%)"],
        rows,
    )

    total_invested = sum(h.get("average_price", 0) * h.get("quantity", 0) for h in holdings)
    total_current  = sum(h.get("last_price", 0)   * h.get("quantity", 0) for h in holdings)
    total_pnl      = total_current - total_invested
    total_pnl_pct  = (total_pnl / total_invested * 100) if total_invested else 0.0

    log.info(
        "Portfolio summary  |  invested: ₹%s  |  current: ₹%s  |  total P&L: ₹%s (%.2f%%)",
        f"{total_invested:,.2f}", f"{total_current:,.2f}",
        _pnl_str(total_pnl), total_pnl_pct,
    )

    return holdings


def fetch_positions(kite: KiteConnect) -> Dict[str, List[Dict[str, Any]]]:
    """
    Returns open positions split into:
      - 'day'  : intraday positions (squared off + open)
      - 'net'  : net positions across days (F&O carry-forward, CNC, etc.)
    """
    log.info("Fetching positions ...")
    positions: Dict = kite.positions()

    day_pos: List[Dict] = positions.get("day", [])
    net_pos: List[Dict] = positions.get("net", [])
    log.info("Positions fetched — day: %d  |  net: %d", len(day_pos), len(net_pos))

    def _build_rows(pos_list: List[Dict]) -> List[List]:
        rows = []
        for p in pos_list:
            qty     = p.get("quantity", 0)
            avg     = p.get("average_price", 0.0)
            ltp     = p.get("last_price", 0.0)
            pnl     = p.get("pnl", 0.0)
            rows.append([
                p.get("tradingsymbol", ""),
                p.get("exchange", ""),
                p.get("product", ""),
                qty,
                f"{avg:,.2f}",
                f"{ltp:,.2f}",
                _pnl_str(pnl),
            ])
        return rows

    _log_table(
        log, "POSITIONS — DAY (intraday)",
        ["Symbol", "Exchange", "Product", "Qty", "Avg Price", "LTP", "P&L (₹)"],
        _build_rows(day_pos),
    )

    _log_table(
        log, "POSITIONS — NET (carry-forward)",
        ["Symbol", "Exchange", "Product", "Qty", "Avg Price", "LTP", "P&L (₹)"],
        _build_rows(net_pos),
    )

    return positions
