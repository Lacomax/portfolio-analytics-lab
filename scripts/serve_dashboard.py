#!/usr/bin/env python3
"""
Live Trading Dashboard — HTTP server (client-side rendering).

Serves a static HTML shell + JavaScript app that fetches /api/data (JSON)
and renders all dashboard sections in the browser. Auto-refreshes every 60s
via lightweight JSON fetch (~15-50KB) instead of full HTML (~556KB).

Reads ``data/paper_trading_v4.json`` directly + the IB heartbeat via the
shared ``src.utils.ib_status`` module (StateStore-backed since v3.133.0).
Fetches OHLCV candles from Yahoo for open positions (5-min cache).

Usage:
    python scripts/serve_dashboard.py              # http://localhost:8050
    python scripts/serve_dashboard.py --port 9000  # custom port
"""

import argparse
import gzip
import hashlib
import json
import logging
import re
import subprocess
import threading
import time
import webbrowser
from datetime import UTC, datetime
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).parent.parent

from src.utils.file_io import safe_read_json

DATA_DIR = PROJECT_ROOT / "data"
STATE_FILE = DATA_DIR / "paper_trading_v4.json"
SIGNALS_FILE = DATA_DIR / "v4_signals.json"
# Heartbeats — IB read via ``check_ib_heartbeat()`` from ``src.utils.ib_status``;
# dashboard writes its own via ``write_heartbeat("dashboard", ...)``. Both
# StateStore-backed since v3.133.0; no module-level path constants needed.

_STATIC_DIR = Path(__file__).parent / "dashboard_static"

# Local timezone offset in seconds for chart X-axis labels (CET = +3600)
_TZ_OFFSET = -time.timezone  # positive for east-of-UTC

# MIME types for static file serving
_MIME_TYPES = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "application/javascript",
    ".json": "application/json",
    ".png": "image/png",
    ".ico": "image/x-icon",
}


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

# Loaded from data/symbol_names.json
_SYMBOL_NAMES_FILE = DATA_DIR / "symbol_names.json"
try:
    SYMBOL_NAMES: dict[str, str] = json.loads(_SYMBOL_NAMES_FILE.read_text(encoding="utf-8"))
except (FileNotFoundError, json.JSONDecodeError):
    SYMBOL_NAMES = {}


def _clean_exit_reason(rsn: str) -> str:
    """Clean legacy double-wrapped exit reasons."""
    rsn = re.sub(r"EOD_CLOSE \(EOD close \((.+?)\)\)", r"EOD_CLOSE (\1)", rsn)
    rsn = re.sub(
        r"FRIDAY_CLOSE \(Friday close window \((.+?)\)\)",
        r"FRIDAY_CLOSE (\1)",
        rsn,
    )
    return rsn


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
            from src.core.symbol_registry import get_contract_spec

            spec = get_contract_spec(symbol)
            if spec:
                ticker = spec.yahoo_ticker
        elif symbol.endswith("-CFD"):
            from src.core.symbol_registry import get_cfd_spec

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

        t = yf.Ticker(ticker)
        df = t.history(period="5d", interval=_OHLCV_INTERVAL, timeout=10)
        if df is None or not hasattr(df, "empty") or df.empty:
            with _ohlcv_lock:
                _ohlcv_cache[symbol] = (now, [])
            return []

        # Handle multi-level columns from yfinance
        if hasattr(df.columns, "levels") and len(df.columns.levels) > 1:
            try:
                df.columns = df.columns.droplevel(1)
            except Exception:
                with _ohlcv_lock:
                    _ohlcv_cache[symbol] = (now, [])
                return []

        candles = []
        for idx, row in df.iterrows():
            try:
                ts_val = (int(idx.timestamp()) + _TZ_OFFSET) if hasattr(idx, "timestamp") else 0
                o = float(row.get("Open", row.get("open", 0)) or 0)
                h = float(row.get("High", row.get("high", 0)) or 0)
                lo = float(row.get("Low", row.get("low", 0)) or 0)
                c = float(row.get("Close", row.get("close", 0)) or 0)
            except (TypeError, ValueError):
                continue
            if o > 0 and h > 0:
                candles.append({"time": ts_val, "open": o, "high": h, "low": lo, "close": c})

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
    """Read JSON file with FileLock to avoid races with writer daemons."""
    if not path.exists():
        return {}
    result = safe_read_json(path, timeout=5.0, default={})
    return result if isinstance(result, dict) else {}


def classify_symbol(sym: str) -> str:
    s = sym.upper()
    if s.endswith("-USD"):
        return "CRYPTO"
    if s.endswith("-FUT"):
        return "CRYPTO" if any(s.startswith(c) for c in ("MET", "BTC", "ETH")) else "FUTURES"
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


def _n(val, default=0):
    """Coalesce None to default (dict.get returns None for null JSON values)."""
    return default if val is None else val


def calc_heat(positions: list, equity: float) -> float:
    if equity <= 0:
        return 0.0
    risk = sum(
        abs(
            _n(p.get("entry_price"), 0)
            - (_n(p.get("trailing_stop"), 0) or _n(p.get("stop_loss"), 0))
        )
        * abs(_n(p.get("shares"), 0))
        * _n(p.get("multiplier"), 1.0)
        for p in positions
    )
    return (risk / equity) * 100


# ── Live price helpers ───────────────────────────────────────────────────

_price_cache: dict[str, float] = {}  # symbol -> USD price
_price_cache_ts: float = 0.0
_price_cache_lock = threading.Lock()
_PRICE_TTL = 60.0  # seconds


def _get_cached_prices(symbols: list[str]) -> dict[str, float]:
    """Fetch live prices with a 60s TTL cache to avoid blocking HTTP handlers."""
    global _price_cache_ts
    now = time.time()
    with _price_cache_lock:
        if now - _price_cache_ts < _PRICE_TTL and all(s in _price_cache for s in symbols):
            return {s: _price_cache[s] for s in symbols if s in _price_cache}

    try:
        from src.core.symbol_registry import get_price_in_usd
        from src.utils.price_fetcher import fetch_live_prices

        raw = fetch_live_prices(symbols)
        live = {s: get_price_in_usd(p, s) for s, p in raw.items()}
    except Exception as e:
        logging.getLogger(__name__).warning("Live price fetch failed: %s", e, exc_info=True)
        return {}

    with _price_cache_lock:
        _price_cache.update(live)
        _price_cache_ts = now
    return live


def _calc_position_value(positions: list) -> float:
    """Sum position values (margin-aware).

    For margin instruments (margin_cost > 0, per-contract):
      value = (margin_cost * shares) + unrealized_P&L
    For stocks/crypto (margin_cost == 0):
      long:  shares * current_price * multiplier
      short: shares * (2 * entry_price - current_price) * multiplier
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
            pnl = ((entry - current) if direction == "short" else (current - entry)) * shares * mult
            value += margin * shares + pnl
        elif direction == "long":
            value += shares * current * mult
        else:
            value += shares * (2 * entry - current) * mult
    return value


def _refresh_live_prices(portfolios: dict, ib_positions: list) -> None:
    """Fetch live Yahoo prices and update current_price in all position dicts."""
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

    live = _get_cached_prices(list(syms))

    if not live:
        return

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

    # Recalculate paper portfolio equity with live prices (skip IB — uses net_liquidation)
    for pname, pdata in portfolios.items():
        if not isinstance(pdata, dict):
            continue
        if pname == "ib_live":
            continue  # IB equity comes from net_liquidation, not recalculation
        positions = pdata.get("position_details", [])
        if not positions:
            continue
        cash = pdata.get("cash", 10000)
        initial = pdata.get("initial_capital", 10000)
        pdata["equity"] = cash + _calc_position_value(positions)
        pdata["total_pnl"] = pdata["equity"] - initial
        pdata["pnl_pct"] = (pdata["total_pnl"] / initial) * 100 if initial else 0


def _count_consecutive_losses(trades: list[dict[str, Any]]) -> int:
    """Count consecutive losses from most recent trade backward."""
    count = 0
    for t in reversed(trades):
        if _n(t.get("pnl"), 0) < 0:
            count += 1
        else:
            break
    return count


# ── Equity history (hybrid: trades-walk pre-cutover + snapshots post) ────


def _trade_pnl_by_date(
    trades: list[dict[str, Any]],
    *,
    fees_extractor: "Any | None" = None,
) -> dict[str, float]:
    """Aggregate per-trade NET P&L (gross - fees) by exit-date (yyyy-mm-dd).

    Includes partials (positive cash flow at the partial-exit moment is
    real and must show on the equity curve). Filtering them gives the
    drawdown-CB metric, not the equity curve.

    ``fees_extractor`` lets callers customise the commission lookup
    (IB-side trades use ``ib_execution.commission`` rather than
    ``entry_commission`` + ``exit_commission``).
    """

    def _default_fees(t: dict[str, Any]) -> float:
        return _n(t.get("entry_commission"), 0) + _n(t.get("exit_commission"), 0)

    extract = fees_extractor or _default_fees
    by_date: dict[str, float] = {}
    for t in trades:
        if not isinstance(t, dict):
            continue
        ts = t.get("exit_time") or ""
        if not isinstance(ts, str) or len(ts) < 10:
            continue
        d = ts[:10]
        pnl_net = _n(t.get("pnl"), 0) - extract(t)
        by_date[d] = by_date.get(d, 0.0) + pnl_net
    return by_date


def _build_equity_history_hybrid(
    *,
    trades: list[dict[str, Any]],
    snapshots: list[tuple[str, float]],
    initial_capital: float,
    fees_extractor: "Any | None" = None,
    divergence_tolerance: float = 500.0,
) -> list[dict[str, float]]:
    """Build daily equity time-series: trades-walk anchored at
    ``initial_capital``, with snapshot values overriding any date that
    has one (snapshots are canonical post-cutover; the walk is the
    reconstruction for pre-cutover history).

    Returns a list of ``{"date": str, "equity": float}`` dicts in
    ascending order, with a synthetic anchor point at "first known date
    minus 1 day" carrying ``initial_capital``. Empty input → empty list.

    Divergence guard
    ----------------
    If the trades-walk reaches the first-snapshot date with a value that
    differs from the snapshot by more than ``divergence_tolerance``
    dollars, the trades_history is treated as corrupted (e.g. v3.137.7
    JSON-shadow incident lost 38 CARVER partials). Walk-only dates are
    dropped from the output — only the canonical snapshot range is
    rendered. This prevents the chart from showing a fictitious dip
    followed by a sudden jump at cutover. Set
    ``divergence_tolerance=float('inf')`` to disable.
    """
    pnl_by_date = _trade_pnl_by_date(trades, fees_extractor=fees_extractor)
    snap_map = dict(snapshots)
    snap_dates = set(snap_map.keys())
    all_dates = sorted(set(pnl_by_date.keys()) | snap_dates)
    if not all_dates:
        return []

    # Divergence check: walk pre-snapshot, compare to first snapshot value.
    walk_only_dates_drop = False
    if snap_dates:
        first_snap_date = min(snap_dates)
        first_snap_eq = snap_map[first_snap_date]
        walk_eq = initial_capital
        for d in all_dates:
            if d >= first_snap_date:
                break
            walk_eq += pnl_by_date.get(d, 0.0)
        # Apply pnl that lands ON the snapshot date too (the walk's would-be
        # value at snapshot date should match the snapshot)
        walk_eq_at_snap = walk_eq + pnl_by_date.get(first_snap_date, 0.0)
        if abs(walk_eq_at_snap - first_snap_eq) > divergence_tolerance:
            walk_only_dates_drop = True

    if walk_only_dates_drop:
        # Render snapshot-only range. Anchor at initial_capital on the
        # day before the first snapshot so the chart still visually
        # starts at $10K (instead of mid-equity).
        from datetime import date as _date
        from datetime import timedelta as _td

        first_snap_date = min(snap_dates)
        try:
            anchor = (_date.fromisoformat(first_snap_date) - _td(days=1)).isoformat()
        except ValueError:
            anchor = first_snap_date
        out: list[dict[str, float]] = [{"date": anchor, "equity": round(initial_capital, 2)}]
        for d in sorted(snap_dates):
            out.append({"date": d, "equity": round(snap_map[d], 2)})
        return out

    from datetime import date as _date
    from datetime import timedelta as _td

    try:
        anchor = (_date.fromisoformat(all_dates[0]) - _td(days=1)).isoformat()
    except ValueError:
        anchor = all_dates[0]
    out = [{"date": anchor, "equity": round(initial_capital, 2)}]
    eq = initial_capital
    for d in all_dates:
        if d in snap_map:
            eq = snap_map[d]  # snapshot wins — canonical immutable value
        else:
            eq += pnl_by_date.get(d, 0.0)  # walk applies that day's NET P&L
        out.append({"date": d, "equity": round(eq, 2)})
    return out


# ── Collect all data ─────────────────────────────────────────────────────


def build_api_data_response(
    *,
    trading_db: "Any | None" = None,
    state_path: Path | None = None,
) -> dict[str, Any]:
    """Assemble the /api/data JSON payload.

    Args:
        trading_db: When supplied, state is loaded from V4-DB via
            ``load_legacy_state_via_sm`` (Phase 3a-1).  When ``None``
            falls back to reading paper_trading_v4.json so tests and
            pre-cutover environments keep working.
        state_path: Override path for the portfolio state JSON. Used by
            the JSON fallback only (when ``trading_db`` is None).
            Primarily for test isolation.

    Returns:
        Dict matching the /api/data response shape consumed by app.js.
    """
    from src.persistence.store import StateStore

    if trading_db is not None:
        from src.paper_trading._legacy_adapters import load_legacy_state_via_sm
        from src.paper_trading.state_manager import StateManager

        sm = StateManager(
            state_file=STATE_FILE,
            decisions_file=DATA_DIR / "v4_decisions.jsonl",
            signals_file=DATA_DIR / "v4_signals.json",
            trading_db=trading_db,
        )
        state = load_legacy_state_via_sm(sm, initial_capital=10000.0)
        # Inject canonical daily equity history per portfolio.  Hybrid source:
        # pre-cutover trades-walk (so the curve starts at ``initial_capital``
        # rather than the cutover snapshot value, which is mid-trade
        # equity) + post-cutover snapshots (canonical, immutable). At any
        # date with a snapshot, the snapshot wins.  See v3.137.7 / v3.137.8
        # for incident history.
        for pname_lower, pdata in state.get("portfolios", {}).items():
            if not isinstance(pdata, dict):
                continue
            try:
                snapshots_split = list(
                    trading_db.snapshots.daily_equity_history_split(pname_lower.upper(), days=60)
                )
            except Exception:
                snapshots_split = []
            initial_cap = float(pdata.get("initial_capital") or 10000.0)
            trades = pdata.get("trades_history") or []
            # Total equity series: snapshot.equity at each date (marked to market).
            pdata["equity_history"] = _build_equity_history_hybrid(
                trades=trades,
                snapshots=[(d, eq) for (d, eq, _r) in snapshots_split],
                initial_capital=initial_cap,
            )
            # Closed equity series: drill-down overlay. Snapshot value =
            # initial_capital + realized_pnl (== equity - unrealized_pnl by
            # construction in state_manager._portfolio_to_snapshot_row).
            pdata["closed_equity_history"] = _build_equity_history_hybrid(
                trades=trades,
                snapshots=[(d, initial_cap + r) for (d, _eq, r) in snapshots_split],
                initial_capital=initial_cap,
            )
    else:
        path = state_path or STATE_FILE
        state = load_json(path)

    # Signals live in StateStore signals/v4; fall back to legacy path on miss.
    signals = StateStore().read("signals", "v4", schema_version=1)
    if signals is None:
        signals = load_json(SIGNALS_FILE)

    portfolios = state.get("portfolios", state)
    metadata = state.get("metadata", {})

    # Extract IB data from heartbeat (shared module — single source of truth)
    from src.utils.ib_status import check_ib_heartbeat

    ib_hb = check_ib_heartbeat()

    ib_positions: list[dict] = []

    # Show IB positions whenever available (connected OR stale — last known data)
    ib_positions_raw = ib_hb.positions  # populated even when stale
    ib_unrealized = sum(p.get("unrealized_pnl", 0) for p in ib_positions_raw)

    if ib_positions_raw:
        # Build (ib_symbol, currency) → internal key reverse mapping for Yahoo
        # price lookups.  Heartbeat stores IB symbols (GLEN) but Yahoo needs
        # suffixed tickers (GLEN.L).  Compound key avoids collisions like
        # RIO→RIO.AX(AUD) vs RIO→RIO.L(GBP).
        from src.core.symbol_registry import REGISTRY

        ib_to_key: dict[tuple[str, str], str] = {}
        ib_to_key_simple: dict[str, str] = {}
        for key, entry in REGISTRY.items():
            compound = (entry.ib_symbol, entry.currency)
            if compound not in ib_to_key:
                ib_to_key[compound] = key
            if entry.ib_symbol not in ib_to_key_simple:
                ib_to_key_simple[entry.ib_symbol] = key

        # Build lookup: symbol → paper position fields for IB-backed positions
        # Provides entry_time, stop_loss, target, trailing_stop for chart arrows + price lines
        _ib_paper_data: dict[str, dict] = {}
        for _pk in ("conservative", "hybrid", "smart", "carver", "max"):
            for _pp in portfolios.get(_pk, {}).get("position_details", []):
                _ib_ex = _pp.get("ib_execution") if isinstance(_pp, dict) else None
                if _ib_ex and _ib_ex.get("status") == "OPEN":
                    _ib_paper_data[_pp["symbol"]] = {
                        "entry_time": _pp.get("entry_time", ""),
                        "entry_price": _pp.get("entry_price", 0),
                        "stop_loss": _pp.get("stop_loss", 0),
                        "target": _pp.get("target", 0),
                        "trailing_stop": _pp.get("trailing_stop", 0),
                        "multiplier": _pp.get("multiplier", 1),
                    }

        # Transform heartbeat positions to dashboard format
        for p in ib_positions_raw:
            shares = p.get("shares", 0)
            ib_sym = p.get("symbol", "")
            ib_ccy = p.get("currency", "")
            resolved = ib_to_key.get((ib_sym, ib_ccy)) or ib_to_key_simple.get(ib_sym, ib_sym)
            _paper = _ib_paper_data.get(resolved, {})
            # Use USD-normalized prices from heartbeat (bug #173 unified fix)
            _p_entry = (
                _paper.get("entry_price") or p.get("entry_price_usd", 0) or p.get("avg_cost", 0)
            )
            _p_mult = _paper.get("multiplier", 1) or 1
            _current_usd = p.get("current_price_usd") or p.get("market_price", 0) * p.get(
                "fx_rate", 1.0
            )
            ib_positions.append(
                {
                    "symbol": resolved,
                    "direction": "long" if shares > 0 else "short",
                    "entry_price": _p_entry,
                    "current_price": _current_usd or _p_entry,
                    "shares": abs(shares),
                    "multiplier": _p_mult,
                    "margin_cost": 0,
                    "unrealized_pnl": p.get("unrealized_pnl", 0),
                    "sec_type": p.get("sec_type", "STK"),
                    "currency": p.get("currency", "USD"),
                    "entry_time": _paper.get("entry_time", ""),
                    "stop_loss": _paper.get("stop_loss", 0),
                    "target": _paper.get("target", 0),
                    "trailing_stop": _paper.get("trailing_stop", 0),
                }
            )

    # Always show IB portfolio when configured (even if disconnected)
    if ib_hb.configured:
        # Collect IB trades: unified executor trades (ib_execution field) +
        # legacy ib_live_v4.json trade history (pre-unification)
        ib_trades: list[dict] = [
            t
            for pk in ("conservative", "hybrid", "smart", "carver", "max")
            for t in portfolios.get(pk, {}).get("trades_history", [])
            if isinstance(t, dict)
            and t.get("ib_execution")
            and t["ib_execution"].get("status") != "FAILED"
        ]
        legacy_ib = load_json(DATA_DIR / "ib_live_v4.json")
        if legacy_ib:
            ib_trades.extend(legacy_ib.get("trades", []))

        # Use paper P&L — IB fill prices are in local currency (GBp, EUR)
        # and cannot be mixed without FX conversion
        ib_wins = sum(1 for t in ib_trades if _n(t.get("pnl"), 0) > 0)
        ib_losses = sum(1 for t in ib_trades if _n(t.get("pnl"), 0) <= 0)
        ib_realized = sum(_n(t.get("pnl"), 0) for t in ib_trades)
        ib_total_pnl = ib_realized + ib_unrealized

        def _ib_trade_fees(t: dict) -> float:  # type: ignore[type-arg]
            ib_exec = t.get("ib_execution", {}) or {}
            comm = _n(ib_exec.get("commission"), 0) or _n(t.get("entry_commission"), 0)
            exit_comm = _n(ib_exec.get("exit_commission"), 0) or _n(t.get("exit_commission"), 0)
            return comm + exit_comm

        ib_commissions = sum(_ib_trade_fees(t) for t in ib_trades)
        ib_wr = (ib_wins / (ib_wins + ib_losses) * 100) if (ib_wins + ib_losses) > 0 else 0

        # IB equity: prefer the real IB account ``net_liquidation`` from the
        # live heartbeat (cash + market value of positions, the canonical
        # account-state metric). The synthetic calc
        # (``10_000 + sum(trades.pnl) + unrealized - commissions``) drifted
        # from reality (the legacy ``ib_live_v4.json`` showed \$8,741, my
        # synthetic gave \$8,887, but the real account on 2026-05-08 is
        # \$13,012). The synthetic formula misses cash flows the broker
        # actually executed (FX conversions, dividends, real fees ≠
        # estimator), so it always understates true account value.
        # Fallback chain: net_liquidation → gross_position_value →
        # synthetic. Per CLAUDE.md memory v3.107.0, ``gross_position_value``
        # is the margin-aware metric comparable to paper equity, but it
        # can read \$0.0 when no margin-using positions are open — fall
        # back to ``net_liquidation`` in that case (always populated).
        ib_net_pnl = ib_total_pnl - ib_commissions  # kept for total_pnl below
        ib_account_net_liq = float(ib_hb.account.get("net_liquidation") or 0.0)
        ib_account_gross_pos = float(ib_hb.account.get("gross_position_value") or 0.0)
        if ib_account_net_liq > 0:
            ib_equity = ib_account_net_liq
        elif ib_account_gross_pos > 0:
            ib_equity = ib_account_gross_pos
        else:
            ib_equity = 10_000 + ib_net_pnl  # last-resort synthetic

        # v3.140.6: chart and card now both use the **paper-equivalent**
        # lens (start at $10K, walk through trade P&L) so IB sits in the
        # same value range as the other portfolios and the curve uses
        # only data the bot owns end-to-end (the 89 IB trades). The
        # broker NLV (``ib_account_net_liq``) is preserved as a
        # separate field for callers that need the raw account value,
        # but it no longer drives card/chart display.
        #
        # Trade-off vs v3.140.5: lost the "real broker reality" lens in
        # the card, but the chart now shows the strategy's evolution
        # (which is what the operator wanted — "parecido a CARVER" with
        # divergence from real fills). The implicit funding gap between
        # paper-equivalent equity and broker NLV is ``ib_account_net_liq -
        # (10_000 + ib_net_pnl)`` ≈ $3K of broker funding above what the
        # strategy made.
        ib_paper_equiv_equity = 10_000.0 + ib_net_pnl
        ib_initial = 10_000.0
        ib_display_pnl = ib_net_pnl

        portfolios["ib_live"] = {
            "name": "IB LIVE",
            "initial_capital": ib_initial,
            "equity": ib_paper_equiv_equity,
            "broker_nlv": ib_equity,  # NEW: real broker NLV, informational
            "cash": 10_000
            + ib_realized
            - ib_commissions
            - sum(
                abs(p.get("shares", 0))
                * (p.get("entry_price_usd", 0) or p.get("avg_cost", 0) * p.get("fx_rate", 1.0))
                for p in ib_positions_raw
            ),
            "total_pnl": ib_display_pnl,
            "pnl_pct": (ib_display_pnl / ib_initial * 100) if ib_initial > 0 else 0.0,
            "total_trades": len(ib_trades),
            "wins": ib_wins,
            "losses": ib_losses,
            "win_rate": ib_wr,
            "max_drawdown": max(0.0, (ib_commissions - ib_realized) / 100),  # dd% from $10K initial
            "total_commissions": ib_commissions,
            "open_positions": len(ib_positions),
            "consecutive_losses": _count_consecutive_losses(ib_trades),
            "cooling_until": None,
            "loss_times": [],
            "peak_equity": ib_paper_equiv_equity,
            "day_start_equity": ib_paper_equiv_equity,
            "day_start_date": "",
            "position_details": ib_positions,
            "trades_history": ib_trades,
        }

        # IB equity_history (v3.140.6 — operator-requested rewrite):
        # walk forward from $10K through the 89 IB trades sorted by
        # exit_time. Today's endpoint = $10K + total_realized +
        # current_unrealized_USD so the chart's last point equals the
        # card's ``equity`` field. This gives IB the same baseline as
        # the paper portfolios (CON/HYB/SMT/CVR/MAX all start at $10K)
        # so the curve sits in the same visual range — operator's
        # original request: "porque no usas esos datos? veo casi todos
        # los trades en /trades IB".
        #
        # Caveat documented in the v3.140.6 CHANGELOG: this curve is
        # paper-equivalent strategy P&L, not real broker NLV history.
        # Broker NLV (with funding, dividends, FX gains, interest) is
        # exported on the ``broker_nlv`` field for callers that need
        # the broker-side reality.
        ib_real_split: list[tuple[str, float, float, float]] = []  # unused in v3.140.6
        if trading_db is not None:
            try:
                ib_real_split = list(
                    trading_db.snapshots.daily_equity_history_full("IB_LIVE", days=60)
                )
            except Exception:
                ib_real_split = []

        ib_history: list[dict[str, Any]] = []
        ib_closed_history_from_snapshots: list[dict[str, Any]] | None = None

        # v3.140.7 — Opción B: derive IB equity from CARVER's
        # equity history by applying two adjustments per day:
        #
        #   1. Cumulative extra fees IB paid vs paper estimator
        #      (real IB commissions are ~$3-15/trade vs paper's
        #      ~$1-3 estimate; in this account the delta is ~$276
        #      over 89 trades). Subtracted as fees accumulate.
        #   2. Cumulative P&L of trades CARVER paper executed but
        #      IB missed (TWS disconnects, rejected orders). Net
        #      effect of those 11 missed trades is +$128 (IB
        #      avoided paper-side losses), so we ADD to IB curve.
        #
        # The result: IB shape mirrors CARVER (same strategy) but
        # diverges over time by the real-execution overhead. The
        # divergence is interpretable: every dollar visible is
        # either fees IB really paid or strategy P&L IB really
        # missed.
        #
        # Caveat: this method ABSORBS the trades-vs-snapshot
        # accounting gap (~$1,300) into the anchor, treating
        # CARVER's snapshot accounting as ground truth. It does
        # NOT model real-fill slippage on shared trades
        # (entry/exit price delta vs paper) — that's a smaller
        # effect (~$0-50 typical) below the noise floor of fee
        # differences.

        carver_pdata = portfolios.get("carver", {})
        carver_history = (
            carver_pdata.get("equity_history", []) if isinstance(carver_pdata, dict) else []
        )
        carver_trades = (
            carver_pdata.get("trades_history", []) if isinstance(carver_pdata, dict) else []
        )

        # Build (date, fee_delta) timeline: real IB fee minus paper estimator fee.
        fee_delta_timeline: list[tuple[str, float]] = []
        for t in ib_trades:
            x_raw = t.get("exit_time") or ""
            if not x_raw:
                continue
            d_str = x_raw[:10]
            ib_ex = t.get("ib_execution", {}) or {}
            ib_fee = _n(ib_ex.get("commission"), 0) + _n(ib_ex.get("exit_commission"), 0)
            paper_fee = _n(t.get("entry_commission"), 0) + _n(t.get("exit_commission"), 0)
            delta = ib_fee - paper_fee
            if delta != 0:
                fee_delta_timeline.append((d_str, delta))
        fee_delta_timeline.sort(key=lambda x: x[0])

        # Build (date, pnl_net) timeline for CARVER trades IB missed.
        ib_keys = {(t.get("symbol"), (t.get("entry_time") or "")[:16]) for t in ib_trades}
        missed_pnl_timeline: list[tuple[str, float]] = []
        for t in carver_trades:
            key = (t.get("symbol"), (t.get("entry_time") or "")[:16])
            if key in ib_keys:
                continue
            x_raw = t.get("exit_time") or ""
            if not x_raw:
                continue
            d_str = x_raw[:10]
            pnl_net = (
                _n(t.get("pnl"), 0)
                - _n(t.get("entry_commission"), 0)
                - _n(t.get("exit_commission"), 0)
            )
            missed_pnl_timeline.append((d_str, pnl_net))
        missed_pnl_timeline.sort(key=lambda x: x[0])

        if carver_history:
            cum_fee_delta = 0.0
            cum_missed_pnl = 0.0
            fee_idx = 0
            miss_idx = 0
            for h in carver_history:
                d = h.get("date", "")
                eq = _n(h.get("equity"), 0)
                # Advance cumulative offsets for everything ≤ this day.
                while fee_idx < len(fee_delta_timeline) and fee_delta_timeline[fee_idx][0] <= d:
                    cum_fee_delta += fee_delta_timeline[fee_idx][1]
                    fee_idx += 1
                while miss_idx < len(missed_pnl_timeline) and missed_pnl_timeline[miss_idx][0] <= d:
                    cum_missed_pnl += missed_pnl_timeline[miss_idx][1]
                    miss_idx += 1
                # IB_eq = CARVER_eq − extra_fees_paid + missed_trade_savings
                ib_eq = eq - cum_fee_delta - cum_missed_pnl
                ib_history.append({"date": d, "equity": round(ib_eq, 2)})

            # Today endpoint also uses the latest offsets.
            from datetime import datetime as _dt

            today_iso = _dt.now(tz=UTC).date().isoformat()
            if ib_history and ib_history[-1]["date"] != today_iso:
                # Carry the latest computed IB equity forward to today.
                ib_history.append({"date": today_iso, "equity": round(ib_history[-1]["equity"], 2)})

            # Closed curve mirrors the total here (CARVER snapshots
            # already factor closed/unrealized via cash + position_value,
            # so the derived IB curve inherits that split implicitly).
            ib_closed_history_from_snapshots = list(ib_history)

            # Update card values to match the curve endpoint.
            if ib_history:
                last_pt = ib_history[-1]["equity"]
                portfolios["ib_live"]["equity"] = round(last_pt, 2)
                portfolios["ib_live"]["peak_equity"] = max(pt["equity"] for pt in ib_history)
                portfolios["ib_live"]["total_pnl"] = round(last_pt - ib_initial, 2)
                portfolios["ib_live"]["pnl_pct"] = round(
                    (last_pt - ib_initial) / ib_initial * 100, 4
                )

        # Old if/else block below preserved for the closed-series
        # fallback path. The total ``ib_history`` is already populated
        # above by the v3.140.6 walk; this whole block runs only when
        # the walk produced nothing (very early bootstrap state with no
        # trade exits yet).
        if ib_history:
            # Walk already populated everything; skip the old paths.
            pass
        elif ib_real_split:
            # Real IB walk: emit total and closed series both from snapshots.
            from datetime import date as _date
            from datetime import timedelta as _td

            try:
                first_snap_date_obj = _date.fromisoformat(ib_real_split[0][0])
                anchor_date = (first_snap_date_obj - _td(days=1)).isoformat()
            except ValueError:
                first_snap_date_obj = None
                anchor_date = ib_real_split[0][0]
            first_eq = ib_real_split[0][1]
            first_closed = first_eq - ib_real_split[0][3]

            # Pre-cutover reconstruction (v3.140.5): IB_LIVE snapshots only
            # started in v3.138.0 (~2026-05-14). For the weeks before that
            # we reconstruct IB equity using CARVER's daily snapshots as a
            # SHAPE PROXY — IB executes CARVER's strategy
            # (``config.yaml: portfolios.carver.executor: both``), so the
            # two track each other day-to-day with divergence only from
            # real-fill slippage, IB-vs-paper commission delta, and
            # partial-fill effects.
            #
            # The v3.140.4 attempt walked back through IB trades alone,
            # but trades-only is a *closed-P&L* walk: it missed daily
            # unrealized swings (CARVER snapshots include open-position
            # mark-to-market at end of day). That made IB visually flat
            # while CARVER swung — the operator correctly flagged the
            # mismatch since the two should share a shape.
            #
            # For each pre-cutover CARVER snapshot day ``d`` we emit
            # ``IB_eq(d) = first_eq + (CARVER_eq(d) - CARVER_eq(cutover))``
            # which preserves CARVER's day-shape while anchoring IB at
            # the broker baseline — exactly "parecido a CARVER pero
            # $2K arriba".
            #
            # Caveat — NOT a true NLV history. Funding events, FX gains,
            # dividends, broker interest are baked into the cutover
            # anchor instead of modelled per-day. Day-shape faithful;
            # absolute account-value history requires the IB statement.
            pre_history: list[dict[str, Any]] = []
            if first_snap_date_obj is not None and trading_db is not None:
                try:
                    carver_history = list(
                        trading_db.snapshots.daily_equity_history("CARVER", days=60)
                    )
                except Exception:
                    carver_history = []
                carver_at_cutover: float | None = None
                pre_carver: list[tuple[str, float]] = []
                for d_str, eq in carver_history:
                    try:
                        d_obj = _date.fromisoformat(d_str)
                    except ValueError:
                        continue
                    if d_obj < first_snap_date_obj:
                        pre_carver.append((d_str, eq))
                    elif d_obj == first_snap_date_obj:
                        carver_at_cutover = eq
                        break
                # If the cutover day is missing from CARVER history, use
                # the last pre-cutover point — keeps the curve continuous.
                if carver_at_cutover is None and pre_carver:
                    carver_at_cutover = pre_carver[-1][1]
                if pre_carver and carver_at_cutover is not None:
                    for d_str, carver_eq in pre_carver:
                        ib_eq = first_eq + (carver_eq - carver_at_cutover)
                        pre_history.append({"date": d_str, "equity": round(ib_eq, 2)})

            if pre_history:
                # Pre-reconstructed segment leads in. The original
                # anchor (first_snap_date - 1) is dropped because pre_history's
                # last point already covers the day just before first_eq.
                ib_history.extend(pre_history)
                # Closed series uses the same reconstruction. Closed equity
                # for pre-cutover dates equals total equity (no open
                # positions tracked historically), so we reuse pre_history
                # unchanged for the closed curve.
                ib_closed_history_from_snapshots = list(pre_history)
            else:
                ib_history.append({"date": anchor_date, "equity": round(first_eq, 2)})
                ib_closed_history_from_snapshots = [
                    {"date": anchor_date, "equity": round(first_closed, 2)}
                ]
            for d, eq, _r, unreal in ib_real_split:
                ib_history.append({"date": d, "equity": round(eq, 2)})
                ib_closed_history_from_snapshots.append(
                    {"date": d, "equity": round(eq - unreal, 2)}
                )
        else:
            # Fallback: scaled CARVER snapshots (synthetic until IB_LIVE
            # snapshots accumulate). Comment block below explains the
            # rationale for the linear scaling.
            ib_snapshots: list[tuple[str, float]] = []
            if trading_db is not None:
                try:
                    ib_snapshots = list(
                        trading_db.snapshots.daily_equity_history("CARVER", days=60)
                    )
                except Exception:
                    ib_snapshots = []
            if ib_snapshots:
                n = len(ib_snapshots)
                carver_today = portfolios.get("carver", {}).get("equity") or ib_snapshots[-1][1]
                total_divergence = float(carver_today) - float(ib_equity)
                from datetime import date as _date
                from datetime import timedelta as _td

                try:
                    anchor_date = (
                        _date.fromisoformat(ib_snapshots[0][0]) - _td(days=1)
                    ).isoformat()
                except ValueError:
                    anchor_date = ib_snapshots[0][0]
                ib_history.append({"date": anchor_date, "equity": 10_000.0})
                for i, (d, carver_eq) in enumerate(ib_snapshots):
                    factor = i / max(1, n - 1)
                    scaled_eq = carver_eq - factor * total_divergence
                    ib_history.append({"date": d, "equity": round(scaled_eq, 2)})
        portfolios["ib_live"]["equity_history"] = ib_history

        # IB closed-equity history.
        # PRIMARY: when real IB_LIVE snapshots exist, ``closed = equity − unrealized``
        # at each historical date (exact, broker-anchored).
        # FALLBACK: trades-walk anchored at the inferred real IB funding F,
        # where F ≈ ib_equity − (ib_realized − ib_commissions) − ib_unrealized.
        # With either path, today's gap on the IB chart equals real
        # open-position floating P&L (not the funding-above-$10K residual).
        if ib_closed_history_from_snapshots is not None:
            portfolios["ib_live"]["closed_equity_history"] = ib_closed_history_from_snapshots
        else:
            ib_initial_real = ib_equity - (ib_realized - ib_commissions) - ib_unrealized
            portfolios["ib_live"]["closed_equity_history"] = _build_equity_history_hybrid(
                trades=ib_trades,
                snapshots=[],
                initial_capital=ib_initial_real,
                fees_extractor=_ib_trade_fees,
            )

    # Fetch live Yahoo prices for ALL open positions (paper + IB)
    _refresh_live_prices(portfolios, ib_positions)

    # Aggregate positions and trades with portfolio metadata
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
            entry_p = _n(pos.get("entry_price"), 0)
            current_p = _n(pos.get("current_price"), 0)
            p_shares = _n(pos.get("shares"), 0)
            p_mult = _n(pos.get("multiplier"), 1)
            # IB positions: use TWS unrealized_pnl directly to avoid currency
            # mismatch (entry_price=USD, market_price=local currency — bug #171)
            ib_upnl = pos.get("unrealized_pnl")
            if pname == "ib_live" and ib_upnl is not None:
                computed_pnl = round(float(ib_upnl), 2)
            elif pos.get("direction", "long") == "long":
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

    # OHLCV for unique open position symbols
    unique_syms = sorted({p.get("symbol", "") for p in all_positions if p.get("symbol")})
    ohlcv_data = {}
    for sym in unique_syms:
        candles = _fetch_ohlcv(sym)
        if candles:
            ohlcv_data[sym] = candles

    # Config metadata for JS
    config_meta = {"heat_threshold": 6.0}
    try:
        from src.config import get_config

        config_meta["heat_threshold"] = get_config().circuit_breakers.get(
            "portfolio_heat_max_pct", 6.0
        )
    except Exception:
        logging.getLogger(__name__).debug(
            "Could not load config for heat_threshold — using default 6.0", exc_info=True
        )

    return {
        "portfolios": portfolios,
        "metadata": metadata,
        "signals": signals,
        "all_positions": all_positions,
        "all_trades": all_trades,
        "ohlcv": ohlcv_data,
        "now": datetime.now(tz=UTC),
        # Enriched fields for client-side rendering
        "symbol_names": SYMBOL_NAMES,
        "version": _VERSION,
        "config_meta": config_meta,
        "tz_offset": _TZ_OFFSET,
    }


def collect_data() -> dict[str, Any]:
    """Wrapper that opens V4-DB (if present) and delegates to build_api_data_response.

    Phase 3a-1: prefers data/trading.db over the legacy JSON read. Falls back
    to JSON when the DB file is missing (pre-cutover or test contexts).
    """
    db_path = DATA_DIR / "trading.db"
    if db_path.exists():
        from src.persistence.trading_db import TradingDB

        db = TradingDB(path=db_path)
        try:
            return build_api_data_response(trading_db=db)
        finally:
            db.close()
    return build_api_data_response()


# ── HTTP Server ──────────────────────────────────────────────────────────

# Content Security Policy
_CSP = (
    "default-src 'self'; "
    "script-src 'self' https://cdn.jsdelivr.net https://unpkg.com; "
    "style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; "
    "connect-src 'self'"
)


class DashboardHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/" or self.path == "/index.html":
            self._serve_static_file(_STATIC_DIR / "index.html", "text/html")
        elif self.path == "/api/data":
            self._serve_api_data()
        elif self.path.startswith("/static/"):
            self._serve_static_asset()
        else:
            self.send_response(404)
            self.end_headers()

    def _serve_static_file(self, filepath: Path, content_type: str) -> None:
        """Serve a static file with security headers and optional gzip."""
        try:
            body = filepath.read_bytes()
            accept_enc = self.headers.get("Accept-Encoding", "")
            if "gzip" in accept_enc and filepath.suffix in (".html", ".css", ".js"):
                body = gzip.compress(body, compresslevel=6)
                encoding = "gzip"
            else:
                encoding = None
            self.send_response(200)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
            if encoding:
                self.send_header("Content-Encoding", encoding)
            self.send_header("Content-Length", str(len(body)))
            self._add_security_headers()
            self.end_headers()
            self.wfile.write(body)
        except FileNotFoundError:
            self.send_response(404)
            self.end_headers()
        except Exception as e:
            logging.getLogger(__name__).error("Static file error: %s", e, exc_info=True)
            self.send_response(500)
            self.end_headers()

    def _serve_static_asset(self) -> None:
        """Serve files from /static/* mapped to dashboard_static/."""
        filename = self.path[len("/static/") :]
        # Security: prevent path traversal
        if ".." in filename or filename.startswith("/"):
            self.send_response(403)
            self.end_headers()
            return
        filepath = _STATIC_DIR / filename
        # L5 fix: Verify resolved path stays within static directory
        if not filepath.resolve().is_relative_to(_STATIC_DIR.resolve()):
            self.send_response(403)
            self.end_headers()
            return
        if not filepath.exists() or not filepath.is_file():
            self.send_response(404)
            self.end_headers()
            return
        content_type = _MIME_TYPES.get(filepath.suffix, "application/octet-stream")
        self._serve_static_file(filepath, content_type)

    def _serve_api_data(self) -> None:
        """Serve /api/data JSON endpoint with gzip + ETag support."""
        try:
            data = collect_data()
            json_bytes = json.dumps(data, default=str).encode("utf-8")

            # ETag from blake2b of JSON content (faster + more secure than MD5)
            etag = '"' + hashlib.blake2b(json_bytes, digest_size=16).hexdigest() + '"'
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.end_headers()
                return

            # Gzip if client supports it
            accept_enc = self.headers.get("Accept-Encoding", "")
            if "gzip" in accept_enc:
                body = gzip.compress(json_bytes, compresslevel=6)
                encoding = "gzip"
            else:
                body = json_bytes
                encoding = None

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("ETag", etag)
            if encoding:
                self.send_header("Content-Encoding", encoding)
            self.send_header("Content-Length", str(len(body)))
            self._add_security_headers()
            self.end_headers()
            self.wfile.write(body)
        except Exception as e:
            logging.getLogger(__name__).error("API data error: %s", e, exc_info=True)
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"error": "Internal server error"}).encode())

    def _add_security_headers(self) -> None:
        """Add security headers to response."""
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", _CSP)
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Access-Control-Allow-Origin", "http://localhost:8050")

    def log_message(self, format, *args):
        # Suppress default access log noise
        pass


def _heartbeat_loop(port: int) -> None:
    """Write heartbeat entry every 30s so daemon_watchdog can detect us."""
    import os

    from src.utils.heartbeats import write_heartbeat

    while True:
        try:
            write_heartbeat(
                "dashboard",
                {
                    "daemon": "dashboard",
                    "status": "running",
                    "timestamp": datetime.now(tz=UTC).isoformat(),
                    "pid": os.getpid(),
                    "port": port,
                },
            )
        except Exception:
            logging.getLogger(__name__).debug("Failed to write dashboard heartbeat", exc_info=True)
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
        # Clean up heartbeat entry
        try:
            from src.utils.heartbeats import delete_heartbeat

            delete_heartbeat("dashboard")
        except Exception:
            pass


if __name__ == "__main__":
    main()
