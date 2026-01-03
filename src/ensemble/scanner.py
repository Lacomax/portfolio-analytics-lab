#!/usr/bin/env python3
"""
Signal Scanner
==============
Scans multiple symbols and displays which have the strongest
ensemble signals for trading opportunities.

This tool provides:
1. Quick overview of all symbols with active signals
2. Ranking by signal strength (confidence + consensus)
3. Strategy agreement breakdown
4. Actionable recommendations

Usage:
    # Scan default watchlist
    python -m src.ensemble.scanner

    # Scan custom symbols
    python -m src.ensemble.scanner SPY QQQ AAPL TSLA NVDA

    # Scan with detail level
    python -m src.ensemble.scanner --detail high
"""

import argparse
import logging
import pandas as pd
import numpy as np
from datetime import datetime
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass
from pathlib import Path
import sys

logger = logging.getLogger(__name__)

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.ensemble.strategy_ensemble import StrategyEnsemble, EnsembleSignal
from src.regime.detector import RegimeDetector


@dataclass
class ScanResult:
    """Result from scanning a single symbol"""
    symbol: str
    direction: str
    signal: int
    confidence: float
    consensus_score: float
    agreeing_strategies: int
    total_strategies: int
    strength_score: float  # Combined confidence + consensus
    recommendation: str
    strategy_breakdown: Dict[str, int]
    current_price: float
    # Regime-aware fields
    trend_regime: str = "unknown"
    position_multiplier: float = 1.0
    filtered_strategies: List[str] = None


class SignalScanner:
    """
    Scans multiple symbols for trading opportunities using the ensemble.
    """

    # Default watchlist of liquid, popular trading symbols
    DEFAULT_WATCHLIST = [
        # Major ETFs
        "SPY", "QQQ", "IWM", "DIA",
        # Tech Giants
        "AAPL", "MSFT", "GOOGL", "AMZN", "META", "NVDA",
        # High Volume
        "TSLA", "AMD", "COIN", "NFLX",
        # Sector ETFs
        "XLF", "XLE", "XLK", "XLV"
    ]

    def __init__(
        self,
        min_confidence: float = 0.3,
        min_consensus: float = 0.2
    ):
        """
        Initialize the scanner.

        Args:
            min_confidence: Minimum confidence to show signal
            min_consensus: Minimum consensus ratio to show signal
        """
        self.min_confidence = min_confidence
        self.min_consensus = min_consensus

        self.ensemble = StrategyEnsemble(
            voting_mode="weighted",
            min_confidence_threshold=min_confidence,
            min_consensus_for_signal=min_consensus
        )

        # Regime detector for regime-aware scanning
        self.regime_detector = RegimeDetector()

    def generate_symbol_data(self, symbol: str, bars: int = 500) -> pd.DataFrame:
        """
        Generate simulated market data for a symbol.

        In production, this would fetch real OHLC data from IBKR.
        """
        # Use symbol hash for consistent but different data per symbol
        np.random.seed(hash(symbol + datetime.now().strftime("%Y%m%d%H")) % (2**32))

        base_prices = {
            "SPY": 480.0, "QQQ": 420.0, "IWM": 220.0, "DIA": 390.0,
            "AAPL": 190.0, "MSFT": 380.0, "GOOGL": 140.0, "AMZN": 180.0,
            "META": 350.0, "NVDA": 500.0, "TSLA": 250.0, "AMD": 140.0,
            "COIN": 180.0, "NFLX": 500.0,
            "XLF": 40.0, "XLE": 85.0, "XLK": 200.0, "XLV": 140.0
        }
        base = base_prices.get(symbol, 100.0)

        # Create price series with some trend
        trend = np.random.choice([-0.0003, 0, 0.0003])
        prices = [base]
        for i in range(1, bars):
            change = trend + np.random.normal(0, 0.003)
            prices.append(prices[-1] * (1 + change))

        prices = np.array(prices)

        df = pd.DataFrame({
            'time': pd.date_range(end=datetime.now(), periods=bars, freq='5min'),
            'open': prices - np.abs(np.random.normal(0, 0.001, bars) * prices),
            'high': prices + np.abs(np.random.normal(0.002, 0.001, bars) * prices),
            'low': prices - np.abs(np.random.normal(0.002, 0.001, bars) * prices),
            'close': prices,
            'volume': np.random.randint(10000, 100000, bars)
        })

        # Ensure high >= close, open >= low
        df['high'] = df[['high', 'close', 'open']].max(axis=1)
        df['low'] = df[['low', 'close', 'open']].min(axis=1)

        return df

    def scan_symbol(self, symbol: str) -> ScanResult:
        """Scan a single symbol and return results with regime awareness"""
        df = self.generate_symbol_data(symbol)
        current_price = df.iloc[-1]['close']

        # Feed data to regime detector
        for i in range(max(0, len(df) - 50), len(df)):
            row = df.iloc[i]
            self.regime_detector.update(
                symbol=symbol,
                price=row['close'],
                high=row['high'],
                low=row['low'],
                volume=row.get('volume', 0),
                timestamp=datetime.now()
            )

        # Get current trend regime
        trend_regime_enum = self.regime_detector.get_trend_regime(symbol)
        trend_regime = trend_regime_enum.value if trend_regime_enum else "sideways"

        # Get REGIME-ADJUSTED ensemble signal (prevents losses in downtrends)
        signal, regime_info = self.ensemble.get_regime_adjusted_signal(
            df, trend_regime=trend_regime, include_details=True
        )

        # Calculate strength score (weighted combination of confidence and consensus)
        strength_score = (signal.confidence * 0.6) + (signal.consensus_score * 0.4)

        # Get strategy breakdown
        strategy_breakdown = {
            s.strategy_name: s.signal
            for s in signal.strategy_signals
        }

        # Generate recommendation based on signal strength AND regime
        if regime_info["position_multiplier"] == 0:
            recommendation = f"BLOCKED - {trend_regime} regime, no longs allowed"
        elif signal.direction == "NEUTRAL":
            recommendation = "NO TRADE - No actionable signal"
        elif strength_score >= 0.6:
            recommendation = f"STRONG {signal.direction} - High confidence in {trend_regime} market"
        elif strength_score >= 0.4:
            recommendation = f"MODERATE {signal.direction} - Consider with caution"
        elif strength_score >= 0.25:
            recommendation = f"WEAK {signal.direction} - Wait for better setup"
        else:
            recommendation = f"VERY WEAK {signal.direction} - Not recommended"

        return ScanResult(
            symbol=symbol,
            direction=signal.direction,
            signal=signal.signal,
            confidence=signal.confidence,
            consensus_score=signal.consensus_score,
            agreeing_strategies=signal.agreeing_strategies,
            total_strategies=signal.total_strategies,
            strength_score=strength_score,
            recommendation=recommendation,
            strategy_breakdown=strategy_breakdown,
            current_price=current_price,
            trend_regime=trend_regime,
            position_multiplier=regime_info["position_multiplier"],
            filtered_strategies=regime_info["filtered_strategies"]
        )

    def scan_watchlist(
        self,
        symbols: Optional[List[str]] = None,
        sort_by: str = "strength"
    ) -> List[ScanResult]:
        """
        Scan a list of symbols.

        Args:
            symbols: List of symbols to scan (defaults to DEFAULT_WATCHLIST)
            sort_by: How to sort results ("strength", "confidence", "symbol")

        Returns:
            List of ScanResult sorted by specified criteria
        """
        symbols = symbols or self.DEFAULT_WATCHLIST

        results = []
        for symbol in symbols:
            try:
                result = self.scan_symbol(symbol)
                results.append(result)
            except Exception as e:
                logger.error(f"Error scanning {symbol}: {e}")

        # Sort results
        if sort_by == "strength":
            results.sort(key=lambda x: x.strength_score, reverse=True)
        elif sort_by == "confidence":
            results.sort(key=lambda x: x.confidence, reverse=True)
        else:
            results.sort(key=lambda x: x.symbol)

        return results

    def print_scan_results(
        self,
        results: List[ScanResult],
        detail_level: str = "medium"
    ):
        """
        Print scan results in a formatted table.

        Args:
            results: List of ScanResult objects
            detail_level: "low", "medium", or "high"
        """
        now = datetime.now()
        print("\n" + "=" * 80)
        print(f"SIGNAL SCANNER - {now.strftime('%Y-%m-%d %H:%M:%S')}")
        print("=" * 80)

        # Filter to only show actionable signals
        actionable = [r for r in results if r.direction != "NEUTRAL"]
        neutral = [r for r in results if r.direction == "NEUTRAL"]

        if actionable:
            print(f"\nACTIONABLE SIGNALS ({len(actionable)} found):")
            print("-" * 90)
            print(f"{'Symbol':<8} {'Dir':<7} {'Regime':<12} {'Conf':<8} {'Consensus':<10} {'Strength':<10} {'Price':<10}")
            print("-" * 90)

            for r in actionable:
                consensus_str = f"{r.agreeing_strategies}/{r.total_strategies}"
                regime_str = r.trend_regime[:10] if r.trend_regime else "?"
                print(
                    f"{r.symbol:<8} {r.direction:<7} "
                    f"{regime_str:<12} "
                    f"{r.confidence:>5.0%}   "
                    f"{consensus_str:<10} "
                    f"{r.strength_score:>6.2f}    "
                    f"${r.current_price:>8.2f}"
                )

                if detail_level in ["medium", "high"]:
                    print(f"         -> {r.recommendation}")

                if detail_level == "high":
                    # Show strategy breakdown
                    longs = [s for s, sig in r.strategy_breakdown.items() if sig == 1]
                    shorts = [s for s, sig in r.strategy_breakdown.items() if sig == -1]
                    if longs:
                        print(f"         LONG signals: {', '.join(longs)}")
                    if shorts:
                        print(f"         SHORT signals: {', '.join(shorts)}")
                    # Show filtered strategies (regime-blocked)
                    if r.filtered_strategies:
                        print(f"         BLOCKED by regime: {', '.join(r.filtered_strategies)}")
                    print()

            print("-" * 90)

        # Summary of neutral symbols
        if detail_level == "high" and neutral:
            print(f"\nNEUTRAL SYMBOLS ({len(neutral)}):")
            print(", ".join([r.symbol for r in neutral]))

        # Top opportunities
        strong_signals = [r for r in actionable if r.strength_score >= 0.4]
        if strong_signals:
            print(f"\nTOP OPPORTUNITIES:")
            for i, r in enumerate(strong_signals[:3], 1):
                print(f"  {i}. {r.symbol} - {r.direction} "
                      f"(Strength: {r.strength_score:.2f}, Confidence: {r.confidence:.0%})")

        print("\n" + "=" * 80)
        print(f"Scanned {len(results)} symbols. "
              f"Found {len(actionable)} with signals, "
              f"{len(strong_signals)} strong opportunities.")
        print("=" * 80 + "\n")

    def get_top_opportunities(
        self,
        symbols: Optional[List[str]] = None,
        top_n: int = 5
    ) -> List[ScanResult]:
        """
        Get the top N trading opportunities.

        Returns:
            List of top ScanResult objects sorted by strength
        """
        results = self.scan_watchlist(symbols)

        # Filter to actionable and sort by strength
        actionable = [r for r in results if r.direction != "NEUTRAL"]
        actionable.sort(key=lambda x: x.strength_score, reverse=True)

        return actionable[:top_n]


def main():
    """Main entry point for the scanner CLI"""
    parser = argparse.ArgumentParser(
        description="Scan symbols for ensemble trading signals"
    )
    parser.add_argument(
        "symbols",
        nargs="*",
        help="Symbols to scan (default: standard watchlist)"
    )
    parser.add_argument(
        "--detail",
        choices=["low", "medium", "high"],
        default="medium",
        help="Detail level for output"
    )
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=0.3,
        help="Minimum confidence threshold"
    )
    parser.add_argument(
        "--min-consensus",
        type=float,
        default=0.2,
        help="Minimum consensus threshold"
    )

    args = parser.parse_args()

    # Create scanner
    scanner = SignalScanner(
        min_confidence=args.min_confidence,
        min_consensus=args.min_consensus
    )

    # Determine symbols to scan
    symbols = args.symbols if args.symbols else None

    print("Scanning symbols...")

    # Run scan
    results = scanner.scan_watchlist(symbols)

    # Print results
    scanner.print_scan_results(results, detail_level=args.detail)


if __name__ == "__main__":
    main()
