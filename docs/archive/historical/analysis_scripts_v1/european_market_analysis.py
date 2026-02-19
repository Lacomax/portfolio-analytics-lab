#!/usr/bin/env python3
"""
European Market Analysis Script
================================
Analyzes European stocks for trading during EU market hours.

European Market Hours (in ET for comparison):
- London (LSE): 3:00 AM - 11:30 AM ET
- Frankfurt (XETRA): 3:00 AM - 11:30 AM ET
- Paris (Euronext): 3:00 AM - 11:30 AM ET
- Amsterdam: 3:00 AM - 11:30 AM ET
- Milan: 3:00 AM - 11:30 AM ET
- Madrid: 3:00 AM - 11:30 AM ET
- Swiss (SIX): 3:00 AM - 11:30 AM ET

yfinance suffixes:
- .L = London
- .DE = Frankfurt (XETRA)
- .PA = Paris
- .AS = Amsterdam
- .MI = Milan
- .MC = Madrid
- .SW = Swiss
"""

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import yfinance as yf

from src.signals.unified_scorer import UnifiedSignalScorer

# =============================================================================
# EUROPEAN SYMBOLS DATABASE
# =============================================================================

EUROPEAN_SYMBOLS = {
    # -------------------------------------------------------------------------
    # LONDON STOCK EXCHANGE (.L) - Major indices: FTSE 100, FTSE 250
    # -------------------------------------------------------------------------
    "uk_large_cap": {
        "BP.L": {"name": "BP plc", "sector": "energy", "volatility": "medium"},
        "SHEL.L": {"name": "Shell", "sector": "energy", "volatility": "medium"},
        "HSBA.L": {"name": "HSBC", "sector": "banking", "volatility": "medium"},
        "AZN.L": {"name": "AstraZeneca", "sector": "pharma", "volatility": "medium"},
        "GSK.L": {"name": "GSK plc", "sector": "pharma", "volatility": "low"},
        "RIO.L": {"name": "Rio Tinto", "sector": "mining", "volatility": "high"},
        "GLEN.L": {"name": "Glencore", "sector": "mining", "volatility": "high"},
        "AAL.L": {"name": "Anglo American", "sector": "mining", "volatility": "high"},
        "LLOY.L": {
            "name": "Lloyds Banking",
            "sector": "banking",
            "volatility": "medium",
        },
        "BARC.L": {"name": "Barclays", "sector": "banking", "volatility": "high"},
        "VOD.L": {"name": "Vodafone", "sector": "telecom", "volatility": "medium"},
        "BT-A.L": {"name": "BT Group", "sector": "telecom", "volatility": "medium"},
        "BA.L": {"name": "BAE Systems", "sector": "defense", "volatility": "medium"},
        "RR.L": {"name": "Rolls-Royce", "sector": "aerospace", "volatility": "high"},
    },
    # -------------------------------------------------------------------------
    # FRANKFURT XETRA (.DE) - Major index: DAX 40
    # -------------------------------------------------------------------------
    "german_dax": {
        "SAP.DE": {"name": "SAP", "sector": "tech", "volatility": "medium"},
        "SIE.DE": {"name": "Siemens", "sector": "industrial", "volatility": "medium"},
        "ALV.DE": {"name": "Allianz", "sector": "insurance", "volatility": "medium"},
        "DTE.DE": {
            "name": "Deutsche Telekom",
            "sector": "telecom",
            "volatility": "low",
        },
        "BAS.DE": {"name": "BASF", "sector": "chemicals", "volatility": "medium"},
        "BMW.DE": {"name": "BMW", "sector": "auto", "volatility": "medium"},
        "MBG.DE": {"name": "Mercedes-Benz", "sector": "auto", "volatility": "medium"},
        "VOW3.DE": {"name": "Volkswagen", "sector": "auto", "volatility": "medium"},
        "DBK.DE": {"name": "Deutsche Bank", "sector": "banking", "volatility": "high"},
        "IFX.DE": {
            "name": "Infineon",
            "sector": "semiconductors",
            "volatility": "high",
        },
        "ADS.DE": {"name": "Adidas", "sector": "consumer", "volatility": "medium"},
        "DPW.DE": {"name": "DHL Group", "sector": "logistics", "volatility": "medium"},
        "RWE.DE": {"name": "RWE", "sector": "energy", "volatility": "medium"},
        "1COV.DE": {"name": "Covestro", "sector": "chemicals", "volatility": "high"},
    },
    # -------------------------------------------------------------------------
    # PARIS EURONEXT (.PA) - Major index: CAC 40
    # -------------------------------------------------------------------------
    "french_cac": {
        "MC.PA": {"name": "LVMH", "sector": "luxury", "volatility": "medium"},
        "OR.PA": {"name": "L'Oreal", "sector": "consumer", "volatility": "low"},
        "TTE.PA": {"name": "TotalEnergies", "sector": "energy", "volatility": "medium"},
        "SAN.PA": {"name": "Sanofi", "sector": "pharma", "volatility": "low"},
        "AIR.PA": {"name": "Airbus", "sector": "aerospace", "volatility": "medium"},
        "BNP.PA": {"name": "BNP Paribas", "sector": "banking", "volatility": "medium"},
        "SU.PA": {
            "name": "Schneider Electric",
            "sector": "industrial",
            "volatility": "medium",
        },
        "AI.PA": {"name": "Air Liquide", "sector": "chemicals", "volatility": "low"},
        "KER.PA": {"name": "Kering", "sector": "luxury", "volatility": "high"},
        "SAF.PA": {"name": "Safran", "sector": "aerospace", "volatility": "medium"},
        "ORA.PA": {"name": "Orange", "sector": "telecom", "volatility": "low"},
        "SGO.PA": {
            "name": "Saint-Gobain",
            "sector": "materials",
            "volatility": "medium",
        },
        "CAP.PA": {"name": "Capgemini", "sector": "tech", "volatility": "medium"},
        "STM.PA": {
            "name": "STMicroelectronics",
            "sector": "semiconductors",
            "volatility": "high",
        },
    },
    # -------------------------------------------------------------------------
    # AMSTERDAM (.AS) - Major index: AEX 25
    # -------------------------------------------------------------------------
    "dutch_aex": {
        "ASML.AS": {"name": "ASML", "sector": "semiconductors", "volatility": "high"},
        "INGA.AS": {"name": "ING Group", "sector": "banking", "volatility": "medium"},
        "AD.AS": {"name": "Ahold Delhaize", "sector": "retail", "volatility": "low"},
        "PHIA.AS": {"name": "Philips", "sector": "healthcare", "volatility": "high"},
        "UNA.AS": {"name": "Unilever", "sector": "consumer", "volatility": "low"},
        "HEIA.AS": {"name": "Heineken", "sector": "beverages", "volatility": "low"},
        "ABN.AS": {"name": "ABN AMRO", "sector": "banking", "volatility": "medium"},
        "AKZA.AS": {"name": "AkzoNobel", "sector": "chemicals", "volatility": "medium"},
        "DSM.AS": {
            "name": "DSM-Firmenich",
            "sector": "chemicals",
            "volatility": "medium",
        },
        "RAND.AS": {"name": "Randstad", "sector": "services", "volatility": "medium"},
    },
    # -------------------------------------------------------------------------
    # SWISS (.SW) - Major index: SMI
    # -------------------------------------------------------------------------
    "swiss_smi": {
        "NESN.SW": {"name": "Nestle", "sector": "consumer", "volatility": "low"},
        "NOVN.SW": {"name": "Novartis", "sector": "pharma", "volatility": "low"},
        "ROG.SW": {"name": "Roche", "sector": "pharma", "volatility": "low"},
        "UBSG.SW": {"name": "UBS", "sector": "banking", "volatility": "medium"},
        "CSGN.SW": {"name": "Credit Suisse", "sector": "banking", "volatility": "high"},
        "ABBN.SW": {"name": "ABB", "sector": "industrial", "volatility": "medium"},
        "SREN.SW": {"name": "Swiss Re", "sector": "insurance", "volatility": "medium"},
        "ZURN.SW": {
            "name": "Zurich Insurance",
            "sector": "insurance",
            "volatility": "low",
        },
        "LONN.SW": {"name": "Lonza", "sector": "pharma", "volatility": "medium"},
        "GEBN.SW": {"name": "Geberit", "sector": "industrial", "volatility": "medium"},
    },
    # -------------------------------------------------------------------------
    # SPANISH (.MC) - Major index: IBEX 35
    # -------------------------------------------------------------------------
    "spanish_ibex": {
        "SAN.MC": {
            "name": "Banco Santander",
            "sector": "banking",
            "volatility": "high",
        },
        "BBVA.MC": {"name": "BBVA", "sector": "banking", "volatility": "high"},
        "TEF.MC": {"name": "Telefonica", "sector": "telecom", "volatility": "medium"},
        "IBE.MC": {"name": "Iberdrola", "sector": "utilities", "volatility": "low"},
        "ITX.MC": {"name": "Inditex", "sector": "retail", "volatility": "medium"},
        "REP.MC": {"name": "Repsol", "sector": "energy", "volatility": "medium"},
        "AENA.MC": {"name": "AENA", "sector": "transport", "volatility": "medium"},
        "FER.MC": {
            "name": "Ferrovial",
            "sector": "construction",
            "volatility": "medium",
        },
    },
    # -------------------------------------------------------------------------
    # ITALIAN (.MI) - Major index: FTSE MIB
    # -------------------------------------------------------------------------
    "italian_mib": {
        "ISP.MI": {
            "name": "Intesa Sanpaolo",
            "sector": "banking",
            "volatility": "high",
        },
        "UCG.MI": {"name": "UniCredit", "sector": "banking", "volatility": "high"},
        "ENI.MI": {"name": "ENI", "sector": "energy", "volatility": "medium"},
        "ENEL.MI": {"name": "Enel", "sector": "utilities", "volatility": "medium"},
        "RACE.MI": {"name": "Ferrari", "sector": "auto", "volatility": "medium"},
        "G.MI": {"name": "Generali", "sector": "insurance", "volatility": "medium"},
        "STLA.MI": {"name": "Stellantis", "sector": "auto", "volatility": "high"},
        "TIT.MI": {"name": "Telecom Italia", "sector": "telecom", "volatility": "high"},
    },
    # -------------------------------------------------------------------------
    # EUROPEAN ETFS (US-Listed, trade during US hours but track EU)
    # -------------------------------------------------------------------------
    "eu_etfs_us": {
        "EWG": {"name": "iShares Germany", "sector": "etf", "volatility": "medium"},
        "EWU": {"name": "iShares UK", "sector": "etf", "volatility": "medium"},
        "EWQ": {"name": "iShares France", "sector": "etf", "volatility": "medium"},
        "EWP": {"name": "iShares Spain", "sector": "etf", "volatility": "medium"},
        "EWI": {"name": "iShares Italy", "sector": "etf", "volatility": "medium"},
        "EWL": {"name": "iShares Switzerland", "sector": "etf", "volatility": "low"},
        "EWN": {"name": "iShares Netherlands", "sector": "etf", "volatility": "medium"},
        "VGK": {
            "name": "Vanguard FTSE Europe",
            "sector": "etf",
            "volatility": "medium",
        },
        "FEZ": {"name": "SPDR Euro Stoxx 50", "sector": "etf", "volatility": "medium"},
        "HEDJ": {
            "name": "WisdomTree Europe Hedged",
            "sector": "etf",
            "volatility": "medium",
        },
    },
    # -------------------------------------------------------------------------
    # HIGH VOLATILITY EUROPEAN (for strategy testing)
    # -------------------------------------------------------------------------
    "eu_high_volatility": {
        "ASML.AS": {"name": "ASML", "sector": "semiconductors", "volatility": "high"},
        "IFX.DE": {
            "name": "Infineon",
            "sector": "semiconductors",
            "volatility": "high",
        },
        "STM.PA": {"name": "STMicro", "sector": "semiconductors", "volatility": "high"},
        "DBK.DE": {"name": "Deutsche Bank", "sector": "banking", "volatility": "high"},
        "BARC.L": {"name": "Barclays", "sector": "banking", "volatility": "high"},
        "RIO.L": {"name": "Rio Tinto", "sector": "mining", "volatility": "high"},
        "GLEN.L": {"name": "Glencore", "sector": "mining", "volatility": "high"},
        "RR.L": {"name": "Rolls-Royce", "sector": "aerospace", "volatility": "high"},
        "KER.PA": {"name": "Kering", "sector": "luxury", "volatility": "high"},
        "SAN.MC": {"name": "Santander", "sector": "banking", "volatility": "high"},
    },
}


def get_all_european_symbols() -> Dict[str, dict]:
    """Get flat dict of all European symbols."""
    all_symbols = {}
    for category, symbols in EUROPEAN_SYMBOLS.items():
        for symbol, info in symbols.items():
            all_symbols[symbol] = {**info, "category": category}
    return all_symbols


def test_data_availability(
    symbol: str, verbose: bool = True
) -> Tuple[bool, Optional[pd.DataFrame], str]:
    """
    Test if symbol has good data in yfinance.

    Returns:
        (success, dataframe, message)
    """
    try:
        ticker = yf.Ticker(symbol)

        # Test 1: Get info
        info = ticker.info
        if not info or "regularMarketPrice" not in info:
            return False, None, "No market data available"

        # Test 2: Get 5m data (60 days max)
        df_5m = ticker.history(period="60d", interval="5m")
        if df_5m.empty or len(df_5m) < 500:
            return False, None, f"Insufficient 5m data ({len(df_5m)} bars)"

        # Test 3: Check for gaps
        time_diffs = df_5m.index.to_series().diff().dropna()
        max_gap_hours = time_diffs.max().total_seconds() / 3600

        # Test 4: Get 1h data for 4h conversion
        df_1h = ticker.history(period="2y", interval="1h")

        # Test 5: Check volume (must have reasonable volume)
        avg_volume = df_5m["Volume"].mean()
        if avg_volume < 10000:
            return False, None, f"Low volume ({avg_volume:.0f})"

        # Calculate volatility (ATR%)
        df_5m["ATR"] = calculate_atr(df_5m, 14)
        atr_pct = (df_5m["ATR"].iloc[-1] / df_5m["Close"].iloc[-1]) * 100

        if verbose:
            print(f"  {symbol}:")
            print(f"    5m bars: {len(df_5m)}")
            print(f"    1h bars: {len(df_1h)}")
            print(f"    Avg volume: {avg_volume:,.0f}")
            print(f"    ATR%: {atr_pct:.2f}%")
            print(f"    Max gap: {max_gap_hours:.1f}h")

        return (
            True,
            df_5m,
            f"OK - {len(df_5m)} bars, vol={avg_volume:.0f}, ATR={atr_pct:.2f}%",
        )

    except Exception as e:
        return False, None, f"Error: {str(e)}"


def calculate_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calculate Average True Range."""
    high = df["High"]
    low = df["Low"]
    close = df["Close"].shift(1)

    tr1 = high - low
    tr2 = abs(high - close)
    tr3 = abs(low - close)

    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(period).mean()

    return atr


def run_simple_backtest(
    df: pd.DataFrame, symbol: str, scorer: UnifiedSignalScorer, verbose: bool = False
) -> Dict:
    """
    Run a simple backtest using the unified scorer.

    Returns dict with results.
    """
    trades = []
    in_position = False
    entry_price = 0
    entry_idx = 0
    direction = None
    stop_loss = 0
    target = 0

    # Need enough data for indicators
    min_bars = 100

    for i in range(min_bars, len(df) - 1):
        current_df = df.iloc[: i + 1].copy()
        current_price = current_df["Close"].iloc[-1]

        if in_position:
            # Check exit conditions
            hit_stop = (direction == "long" and current_price <= stop_loss) or (
                direction == "short" and current_price >= stop_loss
            )
            hit_target = (direction == "long" and current_price >= target) or (
                direction == "short" and current_price <= target
            )

            # Time stop: max 50 bars (about 4 hours in 5m)
            time_stop = (i - entry_idx) > 50

            if hit_stop or hit_target or time_stop:
                exit_price = current_price
                if direction == "long":
                    pnl_pct = ((exit_price - entry_price) / entry_price) * 100
                else:
                    pnl_pct = ((entry_price - exit_price) / entry_price) * 100

                trades.append(
                    {
                        "entry_idx": entry_idx,
                        "exit_idx": i,
                        "direction": direction,
                        "entry_price": entry_price,
                        "exit_price": exit_price,
                        "pnl_pct": pnl_pct,
                        "exit_reason": "stop"
                        if hit_stop
                        else ("target" if hit_target else "time"),
                    }
                )

                in_position = False
                continue
        else:
            # Check for entry signal
            try:
                signal = scorer.generate_signal(current_df, symbol)

                if signal is None:
                    continue

                # Only take GOOD or EXCELLENT quality
                if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
                    continue

                # Need strong signal
                if abs(signal.score) < 40:
                    continue

                # Determine direction
                if "LONG" in signal.direction:
                    direction = "long"
                elif "SHORT" in signal.direction:
                    direction = "short"
                else:
                    continue

                in_position = True
                entry_price = current_price
                entry_idx = i
                stop_loss = signal.stop_loss
                target = signal.target

            except Exception:
                continue

    # Calculate metrics
    if not trades:
        return {
            "symbol": symbol,
            "total_trades": 0,
            "win_rate": 0,
            "avg_win": 0,
            "avg_loss": 0,
            "profit_factor": 0,
            "total_return": 0,
            "sharpe": 0,
            "status": "NO_TRADES",
        }

    wins = [t for t in trades if t["pnl_pct"] > 0]
    losses = [t for t in trades if t["pnl_pct"] <= 0]

    win_rate = len(wins) / len(trades) * 100
    avg_win = np.mean([t["pnl_pct"] for t in wins]) if wins else 0
    avg_loss = np.mean([t["pnl_pct"] for t in losses]) if losses else 0

    gross_profit = sum(t["pnl_pct"] for t in wins) if wins else 0
    gross_loss = abs(sum(t["pnl_pct"] for t in losses)) if losses else 1
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0

    total_return = sum(t["pnl_pct"] for t in trades)

    # Simple Sharpe (annualized assuming 5m bars)
    returns = [t["pnl_pct"] for t in trades]
    if len(returns) > 1:
        sharpe = (
            np.mean(returns) / np.std(returns) * np.sqrt(252 * 78)
        )  # 78 5m bars per day
    else:
        sharpe = 0

    status = (
        "EXCELLENT"
        if win_rate >= 60 and profit_factor >= 1.3
        else "GOOD"
        if win_rate >= 55 and profit_factor >= 1.1
        else "FAIR"
        if win_rate >= 50
        else "POOR"
    )

    return {
        "symbol": symbol,
        "total_trades": len(trades),
        "win_rate": win_rate,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "profit_factor": profit_factor,
        "total_return": total_return,
        "sharpe": sharpe,
        "status": status,
        "trades": trades,
    }


def analyze_european_market(
    categories: Optional[List[str]] = None,
    test_data: bool = True,
    run_backtest: bool = True,
    verbose: bool = True,
) -> Dict:
    """
    Comprehensive analysis of European symbols.

    Args:
        categories: List of categories to analyze (None = all)
        test_data: Test data availability
        run_backtest: Run backtests
        verbose: Print progress

    Returns:
        Dict with analysis results
    """
    results = {
        "timestamp": datetime.now().isoformat(),
        "data_tests": {},
        "backtests": {},
        "validated": [],
        "failed": [],
        "summary": {},
    }

    all_symbols = get_all_european_symbols()

    if categories:
        all_symbols = {
            s: i for s, i in all_symbols.items() if i["category"] in categories
        }

    print(f"\n{'='*70}")
    print(f"EUROPEAN MARKET ANALYSIS - {len(all_symbols)} symbols")
    print(f"{'='*70}")

    scorer = UnifiedSignalScorer() if run_backtest else None

    for symbol, info in all_symbols.items():
        if verbose:
            print(f"\n[{symbol}] {info['name']} ({info['sector']})")

        # Test data availability
        if test_data:
            success, df, message = test_data_availability(symbol, verbose=False)
            results["data_tests"][symbol] = {"success": success, "message": message}

            if not success:
                if verbose:
                    print(f"  [SKIP] {message}")
                results["failed"].append(symbol)
                continue

            if verbose:
                print(f"  [DATA OK] {message}")

        # Run backtest
        if run_backtest and df is not None:
            if verbose:
                print("  Running backtest...")

            bt_result = run_simple_backtest(df, symbol, scorer, verbose=False)
            results["backtests"][symbol] = bt_result

            if verbose:
                print(f"    Trades: {bt_result['total_trades']}")
                print(f"    Win Rate: {bt_result['win_rate']:.1f}%")
                print(f"    Profit Factor: {bt_result['profit_factor']:.2f}")
                print(f"    Status: {bt_result['status']}")

            if bt_result["status"] in ["EXCELLENT", "GOOD"]:
                results["validated"].append(symbol)

        # Rate limit
        time.sleep(0.5)

    # Summary
    results["summary"] = {
        "total_tested": len(all_symbols),
        "data_ok": len([s for s, r in results["data_tests"].items() if r["success"]]),
        "validated": len(results["validated"]),
        "by_status": {},
    }

    for status in ["EXCELLENT", "GOOD", "FAIR", "POOR", "NO_TRADES"]:
        count = len(
            [s for s, r in results["backtests"].items() if r.get("status") == status]
        )
        results["summary"]["by_status"][status] = count

    print(f"\n{'='*70}")
    print("SUMMARY")
    print(f"{'='*70}")
    print(f"  Total tested: {results['summary']['total_tested']}")
    print(f"  Data OK: {results['summary']['data_ok']}")
    print(f"  Validated: {results['summary']['validated']}")
    print("\n  By status:")
    for status, count in results["summary"]["by_status"].items():
        print(f"    {status}: {count}")

    if results["validated"]:
        print("\n  Validated symbols:")
        for s in results["validated"]:
            bt = results["backtests"][s]
            print(f"    {s}: WR={bt['win_rate']:.1f}%, PF={bt['profit_factor']:.2f}")

    return results


def save_results(results: Dict, filename: str = "european_analysis_results.json"):
    """Save results to JSON file."""
    output_path = Path(__file__).parent.parent / "data" / filename

    # Remove trades list (too large for JSON)
    clean_results = results.copy()
    if "backtests" in clean_results:
        for symbol in clean_results["backtests"]:
            if "trades" in clean_results["backtests"][symbol]:
                del clean_results["backtests"][symbol]["trades"]

    with open(output_path, "w") as f:
        json.dump(clean_results, f, indent=2)

    print(f"\nResults saved to: {output_path}")


def main():
    import argparse

    parser = argparse.ArgumentParser(description="European Market Analysis")
    parser.add_argument("--category", type=str, help="Specific category to analyze")
    parser.add_argument("--quick", action="store_true", help="Quick data test only")
    parser.add_argument(
        "--high-vol", action="store_true", help="Only high volatility symbols"
    )
    parser.add_argument("--save", action="store_true", help="Save results to JSON")
    parser.add_argument("--all", action="store_true", help="Analyze all categories")

    args = parser.parse_args()

    if args.high_vol:
        categories = ["eu_high_volatility"]
    elif args.category:
        categories = [args.category]
    elif args.all:
        categories = None
    else:
        # Default: high volatility symbols (most likely to work with our strategy)
        categories = ["eu_high_volatility", "eu_etfs_us"]

    results = analyze_european_market(
        categories=categories, test_data=True, run_backtest=not args.quick, verbose=True
    )

    if args.save:
        save_results(results)


if __name__ == "__main__":
    main()
