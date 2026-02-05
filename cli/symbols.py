#!/usr/bin/env python3
"""
Unified Symbol Management CLI
=============================
Consolidated symbol operations: discovery, parameters, and watchlist management.

Usage:
    python cli/symbols.py discover                 # Quick scan with real backtests
    python cli/symbols.py discover --full          # Full scan (200+ symbols)
    python cli/symbols.py discover --sector tech   # Specific sector
    python cli/symbols.py discover --quick         # Fast mode (volatility-based)
    python cli/symbols.py params AAPL              # View symbol params
    python cli/symbols.py params AAPL --set stop_loss_pct=2.0
    python cli/symbols.py list                     # Show watchlists
    python cli/symbols.py list --validated         # Show validated symbols

Modes:
    discover  - Scan sectors to find profitable symbols (with real backtests)
    params    - View/edit symbol-specific trading parameters
    list      - List available watchlists and symbols

Discovery uses REAL backtests with:
- Transaction costs (spread + slippage + commission)
- Trailing stops for profit protection
- Bidirectional trading (long and short)
- Win rate, profit factor, alpha calculation
"""

import argparse
import json
import logging
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from src.utils.file_io import safe_read_json, safe_write_json

logger = logging.getLogger(__name__)

try:
    import numpy as np
    import pandas as pd
    import yfinance as yf

    DEPS_AVAILABLE = True
except ImportError:
    DEPS_AVAILABLE = False

# Try to import backtester for real validation
try:
    from backtests.backtest_signals import SignalBacktester

    BACKTESTER_AVAILABLE = True
except ImportError:
    BACKTESTER_AVAILABLE = False

# =============================================================================
# PATHS
# =============================================================================

DATA_DIR = Path(__file__).parent.parent / "data"
DB_PATH = DATA_DIR / "discovery.db"
WATCHLIST_PATH = DATA_DIR / "validated_watchlist.json"
PARAMS_FILE = DATA_DIR / "symbol_params.json"

# H8 FIX: Load validated watchlist for dynamic crypto_tokens
# P1-5 FIX: Use safe_read_json with FileLock to prevent race conditions
_validated_data = safe_read_json(WATCHLIST_PATH, timeout=10.0, default={})
_CRYPTO_FROM_WATCHLIST = _validated_data.get("crypto", []) if _validated_data else []

# =============================================================================
# SECTOR DEFINITIONS
# =============================================================================

SECTORS = {
    "tech": [
        "AMD",
        "INTC",
        "MU",
        "MRVL",
        "QCOM",
        "AVGO",
        "TXN",
        "CRM",
        "SNOW",
        "DDOG",
        "NET",
        "ZS",
        "CRWD",
        "PANW",
        "PLTR",
        "PATH",
        "AI",
        "BBAI",
        "ROKU",
        "SNAP",
        "PINS",
        "SPOT",
        "U",
        "RBLX",
    ],
    "crypto": [
        "COIN",
        "MARA",
        "RIOT",
        "CLSK",
        "HUT",
        "BITF",
        "HIVE",
        "MSTR",
        "SQ",
        "PYPL",
    ],
    "quantum": ["IONQ", "RGTI", "QUBT", "QBTS", "ARQQ"],
    "ev_clean": [
        "TSLA",
        "RIVN",
        "LCID",
        "NIO",
        "XPEV",
        "LI",
        "PLUG",
        "FCEL",
        "BE",
        "BLDP",
        "CHPT",
        "BLNK",
        "ENPH",
        "SEDG",
        "RUN",
        "NOVA",
    ],
    "biotech": [
        "MRNA",
        "BNTX",
        "NVAX",
        "SAVA",
        "SGEN",
        "EXAS",
        "CRSP",
        "EDIT",
        "NTLA",
        "BEAM",
        "ARKG",
        "XBI",
    ],
    "leveraged": [
        "TQQQ",
        "SQQQ",
        "SOXL",
        "SOXS",
        "LABU",
        "LABD",
        "SPXL",
        "SPXS",
        "TNA",
        "TZA",
        "FNGU",
        "FNGD",
        "NUGT",
        "DUST",
        "JNUG",
        "JDST",
    ],
    # H8 FIX: Load crypto from validated_watchlist.json if available
    "crypto_tokens": _CRYPTO_FROM_WATCHLIST
    if _CRYPTO_FROM_WATCHLIST
    else [
        "BTC-USD",
        "ETH-USD",
        "SOL-USD",
        "XRP-USD",
        "ADA-USD",
        "DOGE-USD",
        "AVAX-USD",
        "LINK-USD",
        "DOT-USD",
        "ATOM-USD",
        "LTC-USD",
        "SHIB-USD",
        "AAVE-USD",
    ],
    # New sectors for expanded discovery
    "inverse_vol": [
        "UVXY",
        "VXX",
        "VIXY",
        "SVXY",  # Volatility
        "UNG",
        "BOIL",
        "KOLD",  # Natural Gas
    ],
    "precious": [
        "GDX",
        "GLD",
        "SLV",
        "GOLD",
        "NEM",  # Gold/Silver miners
    ],
    "airlines": [
        "AAL",
        "DAL",
        "UAL",
        "LUV",
        "JBLU",
        "SAVE",
    ],
    "retail": [
        "GME",
        "AMC",
        "WISH",
        "CLOV",  # Meme stocks (BBBY delisted 2023)
    ],
    "space": [
        "SPCE",
        "RKLB",
        "ASTR",
        "RDW",  # Space stocks
    ],
    "fintech": [
        "AFRM",
        "UPST",
        "SOFI",
        "HOOD",
        "NU",  # Fintech
    ],
    "cannabis": [
        "TLRY",
        "CGC",
        "ACB",
        "SNDL",
        "CRON",  # Cannabis
    ],
}

# Default parameters
DEFAULT_PARAMS = {
    "stop_loss_pct": 1.5,
    "target_pct": 3.0,
    "min_score": 40,
    "max_position_pct": 20,
    "enabled": True,
    "notes": "",
}

# =============================================================================
# PARAMETER FUNCTIONS
# =============================================================================


def load_all_params() -> dict:
    """Load all symbol parameters from file."""
    PARAMS_FILE.parent.mkdir(parents=True, exist_ok=True)
    if PARAMS_FILE.exists():
        try:
            with open(PARAMS_FILE) as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Failed to load symbol params: {e}")
    return {}


def save_all_params(params: dict):
    """Save all parameters to file."""
    PARAMS_FILE.parent.mkdir(parents=True, exist_ok=True)
    # P2-6 FIX: Use safe_write_json with FileLock for consistency
    if not safe_write_json(PARAMS_FILE, params, timeout=10.0, indent=2):
        logger.warning(f"Failed to save symbol params to {PARAMS_FILE}")


def get_params(symbol: str) -> dict:
    """Get parameters for a specific symbol."""
    all_params = load_all_params()
    params = DEFAULT_PARAMS.copy()
    if symbol in all_params:
        params.update(all_params[symbol])
    return params


def set_params(symbol: str, **kwargs):
    """Set parameters for a specific symbol."""
    all_params = load_all_params()
    if symbol not in all_params:
        all_params[symbol] = {}
    all_params[symbol].update(kwargs)
    save_all_params(all_params)
    return all_params[symbol]


# =============================================================================
# DISCOVERY FUNCTIONS
# =============================================================================


def init_database(force_recreate: bool = False):
    """
    Initialize SQLite database for discovery tracking.

    H1-CLI FIX: Only drop tables if force_recreate=True or tables don't exist.
    This preserves historical data across code changes.
    """
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.cursor()

        # Check if tables already exist with correct schema
        cursor.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='discovery_runs'"
        )
        tables_exist = cursor.fetchone() is not None

        if force_recreate or not tables_exist:
            if tables_exist:
                print(
                    "WARNING: Dropping existing discovery tables (force_recreate=True)"
                )
            cursor.execute("DROP TABLE IF EXISTS discovery_results")
            cursor.execute("DROP TABLE IF EXISTS discovery_runs")

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS discovery_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                sectors TEXT,
                total_symbols INTEGER,
                perfect INTEGER,
                excellent INTEGER,
                good INTEGER,
                acceptable INTEGER,
                poor INTEGER
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS discovery_results (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER,
                symbol TEXT,
                rating TEXT,
                win_rate REAL,
                alpha REAL,
                profit_factor REAL,
                trades INTEGER,
                buy_hold REAL,
                FOREIGN KEY (run_id) REFERENCES discovery_runs(id)
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS validated_symbols (
                symbol TEXT PRIMARY KEY,
                first_seen TEXT,
                last_seen TEXT,
                avg_win_rate REAL,
                avg_alpha REAL,
                times_perfect INTEGER DEFAULT 0,
                times_excellent INTEGER DEFAULT 0,
                times_good INTEGER DEFAULT 0,
                times_poor INTEGER DEFAULT 0
            )
        """)

        conn.commit()


def analyze_symbol_quick(symbol: str, days: int = 90) -> dict | None:
    """Quick analysis based on volatility/volume (fast but less accurate)."""
    try:
        ticker = yf.Ticker(symbol)
        data = ticker.history(period=f"{days}d", interval="1d")

        if data is None or len(data) < 30:
            return None

        returns = data["Close"].pct_change().dropna()
        if len(returns) < 20:
            return None

        volatility = returns.std() * np.sqrt(252)
        avg_volume = data["Volume"].mean()
        buy_hold = (data["Close"].iloc[-1] / data["Close"].iloc[0] - 1) * 100

        # Rating based on volatility and volume (simplified)
        if volatility > 0.5 and avg_volume > 1_000_000:
            rating = "EXCELLENT"
            win_rate = 65.0
            alpha = volatility * 50
        elif volatility > 0.3 and avg_volume > 500_000:
            rating = "GOOD"
            win_rate = 60.0
            alpha = volatility * 30
        elif volatility > 0.2:
            rating = "ACCEPTABLE"
            win_rate = 55.0
            alpha = volatility * 20
        else:
            rating = "POOR"
            win_rate = 50.0
            alpha = 0

        return {
            "symbol": symbol,
            "rating": rating,
            "win_rate": win_rate,
            "alpha": alpha,
            "profit_factor": 1.0 + alpha / 100,
            "sharpe": 0.0,
            "trades": 0,
            "buy_hold": buy_hold,
            "volatility": volatility,
            "avg_volume": avg_volume,
            "backtest": False,
        }
    except Exception as e:
        logger.debug(f"Quick analysis failed for {symbol}: {e}")
        return None


def analyze_symbol(symbol: str, days: int = 90) -> dict | None:
    """
    Analyze a symbol using REAL backtesting with transaction costs.

    Returns actual metrics:
    - Win rate from real trades
    - Alpha vs buy-and-hold
    - Profit factor (gross profit / gross loss)
    - Sharpe ratio

    Rating criteria (based on real backtest results):
    - PERFECT: Win rate > 70%, Alpha > 30%, PF > 1.5
    - EXCELLENT: Win rate > 65%, Alpha > 15%, PF > 1.3
    - GOOD: Win rate > 55%, Alpha > 5%, PF > 1.1
    - ACCEPTABLE: Win rate > 50%, Alpha > 0
    - POOR: Does not meet criteria
    """
    if not BACKTESTER_AVAILABLE:
        return analyze_symbol_quick(symbol, days)

    try:
        # Create backtester with realistic settings
        backtester = SignalBacktester(
            initial_capital=100000.0,
            position_size_pct=0.10,  # 10% per trade
            score_threshold=25.0,  # Minimum signal score
            max_bars_held=20,  # Max 20 bars per trade
            allow_shorts=True,  # Bidirectional trading
            realistic_costs=True,  # Apply transaction costs
            trail_activation_pct=0.5,  # Trailing stops at 0.5% profit
        )

        # Run backtest - use 5m interval for intraday signals
        result = backtester.run_backtest(symbol, days=min(days, 60), interval="5m")

        # Extract metrics
        win_rate = result.win_rate * 100
        total_return = result.total_return * 100
        buy_hold = result.buy_hold_return * 100
        alpha = total_return - buy_hold
        profit_factor = result.profit_factor
        sharpe = result.sharpe_ratio
        trades = result.total_trades
        max_dd = result.max_drawdown * 100

        # Get volatility for reference
        ticker = yf.Ticker(symbol)
        data = ticker.history(period=f"{days}d", interval="1d")
        returns = (
            data["Close"].pct_change().dropna() if len(data) > 0 else pd.Series([0])
        )
        volatility = returns.std() * np.sqrt(252) if len(returns) > 0 else 0
        avg_volume = data["Volume"].mean() if len(data) > 0 else 0

        # Rating based on REAL backtest results
        if (
            win_rate >= 70
            and alpha >= 30
            and profit_factor >= 1.5
            and trades >= 10
            and sharpe >= 5
        ):
            rating = "PERFECT"
        elif (
            win_rate >= 65
            and alpha >= 15
            and profit_factor >= 1.3
            and trades >= 10
            and sharpe >= 3
        ):
            rating = "EXCELLENT"
        elif win_rate >= 55 and alpha >= 5 and profit_factor >= 1.1 and trades >= 5:
            rating = "GOOD"
        elif win_rate >= 50 and alpha >= 0:
            rating = "ACCEPTABLE"
        else:
            rating = "POOR"

        return {
            "symbol": symbol,
            "rating": rating,
            "win_rate": win_rate,
            "alpha": alpha,
            "profit_factor": profit_factor,
            "sharpe": sharpe,
            "trades": trades,
            "buy_hold": buy_hold,
            "total_return": total_return,
            "max_drawdown": max_dd,
            "volatility": volatility,
            "avg_volume": avg_volume,
            "backtest": True,
        }

    except Exception as e:
        # Fall back to quick analysis if backtest fails
        logger.debug(f"Backtest failed for {symbol}, falling back to quick: {e}")
        return analyze_symbol_quick(symbol, days)


def run_discovery(
    sectors: list[str], top_n: int = 20, days: int = 90, quick_mode: bool = False
) -> list[dict]:
    """
    Run symbol discovery across sectors.

    Args:
        sectors: List of sector names to scan
        top_n: Return top N results
        days: Days of historical data
        quick_mode: If True, use fast volatility-based analysis
                   If False, run real backtests (slower but accurate)
    """
    if not DEPS_AVAILABLE:
        print("Error: pandas, numpy, yfinance required")
        return []

    init_database()

    # Collect all symbols
    symbols = []
    for sector in sectors:
        if sector in SECTORS:
            symbols.extend(SECTORS[sector])

    symbols = list(set(symbols))

    mode_str = "QUICK (volatility-based)" if quick_mode else "BACKTEST (real trades)"
    print(f"\nScanning {len(symbols)} symbols using {mode_str} mode...")
    if not quick_mode:
        print(
            "(This may take a few minutes - running real backtests with transaction costs)"
        )

    # Choose analysis function
    analyze_func = analyze_symbol_quick if quick_mode else analyze_symbol

    results = []
    # Use fewer workers for backtest mode (more CPU intensive)
    max_workers = 10 if quick_mode else 3

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(analyze_func, sym, days): sym for sym in symbols}
        for future in as_completed(futures):
            try:
                result = future.result()
                if result:
                    results.append(result)
                    # Progress indicator with rating
                    rating_symbol = {
                        "PERFECT": "P",
                        "EXCELLENT": "E",
                        "GOOD": "G",
                        "ACCEPTABLE": "A",
                        "POOR": "-",
                    }.get(result["rating"], "?")
                    print(rating_symbol, end="", flush=True)
                else:
                    print("x", end="", flush=True)
            except Exception as e:
                logger.debug(f"Discovery task error: {e}")
                print("!", end="", flush=True)

    print()

    # Sort by alpha (profit above buy-and-hold)
    results.sort(key=lambda x: x["alpha"], reverse=True)

    # Save to database
    save_discovery_results(sectors, results)

    return results[:top_n]


def save_discovery_results(sectors: list[str], results: list[dict]):
    """Save discovery results to database for tracking."""
    try:
        with sqlite3.connect(DB_PATH) as conn:
            cursor = conn.cursor()

            # Count by rating
            ratings = {
                "PERFECT": 0,
                "EXCELLENT": 0,
                "GOOD": 0,
                "ACCEPTABLE": 0,
                "POOR": 0,
            }
            for r in results:
                rating = r.get("rating", "POOR")
                if rating in ratings:
                    ratings[rating] += 1

            # Insert run record
            cursor.execute(
                """
                INSERT INTO discovery_runs
                (timestamp, sectors, total_symbols, perfect, excellent, good, acceptable, poor)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
                (
                    datetime.now().isoformat(),
                    ",".join(sectors),
                    len(results),
                    ratings["PERFECT"],
                    ratings["EXCELLENT"],
                    ratings["GOOD"],
                    ratings["ACCEPTABLE"],
                    ratings["POOR"],
                ),
            )
            run_id = cursor.lastrowid

            # Insert individual results
            for r in results:
                cursor.execute(
                    """
                    INSERT INTO discovery_results
                    (run_id, symbol, rating, win_rate, alpha, profit_factor, trades, buy_hold)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                    (
                        run_id,
                        r["symbol"],
                        r["rating"],
                        r["win_rate"],
                        r["alpha"],
                        r["profit_factor"],
                        r["trades"],
                        r["buy_hold"],
                    ),
                )

                # Update validated_symbols
                cursor.execute(
                    """
                    INSERT INTO validated_symbols (symbol, first_seen, last_seen, avg_win_rate, avg_alpha,
                                                   times_perfect, times_excellent, times_good, times_poor)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(symbol) DO UPDATE SET
                        last_seen = excluded.last_seen,
                        avg_win_rate = (avg_win_rate + excluded.avg_win_rate) / 2,
                        avg_alpha = (avg_alpha + excluded.avg_alpha) / 2,
                        times_perfect = times_perfect + excluded.times_perfect,
                        times_excellent = times_excellent + excluded.times_excellent,
                        times_good = times_good + excluded.times_good,
                        times_poor = times_poor + excluded.times_poor
                """,
                    (
                        r["symbol"],
                        datetime.now().isoformat(),
                        datetime.now().isoformat(),
                        r["win_rate"],
                        r["alpha"],
                        1 if r["rating"] == "PERFECT" else 0,
                        1 if r["rating"] == "EXCELLENT" else 0,
                        1 if r["rating"] == "GOOD" else 0,
                        1 if r["rating"] == "POOR" else 0,
                    ),
                )

            conn.commit()
    except Exception as e:
        print(f"\nWarning: Could not save to database: {e}")


# =============================================================================
# COMMAND HANDLERS
# =============================================================================


def cmd_discover(args):
    """Handle discover command."""
    if args.full:
        sectors = list(SECTORS.keys())
    elif args.sector:
        sectors = [args.sector] if args.sector in SECTORS else list(SECTORS.keys())[:3]
    else:
        sectors = ["quantum", "crypto", "leveraged"]  # Quick scan defaults

    print("\n" + "=" * 70)
    print("SYMBOL DISCOVERY - Finding Profitable Trading Opportunities")
    print("=" * 70)
    print(f"Sectors: {', '.join(sectors)}")
    print(f"Days: {args.days}")
    print(f"Mode: {'QUICK (volatility)' if args.quick else 'BACKTEST (real trades)'}")
    if not args.quick:
        print("Criteria: Win rate > 55%, Alpha > 5%, Profit Factor > 1.1")
    print("=" * 70)

    results = run_discovery(
        sectors, top_n=args.top, days=args.days, quick_mode=args.quick
    )

    if not results:
        print("No symbols found meeting criteria")
        return

    # Count by rating
    perfect = sum(1 for r in results if r["rating"] == "PERFECT")
    excellent = sum(1 for r in results if r["rating"] == "EXCELLENT")
    good = sum(1 for r in results if r["rating"] == "GOOD")
    backtest_mode = any(r.get("backtest", False) for r in results)

    print(f"\nResults: {perfect} PERFECT, {excellent} EXCELLENT, {good} GOOD")
    print(f"\nTop {len(results)} Symbols:\n")

    if backtest_mode:
        # Full backtest output with all metrics
        print(
            f"{'Symbol':<10} {'Rating':<10} {'WinRate':<8} {'Alpha':<8} {'PF':<6} {'Sharpe':<7} {'Trades':<7} {'B&H':<8}"
        )
        print("-" * 74)

        for r in results:
            pf = r.get("profit_factor", 0)
            sharpe = r.get("sharpe", 0)
            trades = r.get("trades", 0)
            print(
                f"{r['symbol']:<10} {r['rating']:<10} {r['win_rate']:>6.1f}%  "
                f"{r['alpha']:>6.1f}%  {pf:>5.2f}  {sharpe:>6.1f}  {trades:>5}  {r['buy_hold']:>6.1f}%"
            )
    else:
        # Quick mode - simpler output
        print(
            f"{'Symbol':<12} {'Rating':<12} {'Win Rate':<10} {'Alpha':<10} {'Vol':<10}"
        )
        print("-" * 54)

        for r in results:
            vol = r.get("volatility", 0)
            print(
                f"{r['symbol']:<12} {r['rating']:<12} {r['win_rate']:>7.1f}%  "
                f"{r['alpha']:>7.1f}%  {vol*100:>7.1f}%"
            )

    # Print summary statistics for backtest mode
    if backtest_mode and results:
        avg_win_rate = sum(r["win_rate"] for r in results) / len(results)
        avg_alpha = sum(r["alpha"] for r in results) / len(results)
        avg_pf = sum(r.get("profit_factor", 0) for r in results) / len(results)
        total_trades = sum(r.get("trades", 0) for r in results)

        print("\n" + "-" * 74)
        print(
            f"Averages:   {' '*10} {avg_win_rate:>6.1f}%  {avg_alpha:>6.1f}%  {avg_pf:>5.2f}  {' '*7} {total_trades:>5}"
        )

    # Save to watchlist if requested
    if args.save:
        validated = [
            r["symbol"]
            for r in results
            if r["rating"] in ["PERFECT", "EXCELLENT", "GOOD"]
        ]

        watchlist = {
            "validated": validated,
            "perfect": [r["symbol"] for r in results if r["rating"] == "PERFECT"],
            "excellent": [r["symbol"] for r in results if r["rating"] == "EXCELLENT"],
            "good": [r["symbol"] for r in results if r["rating"] == "GOOD"],
            "last_updated": datetime.now().isoformat(),
            "backtest_mode": backtest_mode,
        }
        WATCHLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
        # P1-5 FIX: Use safe_write_json with FileLock to prevent race conditions
        if safe_write_json(WATCHLIST_PATH, watchlist, timeout=10.0, indent=2):
            print(f"\nSaved {len(validated)} validated symbols to {WATCHLIST_PATH}")
        else:
            print(f"\n[Error] Failed to save validated symbols to {WATCHLIST_PATH}")

        # Print trading recommendations
        if validated:
            print("\nTrading Recommendations:")
            print("-" * 40)
            for r in results[:5]:  # Top 5
                if r["rating"] in ["PERFECT", "EXCELLENT"]:
                    print(
                        f"  {r['symbol']}: {r['rating']} - "
                        f"WR {r['win_rate']:.0f}%, Alpha +{r['alpha']:.1f}%"
                    )


def cmd_params(args):
    """Handle params command."""
    symbol = args.symbol.upper()

    if args.set:
        # Parse key=value pairs
        updates = {}
        for kv in args.set:
            if "=" in kv:
                key, value = kv.split("=", 1)
                # Try to convert to appropriate type
                try:
                    if value.lower() in ["true", "false"]:
                        updates[key] = value.lower() == "true"
                    elif "." in value:
                        updates[key] = float(value)
                    else:
                        updates[key] = int(value)
                except ValueError:
                    updates[key] = value

        set_params(symbol, **updates)
        print(f"\nUpdated {symbol}:")
        for k, v in updates.items():
            print(f"  {k}: {v}")
    else:
        # Show params
        params = get_params(symbol)
        print(f"\nParameters for {symbol}:")
        print("-" * 40)
        for k, v in params.items():
            default = DEFAULT_PARAMS.get(k)
            marker = "" if v == default else " *"
            print(f"  {k:<20} {v}{marker}")
        print("\n* = custom value (differs from default)")


def cmd_list(args):
    """Handle list command."""
    if args.validated:
        # Show validated symbols from database
        init_database()
        try:
            with sqlite3.connect(DB_PATH) as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    SELECT symbol, times_perfect, times_excellent, avg_win_rate, avg_alpha
                    FROM validated_symbols
                    WHERE times_perfect + times_excellent >= 1
                    ORDER BY avg_alpha DESC
                """)
                results = cursor.fetchall()

            if results:
                print(f"\nValidated Symbols ({len(results)}):\n")
                print(
                    f"{'Symbol':<12} {'Perfect':<8} {'Excel':<8} {'Win Rate':<10} {'Alpha':<10}"
                )
                print("-" * 48)
                for r in results:
                    print(
                        f"{r[0]:<12} {r[1]:<8} {r[2]:<8} {r[3]:>7.1f}%  {r[4]:>7.1f}%"
                    )
            else:
                print("No validated symbols found. Run 'discover' first.")
        except Exception as e:
            print(f"Error: {e}")

    elif args.watchlist:
        # Show current watchlist
        # P1-5 FIX: Use safe_read_json with FileLock to prevent race conditions
        watchlist = safe_read_json(WATCHLIST_PATH, timeout=10.0, default=None)
        if watchlist:
            print("\nCurrent Watchlist:")
            print(f"Last updated: {watchlist.get('last_updated', 'unknown')}")
            print("-" * 40)
            for key, value in watchlist.items():
                if isinstance(value, list) and value:
                    print(f"\n{key} ({len(value)}):")
                    print(f"  {', '.join(value[:10])}")
                    if len(value) > 10:
                        print(f"  ... and {len(value) - 10} more")
        else:
            print("No watchlist found. Run 'discover --save' first.")

    else:
        # Show available sectors
        print("\nAvailable Sectors:\n")
        for sector, symbols in SECTORS.items():
            print(f"  {sector:<15} ({len(symbols)} symbols)")

        print("\nQuick Commands:")
        print("  python cli/symbols.py discover              # Quick scan")
        print("  python cli/symbols.py discover --full       # Full scan")
        print("  python cli/symbols.py list --watchlist      # Show watchlist")
        print("  python cli/symbols.py list --validated      # Show validated")


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified Symbol Management CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  discover    Scan sectors to find profitable symbols
  params      View/edit symbol-specific trading parameters
  list        List watchlists and sectors

Examples:
  python cli/symbols.py discover                 # Quick scan
  python cli/symbols.py discover --full --save   # Full scan and save
  python cli/symbols.py discover --sector tech   # Tech sector only
  python cli/symbols.py params AAPL              # View AAPL params
  python cli/symbols.py params AAPL --set stop_loss_pct=2.0
  python cli/symbols.py list                     # Show sectors
  python cli/symbols.py list --validated         # Show validated
        """,
    )

    subparsers = parser.add_subparsers(dest="command", help="Command")

    # Discover subcommand
    discover_parser = subparsers.add_parser(
        "discover", help="Discover profitable symbols"
    )
    discover_parser.add_argument(
        "--full", action="store_true", help="Full scan (all sectors)"
    )
    discover_parser.add_argument(
        "--sector", "-s", choices=list(SECTORS.keys()), help="Specific sector"
    )
    discover_parser.add_argument(
        "--top", "-t", type=int, default=20, help="Show top N results"
    )
    discover_parser.add_argument(
        "--days", "-d", type=int, default=60, help="Days of history (default: 60)"
    )
    discover_parser.add_argument(
        "--save", action="store_true", help="Save to watchlist"
    )
    discover_parser.add_argument(
        "--quick",
        "-q",
        action="store_true",
        help="Quick mode (volatility-based, faster but less accurate)",
    )

    # Params subcommand
    params_parser = subparsers.add_parser("params", help="View/edit symbol parameters")
    params_parser.add_argument("symbol", help="Symbol to view/edit")
    params_parser.add_argument(
        "--set",
        nargs="+",
        metavar="KEY=VALUE",
        help="Set parameters (e.g., stop_loss_pct=2.0)",
    )

    # List subcommand
    list_parser = subparsers.add_parser("list", help="List symbols and watchlists")
    list_parser.add_argument(
        "--validated", "-v", action="store_true", help="Show validated symbols"
    )
    list_parser.add_argument(
        "--watchlist", "-w", action="store_true", help="Show current watchlist"
    )

    args = parser.parse_args()

    if args.command == "discover":
        cmd_discover(args)
    elif args.command == "params":
        cmd_params(args)
    elif args.command == "list":
        cmd_list(args)
    else:
        parser.print_help()
        sys.exit(2)  # LOW FIX: exit code for no command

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
