#!/usr/bin/env python3
"""
Trading MCP Server V3 - Optimized for Paper Trader V3
======================================================

Lightweight MCP server that integrates directly with paper_trader_v3.py.
Only includes tools that are actually useful for trading operations.

Tools:
1. get_portfolio_status() - Get V3 portfolio status (all 5 portfolios)
2. get_positions() - Get current positions with P&L
3. get_signals() - Get latest scanned signals
4. get_market_regime() - Get current market regime
5. analyze_symbol(symbol) - Full analysis of a symbol
6. get_trade_history() - Recent trades from all portfolios
7. check_entry(symbol, direction) - Pre-trade check for a symbol
8. reset_portfolios() - Reset all portfolios to $10,000
9. restart_daemons(daemon) - Restart daemons after code changes
10. get_daemon_status() - Check if daemons are running
11. pause_trading() - Activate kill switch
12. resume_trading() - Deactivate kill switch
13. close_position(symbol, portfolio) - Queue position for closing
14. get_daily_analysis() - Today's performance analysis
15. get_skip_reasons(limit) - Why signals were rejected
"""

import asyncio
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

# MCP SDK imports
try:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent
    MCP_AVAILABLE = True
except ImportError:
    MCP_AVAILABLE = False
    print("MCP SDK not installed. Run: pip install mcp", file=sys.stderr)

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

# Import our modules (only the ones that work)
from src.signals.unified_scorer import UnifiedSignalScorer
from src.regime.market_regime import MarketRegimeDetector, SectorRegimeDetector
from src.calendar.trading_calendar import TradingCalendar
from src.utils.price_fetcher import get_price_fetcher

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Paths
DATA_DIR = PROJECT_ROOT / "data"
STATE_FILE = DATA_DIR / "paper_trading_v3.json"
SIGNALS_FILE = DATA_DIR / "v3_signals.json"


def read_json_file(path: Path) -> Optional[dict]:
    """Safely read a JSON file."""
    try:
        if path.exists():
            with open(path, encoding='utf-8') as f:
                return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        logger.error(f"Error reading {path}: {e}")
    return None


# All portfolio names - keep in sync with paper_trader_v3.py
ALL_PORTFOLIOS = ["aggressive", "conservative", "hybrid", "smart", "carver"]


def get_portfolio_status() -> dict:
    """Get complete V3 portfolio status."""
    state = read_json_file(STATE_FILE)
    if not state:
        return {"error": "V3 state not found. Is paper_trader_v3.py running?"}

    result = {
        "timestamp": datetime.now().isoformat(),
        "portfolios": {}
    }

    for portfolio_name in ALL_PORTFOLIOS:
        p = state.get(portfolio_name, {})

        # Use pre-calculated values from state (already updated by paper_trader_v3)
        result["portfolios"][portfolio_name] = {
            "equity": round(p.get("equity", 10000), 2),
            "cash": round(p.get("cash", 10000), 2),
            "pnl": round(p.get("total_pnl", 0), 2),
            "pnl_pct": round(p.get("pnl_pct", 0), 2),
            "positions_count": p.get("open_positions", 0),
            "trades_count": p.get("total_trades", 0),
            "wins": p.get("wins", 0),
            "losses": p.get("losses", 0),
            "win_rate": round(p.get("win_rate", 0), 1),
            "max_drawdown": round(p.get("max_drawdown", 0), 2),
            "commissions": round(p.get("total_commissions", 0), 2)
        }

    # Determine leader
    portfolios = result["portfolios"]
    leader = max(portfolios.keys(), key=lambda k: portfolios[k]["pnl"])
    result["leader"] = leader
    result["leader_pnl"] = portfolios[leader]["pnl"]

    return result


def get_positions() -> dict:
    """Get all current positions with live P&L."""
    state = read_json_file(STATE_FILE)
    if not state:
        return {"error": "V3 state not found"}

    result = {"timestamp": datetime.now().isoformat(), "positions": {}}

    for portfolio_name in ALL_PORTFOLIOS:
        p = state.get(portfolio_name, {})
        positions = p.get("position_details", [])  # Correct key name

        portfolio_positions = []
        for pos in positions:
            portfolio_positions.append({
                "symbol": pos.get("symbol"),
                "direction": pos.get("direction"),
                "entry_price": round(pos.get("entry_price", 0), 4),
                "current_price": round(pos.get("current_price", 0), 4),
                "shares": round(pos.get("shares", 0), 6),
                "pnl": round(pos.get("pnl", 0), 2),
                "pnl_pct": round(pos.get("pnl_pct", 0), 2),
                "stop_loss": round(pos.get("stop_loss", 0), 4),
                "target": round(pos.get("target", 0), 4),
                "entry_time": pos.get("entry_time", "N/A"),
                "at_breakeven": pos.get("at_breakeven", False),
                "quality": pos.get("signal_quality", "N/A"),
                "score": round(pos.get("signal_score", 0), 1)
            })

        result["positions"][portfolio_name] = portfolio_positions

    return result


def get_signals() -> dict:
    """Get latest scanned signals."""
    data = read_json_file(SIGNALS_FILE)
    if not data:
        return {"error": "No signals file found. Is paper_trader_v3.py running?"}

    signals = data.get("signals", [])
    scan_time = data.get("timestamp", "N/A")  # V3 writes 'timestamp', not 'scan_time'

    # Format signals
    formatted = []
    for s in signals[:10]:  # Top 10
        formatted.append({
            "symbol": s.get("symbol"),
            "direction": s.get("direction"),
            "score": s.get("score"),
            "quality": s.get("entry_quality"),
            "price": s.get("price"),
            "atr": s.get("atr"),
            "stop_loss": s.get("stop_loss"),
            "target": s.get("target"),
            # Portfolio acceptance flags
            "agg_ok": s.get("agg_ok", False),
            "con_ok": s.get("con_ok", False),
            "hybrid_ok": s.get("hybrid_ok", False),
            "smart_ok": s.get("smart_ok", False),
            "carver_ok": s.get("carver_ok", False)
        })

    return {
        "scan_time": scan_time,
        "signals_count": len(signals),
        "top_signals": formatted
    }


def get_market_regime() -> dict:
    """Get current market regime (global + sectors)."""
    try:
        regime_detector = MarketRegimeDetector()
        sector_detector = SectorRegimeDetector()

        # Global regime (SPY) - get_full_regime returns MarketRegimeState
        global_state = regime_detector.get_full_regime(asset_type="stocks")

        result = {
            "timestamp": datetime.now().isoformat(),
            "global": {
                "regime": global_state.trend_regime.value,
                "vix": round(global_state.vix_level, 2),
                "volatility": global_state.volatility_regime.value,
                "breadth": round(global_state.breadth_pct, 1)
            },
            "sectors": {}
        }

        # Sector regimes
        sector_proxies = [
            ("XLK", "Technology"),
            ("XLF", "Financials"),
            ("XLE", "Energy"),
            ("XLV", "Healthcare"),
            ("SMH", "Semiconductors"),
            ("XBI", "Biotech")
        ]

        for proxy, name in sector_proxies:
            try:
                regime, _ = sector_detector.get_sector_regime(proxy)
                result["sectors"][name] = regime.value
            except Exception:
                result["sectors"][name] = "N/A"

        return result
    except Exception as e:
        return {"error": f"Error getting regime: {str(e)}"}


def analyze_symbol(symbol: str) -> dict:
    """Full analysis of a symbol."""
    # Input validation
    if not symbol or not isinstance(symbol, str):
        return {"error": "Invalid symbol: must be a non-empty string"}

    symbol = symbol.strip().upper()
    if not symbol:
        return {"error": "Invalid symbol: must be a non-empty string"}

    try:
        scorer = UnifiedSignalScorer()
        price_fetcher = get_price_fetcher()
        calendar = TradingCalendar()

        # Use correct interval based on asset type (crypto uses 4h, stocks use 5m)
        interval = "4h" if symbol.endswith("-USD") else "5m"

        # Get signal
        signal = scorer.get_unified_signal(symbol, interval=interval)
        if not signal:
            return {"error": f"Could not analyze {symbol}"}

        # Get current price
        price = price_fetcher.get_price(symbol)

        # Check if it's a crypto
        is_crypto = symbol.endswith("-USD")

        # Check calendar - is_safe_to_trade returns TradingWindow
        asset_type = "crypto" if is_crypto else "stocks"
        trading_window = calendar.is_safe_to_trade(symbol, asset_type)
        can_trade = trading_window.can_trade
        calendar_reason = trading_window.reason

        result = {
            "symbol": symbol,
            "timestamp": datetime.now().isoformat(),
            "price": round(price, 4) if price else None,
            "signal": {
                "direction": signal.direction,
                "score": signal.score,
                "quality": signal.entry_quality,
                "confidence": round(signal.confidence, 2)
            },
            "levels": {
                "stop_loss": round(signal.stop_loss, 4) if signal.stop_loss else None,
                "target": round(signal.target, 4) if signal.target else None,
                "atr": round(signal.atr, 4) if signal.atr else None
            },
            "risk_reward": round(signal.risk_reward, 2) if signal.risk_reward else None,
            "calendar": {
                "can_trade": can_trade,
                "reason": calendar_reason if not can_trade else "OK"
            },
            "asset_type": "crypto" if is_crypto else "stock"
        }

        # Add regime if stock
        if not is_crypto:
            try:
                regime_detector = MarketRegimeDetector()
                regime_state = regime_detector.get_full_regime(asset_type="stocks")
                result["market_regime"] = regime_state.trend_regime.value
            except Exception:
                result["market_regime"] = "N/A"

        return result
    except Exception as e:
        return {"error": f"Error analyzing {symbol}: {str(e)}"}


def get_trade_history(limit: int = 20) -> dict:
    """Get recent trade history from all portfolios."""
    state = read_json_file(STATE_FILE)
    if not state:
        return {"error": "V3 state not found"}

    all_trades = []
    # Portfolio name abbreviations
    abbrev_map = {
        "aggressive": "AGG",
        "conservative": "CON",
        "hybrid": "HYB",
        "smart": "SMT",
        "carver": "CAR"
    }
    for portfolio_name in ALL_PORTFOLIOS:
        p = state.get(portfolio_name, {})
        trades = p.get("trades_history", [])  # Correct key name
        for t in trades:
            trade_copy = dict(t)  # Make a copy to avoid modifying original
            trade_copy["portfolio"] = abbrev_map.get(portfolio_name, portfolio_name[:3].upper())
            all_trades.append(trade_copy)

    # Sort by exit_time descending
    all_trades.sort(key=lambda x: x.get("exit_time", ""), reverse=True)

    # Format output
    formatted = []
    for t in all_trades[:limit]:
        formatted.append({
            "portfolio": t.get("portfolio"),
            "symbol": t.get("symbol"),
            "direction": t.get("direction"),
            "entry_price": round(t.get("entry_price", 0), 4),
            "exit_price": round(t.get("exit_price", 0), 4),
            "pnl": round(t.get("pnl", 0), 2),
            "pnl_pct": round(t.get("pnl_pct", 0), 2),
            "exit_reason": t.get("exit_reason", "N/A"),
            "exit_time": t.get("exit_time", "N/A")
        })

    return {
        "total_trades": len(all_trades),
        "showing": len(formatted),
        "trades": formatted
    }


async def reset_portfolios() -> dict:
    """Reset all portfolios to initial state ($10,000 each). Async to avoid blocking MCP."""
    try:
        # 1. Reset portfolios (deletes state file) - async subprocess
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(PROJECT_ROOT / "paper_trader_v3.py"), "--reset",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(PROJECT_ROOT)
        )

        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
        except asyncio.TimeoutError:
            proc.kill()
            return {"error": "Reset timed out (30s)"}

        if proc.returncode != 0:
            return {"error": f"Reset failed: {stderr.decode()}"}

        # 2. Restart the daemon - async subprocess
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(PROJECT_ROOT / "daemon_watchdog.py"), "--restart", "paper_trader_v3",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(PROJECT_ROOT)
        )

        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)
        except asyncio.TimeoutError:
            proc.kill()
            return {"error": "Restart timed out (30s)"}

        if proc.returncode != 0:
            return {"error": f"Restart failed: {stderr.decode()}"}

        # 3. Wait for daemon to initialize (non-blocking)
        await asyncio.sleep(3)

        # 4. Verify reset
        state = read_json_file(STATE_FILE)
        if state:
            portfolios_status = {}
            for pf in ALL_PORTFOLIOS:
                p = state.get(pf, {})
                portfolios_status[pf] = {
                    "equity": p.get("equity", 10000),
                    "positions": p.get("open_positions", 0),  # V3 stores count directly
                    "trades": len(p.get("trades_history", []))
                }
            return {
                "status": "success",
                "message": "All portfolios reset to $10,000",
                "portfolios": portfolios_status
            }
        else:
            # State file may not exist yet, check heartbeat
            heartbeat_file = DATA_DIR / "heartbeat_v3.json"
            heartbeat = read_json_file(heartbeat_file)
            if heartbeat:
                return {
                    "status": "success",
                    "message": "Portfolios reset, daemon starting",
                    "heartbeat": heartbeat
                }

        return {"status": "success", "message": "Portfolios reset to $10,000"}

    except Exception as e:
        return {"error": f"Reset error: {str(e)}"}


async def restart_daemons(daemon: str = "all") -> dict:
    """Restart trading daemons (fire-and-forget to avoid MCP timeout issues).

    Windows subprocess from MCP context can hang on communicate().
    Solution: Start process detached and verify via heartbeat files.
    """
    try:
        # Build command
        if daemon == "all":
            cmd = [sys.executable, str(PROJECT_ROOT / "daemon_watchdog.py"), "--restart-all"]
        else:
            cmd = [sys.executable, str(PROJECT_ROOT / "daemon_watchdog.py"), "--restart", daemon]

        # Start process detached (don't wait for completion)
        # On Windows, CREATE_NEW_PROCESS_GROUP detaches the process
        import subprocess
        if sys.platform == 'win32':
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=str(PROJECT_ROOT),
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
            )
        else:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=str(PROJECT_ROOT),
                start_new_session=True
            )

        # Give it a moment to start
        await asyncio.sleep(2)

        # Verify process started
        if proc.poll() is not None and proc.returncode != 0:
            return {"error": f"Process exited immediately with code {proc.returncode}"}

        return {
            "status": "started",
            "message": f"Restart initiated for: {daemon}",
            "pid": proc.pid,
            "note": "Use get_daemon_status to verify completion (takes ~30s)"
        }
    except Exception as e:
        return {"error": f"Restart error: {str(e)}"}


async def get_daemon_status() -> dict:
    """Get status of all trading daemons by reading heartbeat files directly (fast, no subprocess)."""
    from datetime import datetime

    HEARTBEAT_TIMEOUT = 300  # 5 minutes

    try:
        daemons = {}
        heartbeat_files = {
            'paper_trader_v3': DATA_DIR / 'heartbeat_v3.json',
            'telegram_daemon': DATA_DIR / 'heartbeat_telegram.json',
            'paper_trader_ib': DATA_DIR / 'heartbeat_ibkr.json',
        }

        for daemon_name, hb_file in heartbeat_files.items():
            if hb_file.exists():
                try:
                    hb_data = read_json_file(hb_file)
                    if hb_data:
                        last_beat = datetime.fromisoformat(hb_data.get('timestamp', ''))
                        age_seconds = (datetime.now() - last_beat).total_seconds()
                        is_healthy = age_seconds < HEARTBEAT_TIMEOUT
                        daemons[daemon_name] = {
                            'status': 'running' if is_healthy else 'stale',
                            'heartbeat_age_seconds': round(age_seconds, 1),
                            'last_status': hb_data.get('status', 'unknown')
                        }
                    else:
                        daemons[daemon_name] = {'status': 'unknown', 'error': 'empty heartbeat'}
                except Exception as e:
                    daemons[daemon_name] = {'status': 'error', 'error': str(e)}
            else:
                daemons[daemon_name] = {'status': 'no_heartbeat', 'error': 'heartbeat file not found'}

        # Summary
        all_healthy = all(d.get('status') == 'running' for d in daemons.values())

        return {
            "timestamp": datetime.now().isoformat(),
            "all_healthy": all_healthy,
            "daemons": daemons
        }
    except Exception as e:
        return {"error": f"Status error: {str(e)}"}


def pause_trading() -> dict:
    """Activate kill switch - stops all new entries."""
    try:
        kill_switch_file = PROJECT_ROOT / "STOP_TRADING"
        kill_switch_file.touch()
        return {
            "status": "success",
            "message": "Kill switch activated - no new entries will be made",
            "file": str(kill_switch_file)
        }
    except Exception as e:
        return {"error": f"Pause error: {str(e)}"}


def resume_trading() -> dict:
    """Deactivate kill switch - resume normal trading."""
    try:
        kill_switch_file = PROJECT_ROOT / "STOP_TRADING"
        if kill_switch_file.exists():
            kill_switch_file.unlink()
            return {
                "status": "success",
                "message": "Kill switch deactivated - trading resumed"
            }
        else:
            return {
                "status": "success",
                "message": "Kill switch was not active"
            }
    except Exception as e:
        return {"error": f"Resume error: {str(e)}"}


def close_position(symbol: str, portfolio: str = "all") -> dict:
    """Queue a position for closing."""
    try:
        close_file = DATA_DIR / "close_requests.json"

        # Read existing requests
        requests = []
        if close_file.exists():
            try:
                with open(close_file, encoding='utf-8') as f:
                    requests = json.load(f)
            except (json.JSONDecodeError, OSError):
                requests = []

        # Add new request
        request = {
            "symbol": symbol.upper(),
            "portfolio": portfolio.upper() if portfolio != "all" else "ALL",
            "timestamp": datetime.now().isoformat()
        }
        requests.append(request)

        # Write back
        with open(close_file, 'w', encoding='utf-8') as f:
            json.dump(requests, f, indent=2)

        return {
            "status": "queued",
            "message": f"Close request queued for {symbol} in {portfolio}",
            "request": request
        }
    except Exception as e:
        return {"error": f"Close error: {str(e)}"}


def get_daily_analysis() -> dict:
    """Get analysis of today's trading performance."""
    from collections import defaultdict

    state = read_json_file(STATE_FILE)
    if not state:
        return {"error": "State file not found"}

    today = datetime.now().date()

    # Collect today's trades
    by_portfolio = {}
    by_asset_type = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0})
    by_direction = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0})
    by_exit_reason = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0.0})

    def classify_symbol(sym):
        if "-USD" in sym:
            return "CRYPTO"
        elif sym.endswith(".L"):
            return "UK"
        elif any(sym.endswith(x) for x in [".MC", ".PA", ".MI", ".DE"]):
            return "EUROPE"
        elif any(sym.endswith(x) for x in [".T", ".HK", ".SI"]):
            return "ASIA"
        else:
            return "US"

    for pf_name in ALL_PORTFOLIOS:
        pf_data = state.get(pf_name, {})
        trades = pf_data.get("trades_history", [])

        today_trades = []
        for t in trades:
            exit_time = t.get("exit_time", "")
            if exit_time:
                try:
                    dt = datetime.fromisoformat(exit_time.replace("Z", "+00:00"))
                    if dt.date() == today:
                        today_trades.append(t)
                except (ValueError, TypeError):
                    continue

        wins = sum(1 for t in today_trades if t.get("pnl", 0) >= 0)
        losses = len(today_trades) - wins
        total_pnl = sum(t.get("pnl", 0) for t in today_trades)
        wr = (wins / len(today_trades) * 100) if today_trades else 0

        by_portfolio[pf_name] = {
            "trades": len(today_trades),
            "wins": wins,
            "losses": losses,
            "win_rate": round(wr, 1),
            "pnl": round(total_pnl, 2)
        }

        # Aggregate by asset type, direction, exit reason
        for t in today_trades:
            pnl = t.get("pnl", 0)
            is_win = pnl >= 0

            asset = classify_symbol(t.get("symbol", ""))
            by_asset_type[asset]["trades"] += 1
            by_asset_type[asset]["pnl"] += pnl
            if is_win:
                by_asset_type[asset]["wins"] += 1

            direction = t.get("direction", "long")
            by_direction[direction]["trades"] += 1
            by_direction[direction]["pnl"] += pnl
            if is_win:
                by_direction[direction]["wins"] += 1

            reason = t.get("exit_reason", "UNKNOWN")
            if "EOD" in reason:
                reason = "EOD_CLOSE"
            by_exit_reason[reason]["trades"] += 1
            by_exit_reason[reason]["pnl"] += pnl
            if is_win:
                by_exit_reason[reason]["wins"] += 1

    # Calculate win rates
    for data in by_asset_type.values():
        data["win_rate"] = round((data["wins"] / data["trades"] * 100) if data["trades"] else 0, 1)
        data["pnl"] = round(data["pnl"], 2)

    for data in by_direction.values():
        data["win_rate"] = round((data["wins"] / data["trades"] * 100) if data["trades"] else 0, 1)
        data["pnl"] = round(data["pnl"], 2)

    for data in by_exit_reason.values():
        data["win_rate"] = round((data["wins"] / data["trades"] * 100) if data["trades"] else 0, 1)
        data["pnl"] = round(data["pnl"], 2)

    # Find best/worst
    best_portfolio = max(by_portfolio.keys(), key=lambda k: by_portfolio[k]["pnl"]) if by_portfolio else None
    worst_portfolio = min(by_portfolio.keys(), key=lambda k: by_portfolio[k]["pnl"]) if by_portfolio else None

    return {
        "date": str(today),
        "by_portfolio": by_portfolio,
        "by_asset_type": dict(by_asset_type),
        "by_direction": dict(by_direction),
        "by_exit_reason": dict(by_exit_reason),
        "summary": {
            "best_portfolio": best_portfolio,
            "worst_portfolio": worst_portfolio,
            "total_trades": sum(p["trades"] for p in by_portfolio.values())
        }
    }


def get_skip_reasons(limit: int = 50) -> dict:
    """Get recent skip reasons from decisions log."""
    from collections import defaultdict

    decisions_file = DATA_DIR / "v3_decisions.jsonl"

    if not decisions_file.exists():
        return {"error": "Decisions file not found"}

    try:
        today = datetime.now().date()
        skips = []
        reason_counts = defaultdict(int)

        with open(decisions_file, encoding='utf-8') as f:
            for line in f:
                try:
                    d = json.loads(line)
                    if d.get("type") == "SKIP":
                        ts = d.get("timestamp", "")
                        if ts.startswith(str(today)):
                            reason = d.get("reason", "UNKNOWN")
                            reason_counts[reason] += 1
                            skips.append({
                                "portfolio": d.get("portfolio"),
                                "symbol": d.get("symbol"),
                                "score": round(d.get("score", 0), 1),
                                "quality": d.get("quality"),
                                "reason": reason
                            })
                except json.JSONDecodeError:
                    continue

        # Sort by frequency
        sorted_reasons = sorted(reason_counts.items(), key=lambda x: -x[1])

        return {
            "date": str(today),
            "total_skips": len(skips),
            "reason_counts": dict(sorted_reasons[:20]),
            "recent_skips": skips[-limit:] if skips else []
        }
    except Exception as e:
        return {"error": f"Error reading decisions: {str(e)}"}


def check_entry(symbol: str, direction: str = "long") -> dict:
    """Pre-trade check for a symbol (like paper_trader_v3 does)."""
    try:
        state = read_json_file(STATE_FILE)
        scorer = UnifiedSignalScorer()
        calendar = TradingCalendar()

        result = {
            "symbol": symbol,
            "direction": direction,
            "timestamp": datetime.now().isoformat(),
            "checks": {},
            "recommendation": None
        }

        # 1. Check if already in position
        for portfolio_name in ALL_PORTFOLIOS:
            p = state.get(portfolio_name, {}) if state else {}
            positions = p.get("position_details", [])
            if any(pos.get("symbol") == symbol for pos in positions):
                result["checks"]["already_in_position"] = f"Yes ({portfolio_name})"
                result["recommendation"] = "SKIP - Already in position"
                return result
        result["checks"]["already_in_position"] = "No"

        # 2. Determine asset type and interval
        is_crypto = symbol.endswith("-USD")
        asset_type = "crypto" if is_crypto else "stocks"
        interval = "4h" if is_crypto else "5m"

        # 3. Calendar check - is_safe_to_trade returns TradingWindow
        trading_window = calendar.is_safe_to_trade(symbol, asset_type)
        can_trade = trading_window.can_trade
        calendar_reason = trading_window.reason
        result["checks"]["calendar"] = "OK" if can_trade else f"BLOCKED: {calendar_reason}"

        # 4. Get signal
        signal = scorer.get_unified_signal(symbol, interval=interval)
        if not signal:
            result["checks"]["signal"] = "ERROR: Could not get signal"
            result["recommendation"] = "SKIP - No signal data"
            return result

        result["checks"]["signal"] = {
            "direction": signal.direction,
            "score": signal.score,
            "quality": signal.entry_quality
        }

        # 5. Direction match
        signal_direction = "long" if signal.score > 0 else "short"
        direction_match = signal_direction == direction.lower()
        result["checks"]["direction_match"] = "Yes" if direction_match else f"No (signal says {signal_direction})"

        # 6. Quality check
        quality_ok = signal.entry_quality in ["EXCELLENT", "GOOD"]
        result["checks"]["quality_ok"] = "Yes" if quality_ok else f"No ({signal.entry_quality})"

        # 7. Score check
        score_ok = abs(signal.score) >= 35
        result["checks"]["score_ok"] = f"Yes ({signal.score})" if score_ok else f"No ({signal.score} < 35)"

        # 8. Risk/Reward
        result["checks"]["risk_reward"] = round(signal.risk_reward, 2) if signal.risk_reward else "N/A"

        # Final recommendation
        if not can_trade:
            result["recommendation"] = f"SKIP - Calendar: {calendar_reason}"
        elif not direction_match:
            result["recommendation"] = f"SKIP - Signal direction is {signal_direction}, not {direction}"
        elif not quality_ok:
            result["recommendation"] = f"SKIP - Quality is {signal.entry_quality}, need EXCELLENT/GOOD"
        elif not score_ok:
            result["recommendation"] = f"SKIP - Score {signal.score} too low (need >= 35)"
        else:
            result["recommendation"] = "OK - Entry criteria met"
            result["entry_details"] = {
                "price": round(signal.price, 4) if signal.price else None,
                "stop_loss": round(signal.stop_loss, 4) if signal.stop_loss else None,
                "target": round(signal.target, 4) if signal.target else None
            }

        return result
    except Exception as e:
        return {"error": f"Error checking entry: {str(e)}"}


# MCP Server setup
if MCP_AVAILABLE:
    server = Server("trading-v3")

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        """List available trading tools."""
        return [
            Tool(
                name="get_portfolio_status",
                description="Get V3 portfolio status for all 5 portfolios (Aggressive, Conservative, Hybrid, Smart, Carver). Shows equity, P&L, win rate.",
                inputSchema={"type": "object", "properties": {}, "required": []}
            ),
            Tool(
                name="get_positions",
                description="Get all current open positions from all 5 portfolios with live P&L, stop loss, and target prices.",
                inputSchema={"type": "object", "properties": {}, "required": []}
            ),
            Tool(
                name="get_signals",
                description="Get latest scanned trading signals from the paper trader.",
                inputSchema={"type": "object", "properties": {}, "required": []}
            ),
            Tool(
                name="get_market_regime",
                description="Get current market regime (BULL/BEAR/SIDEWAYS) for global market and sectors.",
                inputSchema={"type": "object", "properties": {}, "required": []}
            ),
            Tool(
                name="analyze_symbol",
                description="Full analysis of a symbol including signal, levels, and calendar check.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string", "description": "Stock/crypto symbol (e.g., AAPL, BTC-USD)"}
                    },
                    "required": ["symbol"]
                }
            ),
            Tool(
                name="get_trade_history",
                description="Get recent trade history from all portfolios.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "limit": {"type": "integer", "description": "Max trades to return (default 20)"}
                    },
                    "required": []
                }
            ),
            Tool(
                name="check_entry",
                description="Pre-trade check for a symbol. Validates all entry criteria like paper_trader_v3 does.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string", "description": "Stock/crypto symbol"},
                        "direction": {"type": "string", "description": "Trade direction: long or short"}
                    },
                    "required": ["symbol"]
                }
            ),
            Tool(
                name="reset_portfolios",
                description="Reset all 5 portfolios to initial state ($10,000 each). Clears all positions and trade history.",
                inputSchema={"type": "object", "properties": {}, "required": []}
            ),
            Tool(
                name="restart_daemons",
                description="Restart trading daemons. Use after code changes.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "daemon": {"type": "string", "description": "Daemon to restart: 'all', 'paper_trader_v3', or 'telegram_daemon'"}
                    },
                    "required": []
                }
            ),
            Tool(
                name="get_daemon_status",
                description="Get status of all trading daemons (running/stopped).",
                inputSchema={"type": "object", "properties": {}, "required": []}
            ),
            Tool(
                name="pause_trading",
                description="Activate kill switch - stops all new entries. Existing positions continue to be managed.",
                inputSchema={"type": "object", "properties": {}, "required": []}
            ),
            Tool(
                name="resume_trading",
                description="Deactivate kill switch - resume normal trading.",
                inputSchema={"type": "object", "properties": {}, "required": []}
            ),
            Tool(
                name="close_position",
                description="Queue a position for closing at next cycle.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string", "description": "Symbol to close (e.g., BTC-USD, AAPL)"},
                        "portfolio": {"type": "string", "description": "Portfolio name or 'all' (default: all)"}
                    },
                    "required": ["symbol"]
                }
            ),
            Tool(
                name="get_daily_analysis",
                description="Get analysis of today's trading: performance by portfolio, asset type, direction, and exit reason.",
                inputSchema={"type": "object", "properties": {}, "required": []}
            ),
            Tool(
                name="get_skip_reasons",
                description="Get today's skip reasons - why signals were rejected.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "limit": {"type": "integer", "description": "Max skips to return (default 50)"}
                    },
                    "required": []
                }
            )
        ]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> list[TextContent]:
        """Execute a trading tool."""
        try:
            if name == "get_portfolio_status":
                result = get_portfolio_status()
            elif name == "get_positions":
                result = get_positions()
            elif name == "get_signals":
                result = get_signals()
            elif name == "get_market_regime":
                result = get_market_regime()
            elif name == "analyze_symbol":
                result = analyze_symbol(arguments.get("symbol", ""))
            elif name == "get_trade_history":
                result = get_trade_history(arguments.get("limit", 20))
            elif name == "check_entry":
                result = check_entry(
                    arguments.get("symbol", ""),
                    arguments.get("direction", "long")
                )
            elif name == "reset_portfolios":
                result = await reset_portfolios()
            elif name == "restart_daemons":
                result = await restart_daemons(arguments.get("daemon", "all"))
            elif name == "get_daemon_status":
                result = await get_daemon_status()
            elif name == "pause_trading":
                result = pause_trading()
            elif name == "resume_trading":
                result = resume_trading()
            elif name == "close_position":
                result = close_position(
                    arguments.get("symbol", ""),
                    arguments.get("portfolio", "all")
                )
            elif name == "get_daily_analysis":
                result = get_daily_analysis()
            elif name == "get_skip_reasons":
                result = get_skip_reasons(arguments.get("limit", 50))
            else:
                result = {"error": f"Unknown tool: {name}"}

            return [TextContent(type="text", text=json.dumps(result, indent=2))]
        except Exception as e:
            return [TextContent(type="text", text=json.dumps({"error": str(e)}))]


async def main():
    """Run the MCP server."""
    if not MCP_AVAILABLE:
        print("MCP SDK not available. Install with: pip install mcp")
        return

    logger.info("Starting Trading MCP Server V3...")
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
