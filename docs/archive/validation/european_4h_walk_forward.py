#!/usr/bin/env python3
"""
European 4H Walk-Forward Validation
====================================
Validates European symbols on 4H timeframe using walk-forward methodology.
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

# European symbols validated on 4H backtest
EUROPEAN_4H_VALIDATED = {
    "BNP.PA": {"name": "BNP Paribas", "sector": "banking", "wr": 61.9, "pf": 1.42},
    "BA.L": {"name": "BAE Systems", "sector": "defense", "wr": 56.9, "pf": 1.38},
    "ISP.MI": {"name": "Intesa Sanpaolo", "sector": "banking", "wr": 56.9, "pf": 1.33},
    "TEF.MC": {"name": "Telefonica", "sector": "telecom", "wr": 58.8, "pf": 1.21},
    "UCG.MI": {"name": "UniCredit", "sector": "banking", "wr": 58.3, "pf": 1.15},
    "BARC.L": {"name": "Barclays", "sector": "banking", "wr": 55.8, "pf": 1.14},
    "RR.L": {"name": "Rolls-Royce", "sector": "aerospace", "wr": 57.7, "pf": 1.14},
    # Also test some that were close
    "DBK.DE": {"name": "Deutsche Bank", "sector": "banking", "wr": 53.6, "pf": 1.28},
    "HSBA.L": {"name": "HSBC", "sector": "banking", "wr": 57.7, "pf": 1.00},
    "SAN.MC": {"name": "Santander", "sector": "banking", "wr": 53.7, "pf": 1.12},
}


def fetch_4h_data(symbol: str, years: int = 2) -> Optional[pd.DataFrame]:
    """Fetch and resample to 4H data."""
    try:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period=f"{years}y", interval="1h")

        if df.empty:
            return None

        df_4h = (
            df.resample("4h")
            .agg(
                {
                    "Open": "first",
                    "High": "max",
                    "Low": "min",
                    "Close": "last",
                    "Volume": "sum",
                }
            )
            .dropna()
        )

        return df_4h if len(df_4h) >= 200 else None

    except Exception as e:
        print(f"[Error] Fetching {symbol}: {e}")
        return None


def create_signal_generator(scorer: UnifiedSignalScorer, symbol: str):
    """Create a signal generator for the backtest engine."""

    def signal_generator(df: pd.DataFrame) -> Optional[Dict]:
        try:
            signal = scorer.generate_signal(df, symbol)
            if signal is None:
                return None

            if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
                return None

            if abs(signal.score) < 40:
                return None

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
    """Run walk-forward validation on a single symbol."""
    if verbose:
        info = EUROPEAN_4H_VALIDATED.get(symbol, {})
        print(f"\n[Validating] {symbol} - {info.get('name', 'Unknown')}")
        print(
            f"  Backtest stats: WR={info.get('wr', 0):.1f}%, PF={info.get('pf', 0):.2f}"
        )

    df = fetch_4h_data(symbol)
    if df is None or len(df) < 500:
        if verbose:
            print("  [SKIP] Insufficient data")
        return None

    if verbose:
        print(f"  Data: {len(df)} bars from {df.index.min()} to {df.index.max()}")

    # 4H validation: use 3 month train, 1 month test
    validator = WalkForwardValidator(
        train_months=3,
        test_months=1,
        step_months=1,
        min_train_trades=15,
        min_test_trades=5,
    )

    scorer = UnifiedSignalScorer()
    signal_gen = create_signal_generator(scorer, symbol)

    result = validator.validate(df, signal_gen, symbol)

    if verbose:
        print_walk_forward_result(result)

    return result


def validate_all(
    symbols: List[str], save_results: bool = False
) -> Dict[str, WalkForwardResult]:
    """Validate all symbols."""
    results = {}
    passed = []
    failed = []
    skipped = []

    print(f"\n{'='*70}")
    print(f"EUROPEAN 4H WALK-FORWARD VALIDATION - {len(symbols)} symbols")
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
                f"  [PASS] {symbol}: OOS WR={result.oos_win_rate:.1f}%, PF={result.oos_profit_factor:.2f}, Trades={result.oos_total_trades}"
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
    print(f"  Skipped: {len(skipped)} symbols")

    if passed:
        print("\n  VALIDATED EUROPEAN 4H SYMBOLS:")
        for s in passed:
            info = EUROPEAN_4H_VALIDATED.get(s, {})
            r = results[s]
            print(f"    {s} ({info.get('name', '')})")
            print(f"      OOS: WR={r.oos_win_rate:.1f}%, PF={r.oos_profit_factor:.2f}")
            print(f"      Overfitting score: {r.overfitting_score:.1f}%")

    if save_results:
        output_path = (
            Path(__file__).parent.parent
            / "data"
            / "european_4h_walk_forward_results.json"
        )
        save_data = {
            "timestamp": datetime.now().isoformat(),
            "timeframe": "4h",
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "details": {
                symbol: {
                    "name": EUROPEAN_4H_VALIDATED.get(symbol, {}).get("name", ""),
                    "sector": EUROPEAN_4H_VALIDATED.get(symbol, {}).get("sector", ""),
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
    parser = argparse.ArgumentParser(description="European 4H Walk-Forward Validation")
    parser.add_argument("symbol", nargs="?", help="Symbol to validate")
    parser.add_argument("--all", action="store_true", help="Validate all symbols")
    parser.add_argument("--save", action="store_true", help="Save results to JSON")

    args = parser.parse_args()

    if args.symbol:
        validate_symbol(args.symbol, verbose=True)
    else:
        validate_all(list(EUROPEAN_4H_VALIDATED.keys()), save_results=args.save)


if __name__ == "__main__":
    main()
