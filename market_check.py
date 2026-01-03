#!/usr/bin/env python3
"""
Market Conditions Checker
=========================
Quick check of current market conditions to help decide if it's
a good time to trade.

Checks:
- VIX level (fear gauge)
- Major index trends (SPY, QQQ)
- Market breadth
- Volatility conditions

Usage:
    python market_check.py                 # Quick check
    python market_check.py --detailed      # Detailed analysis
    python market_check.py --json          # Output as JSON
"""

import argparse
import json
from datetime import datetime
from typing import Dict, Any, Optional

# Try to import yfinance
try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False


class MarketConditionsChecker:
    """Checks current market conditions for trading suitability."""

    # VIX thresholds
    VIX_LOW = 15
    VIX_NORMAL = 20
    VIX_HIGH = 25
    VIX_EXTREME = 35

    def __init__(self):
        if not YFINANCE_AVAILABLE:
            raise ImportError("yfinance is required. Install with: pip install yfinance")

    def get_vix(self) -> Optional[Dict]:
        """Get current VIX level."""
        try:
            vix = yf.Ticker("^VIX")
            data = vix.history(period="5d")
            if data.empty:
                return None

            current = data['Close'].iloc[-1]
            prev = data['Close'].iloc[-2] if len(data) > 1 else current
            change = ((current - prev) / prev) * 100

            # Classify VIX level
            if current < self.VIX_LOW:
                level = "LOW"
                sentiment = "Complacent - consider protection"
            elif current < self.VIX_NORMAL:
                level = "NORMAL"
                sentiment = "Calm - normal trading"
            elif current < self.VIX_HIGH:
                level = "ELEVATED"
                sentiment = "Cautious - reduce size"
            elif current < self.VIX_EXTREME:
                level = "HIGH"
                sentiment = "Fear - small positions only"
            else:
                level = "EXTREME"
                sentiment = "Panic - consider sitting out"

            return {
                'value': current,
                'change': change,
                'level': level,
                'sentiment': sentiment
            }
        except Exception as e:
            return None

    def get_index_trend(self, symbol: str) -> Optional[Dict]:
        """Get trend for a market index."""
        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period="1mo")
            if data.empty or len(data) < 20:
                return None

            close = data['Close']
            current = close.iloc[-1]

            # Calculate moving averages
            sma5 = close.tail(5).mean()
            sma20 = close.tail(20).mean()

            # Daily change
            prev = close.iloc[-2] if len(close) > 1 else current
            daily_change = ((current - prev) / prev) * 100

            # Weekly change
            week_ago = close.iloc[-5] if len(close) >= 5 else close.iloc[0]
            weekly_change = ((current - week_ago) / week_ago) * 100

            # Monthly change
            month_ago = close.iloc[0]
            monthly_change = ((current - month_ago) / month_ago) * 100

            # Trend classification
            if current > sma5 > sma20:
                trend = "STRONG_UP"
                bias = "BULLISH"
            elif current > sma20:
                trend = "UP"
                bias = "BULLISH"
            elif current < sma5 < sma20:
                trend = "STRONG_DOWN"
                bias = "BEARISH"
            elif current < sma20:
                trend = "DOWN"
                bias = "BEARISH"
            else:
                trend = "SIDEWAYS"
                bias = "NEUTRAL"

            return {
                'symbol': symbol,
                'price': current,
                'daily_change': daily_change,
                'weekly_change': weekly_change,
                'monthly_change': monthly_change,
                'trend': trend,
                'bias': bias,
                'above_sma20': current > sma20
            }
        except Exception:
            return None

    def get_market_breadth(self) -> Optional[Dict]:
        """Estimate market breadth using sector ETFs."""
        sectors = ['XLK', 'XLF', 'XLV', 'XLE', 'XLY', 'XLP', 'XLI', 'XLB', 'XLU']
        up_sectors = 0
        down_sectors = 0

        for sector in sectors:
            try:
                data = yf.Ticker(sector).history(period="5d")
                if not data.empty and len(data) > 1:
                    current = data['Close'].iloc[-1]
                    prev = data['Close'].iloc[-2]
                    if current > prev:
                        up_sectors += 1
                    else:
                        down_sectors += 1
            except (KeyError, TypeError, ValueError):
                continue

        total = up_sectors + down_sectors
        if total == 0:
            return None

        ratio = up_sectors / total

        if ratio > 0.7:
            breadth = "STRONG"
            signal = "Broad participation - healthy rally"
        elif ratio > 0.5:
            breadth = "POSITIVE"
            signal = "Mixed but leaning bullish"
        elif ratio > 0.3:
            breadth = "NEGATIVE"
            signal = "Mixed but leaning bearish"
        else:
            breadth = "WEAK"
            signal = "Broad weakness - defensive mode"

        return {
            'up_sectors': up_sectors,
            'down_sectors': down_sectors,
            'ratio': ratio,
            'breadth': breadth,
            'signal': signal
        }

    def get_trading_recommendation(
        self,
        vix: Dict,
        spy: Dict,
        breadth: Dict
    ) -> Dict:
        """Generate trading recommendation based on conditions."""
        score = 0
        reasons = []

        # VIX scoring
        if vix:
            if vix['level'] == 'LOW':
                score += 1
            elif vix['level'] == 'NORMAL':
                score += 2
            elif vix['level'] == 'ELEVATED':
                score += 0
                reasons.append("Elevated VIX - reduce position size")
            elif vix['level'] == 'HIGH':
                score -= 1
                reasons.append("High VIX - small positions only")
            else:
                score -= 2
                reasons.append("Extreme VIX - consider sitting out")

        # SPY trend scoring
        if spy:
            if spy['bias'] == 'BULLISH':
                score += 2
            elif spy['bias'] == 'BEARISH':
                score -= 1
                reasons.append("Bearish market - favor shorts")
            else:
                score += 0
                reasons.append("Sideways market - be selective")

        # Breadth scoring
        if breadth:
            if breadth['breadth'] == 'STRONG':
                score += 2
            elif breadth['breadth'] == 'POSITIVE':
                score += 1
            elif breadth['breadth'] == 'NEGATIVE':
                score -= 1
                reasons.append("Weak breadth - narrow leadership")
            else:
                score -= 2
                reasons.append("Very weak breadth - be defensive")

        # Generate recommendation
        if score >= 4:
            recommendation = "FAVORABLE"
            action = "Trade normally"
            size_multiplier = 1.0
        elif score >= 2:
            recommendation = "NEUTRAL"
            action = "Trade with caution"
            size_multiplier = 0.75
        elif score >= 0:
            recommendation = "CAUTIOUS"
            action = "Reduce exposure"
            size_multiplier = 0.5
        else:
            recommendation = "UNFAVORABLE"
            action = "Minimize trading"
            size_multiplier = 0.25

        return {
            'score': score,
            'recommendation': recommendation,
            'action': action,
            'size_multiplier': size_multiplier,
            'reasons': reasons
        }

    def check(self, detailed: bool = False) -> Dict:
        """Run full market conditions check."""
        vix = self.get_vix()
        spy = self.get_index_trend("SPY")
        qqq = self.get_index_trend("QQQ")
        breadth = self.get_market_breadth()

        recommendation = self.get_trading_recommendation(vix, spy, breadth)

        result = {
            'timestamp': datetime.now().isoformat(),
            'recommendation': recommendation,
            'vix': vix,
            'spy': spy
        }

        if detailed:
            result['qqq'] = qqq
            result['breadth'] = breadth

        return result

    def print_check(self, detailed: bool = False):
        """Print market conditions check."""
        result = self.check(detailed)

        print("\n" + "=" * 60)
        print("MARKET CONDITIONS CHECK")
        print(f"Time: {result['timestamp'][:19]}")
        print("=" * 60)

        # VIX
        if result['vix']:
            vix = result['vix']
            print(f"\nVIX: {vix['value']:.2f} ({vix['change']:+.1f}%) - {vix['level']}")
            print(f"     {vix['sentiment']}")
        else:
            print("\nVIX: Data unavailable")

        # SPY
        if result['spy']:
            spy = result['spy']
            print(f"\nSPY: ${spy['price']:.2f} ({spy['daily_change']:+.2f}% today)")
            print(f"     Trend: {spy['trend']} | Bias: {spy['bias']}")
            print(f"     Week: {spy['weekly_change']:+.2f}% | Month: {spy['monthly_change']:+.2f}%")
        else:
            print("\nSPY: Data unavailable")

        # QQQ (if detailed)
        if detailed and result.get('qqq'):
            qqq = result['qqq']
            print(f"\nQQQ: ${qqq['price']:.2f} ({qqq['daily_change']:+.2f}% today)")
            print(f"     Trend: {qqq['trend']} | Bias: {qqq['bias']}")

        # Breadth (if detailed)
        if detailed and result.get('breadth'):
            breadth = result['breadth']
            print(f"\nBREADTH: {breadth['up_sectors']}/{breadth['up_sectors']+breadth['down_sectors']} sectors up - {breadth['breadth']}")
            print(f"         {breadth['signal']}")

        # Recommendation
        rec = result['recommendation']
        print("\n" + "-" * 60)
        print(f"RECOMMENDATION: {rec['recommendation']} (score: {rec['score']})")
        print(f"Action: {rec['action']}")
        print(f"Position Size Multiplier: {rec['size_multiplier']:.0%}")

        if rec['reasons']:
            print("\nNotes:")
            for reason in rec['reasons']:
                print(f"  - {reason}")

        print("=" * 60)


def main():
    parser = argparse.ArgumentParser(
        description='Check current market conditions for trading'
    )
    parser.add_argument('--detailed', '-d', action='store_true',
                        help='Show detailed analysis')
    parser.add_argument('--json', '-j', action='store_true',
                        help='Output as JSON')

    args = parser.parse_args()

    try:
        checker = MarketConditionsChecker()

        if args.json:
            result = checker.check(detailed=args.detailed)
            print(json.dumps(result, indent=2))
        else:
            checker.print_check(detailed=args.detailed)

    except ImportError as e:
        print(f"\nError: {e}")
    except Exception as e:
        print(f"\nError: {e}")


if __name__ == '__main__':
    main()
