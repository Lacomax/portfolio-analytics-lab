#!/usr/bin/env python3
"""
Unified Trade Command
=====================
All trade operations in one command.

Usage:
    python cli/trade.py                     # Show positions (default)
    python cli/trade.py check AAPL long     # Pre-trade checklist
    python cli/trade.py enter AAPL long 100 # Enter trade
    python cli/trade.py exit AAPL           # Exit position
    python cli/trade.py plan AAPL           # Quick trade plan
"""

import argparse
import json
import logging
import sys
from datetime import datetime

logger = logging.getLogger(__name__)

# Load config for thresholds
try:
    from src.config import get_config

    _cfg = get_config()
    # Position limits
    MAX_POSITION_PCT = (
        _cfg.positions.max_position_pct * 100
    )  # Convert to percentage (20%)
    # Risk/Reward settings
    MIN_RR_RATIO = _cfg.min_risk_reward  # 1.1 (from entry.min_risk_reward)
    # Default stop/target percentages (not directly in config, use ATR-based values as reference)
    DEFAULT_STOP_PCT = 1.5  # 1.5% stop loss (approximate 1x ATR for typical stocks)
    DEFAULT_TARGET_PCT = 3.0  # 3% target (2:1 R:R)
    # Market hours from config
    US_OPEN = _cfg.market_hours.us_open  # "09:30"
    US_CLOSE = _cfg.market_hours.us_close  # "16:00"
    AVOID_OPENING_MINUTES = _cfg.market_hours.avoid_opening_minutes  # 30
    AVOID_CLOSING_MINUTES = _cfg.market_hours.avoid_closing_minutes  # 30
    # L11-L15 FIX: Load argparse defaults from config
    DEFAULT_CAPITAL = _cfg._raw.get("defaults", {}).get("initial_capital", 10000)
    # Risk per trade: use carver.atr_risk_pct if available, otherwise 2.0% standard
    DEFAULT_RISK_PCT = _cfg._raw.get("carver", {}).get("atr_risk_pct", 2.0)
except ImportError:
    # Fallback defaults if config unavailable
    MAX_POSITION_PCT = 20.0
    MIN_RR_RATIO = 1.1
    DEFAULT_STOP_PCT = 1.5
    DEFAULT_TARGET_PCT = 3.0
    US_OPEN = "09:30"
    US_CLOSE = "16:00"
    AVOID_OPENING_MINUTES = 30
    AVOID_CLOSING_MINUTES = 30
    DEFAULT_CAPITAL = 10000
    DEFAULT_RISK_PCT = 2.0

# =============================================================================
# SHARED UTILITIES
# =============================================================================


def get_portfolio():
    """Get paper trading portfolio."""
    try:
        from src.paper_trading.portfolio import PaperPortfolio

        return PaperPortfolio()
    except Exception as e:
        logger.debug(f"Could not load PaperPortfolio: {e}")
        return None


def get_positions() -> list[dict]:
    """Get open positions."""
    portfolio = get_portfolio()
    if portfolio:
        return portfolio.get_open_positions()
    return []


def get_current_price(symbol: str) -> float | None:
    """Get current price for symbol."""
    try:
        import yfinance as yf

        ticker = yf.Ticker(symbol)
        data = ticker.history(period="1d")
        if not data.empty:
            return data["Close"].iloc[-1]
    except Exception as e:
        logger.debug(f"Failed to get price for {symbol}: {e}")
    return None


def get_signal(symbol: str) -> dict | None:
    """Get trading signal for symbol."""
    try:
        from src.market_data.live_fetcher import LiveMarketFetcher
        from src.signals.unified_scorer import UnifiedSignalScorer

        fetcher = LiveMarketFetcher()
        df = fetcher.get_intraday_data(symbol, interval="1h", days=60)
        if df is None or df.empty:
            return None

        scorer = UnifiedSignalScorer()
        return scorer.score(df)
    except Exception as e:
        logger.debug(f"Failed to get signal for {symbol}: {e}")
        return None


# =============================================================================
# CHECK MODE - Pre-trade checklist
# =============================================================================


def run_check(
    symbol: str,
    direction: str,
    shares: int = 100,
    entry: float = 0,
    stop: float = 0,
    target: float = 0,
    portfolio_value: float = 10000,
    as_json: bool = False,
) -> dict:
    """Run pre-trade checklist."""

    results = {
        "symbol": symbol,
        "direction": direction,
        "timestamp": datetime.now().isoformat(),
        "checks": [],
        "can_trade": True,
        "warnings": [],
        "blockers": [],
    }

    # Get current price if not provided
    # H2-CLI FIX: Don't use $100 fallback - report error instead of silent incorrect sizing
    if entry <= 0:
        entry = get_current_price(symbol)
        if not entry:
            results["blockers"].append(f"Could not fetch price for {symbol}")
            results["can_trade"] = False
            results["recommendation"] = "DO NOT TRADE"
            if as_json:
                return results
            print(f"ERROR: Could not get current price for {symbol}")
            return results

    # Default stop/target (using config-based percentages)
    stop_mult = 1 - (DEFAULT_STOP_PCT / 100)  # 0.985 for 1.5%
    target_mult = 1 + (DEFAULT_TARGET_PCT / 100)  # 1.03 for 3%
    if direction.lower() in ["long", "buy"]:
        if stop <= 0:
            stop = entry * stop_mult
        if target <= 0:
            target = entry * target_mult
    else:
        if stop <= 0:
            stop = entry * (2 - stop_mult)  # 1.015 for 1.5%
        if target <= 0:
            target = entry * (2 - target_mult)  # 0.97 for 3%

    # 1. Market Hours
    try:
        from src.utils.market_hours import MarketHours, MarketType

        hours = MarketHours()
        is_crypto = "-USD" in symbol
        market = MarketType.CRYPTO if is_crypto else MarketType.US_EQUITY
        status = hours.get_market_status(market)

        results["checks"].append(
            {
                "name": "Market Hours",
                "passed": status.trading_allowed,
                "details": status.reason,
            }
        )
        if not status.trading_allowed:
            results["blockers"].append(f"Market: {status.reason}")
            results["can_trade"] = False
    except Exception as e:
        results["checks"].append(
            {"name": "Market Hours", "passed": True, "details": str(e)}
        )

    # 2. Risk/Reward
    if direction.lower() in ["long", "buy"]:
        risk = entry - stop
        reward = target - entry
    else:
        risk = stop - entry
        reward = entry - target

    if risk > 0:
        rr = reward / risk
        # Use config value for R:R minimum (MIN_RR_RATIO from config.yaml)
        results["checks"].append(
            {
                "name": "Risk/Reward",
                "passed": rr >= MIN_RR_RATIO,
                "details": f"{rr:.2f}:1 (min {MIN_RR_RATIO}:1)",
            }
        )
        if rr < MIN_RR_RATIO:
            results["warnings"].append(f"Poor R:R: {rr:.2f}:1")

    # 3. Position Size (using config-based limit)
    trade_value = shares * entry
    position_pct = trade_value / portfolio_value * 100
    results["checks"].append(
        {
            "name": "Position Size",
            "passed": position_pct <= MAX_POSITION_PCT,
            "details": f"{position_pct:.1f}% of portfolio (max {MAX_POSITION_PCT:.0f}%)",
        }
    )
    if position_pct > MAX_POSITION_PCT:
        results["warnings"].append(f"Position too large: {position_pct:.1f}%")

    # 4. Time of Day (using config-based market hours)
    now = datetime.now()
    # Parse market hours from config
    open_hour, open_min = map(int, US_OPEN.split(":"))
    close_hour, close_min = map(int, US_CLOSE.split(":"))
    # Calculate avoid windows
    avoid_open_end = open_hour * 60 + open_min + AVOID_OPENING_MINUTES
    avoid_close_start = close_hour * 60 + close_min - AVOID_CLOSING_MINUTES
    current_minutes = now.hour * 60 + now.minute

    in_opening_avoid = current_minutes < avoid_open_end and current_minutes >= (
        open_hour * 60 + open_min
    )
    in_closing_avoid = current_minutes >= avoid_close_start and current_minutes < (
        close_hour * 60 + close_min
    )

    if in_opening_avoid or in_closing_avoid:
        results["checks"].append(
            {
                "name": "Time of Day",
                "passed": False,
                "details": f"Avoid first/last {AVOID_OPENING_MINUTES} min",
            }
        )
        results["warnings"].append("High volatility period")
    else:
        results["checks"].append(
            {"name": "Time of Day", "passed": True, "details": "OK"}
        )

    # Final recommendation
    all_passed = all(c["passed"] for c in results["checks"])
    if results["can_trade"]:
        if all_passed:
            results["recommendation"] = "PROCEED"
        elif not results["blockers"]:
            results["recommendation"] = "CAUTION"
        else:
            results["recommendation"] = "WAIT"
    else:
        results["recommendation"] = "DO NOT TRADE"

    if as_json:
        return results

    # Print
    print("=" * 50)
    print(f"PRE-TRADE CHECK: {symbol} {direction.upper()}")
    print("=" * 50)

    for check in results["checks"]:
        status = "[OK]" if check["passed"] else "[X]"
        print(f"  {status} {check['name']}: {check['details']}")

    if results["warnings"]:
        print("\nWARNINGS:")
        for w in results["warnings"]:
            print(f"  - {w}")

    if results["blockers"]:
        print("\nBLOCKERS:")
        for b in results["blockers"]:
            print(f"  ! {b}")

    print(f"\nRECOMMENDATION: {results['recommendation']}")
    print("=" * 50)

    return results


# =============================================================================
# ENTER MODE - Execute trade entry
# =============================================================================


def run_enter(
    symbol: str,
    direction: str,
    shares: int = 0,
    entry: float = 0,
    stop: float = 0,
    target: float = 0,
    portfolio_value: float = 10000,
    dry_run: bool = False,
    as_json: bool = False,
) -> dict:
    """Enter a trade."""

    # Get price if not provided
    if entry <= 0:
        entry = get_current_price(symbol)
        if not entry:
            result = {"success": False, "error": "Could not get price"}
            if as_json:
                print(json.dumps(result, indent=2))
            else:
                print(f"Error: Could not get current price for {symbol}")
            return result

    # Default stop/target
    if direction.lower() in ["long", "buy"]:
        if stop <= 0:
            stop = entry * 0.985
        if target <= 0:
            target = entry * 1.03
    else:
        if stop <= 0:
            stop = entry * 1.015
        if target <= 0:
            target = entry * 0.97

    # Calculate shares if not provided (2% risk)
    if shares <= 0:
        risk_per_share = abs(entry - stop)
        if risk_per_share > 0:
            risk_amount = portfolio_value * 0.02
            shares = int(risk_amount / risk_per_share)
        else:
            shares = 10

    result = {
        "symbol": symbol,
        "direction": direction,
        "shares": shares,
        "entry": entry,
        "stop": stop,
        "target": target,
        "executed": False,
    }

    if not dry_run:
        # C6 FIX: Require confirmation before executing real trades
        # Calculate risk for display
        if direction.lower() in ["long", "buy"]:
            risk_per_share = entry - stop
        else:
            risk_per_share = stop - entry
        total_risk = risk_per_share * shares if risk_per_share > 0 else 0

        if not as_json:
            print("\n" + "=" * 50)
            print("⚠️  TRADE CONFIRMATION REQUIRED")
            print("=" * 50)
            print(f"  Symbol: {symbol}")
            print(f"  Direction: {direction.upper()}")
            print(f"  Shares: {shares}")
            print(f"  Entry: ${entry:.2f}")
            print(f"  Stop: ${stop:.2f}")
            print(f"  Risk: ${total_risk:.2f}")
            print("=" * 50)
            confirm = input("Execute this trade? (yes/no): ").strip().lower()
            if confirm not in ["yes", "y"]:
                print("Trade cancelled.")
                result["cancelled"] = True
                return result

        try:
            portfolio = get_portfolio()
            if portfolio:
                portfolio.open_position(
                    symbol=symbol,
                    direction=direction,
                    shares=shares,
                    entry_price=entry,
                    stop_loss=stop,
                    target=target,
                )
                result["executed"] = True
        except Exception as e:
            result["error"] = str(e)

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    # Print
    print("=" * 50)
    print(f"TRADE ENTRY{' - DRY RUN' if dry_run else ''}")
    print("=" * 50)
    print(f"  Symbol: {symbol}")
    print(f"  Direction: {direction.upper()}")
    print(f"  Shares: {shares}")
    print(f"  Entry: ${entry:.2f}")
    print(f"  Stop: ${stop:.2f}")
    print(f"  Target: ${target:.2f}")

    # R:R
    if direction.lower() in ["long", "buy"]:
        risk = entry - stop
        reward = target - entry
    else:
        risk = stop - entry
        reward = entry - target

    if risk > 0:
        print(f"  R:R: {reward/risk:.2f}:1")
        print(f"  Risk: ${risk * shares:.2f}")

    if result.get("executed"):
        print("\nSTATUS: EXECUTED")
    elif dry_run:
        print("\nSTATUS: DRY RUN (not executed)")
    else:
        print(f"\nSTATUS: FAILED - {result.get('error', 'Unknown')}")

    print("=" * 50)
    return result


# =============================================================================
# EXIT MODE - Close position
# =============================================================================


def run_exit(
    symbol: str = None,
    partial: int = None,
    close_all: bool = False,
    dry_run: bool = False,
    as_json: bool = False,
) -> dict:
    """Exit position(s)."""

    positions = get_positions()

    if close_all:
        results = []
        for p in positions:
            sym = p.symbol if hasattr(p, "symbol") else p.get("symbol")
            if not dry_run:
                try:
                    portfolio = get_portfolio()
                    if portfolio:
                        portfolio.close_position(sym)
                    results.append({"symbol": sym, "closed": True})
                except Exception as e:
                    results.append({"symbol": sym, "closed": False, "error": str(e)})
            else:
                results.append({"symbol": sym, "would_close": True})

        if as_json:
            print(json.dumps(results, indent=2))
        else:
            print(
                f"{'Would close' if dry_run else 'Closed'} {len(positions)} positions"
            )
        return {"closed": len(results)}

    if not symbol:
        # Show positions
        if as_json:
            print(
                json.dumps(
                    [
                        {
                            "symbol": p.symbol
                            if hasattr(p, "symbol")
                            else p.get("symbol"),
                            "direction": p.direction
                            if hasattr(p, "direction")
                            else p.get("direction"),
                            "shares": p.shares
                            if hasattr(p, "shares")
                            else p.get("shares"),
                        }
                        for p in positions
                    ],
                    indent=2,
                )
            )
        else:
            print("=" * 50)
            print("OPEN POSITIONS")
            print("=" * 50)
            if not positions:
                print("  No open positions")
            else:
                for p in positions:
                    sym = p.symbol if hasattr(p, "symbol") else p.get("symbol")
                    dir_ = (
                        p.direction if hasattr(p, "direction") else p.get("direction")
                    )
                    shares = p.shares if hasattr(p, "shares") else p.get("shares")
                    entry = (
                        p.entry_price
                        if hasattr(p, "entry_price")
                        else p.get("entry_price", 0)
                    )
                    print(f"  {sym}: {shares} shares {dir_} @ ${entry:.2f}")
            print("=" * 50)
        return {"positions": len(positions)}

    # Close specific position
    symbol = symbol.upper()
    position = None
    for p in positions:
        sym = p.symbol if hasattr(p, "symbol") else p.get("symbol")
        if sym.upper() == symbol:
            position = p
            break

    if not position:
        result = {"success": False, "error": f"No position in {symbol}"}
        if as_json:
            print(json.dumps(result, indent=2))
        else:
            print(f"No open position in {symbol}")
        return result

    result = {"symbol": symbol, "closed": False}

    if not dry_run:
        try:
            portfolio = get_portfolio()
            if portfolio:
                portfolio.close_position(symbol, shares=partial)
                result["closed"] = True
        except Exception as e:
            result["error"] = str(e)

    if as_json:
        print(json.dumps(result, indent=2))
    else:
        if dry_run:
            print(f"Would close {symbol}")
        elif result["closed"]:
            print(f"Closed {symbol}")
        else:
            print(f"Error: {result.get('error')}")

    return result


# =============================================================================
# PLAN MODE - Quick trade planning
# =============================================================================


def run_plan(
    symbol: str,
    risk_pct: float = 2.0,
    capital: float = 10000,
    execute: bool = False,
    as_json: bool = False,
) -> dict:
    """Plan a trade with position sizing."""

    result = {
        "symbol": symbol.upper(),
        "timestamp": datetime.now().isoformat(),
        "success": False,
    }

    # Get price
    price = get_current_price(symbol)
    if not price:
        result["error"] = "Could not get price"
        if as_json:
            print(json.dumps(result, indent=2))
        return result

    result["price"] = price

    # Get signal
    signal = get_signal(symbol)
    if not signal:
        result["error"] = "Could not generate signal"
        if as_json:
            print(json.dumps(result, indent=2))
        return result

    result["score"] = signal.get("score", 0)
    result["direction"] = signal.get("direction", "NEUTRAL")
    result["entry_quality"] = signal.get("entry_quality", "N/A")

    # Determine trade params
    if signal.get("direction") in ["LONG", "STRONG_LONG"]:
        direction = "long"
        entry = signal.get("entry", price)
        stop = signal.get("stop_loss", entry * 0.985)
        target = signal.get("target", entry * 1.03)
    elif signal.get("direction") in ["SHORT", "STRONG_SHORT"]:
        direction = "short"
        entry = signal.get("entry", price)
        stop = signal.get("stop_loss", entry * 1.015)
        target = signal.get("target", entry * 0.97)
    else:
        result["recommendation"] = "NO_TRADE"
        result["success"] = True
        if as_json:
            print(json.dumps(result, indent=2))
        else:
            print(f"\n{symbol}: NEUTRAL - No trade")
        return result

    # Position sizing
    risk_amount = capital * (risk_pct / 100)
    risk_per_share = abs(entry - stop)
    shares = int(risk_amount / risk_per_share) if risk_per_share > 0 else 0

    # Max 20% position
    max_shares = int((capital * 0.20) / entry)
    if shares > max_shares:
        shares = max_shares

    # R:R
    if direction == "long":
        reward = target - entry
        risk = entry - stop
    else:
        reward = entry - target
        risk = stop - entry

    rr = reward / risk if risk > 0 else 0

    result.update(
        {
            "direction_str": direction.upper(),
            "entry": entry,
            "stop": stop,
            "target": target,
            "shares": shares,
            "position_value": shares * entry,
            "risk_amount": shares * risk_per_share,
            "risk_reward": rr,
            "success": True,
        }
    )

    # Recommendation
    score = abs(result["score"])
    quality = result["entry_quality"]

    if score >= 40 and quality in ["EXCELLENT", "GOOD"]:
        result["recommendation"] = "TRADE"
    elif score >= 25:
        result["recommendation"] = "WATCH"
    else:
        result["recommendation"] = "SKIP"

    if as_json:
        print(json.dumps(result, indent=2))
        return result

    # Print
    print("=" * 50)
    print(f"TRADE PLAN: {symbol}")
    print("=" * 50)
    print(f"  Price: ${price:.2f}")
    print(f"  Score: {result['score']:+.0f}")
    print(f"  Signal: {result['direction']}")
    print(f"  Quality: {result['entry_quality']}")
    print("-" * 50)
    print(f"  Direction: {result['direction_str']}")
    print(f"  Entry: ${entry:.2f}")
    print(f"  Stop: ${stop:.2f}")
    print(f"  Target: ${target:.2f}")
    print(f"  R:R: {rr:.2f}:1")
    print("-" * 50)
    print(f"  Shares: {shares}")
    print(f"  Value: ${result['position_value']:,.2f}")
    print(f"  Risk: ${result['risk_amount']:.2f}")
    print("-" * 50)
    print(f"  RECOMMENDATION: {result['recommendation']}")
    print("=" * 50)

    if execute and result["recommendation"] == "TRADE":
        print("\nExecuting trade...")
        run_enter(symbol, direction, shares, entry, stop, target, capital)

    return result


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified trade command",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  (default)     Show open positions
  check         Pre-trade checklist
  enter         Execute trade entry
  exit          Close position
  plan          Quick trade planning

Examples:
  python cli/trade.py                     # Show positions
  python cli/trade.py check AAPL long     # Pre-trade check
  python cli/trade.py enter TSLA short 50 # Enter trade
  python cli/trade.py exit AAPL           # Close position
  python cli/trade.py exit --all          # Close all
  python cli/trade.py plan NVDA           # Trade plan
  python cli/trade.py plan NVDA --execute # Plan and execute
        """,
    )

    parser.add_argument(
        "mode",
        nargs="?",
        default="positions",
        choices=["check", "enter", "exit", "plan", "positions"],
        help="Operation mode",
    )
    parser.add_argument("symbol", nargs="?", help="Trading symbol")
    parser.add_argument("direction", nargs="?", help="Trade direction (long/short)")
    parser.add_argument(
        "shares", nargs="?", type=int, default=0, help="Number of shares"
    )
    parser.add_argument("--entry", type=float, default=0, help="Entry price")
    parser.add_argument("--stop", type=float, default=0, help="Stop loss")
    parser.add_argument("--target", type=float, default=0, help="Target price")
    parser.add_argument(
        "--capital", type=float, default=DEFAULT_CAPITAL, help="Portfolio capital"
    )
    parser.add_argument(
        "--risk", type=float, default=DEFAULT_RISK_PCT, help="Risk per trade %%"
    )
    parser.add_argument("--partial", type=int, help="Partial close shares")
    parser.add_argument("--all", action="store_true", help="Close all positions")
    parser.add_argument("--execute", "-x", action="store_true", help="Execute trade")
    parser.add_argument("--dry-run", action="store_true", help="Simulate only")
    parser.add_argument("--json", "-j", action="store_true", help="JSON output")

    args = parser.parse_args()

    # Get capital from portfolio if available
    portfolio = get_portfolio()
    if portfolio and args.capital == 10000:
        try:
            args.capital = portfolio.get_equity()
        except Exception as e:
            logger.debug(f"Could not get portfolio equity: {e}")

    if args.mode == "check":
        if not args.symbol or not args.direction:
            print("Usage: python cli/trade.py check SYMBOL DIRECTION")
            sys.exit(2)  # LOW FIX: proper exit code for usage error
        run_check(
            args.symbol.upper(),
            args.direction,
            args.shares or 100,
            args.entry,
            args.stop,
            args.target,
            args.capital,
            args.json,
        )

    elif args.mode == "enter":
        if not args.symbol or not args.direction:
            print("Usage: python cli/trade.py enter SYMBOL DIRECTION [SHARES]")
            sys.exit(2)  # LOW FIX: proper exit code for usage error
        run_enter(
            args.symbol.upper(),
            args.direction,
            args.shares,
            args.entry,
            args.stop,
            args.target,
            args.capital,
            args.dry_run,
            args.json,
        )

    elif args.mode == "exit":
        run_exit(
            args.symbol.upper() if args.symbol else None,
            args.partial,
            args.all,
            args.dry_run,
            args.json,
        )

    elif args.mode == "plan":
        if not args.symbol:
            print("Usage: python cli/trade.py plan SYMBOL")
            sys.exit(2)  # LOW FIX: proper exit code for usage error
        run_plan(args.symbol.upper(), args.risk, args.capital, args.execute, args.json)

    else:  # positions
        run_exit(as_json=args.json)

    # LOW FIX: Return proper exit code for success
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nOperation cancelled")
        sys.exit(130)  # Standard exit code for SIGINT
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)
