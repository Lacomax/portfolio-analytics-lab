#!/usr/bin/env python3
"""Quick diagnostic: run unified engine on 5 symbols, 3 months, print detailed results."""

import sys
import warnings
from datetime import datetime, timedelta
from pathlib import Path

warnings.filterwarnings("ignore")

# Must be importable as a package
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import yfinance as yf

from backtests.backtest_production_v2 import (
    _download_vix_daily,
    _precompute_symbol_data,
)
from backtests.market_params import SimConfig
from backtests.unified_engine import UnifiedSimulator


def main():
    # Small symbol set for fast testing
    symbols = {
        "BTC-USD": ("4h", True),
        "ETH-USD": ("4h", True),
        "NVDA": ("1h", False),
        "AAPL": ("1h", False),
        "BA.L": ("4h", False),
    }

    # Download 3 months of data
    end = datetime.now()
    start = end - timedelta(days=90)

    print("=== DIAGNOSTIC: Unified Engine Quick Test ===")
    print(f"Period: {start.date()} -> {end.date()}")
    print(f"Symbols: {list(symbols.keys())}\n")

    # Download VIX data for dynamic R:R
    print("  Downloading VIX data...", end=" ")
    vix_daily = _download_vix_daily(3)
    if vix_daily:
        vix_vals = list(vix_daily.values())
        print(f"{len(vix_daily)} days (range: {min(vix_vals):.1f}-{max(vix_vals):.1f})")
    else:
        print("FALLBACK (20.0)")

    # Phase 1: Download + precompute signals
    symbol_data_list = []
    for sym, (interval, _is_crypto) in symbols.items():
        print(f"  Downloading {sym} ({interval})...", end=" ")
        try:
            df = yf.Ticker(sym).history(start=start, end=end, interval=interval)
            if df is None or len(df) < 60:
                print(f"SKIP ({len(df) if df is not None else 0} bars)")
                continue
            df.columns = df.columns.str.lower()
            print(f"{len(df)} bars", end=" -> ")
        except Exception as e:
            print(f"ERROR: {e}")
            continue

        # Precompute signals (every 6th bar, matching CPCV, with actual VIX)
        sd = _precompute_symbol_data(
            sym, interval, df, signal_every_n=6, vix_daily=vix_daily
        )
        if sd is None:
            print("no SymbolData")
            continue
        print(f"{len(sd.signals)} signals (fx={sd.fx_rate:.4f})")
        symbol_data_list.append(sd)

    if not symbol_data_list:
        print("ERROR: No symbol data to simulate")
        return

    # Phase 2: Simulate each portfolio
    print(f"\n{'='*80}")
    print("SIMULATION RESULTS")
    print(f"{'='*80}")

    simulator = UnifiedSimulator()
    for pf in ["HYBRID", "MAX", "CONSERVATIVE", "SMART", "CARVER"]:
        sim_config = SimConfig.from_production(pf)
        trades = simulator.simulate(symbol_data_list, sim_config, pf)

        total_pnl = sum(t.pnl for t in trades)
        wins = [t for t in trades if t.pnl > 0]
        losses = [t for t in trades if t.pnl <= 0]
        wr = len(wins) / len(trades) * 100 if trades else 0

        print(f"\n--- {pf} ---")
        print(f"  Trades: {len(trades)} (W:{len(wins)} L:{len(losses)} WR:{wr:.0f}%)")
        print(f"  Total P&L: ${total_pnl:,.2f}")
        if wins:
            print(f"  Avg Win: ${sum(t.pnl for t in wins)/len(wins):,.2f}")
        if losses:
            print(f"  Avg Loss: ${sum(t.pnl for t in losses)/len(losses):,.2f}")

        # Show exit reason distribution
        reasons = {}
        for t in trades:
            reasons[t.exit_reason] = reasons.get(t.exit_reason, 0) + 1
        print(f"  Exit reasons: {dict(sorted(reasons.items(), key=lambda x: -x[1]))}")

        # Show per-symbol breakdown
        sym_pnl = {}
        for t in trades:
            if t.symbol not in sym_pnl:
                sym_pnl[t.symbol] = {"count": 0, "pnl": 0.0}
            sym_pnl[t.symbol]["count"] += 1
            sym_pnl[t.symbol]["pnl"] += t.pnl
        print("  Per symbol:")
        for sym, data in sorted(sym_pnl.items(), key=lambda x: -x[1]["pnl"]):
            print(f"    {sym:<12} {data['count']:>3} trades  ${data['pnl']:>+9,.2f}")

        # Show first 5 trades for debugging
        if trades:
            print("\n  First 5 trades:")
            for t in trades[:5]:
                print(
                    f"    {t.symbol:<12} {t.direction:>5} "
                    f"entry=${t.entry_price:>10,.2f} exit=${t.exit_price:>10,.2f} "
                    f"shares={t.shares:>8,.2f} pnl=${t.pnl:>+9,.2f} ({t.exit_reason})"
                )

    # Phase 3: Debug info
    print(f"\n{'='*80}")
    print("DEBUG: SimConfig params for HYBRID")
    print(f"{'='*80}")
    sc = SimConfig.from_production("HYBRID")
    print(
        f"  Crypto: min_score={sc.crypto.min_score}, min_rr={sc.crypto.min_rr}, "
        f"min_er={sc.crypto.min_er}, trail={sc.crypto.trail_atr_mult}, "
        f"dynamic_rr={sc.crypto.dynamic_rr}, rr_normal={sc.crypto.rr_normal_vol}"
    )
    print(
        f"  US Stock: min_score={sc.us_stock.min_score}, min_rr={sc.us_stock.min_rr}, "
        f"min_er={sc.us_stock.min_er}, trail={sc.us_stock.trail_atr_mult}, "
        f"dynamic_rr={sc.us_stock.dynamic_rr}, rr_normal={sc.us_stock.rr_normal_vol}"
    )
    print(
        f"  European: min_score={sc.european.min_score}, min_rr={sc.european.min_rr}, "
        f"rr_normal={sc.european.rr_normal_vol}"
    )
    print(
        f"  CB: daily_loss={sc.cb_daily_loss_pct}%, drawdown={sc.cb_max_drawdown_pct}%, "
        f"heat={sc.cb_max_heat_pct}%"
    )
    print(
        f"  Cooldown: {sc.cooldown_loss_count} losses > ${sc.cooldown_loss_min_usd} "
        f"= {sc.cooldown_pause_minutes}min pause"
    )
    print(f"  Reopen cooldown: {sc.reopen_cooldown_minutes}min")
    print(
        f"  VIX: rr_high={sc.vix_rr_high}, rr_low={sc.vix_rr_low}, panic={sc.vix_panic}"
    )


if __name__ == "__main__":
    main()
