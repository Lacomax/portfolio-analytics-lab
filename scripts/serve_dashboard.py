#!/usr/bin/env python3
"""
Live Trading Dashboard — HTTP server that regenerates HTML on each F5.

Reads paper_trading_v4.json, ib_live_v4.json, v4_signals.json on every request.
Fetches OHLCV candles from Yahoo for open positions (5-min cache).

Usage:
    python scripts/serve_dashboard.py              # http://localhost:8050
    python scripts/serve_dashboard.py --port 9000  # custom port
"""

import argparse
import html as html_mod
import json
import logging
import re
import subprocess
import sys
import threading
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

DATA_DIR = PROJECT_ROOT / "data"
STATE_FILE = DATA_DIR / "paper_trading_v4.json"
SIGNALS_FILE = DATA_DIR / "v4_signals.json"
IB_STATE_FILE = DATA_DIR / "ib_live_v4.json"
HEARTBEAT_FILE = DATA_DIR / "heartbeat_dashboard.json"

_STATIC_DIR = Path(__file__).parent / "dashboard_static"
_static_cache: dict[str, str] = {}

# Local timezone offset in seconds for chart X-axis labels (CET = +3600)
_TZ_OFFSET = -time.timezone  # positive for east-of-UTC


def _get_version() -> str:
    """Return version string from git describe, falling back to 'dev'."""
    try:
        result = subprocess.run(
            ["git", "describe", "--tags", "--always"],
            capture_output=True,
            text=True,
            timeout=5,
            cwd=str(PROJECT_ROOT),
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass
    return "dev"


_VERSION = _get_version()


def _read_static(filename: str) -> str:
    """Read a static asset file (CSS/JS) with startup caching."""
    if filename not in _static_cache:
        _static_cache[filename] = (_STATIC_DIR / filename).read_text(encoding="utf-8")
    return _static_cache[filename]


PORTFOLIO_COLORS = {
    "conservative": "#3b82f6",
    "hybrid": "#8b5cf6",
    "smart": "#06b6d4",
    "carver": "#f59e0b",
    "max": "#ef4444",
    "ib_live": "#10b981",
}
PORTFOLIO_SHORT = {
    "conservative": "CON",
    "hybrid": "HYB",
    "smart": "SMT",
    "carver": "CVR",
    "max": "MAX",
    "ib_live": "IB",
}
QUALITY_COLORS = {
    "EXCELLENT": "#00c853",
    "GOOD": "#ffd600",
    "FAIR": "#9e9e9e",
    "POOR": "#ff1744",
    "IMPORTED": "#10b981",
}
EXIT_REASON_COLORS = {
    "STOP_LOSS": "#ff1744",
    "TRAILING_STOP": "#ff9100",
    "TARGET": "#00c853",
    "TIME_EXIT": "#9e9e9e",
    "PARTIAL_PROFIT": "#00bcd4",
    "EOD_CLOSE": "#7c4dff",
    "FRIDAY_CLOSE": "#7c4dff",
    "SIGNAL_EXIT": "#ffd600",
    "MANUAL": "#e0e0e0",
    "MANUAL_TELEGRAM": "#e0e0e0",
    "PROTECTIVE_CLOSE": "#ff5252",
    "ROLL": "#9e9e9e",
    "SMART_PARTIAL": "#00bcd4",
    "CARVER_PARTIAL": "#00bcd4",
}

# Loaded from data/symbol_names.json (was hardcoded 190-line dict)
_SYMBOL_NAMES_FILE = DATA_DIR / "symbol_names.json"
try:
    SYMBOL_NAMES: dict[str, str] = json.loads(
        _SYMBOL_NAMES_FILE.read_text(encoding="utf-8")
    )
except (FileNotFoundError, json.JSONDecodeError):
    SYMBOL_NAMES = {}


def _clean_exit_reason(rsn: str) -> str:
    """Clean legacy double-wrapped EOD reasons.

    Before v3.55.2, should_close_for_eod() returned 'EOD close (US closes 22:00)'
    and exit_pipeline wrapped it as 'EOD_CLOSE (EOD close (US closes 22:00))'.
    This strips the inner 'EOD close (...)' wrapper.
    """
    return re.sub(r"EOD_CLOSE \(EOD close \((.+?)\)\)", r"EOD_CLOSE (\1)", rsn)


def _exit_reason_color(rsn: str) -> str:
    """Look up exit reason color, handling composite reasons like 'EOD_CLOSE (UK closes 17:30)'."""
    rsn = _clean_exit_reason(rsn)
    if rsn in EXIT_REASON_COLORS:
        return EXIT_REASON_COLORS[rsn]
    base = rsn.split("(")[0].strip().rstrip()
    return EXIT_REASON_COLORS.get(base, "#888")


def _sym_display(sym: str) -> str:
    """Return 'Name (TICKER)' if mapped, else just 'TICKER'."""
    name = SYMBOL_NAMES.get(sym)
    return f"{name} ({sym})" if name else sym


# ── OHLCV cache ──────────────────────────────────────────────────────────
_ohlcv_cache: dict[str, tuple[float, list]] = {}
_ohlcv_lock = threading.Lock()
_OHLCV_TTL = 300  # 5 minutes
_OHLCV_INTERVAL = "15m"


def _fetch_ohlcv(symbol: str) -> list[dict]:
    """Fetch recent OHLCV candles for candlestick chart. Cached 5 min."""
    now = time.time()
    with _ohlcv_lock:
        if symbol in _ohlcv_cache:
            ts, data = _ohlcv_cache[symbol]
            if now - ts < _OHLCV_TTL:
                return data

    try:
        import yfinance as yf

        # Map our symbol format to Yahoo ticker
        ticker = symbol
        if symbol.endswith("-USD"):
            ticker = symbol  # BTC-USD works directly
        elif symbol.endswith("-FUT"):
            from src.core.futures_registry import get_contract_spec

            spec = get_contract_spec(symbol)
            if spec:
                ticker = spec.yahoo_ticker
        elif symbol.endswith("-CFD"):
            from src.core.futures_registry import get_cfd_spec

            spec = get_cfd_spec(symbol)
            if spec:
                ticker = spec.yahoo_ticker
        elif symbol.endswith("-FX"):
            ticker = symbol.replace("-FX", "") + "=X"

        # Double-check after acquiring lock: another thread may have fetched while we waited
        with _ohlcv_lock:
            now2 = time.time()
            if symbol in _ohlcv_cache:
                ts2, data2 = _ohlcv_cache[symbol]
                if now2 - ts2 < _OHLCV_TTL:
                    return data2

        df = yf.download(
            ticker, period="5d", interval=_OHLCV_INTERVAL, progress=False, timeout=10
        )
        if df is None or df.empty:
            with _ohlcv_lock:
                _ohlcv_cache[symbol] = (now, [])
            return []

        # Handle multi-level columns from yfinance
        if hasattr(df.columns, "levels") and len(df.columns.levels) > 1:
            df.columns = df.columns.droplevel(1)

        candles = []
        for idx, row in df.iterrows():
            ts_val = (
                (int(idx.timestamp()) + _TZ_OFFSET) if hasattr(idx, "timestamp") else 0
            )
            o = float(row.get("Open", row.get("open", 0)))
            h = float(row.get("High", row.get("high", 0)))
            lo = float(row.get("Low", row.get("low", 0)))
            c = float(row.get("Close", row.get("close", 0)))
            if o > 0 and h > 0:
                candles.append(
                    {"time": ts_val, "open": o, "high": h, "low": lo, "close": c}
                )

        candles = candles[-200:]
        with _ohlcv_lock:
            _ohlcv_cache[symbol] = (now, candles)
        return candles
    except Exception as e:
        logging.getLogger(__name__).debug("[OHLCV] Error fetching %s: %s", symbol, e)
        with _ohlcv_lock:
            _ohlcv_cache[symbol] = (now, [])
        return []


# ── Helpers ──────────────────────────────────────────────────────────────


def load_json(path: Path) -> dict:
    """Read JSON file with error handling for truncated/corrupt files."""
    if not path.exists():
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        logging.getLogger(__name__).warning("Failed to read %s: %s", path.name, e)
        return {}


def classify_symbol(sym: str) -> str:
    s = sym.upper()
    if s.endswith("-USD"):
        return "CRYPTO"
    if s.endswith("-FUT"):
        return (
            "CRYPTO"
            if any(s.startswith(c) for c in ("MET", "BTC", "ETH"))
            else "FUTURES"
        )
    if s.endswith("-FX"):
        return "FOREX"
    if s.endswith("-CFD"):
        return "CFD"
    for sfx in (
        ".L",
        ".MC",
        ".PA",
        ".MI",
        ".DE",
        ".AS",
        ".SW",
        ".ST",
        ".HE",
        ".LS",
        ".OL",
        ".AT",
    ):
        if s.endswith(sfx):
            return "EU"
    for sfx in (".T", ".HK", ".SI", ".KS", ".NS", ".AX", ".TW", ".SS", ".SZ"):
        if s.endswith(sfx):
            return "ASIA"
    if s.endswith((".BA", ".JO", ".SA", ".BK", ".JK", ".SN")):
        return "EMERGING"
    return "US"


def esc(val: str) -> str:
    return html_mod.escape(str(val))


def fmt_money(val: float, sign: bool = False) -> str:
    p = "+" if sign and val > 0 else ""
    return f"{p}${val:,.2f}"


def fmt_pct(val: float, sign: bool = False) -> str:
    p = "+" if sign and val > 0 else ""
    return f"{p}{val:.2f}%"


def fmt_price(val: float) -> str:
    if abs(val) < 1:
        return f"${val:.4f}"
    if abs(val) < 100:
        return f"${val:.2f}"
    return f"${val:,.2f}"


def fmt_shares(val: float) -> str:
    return str(int(val)) if val == int(val) else f"{val:.4f}"


def fmt_time(ts: str) -> str:
    if not ts:
        return "-"
    try:
        return datetime.fromisoformat(ts).strftime("%b %d %H:%M")
    except (ValueError, TypeError):
        return ts[:16]


def fmt_duration(entry: str, exit_str: str = "") -> str:
    if not entry:
        return "-"
    try:
        e = datetime.fromisoformat(entry)
        x = datetime.fromisoformat(exit_str) if exit_str else datetime.now()
        h = (x - e).total_seconds() / 3600
        if h < 1:
            return f"{int((x - e).total_seconds() / 60)}m"
        return f"{h:.1f}h" if h < 24 else f"{h / 24:.1f}d"
    except (ValueError, TypeError):
        return "-"


def pnl_cls(val: float) -> str:
    return "positive" if val > 0 else ("negative" if val < 0 else "neutral")


def hex_rgb(h: str) -> str:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    try:
        return f"{int(h[0:2], 16)},{int(h[2:4], 16)},{int(h[4:6], 16)}"
    except (ValueError, IndexError):
        return "136,136,136"


def _n(val, default=0):
    """Coalesce None to default (dict.get returns None for null JSON values)."""
    return default if val is None else val


def calc_heat(positions: list, equity: float) -> float:
    if equity <= 0:
        return 0.0
    risk = sum(
        abs(_n(p.get("entry_price"), 0) - _n(p.get("stop_loss"), 0))
        * abs(_n(p.get("shares"), 0))
        * _n(p.get("multiplier"), 1.0)
        for p in positions
    )
    return (risk / equity) * 100


def pos_progress(pos: dict) -> float:
    entry = _n(pos.get("entry_price"), 0)
    stop = _n(pos.get("stop_loss"), 0)
    target = _n(pos.get("target"), 0)
    curr = _n(pos.get("current_price"), entry)
    d = _n(pos.get("direction"), "long")
    rng = (target - stop) if d == "long" else (stop - target)
    if rng <= 0:
        return 50.0
    raw = ((curr - stop) / rng * 100) if d == "long" else ((stop - curr) / rng * 100)
    return max(0, min(100, raw))


def _calc_sharpe(trades: list) -> float:
    """Annualized Sharpe ratio — delegates to canonical calc_sharpe_ratio."""
    try:
        from src.utils.trade_stats import calc_sharpe_ratio

        return calc_sharpe_ratio(trades)
    except ImportError:
        # Fallback if src not on path
        returns = [_n(t.get("pnl_pct"), 0) for t in trades]
        if len(returns) < 2:
            return 0.0
        mean_r = sum(returns) / len(returns)
        var_r = sum((r - mean_r) ** 2 for r in returns) / (len(returns) - 1)
        std_r = var_r**0.5
        return mean_r / std_r if std_r > 0 else 0.0


def _calc_trade_stats(trades: list) -> dict:
    """Calculate avg win, avg loss, best, worst, avg duration from trades."""
    pnls = [_n(t.get("pnl"), 0) for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    durations = []
    for t in trades:
        et, xt = t.get("entry_time", ""), t.get("exit_time", "")
        if et and xt:
            try:
                durations.append(
                    (
                        datetime.fromisoformat(xt) - datetime.fromisoformat(et)
                    ).total_seconds()
                    / 3600
                )
            except (ValueError, TypeError):
                pass
    avg_dur = sum(durations) / len(durations) if durations else 0
    if avg_dur < 1:
        dur_str = f"{int(avg_dur * 60)}m"
    elif avg_dur < 24:
        dur_str = f"{avg_dur:.1f}h"
    else:
        dur_str = f"{avg_dur / 24:.1f}d"
    return {
        "avg_win": sum(wins) / len(wins) if wins else 0,
        "avg_loss": sum(losses) / len(losses) if losses else 0,
        "best": max(pnls) if pnls else 0,
        "worst": min(pnls) if pnls else 0,
        "avg_dur": dur_str,
    }


# ── Live price helpers ───────────────────────────────────────────────────


def _calc_position_value(positions: list) -> float:
    """Sum position values (margin-aware).

    For margin instruments (margin_cost > 0, per-contract):
      value = (margin_cost * shares) + unrealized_P&L
    For stocks/crypto (margin_cost == 0):
      long:  shares * current_price * multiplier
      short: shares * (2 * entry_price - current_price) * multiplier

    Same formula as portfolio.get_equity() and ib_live/helpers.recalculate_equity().
    """
    value = 0.0
    for p in positions:
        margin = _n(p.get("margin_cost"), 0)
        entry = _n(p.get("entry_price"), 0)
        current = _n(p.get("current_price"), entry)
        shares = _n(p.get("shares"), 0)
        mult = _n(p.get("multiplier"), 1)
        direction = p.get("direction", "long")
        if margin > 0:
            pnl = (
                ((entry - current) if direction == "short" else (current - entry))
                * shares
                * mult
            )
            value += margin * shares + pnl
        elif direction == "long":
            value += shares * current * mult
        else:
            value += shares * (2 * entry - current) * mult
    return value


def _refresh_live_prices(portfolios: dict, ib_positions: list) -> None:
    """Fetch live Yahoo prices and update current_price in all position dicts.

    Also recalculates paper portfolio equity so dashboard stays fresh
    between daemon scan cycles (matches Telegram /status behavior).
    """
    syms: set[str] = set()
    for pdata in portfolios.values():
        if isinstance(pdata, dict):
            for pos in pdata.get("position_details", []):
                s = pos.get("symbol", "")
                if s:
                    syms.add(s)
    for pos in ib_positions:
        s = pos.get("symbol", "")
        if s:
            syms.add(s)

    if not syms:
        return

    try:
        from src.utils.currency import get_price_in_usd
        from src.utils.price_fetcher import fetch_live_prices

        raw = fetch_live_prices(list(syms))
        live = {s: get_price_in_usd(p, s) for s, p in raw.items()}
    except Exception as e:
        logging.getLogger(__name__).warning(
            "Live price refresh failed: %s", e, exc_info=True
        )
        return  # Fall back to stored current_price

    if not live:
        return

    # Update current_price in all position dicts
    for pdata in portfolios.values():
        if isinstance(pdata, dict):
            for pos in pdata.get("position_details", []):
                s = pos.get("symbol", "")
                if s in live:
                    pos["current_price"] = live[s]
    for pos in ib_positions:
        s = pos.get("symbol", "")
        if s in live:
            pos["current_price"] = live[s]

    # Recalculate paper portfolio equity with live prices
    for pdata in portfolios.values():
        if not isinstance(pdata, dict):
            continue
        positions = pdata.get("position_details", [])
        if not positions:
            continue
        cash = pdata.get("cash", 10000)
        initial = pdata.get("initial_capital", 10000)
        pdata["equity"] = cash + _calc_position_value(positions)
        pdata["total_pnl"] = pdata["equity"] - initial
        pdata["pnl_pct"] = (pdata["total_pnl"] / initial) * 100 if initial else 0


# ── Collect all data ─────────────────────────────────────────────────────


def collect_data() -> dict:
    """Read all JSON files and aggregate into a single dict for the template."""
    state = load_json(STATE_FILE)
    signals = load_json(SIGNALS_FILE)
    ib_state = load_json(IB_STATE_FILE)

    portfolios = state.get("portfolios", state)
    metadata = state.get("metadata", {})

    # Extract IB positions first, then refresh ALL prices before equity calc.
    # Include CLOSING positions in equity (close order submitted but not
    # filled — cash hasn't been returned yet, matching the canonical
    # recalculate_equity() in ib_live/helpers.py).
    ib_positions: list[dict] = []
    ib_trades: list[dict] = []
    if ib_state and ib_state.get("positions"):
        ib_trades = ib_state.get("trades", [])
        for sym, bridge in ib_state.get("positions", {}).items():
            orders = bridge.get("orders", {})
            order_state = orders.get("state", "UNKNOWN")
            if order_state in ("CLOSED", "CANCELLED"):
                continue
            pos = bridge.get("position", {})
            pos["symbol"] = sym
            pos["ib_state"] = order_state
            ib_positions.append(pos)

    # Fetch live Yahoo prices for ALL open positions (paper + IB).
    # Updates current_price in-place and recalculates paper equity.
    _refresh_live_prices(portfolios, ib_positions)

    # Add IB Live as a portfolio (uses live-refreshed current_price)
    # Always show IB row when state file exists (even after reset with 0 positions)
    if ib_state:
        ib_initial = ib_state.get("initial_capital", 10000)
        ib_cash = ib_state.get("cash", 0)
        ib_pos_value = _calc_position_value(ib_positions)
        ib_equity = ib_cash + ib_pos_value
        ib_pnl = ib_equity - ib_initial
        ib_wins = sum(1 for t in ib_trades if t.get("pnl", 0) > 0)
        ib_losses = sum(1 for t in ib_trades if t.get("pnl", 0) <= 0)
        ib_wr = (
            (ib_wins / (ib_wins + ib_losses) * 100) if (ib_wins + ib_losses) > 0 else 0
        )

        portfolios["ib_live"] = {
            "name": f"IB LIVE ({ib_state.get('portfolio', 'CARVER')})",
            "initial_capital": float(ib_initial),
            "equity": ib_equity,
            "cash": ib_cash,
            "total_pnl": ib_pnl,
            "pnl_pct": (ib_pnl / ib_initial) * 100 if ib_initial else 0,
            "total_trades": len(ib_trades),
            "wins": ib_wins,
            "losses": ib_losses,
            "win_rate": ib_wr,
            "max_drawdown": 0.0,
            "total_commissions": ib_state.get("total_commissions", 0),
            "open_positions": len(ib_positions),
            "consecutive_losses": ib_state.get("consecutive_losses", 0),
            "cooling_until": None,
            "loss_times": [],
            "peak_equity": ib_state.get("peak_equity", ib_equity),
            "day_start_equity": ib_state.get("day_start_equity", ib_initial),
            "day_start_date": ib_state.get("day_start_date", ""),
            "position_details": ib_positions,
            "trades_history": ib_trades,
        }

    # Aggregate
    all_positions = []
    all_trades = []
    for pname, pdata in portfolios.items():
        if not isinstance(pdata, dict):
            continue
        color = PORTFOLIO_COLORS.get(pname, "#888")
        short = PORTFOLIO_SHORT.get(pname, pname[:3].upper())
        for pos in pdata.get("position_details", []):
            pos["_pf"] = pname
            pos["_pf_short"] = short
            pos["_pf_color"] = color
            # Compute live P&L from refreshed current_price (IB positions
            # store pnl=None in state, so we always recompute here).
            entry_p = _n(pos.get("entry_price"), 0)
            current_p = _n(pos.get("current_price"), 0)
            p_shares = _n(pos.get("shares"), 0)
            p_mult = _n(pos.get("multiplier"), 1)
            if pos.get("direction", "long") == "long":
                computed_pnl = round((current_p - entry_p) * p_shares * p_mult, 2)
            else:
                computed_pnl = round((entry_p - current_p) * p_shares * p_mult, 2)
            pos["_pf_pnl"] = computed_pnl
            pos["pnl"] = computed_pnl
            cost = entry_p * p_shares * p_mult if entry_p else 0
            pos["pnl_pct"] = round((computed_pnl / cost) * 100, 2) if cost else 0
            pos["_region"] = classify_symbol(pos.get("symbol", ""))
            all_positions.append(pos)
        for trade in pdata.get("trades_history", []):
            trade["_pf"] = pname
            trade["_pf_short"] = short
            trade["_pf_color"] = color
            trade["_region"] = classify_symbol(trade.get("symbol", ""))
            all_trades.append(trade)

    all_positions.sort(key=lambda p: p.get("entry_time", ""), reverse=True)
    all_trades.sort(key=lambda t: t.get("exit_time", ""), reverse=True)

    # OHLCV for unique open position symbols (parallel fetch)
    unique_syms = list({p.get("symbol", "") for p in all_positions if p.get("symbol")})
    ohlcv_data = {}
    if unique_syms:
        with ThreadPoolExecutor(max_workers=min(4, len(unique_syms))) as pool:
            results = list(pool.map(_fetch_ohlcv, unique_syms))
        for sym, candles in zip(unique_syms, results, strict=True):
            if candles:
                ohlcv_data[sym] = candles

    return {
        "portfolios": portfolios,
        "metadata": metadata,
        "signals": signals,
        "all_positions": all_positions,
        "all_trades": all_trades,
        "ohlcv": ohlcv_data,
        "now": datetime.now(),
    }


# ── HTML Builder ─────────────────────────────────────────────────────────


def build_html(d: dict) -> str:
    parts = [
        _css(d["now"]),
        _header(d),
        '<div id="dash-content">',
        _portfolio_cards(d["portfolios"]),
        _equity_curve_section(d["portfolios"]),
        _candlestick_section(d),
        _positions_table(d["all_positions"]),
        _trades_table(d["all_trades"]),
        _signals_table(d),
        _risk_section(d["portfolios"]),
        _heatmap_section(d["all_trades"]),
        _analytics_section(d["portfolios"], d["all_trades"]),
        "</div>",
        _footer(d["now"]),
        _scripts(d),
        "</body></html>",
    ]
    return "\n".join(parts)


def _css(now: datetime) -> str:
    css = _read_static("style.css")
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head><meta charset="UTF-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1.0">\n'
        f'<title>Trading Dashboard \u2014 {now.strftime("%Y-%m-%d %H:%M")}</title>\n'
        '<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.4/dist/chart.umd.min.js"></script>\n'
        '<script src="https://unpkg.com/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"></script>\n'
        "<style>\n" + css + "\n</style></head><body>"
    )


def _header(d: dict) -> str:
    now = d["now"]
    meta = d["metadata"]
    sig = d["signals"]
    regime = meta.get("current_regime", sig.get("regime", "UNKNOWN"))
    crypto_r = meta.get("crypto_regime", sig.get("crypto_regime", "-"))
    vix = meta.get("current_vix", sig.get("vix", 0))
    ts = now.strftime("%Y-%m-%d %H:%M:%S")

    regime_cls = (
        "bg-bull"
        if "BULL" in regime
        else ("bg-bear" if "BEAR" in regime else "bg-side")
    )
    crypto_cls = (
        "bg-bull"
        if "BULL" in str(crypto_r)
        else ("bg-bear" if "BEAR" in str(crypto_r) else "bg-side")
    )
    vix_cls = "low" if vix < 15 else ("high" if vix > 25 else "normal")

    return f"""<div class="hdr"><div><h1><span class="logo">TRADEBOT</span> Dashboard</h1>
<div class="sub">Live — {ts} &middot; {_VERSION} &middot; Auto-refresh 60s</div></div>
<div class="right"><span class="badge {regime_cls}">Market: {regime.replace("_", " ").title()}</span>
<span class="badge {crypto_cls}">Crypto: {crypto_r}</span>
<span class="badge bg-vix {vix_cls}">VIX {vix:.1f}</span>
<div class="refresh-wrap"><span class="badge bg-active"><span class="pulse">&#9679;</span> Live</span>
<span class="badge refresh-cd" id="refresh-cd" title="Auto-refresh countdown">60s</span>
<button class="refresh-btn" id="refresh-btn" onclick="toggleRefresh()" title="Pause/Resume auto-refresh">&#10074;&#10074;</button>
<button class="refresh-btn" id="refresh-manual" onclick="refreshNow()" title="Refresh now">&#8635;</button></div></div></div>
<nav class="nav"><a href="#overview" class="active">Portfolios</a><a href="#equity">Equity</a><a href="#charts">Charts</a>
<a href="#positions">Positions</a><a href="#trades">Trades</a><a href="#signals">Signals</a>
<a href="#risk">Risk</a><a href="#heatmap">Heatmap</a><a href="#analytics">Analytics</a></nav>"""


def _portfolio_cards(portfolios: dict) -> str:
    order = ["conservative", "hybrid", "smart", "carver", "max", "ib_live"]
    best_pnl = max(
        (
            portfolios.get(n, {}).get("total_pnl", -9e9)
            for n in order
            if isinstance(portfolios.get(n), dict)
        ),
        default=0,
    )
    cards = []
    for pname in order:
        pd = portfolios.get(pname)
        if not isinstance(pd, dict):
            continue
        c = PORTFOLIO_COLORS.get(pname, "#888")
        short = PORTFOLIO_SHORT.get(pname, pname[:3].upper())
        eq = pd.get("equity", 10000)
        pnl = pd.get("total_pnl", 0)
        pnl_p = pd.get("pnl_pct", 0)
        wr = pd.get("win_rate", 0)
        dd = pd.get("max_drawdown", 0)
        w = pd.get("wins", 0)
        lo = pd.get("losses", 0)
        nop = pd.get("open_positions", 0)
        comm = pd.get("total_commissions", 0)
        heat = calc_heat(pd.get("position_details", []), eq)
        nm = pd.get("name", pname.title())
        lead = (
            '<span class="leader">LEADER</span>' if pnl == best_pnl and pnl > 0 else ""
        )
        trades = pd.get("trades_history", [])
        sharpe = _calc_sharpe(trades)
        ts = _calc_trade_stats(trades)
        cards.append(f"""<div class="pf-card"><div class="acc" style="background:{c}"></div>{lead}
<div class="nm" style="color:{c}">{short} — {esc(nm)}</div>
<div class="eq">{fmt_money(eq)}</div><div class="pl {pnl_cls(pnl)}">{fmt_money(pnl, True)} ({fmt_pct(pnl_p, True)})</div>
<div class="mets"><div class="met"><span>Win/Loss</span><span>{w}W / {lo}L</span></div>
<div class="met"><span>Win Rate</span><span>{wr:.1f}%</span></div>
<div class="met"><span>Open</span><span>{nop}</span></div>
<div class="met"><span>Max DD</span><span class="negative">{dd:.2f}%</span></div>
<div class="met"><span>Heat</span><span class="{"negative" if heat > 4 else "positive"}">{heat:.1f}%</span></div>
<div class="met"><span>Sharpe</span><span class="{pnl_cls(sharpe)}">{sharpe:.2f}</span></div></div>
<div class="mets3"><div class="met"><span>Avg Win</span><span class="positive">{fmt_money(ts["avg_win"])}</span></div>
<div class="met"><span>Avg Loss</span><span class="negative">{fmt_money(ts["avg_loss"])}</span></div>
<div class="met"><span>Avg Duration</span><span class="muted">{ts["avg_dur"]}</span></div>
<div class="met"><span>Best Trade</span><span class="positive">{fmt_money(ts["best"], True)}</span></div>
<div class="met"><span>Worst Trade</span><span class="negative">{fmt_money(ts["worst"], True)}</span></div>
<div class="met"><span>Commissions</span><span class="muted">{fmt_money(comm)}</span></div></div></div>""")
    return f"""<div class="container"><div class="section" id="overview"><div class="section-hdr">
<h2>Portfolio Performance</h2></div><div class="pf-grid">{"".join(cards)}</div></div>"""


def _equity_curve_section(portfolios: dict) -> str:
    """Equity curve line chart reconstructed from closed trade history.

    Each portfolio starts at its initial_capital, then accumulates NET
    P&L (gross pnl - entry_commission - exit_commission) per closed trade.
    Today's live equity (including unrealized P&L) is appended as the
    final point so the curve matches the portfolio card display.
    """
    order = ["conservative", "hybrid", "smart", "carver", "max", "ib_live"]
    # Collect all exit dates across portfolios for a common x-axis
    all_dates: set[str] = set()
    pf_trades: dict[str, list] = {}
    pf_initials: dict[str, float] = {}
    today_str = datetime.now().strftime("%Y-%m-%d")
    for pname in order:
        pd = portfolios.get(pname)
        if not isinstance(pd, dict):
            continue
        trades = sorted(
            pd.get("trades_history", []), key=lambda t: t.get("exit_time", "")
        )
        initial = pd.get("initial_capital", 10000)
        eq_now = pd.get("equity", initial)
        if not trades and abs(eq_now - initial) < 0.01:
            continue  # Truly empty portfolio (no trades, default equity)
        pf_trades[pname] = trades
        pf_initials[pname] = initial
        for t in trades:
            xt = t.get("exit_time", "")[:10]
            if xt:
                all_dates.add(xt)
        # Always include today for the live equity endpoint
        all_dates.add(today_str)

    if not all_dates:
        return ""

    sorted_dates = sorted(all_dates)
    datasets = []
    for pname, trades in pf_trades.items():
        color = PORTFOLIO_COLORS.get(pname, "#888")
        short = PORTFOLIO_SHORT.get(pname, pname[:3].upper())
        initial = pf_initials.get(pname, 10000.0)
        eq = initial
        eq_by_date: dict[str, float] = {}
        for t in trades:
            # NET P&L: gross pnl minus both commissions (pnl field is GROSS)
            gross_pnl = _n(t.get("pnl"), 0)
            entry_comm = _n(t.get("entry_commission"), 0)
            exit_comm = _n(t.get("exit_commission"), 0)
            eq += gross_pnl - entry_comm - exit_comm
            d = t.get("exit_time", "")[:10]
            if d:
                eq_by_date[d] = round(eq, 2)
        # Final point: use live equity (includes unrealized P&L from open
        # positions) so the curve endpoint matches the portfolio card.
        pdata = portfolios.get(pname, {})
        eq_by_date[today_str] = round(pdata.get("equity", eq), 2)
        data = []
        last_eq = initial
        for d in sorted_dates:
            if d in eq_by_date:
                last_eq = eq_by_date[d]
            data.append(last_eq)
        datasets.append(
            {
                "label": short,
                "data": data,
                "borderColor": color,
                "fill": False,
                "tension": 0.3,
                "pointRadius": 1,
                "borderWidth": 2,
            }
        )

    return f"""<div class="section" id="equity"><div class="section-hdr">
<h2>Equity Curves <span class="cnt">{len(datasets)} portfolios</span></h2></div>
<div class="cc"><div class="eq-chart"><canvas id="ch-equity"></canvas></div></div>
<script>
setTimeout(function(){{
const _cv=document.getElementById('ch-equity');if(_cv){{const _ex=Chart.getChart(_cv);if(_ex)_ex.destroy();
new Chart(_cv,{{type:'line',
data:{{labels:{json.dumps(sorted_dates)},datasets:{json.dumps(datasets)}}},
options:{{responsive:true,maintainAspectRatio:false,
plugins:{{legend:{{position:'top',labels:{{boxWidth:10,padding:12,font:{{size:11}}}}}}}},
scales:{{y:{{grid:{{color:'#21262d'}},ticks:{{callback:v=>'$'+v.toLocaleString()}}}},
x:{{grid:{{display:false}},ticks:{{maxTicksLimit:12,font:{{size:9}}}}}}}},
interaction:{{intersect:false,mode:'index'}}}}}});}}}},20);
</script></div>"""


def _candlestick_section(d: dict) -> str:
    """Candlestick charts for each unique open position symbol."""
    ohlcv = d.get("ohlcv", {})
    positions = d["all_positions"]
    if not positions:
        return ""

    # Group positions by symbol to show entry/TP/SL for each portfolio
    sym_map: dict[str, list] = {}
    for p in positions:
        sym = p.get("symbol", "")
        if sym:
            sym_map.setdefault(sym, []).append(p)

    cards = []
    for sym, pos_list in sym_map.items():
        candles = ohlcv.get(sym, [])
        if not candles:
            continue

        # FX ratio: convert native-currency OHLCV candles → USD for chart display
        # Position prices are already stored in USD
        latest_native = candles[-1]["close"] if candles else 0
        first_current_usd = _n(pos_list[0].get("current_price"), 0)
        fx_native = (
            (latest_native / first_current_usd) if first_current_usd > 0 else 1.0
        )
        # Convert candles from native currency to USD
        if fx_native != 1.0 and fx_native > 0:
            candles = [
                {
                    "time": cd["time"],
                    "open": round(cd["open"] / fx_native, 6),
                    "high": round(cd["high"] / fx_native, 6),
                    "low": round(cd["low"] / fx_native, 6),
                    "close": round(cd["close"] / fx_native, 6),
                }
                for cd in candles
            ]

        # Gather entry/stop/target lines from all portfolios holding this symbol
        markers = []
        for p in pos_list:
            pf_short = p.get("_pf_short", "?")
            pf_color = p.get("_pf_color", "#888")
            pf_pnl = p.get("_pf_pnl", 0)
            # Convert entry timestamp for vertical entry markers
            entry_ts = 0
            et = p.get("entry_time", "")
            if et:
                try:
                    entry_ts = int(datetime.fromisoformat(et).timestamp()) + _TZ_OFFSET
                except (ValueError, TypeError):
                    pass
            markers.append(
                {
                    "pf": pf_short,
                    "color": pf_color,
                    "pnl": pf_pnl,
                    "entry": round(_n(p.get("entry_price"), 0), 6),
                    "stop": round(_n(p.get("stop_loss"), 0), 6),
                    "target": round(_n(p.get("target"), 0), 6),
                    "trailing": round(_n(p.get("trailing_stop"), 0), 6),
                    "direction": _n(p.get("direction"), "long"),
                    "pnl_pct": _n(p.get("pnl_pct"), 0),
                    "atr": round(_n(p.get("atr"), 0), 6),
                    "shares": _n(p.get("shares"), 0),
                    "entry_ts": entry_ts,
                    "entry_usd": round(_n(p.get("entry_price"), 0), 4),
                }
            )

        first = pos_list[0]
        region = first.get("_region", "")
        direction = first.get("direction", "long")
        dir_arrow = "&#9650;" if direction == "long" else "&#9660;"
        pnl_pct = first.get("pnl_pct", 0)

        # Use _ only (no -) so togglePf_<id> is a valid JS identifier
        chart_id = f"chart_{sym.replace('-', '_').replace('.', '_')}"
        # Build portfolio selector buttons
        pf_btns = ""
        for m in markers:
            pnl = m["pnl"]
            pnl_sign = "pos" if pnl >= 0 else "neg"
            pnl_str = f"+${pnl:,.0f}" if pnl >= 0 else f"-${abs(pnl):,.0f}"
            pf_btns += (
                f'<span class="pf-btn" data-pf="{m["pf"]}" '
                f'style="color:{m["color"]};border-color:{m["color"]}" '
                f"onclick=\"togglePf_{chart_id}(this,'{m['pf']}')\">"
                f'<span>{m["pf"]}</span>'
                f'<span class="pf-pnl {pnl_sign}">{pnl_str}</span>'
                f"</span>"
            )
        cards.append(f"""<div class="candle-card">
<h3><span><span class="sym">{esc(_sym_display(sym))}</span> <span class="rgn-tag">{region}</span> <span style="color:var(--t3);font-size:.72rem;font-weight:400">{_OHLCV_INTERVAL}</span>
<span class="db {direction}">{dir_arrow}</span></span>
<span class="info {pnl_cls(pnl_pct)}">{fmt_pct(pnl_pct, True)}</span></h3>
<div class="pf-selector">{pf_btns}</div>
<div style="position:relative"><div class="candle-chart" id="{chart_id}"></div>
<div class="chart-tooltip" id="tt_{chart_id}"></div></div>
<script>
(function(){{
const c=document.getElementById('{chart_id}');
const tt=document.getElementById('tt_{chart_id}');
const chart=LightweightCharts.createChart(c,{{
width:c.offsetWidth,height:300,
layout:{{background:{{color:'#161b22'}},textColor:'#8b949e'}},
grid:{{vertLines:{{color:'#21262d'}},horzLines:{{color:'#21262d'}}}},
crosshair:{{mode:0}},
timeScale:{{timeVisible:true,secondsVisible:false,rightOffset:2}},
}});
let _cd={json.dumps(candles)};
const allMarkers={json.dumps(markers)};
function dimC(h,a){{h=h.replace('#','');if(h.length===3)h=h[0]+h[0]+h[1]+h[1]+h[2]+h[2];return'rgba('+parseInt(h.slice(0,2),16)+','+parseInt(h.slice(2,4),16)+','+parseInt(h.slice(4,6),16)+','+a+')'}}
/* bg: invisible line series for entry/stop/target price lines (Y-axis auto-fits to candles only) */
const bg=chart.addLineSeries({{color:'transparent',lineWidth:0,crosshairMarkerVisible:false,lastValueVisible:false,priceLineVisible:false}});
if(_cd.length>1)bg.setData([{{time:_cd[0].time,value:_cd[0].close}},{{time:_cd[_cd.length-1].time,value:_cd[_cd.length-1].close}}]);
const cs=chart.addCandlestickSeries({{
upColor:'#3fb950',downColor:'#f85149',borderUpColor:'#3fb950',borderDownColor:'#f85149',
wickUpColor:'#3fb950',wickDownColor:'#f85149'}});
cs.setData(_cd);
const pfState={{}};
function addLines(m){{
const lines=[];
if(m.entry>0)lines.push(bg.createPriceLine({{price:m.entry,color:dimC(m.color,0.20),lineWidth:1,lineStyle:0,axisLabelVisible:true,title:''}}));
if(m.stop>0)lines.push(bg.createPriceLine({{price:m.stop,color:'rgba(248,81,73,0.15)',lineWidth:1,lineStyle:2,axisLabelVisible:true,title:''}}));
if(m.target>0)lines.push(bg.createPriceLine({{price:m.target,color:'rgba(63,185,80,0.15)',lineWidth:1,lineStyle:2,axisLabelVisible:true,title:''}}));
if(m.trailing>0&&m.trailing!==m.stop)lines.push(bg.createPriceLine({{price:m.trailing,color:'rgba(210,153,34,0.15)',lineWidth:1,lineStyle:1,axisLabelVisible:true,title:''}}));
return lines;}}
allMarkers.forEach(m=>{{pfState[m.pf]={{visible:true,lines:addLines(m),data:m}}}});
/* Entry arrow markers on chart (vertical entry indicator) */
const entryArrows=[];
allMarkers.forEach(m=>{{if(m.entry_ts>0)entryArrows.push({{
time:m.entry_ts,position:m.direction==='long'?'belowBar':'aboveBar',
color:m.color,shape:m.direction==='long'?'arrowUp':'arrowDown',text:m.pf}})}});
entryArrows.sort((a,b)=>a.time-b.time);
if(entryArrows.length>0)cs.setMarkers(entryArrows);
window['togglePf_{chart_id}']=function(btn,pf){{
const s=pfState[pf];if(!s)return;
if(s.visible){{s.lines.forEach(l=>bg.removePriceLine(l));s.lines=[];s.visible=false;btn.classList.add('off')}}
else{{s.lines=addLines(s.data);s.visible=true;btn.classList.remove('off')}}
/* Persist pill state to localStorage */
const hidden=[];for(const[k,v]of Object.entries(pfState)){{if(!v.visible)hidden.push(k)}}
try{{const all=JSON.parse(localStorage.getItem('df_chart_pf')||'{{}}');all['{chart_id}']=hidden;localStorage.setItem('df_chart_pf',JSON.stringify(all))}}catch(e){{}}}};
/* Restore hidden pills from localStorage */
try{{const all=JSON.parse(localStorage.getItem('df_chart_pf')||'{{}}');
const hidden=all['{chart_id}']||[];
hidden.forEach(pf=>{{const s=pfState[pf];if(s&&s.visible){{
s.lines.forEach(l=>bg.removePriceLine(l));s.lines=[];s.visible=false;
const btn=c.parentElement.querySelector('.pf-btn[data-pf="'+pf+'"]');
if(btn)btn.classList.add('off')}}}});
/* Rebuild entry arrows after hiding portfolios */
const ea2=[];allMarkers.forEach(m=>{{if(m.entry_ts>0&&pfState[m.pf]&&pfState[m.pf].visible)ea2.push({{
time:m.entry_ts,position:m.direction==='long'?'belowBar':'aboveBar',
color:m.color,shape:m.direction==='long'?'arrowUp':'arrowDown',text:m.pf}})}});
ea2.sort((a,b)=>a.time-b.time);cs.setMarkers(ea2);
}}catch(e){{}}
chart.subscribeCrosshairMove(function(param){{
if(!param.point){{tt.style.display='none';return}}
const sd=param.seriesData.get(cs);if(!sd){{tt.style.display='none';return}}
const cp=sd.close||sd.value||0;const thr=cp*0.004;let found=null,ltype='';
for(const m of allMarkers){{if(pfState[m.pf]&&!pfState[m.pf].visible)continue;
if(m.entry>0&&Math.abs(cp-m.entry)<thr){{found=m;ltype='Entry';break}}
if(m.stop>0&&Math.abs(cp-m.stop)<thr){{found=m;ltype='Stop Loss';break}}
if(m.target>0&&Math.abs(cp-m.target)<thr){{found=m;ltype='Target';break}}
if(m.trailing>0&&Math.abs(cp-m.trailing)<thr){{found=m;ltype='Trail';break}}}}
if(found){{const pv=ltype==='Entry'?found.entry:ltype==='Stop Loss'?found.stop:ltype==='Target'?found.target:found.trailing;
const dp=found.entry<1?4:2;const dist=found.entry>0?((pv-found.entry)/found.entry*100).toFixed(2):'?';
const atrD=found.atr>0?Math.abs((pv-found.entry)/found.atr).toFixed(1)+'x':'-';
tt.innerHTML='<div class="tt-pf" style="color:'+found.color+'">'+found.pf+' '+found.direction.toUpperCase()+'</div>'+
'<div class="tt-row"><span>'+ltype+'</span><span class="tt-val">$'+found.entry_usd.toFixed(dp)+'</span></div>'+
'<div class="tt-row"><span>From Entry</span><span class="tt-val">'+dist+'%</span></div>'+
'<div class="tt-row"><span>ATR dist</span><span class="tt-val">'+atrD+'</span></div>';
tt.style.display='block';tt.style.left=Math.min(param.point.x+12,c.offsetWidth-160)+'px';tt.style.top=(param.point.y+12)+'px'}}
else{{tt.style.display='none'}}}});
chart.timeScale().fitContent();
new ResizeObserver(()=>chart.applyOptions({{width:c.offsetWidth}})).observe(c);
}})();
</script></div>""")

    if not cards:
        return ""

    return f"""<div class="section" id="charts"><div class="section-hdr">
<h2>Position Charts <span class="cnt">{len(cards)} symbols</span></h2></div>
<div class="candle-grid">{"".join(cards)}</div></div>"""


def _th(
    table_id: str,
    col_idx: int,
    label: str,
    *,
    sortable: bool = True,
    filterable: bool = True,
) -> str:
    """Generate a <th> element with sort-on-click and an optional filter icon."""
    sort_attr = f" onclick=\"S('{table_id}',{col_idx})\"" if sortable else ""
    filter_icon = (
        f'<span class="th-filter" onclick="event.stopPropagation();'
        f"showFilterDropdown('{table_id}',{col_idx},this.parentElement,event)"
        f'">&#9662;</span>'
        if filterable
        else ""
    )
    return f"<th{sort_attr}>{label}{filter_icon}</th>"


def _positions_table(positions: list) -> str:
    if not positions:
        return """<div class="section" id="positions"><div class="section-hdr">
<h2>Open Positions <span class="cnt">0</span></h2></div>
<div class="tw"><p style="padding:20px;text-align:center;color:var(--t3)">No open positions</p></div></div>"""

    rows = []
    for p in positions:
        sym = esc(_n(p.get("symbol"), ""))
        ps = _n(p.get("_pf_short"), "")
        pc = _n(p.get("_pf_color"), "#888")
        rgn = _n(p.get("_region"), "US")
        d = _n(p.get("direction"), "long")
        entry = _n(p.get("entry_price"), 0)
        cur = _n(p.get("current_price"), entry)
        sh = _n(p.get("shares"), 0)
        pnl = _n(p.get("pnl"), 0)
        pp = _n(p.get("pnl_pct"), 0)
        sl = _n(p.get("stop_loss"), 0)
        tr = _n(p.get("trailing_stop"), 0)
        tgt = _n(p.get("target"), 0)
        be = _n(p.get("at_breakeven"), False)
        q = _n(p.get("signal_quality"), "")
        sc = _n(p.get("signal_score"), 0)
        mae = _n(p.get("mae"), 0)
        mfe = _n(p.get("mfe"), 0)
        et = _n(p.get("entry_time"), "")
        partial = _n(p.get("partial_exit_done"), False)
        mult = _n(p.get("multiplier"), 1.0)
        prog = pos_progress(p)
        pc2 = "var(--green)" if pnl >= 0 else "var(--red)"
        da = "&#9650;" if d == "long" else "&#9660;"
        qc = QUALITY_COLORS.get(q, "#888")
        beh = '<span class="be-tag">BE</span>' if be else ""
        parh = '<span class="part-tag">PARTIAL</span>' if partial else ""
        notional = abs(sh * cur * mult)
        dur = fmt_duration(et)
        et_fmt = fmt_time(et)
        # Compute R:R from entry/stop/target
        if q == "IMPORTED" or tgt == 0:
            rr_display = "&mdash;"
        elif d == "long" and entry > sl > 0:
            rr_display = f"{(tgt - entry) / (entry - sl):.2f}"
        elif d == "short" and sl > entry > 0:
            rr_display = f"{(entry - tgt) / (sl - entry):.2f}"
        else:
            rr_display = "&mdash;"
        # Show dashes for zero trail/target (IMPORTED positions)
        sl_display = fmt_price(sl) if sl > 0 else "&mdash;"
        tr_display = fmt_price(tr) if tr > 0 else "&mdash;"
        tgt_display = fmt_price(tgt) if tgt > 0 else "&mdash;"
        mae_display = (
            f"{fmt_money(abs(mae / 100 * entry * sh * mult))} ({abs(mae):.1f}%)"
            if mae != 0
            else "&mdash;"
        )
        mfe_display = (
            f"{fmt_money(abs(mfe / 100 * entry * sh * mult))} ({abs(mfe):.1f}%)"
            if mfe != 0
            else "&mdash;"
        )
        mae_cls = "negative" if mae < 0 else "muted"
        rows.append(f"""<tr><td><span class="ptag" style="background:rgba({hex_rgb(pc)},.12);color:{pc}">{ps}</span></td>
<td><strong>{sym}</strong> <span class="rgn-tag">{rgn}</span></td>
<td><span class="db {d}">{da} {d.upper()}</span></td>
<td class="muted">{et_fmt}</td>
<td>{fmt_price(entry)}</td><td><strong>{fmt_price(cur)}</strong></td>
<td class="{pnl_cls(pnl)}"><strong>{fmt_money(pnl, True)}</strong></td>
<td class="{pnl_cls(pp)}">{fmt_pct(pp, True)}</td><td>{fmt_shares(sh)} {parh}</td>
<td>{fmt_money(notional)}</td>
<td><div class="prog"><div class="prog-fill" style="width:{prog:.0f}%;background:{pc2}"></div></div></td>
<td>{sl_display}</td><td>{tr_display}</td><td>{tgt_display}</td><td>{beh}</td>
<td><span class="qb" style="background:rgba({hex_rgb(qc)},.12);color:{qc}">{q}</span></td>
<td>{abs(sc):.0f}</td><td>{rr_display}</td>
<td class="{mae_cls}">{mae_display}</td>
<td class="positive">{mfe_display}</td><td>{dur}</td></tr>""")

    # Build filter options from the data
    pf_opts = sorted({p.get("_pf_short", "") for p in positions if p.get("_pf_short")})
    rgn_opts = sorted({p.get("_region", "") for p in positions if p.get("_region")})
    pf_sel = "".join(f'<option value="{o}">{o}</option>' for o in pf_opts)
    rgn_sel = "".join(f'<option value="{o}">{o}</option>' for o in rgn_opts)

    return f"""<div class="section" id="positions"><div class="section-hdr">
<h2>Open Positions <span class="cnt">{len(positions)}</span></h2></div>
<div class="filter-row"><select class="filter-sel" onchange="filterTbl('pos-tbl',0,this.value)"><option value="">All Portfolios</option>{pf_sel}</select>
<select class="filter-sel" onchange="filterTbl('pos-tbl',1,this.value)"><option value="">All Regions</option>{rgn_sel}</select>
<select class="filter-sel" onchange="filterTbl('pos-tbl',2,this.value)"><option value="">All Directions</option><option value="LONG">Long</option><option value="SHORT">Short</option></select></div>
<div class="tw" style="max-height:500px;overflow-y:auto"><table id="pos-tbl"><thead><tr>
{_th('pos-tbl',0,'Portfolio')}{_th('pos-tbl',1,'Symbol')}
{_th('pos-tbl',2,'Dir')}{_th('pos-tbl',3,'Entry Date')}
{_th('pos-tbl',4,'Entry',filterable=False)}{_th('pos-tbl',5,'Current',filterable=False)}
{_th('pos-tbl',6,'P&amp;L',filterable=False)}{_th('pos-tbl',7,'P&amp;L%',filterable=False)}
{_th('pos-tbl',8,'Shares',filterable=False)}{_th('pos-tbl',9,'Notional',filterable=False)}
<th>Prog</th>
{_th('pos-tbl',11,'Stop',filterable=False)}{_th('pos-tbl',12,'Trail',filterable=False)}
{_th('pos-tbl',13,'Target',filterable=False)}{_th('pos-tbl',14,'BE')}
{_th('pos-tbl',15,'Quality (entry)')}{_th('pos-tbl',16,'Score (entry)',filterable=False)}
{_th('pos-tbl',17,'R:R',filterable=False)}
{_th('pos-tbl',18,'MAE$',filterable=False)}{_th('pos-tbl',19,'MFE$',filterable=False)}
{_th('pos-tbl',20,'Duration',filterable=False)}</tr></thead>
<tbody>{"".join(rows)}</tbody></table></div></div>"""


def _trades_table(trades: list) -> str:
    if not trades:
        return """<div class="section" id="trades"><div class="section-hdr">
<h2>Trade History <span class="cnt">0</span></h2></div>
<div class="tw"><p style="padding:20px;text-align:center;color:var(--t3)">No closed trades yet</p></div></div>"""

    rows = []
    for t in trades:
        sym = esc(t.get("symbol", ""))
        ps = t.get("_pf_short", "")
        pc = t.get("_pf_color", "#888")
        rgn = t.get("_region", "US")
        d = t.get("direction", "long")
        entry = t.get("entry_price", 0)
        ex = t.get("exit_price", 0)
        sh = t.get("shares", 0)
        pnl = t.get("pnl", 0)
        pp = t.get("pnl_pct", 0)
        rsn = t.get("exit_reason", "")
        et = t.get("entry_time", "")
        xt = t.get("exit_time", "")
        q = t.get("signal_quality", "")
        sc = t.get("signal_score", 0)
        mae = t.get("mae", 0)
        mfe = t.get("mfe", 0)
        isp = t.get("is_partial", False)
        ec = t.get("entry_commission", 0)
        xc = t.get("exit_commission", 0)
        tc = ec + xc
        gross = pnl + tc
        da = "&#9650;" if d == "long" else "&#9660;"
        qc = QUALITY_COLORS.get(q, "#888")
        rc = _exit_reason_color(rsn)
        rd = _clean_exit_reason(rsn).replace("_", " ").title()
        parh = '<span class="part-tag">PARTIAL</span>' if isp else ""
        dur = fmt_duration(et, xt)
        rows.append(f"""<tr><td><span class="ptag" style="background:rgba({hex_rgb(pc)},.12);color:{pc}">{ps}</span></td>
<td><strong>{sym}</strong> <span class="rgn-tag">{rgn}</span> {parh}</td>
<td><span class="db {d}">{da} {d.upper()}</span></td>
<td>{fmt_price(entry)}</td><td>{fmt_price(ex)}</td>
<td class="{pnl_cls(pnl)}"><strong>{fmt_money(pnl, True)}</strong></td>
<td class="{pnl_cls(pp)}">{fmt_pct(pp, True)}</td>
<td>{fmt_money(gross, True)}</td>
<td><span class="exit-tag" style="background:rgba({hex_rgb(rc)},.12);color:{rc}">{rd}</span></td>
<td>{fmt_time(et)}</td><td>{fmt_time(xt)}</td><td>{dur}</td>
<td>{fmt_shares(sh)}</td>
<td><span class="qb" style="background:rgba({hex_rgb(qc)},.12);color:{qc}">{q}</span></td>
<td>{abs(sc):.0f}</td><td class="{"negative" if mae < 0 else "muted"}">{f'{fmt_money(abs(mae / 100 * entry * sh))} ({abs(mae):.1f}%)' if mae else "&mdash;"}</td>
<td class="positive">{f'{fmt_money(abs(mfe / 100 * entry * sh))} ({abs(mfe):.1f}%)' if mfe else "&mdash;"}</td><td class="muted">{fmt_money(tc)}</td></tr>""")

    # Build filter options
    pf_opts = sorted({t.get("_pf_short", "") for t in trades if t.get("_pf_short")})
    rgn_opts = sorted({t.get("_region", "") for t in trades if t.get("_region")})
    rsn_opts = sorted(
        {t.get("exit_reason", "") for t in trades if t.get("exit_reason")}
    )
    pf_sel = "".join(f'<option value="{o}">{o}</option>' for o in pf_opts)
    rgn_sel = "".join(f'<option value="{o}">{o}</option>' for o in rgn_opts)
    rsn_sel = "".join(
        f'<option value="{esc(r)}">{_clean_exit_reason(r).replace("_", " ").title()}</option>'
        for r in rsn_opts
    )

    return f"""<div class="section" id="trades"><div class="section-hdr">
<h2>Trade History <span class="cnt">{len(trades)}</span></h2></div>
<div class="filter-row"><select class="filter-sel" onchange="filterTbl('trd-tbl',0,this.value)"><option value="">All Portfolios</option>{pf_sel}</select>
<select class="filter-sel" onchange="filterTbl('trd-tbl',1,this.value)"><option value="">All Regions</option>{rgn_sel}</select>
<select class="filter-sel" onchange="filterTbl('trd-tbl',2,this.value)"><option value="">All Directions</option><option value="LONG">Long</option><option value="SHORT">Short</option></select>
<select class="filter-sel" onchange="filterTbl('trd-tbl',8,this.value)"><option value="">All Reasons</option>{rsn_sel}</select></div>
<div class="tw" style="max-height:500px;overflow-y:auto"><table id="trd-tbl"><thead><tr>
{_th('trd-tbl',0,'Portfolio')}{_th('trd-tbl',1,'Symbol')}
{_th('trd-tbl',2,'Dir')}{_th('trd-tbl',3,'Entry',filterable=False)}
{_th('trd-tbl',4,'Exit',filterable=False)}{_th('trd-tbl',5,'Net P&amp;L',filterable=False)}
{_th('trd-tbl',6,'P&amp;L%',filterable=False)}{_th('trd-tbl',7,'Gross',filterable=False)}
{_th('trd-tbl',8,'Reason')}{_th('trd-tbl',9,'Entry Date',filterable=False)}
{_th('trd-tbl',10,'Exit Date',filterable=False)}{_th('trd-tbl',11,'Duration',filterable=False)}
{_th('trd-tbl',12,'Shares',filterable=False)}{_th('trd-tbl',13,'Quality')}
{_th('trd-tbl',14,'Score',filterable=False)}{_th('trd-tbl',15,'MAE$',filterable=False)}
{_th('trd-tbl',16,'MFE$',filterable=False)}{_th('trd-tbl',17,'Comms',filterable=False)}
</tr></thead><tbody>{"".join(rows)}</tbody></table></div></div>"""


def _signals_table(d: dict) -> str:
    signals = d.get("signals", {})
    sigs = signals.get("signals", [])
    ts = signals.get("timestamp", "")
    scanned = signals.get("total_scanned", 0)
    if not sigs:
        return """<div class="section" id="signals"><div class="section-hdr">
<h2>Signal Scanner <span class="cnt">0</span></h2></div>
<div class="tw"><p style="padding:20px;text-align:center;color:var(--t3)">No signals</p></div></div>"""

    # 1.5: Cross-reference with open positions — held symbols first
    open_syms = {p.get("symbol", "") for p in d.get("all_positions", [])}
    held_sigs = [s for s in sigs if s.get("symbol", "") in open_syms]
    other_sigs = [s for s in sigs if s.get("symbol", "") not in open_syms]
    ordered_sigs = held_sigs + other_sigs

    rows = []
    separator_added = False
    for s in ordered_sigs:
        sym_raw = s.get("symbol", "")
        sym = esc(sym_raw)
        is_held = sym_raw in open_syms
        sc = s.get("score", 0)
        d_dir = s.get("direction", "NEUTRAL")
        q = s.get("entry_quality", "")
        rr = s.get("risk_reward", 0)
        ep = s.get("entry_price", 0)
        er = s.get("efficiency_ratio", 0)
        fl = s.get("portfolio_flags", "-----")
        rok = s.get("regime_ok", False)
        srok = s.get("sector_regime_ok", False)
        mok = s.get("momentum_ok", False)
        mbc = s.get("momentum_bars_count", 0)
        vm = s.get("volume_mult")
        rgn = classify_symbol(sym_raw)
        qc = QUALITY_COLORS.get(q, "#888")
        ds = d_dir.replace("STRONG_", "S.")
        dc = "long" if "LONG" in d_dir else ("short" if "SHORT" in d_dir else "neutral")
        fh = ""
        for ch in fl[:5]:
            cls = "h" if ch in "chskm" else ("p" if ch == "." else "b")
            fh += f'<span class="fl {cls}">{ch}</span>'
        vs = f"{vm:.1f}x" if vm is not None else "-"
        # 1.6: Momentum as arrow + bar count
        if mok and mbc > 0:
            up_arrow = "&#9650;"
            mom_html = f'<span class="positive">{up_arrow}{mbc}</span>'
        elif mbc > 0:
            mom_html = f'<span class="muted">{mbc}</span>'
        else:
            mom_html = '<span class="negative">-</span>'
        # 1.5: Visual separator between held and non-held signals
        sep = ""
        if held_sigs and not separator_added and not is_held:
            sep = '<tr><td colspan="11" style="border-bottom:2px solid var(--cyan);padding:0"></td></tr>'
            separator_added = True
        held_tag = ' <span class="be-tag">OPEN</span>' if is_held else ""
        rok_str = "Yes" if rok else "No"
        rows.append(f"""{sep}<tr data-rgn="{rgn}" data-q="{q}" data-rok="{rok_str}"><td><strong>{sym}</strong> <span class="rgn-tag">{rgn}</span>{held_tag}</td>
<td><span class="db {dc}">{ds}</span></td>
<td><span class="qb" style="background:rgba({hex_rgb(qc)},.12);color:{qc}">{q}</span></td>
<td class="{pnl_cls(sc)}">{abs(sc):.0f}</td><td>{rr:.2f}</td>
<td>{fmt_price(ep)}</td><td>{er:.3f}</td><td>{vs}</td>
<td>{'<span class="positive">Yes</span>' if rok else '<span class="negative">No</span>'}</td>
<td>{'<span class="positive">Yes</span>' if srok else '<span class="negative">No</span>'}</td>
<td>{mom_html}</td>
<td>{fh}</td></tr>""")

    # Build filter options from signal data
    rgn_opts = sorted({classify_symbol(s.get("symbol", "")) for s in sigs})
    q_opts = sorted(
        {s.get("entry_quality", "") for s in sigs if s.get("entry_quality")}
    )
    rgn_sel = "".join(f'<option value="{o}">{o}</option>' for o in rgn_opts)
    q_sel = "".join(f'<option value="{o}">{o}</option>' for o in q_opts)

    return f"""<div class="section" id="signals"><div class="section-hdr">
<h2>Signal Scanner <span class="cnt">{len(sigs)} / {scanned}</span></h2>
<span style="color:var(--t3);font-size:.78rem">{fmt_time(ts)}</span></div>
<div class="filter-row"><select class="filter-sel" onchange="filterSig('sig-tbl','data-rgn',this.value)"><option value="">All Markets</option>{rgn_sel}</select>
<select class="filter-sel" onchange="filterSig('sig-tbl','data-q',this.value)"><option value="">All Qualities</option>{q_sel}</select>
<select class="filter-sel" onchange="filterSig('sig-tbl','data-rok',this.value)"><option value="">All Regimes</option><option value="Yes">Regime OK</option><option value="No">Regime Fail</option></select></div>
<div class="tw" style="max-height:500px;overflow-y:auto"><table id="sig-tbl"><thead><tr>
{_th('sig-tbl',0,'Symbol')}{_th('sig-tbl',1,'Dir')}
{_th('sig-tbl',2,'Quality')}{_th('sig-tbl',3,'Score',filterable=False)}
{_th('sig-tbl',4,'R:R',filterable=False)}{_th('sig-tbl',5,'Entry',filterable=False)}
{_th('sig-tbl',6,'ER',filterable=False)}{_th('sig-tbl',7,'Vol',filterable=False)}
{_th('sig-tbl',8,'Regime')}{_th('sig-tbl',9,'Sector')}
{_th('sig-tbl',10,'Mom',filterable=False)}<th>C H S K M</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></div>"""


def _heatmap_section(all_trades: list) -> str:
    """GitHub contributions-style daily P&L heatmap."""
    daily_pnl: dict[str, float] = {}
    for t in all_trades:
        xt = t.get("exit_time", "")
        if not xt:
            continue
        try:
            d = datetime.fromisoformat(xt).strftime("%Y-%m-%d")
            daily_pnl[d] = daily_pnl.get(d, 0) + _n(t.get("pnl"), 0)
        except (ValueError, TypeError):
            pass

    if not daily_pnl:
        return ""

    today = datetime.now().date()
    start = today - timedelta(days=90)
    start_monday = start - timedelta(days=start.weekday())

    max_abs = max((abs(v) for v in daily_pnl.values()), default=1)

    def cell_color(pnl: float) -> str:
        if pnl == 0:
            return "var(--bg2)"
        intensity = min(abs(pnl) / max_abs, 1.0)
        alpha = f"{0.15 + 0.85 * intensity:.2f}"
        return f"rgba(63,185,80,{alpha})" if pnl > 0 else f"rgba(248,81,73,{alpha})"

    cols = []
    current = start_monday
    month_labels: dict[int, str] = {}
    while current <= today:
        cells = []
        for dow in range(7):
            d = current + timedelta(days=dow)
            ds = d.strftime("%Y-%m-%d")
            pnl = daily_pnl.get(ds, 0)
            bg = cell_color(pnl)
            title = f"{ds}: {fmt_money(pnl, True)}" if pnl != 0 else ds
            cells.append(
                f'<div class="hm-cell" style="background:{bg}" title="{esc(title)}"></div>'
            )
        cols.append(f'<div class="hm-col">{"".join(cells)}</div>')
        if current.day <= 7:
            month_labels[len(cols) - 1] = current.strftime("%b")
        current += timedelta(days=7)

    day_labels = '<div class="hm-labels">'
    for dn in ["Mon", "", "Wed", "", "Fri", "", ""]:
        day_labels += f"<span>{dn}</span>"
    day_labels += "</div>"

    month_html = '<div class="hm-months">'
    for i in range(len(cols)):
        if i in month_labels:
            month_html += f"<span>{month_labels[i]}</span>"
        else:
            month_html += "<span></span>"
    month_html += "</div>"

    pos_days = sum(1 for v in daily_pnl.values() if v > 0)
    neg_days = sum(1 for v in daily_pnl.values() if v < 0)
    total_days = len(daily_pnl)
    best_day = max(daily_pnl.values()) if daily_pnl else 0
    worst_day = min(daily_pnl.values()) if daily_pnl else 0
    best_date = max(daily_pnl, key=daily_pnl.get) if daily_pnl else ""
    worst_date = min(daily_pnl, key=daily_pnl.get) if daily_pnl else ""

    return f"""<div class="section" id="heatmap"><div class="section-hdr">
<h2>Daily P&amp;L Heatmap <span class="cnt">{total_days} active days</span></h2></div>
<div class="cc">{month_html}<div class="hm-wrap">{day_labels}{"".join(cols)}</div>
<div class="hm-legend"><span>Less</span>
<div class="hm-cell" style="background:rgba(248,81,73,.8)"></div>
<div class="hm-cell" style="background:rgba(248,81,73,.4)"></div>
<div class="hm-cell" style="background:var(--bg2)"></div>
<div class="hm-cell" style="background:rgba(63,185,80,.4)"></div>
<div class="hm-cell" style="background:rgba(63,185,80,.8)"></div>
<span>More</span></div>
<div class="hm-stats">
<span class="positive">{pos_days} green days</span>
<span class="negative">{neg_days} red days</span>
<span class="positive">Best: {fmt_money(best_day, True)} ({best_date})</span>
<span class="negative">Worst: {fmt_money(worst_day, True)} ({worst_date})</span>
</div></div></div>"""


def _risk_section(portfolios: dict) -> str:
    order = ["conservative", "hybrid", "smart", "carver", "max", "ib_live"]
    cards = []
    for pn in order:
        pdata = portfolios.get(pn)
        if not isinstance(pdata, dict):
            continue
        c = PORTFOLIO_COLORS.get(pn, "#888")
        short = PORTFOLIO_SHORT.get(pn, pn[:3].upper())
        eq = pdata.get("equity", 10000)
        pos = pdata.get("position_details", [])
        heat = calc_heat(pos, eq)
        dd = pdata.get("max_drawdown", 0)
        dse = pdata.get("day_start_equity", 10000)
        daily = eq - dse
        daily_p = (daily / dse * 100) if dse else 0
        cl = pdata.get("consecutive_losses", 0)
        cool = pdata.get("cooling_until")
        pk = pdata.get("peak_equity", eq)
        fp = ((eq - pk) / pk * 100) if pk else 0
        hc = (
            "var(--green)"
            if heat < 4
            else ("var(--orange)" if heat < 6 else "var(--red)")
        )
        hp = min(100, heat / 10 * 100)
        nm = pdata.get("name", pn.title())
        cards.append(f"""<div class="risk-card"><h3 style="color:{c}">{short} — {esc(nm)}</h3>
<div class="rm"><span class="l">Portfolio Heat</span><span class="v" style="color:{hc}">{heat:.1f}%</span></div>
<div class="hb"><div class="hb-fill" style="width:{hp:.0f}%;background:{hc}"></div></div>
<div class="rm"><span class="l">Max Drawdown</span><span class="v negative">{dd:.2f}%</span></div>
<div class="rm"><span class="l">From Peak</span><span class="v {pnl_cls(fp)}">{fmt_pct(fp, True)}</span></div>
<div class="rm"><span class="l">Daily P&amp;L</span><span class="v {pnl_cls(daily)}">{fmt_money(daily, True)} ({fmt_pct(daily_p, True)})</span></div>
<div class="rm"><span class="l">Consec. Losses</span><span class="v">{cl}</span></div>
<div class="rm"><span class="l">Cooling</span><span class="v {"negative" if cool else "positive"}">{"Active" if cool else "Off"}</span></div></div>""")

    return f"""<div class="section" id="risk"><div class="section-hdr"><h2>Risk Dashboard</h2></div>
<div class="risk-grid">{"".join(cards)}</div></div>"""


def _analytics_section(portfolios: dict, trades: list) -> str:
    # P&L by portfolio
    pf_l, pf_v, pf_c = [], [], []
    for pn in ["conservative", "hybrid", "smart", "carver", "max", "ib_live"]:
        pdata = portfolios.get(pn)
        if isinstance(pdata, dict):
            pf_l.append(PORTFOLIO_SHORT.get(pn, pn[:3].upper()))
            pf_v.append(round(pdata.get("total_pnl", 0), 2))
            pf_c.append(PORTFOLIO_COLORS.get(pn, "#888"))

    # Exit reasons
    ec: dict[str, int] = {}
    for t in trades:
        r = t.get("exit_reason", "UNKNOWN")
        ec[r] = ec.get(r, 0) + 1
    el = list(ec.keys())
    ev = list(ec.values())
    ecl = [_exit_reason_color(r) for r in el]
    eld = [_clean_exit_reason(r).replace("_", " ").title() for r in el]

    # Heat
    hl, hv, hc = [], [], []
    for pn in ["conservative", "hybrid", "smart", "carver", "max", "ib_live"]:
        pdata = portfolios.get(pn)
        if isinstance(pdata, dict):
            eq = pdata.get("equity", 10000)
            h = calc_heat(pdata.get("position_details", []), eq)
            hl.append(PORTFOLIO_SHORT.get(pn, pn[:3].upper()))
            hv.append(round(h, 2))
            hc.append("#3fb950" if h < 4 else ("#d29922" if h < 6 else "#f85149"))

    return f"""<div class="section" id="analytics"><div class="section-hdr"><h2>Analytics</h2></div>
<div class="ag"><div class="cc"><h3>Portfolio P&amp;L</h3><div class="ch"><canvas id="ch-pnl"></canvas></div></div>
<div class="cc"><h3>Exit Reasons</h3><div class="ch"><canvas id="ch-exit"></canvas></div></div>
<div class="cc"><h3>Portfolio Heat</h3><div class="ch"><canvas id="ch-heat"></canvas></div></div>
<div class="cc"><h3>Equity Distribution</h3><div class="ch"><canvas id="ch-eq"></canvas></div></div></div></div>
<script>
/* setTimeout ensures DOM reflow after AJAX innerHTML replacement */
setTimeout(function(){{
function _mkChart(id,cfg){{const cv=document.getElementById(id);if(!cv)return;const ex=Chart.getChart(cv);if(ex)ex.destroy();return new Chart(cv,cfg)}}
Chart.defaults.color='#8b949e';Chart.defaults.borderColor='#30363d';
_mkChart('ch-pnl',{{type:'bar',data:{{labels:{json.dumps(pf_l)},datasets:[{{data:{json.dumps(pf_v)},backgroundColor:{json.dumps(pf_c)},borderRadius:4}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}}}},scales:{{y:{{grid:{{color:'#21262d'}},ticks:{{callback:v=>'$'+v}}}},x:{{grid:{{display:false}}}}}}}}}});
if({json.dumps(el)}.length>0)_mkChart('ch-exit',{{type:'doughnut',data:{{labels:{json.dumps(eld)},datasets:[{{data:{json.dumps(ev)},backgroundColor:{json.dumps(ecl)},borderWidth:0,hoverOffset:8}}]}},options:{{responsive:true,maintainAspectRatio:false,cutout:'60%',plugins:{{legend:{{position:'right',labels:{{boxWidth:10,padding:10,font:{{size:10}}}}}}}}}}}});
else{{const _el=document.getElementById('ch-exit');if(_el)_el.parentElement.innerHTML='<p style="text-align:center;color:#6e7681;padding-top:100px">No trades yet</p>'}};
_mkChart('ch-heat',{{type:'bar',data:{{labels:{json.dumps(hl)},datasets:[{{data:{json.dumps(hv)},backgroundColor:{json.dumps(hc)},borderRadius:4}}]}},options:{{responsive:true,maintainAspectRatio:false,indexAxis:'y',plugins:{{legend:{{display:false}}}},scales:{{x:{{max:10,grid:{{color:'#21262d'}},ticks:{{callback:v=>v+'%'}}}},y:{{grid:{{display:false}}}}}}}}}});
const eqL={json.dumps(pf_l)},eqV={json.dumps([round(portfolios.get(pn, {}).get("equity", 10000), 2) for pn in ["conservative", "hybrid", "smart", "carver", "max", "ib_live"] if isinstance(portfolios.get(pn), dict)])};
_mkChart('ch-eq',{{type:'bar',data:{{labels:eqL,datasets:[{{data:eqV,backgroundColor:{json.dumps(pf_c)},borderRadius:4}}]}},options:{{responsive:true,maintainAspectRatio:false,plugins:{{legend:{{display:false}}}},scales:{{y:{{grid:{{color:'#21262d'}},ticks:{{callback:v=>'$'+v.toLocaleString()}}}},x:{{grid:{{display:false}}}}}}}}}});
}},20);
</script>"""


def _footer(now: datetime) -> str:
    return f"""</div>
<div style="text-align:center;padding:20px;color:var(--t3);font-size:.73rem;border-top:1px solid var(--bd);margin-top:20px">
Generated {now.strftime("%Y-%m-%d %H:%M:%S")} &middot; Tradebot {_VERSION} &middot; Auto-refresh 60s</div>"""


def _scripts(d: dict) -> str:
    js = _read_static("script.js")
    return "<script>\n" + js + "\n</script>"


# ── HTTP Server ──────────────────────────────────────────────────────────


class DashboardHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            try:
                data = collect_data()
                html_content = build_html(data)
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
                self.end_headers()
                self.wfile.write(html_content.encode("utf-8"))
            except Exception as e:
                logging.getLogger(__name__).error(
                    "Dashboard render error: %s", e, exc_info=True
                )
                self.send_response(500)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"Internal server error")
        elif self.path == "/api/data":
            try:
                data = collect_data()
                json_bytes = json.dumps(data, default=str).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(json_bytes)
            except Exception as e:
                logging.getLogger(__name__).error(
                    "API data error: %s", e, exc_info=True
                )
                self.send_response(500)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(
                    json.dumps({"error": "Internal server error"}).encode()
                )
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        # Suppress default access log noise
        pass


def _heartbeat_loop(port: int) -> None:
    """Write heartbeat file every 30s so daemon_watchdog can detect us."""
    import os

    while True:
        try:
            data = {
                "daemon": "dashboard",
                "status": "running",
                "timestamp": datetime.now().isoformat(),
                "pid": os.getpid(),
                "port": port,
            }
            HEARTBEAT_FILE.write_text(json.dumps(data), encoding="utf-8")
        except Exception:
            pass
        time.sleep(30)


def main():
    parser = argparse.ArgumentParser(description="Live Trading Dashboard Server")
    parser.add_argument("--port", "-p", type=int, default=8050)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    server = HTTPServer(("127.0.0.1", args.port), DashboardHandler)
    url = f"http://localhost:{args.port}"
    print(f"Dashboard server running at {url}")
    print("Press Ctrl+C to stop")

    # Heartbeat for daemon_watchdog detection
    hb = threading.Thread(target=_heartbeat_loop, args=(args.port,), daemon=True)
    hb.start()

    if not args.no_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
        server.server_close()
        # Clean up heartbeat file
        try:
            HEARTBEAT_FILE.unlink(missing_ok=True)
        except Exception:
            pass


if __name__ == "__main__":
    main()
