#!/usr/bin/env python3
"""
Paper vs Live Comparison Script
===============================
Compare V3 paper trades with IB Live trades to analyze execution quality.

Usage:
    python scripts/compare_paper_live.py              # Full comparison
    python scripts/compare_paper_live.py --summary    # Summary only
    python scripts/compare_paper_live.py --current    # Compare current positions only
"""

import argparse
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

# Configuration
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
FINDINGS_DIR = Path(__file__).resolve().parent.parent / "findings"

# Try to import numpy/scipy for statistics
try:
    import numpy as np

    HAS_NUMPY = True
except ImportError:
    HAS_NUMPY = False


def load_v3_state() -> Optional[Dict]:
    """Load V3 paper trading state."""
    state_file = DATA_DIR / "paper_trading_v3.json"
    if not state_file.exists():
        return None
    with open(state_file) as f:
        return json.load(f)


def load_ib_live_state() -> Optional[Dict]:
    """Load IB Live trading state."""
    state_file = DATA_DIR / "paper_trading_ib_live.json"
    if not state_file.exists():
        return None
    with open(state_file) as f:
        return json.load(f)


def load_v3_decisions() -> List[Dict]:
    """Load V3 decisions for historical comparison."""
    decisions_file = DATA_DIR / "v3_decisions.jsonl"
    if not decisions_file.exists():
        return []

    decisions = []
    with open(decisions_file) as f:
        for line in f:
            if line.strip():
                try:
                    decisions.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return decisions


def load_ib_live_decisions() -> List[Dict]:
    """Load IB Live decisions for historical comparison."""
    decisions_file = DATA_DIR / "ib_live_decisions.jsonl"
    if not decisions_file.exists():
        return []

    decisions = []
    with open(decisions_file) as f:
        for line in f:
            if line.strip():
                try:
                    decisions.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return decisions


def extract_v3_trades(state: Dict) -> List[Dict]:
    """Extract all trades from V3 state (all portfolios)."""
    trades = []

    # Get trades from HYBRID portfolio (IB Live mirrors HYBRID logic)
    hybrid = state.get("hybrid", {})
    for trade in hybrid.get("trade_history", []):
        trade["source"] = "V3_HYBRID"
        trades.append(trade)

    # Also get current positions
    for pos in hybrid.get("position_details", []):
        pos["source"] = "V3_HYBRID"
        pos["status"] = "OPEN"
        trades.append(pos)

    return trades


def extract_ib_trades(state: Dict) -> List[Dict]:
    """Extract all trades from IB Live state."""
    trades = []

    # Closed trades
    for trade in state.get("trade_history", []):
        trade["source"] = "IB_LIVE"
        trades.append(trade)

    # Current positions
    for symbol, pos in state.get("positions", {}).items():
        pos["source"] = "IB_LIVE"
        pos["status"] = "OPEN"
        trades.append(pos)

    return trades


def match_trades(v3_trades: List[Dict], ib_trades: List[Dict]) -> List[Dict]:
    """Match V3 trades with IB trades by symbol and time window."""
    matched = []
    used_ib = set()

    for v3 in v3_trades:
        v3_symbol = v3.get("symbol", "")
        v3_time_str = v3.get("entry_time", "")

        if not v3_time_str:
            continue

        try:
            v3_time = datetime.fromisoformat(v3_time_str)
        except (ValueError, TypeError):
            continue

        # Find matching IB trade within 30 minutes
        best_match = None
        best_diff = timedelta(minutes=30)

        for i, ib in enumerate(ib_trades):
            if i in used_ib:
                continue

            ib_symbol = ib.get("symbol", "")
            ib_time_str = ib.get("entry_time", "")

            if ib_symbol != v3_symbol or not ib_time_str:
                continue

            try:
                ib_time = datetime.fromisoformat(ib_time_str)
            except (ValueError, TypeError):
                continue

            diff = abs(ib_time - v3_time)
            if diff < best_diff:
                best_diff = diff
                best_match = (i, ib)

        if best_match:
            idx, ib = best_match
            used_ib.add(idx)
            matched.append(
                {
                    "symbol": v3_symbol,
                    "v3": v3,
                    "ib": ib,
                    "time_diff_seconds": best_diff.total_seconds(),
                }
            )

    return matched


def calculate_slippage(matched_trades: List[Dict]) -> Dict:
    """Calculate slippage statistics."""
    slippages = []
    slippage_pct = []

    for match in matched_trades:
        v3_entry = match["v3"].get("entry_price", 0)
        ib_entry = match["ib"].get("entry_price", 0)

        if v3_entry > 0 and ib_entry > 0:
            slip = ib_entry - v3_entry
            slip_pct = (slip / v3_entry) * 100
            slippages.append(slip)
            slippage_pct.append(slip_pct)
            match["slippage"] = slip
            match["slippage_pct"] = slip_pct

    if not slippages:
        return {"count": 0}

    if HAS_NUMPY:
        return {
            "count": len(slippages),
            "mean": float(np.mean(slippages)),
            "mean_pct": float(np.mean(slippage_pct)),
            "std": float(np.std(slippages)),
            "std_pct": float(np.std(slippage_pct)),
            "min": float(np.min(slippages)),
            "max": float(np.max(slippages)),
            "median": float(np.median(slippages)),
        }
    else:
        # Fallback without numpy
        sorted_slip = sorted(slippages)
        return {
            "count": len(slippages),
            "mean": sum(slippages) / len(slippages),
            "mean_pct": sum(slippage_pct) / len(slippage_pct),
            "min": min(slippages),
            "max": max(slippages),
            "median": sorted_slip[len(sorted_slip) // 2],
        }


def calculate_score_correlation(matched_trades: List[Dict]) -> Dict:
    """Calculate signal score correlation between V3 and IB."""
    v3_scores = []
    ib_scores = []

    for match in matched_trades:
        v3_score = match["v3"].get("signal_score")
        ib_score = match["ib"].get("signal_score")

        # IB may have v3_signal_score field
        if ib_score is None:
            ib_score = match["ib"].get("v3_signal_score")

        if v3_score is not None and ib_score is not None:
            v3_scores.append(v3_score)
            ib_scores.append(ib_score)

    if len(v3_scores) < 3:
        return {"count": len(v3_scores), "correlation": None}

    if HAS_NUMPY:
        corr = float(np.corrcoef(v3_scores, ib_scores)[0, 1])
        return {
            "count": len(v3_scores),
            "correlation": corr,
            "v3_mean": float(np.mean(v3_scores)),
            "ib_mean": float(np.mean(ib_scores)),
        }
    else:
        # Simple correlation without numpy
        n = len(v3_scores)
        v3_mean = sum(v3_scores) / n
        ib_mean = sum(ib_scores) / n

        num = sum((v3_scores[i] - v3_mean) * (ib_scores[i] - ib_mean) for i in range(n))
        denom1 = sum((v - v3_mean) ** 2 for v in v3_scores) ** 0.5
        denom2 = sum((v - ib_mean) ** 2 for v in ib_scores) ** 0.5

        if denom1 > 0 and denom2 > 0:
            corr = num / (denom1 * denom2)
        else:
            corr = 0

        return {
            "count": n,
            "correlation": corr,
            "v3_mean": v3_mean,
            "ib_mean": ib_mean,
        }


def compare_current_positions(v3_state: Dict, ib_state: Dict) -> List[Dict]:
    """Compare currently open positions between V3 and IB Live."""
    comparisons = []

    # Get HYBRID positions (IB Live uses HYBRID strategy)
    hybrid = v3_state.get("hybrid", {})
    v3_positions = {p["symbol"]: p for p in hybrid.get("position_details", [])}
    ib_positions = ib_state.get("positions", {})

    # All symbols from both
    all_symbols = set(v3_positions.keys()) | set(ib_positions.keys())

    for symbol in sorted(all_symbols):
        v3_pos = v3_positions.get(symbol)
        ib_pos = ib_positions.get(symbol)

        comparison = {
            "symbol": symbol,
            "in_v3": v3_pos is not None,
            "in_ib": ib_pos is not None,
        }

        if v3_pos and ib_pos:
            # Both have position
            comparison["match"] = True
            comparison["v3_entry"] = v3_pos.get("entry_price", 0)
            comparison["ib_entry"] = ib_pos.get("entry_price", 0)
            comparison["v3_current"] = v3_pos.get("current_price", 0)
            comparison["v3_pnl"] = v3_pos.get("pnl", 0)

            # Calculate entry slippage
            if comparison["v3_entry"] > 0:
                comparison["entry_slippage"] = (
                    comparison["ib_entry"] - comparison["v3_entry"]
                )
                comparison["entry_slippage_pct"] = (
                    comparison["entry_slippage"] / comparison["v3_entry"]
                ) * 100

            # Compare stops
            comparison["v3_stop"] = v3_pos.get("stop_loss", 0)
            comparison["ib_stop"] = ib_pos.get("current_stop", 0)

            # Compare scores
            comparison["v3_score"] = v3_pos.get("signal_score")
            comparison["ib_score"] = ib_pos.get("signal_score")
        else:
            comparison["match"] = False

            if v3_pos:
                comparison["v3_entry"] = v3_pos.get("entry_price", 0)
                comparison["v3_score"] = v3_pos.get("signal_score")

            if ib_pos:
                comparison["ib_entry"] = ib_pos.get("entry_price", 0)
                comparison["ib_score"] = ib_pos.get("signal_score")

        comparisons.append(comparison)

    return comparisons


def generate_report(
    matched_trades: List[Dict],
    slippage_stats: Dict,
    score_corr: Dict,
    position_comparisons: List[Dict],
    v3_state: Dict,
    ib_state: Dict,
) -> str:
    """Generate markdown comparison report."""
    now = datetime.now()

    report = f"""# Paper vs Live Comparison Report

**Generated:** {now.strftime('%Y-%m-%d %H:%M:%S')}

---

## Executive Summary

| Metric | Value |
|--------|-------|
| Matched Trades | {len(matched_trades)} |
| V3 HYBRID Equity | ${v3_state.get('hybrid', {}).get('equity', 10000):,.2f} |
| IB Live Equity | ${ib_state.get('equity', 0):,.2f} |
| Avg Entry Slippage | {slippage_stats.get('mean_pct', 0):.3f}% |
| Score Correlation | {score_corr.get('correlation', 'N/A'):.3f if score_corr.get('correlation') else 'N/A'} |

---

## Slippage Analysis

Entry slippage = IB entry price - V3 entry price (positive means IB paid more)

| Statistic | Value | Value (%) |
|-----------|-------|-----------|
| Trades Analyzed | {slippage_stats.get('count', 0)} | - |
| Mean Slippage | ${slippage_stats.get('mean', 0):.4f} | {slippage_stats.get('mean_pct', 0):.4f}% |
| Median Slippage | ${slippage_stats.get('median', 0):.4f} | - |
| Std Deviation | ${slippage_stats.get('std', 0):.4f} | {slippage_stats.get('std_pct', 0):.4f}% |
| Min Slippage | ${slippage_stats.get('min', 0):.4f} | - |
| Max Slippage | ${slippage_stats.get('max', 0):.4f} | - |

### Interpretation
"""

    if slippage_stats.get("count", 0) > 0:
        mean_pct = slippage_stats.get("mean_pct", 0)
        if mean_pct < 0.05:
            report += "- **Excellent execution** - Slippage under 0.05%\n"
        elif mean_pct < 0.10:
            report += "- **Good execution** - Slippage under 0.10%\n"
        elif mean_pct < 0.20:
            report += "- **Acceptable execution** - Slippage under 0.20%\n"
        else:
            report += "- **High slippage** - Consider limit orders or smaller position sizes\n"
    else:
        report += "- Insufficient data for slippage analysis\n"

    report += f"""
---

## Signal Score Correlation

Compares signal scores between V3 and IB Live for matched trades.

| Metric | Value |
|--------|-------|
| Trades Compared | {score_corr.get('count', 0)} |
| Correlation | {score_corr.get('correlation', 'N/A'):.4f if score_corr.get('correlation') else 'N/A'} |
| V3 Mean Score | {score_corr.get('v3_mean', 0):.2f} |
| IB Mean Score | {score_corr.get('ib_mean', 0):.2f} |

### Interpretation
"""

    corr = score_corr.get("correlation")
    if corr is not None:
        if corr > 0.9:
            report += (
                "- **Very high correlation** - V3 and IB using consistent signals\n"
            )
        elif corr > 0.7:
            report += "- **Good correlation** - Minor differences in signal timing\n"
        elif corr > 0.5:
            report += (
                "- **Moderate correlation** - Some divergence in signal detection\n"
            )
        else:
            report += (
                "- **Low correlation** - Significant differences in signal generation\n"
            )
    else:
        report += "- Insufficient data for correlation analysis\n"

    report += """
---

## Current Position Comparison

Comparing open positions between V3 HYBRID and IB Live.

| Symbol | V3 | IB | Match | V3 Entry | IB Entry | Slippage | V3 Score | IB Score |
|--------|----|----|-------|----------|----------|----------|----------|----------|
"""

    for comp in position_comparisons:
        v3_mark = "✓" if comp["in_v3"] else "-"
        ib_mark = "✓" if comp["in_ib"] else "-"
        match_mark = "✓" if comp["match"] else "✗"

        v3_entry = f"${comp.get('v3_entry', 0):.2f}" if comp.get("v3_entry") else "-"
        ib_entry = f"${comp.get('ib_entry', 0):.2f}" if comp.get("ib_entry") else "-"
        slippage = (
            f"{comp.get('entry_slippage_pct', 0):+.3f}%"
            if comp.get("entry_slippage_pct") is not None
            else "-"
        )
        v3_score = (
            f"{comp.get('v3_score', 0):.1f}"
            if comp.get("v3_score") is not None
            else "-"
        )
        ib_score = (
            f"{comp.get('ib_score', 0):.1f}"
            if comp.get("ib_score") is not None
            else "-"
        )

        report += f"| {comp['symbol']} | {v3_mark} | {ib_mark} | {match_mark} | {v3_entry} | {ib_entry} | {slippage} | {v3_score} | {ib_score} |\n"

    if not position_comparisons:
        report += "| - | - | - | - | - | - | - | - | - |\n"

    report += """
---

## Matched Trade Details

"""

    if matched_trades:
        report += (
            "| Symbol | Time Diff | V3 Entry | IB Entry | Slippage (%) | Direction |\n"
        )
        report += (
            "|--------|-----------|----------|----------|--------------|----------|\n"
        )

        for match in matched_trades[:20]:  # Limit to 20 for readability
            symbol = match["symbol"]
            time_diff = f"{match.get('time_diff_seconds', 0):.0f}s"
            v3_entry = f"${match['v3'].get('entry_price', 0):.2f}"
            ib_entry = f"${match['ib'].get('entry_price', 0):.2f}"
            slip_pct = f"{match.get('slippage_pct', 0):+.3f}%"
            direction = match["v3"].get("direction", "N/A")

            report += f"| {symbol} | {time_diff} | {v3_entry} | {ib_entry} | {slip_pct} | {direction} |\n"
    else:
        report += "No matched trades found.\n"

    report += """
---

## Recommendations

"""

    # Generate recommendations based on analysis
    recommendations = []

    if slippage_stats.get("count", 0) > 5:
        mean_pct = slippage_stats.get("mean_pct", 0)
        if mean_pct > 0.15:
            recommendations.append(
                "- Consider using limit orders instead of market orders to reduce slippage"
            )
        if abs(mean_pct) > 0.05:
            recommendations.append(
                "- Review entry timing - IB may be entering at different price levels"
            )

    # Check position mismatches
    v3_only = [c for c in position_comparisons if c["in_v3"] and not c["in_ib"]]
    ib_only = [c for c in position_comparisons if c["in_ib"] and not c["in_v3"]]

    if v3_only:
        recommendations.append(
            f"- {len(v3_only)} position(s) in V3 but not IB: {[c['symbol'] for c in v3_only]}"
        )
    if ib_only:
        recommendations.append(
            f"- {len(ib_only)} position(s) in IB but not V3: {[c['symbol'] for c in ib_only]}"
        )

    if not recommendations:
        recommendations.append("- No significant issues detected")
        recommendations.append("- Continue monitoring for larger sample size")

    report += "\n".join(recommendations) + "\n"

    return report


def main():
    parser = argparse.ArgumentParser(description="Paper vs Live Comparison")
    parser.add_argument("--summary", action="store_true", help="Print summary only")
    parser.add_argument(
        "--current", action="store_true", help="Compare current positions only"
    )
    args = parser.parse_args()

    print("=" * 60)
    print("PAPER VS LIVE COMPARISON")
    print("=" * 60)
    print(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # Load data
    print("\nLoading data...")
    v3_state = load_v3_state()
    if not v3_state:
        print("ERROR: V3 state file not found")
        return 1

    ib_state = load_ib_live_state()
    if not ib_state:
        print("ERROR: IB Live state file not found")
        return 1

    print(
        f"  V3 HYBRID equity: ${v3_state.get('hybrid', {}).get('equity', 10000):,.2f}"
    )
    print(f"  IB Live equity: ${ib_state.get('equity', 0):,.2f}")

    # Current positions comparison
    print("\nComparing current positions...")
    position_comparisons = compare_current_positions(v3_state, ib_state)

    matched = len([c for c in position_comparisons if c["match"]])
    v3_only = len([c for c in position_comparisons if c["in_v3"] and not c["in_ib"]])
    ib_only = len([c for c in position_comparisons if c["in_ib"] and not c["in_v3"]])

    print(f"  Matched: {matched}")
    print(f"  V3 only: {v3_only}")
    print(f"  IB only: {ib_only}")

    if args.current:
        print("\n" + "-" * 40)
        print("CURRENT POSITIONS DETAIL")
        print("-" * 40)
        for comp in position_comparisons:
            status = (
                "MATCH" if comp["match"] else "V3 ONLY" if comp["in_v3"] else "IB ONLY"
            )
            print(f"  {comp['symbol']:<10} [{status}]")
            if comp.get("entry_slippage_pct") is not None:
                print(f"             Entry slip: {comp['entry_slippage_pct']:+.3f}%")
        return 0

    # Extract and match trades
    print("\nMatching historical trades...")
    v3_trades = extract_v3_trades(v3_state)
    ib_trades = extract_ib_trades(ib_state)

    print(f"  V3 trades: {len(v3_trades)}")
    print(f"  IB trades: {len(ib_trades)}")

    matched_trades = match_trades(v3_trades, ib_trades)
    print(f"  Matched: {len(matched_trades)}")

    # Calculate statistics
    print("\nCalculating statistics...")
    slippage_stats = calculate_slippage(matched_trades)
    score_corr = calculate_score_correlation(matched_trades)

    if args.summary:
        print("\n" + "-" * 40)
        print("SUMMARY")
        print("-" * 40)
        print(f"  Matched trades: {len(matched_trades)}")
        print(f"  Avg slippage: {slippage_stats.get('mean_pct', 0):.4f}%")
        print(f"  Score correlation: {score_corr.get('correlation', 'N/A')}")
        return 0

    # Generate report
    print("\nGenerating report...")
    report = generate_report(
        matched_trades,
        slippage_stats,
        score_corr,
        position_comparisons,
        v3_state,
        ib_state,
    )

    # Save report
    FINDINGS_DIR.mkdir(parents=True, exist_ok=True)
    output_file = FINDINGS_DIR / "PAPER_VS_LIVE.md"
    with open(output_file, "w") as f:
        f.write(report)

    print(f"\nReport saved to: {output_file}")

    # Print summary
    print("\n" + "=" * 60)
    print("COMPARISON SUMMARY")
    print("=" * 60)
    print(f"  Matched trades: {len(matched_trades)}")
    print(f"  Avg entry slippage: {slippage_stats.get('mean_pct', 0):+.4f}%")
    print(
        f"  Score correlation: {score_corr.get('correlation', 'N/A'):.3f if score_corr.get('correlation') else 'N/A'}"
    )
    print(f"  Position match rate: {matched}/{matched + v3_only + ib_only}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
