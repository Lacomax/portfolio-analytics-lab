#!/usr/bin/env python3
"""
Unified Status Command
======================
All system status checks in one command.

Usage:
    python cli/status.py              # Quick overview (default)
    python cli/status.py --full       # Full cockpit view
    python cli/status.py --health     # System health check
    python cli/status.py --market     # Market conditions only
    python cli/status.py --ready      # Live trading readiness
    python cli/status.py --json       # JSON output
"""

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# H7 FIX: Load VIX thresholds from config instead of hardcoding
try:
    from src.config import get_config

    _cfg = get_config()
    VIX_LOW = _cfg.vix_thresholds.low  # 15
    VIX_ELEVATED = _cfg.vix_thresholds.elevated  # 25
    VIX_PANIC = _cfg.vix_thresholds.panic  # 35
except ImportError:
    # Fallback defaults matching config.yaml
    VIX_LOW = 15
    VIX_ELEVATED = 25
    VIX_PANIC = 35

# =============================================================================
# SHARED UTILITIES
# =============================================================================


def get_market_status() -> dict[str, Any]:
    """Get current market status."""
    try:
        from src.utils.market_hours import MarketHours, MarketType

        hours = MarketHours()

        us_status = hours.get_market_status(MarketType.US_EQUITY)
        crypto_status = hours.get_market_status(MarketType.CRYPTO)

        return {
            "us_equity": {
                "open": us_status.is_open,
                "session": us_status.current_session.value,
                "can_trade": us_status.trading_allowed,
                "reason": us_status.reason,
            },
            "crypto": {
                "open": crypto_status.is_open,
                "can_trade": crypto_status.trading_allowed,
            },
        }
    except Exception as e:
        return {"error": str(e)}


def get_database_status() -> dict[str, Any]:
    """Check database files status."""
    result = {}

    db_files = {
        "signals_db": "data/signals.db",
        "paper_trading_db": "data/paper_trading.db",
    }

    for name, path in db_files.items():
        if os.path.exists(path):
            size = os.path.getsize(path)
            result[name] = {"ok": True, "size": f"{size / 1024:.1f} KB"}
        else:
            result[name] = {"ok": False, "size": None}

    return result


def get_paper_trading_status() -> dict[str, Any]:
    """Get paper trading portfolio status."""
    try:
        from src.paper_trading.portfolio import PaperPortfolio

        p = PaperPortfolio()

        equity = p.get_equity()
        cash = p.get_cash()
        positions = p.get_open_positions()
        stats = p.get_stats()

        # H4-CLI FIX: Guard against division by zero if initial_capital is 0
        pnl = equity - p.initial_capital
        pnl_pct = (pnl / p.initial_capital * 100) if p.initial_capital > 0 else 0.0

        return {
            "equity": equity,
            "cash": cash,
            "positions": len(positions),
            "pnl": pnl,
            "pnl_pct": pnl_pct,
            "win_rate": stats.win_rate,
            "total_trades": stats.total_trades,
            "open_positions": [
                {
                    "symbol": pos.symbol,
                    "direction": pos.direction,
                    "shares": pos.shares,
                    "entry": pos.entry_price,
                }
                for pos in positions
            ],
        }
    except Exception as e:
        return {"error": str(e)}


def get_signals_status() -> dict[str, Any]:
    """Get recent signals summary."""
    try:
        from src.persistence.signal_store import SignalStore

        store = SignalStore()

        signals = store.get_recent_signals(hours=24)
        actionable = [s for s in signals if abs(s.get("score", 0)) >= 40]

        best = max(signals, key=lambda x: abs(x.get("score", 0))) if signals else None

        return {
            "total_24h": len(signals),
            "actionable": len(actionable),
            "best": {"symbol": best.get("symbol"), "score": best.get("score")}
            if best
            else None,
        }
    except Exception as e:
        return {"error": str(e)}


# =============================================================================
# STATUS MODES
# =============================================================================


def quick_status(as_json: bool = False) -> dict[str, Any]:
    """Quick system overview."""
    result = {
        "timestamp": datetime.now().isoformat(),
        "market": get_market_status(),
        "databases": get_database_status(),
        "paper_trading": get_paper_trading_status(),
        "signals": get_signals_status(),
    }

    # Determine overall status
    pt = result["paper_trading"]
    if "error" not in pt:
        result["status"] = (
            "READY"
            if result["market"].get("us_equity", {}).get("can_trade")
            or result["market"].get("crypto", {}).get("can_trade")
            else "MARKET_CLOSED"
        )
    else:
        result["status"] = "ERROR"

    if as_json:
        return result

    # Pretty print
    print("=" * 60)
    print(f"TRADEBOT STATUS - {result['timestamp'][:19]}")
    print("=" * 60)

    # Market
    m = result["market"]
    if "error" not in m:
        us = m.get("us_equity", {})
        print("\nMARKET:")
        print(
            f"  US Equity: {'OPEN' if us.get('open') else 'CLOSED'} ({us.get('session', 'unknown')})"
        )
        print(f"  Crypto: {'OPEN' if m.get('crypto', {}).get('open') else 'CLOSED'}")

    # Paper Trading
    pt = result["paper_trading"]
    if "error" not in pt:
        print("\nPAPER TRADING:")
        print(f"  Portfolio: ${pt['equity']:,.2f}")
        print(f"  Cash: ${pt['cash']:,.2f}")
        print(f"  Positions: {pt['positions']}")
        print(f"  P&L: ${pt['pnl']:,.2f} ({pt['pnl_pct']:+.2f}%)")
        print(f"  Win Rate: {pt['win_rate']:.1f}%")

    # Signals
    sig = result["signals"]
    if "error" not in sig:
        print("\nSIGNALS (24h):")
        print(f"  Total: {sig['total_24h']}")
        print(f"  Actionable: {sig['actionable']}")
        if sig["best"]:
            print(f"  Best: {sig['best']['symbol']} (score {sig['best']['score']:.0f})")

    # Databases
    db = result["databases"]
    print("\nDATABASES:")
    for name, info in db.items():
        status = f"OK ({info['size']})" if info["ok"] else "MISSING"
        print(f"  {name}: {status}")

    print(f"\n{'=' * 60}")
    print(f"STATUS: {result['status']}")
    print("=" * 60)

    return result


def full_status(as_json: bool = False, refresh: int = 0) -> dict[str, Any]:
    """Full cockpit view with all details."""
    result = quick_status(as_json=True)

    # Add more details
    pt = result.get("paper_trading", {})
    if "open_positions" in pt and pt["open_positions"]:
        result["positions_detail"] = pt["open_positions"]

    if as_json:
        return result

    # Print quick status from already-fetched result (avoid double call)
    print("=" * 60)
    print(f"TRADEBOT STATUS - {result.get('timestamp', '')[:19]}")
    print("=" * 60)
    m = result.get("market", {})
    if "error" not in m:
        us = m.get("us_equity", {})
        print("\nMARKET:")
        print(
            f"  US Equity: {'OPEN' if us.get('open') else 'CLOSED'} ({us.get('session', 'unknown')})"
        )
        print(f"  Crypto: {'OPEN' if m.get('crypto', {}).get('open') else 'CLOSED'}")
    pt = result.get("paper_trading", {})
    if "error" not in pt:
        print("\nPAPER TRADING:")
        print(f"  Portfolio: ${pt.get('equity', 0):,.2f}")
        print(f"  Cash: ${pt.get('cash', 0):,.2f}")
        print(f"  Positions: {pt.get('positions', 0)}")
        print(f"  P&L: ${pt.get('pnl', 0):,.2f} ({pt.get('pnl_pct', 0):+.2f}%)")
        print(f"  Win Rate: {pt.get('win_rate', 0):.1f}%")
    sig = result.get("signals", {})
    if "error" not in sig:
        print("\nSIGNALS (24h):")
        print(f"  Total: {sig.get('total_24h', 0)}")
        print(f"  Actionable: {sig.get('actionable', 0)}")
        best = sig.get("best")
        if best:
            print(f"  Best: {best['symbol']} (score {best['score']:.0f})")
    db = result.get("databases", {})
    if db:
        print("\nDATABASES:")
        for name, info in db.items():
            status = f"OK ({info['size']})" if info.get("ok") else "MISSING"
            print(f"  {name}: {status}")
    print(f"\n{'=' * 60}")
    print(f"STATUS: {result.get('status', 'UNKNOWN')}")
    print("=" * 60)

    # Add positions detail
    positions = pt.get("open_positions", [])
    if positions:
        print(f"\nOPEN POSITIONS ({len(positions)}):")
        print(f"{'Symbol':12} {'Dir':6} {'Shares':>10} {'Entry':>10}")
        print("-" * 42)
        for pos in positions:
            print(
                f"{pos['symbol']:12} {pos['direction']:6} {pos['shares']:>10.2f} ${pos['entry']:>9.2f}"
            )

    return result


def health_check(as_json: bool = False, fix: bool = False) -> dict[str, Any]:
    """System health check."""
    checks = {"timestamp": datetime.now().isoformat(), "checks": [], "all_ok": True}

    # Database checks
    db_status = get_database_status()
    for name, info in db_status.items():
        checks["checks"].append(
            {
                "name": f"Database: {name}",
                "ok": info["ok"],
                "detail": info["size"] if info["ok"] else "File not found",
            }
        )
        if not info["ok"]:
            checks["all_ok"] = False

    # Python imports check
    critical_imports = [
        ("src.paper_trading.portfolio", "PaperPortfolio"),
        ("src.signals.unified_scorer", "UnifiedSignalScorer"),
        ("src.market_data.live_fetcher", "LiveMarketFetcher"),
    ]

    for module, cls in critical_imports:
        try:
            mod = __import__(module, fromlist=[cls])
            getattr(mod, cls)
            checks["checks"].append(
                {"name": f"Import: {cls}", "ok": True, "detail": "Available"}
            )
        except Exception as e:
            checks["checks"].append(
                {"name": f"Import: {cls}", "ok": False, "detail": str(e)}
            )
            checks["all_ok"] = False

    # Data directory check
    data_dir = Path("data")
    if data_dir.exists():
        checks["checks"].append(
            {
                "name": "Data directory",
                "ok": True,
                "detail": f"{len(list(data_dir.glob('*')))} files",
            }
        )
    else:
        checks["checks"].append(
            {"name": "Data directory", "ok": False, "detail": "Missing"}
        )
        checks["all_ok"] = False
        if fix:
            data_dir.mkdir(exist_ok=True)

    if as_json:
        return checks

    print("=" * 60)
    print("SYSTEM HEALTH CHECK")
    print("=" * 60)

    for check in checks["checks"]:
        status = "OK" if check["ok"] else "FAIL"
        print(f"[{status:4}] {check['name']:30} {check['detail']}")

    print("=" * 60)
    print(f"OVERALL: {'ALL OK' if checks['all_ok'] else 'ISSUES FOUND'}")
    print("=" * 60)

    return checks


def market_conditions(as_json: bool = False) -> dict[str, Any]:
    """Market conditions analysis."""
    result = {"timestamp": datetime.now().isoformat(), "market": get_market_status()}

    try:
        import yfinance as yf
    except ImportError:
        logger.debug("yfinance not available for market conditions")
        return result

    # Try to get VIX
    try:
        vix = yf.Ticker("^VIX")
        hist = vix.history(period="1d")
        if not hist.empty:
            # H7 FIX: Use config VIX thresholds instead of hardcoded values
            result["vix"] = {
                "value": hist["Close"].iloc[-1],
                "level": "LOW"
                if hist["Close"].iloc[-1] < VIX_LOW
                else "NORMAL"
                if hist["Close"].iloc[-1] < VIX_ELEVATED
                else "HIGH"
                if hist["Close"].iloc[-1] < VIX_PANIC
                else "EXTREME",
            }
    except Exception as e:
        logger.debug(f"Failed to fetch VIX: {e}")
        result["vix"] = {"error": "Could not fetch VIX"}

    # Try to get SPY trend
    try:
        spy = yf.Ticker("SPY")
        hist = spy.history(period="5d")
        if len(hist) >= 2:
            change = (
                (hist["Close"].iloc[-1] - hist["Close"].iloc[0])
                / hist["Close"].iloc[0]
                * 100
            )
            result["spy"] = {
                "price": hist["Close"].iloc[-1],
                "change_5d": change,
                "trend": "BULLISH"
                if change > 1
                else "BEARISH"
                if change < -1
                else "NEUTRAL",
            }
    except Exception as e:
        logger.debug(f"Failed to fetch SPY: {e}")
        result["spy"] = {"error": "Could not fetch SPY"}

    # Trading recommendation based on VIX level
    vix_level = result.get("vix", {}).get("level", "UNKNOWN")

    if vix_level == "EXTREME":
        result["recommendation"] = "CAUTION - High volatility"
        result["size_multiplier"] = 0.5
    elif vix_level == "HIGH":
        result["recommendation"] = "REDUCE SIZE - Elevated volatility"
        result["size_multiplier"] = 0.75
    else:
        result["recommendation"] = "NORMAL - Conditions favorable"
        result["size_multiplier"] = 1.0

    if as_json:
        return result

    print("=" * 60)
    print("MARKET CONDITIONS")
    print("=" * 60)

    m = result["market"]
    if "error" not in m:
        us = m.get("us_equity", {})
        print("\nMARKET STATUS:")
        print(
            f"  US: {'OPEN' if us.get('open') else 'CLOSED'} ({us.get('session', '')})"
        )
        print(f"  Crypto: {'OPEN' if m.get('crypto', {}).get('open') else 'CLOSED'}")

    if "error" not in result.get("vix", {}):
        print(f"\nVIX: {result['vix']['value']:.2f} ({result['vix']['level']})")

    if "error" not in result.get("spy", {}):
        print(
            f"SPY: ${result['spy']['price']:.2f} ({result['spy']['change_5d']:+.2f}% 5d) - {result['spy']['trend']}"
        )

    print(f"\nRECOMMENDATION: {result['recommendation']}")
    print(f"SIZE MULTIPLIER: {result['size_multiplier']}x")
    print("=" * 60)

    return result


def live_ready_check(as_json: bool = False) -> dict[str, Any]:
    """Check if ready for live trading."""
    result = {"timestamp": datetime.now().isoformat(), "ready": False, "checks": []}

    # Minimum requirements for live trading readiness
    MIN_TRADES = 50
    MIN_WIN_RATE = 55.0

    pt = get_paper_trading_status()

    if "error" in pt:
        result["checks"].append(
            {"name": "Paper Trading Data", "ok": False, "detail": pt["error"]}
        )
        return result

    # Check trades
    trades_ok = pt["total_trades"] >= MIN_TRADES
    result["checks"].append(
        {
            "name": f"Minimum Trades (>={MIN_TRADES})",
            "ok": trades_ok,
            "detail": f"{pt['total_trades']} trades",
        }
    )

    # Check win rate
    wr_ok = pt["win_rate"] >= MIN_WIN_RATE
    result["checks"].append(
        {
            "name": f"Win Rate (>={MIN_WIN_RATE}%)",
            "ok": wr_ok,
            "detail": f"{pt['win_rate']:.1f}%",
        }
    )

    # Check P&L
    pnl_ok = pt["pnl"] > 0
    result["checks"].append(
        {"name": "Positive P&L", "ok": pnl_ok, "detail": f"${pt['pnl']:,.2f}"}
    )

    # Overall
    result["ready"] = all(c["ok"] for c in result["checks"])

    if as_json:
        return result

    print("=" * 60)
    print("LIVE TRADING READINESS CHECK")
    print("=" * 60)

    for check in result["checks"]:
        status = "PASS" if check["ok"] else "FAIL"
        print(f"[{status:4}] {check['name']:35} {check['detail']}")

    print("=" * 60)
    print(
        f"VERDICT: {'READY FOR LIVE' if result['ready'] else 'NOT READY - Keep paper trading'}"
    )
    print("=" * 60)

    return result


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified system status command",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)    Quick overview of system status
  --full       Full cockpit view with all details
  --health     System health check
  --market     Market conditions analysis
  --ready      Live trading readiness check

Examples:
  python cli/status.py              # Quick status
  python cli/status.py --full       # Full cockpit
  python cli/status.py --health     # Health check
  python cli/status.py --market     # Market conditions
  python cli/status.py --ready      # Live readiness
  python cli/status.py --json       # JSON output
        """,
    )

    parser.add_argument("--full", "-f", action="store_true", help="Full cockpit view")
    parser.add_argument(
        "--health", "-H", action="store_true", help="System health check"
    )
    parser.add_argument("--market", "-m", action="store_true", help="Market conditions")
    parser.add_argument(
        "--ready", "-r", action="store_true", help="Live trading readiness"
    )
    parser.add_argument("--json", "-j", action="store_true", help="JSON output")
    parser.add_argument(
        "--fix", action="store_true", help="Auto-fix issues (with --health)"
    )

    args = parser.parse_args()

    if args.health:
        result = health_check(as_json=args.json, fix=args.fix)
    elif args.market:
        result = market_conditions(as_json=args.json)
    elif args.ready:
        result = live_ready_check(as_json=args.json)
    elif args.full:
        result = full_status(as_json=args.json)
    else:
        result = quick_status(as_json=args.json)

    if args.json:
        print(json.dumps(result, indent=2, default=str))

    # LOW FIX: Return proper exit codes for scripting
    # For health checks, exit 1 if there are critical issues
    if args.health and isinstance(result, dict):
        checks = result.get("checks", [])
        critical_issues = [c for c in checks if not c.get("ok", True)]
        if critical_issues:
            sys.exit(1)
    sys.exit(0)


if __name__ == "__main__":
    main()
