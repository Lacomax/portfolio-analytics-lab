#!/usr/bin/env python3
"""
Analyze live trading data for score vs outcome relationship.
"""

import json
from collections import defaultdict
from pathlib import Path


def main():
    # Load trade data
    data_file = Path(__file__).parent.parent / "data" / "paper_trading_v3.json"

    if not data_file.exists():
        print(f"Error: {data_file} not found")
        return

    data = json.loads(data_file.read_text())

    # Collect all trades with scores
    trades_by_score = defaultdict(
        lambda: {"trades": 0, "wins": 0, "pnl": 0, "long": 0, "short": 0}
    )
    quality_stats = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0})
    portfolio_score_stats = defaultdict(
        lambda: defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0})
    )

    all_scores = []

    for pf_name in ["conservative", "hybrid", "smart", "carver"]:
        pf = data.get(pf_name, {})
        for trade in pf.get("trades_history", []):
            score = trade.get("signal_score", trade.get("entry_score", 0))
            quality = trade.get("signal_quality", trade.get("entry_quality", "UNKNOWN"))
            direction = trade.get("direction", "long")
            pnl = trade.get("pnl", 0)

            if score == 0:
                continue

            all_scores.append(abs(score))

            # Score bin analysis
            abs_score = abs(score)
            score_bin = f"{int(abs_score // 10) * 10}-{int(abs_score // 10) * 10 + 9}"
            trades_by_score[score_bin]["trades"] += 1
            trades_by_score[score_bin]["pnl"] += pnl
            if pnl > 0:
                trades_by_score[score_bin]["wins"] += 1
            if direction == "long":
                trades_by_score[score_bin]["long"] += 1
            else:
                trades_by_score[score_bin]["short"] += 1

            # Quality analysis
            quality_stats[quality]["trades"] += 1
            quality_stats[quality]["pnl"] += pnl
            if pnl > 0:
                quality_stats[quality]["wins"] += 1

            # Portfolio-specific score analysis
            portfolio_score_stats[pf_name.upper()][score_bin]["trades"] += 1
            portfolio_score_stats[pf_name.upper()][score_bin]["pnl"] += pnl
            if pnl > 0:
                portfolio_score_stats[pf_name.upper()][score_bin]["wins"] += 1

    # Print results
    print("\n" + "=" * 90)
    print("LIVE TRADING DATA - Score vs Outcome Analysis")
    print("=" * 90)

    print(
        f"\n{'Score Bin':<12} | {'Trades':>7} | {'Wins':>5} | {'WR%':>6} | {'P&L':>10} | {'Avg P&L':>9} | {'Long':>5} | {'Short':>5}"
    )
    print("-" * 90)

    sorted_bins = [
        "30-39",
        "40-49",
        "50-59",
        "60-69",
        "70-79",
        "80-89",
        "90-99",
        "100-109",
    ]

    for bin_key in sorted_bins:
        if bin_key in trades_by_score:
            d = trades_by_score[bin_key]
            if d["trades"] > 0:
                wr = d["wins"] / d["trades"] * 100
                avg = d["pnl"] / d["trades"]
                print(
                    f"{bin_key:<12} | {d['trades']:>7} | {d['wins']:>5} | {wr:>5.1f}% | ${d['pnl']:>+8.0f} | ${avg:>+7.1f} | {d['long']:>5} | {d['short']:>5}"
                )

    print("-" * 90)
    total_trades = sum(d["trades"] for d in trades_by_score.values())
    total_wins = sum(d["wins"] for d in trades_by_score.values())
    total_pnl = sum(d["pnl"] for d in trades_by_score.values())
    total_avg = total_pnl / total_trades if total_trades else 0
    total_wr = total_wins / total_trades * 100 if total_trades else 0
    print(
        f"{'TOTAL':<12} | {total_trades:>7} | {total_wins:>5} | {total_wr:>5.1f}% | ${total_pnl:>+8.0f} | ${total_avg:>+7.1f}"
    )

    # Quality analysis
    print("\n" + "=" * 60)
    print("QUALITY vs Outcome Analysis")
    print("=" * 60)
    print(f"{'Quality':<12} | {'Trades':>7} | {'Wins':>5} | {'WR%':>6} | {'P&L':>10}")
    print("-" * 60)

    for quality in ["EXCELLENT", "GOOD", "FAIR", "POOR"]:
        if quality in quality_stats:
            d = quality_stats[quality]
            if d["trades"] > 0:
                wr = d["wins"] / d["trades"] * 100
                print(
                    f"{quality:<12} | {d['trades']:>7} | {d['wins']:>5} | {wr:>5.1f}% | ${d['pnl']:>+8.0f}"
                )

    # Score statistics
    if all_scores:
        import numpy as np

        scores_arr = np.array(all_scores)
        print("\n" + "=" * 60)
        print("SCORE DISTRIBUTION")
        print("=" * 60)
        print(f"  Mean score:    {np.mean(scores_arr):.1f}")
        print(f"  Median score:  {np.median(scores_arr):.1f}")
        print(f"  Min score:     {np.min(scores_arr):.1f}")
        print(f"  Max score:     {np.max(scores_arr):.1f}")
        print(f"  Std dev:       {np.std(scores_arr):.1f}")

        # Percentiles
        print("\n  Percentiles:")
        for pct in [25, 50, 75, 90, 95]:
            val = np.percentile(scores_arr, pct)
            print(f"    {pct}th: {val:.1f}")

    # Recommendations
    print("\n" + "=" * 60)
    print("RECOMMENDATIONS")
    print("=" * 60)

    # Find optimal threshold
    best_wr = 0
    best_bin = None
    for bin_key in sorted_bins:
        if bin_key in trades_by_score:
            d = trades_by_score[bin_key]
            if d["trades"] >= 5:  # Minimum sample
                wr = d["wins"] / d["trades"] * 100
                if wr > best_wr:
                    best_wr = wr
                    best_bin = bin_key

    if best_bin:
        print(f"\n  [*] Best score bin: {best_bin} with {best_wr:.1f}% win rate")

    # Check for exhaustion
    for high_bin in ["80-89", "90-99", "100-109"]:
        if high_bin in trades_by_score:
            d = trades_by_score[high_bin]
            if d["trades"] >= 3:
                wr = d["wins"] / d["trades"] * 100
                # Compare to 50-69 range
                mid_trades = sum(
                    trades_by_score.get(b, {}).get("trades", 0)
                    for b in ["50-59", "60-69"]
                )
                mid_wins = sum(
                    trades_by_score.get(b, {}).get("wins", 0)
                    for b in ["50-59", "60-69"]
                )
                if mid_trades > 0:
                    mid_wr = mid_wins / mid_trades * 100
                    if wr < mid_wr - 10:  # More than 10% worse
                        print(
                            f"\n  [!] EXHAUSTION WARNING: {high_bin} scores have {wr:.1f}% WR vs {mid_wr:.1f}% for mid-range"
                        )


if __name__ == "__main__":
    main()
