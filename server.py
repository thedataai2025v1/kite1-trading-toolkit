"""
server.py — Kite1 Web Dashboard API Server

Exposes all Kite1 screener and data actions as REST JSON endpoints.
The frontend (frontend/index.html) is served from GET /.

Usage:
    cd C:\\Lak-Learn\\Lak_AI\\Kite1
    .venv\\Scripts\\python.exe server.py
    Then open: http://localhost:5050
"""
import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from utils.logger import init_session_logger, get_logger
from config.settings import HISTORY_DAYS, SUPERTREND_SIGNAL_MODE

init_session_logger("kite1-web")
log = get_logger("web")

app = Flask(__name__, static_folder="frontend", static_url_path="")
CORS(app)


# ── helpers ───────────────────────────────────────────────────────────────────

def _kite():
    from core.kite_client import get_kite
    return get_kite()


def _symbols(body: dict, kite) -> list:
    raw = (body.get("symbols") or "").strip()
    if raw:
        return [s.strip().upper() for s in raw.split(",") if s.strip()]
    from core.portfolio import fetch_holdings
    return [h["tradingsymbol"] for h in fetch_holdings(kite)]


def _days(body: dict) -> int:
    try:
        return int(body.get("days") or HISTORY_DAYS)
    except (TypeError, ValueError):
        return HISTORY_DAYS


def _err(msg, code=400):
    return jsonify({"ok": False, "error": str(msg)}), code


# ── static ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return send_from_directory("frontend", "index.html")


# ── .env token writer (shared by generate-token flow) ────────────────────────

def _update_env_token(new_token: str) -> None:
    import re
    env_path = ROOT / ".env"
    content  = env_path.read_text(encoding="utf-8")
    if re.search(r"^KITE_ACCESS_TOKEN\s*=", content, re.MULTILINE):
        content = re.sub(
            r"^(KITE_ACCESS_TOKEN\s*=).*$",
            f"KITE_ACCESS_TOKEN={new_token}",
            content, flags=re.MULTILINE,
        )
    else:
        content += f"\nKITE_ACCESS_TOKEN={new_token}\n"
    env_path.write_text(content, encoding="utf-8")


# ── connection ────────────────────────────────────────────────────────────────

@app.route("/api/connect", methods=["POST"])
def api_connect():
    try:
        kite    = _kite()
        profile = kite.profile()
        return jsonify({
            "ok": True,
            "user": {
                "name":   profile.get("user_name", ""),
                "id":     profile.get("user_id",   ""),
                "email":  profile.get("email",     ""),
                "broker": profile.get("broker",    ""),
            },
        })
    except Exception as e:
        return _err(e)


@app.route("/api/token_url", methods=["POST"])
def api_token_url():
    """Return the Zerodha login URL so the user can generate a new request_token."""
    try:
        import os
        api_key = os.environ.get("KITE_API_KEY", "").strip()
        if not api_key:
            return _err("KITE_API_KEY not set in .env")
        from kiteconnect import KiteConnect
        url = KiteConnect(api_key=api_key).login_url()
        return jsonify({"ok": True, "url": url})
    except Exception as e:
        return _err(e)


@app.route("/api/exchange_token", methods=["POST"])
def api_exchange_token():
    """
    Accept the Zerodha redirect URL (or just the raw request_token),
    exchange it for an access_token, save to .env, and update the
    running process so subsequent /api/connect calls use the new token.
    """
    try:
        import re, os
        body         = request.get_json() or {}
        redirect_url = (body.get("redirect_url") or "").strip()

        # Accept full redirect URL or bare token
        match = re.search(r"request_token=([A-Za-z0-9]+)", redirect_url)
        if match:
            request_token = match.group(1)
        elif re.match(r"^[A-Za-z0-9]{20,}$", redirect_url):
            request_token = redirect_url
        else:
            return _err(
                "Could not find a request_token in the URL. "
                "Paste the full redirect URL from the browser address bar."
            )

        api_key    = os.environ.get("KITE_API_KEY",    "").strip()
        api_secret = os.environ.get("KITE_API_SECRET", "").strip()
        if not api_key or not api_secret:
            return _err("KITE_API_KEY or KITE_API_SECRET missing in .env")

        from kiteconnect import KiteConnect
        kite = KiteConnect(api_key=api_key)
        data = kite.generate_session(request_token, api_secret=api_secret)
        access_token = data["access_token"]

        _update_env_token(access_token)
        os.environ["KITE_ACCESS_TOKEN"] = access_token   # update live process

        log.info("Token exchanged and saved to .env — preview: %s...", access_token[:8])
        return jsonify({
            "ok":      True,
            "preview": access_token[:8] + "…",
            "message": "Access token saved to .env. Ready to connect.",
        })
    except Exception as e:
        return _err(e)


# ── portfolio ─────────────────────────────────────────────────────────────────

@app.route("/api/holdings", methods=["POST"])
def api_holdings():
    try:
        from core.portfolio import fetch_holdings
        kite = _kite()
        raw  = fetch_holdings(kite)

        rows = []
        for h in raw:
            qty  = int(h.get("quantity", 0))
            avg  = float(h.get("average_price", 0))
            ltp  = float(h.get("last_price", 0))
            pnl  = float(h.get("pnl", (ltp - avg) * qty))
            cost = avg * qty
            val  = ltp * qty
            pnl_pct = ((ltp - avg) / avg * 100) if avg else 0.0
            rows.append({
                "symbol":   h.get("tradingsymbol", ""),
                "exchange": h.get("exchange", ""),
                "qty":      qty,
                "avg":      round(avg,     2),
                "ltp":      round(ltp,     2),
                "invested": round(cost,    2),
                "value":    round(val,     2),
                "pnl":      round(pnl,     2),
                "pnl_pct":  round(pnl_pct, 2),
            })

        invested   = sum(r["invested"] for r in rows)
        current    = sum(r["value"]    for r in rows)
        total_pnl  = current - invested
        total_pct  = (total_pnl / invested * 100) if invested else 0.0

        return jsonify({
            "ok":       True,
            "holdings": rows,
            "summary": {
                "count":    len(rows),
                "invested": round(invested,  2),
                "current":  round(current,   2),
                "pnl":      round(total_pnl, 2),
                "pnl_pct":  round(total_pct, 2),
            },
        })
    except Exception as e:
        return _err(e)


@app.route("/api/push_to_sheet", methods=["POST"])
def api_push_to_sheet():
    import os, requests as http
    from datetime import datetime
    from core.portfolio import fetch_holdings

    sheet_url = os.getenv("GOOGLE_SHEET_WEB_APP_URL", "").strip()
    if not sheet_url:
        return _err("GOOGLE_SHEET_WEB_APP_URL not set in .env")

    try:
        # ── 1. Fetch symbols already "Open" in the sheet (Python-side dedup) ──
        open_symbols = set()
        last_get_err = None
        for attempt in range(1, 3):   # try twice — first call wakes cold-start
            try:
                gr = http.get(sheet_url, timeout=30)
                log.info("GET sheet status=%d body=%s", gr.status_code, gr.text[:300])
                open_symbols = set(gr.json().get("symbols", []))
                log.info("Open symbols in sheet: %d — %s", len(open_symbols), open_symbols)
                last_get_err = None
                break
            except Exception as ge:
                last_get_err = ge
                log.warning("GET sheet attempt %d failed: %s", attempt, ge)
        if last_get_err:
            return _err(f"Could not read open symbols from sheet (tried 2×) — {last_get_err}")

        # ── 2. Build rows from Kite holdings ──────────────────────────────────
        kite  = _kite()
        raw   = fetch_holdings(kite)
        today = datetime.now().strftime("%Y-%m-%d")

        # Use positions["day"] for sell details — has dedicated sell_quantity /
        # sell_price / sell_value fields, works for both CNC and MIS sells.
        # Fall back to kite.trades() for buy dates and any gaps.
        today_buy_dates = {}
        today_sell_info = {}   # sym -> {date, price, qty, value}

        try:
            day_positions = kite.positions().get("day", [])
            for p in day_positions:
                sym      = p.get("tradingsymbol", "")
                sell_qty = int(p.get("sell_quantity", 0))
                if sym and sell_qty > 0:
                    sell_price = float(p.get("sell_price", 0))
                    sell_value = float(p.get("sell_value", 0)) or round(sell_price * sell_qty, 2)
                    today_sell_info[sym] = {
                        "date":  today,
                        "price": round(sell_price, 2),
                        "qty":   sell_qty,
                        "value": round(sell_value, 2),
                    }
        except Exception as pe:
            log.warning("Could not fetch day positions for sell info: %s", pe)

        try:
            for t in kite.trades():
                sym      = t.get("tradingsymbol", "")
                txn_type = (t.get("transaction_type") or "").upper()
                ts       = t.get("exchange_timestamp") or t.get("order_timestamp")
                trade_date = (
                    ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)[:10]
                ) if ts else today

                if txn_type == "BUY" and sym and sym not in today_buy_dates:
                    today_buy_dates[sym] = trade_date

                # Patch in the trade date for sells found via positions
                elif txn_type == "SELL" and sym and sym in today_sell_info:
                    today_sell_info[sym]["date"] = trade_date
        except Exception as te:
            log.warning("Could not fetch trades for buy dates: %s", te)

        FIXED_SL = 2000
        all_rows = []
        for h in raw:
            qty    = int(h.get("quantity",    0))
            qty_t1 = int(h.get("t1_quantity", 0))
            # Use t1_quantity when quantity=0: stock bought yesterday, T+1 pending settlement
            effective_qty = qty if qty > 0 else qty_t1
            if effective_qty <= 0:
                continue   # truly zero — sold/settled with no pending quantity
            avg     = float(h.get("average_price", 0))
            ltp     = float(h.get("last_price", 0))
            pnl     = float(h.get("pnl", (ltp - avg) * effective_qty))
            cost    = round(avg * effective_qty, 2)
            pnl_pct = round(((ltp - avg) / avg * 100) if avg else 0.0, 2)
            risk_per_share = (FIXED_SL / effective_qty) if effective_qty else 0
            sl_price = round(avg - risk_per_share, 2) if avg else ""
            target   = round(avg + 2 * risk_per_share, 2) if avg else ""
            sym      = h.get("tradingsymbol", "")
            exchange = h.get("exchange", "NSE")
            if qty == 0 and qty_t1 > 0:
                log.info("T+1 pending position included (not closed): %s t1_qty=%d avg=%.2f",
                         sym, qty_t1, avg)
            all_rows.append({
                "Added Date":       today,
                "Symbol":           sym,
                "LTP":              round(ltp, 2),   # Apps Script replaces with GOOGLEFINANCE formula
                "Status":           "Open",
                "Fixed SL (Rs)":    FIXED_SL,
                "Bought Date":      today_buy_dates.get(sym, ""),
                "Bought Price":     round(avg, 2),
                "Qty":              effective_qty,
                "SL Price":         sl_price,
                "Target (1:2)":     target,
                "Total Invested":   cost,
                "Running P/L (Rs)": round(pnl, 2),   # Apps Script replaces with formula
                "Running P/L (%)":  pnl_pct,          # Apps Script replaces with formula
                "Sold Date":        "",
                "Sold Price":       "",
                "Final Sold Value": "",
                "Net Profit/Loss":  "",
                "_exchange":        exchange,          # helper field, not written to sheet
            })

        # ── 2b. Same-day CNC buys not yet settled into holdings ───────────────
        # kite.holdings() only returns T+1-settled positions; newly bought CNC
        # positions live in positions["net"] until settlement.
        holdings_syms = {r["Symbol"] for r in all_rows}
        try:
            for p in kite.positions().get("net", []):
                sym     = p.get("tradingsymbol", "")
                product = p.get("product", "")
                qty     = int(p.get("quantity", 0))
                if product == "CNC" and qty > 0 and sym and sym not in holdings_syms:
                    avg      = float(p.get("average_price", 0))
                    ltp      = float(p.get("last_price", 0))
                    cost     = round(avg * qty, 2)
                    pnl_pct  = round(((ltp - avg) / avg * 100) if avg else 0.0, 2)
                    risk     = (FIXED_SL / qty) if qty else 0
                    exchange = p.get("exchange", "NSE")
                    all_rows.append({
                        "Added Date":       today,
                        "Symbol":           sym,
                        "LTP":              round(ltp, 2),
                        "Status":           "Open",
                        "Fixed SL (Rs)":    FIXED_SL,
                        "Bought Date":      today_buy_dates.get(sym, today),
                        "Bought Price":     round(avg, 2),
                        "Qty":              qty,
                        "SL Price":         round(avg - risk, 2) if avg else "",
                        "Target (1:2)":     round(avg + 2 * risk, 2) if avg else "",
                        "Total Invested":   cost,
                        "Running P/L (Rs)": round((ltp - avg) * qty, 2),
                        "Running P/L (%)":  pnl_pct,
                        "Sold Date":        "",
                        "Sold Price":       "",
                        "Final Sold Value": "",
                        "Net Profit/Loss":  "",
                        "_exchange":        exchange,
                    })
                    holdings_syms.add(sym)
                    log.info("CNC net position (unsettled) queued for sheet: %s qty=%d avg=%.2f",
                             sym, qty, avg)
        except Exception as ne:
            log.warning("Could not read net positions for same-day CNC buys: %s", ne)

        # ── 3. New rows to add + stale rows to close ──────────────────────────
        holding_symbols = {r["Symbol"] for r in all_rows}
        new_rows        = [r for r in all_rows if r["Symbol"] not in open_symbols]
        stale_symbols   = sorted(open_symbols - holding_symbols)  # Open in sheet but sold
        skipped         = len(all_rows) - len(new_rows)

        # Always POST to Apps Script so formatSheet + updateSummarySheet run
        # even when there are no new/closed rows.

        # ── 4. Build close_details — sell data from today's trades when available ─
        close_details = []
        for sym in stale_symbols:
            detail = {"Symbol": sym, "Status": "Closed"}
            if sym in today_sell_info:
                sell = today_sell_info[sym]
                detail["Sold Date"]        = sell["date"]
                detail["Sold Price"]       = sell["price"]
                detail["Sold Qty"]         = sell["qty"]
                detail["Final Sold Value"] = sell["value"]
            close_details.append(detail)

        # ── 5. POST new rows + close details in one call ───────────────────────
        payload = {
            "sheet":          "portfolio",
            "rows":           new_rows,
            "close_symbols":  stale_symbols,   # kept for Apps Script backward compat
            "close_details":  close_details,   # enriched: includes sell date/price/qty/value
        }
        r         = http.post(sheet_url, json=payload, timeout=45)
        resp_text = r.text[:600]
        log.info("Sheet push: added=%d skipped=%d closed=%d status=%d response=%s",
                 len(new_rows), skipped, len(stale_symbols), r.status_code, resp_text)

        if r.status_code >= 400:
            return jsonify({"ok": False, "error": f"Sheet returned {r.status_code}", "detail": resp_text})

        # Apps Script always returns HTTP 200 even on internal errors — check ok flag
        try:
            sheet_resp = r.json()
            if sheet_resp.get("ok") is False:
                err_msg = sheet_resp.get("error", "Apps Script returned ok=false")
                log.error("Apps Script error: %s", err_msg)
                return jsonify({"ok": False, "error": f"Apps Script error: {err_msg}"})
        except Exception:
            pass  # non-JSON response — treat as success if HTTP 200

        log.info("Sheet updated — added=%d closed=%d skipped=%d",
                 len(new_rows), len(stale_symbols), skipped)
        return jsonify({"ok": True, "added": len(new_rows), "skipped": skipped,
                        "closed": len(stale_symbols)})
    except Exception as e:
        return _err(e)


@app.route("/api/debug_push", methods=["POST"])
def api_debug_push():
    """
    Dry-run of push_to_sheet — returns what WOULD be sent without touching the sheet.
    Call from browser console:
      fetch('/api/debug_push',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})
        .then(r=>r.json()).then(console.log)
    """
    import os, requests as http
    from datetime import datetime
    from core.portfolio import fetch_holdings

    sheet_url = os.getenv("GOOGLE_SHEET_WEB_APP_URL", "").strip()
    try:
        open_symbols = set()
        try:
            gr = http.get(sheet_url, timeout=10)
            open_symbols = set(gr.json().get("symbols", []))
        except Exception as ge:
            open_symbols = set()
            log.warning("debug_push: GET sheet failed: %s", ge)

        kite  = _kite()
        raw   = kite.holdings()
        today = datetime.now().strftime("%Y-%m-%d")

        pos_err, trade_err = None, None

        sell_info = {}
        try:
            day_positions = kite.positions().get("day", [])
            for p in day_positions:
                sym      = p.get("tradingsymbol", "")
                sell_qty = int(p.get("sell_quantity", 0))
                if sym and sell_qty > 0:
                    sell_price = float(p.get("sell_price", 0))
                    sell_value = float(p.get("sell_value", 0)) or round(sell_price * sell_qty, 2)
                    sell_info[sym] = {"date": today, "price": round(sell_price, 2),
                                      "qty": sell_qty, "value": round(sell_value, 2)}
        except Exception as pe:
            pos_err = str(pe)

        buy_dates, sample_trades = {}, []
        try:
            all_trades = kite.trades()
            sample_trades = all_trades[:5]
            for t in all_trades:
                sym      = t.get("tradingsymbol", "")
                txn_type = (t.get("transaction_type") or "").upper()
                ts       = t.get("exchange_timestamp") or t.get("order_timestamp")
                trade_date = (ts.strftime("%Y-%m-%d") if hasattr(ts, "strftime") else str(ts)[:10]) if ts else today
                if txn_type == "BUY" and sym and sym not in buy_dates:
                    buy_dates[sym] = trade_date
                elif txn_type == "SELL" and sym and sym in sell_info:
                    sell_info[sym]["date"] = trade_date
        except Exception as te:
            trade_err = str(te)

        holdings_all  = [{"sym": h["tradingsymbol"], "qty": int(h.get("quantity", 0))} for h in raw]
        holdings_pos  = [h["tradingsymbol"] for h in raw if int(h.get("quantity", 0)) > 0]
        stale         = sorted(open_symbols - set(holdings_pos))
        new_syms      = sorted(set(holdings_pos) - open_symbols)

        return jsonify({
            "ok":              True,
            "open_in_sheet":   sorted(open_symbols),
            "holdings_count":  len(holdings_all),
            "holdings_qty0":   [h["sym"] for h in holdings_all if h["qty"] == 0],
            "holdings_pos":    holdings_pos,
            "stale_symbols":   stale,
            "new_symbols":     new_syms,
            "today_sell_info": sell_info,
            "today_buy_dates": buy_dates,
            "pos_err":         pos_err,
            "trade_err":       trade_err,
            "sample_trades":   sample_trades,
        })
    except Exception as e:
        return _err(e)


@app.route("/api/positions", methods=["POST"])
def api_positions():
    try:
        from core.portfolio import fetch_positions
        kite      = _kite()
        positions = fetch_positions(kite)

        def _fmt(p_list):
            return [{
                "symbol":   p.get("tradingsymbol", ""),
                "exchange": p.get("exchange", ""),
                "product":  p.get("product",  ""),
                "qty":      int(p.get("quantity", 0)),
                "avg":      round(float(p.get("average_price", 0)), 2),
                "ltp":      round(float(p.get("last_price",    0)), 2),
                "pnl":      round(float(p.get("pnl",           0)), 2),
            } for p in p_list]

        return jsonify({
            "ok":  True,
            "day": _fmt(positions.get("day", [])),
            "net": _fmt(positions.get("net", [])),
        })
    except Exception as e:
        return _err(e)


# ── market data / indicators ──────────────────────────────────────────────────

@app.route("/api/indicators", methods=["POST"])
def api_indicators():
    try:
        from core.market_data import fetch_ohlcv_batch
        from core.indicators  import compute_indicators
        body    = request.get_json() or {}
        kite    = _kite()
        symbols = _symbols(body, kite)
        days    = _days(body)

        ohlcv_map = fetch_ohlcv_batch(kite, symbols, days=days)
        results   = []
        for symbol, df in ohlcv_map.items():
            enriched = compute_indicators(df)
            last     = enriched.iloc[-1]
            results.append({
                "symbol":       symbol,
                "date":         str(last["date"])[:10],
                "close":        round(float(last["close"]),       2),
                "st_value":     round(float(last["st_value"]),    2),
                "st_direction": "UP" if int(last["st_direction"]) == 1 else "DN",
                "st_cross":     bool(last.get("st_cross", False)),
                "ema_9":        round(float(last.get("ema_9",   0)), 2),
                "ema_21":       round(float(last.get("ema_21",  0)), 2),
                "ema_50":       round(float(last.get("ema_50",  0)), 2),
                "ema_200":      round(float(last.get("ema_200", 0)), 2),
                "above_ema_9":  bool(last.get("above_ema_9",   False)),
                "above_ema_21": bool(last.get("above_ema_21",  False)),
                "above_ema_50": bool(last.get("above_ema_50",  False)),
                "above_ema_200":bool(last.get("above_ema_200", False)),
            })

        return jsonify({"ok": True, "results": results, "scanned": len(symbols)})
    except Exception as e:
        return _err(e)


# ── screeners ─────────────────────────────────────────────────────────────────

@app.route("/api/screener", methods=["POST"])
def api_screener():
    try:
        from screener.scanner import run_screener
        body    = request.get_json() or {}
        kite    = _kite()
        symbols = _symbols(body, kite)
        days    = _days(body)
        mode    = (body.get("mode") or SUPERTREND_SIGNAL_MODE).lower()

        hits = run_screener(kite, symbols, days=days, mode=mode)
        return jsonify({"ok": True, "hits": hits, "scanned": len(symbols), "mode": mode})
    except Exception as e:
        return _err(e)


@app.route("/api/chartink", methods=["POST"])
def api_chartink():
    try:
        from screener.chartink_screener import run_chartink_screener
        body     = request.get_json() or {}
        kite     = _kite()
        universe = (body.get("universe") or "holdings").lower()
        days     = _days(body)

        if universe in ("nifty50", "nifty100", "nifty200", "nifty500"):
            from core.market_data import fetch_nifty_symbols, fetch_ohlcv_batch_yf
            symbols   = fetch_nifty_symbols(universe)
            ohlcv_map = fetch_ohlcv_batch_yf(symbols, days=days)
            hits      = run_chartink_screener(kite, symbols, days=days, ohlcv_map=ohlcv_map)
        elif universe == "nse_all":
            from core.market_data import fetch_nse_equity_symbols, fetch_ohlcv_batch_yf
            symbols   = fetch_nse_equity_symbols(kite)
            ohlcv_map = fetch_ohlcv_batch_yf(symbols, days=days)
            hits      = run_chartink_screener(kite, symbols, days=days, ohlcv_map=ohlcv_map)
        else:
            symbols   = _symbols(body, kite)
            hits      = run_chartink_screener(kite, symbols, days=days)

        for h in hits:
            if "checks" in h:
                h["checks"] = {k: bool(v) for k, v in h["checks"].items()}
        return jsonify({"ok": True, "hits": hits, "scanned": len(symbols), "universe": universe})
    except Exception as e:
        return _err(e)


@app.route("/api/gtt_no_sl", methods=["POST"])
def api_gtt_no_sl():
    """
    Returns holdings that have no active GTT order.
    Useful for identifying unprotected positions that need a stop-loss set in Kite.
    """
    try:
        from core.portfolio import fetch_holdings
        kite     = _kite()
        holdings = fetch_holdings(kite)

        # Active GTT symbols
        gtts = kite.get_gtts()
        gtt_symbols = set()
        for g in gtts:
            if g.get("status") == "active":
                sym = g.get("condition", {}).get("tradingsymbol", "")
                if sym:
                    gtt_symbols.add(sym)

        # Holdings with qty > 0 that have no active GTT
        no_gtt = []
        total  = 0
        for h in holdings:
            qty = int(h.get("quantity", 0))
            if qty <= 0:
                continue
            total += 1
            sym = h.get("tradingsymbol", "")
            if sym not in gtt_symbols:
                avg  = float(h.get("average_price", 0))
                ltp  = float(h.get("last_price",    0))
                pnl  = float(h.get("pnl", (ltp - avg) * qty))
                pnl_pct = ((ltp - avg) / avg * 100) if avg else 0.0
                no_gtt.append({
                    "symbol":   sym,
                    "exchange": h.get("exchange", "NSE"),
                    "qty":      qty,
                    "avg":      round(avg,          2),
                    "ltp":      round(ltp,          2),
                    "invested": round(avg * qty,    2),
                    "value":    round(ltp * qty,    2),
                    "pnl":      round(pnl,          2),
                    "pnl_pct":  round(pnl_pct,      2),
                })

        return jsonify({
            "ok":             True,
            "no_gtt":         no_gtt,
            "total_holdings": total,
            "gtt_count":      len(gtt_symbols),
        })
    except Exception as e:
        return _err(e)


@app.route("/api/gtt_wide_sl", methods=["POST"])
def api_gtt_wide_sl():
    """
    Returns active GTT orders whose SL trigger is more than `threshold`% below
    the current LTP — helping the user tighten over-wide stop-losses.

    Logic:
      sl_pct_away = (ltp - sl_trigger) / ltp * 100
      A single GTT: trigger_values[0] is the SL (sell-below trigger).
      A two-leg GTT: trigger_values[0] = SL (lower), trigger_values[1] = target (upper).
    """
    try:
        body      = request.get_json() or {}
        threshold = float(body.get("threshold", 7.0))
        kite      = _kite()
        gtts      = kite.get_gtts()

        active = [g for g in gtts if g.get("status") == "active"]
        if not active:
            return jsonify({"ok": True, "hits": [], "threshold": threshold})

        # Build LTP map from holdings — requires no extra Kite permissions.
        # Falls back to condition.last_price (kept updated by Kite's GTT engine).
        from core.portfolio import fetch_holdings
        holdings    = fetch_holdings(kite)
        ltp_by_sym  = {h["tradingsymbol"]: float(h.get("last_price", 0)) for h in holdings}

        hits = []
        for g in active:
            cond     = g.get("condition", {})
            exchange = cond.get("exchange", "NSE")
            symbol   = cond.get("tradingsymbol", "")
            triggers = cond.get("trigger_values", [])
            orders   = g.get("orders", [])
            gtt_type = g.get("type", "single")

            if not symbol or not triggers:
                continue

            # Only process if there is a SELL order (stop-loss direction)
            has_sell = any(o.get("transaction_type") == "SELL" for o in orders)
            if not has_sell:
                continue

            # SL trigger is always the lowest trigger value
            sl_trigger = float(min(triggers))

            # LTP: holdings map first, then GTT condition's cached last_price
            ltp = ltp_by_sym.get(symbol, 0)
            if ltp <= 0:
                ltp = float(cond.get("last_price", 0))
            if ltp <= 0:
                continue

            sl_pct = (ltp - sl_trigger) / ltp * 100
            if sl_pct <= threshold:
                continue

            first_order = orders[0] if orders else {}
            hits.append({
                "symbol":     symbol,
                "exchange":   exchange,
                "gtt_type":   gtt_type,
                "sl_trigger": round(sl_trigger, 2),
                "ltp":        round(ltp, 2),
                "sl_pct":     round(sl_pct, 2),
                "qty":        int(first_order.get("quantity", 0)),
                "gtt_id":     g.get("id", ""),
                "expires_at": str(g.get("expires_at", ""))[:10],
            })

        hits.sort(key=lambda x: x["sl_pct"], reverse=True)
        return jsonify({"ok": True, "hits": hits, "threshold": threshold})
    except Exception as e:
        return _err(e)


@app.route("/api/gtt_list", methods=["POST"])
def api_gtt_list():
    """Returns all active GTT orders with key details."""
    try:
        kite = _kite()
        gtts = kite.get_gtts()

        rows = []
        for g in gtts:
            if g.get("status") != "active":
                continue
            cond    = g.get("condition", {})
            orders  = g.get("orders", [])
            trigger = cond.get("trigger_values", [])
            first   = orders[0] if orders else {}
            rows.append({
                "id":         g.get("id", ""),
                "symbol":     cond.get("tradingsymbol", ""),
                "exchange":   cond.get("exchange", ""),
                "type":       g.get("type", ""),
                "triggers":   [round(float(t), 2) for t in trigger],
                "qty":        int(first.get("quantity", 0)),
                "order_type": first.get("order_type", ""),
                "status":     g.get("status", ""),
                "expires_at": str(g.get("expires_at", ""))[:10],
            })

        return jsonify({"ok": True, "gtts": rows})
    except Exception as e:
        return _err(e)


@app.route("/api/vol_expansion", methods=["POST"])
def api_vol_expansion():
    try:
        from screener.volatility_screener import run_vol_expansion_screener
        body    = request.get_json() or {}
        kite    = _kite()
        symbols = _symbols(body, kite)
        days    = _days(body)

        hits = run_vol_expansion_screener(kite, symbols, days=days)
        return jsonify({"ok": True, "hits": hits, "scanned": len(symbols)})
    except Exception as e:
        return _err(e)


@app.route("/api/rsi_range", methods=["POST"])
def api_rsi_range():
    try:
        from screener.volatility_screener import run_rsi_range_screener
        body    = request.get_json() or {}
        kite    = _kite()
        symbols = _symbols(body, kite)
        days    = _days(body)

        hits = run_rsi_range_screener(kite, symbols, days=days)
        return jsonify({"ok": True, "hits": hits, "scanned": len(symbols)})
    except Exception as e:
        return _err(e)


@app.route("/api/vol_rsi", methods=["POST"])
def api_vol_rsi():
    try:
        from screener.volatility_screener import run_vol_rsi_screener
        body    = request.get_json() or {}
        kite    = _kite()
        symbols = _symbols(body, kite)
        days    = _days(body)

        hits = run_vol_rsi_screener(kite, symbols, days=days)
        return jsonify({"ok": True, "hits": hits, "scanned": len(symbols)})
    except Exception as e:
        return _err(e)


# ── entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print()
    print("  ╔══════════════════════════════════════════╗")
    print("  ║      Kite1  Web  Dashboard               ║")
    print("  ║      http://localhost:5050               ║")
    print("  ║      Press Ctrl+C to stop                ║")
    print("  ╚══════════════════════════════════════════╝")
    print()
    app.run(host="0.0.0.0", port=5050, debug=False)
