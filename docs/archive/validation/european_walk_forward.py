#!/usr/bin/env python3
"""
European Walk-Forward Validation Script
========================================
Validates European symbols using walk-forward methodology.

Usage:
    python validation/european_walk_forward.py                 # All European symbols
    python validation/european_walk_forward.py --top           # Only top performers
    python validation/european_walk_forward.py --save          # Save results
    python validation/european_walk_forward.py HSBA.L          # Single symbol
"""

import argparse
import json

# NOTE: WalkForwardValidator was removed from codebase
# These are stub implementations until the module is recreated
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

import pandas as pd
import yfinance as yf


@dataclass
class WindowResult:
    """Stub for individual window result in walk-forward validation."""

    train_win_rate: float = 0.0
    test_win_rate: float = 0.0
    degradation_pct: float = 0.0
    train_trades: int = 0
    test_trades: int = 0


@dataclass
class WalkForwardResult:
    """Stub for walk-forward validation result."""

    symbol: str = ""
    oos_win_rate: float = 0.0
    oos_profit_factor: float = 0.0
    oos_total_trades: int = 0
    overfitting_score: float = 0.0
    passed: bool = False
    windows: List[WindowResult] = None

    def __post_init__(self):
        if self.windows is None:
            self.windows = []


class WalkForwardValidator:
    """Stub for walk-forward validator."""

    def __init__(
        self,
        train_months=3,
        test_months=1,
        step_months=1,
        min_train_trades=20,
        min_test_trades=10,
    ):
        self.train_months = train_months
        self.test_months = test_months
        self.step_months = step_months
        self.min_train_trades = min_train_trades
        self.min_test_trades = min_test_trades

    def validate(
        self, df: pd.DataFrame, signal_generator: Callable, symbol: str
    ) -> WalkForwardResult:
        """Run walk-forward validation (stub - returns empty result)."""
        print("[WARNING] WalkForwardValidator is a stub implementation")
        return WalkForwardResult(symbol=symbol)


def print_walk_forward_result(result: WalkForwardResult):
    """Print walk-forward result (stub)."""
    print(f"  Symbol: {result.symbol}")
    print(f"  OOS Win Rate: {result.oos_win_rate:.1f}%")
    print(f"  OOS Profit Factor: {result.oos_profit_factor:.2f}")
    print(f"  Passed: {result.passed}")


from src.signals.unified_scorer import UnifiedSignalScorer

# European symbols validated from backtest analysis
EUROPEAN_VALIDATED = {
    # UK - London Stock Exchange
    "HSBA.L": {
        "name": "HSBC",
        "sector": "banking",
        "wr": 60.0,
        "pf": 1.58,
        "status": "EXCELLENT",
    },
    "BA.L": {
        "name": "BAE Systems",
        "sector": "defense",
        "wr": 60.3,
        "pf": 1.44,
        "status": "EXCELLENT",
    },
    "BP.L": {
        "name": "BP",
        "sector": "energy",
        "wr": 61.2,
        "pf": 1.25,
        "status": "GOOD",
    },
    "RIO.L": {
        "name": "Rio Tinto",
        "sector": "mining",
        "wr": 53.3,
        "pf": 0.55,
        "status": "FAIR",
    },
    "GLEN.L": {
        "name": "Glencore",
        "sector": "mining",
        "wr": 54.6,
        "pf": 0.85,
        "status": "FAIR",
    },
    "BARC.L": {
        "name": "Barclays",
        "sector": "banking",
        "wr": 61.8,
        "pf": 0.86,
        "status": "FAIR",
    },
    "RR.L": {
        "name": "Rolls-Royce",
        "sector": "aerospace",
        "wr": 56.0,
        "pf": 0.87,
        "status": "FAIR",
    },
    # Germany - XETRA
    "MBG.DE": {
        "name": "Mercedes-Benz",
        "sector": "auto",
        "wr": 68.7,
        "pf": 1.42,
        "status": "EXCELLENT",
    },
    "DBK.DE": {
        "name": "Deutsche Bank",
        "sector": "banking",
        "wr": 61.7,
        "pf": 1.45,
        "status": "EXCELLENT",
    },
    "IFX.DE": {
        "name": "Infineon",
        "sector": "semiconductors",
        "wr": 64.9,
        "pf": 1.37,
        "status": "EXCELLENT",
    },
    "BAS.DE": {
        "name": "BASF",
        "sector": "chemicals",
        "wr": 60.3,
        "pf": 1.25,
        "status": "GOOD",
    },
    "DTE.DE": {
        "name": "Deutsche Telekom",
        "sector": "telecom",
        "wr": 59.4,
        "pf": 1.02,
        "status": "FAIR",
    },
    "RWE.DE": {
        "name": "RWE",
        "sector": "energy",
        "wr": 58.3,
        "pf": 0.79,
        "status": "FAIR",
    },
    # Spain - BME
    "SAN.MC": {
        "name": "Santander",
        "sector": "banking",
        "wr": 64.4,
        "pf": 1.46,
        "status": "EXCELLENT",
    },
    "TEF.MC": {
        "name": "Telefonica",
        "sector": "telecom",
        "wr": 62.1,
        "pf": 1.33,
        "status": "EXCELLENT",
    },
    "REP.MC": {
        "name": "Repsol",
        "sector": "energy",
        "wr": 60.4,
        "pf": 1.18,
        "status": "GOOD",
    },
    "BBVA.MC": {
        "name": "BBVA",
        "sector": "banking",
        "wr": 64.0,
        "pf": 1.06,
        "status": "FAIR",
    },
    "IBE.MC": {
        "name": "Iberdrola",
        "sector": "utilities",
        "wr": 60.2,
        "pf": 0.96,
        "status": "FAIR",
    },
    # France - Euronext Paris
    "BNP.PA": {
        "name": "BNP Paribas",
        "sector": "banking",
        "wr": 58.6,
        "pf": 1.40,
        "status": "GOOD",
    },
    "TTE.PA": {
        "name": "TotalEnergies",
        "sector": "energy",
        "wr": 58.1,
        "pf": 0.71,
        "status": "FAIR",
    },
    "ORA.PA": {
        "name": "Orange",
        "sector": "telecom",
        "wr": 60.9,
        "pf": 0.76,
        "status": "FAIR",
    },
    # Italy - Borsa Italiana
    "ISP.MI": {
        "name": "Intesa Sanpaolo",
        "sector": "banking",
        "wr": 65.4,
        "pf": 1.27,
        "status": "GOOD",
    },
    "G.MI": {
        "name": "Generali",
        "sector": "insurance",
        "wr": 65.3,
        "pf": 1.31,
        "status": "EXCELLENT",
    },
    "ENEL.MI": {
        "name": "Enel",
        "sector": "utilities",
        "wr": 61.3,
        "pf": 1.13,
        "status": "GOOD",
    },
    "UCG.MI": {
        "name": "UniCredit",
        "sector": "banking",
        "wr": 56.2,
        "pf": 1.04,
        "status": "FAIR",
    },
    "ENI.MI": {
        "name": "ENI",
        "sector": "energy",
        "wr": 53.5,
        "pf": 0.78,
        "status": "FAIR",
    },
    # Netherlands - Amsterdam
    "INGA.AS": {
        "name": "ING Group",
        "sector": "banking",
        "wr": 64.2,
        "pf": 0.97,
        "status": "FAIR",
    },
    "ABN.AS": {
        "name": "ABN AMRO",
        "sector": "banking",
        "wr": 58.3,
        "pf": 0.62,
        "status": "FAIR",
    },
    # ETFs (US-listed, trade during US hours)
    "FEZ": {
        "name": "SPDR Euro Stoxx 50",
        "sector": "etf",
        "wr": 64.2,
        "pf": 1.28,
        "status": "GOOD",
    },
    "EWG": {
        "name": "iShares Germany",
        "sector": "etf",
        "wr": 58.3,
        "pf": 1.20,
        "status": "GOOD",
    },
    "VGK": {
        "name": "Vanguard Europe",
        "sector": "etf",
        "wr": 56.2,
        "pf": 1.02,
        "status": "FAIR",
    },
    "EWU": {
        "name": "iShares UK",
        "sector": "etf",
        "wr": 57.1,
        "pf": 1.10,
        "status": "FAIR",
    },
}

# Top performers only (EXCELLENT or GOOD with PF >= 1.2)
TOP_EUROPEAN = [
    s
    for s, info in EUROPEAN_VALIDATED.items()
    if info["status"] == "EXCELLENT" or (info["status"] == "GOOD" and info["pf"] >= 1.2)
]


def fetch_historical_data(symbol: str, months: int = 12) -> Optional[pd.DataFrame]:
    """Fetch historical data for walk-forward validation."""
    try:
        ticker = yf.Ticker(symbol)

        # For 5m data, yfinance only allows 60 days max
        df = ticker.history(period="60d", interval="5m")

        if df.empty or len(df) < 500:
            print(
                f"[Warning] Insufficient data for {symbol}: {len(df) if df is not None else 0} bars"
            )
            return None

        return df

    except Exception as e:
        print(f"[Error] Fetching {symbol}: {e}")
        return None


def create_signal_generator(scorer: UnifiedSignalScorer, symbol: str):
    """Create a signal generator function for the backtest engine."""

    def signal_generator(df: pd.DataFrame) -> Optional[Dict]:
        try:
            signal = scorer.generate_signal(df, symbol)
            if signal is None:
                return None

            # Only take GOOD or EXCELLENT signals
            if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
                return None

            # Need strong signal
            if abs(signal.score) < 40:
                return None

            # Determine direction
            if "LONG" in signal.direction:
                direction = "long"
            elif "SHORT" in signal.direction:
                direction = "short"
            else:
                return None

            return {
                "direction": direction,
                "stop_loss": signal.stop_loss,
                "target": signal.target,
                "score": signal.score,
                "quality": signal.entry_quality,
            }
        except Exception:
            return None

    return signal_generator


def validate_symbol(symbol: str, verbose: bool = True) -> Optional[WalkForwardResult]:
    """Run walk-forward validation on a single European symbol."""
    if verbose:
        info = EUROPEAN_VALIDATED.get(symbol, {})
        print(f"\n[Validating] {symbol} - {info.get('name', 'Unknown')}")
        print(
            f"  Backtest stats: WR={info.get('wr', 0):.1f}%, PF={info.get('pf', 0):.2f}"
        )

    # Fetch data
    df = fetch_historical_data(symbol)
    if df is None or len(df) < 500:
        if verbose:
            print("  [SKIP] Insufficient data")
        return None

    if verbose:
        print(f"  Data: {len(df)} bars from {df.index.min()} to {df.index.max()}")

    # Create validator with smaller windows for 5m data
    validator = WalkForwardValidator(
        train_months=1,
        test_months=1,
        step_months=1,
        min_train_trades=10,
        min_test_trades=5,
    )

    # Create signal generator
    scorer = UnifiedSignalScorer()
    signal_gen = create_signal_generator(scorer, symbol)

    # Run validation
    result = validator.validate(df, signal_gen, symbol)

    if verbose:
        print_walk_forward_result(result)

    return result


def validate_all(
    symbols: List[str], save_results: bool = False, verbose: bool = True
) -> Dict[str, WalkForwardResult]:
    """Validate all symbols and return results."""
    results = {}
    passed = []
    failed = []
    skipped = []

    print(f"\n{'='*70}")
    print(f"EUROPEAN WALK-FORWARD VALIDATION - {len(symbols)} symbols")
    print(f"{'='*70}")

    for symbol in symbols:
        result = validate_symbol(symbol, verbose=False)

        if result is None:
            skipped.append(symbol)
            print(f"  [SKIP] {symbol}")
        elif result.passed:
            passed.append(symbol)
            results[symbol] = result
            print(
                f"  [PASS] {symbol}: OOS WR={result.oos_win_rate:.1f}%, PF={result.oos_profit_factor:.2f}"
            )
        else:
            failed.append(symbol)
            results[symbol] = result
            reason = (
                "Low WR"
                if result.oos_win_rate < 55
                else "Low PF"
                if result.oos_profit_factor < 1.0
                else "Overfitting"
            )
            print(
                f"  [FAIL] {symbol}: OOS WR={result.oos_win_rate:.1f}%, PF={result.oos_profit_factor:.2f} ({reason})"
            )

    # Summary
    print(f"\n{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}")
    print(f"  Passed: {len(passed)} symbols")
    print(f"  Failed: {len(failed)} symbols")
    print(f"  Skipped: {len(skipped)} symbols (insufficient data)")

    if passed:
        print("\n  VALIDATED EUROPEAN SYMBOLS:")
        for s in passed:
            info = EUROPEAN_VALIDATED.get(s, {})
            r = results[s]
            print(
                f"    {s} ({info.get('name', '')}): WR={r.oos_win_rate:.1f}%, PF={r.oos_profit_factor:.2f}"
            )

    # Save results
    if save_results:
        output_path = (
            Path(__file__).parent.parent / "data" / "european_walk_forward_results.json"
        )
        save_data = {
            "timestamp": datetime.now().isoformat(),
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "details": {
                symbol: {
                    "name": EUROPEAN_VALIDATED.get(symbol, {}).get("name", ""),
                    "sector": EUROPEAN_VALIDATED.get(symbol, {}).get("sector", ""),
                    "oos_win_rate": r.oos_win_rate,
                    "oos_profit_factor": r.oos_profit_factor,
                    "oos_total_trades": r.oos_total_trades,
                    "overfitting_score": r.overfitting_score,
                    "passed": r.passed,
                }
                for symbol, r in results.items()
            },
        }
        with open(output_path, "w") as f:
            json.dump(save_data, f, indent=2)
        print(f"\n  Results saved to: {output_path}")

    return results


def main():
    parser = argparse.ArgumentParser(description="European Walk-Forward Validation")
    parser.add_argument("symbol", nargs="?", help="Symbol to validate")
    parser.add_argument(
        "--all", action="store_true", help="Validate all European symbols"
    )
    parser.add_argument(
        "--top", action="store_true", help="Validate only top performers"
    )
    parser.add_argument("--save", action="store_true", help="Save results to JSON")

    args = parser.parse_args()

    if args.symbol:
        validate_symbol(args.symbol, verbose=True)
    elif args.top:
        validate_all(TOP_EUROPEAN, save_results=args.save)
    elif args.all:
        validate_all(list(EUROPEAN_VALIDATED.keys()), save_results=args.save)
    else:
        # Default: validate top performers
        print("Validating top European performers...")
        print(f"Top symbols: {', '.join(TOP_EUROPEAN)}")
        validate_all(TOP_EUROPEAN, save_results=args.save)


if __name__ == "__main__":
    main()
