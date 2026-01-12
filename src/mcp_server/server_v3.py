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
"""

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
    scan_time = data.get("scan_time", "N/A")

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


def reset_portfolios() -> dict:
    """Reset all portfolios to initial state ($10,000 each)."""
    import subprocess
    import time

    try:
        # 1. Reset portfolios (deletes state file)
        result = subprocess.run(
            ["python", str(PROJECT_ROOT / "paper_trader_v3.py"), "--reset"],
            capture_output=True,
            text=True,
            cwd=str(PROJECT_ROOT)
        )

        if result.returncode != 0:
            return {"error": f"Reset failed: {result.stderr}"}

        # 2. Restart the daemon
        result = subprocess.run(
            ["python", str(PROJECT_ROOT / "daemon_watchdog.py"), "--restart", "paper_trader_v3"],
            capture_output=True,
            text=True,
            cwd=str(PROJECT_ROOT)
        )

        if result.returncode != 0:
            return {"error": f"Restart failed: {result.stderr}"}

        # 3. Wait for daemon to initialize
        time.sleep(3)

        # 4. Verify reset
        state = read_json_file(STATE_FILE)
        if state:
            portfolios_status = {}
            for pf in ALL_PORTFOLIOS:
                p = state.get(pf, {})
                portfolios_status[pf] = {
                    "equity": p.get("equity", 10000),
                    "positions": len(p.get("positions", {})),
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
                result = reset_portfolios()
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
