#!/usr/bin/env python3
"""
Unified Scanner Command
=======================
All scanning operations in one command.

Usage:
    python cli/scan.py                      # Market scan (default)
    python cli/scan.py market               # Strategy-based scan
    python cli/scan.py market --strategy alpha
    python cli/scan.py simple               # Simple signal scan
    python cli/scan.py gap                  # Overnight gaps
    python cli/scan.py movers               # Top gainers/losers
    python cli/scan.py scalp                # Scalping (real-time)
"""

import argparse
import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from src.utils.file_io import safe_read_json

logger = logging.getLogger(__name__)

# Try imports
try:
    import yfinance as yf

    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False

try:
    import pandas as pd

    PANDAS_AVAILABLE = True
except ImportError:
    PANDAS_AVAILABLE = False

# =============================================================================
# WATCHLISTS - H8, H9 FIX: Load from config and validated_watchlist.json
# =============================================================================

# H9 FIX: Load entry thresholds from config
try:
    from src.config import get_config

    _cfg = get_config()
    # Entry score thresholds from config.yaml
    _SCORE_CONSERVATIVE = (
        _cfg._raw.get("entry", {}).get("conservative", {}).get("min_score", 45)
    )
    _SCORE_HYBRID = _cfg._raw.get("entry", {}).get("hybrid", {}).get("min_score", 40)
    _SCORE_SMART = _cfg._raw.get("entry", {}).get("smart", {}).get("min_score", 45)
    _SCORE_CARVER = _cfg._raw.get("entry", {}).get("carver", {}).get("min_score", 45)
    # Crypto filter from config
    _SCORE_CRYPTO = _cfg._raw.get("crypto", {}).get("filters", {}).get("min_score", 55)
except ImportError:
    # Fallback defaults matching config.yaml
    _SCORE_CONSERVATIVE = 45
    _SCORE_HYBRID = 40
    _SCORE_SMART = 45
    _SCORE_CARVER = 45
    _SCORE_CRYPTO = 55

# H8 FIX: Load watchlist from validated_watchlist.json instead of hardcoding
_WATCHLIST_FILE = Path(__file__).parent.parent / "data" / "validated_watchlist.json"
_watchlist_data = safe_read_json(_WATCHLIST_FILE)
if _watchlist_data:
    # Extract symbols using actual watchlist keys
    _us_stocks = _watchlist_data.get("validated", [])
    _us_4h = _watchlist_data.get("validated_4h", [])
    _european = _watchlist_data.get("validated_europe_4h", [])
    _asian = _watchlist_data.get("validated_asia_1h", [])
    _emerging = _watchlist_data.get("validated_emerging_1h", [])
    _futures = _watchlist_data.get("validated_futures_4h", [])
    _forex = _watchlist_data.get("validated_forex_4h", [])
    _cfds = _watchlist_data.get("validated_cfds_4h", [])
    # Crypto: filter from validated list (symbols ending in -USD)
    _crypto = [s for s in _us_stocks + _us_4h if s.endswith("-USD")]
    if not _crypto:
        _crypto = ["BTC-USD", "ETH-USD", "SOL-USD"]
    # Build watchlists
    VALIDATED_WATCHLIST = _us_stocks + _us_4h
    CORE_WATCHLIST = VALIDATED_WATCHLIST + _european[:10] + _asian[:10]
    EXTENDED_WATCHLIST = CORE_WATCHLIST + _emerging + _futures + _forex + _cfds
    CRYPTO_WATCHLIST = _crypto
else:
    # Fallback to minimal watchlists
    VALIDATED_WATCHLIST = ["SOXS", "LABD", "TZA", "HOOD", "PLTR"]
    CORE_WATCHLIST = VALIDATED_WATCHLIST + ["SPY", "QQQ"]
    EXTENDED_WATCHLIST = CORE_WATCHLIST + ["TSLA", "NVDA", "AMD", "AAPL", "MSFT"]
    CRYPTO_WATCHLIST = ["BTC-USD", "ETH-USD", "SOL-USD", "AVAX-USD", "LINK-USD"]

# H9 FIX: Use config-based thresholds for strategies
STRATEGIES = {
    "market": {
        "description": "General market scan - core validated symbols",
        "symbols": CORE_WATCHLIST,
        "min_score": _SCORE_HYBRID,  # H9 FIX: Use hybrid threshold (most flexible)
    },
    "alpha": {
        "description": "High-alpha symbols from backtests",
        "symbols": [
            "CLSK",
            "MARA",
            "RIOT",
            "COIN",
            "BITF",
            "SOXL",
            "TQQQ",
            "PLTR",
            "TSLA",
        ],
        "min_score": _SCORE_SMART,  # H9 FIX: Use smart threshold
    },
    "validated": {
        "description": "Cost-validated symbols (PF >= 1.0 after costs)",
        "symbols": VALIDATED_WATCHLIST,
        "min_score": _SCORE_CONSERVATIVE,  # H9 FIX: Use conservative threshold
    },
    "crypto": {
        "description": "Cryptocurrency symbols",
        "symbols": CRYPTO_WATCHLIST,
        "min_score": _SCORE_CRYPTO,  # H9 FIX: Use crypto-specific threshold from config
    },
}

# =============================================================================
# SHARED UTILITIES
# =============================================================================


def get_scorer():
    """Get UnifiedSignalScorer."""
    try:
        from src.signals.unified_scorer import UnifiedSignalScorer

        return UnifiedSignalScorer()
    except ImportError:
        return None


def get_fetcher():
    """Get LiveMarketFetcher."""
    try:
        from src.market_data.live_fetcher import LiveMarketFetcher

        return LiveMarketFetcher()
    except ImportError:
        return None


# =============================================================================
# MARKET MODE - Strategy-based scanning
# =============================================================================


def scan_market(
    symbols: list[str] | None = None,
    strategy: str = "market",
    min_score: float | None = None,
    interval: str = "5m",
    as_json: bool = False,
) -> list[dict]:
    """Strategy-based market scan."""
    config = STRATEGIES.get(strategy, STRATEGIES["market"])

    if symbols is None:
        symbols = config["symbols"]
    if min_score is None:
        min_score = config.get("min_score", 15)

    fetcher = get_fetcher()
    scorer = get_scorer()

    if not fetcher or not scorer:
        if not as_json:
            print("Error: Required modules not available")
        return []

    results = []
    if not as_json:
        print(f"\nScanning {len(symbols)} symbols (strategy: {strategy})...")

    for symbol in symbols:
        try:
            df = fetcher.get_intraday_data(symbol, interval=interval, days=5)
            if df is None or len(df) < 100:
                continue

            signal = scorer.generate_signal(df, symbol)

            if abs(signal.score) >= min_score:
                results.append(
                    {
                        "symbol": symbol,
                        "score": signal.score,
                        "direction": "LONG" if signal.score > 0 else "SHORT",
                        "quality": signal.entry_quality,
                        "price": signal.price,
                        "stop": signal.stop_loss,
                        "target": signal.target,
                        "rr": signal.risk_reward,
                    }
                )
        except Exception as e:
            logger.debug(f"Error scanning {symbol}: {e}")
            continue

    results.sort(key=lambda x: abs(x["score"]), reverse=True)

    if as_json:
        print(json.dumps(results, indent=2, default=str))
        return results

    # Print results
    print(f"\n{'='*70}")
    print(f"MARKET SCAN - {strategy.upper()}")
    print(f"{'='*70}")

    if not results:
        print("\nNo signals found above threshold.")
        return results

    print(
        f"\n{'Symbol':<8} {'Dir':<6} {'Score':>6} {'Quality':<10} "
        f"{'Price':>10} {'Stop':>10} {'Target':>10} {'R:R':>5}"
    )
    print("-" * 70)

    for r in results:
        print(
            f"{r['symbol']:<8} {r['direction']:<6} {r['score']:>+6.0f} "
            f"{r['quality']:<10} ${r['price']:>9.2f} ${r['stop']:>9.2f} "
            f"${r['target']:>9.2f} {r['rr']:>4.1f}x"
        )

    longs = [r for r in results if r["score"] > 0]
    shorts = [r for r in results if r["score"] < 0]

    print(f"\n{'='*70}")
    print(f"Total: {len(results)} signals ({len(longs)} long, {len(shorts)} short)")
    print(f"{'='*70}")

    return results


# =============================================================================
# SIMPLE MODE - Quick signal scan
# =============================================================================


def scan_simple(
    symbols: list[str] | None = None,
    min_score: float = 15,
    show_quotes: bool = False,
    as_json: bool = False,
) -> list[dict]:
    """Simple signal scan."""
    if symbols is None:
        symbols = CORE_WATCHLIST

    try:
        from src.signals.unified_scorer import (
            print_scan_results,
            scan_with_unified_scorer,
        )

        if not as_json:
            print(f"\nSimple scan of {len(symbols)} symbols...")
        signals = scan_with_unified_scorer(symbols, min_score=min_score)

        if as_json:
            results = [
                {
                    "symbol": s.symbol,
                    "score": s.score,
                    "direction": s.direction,
                    "price": s.price,
                    "quality": s.entry_quality,
                }
                for s in signals
            ]
            print(json.dumps(results, indent=2, default=str))
            return results

        print_scan_results(signals)
        return signals

    except ImportError:
        print("Error: scan_with_unified_scorer not available")
        return []


# =============================================================================
# GAP MODE - Overnight gap scanner
# =============================================================================


def scan_gaps(
    symbols: list[str] | None = None, min_gap: float = 0.3, as_json: bool = False
) -> list[dict]:
    """Scan for overnight gaps."""
    if not YFINANCE_AVAILABLE:
        if not as_json:
            print("Error: yfinance required")
        return []

    if symbols is None:
        symbols = EXTENDED_WATCHLIST

    results = []
    if not as_json:
        print(f"\nScanning {len(symbols)} symbols for gaps...")

    def get_gap(symbol: str) -> dict | None:
        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period="5d")

            if data.empty or len(data) < 2:
                return None

            today_open = data["Open"].iloc[-1]
            prev_close = data["Close"].iloc[-2]
            today_low = data["Low"].iloc[-1]
            today_high = data["High"].iloc[-1]
            today_close = data["Close"].iloc[-1]

            gap_pct = ((today_open - prev_close) / prev_close) * 100

            if abs(gap_pct) < min_gap:
                return None

            # Check if filled
            filled = False
            if (
                gap_pct > 0
                and today_low <= prev_close
                or gap_pct < 0
                and today_high >= prev_close
            ):
                filled = True

            # Gap size
            abs_gap = abs(gap_pct)
            if abs_gap < 0.5:
                gap_size = "TINY"
            elif abs_gap < 1.5:
                gap_size = "SMALL"
            elif abs_gap < 3:
                gap_size = "MEDIUM"
            else:
                gap_size = "LARGE"

            return {
                "symbol": symbol,
                "gap_pct": gap_pct,
                "gap_type": "UP" if gap_pct > 0 else "DOWN",
                "gap_size": gap_size,
                "filled": filled,
                "prev_close": prev_close,
                "today_open": today_open,
                "today_close": today_close,
            }
        except Exception as e:
            logger.debug(f"Error getting gap for {symbol}: {e}")
            return None

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(get_gap, s): s for s in symbols}
        for future in as_completed(futures):
            # P1 FIX: Wrap future.result() to catch worker exceptions
            try:
                result = future.result()
                if result:
                    results.append(result)
            except Exception as e:
                symbol = futures[future]
                logger.debug(f"Gap scan worker exception for {symbol}: {e}")

    results.sort(key=lambda x: abs(x["gap_pct"]), reverse=True)

    if as_json:
        print(json.dumps(results, indent=2, default=str))
        return results

    # Print results
    print(f"\n{'='*60}")
    print(f"GAP SCANNER - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*60}")

    if not results:
        print("\nNo significant gaps found")
        return results

    gap_ups = [r for r in results if r["gap_type"] == "UP"]
    gap_downs = [r for r in results if r["gap_type"] == "DOWN"]

    if gap_ups:
        print("\nGAP UP:")
        print(f"{'Symbol':<10} {'Gap':>8} {'Size':<8} {'Filled':<8} {'Target':>10}")
        print("-" * 50)
        for g in gap_ups:
            filled_str = "YES" if g["filled"] else "NO"
            print(
                f"{g['symbol']:<10} {g['gap_pct']:>+7.2f}% {g['gap_size']:<8} "
                f"{filled_str:<8} ${g['prev_close']:>9.2f}"
            )

    if gap_downs:
        print("\nGAP DOWN:")
        print(f"{'Symbol':<10} {'Gap':>8} {'Size':<8} {'Filled':<8} {'Target':>10}")
        print("-" * 50)
        for g in gap_downs:
            filled_str = "YES" if g["filled"] else "NO"
            print(
                f"{g['symbol']:<10} {g['gap_pct']:>+7.2f}% {g['gap_size']:<8} "
                f"{filled_str:<8} ${g['prev_close']:>9.2f}"
            )

    print(f"\n{'='*60}")
    print(f"Gap Ups: {len(gap_ups)} | Gap Downs: {len(gap_downs)}")
    print(f"{'='*60}")

    return results


# =============================================================================
# MOVERS MODE - Top gainers/losers
# =============================================================================


def scan_movers(
    symbols: list[str] | None = None,
    top_n: int = 5,
    crypto: bool = False,
    as_json: bool = False,
) -> dict[str, list[dict]]:
    """Scan for top movers."""
    if not YFINANCE_AVAILABLE:
        if not as_json:
            print("Error: yfinance required")
        return {}

    if crypto:
        symbols = CRYPTO_WATCHLIST
    elif symbols is None:
        symbols = EXTENDED_WATCHLIST

    results = []
    if not as_json:
        print(f"\nScanning {len(symbols)} symbols for movers...")

    def get_change(symbol: str) -> dict | None:
        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period="5d")

            if data.empty or len(data) < 2:
                return None

            current = data["Close"].iloc[-1]
            previous = data["Close"].iloc[-2]
            change_pct = ((current - previous) / previous) * 100

            volume = data["Volume"].iloc[-1]
            avg_volume = data["Volume"].mean()
            volume_ratio = volume / avg_volume if avg_volume > 0 else 1

            return {
                "symbol": symbol,
                "price": current,
                "change_pct": change_pct,
                "volume_ratio": volume_ratio,
            }
        except Exception as e:
            logger.debug(f"Error getting change for {symbol}: {e}")
            return None

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(get_change, s): s for s in symbols}
        for future in as_completed(futures):
            result = future.result()
            if result:
                results.append(result)

    results.sort(key=lambda x: x["change_pct"], reverse=True)

    gainers = [r for r in results if r["change_pct"] > 0][:top_n]
    losers = [r for r in results if r["change_pct"] < 0][-top_n:][::-1]
    high_volume = sorted(
        [r for r in results if r["volume_ratio"] > 1.5],
        key=lambda x: x["volume_ratio"],
        reverse=True,
    )[:top_n]

    output = {"gainers": gainers, "losers": losers, "high_volume": high_volume}

    if as_json:
        print(json.dumps(output, indent=2, default=str))
        return output

    # Print results
    print(f"\n{'='*60}")
    print(f"TOP MOVERS - {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print(f"{'='*60}")

    if gainers:
        print("\nTOP GAINERS:")
        print(f"{'#':<3} {'Symbol':<10} {'Price':>10} {'Change':>10} {'Volume':>8}")
        print("-" * 45)
        for i, g in enumerate(gainers, 1):
            vol_ind = "H" if g["volume_ratio"] > 1.5 else ""
            print(
                f"{i:<3} {g['symbol']:<10} ${g['price']:>9.2f} {g['change_pct']:>+9.2f}% "
                f"{g['volume_ratio']:>6.1f}x {vol_ind}"
            )

    if losers:
        print("\nTOP LOSERS:")
        print(f"{'#':<3} {'Symbol':<10} {'Price':>10} {'Change':>10} {'Volume':>8}")
        print("-" * 45)
        for i, loser in enumerate(losers, 1):
            vol_ind = "H" if loser["volume_ratio"] > 1.5 else ""
            print(
                f"{i:<3} {loser['symbol']:<10} ${loser['price']:>9.2f} {loser['change_pct']:>+9.2f}% "
                f"{loser['volume_ratio']:>6.1f}x {vol_ind}"
            )

    if high_volume:
        print("\nHIGH VOLUME (>1.5x avg):")
        for h in high_volume:
            dir_ind = (
                "+" if h["change_pct"] > 0 else "-" if h["change_pct"] < 0 else "="
            )
            print(
                f"  {dir_ind} {h['symbol']:<10} {h['change_pct']:>+6.2f}%  Vol: {h['volume_ratio']:.1f}x"
            )

    print(f"\n{'='*60}")

    return output


# =============================================================================
# SCALP MODE - Real-time scalping scanner
# =============================================================================


def scan_scalp(
    symbols: list[str] | None = None,
    interval: str = "1m",
    min_score: float = 20,
    as_json: bool = False,
) -> list[dict]:
    """Scalping scanner."""
    if symbols is None:
        symbols = ["SPY", "QQQ", "AAPL", "TSLA", "NVDA", "AMD"]

    if not YFINANCE_AVAILABLE or not PANDAS_AVAILABLE:
        if not as_json:
            print("Error: yfinance and pandas required")
        return []

    results = []
    if not as_json:
        print(f"\nScalp scanning {len(symbols)} symbols ({interval})...")

    for symbol in symbols:
        try:
            ticker = yf.Ticker(symbol)
            df = ticker.history(period="1d", interval=interval)

            if df.empty or len(df) < 14:
                continue

            last = df["Close"].iloc[-1]

            # Momentum
            if len(df) >= 10:
                close_10 = df["Close"].iloc[-10]
                momentum = ((last - close_10) / close_10) * 100
            else:
                momentum = 0

            # Volume ratio
            avg_vol = df["Volume"].mean()
            cur_vol = df["Volume"].iloc[-1]
            vol_ratio = cur_vol / avg_vol if avg_vol > 0 else 1

            # RSI
            gains = df["Close"].diff().clip(lower=0)
            losses = -df["Close"].diff().clip(upper=0)
            avg_gain = gains.tail(14).mean()
            avg_loss = losses.tail(14).mean()
            rs = avg_gain / avg_loss if avg_loss > 0 else 100
            rsi = 100 - (100 / (1 + rs))

            # Score
            score = 0
            if momentum > 0.5:
                score += 40
            elif momentum > 0.2:
                score += 20
            elif momentum < -0.5:
                score -= 40
            elif momentum < -0.2:
                score -= 20

            if vol_ratio > 2:
                score += 30 if momentum > 0 else -30
            elif vol_ratio > 1.5:
                score += 15 if momentum > 0 else -15

            if rsi > 70:
                score -= 15
            elif rsi < 30:
                score += 15

            if abs(score) >= min_score:
                # ATR for stops
                tr = pd.DataFrame(
                    {
                        "hl": df["High"] - df["Low"],
                        "hc": abs(df["High"] - df["Close"].shift(1)),
                        "lc": abs(df["Low"] - df["Close"].shift(1)),
                    }
                ).max(axis=1)
                atr = tr.tail(14).mean()
                if atr <= 0:
                    atr = last * 0.005

                if score > 0:
                    stop = last - (atr * 1.5)
                    target = last + (atr * 2)
                else:
                    stop = last + (atr * 1.5)
                    target = last - (atr * 2)

                risk = abs(last - stop)
                reward = abs(target - last)
                rr = reward / risk if risk > 0 else 0

                results.append(
                    {
                        "symbol": symbol,
                        "score": score,
                        "direction": "LONG" if score > 0 else "SHORT",
                        "price": last,
                        "momentum": momentum,
                        "volume_ratio": vol_ratio,
                        "rsi": rsi,
                        "stop": stop,
                        "target": target,
                        "rr": rr,
                    }
                )
        except Exception as e:
            logger.debug(f"Error scalp scanning {symbol}: {e}")
            continue

    results.sort(key=lambda x: abs(x["score"]), reverse=True)

    if as_json:
        print(json.dumps(results, indent=2, default=str))
        return results

    # Print results
    mode = "DELAYED (Yahoo)"
    print(f"\n{'='*80}")
    print(f"SCALP SCANNER - {mode}")
    print(f"{'='*80}")

    if not results:
        print("\nNo scalping opportunities found")
        return results

    longs = [r for r in results if r["score"] > 0]
    shorts = [r for r in results if r["score"] < 0]

    if longs:
        print("\nLONG OPPORTUNITIES:")
        print(
            f"{'Symbol':<8} {'Score':>6} {'Price':>10} {'Mom':>8} {'Vol':>6} {'R:R':>6}"
        )
        print("-" * 50)
        for r in longs:
            print(
                f"{r['symbol']:<8} {r['score']:>+5.0f} ${r['price']:>9.2f} "
                f"{r['momentum']:>+7.2f}% {r['volume_ratio']:>5.1f}x {r['rr']:>5.1f}"
            )

    if shorts:
        print("\nSHORT OPPORTUNITIES:")
        print(
            f"{'Symbol':<8} {'Score':>6} {'Price':>10} {'Mom':>8} {'Vol':>6} {'R:R':>6}"
        )
        print("-" * 50)
        for r in shorts:
            print(
                f"{r['symbol']:<8} {r['score']:>+5.0f} ${r['price']:>9.2f} "
                f"{r['momentum']:>+7.2f}% {r['volume_ratio']:>5.1f}x {r['rr']:>5.1f}"
            )

    print(f"\n{'='*80}")
    print("Note: Using DELAYED data. Connect IBKR for real-time scalping.")
    print(f"{'='*80}")

    return results


# =============================================================================
# MAIN
# =============================================================================


def main():
    parser = argparse.ArgumentParser(
        description="Unified scanner command",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Modes:
  market      Strategy-based scan (default)
  simple      Quick signal scan
  gap         Overnight gap scanner
  movers      Top gainers/losers
  scalp       Scalping scanner

Examples:
  python cli/scan.py                        # Market scan
  python cli/scan.py market --strategy alpha
  python cli/scan.py simple                 # Simple scan
  python cli/scan.py gap                    # Gap scanner
  python cli/scan.py gap --min-gap 1        # Min 1% gap
  python cli/scan.py movers                 # Top movers
  python cli/scan.py movers --crypto        # Crypto movers
  python cli/scan.py scalp                  # Scalping
  python cli/scan.py scalp --interval 5m    # 5-min scalping
        """,
    )

    parser.add_argument(
        "mode",
        nargs="?",
        default="market",
        choices=["market", "simple", "gap", "movers", "scalp"],
        help="Scan mode",
    )
    parser.add_argument("symbols", nargs="*", help="Symbols to scan")
    parser.add_argument(
        "--strategy",
        "-s",
        default="market",
        choices=list(STRATEGIES.keys()),
        help="Strategy for market mode",
    )
    parser.add_argument("--min-score", "-m", type=float, help="Minimum score")
    parser.add_argument(
        "--min-gap", type=float, default=0.3, help="Minimum gap percent"
    )
    parser.add_argument("--interval", "-i", default="5m", help="Bar interval")
    parser.add_argument("--top", "-n", type=int, default=5, help="Top N movers")
    parser.add_argument("--crypto", "-c", action="store_true", help="Crypto only")
    parser.add_argument(
        "--extended", "-e", action="store_true", help="Extended watchlist"
    )
    parser.add_argument("--quotes", "-q", action="store_true", help="Show quotes")
    parser.add_argument("--json", "-j", action="store_true", help="JSON output")

    args = parser.parse_args()

    # Determine symbols
    symbols = None
    if args.symbols:
        symbols = [s.upper() for s in args.symbols]
    elif args.extended:
        symbols = EXTENDED_WATCHLIST
    elif args.crypto:
        symbols = CRYPTO_WATCHLIST

    # Run scan based on mode
    if args.mode == "market":
        scan_market(
            symbols=symbols,
            strategy=args.strategy,
            min_score=args.min_score,
            interval=args.interval,
            as_json=args.json,
        )

    elif args.mode == "simple":
        scan_simple(
            symbols=symbols,
            min_score=args.min_score or 15,
            show_quotes=args.quotes,
            as_json=args.json,
        )

    elif args.mode == "gap":
        scan_gaps(symbols=symbols, min_gap=args.min_gap, as_json=args.json)

    elif args.mode == "movers":
        scan_movers(
            symbols=symbols, top_n=args.top, crypto=args.crypto, as_json=args.json
        )

    elif args.mode == "scalp":
        scan_scalp(
            symbols=symbols,
            interval=args.interval,
            min_score=args.min_score or 20,
            as_json=args.json,
        )

    # LOW FIX: Return proper exit codes for scripting
    sys.exit(0)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nScan interrupted")
        sys.exit(130)  # Standard exit code for SIGINT
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)
