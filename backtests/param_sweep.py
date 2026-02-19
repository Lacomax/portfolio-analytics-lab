#!/usr/bin/env python3
"""Parameter sweep: precompute symbols once, try many SimConfig variations.

Uses the full 101-symbol dataset but only runs Phase 2 (simulation) per combo,
so each iteration takes ~2s instead of ~700s.

Focus areas (v3.56):
  1. stop_atr_override — initial stop distance (biggest lever, was baked into signal)
  2. target_rr_override — target R:R ratio (also baked into signal)
  3. partial_exit_pct — when to take partial profits
  4. trail_atr_mult — trailing stop distance after breakeven
  5. Combined sweeps of the above
"""

import dataclasses
import pickle
import sys
import warnings
from datetime import datetime
from pathlib import Path

warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=DeprecationWarning)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backtests.backtest_production_v2 import (
    ProductionBacktesterV2,
    _download_vix_daily,
    _load_validated_watchlist,
    _precompute_symbol_data,
)
from backtests.market_params import SimConfig
from backtests.unified_engine import SymbolData, UnifiedSimulator

# Cache file for precomputed symbols
CACHE_FILE = Path("data/backtest_cache/precomputed_symbols.pkl")
CPCV_CACHE = Path("data/cpcv_results/cache_phase0.pkl")

# Interval map matching production (from backtest_production_v2.py)
INTERVAL_MAP = {
    "us_stocks": "1h",
    "crypto": "4h",
    "europe": "4h",
    "asia": "1h",
    "emerging": "1h",
    "futures": "4h",
    "forex": "4h",
    "cfds": "4h",
}


def load_precomputed_symbols() -> list[SymbolData]:
    """Load precomputed SymbolData from cache, or build from CPCV data."""
    if CACHE_FILE.exists():
        age_h = (datetime.now().timestamp() - CACHE_FILE.stat().st_mtime) / 3600
        if age_h < 48:
            print(f"  Loading precomputed symbols from cache ({age_h:.1f}h old)...")
            with open(CACHE_FILE, "rb") as f:
                return pickle.load(f)

    print("  Building precomputed symbols from CPCV cache...")
    # Load OHLCV data from CPCV cache
    if not CPCV_CACHE.exists():
        print("ERROR: No CPCV cache found. Run cpcv_multi_portfolio.py first.")
        sys.exit(1)

    with open(CPCV_CACHE, "rb") as f:
        raw = pickle.load(f)

    # CPCV cache is a 3-tuple: (cpcv_data, _, _) where cpcv_data is
    # dict[symbol -> (DataFrame, is_crypto)] or dict[symbol -> DataFrame]
    if isinstance(raw, tuple):
        cpcv_data = raw[0]
    else:
        cpcv_data = raw

    # Download VIX
    print("  Downloading VIX data...", end=" ")
    vix_daily = _download_vix_daily(3)
    print(f"{len(vix_daily)} daily values" if vix_daily else "FALLBACK")

    # Build (symbol, interval) pairs from watchlist
    symbols = _load_validated_watchlist()
    all_pairs = []
    for region, interval in INTERVAL_MAP.items():
        for sym in symbols.get(region, []):
            all_pairs.append((sym, interval))

    print(f"  Processing {len(all_pairs)} symbol/interval pairs...")

    symbol_data_list = []
    skipped = 0
    for sym, interval in all_pairs:
        # CPCV cache keys are symbol names (not (symbol, interval) tuples)
        df = None
        if sym in cpcv_data:
            val = cpcv_data[sym]
            df = val[0] if isinstance(val, tuple) else val
        else:
            # Try Yahoo ticker translation (futures/forex/CFD)
            yahoo_sym = ProductionBacktesterV2._get_yahoo_ticker(sym)
            if yahoo_sym in cpcv_data:
                val = cpcv_data[yahoo_sym]
                df = val[0] if isinstance(val, tuple) else val

        if df is None or len(df) < 60:
            skipped += 1
            continue

        # Ensure lowercase columns
        if hasattr(df.columns, "str"):
            df.columns = df.columns.str.lower()

        sd = _precompute_symbol_data(
            sym, interval, df, signal_every_n=6, vix_daily=vix_daily
        )
        if sd is not None:
            symbol_data_list.append(sd)

    total_signals = sum(len(sd.signals) for sd in symbol_data_list)
    print(
        f"  Precomputed {len(symbol_data_list)} symbols, "
        f"{total_signals} signals (skipped {skipped})"
    )

    # Cache for reuse
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CACHE_FILE, "wb") as f:
        pickle.dump(symbol_data_list, f)
    print(f"  Saved to {CACHE_FILE}")

    return symbol_data_list


def _modify_all_markets(base: SimConfig, **kwargs: object) -> SimConfig:
    """Apply parameter overrides to ALL market segments."""
    markets = [
        "crypto",
        "us_stock",
        "european",
        "asian",
        "emerging",
        "futures",
        "forex",
        "cfd",
        "leveraged",
    ]
    for market in markets:
        mp = getattr(base, market)
        new_mp = dataclasses.replace(mp, **kwargs)
        base = dataclasses.replace(base, **{market: new_mp})
    return base


def _modify_markets(
    base: SimConfig, market_names: list[str], **kwargs: object
) -> SimConfig:
    """Apply parameter overrides to specific market segments."""
    for market in market_names:
        mp = getattr(base, market)
        new_mp = dataclasses.replace(mp, **kwargs)
        base = dataclasses.replace(base, **{market: new_mp})
    return base


def _no_cb(base: SimConfig) -> SimConfig:
    """Disable all circuit breakers and cooldowns."""
    return dataclasses.replace(
        base,
        cb_daily_loss_pct=-99.0,
        cb_max_drawdown_pct=-99.0,
        cb_max_heat_pct=99.0,
        reopen_cooldown_minutes=0.0,
    )


def _apply_winning_params(
    base: SimConfig,
    *,
    stop: float = 2.0,
    rr_filter: float = 0.7,
    dd_pct: float = -15.0,
    partial_pct: float = 99.0,
    min_score: int = 30,
    min_er: float = 0.10,
    breakeven: float = 0.75,
) -> SimConfig:
    """Apply the proven winning parameter set to a SimConfig.

    This overrides ALL critical levers discovered in sweep v1:
      - stop_atr_override: tighter initial stop (2.0 vs signal's avg 2.80)
      - R:R entry filter: relaxed to accept more signals (0.7 vs 1.2-1.7)
      - DD circuit breaker: relaxed to allow recovery (-15% vs -10%)
      - Partial exit: disabled by default (99.0) or set to 3.0%
      - Score/ER: relaxed to accept more signals
    """
    base = _modify_all_markets(
        base,
        stop_atr_override=stop,
        min_rr=rr_filter,
        rr_normal_vol=rr_filter,
        rr_high_vol=rr_filter + 0.3,
        rr_low_vol=max(0.3, rr_filter - 0.3),
        partial_exit_pct=partial_pct,
        min_score=min_score,
        min_er=min_er,
        breakeven_pct=breakeven,
    )
    base = dataclasses.replace(base, cb_max_drawdown_pct=dd_pct)
    return base


def run_sweep(symbol_data_list: list[SymbolData]) -> None:
    """Run cross-portfolio parameter sweep with proper parameter override.

    Previous sweep v1 found MAX +$8,033 but other portfolios negative.
    Root cause: GROUP 10 only overrode stop/target/partial but NOT the
    R:R entry filter — HYBRID stayed at rr_normal_vol=1.7, filtering out
    ~70% of signals. This sweep applies ALL winning params uniformly.
    """
    simulator = UnifiedSimulator()
    configs: list[tuple[str, str, SimConfig]] = []

    ALL_PF = ["MAX", "HYBRID", "SMART", "CARVER", "CONSERVATIVE"]

    # =========================================================================
    # GROUP 0: Baselines — production defaults (for reference)
    # =========================================================================
    for pf in ALL_PF:
        configs.append((f"{pf}_PROD", pf, SimConfig.from_production(pf)))

    # =========================================================================
    # GROUP 1: ALL portfolios with IDENTICAL winning params
    # The winning config from sweep v1: S=2.0, RR=0.7, DD=-15%, no partial
    # Previous bug: cross-portfolio test did NOT override R:R filter!
    # =========================================================================
    for pf in ALL_PF:
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base)
        configs.append((f"{pf}_WIN", pf, base))

    # =========================================================================
    # GROUP 2: ALL portfolios with winning params + partial exit at 3.0%
    # (Best MAX config was +$8,033 with PE=3.0%)
    # =========================================================================
    for pf in ALL_PF:
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, partial_pct=3.0)
        configs.append((f"{pf}_WIN_PE3", pf, base))

    # =========================================================================
    # GROUP 3: ALL portfolios with NO circuit breakers (isolate pure trading)
    # =========================================================================
    for pf in ALL_PF:
        base = _no_cb(SimConfig.from_production(pf))
        base = _apply_winning_params(base, dd_pct=-99.0)
        configs.append((f"{pf}_NOCB", pf, base))

    # =========================================================================
    # GROUP 4: R:R filter sweep per portfolio (the biggest lever)
    # Test: which R:R threshold works per portfolio?
    # =========================================================================
    for rr in [0.5, 0.7, 0.9, 1.2]:
        for pf in ["MAX", "HYBRID", "SMART"]:
            base = SimConfig.from_production(pf)
            base = _apply_winning_params(base, rr_filter=rr)
            configs.append((f"{pf}_RR{rr:.1f}", pf, base))

    # =========================================================================
    # GROUP 5: Stop distance sweep per portfolio
    # =========================================================================
    for stop in [1.5, 2.0, 2.5, 3.0]:
        for pf in ["MAX", "HYBRID", "SMART"]:
            base = SimConfig.from_production(pf)
            base = _apply_winning_params(base, stop=stop)
            configs.append((f"{pf}_S{stop:.1f}", pf, base))

    # =========================================================================
    # GROUP 6: DD circuit breaker sweep (with winning base)
    # =========================================================================
    for dd in [-8.0, -10.0, -12.0, -15.0, -20.0, -99.0]:
        base = SimConfig.from_production("MAX")
        base = _apply_winning_params(base, dd_pct=dd)
        label = "OFF" if dd < -50 else f"{abs(dd):.0f}"
        configs.append((f"MAX_DD{label}", "MAX", base))

    # =========================================================================
    # GROUP 7: Breakeven sweep (with winning base)
    # =========================================================================
    for be in [0.3, 0.5, 0.75, 1.0, 1.5, 99.0]:
        base = SimConfig.from_production("MAX")
        base = _apply_winning_params(base, breakeven=be)
        label = "OFF" if be > 50 else f"{be:.1f}"
        configs.append((f"MAX_BE{label}", "MAX", base))

    # =========================================================================
    # GROUP 8: Partial exit sweep — all portfolios
    # =========================================================================
    for pe in [1.5, 2.0, 2.5, 3.0, 4.0, 99.0]:
        for pf in ["MAX", "HYBRID"]:
            base = SimConfig.from_production(pf)
            base = _apply_winning_params(base, partial_pct=pe)
            label = "OFF" if pe > 50 else f"{pe:.1f}"
            configs.append((f"{pf}_PE{label}", pf, base))

    # =========================================================================
    # GROUP 9: Per-market differentiated params
    # Test: crypto needs different params than stocks
    # Base: winning params, then override specific markets
    # =========================================================================
    # 9a: Crypto with wider stops (crypto volatility), stocks with tighter
    for pf in ["MAX", "HYBRID"]:
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base)
        base = _modify_markets(base, ["crypto"], stop_atr_override=3.0)
        base = _modify_markets(
            base, ["us_stock", "european", "asian", "emerging"], stop_atr_override=1.5
        )
        configs.append((f"{pf}_DIFF_STOP", pf, base))

    # 9b: Different R:R thresholds per market
    for pf in ["MAX", "HYBRID"]:
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base)
        base = _modify_markets(
            base,
            ["crypto"],
            min_rr=0.5,
            rr_normal_vol=0.5,
            rr_low_vol=0.3,
            rr_high_vol=0.8,
        )
        base = _modify_markets(
            base,
            ["us_stock", "european", "asian", "emerging"],
            min_rr=0.9,
            rr_normal_vol=0.9,
            rr_low_vol=0.7,
            rr_high_vol=1.2,
        )
        base = _modify_markets(
            base,
            ["futures"],
            min_rr=0.5,
            rr_normal_vol=0.5,
            rr_low_vol=0.3,
            rr_high_vol=0.8,
        )
        configs.append((f"{pf}_DIFF_RR", pf, base))

    # 9c: Crypto partial at 2.0%, stocks no partial
    for pf in ["MAX", "HYBRID"]:
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base)
        base = _modify_markets(base, ["crypto"], partial_exit_pct=2.0)
        base = _modify_markets(
            base,
            ["us_stock", "european", "asian", "emerging", "futures", "forex", "cfd"],
            partial_exit_pct=99.0,
        )
        configs.append((f"{pf}_DIFF_PE", pf, base))

    # =========================================================================
    # GROUP 10: Score threshold sweep (with winning base)
    # =========================================================================
    for score in [20, 30, 40, 45, 50]:
        base = SimConfig.from_production("MAX")
        base = _apply_winning_params(base, min_score=score)
        configs.append((f"MAX_SC{score}", "MAX", base))

    # =========================================================================
    # GROUP 11: ER threshold sweep (with winning base)
    # =========================================================================
    for er in [0.0, 0.05, 0.10, 0.20, 0.30]:
        base = SimConfig.from_production("MAX")
        base = _apply_winning_params(base, min_er=er)
        configs.append((f"MAX_ER{er:.2f}", "MAX", base))

    # =========================================================================
    # GROUP 12: ALL portfolios with CORRECTED winning params (min_score=45)
    # Previous sweep showed min_score=30 triggers DD CB too fast
    # =========================================================================
    for pf in ALL_PF:
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45)
        configs.append((f"{pf}_SC45", pf, base))

    # =========================================================================
    # GROUP 13: Score + DD interaction (the two most impactful params)
    # =========================================================================
    for score in [40, 45, 50]:
        for dd in [-10.0, -15.0, -20.0, -99.0]:
            base = SimConfig.from_production("MAX")
            base = _apply_winning_params(base, min_score=score, dd_pct=dd)
            dd_label = "OFF" if dd < -50 else f"{abs(dd):.0f}"
            configs.append((f"MAX_S{score}_D{dd_label}", "MAX", base))

    # =========================================================================
    # GROUP 14: ALL portfolios with best combo from GROUP 13
    # (min_score=45, DD=-20%, S=2.0, RR=0.7, no partial)
    # =========================================================================
    for pf in ALL_PF:
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0)
        configs.append((f"{pf}_BEST", pf, base))

    # =========================================================================
    # GROUP 15: ALL portfolios with best combo + partial exit variations
    # =========================================================================
    for pe in [2.0, 3.0, 4.0]:
        for pf in ALL_PF:
            base = SimConfig.from_production(pf)
            base = _apply_winning_params(
                base, min_score=45, dd_pct=-20.0, partial_pct=pe
            )
            configs.append((f"{pf}_PE{pe:.0f}", pf, base))

    # =========================================================================
    # GROUP 16: Per-market specialized params with best base
    # Crypto is the worst performer (-$924) — try different crypto params
    # =========================================================================
    for pf in ["MAX", "HYBRID"]:
        # 16a: Disable crypto (only trade stocks/futures/emerging)
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0)
        base = _modify_markets(base, ["crypto"], min_score=99)  # Block crypto entries
        configs.append((f"{pf}_NO_CRY", pf, base))

        # 16b: Crypto with higher score threshold
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0)
        base = _modify_markets(base, ["crypto"], min_score=55)
        configs.append((f"{pf}_CRY55", pf, base))

        # 16c: Disable Asia (second worst: -$598)
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0)
        base = _modify_markets(base, ["crypto", "asian"], min_score=99)
        configs.append((f"{pf}_US_EU", pf, base))

        # 16d: Only US stocks + futures + emerging (the 3 profitable markets)
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0)
        base = _modify_markets(base, ["crypto", "asian", "cfd"], min_score=99)
        configs.append((f"{pf}_PROFIT", pf, base))

    # =========================================================================
    # GROUP 17: R:R filter sweep with corrected min_score=45
    # =========================================================================
    for rr in [0.5, 0.7, 0.9, 1.0, 1.2]:
        base = SimConfig.from_production("MAX")
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0, rr_filter=rr)
        configs.append((f"MAX45_RR{rr:.1f}", "MAX", base))

    # =========================================================================
    # GROUP 18: Stop distance sweep with corrected min_score=45
    # =========================================================================
    for stop in [1.5, 2.0, 2.5, 3.0]:
        base = SimConfig.from_production("MAX")
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0, stop=stop)
        configs.append((f"MAX45_S{stop:.1f}", "MAX", base))

    # =========================================================================
    # GROUP 19: Breakeven sweep with corrected base
    # =========================================================================
    for be in [0.3, 0.5, 0.75, 1.0, 1.5, 99.0]:
        base = SimConfig.from_production("MAX")
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0, breakeven=be)
        label = "OFF" if be > 50 else f"{be:.1f}"
        configs.append((f"MAX45_BE{label}", "MAX", base))

    # =========================================================================
    # GROUP 20: BE=0.5 for ALL portfolios (the breakeven breakthrough)
    # =========================================================================
    for pf in ALL_PF:
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0, breakeven=0.5)
        configs.append((f"{pf}_BE05", pf, base))

    # =========================================================================
    # GROUP 21: HYBRID/SMART with time exit DISABLED
    # They're negative because SMART time exit forces exits at 48h
    # (400-480 time exits vs 149 for MAX). Disable to let trades run.
    # =========================================================================
    for pf in ["HYBRID", "SMART"]:
        # 21a: No time exit + best params
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0, breakeven=0.5)
        base = _modify_all_markets(base, time_exit_hours=0.0)
        configs.append((f"{pf}_B5_NT", pf, base))

        # 21b: Longer time exit (96h instead of 48h)
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0, breakeven=0.5)
        base = _modify_all_markets(base, time_exit_hours=96.0)
        configs.append((f"{pf}_B5_T96", pf, base))

        # 21c: Much longer time exit (168h = 1 week)
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0, breakeven=0.5)
        base = _modify_all_markets(base, time_exit_hours=168.0)
        configs.append((f"{pf}_B5_T168", pf, base))

    # =========================================================================
    # GROUP 22: BE + partial exit combos for positive portfolios
    # =========================================================================
    for pe in [2.0, 3.0, 4.0, 99.0]:
        for pf in ["MAX", "CARVER", "CONSERVATIVE"]:
            base = SimConfig.from_production(pf)
            base = _apply_winning_params(
                base, min_score=45, dd_pct=-20.0, breakeven=0.5, partial_pct=pe
            )
            pe_label = "OFF" if pe > 50 else f"{pe:.0f}"
            configs.append((f"{pf}_B5P{pe_label}", pf, base))

    # =========================================================================
    # GROUP 23: Fine-tune BE around the optimum (0.3-0.7 range)
    # =========================================================================
    for be in [0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7]:
        base = SimConfig.from_production("MAX")
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0, breakeven=be)
        configs.append((f"MAX_BEX{be:.2f}", "MAX", base))

    # =========================================================================
    # GROUP 24: R:R with BE=0.5 (interaction effect)
    # =========================================================================
    for rr in [0.5, 0.7, 0.9, 1.0, 1.2]:
        base = SimConfig.from_production("MAX")
        base = _apply_winning_params(
            base, min_score=45, dd_pct=-20.0, breakeven=0.5, rr_filter=rr
        )
        configs.append((f"MAX_B5R{rr:.1f}", "MAX", base))

    # =========================================================================
    # GROUP 25: Stop distance with BE=0.5 (interaction effect)
    # =========================================================================
    for stop in [1.0, 1.5, 2.0, 2.5, 3.0]:
        base = SimConfig.from_production("MAX")
        base = _apply_winning_params(
            base, min_score=45, dd_pct=-20.0, breakeven=0.5, stop=stop
        )
        configs.append((f"MAX_B5S{stop:.1f}", "MAX", base))

    # =========================================================================
    # GROUP 26: THE ULTIMATE COMBO — all best levers combined
    # BE=0.5, S=2.0, RR=0.7, SC=45, DD=-20%, per-market differentiation
    # =========================================================================
    # 26a: Disable losing markets (Asia -$1,219, CFD -$89)
    for pf in ["MAX", "CARVER"]:
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0, breakeven=0.5)
        base = _modify_markets(base, ["asian"], min_score=99)  # Block Asia
        configs.append((f"{pf}_B5_NoA", pf, base))

    # 26b: Higher crypto threshold (crypto barely negative)
    for pf in ["MAX", "CARVER"]:
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0, breakeven=0.5)
        base = _modify_markets(base, ["crypto"], min_score=55)
        configs.append((f"{pf}_B5_C55", pf, base))

    # 26c: Block all losing markets
    for pf in ["MAX", "CARVER"]:
        base = SimConfig.from_production(pf)
        base = _apply_winning_params(base, min_score=45, dd_pct=-20.0, breakeven=0.5)
        base = _modify_markets(base, ["asian", "cfd"], min_score=99)
        base = _modify_markets(base, ["crypto"], min_score=55)
        configs.append((f"{pf}_B5_OPT", pf, base))

    # =========================================================================
    # RUN
    # =========================================================================
    print(f"\n{'='*110}")
    print(
        f"{'Config':<25} {'PF':<8} {'Trades':>6} {'WR%':>6} {'P&L':>10} "
        f"{'AvgW':>8} {'AvgL':>8} {'W/L':>5} {'Stop':>5} {'Trail':>5} {'Part':>5} {'Time':>5} {'Tgt':>5} {'EOD':>5}"
    )
    print(f"{'-'*110}")

    best_pnl = float("-inf")
    best_config = ""
    positive_configs: list[tuple[str, float, int]] = []
    results: list[dict] = []

    for name, portfolio, sim_config in configs:
        trades = simulator.simulate(symbol_data_list, sim_config, portfolio)
        total_pnl = sum(t.pnl for t in trades)
        wins = [t for t in trades if t.pnl > 0]
        losses = [t for t in trades if t.pnl <= 0]
        wr = len(wins) / len(trades) * 100 if trades else 0
        avg_win = sum(t.pnl for t in wins) / len(wins) if wins else 0
        avg_loss = sum(t.pnl for t in losses) / len(losses) if losses else 0
        wl_ratio = abs(avg_win / avg_loss) if avg_loss != 0 else 0

        # Exit reason counts
        reasons = {}
        for t in trades:
            r = t.exit_reason.split(" ")[0] if t.exit_reason else "?"
            reasons[r] = reasons.get(r, 0) + 1

        marker = " ***" if total_pnl > 0 else ""
        print(
            f"{name:<25} {portfolio:<8} {len(trades):>6} {wr:>5.1f}% "
            f"${total_pnl:>+9,.0f} ${avg_win:>+7,.0f} ${avg_loss:>+7,.0f} "
            f"{wl_ratio:>4.2f}  "
            f"{reasons.get('STOP_LOSS', 0):>4} "
            f"{reasons.get('TRAILING_STOP', 0):>5} "
            f"{reasons.get('PARTIAL_PROFIT', 0):>5} "
            f"{reasons.get('TIME_EXIT', 0):>5} "
            f"{reasons.get('TARGET', 0):>5} "
            f"{reasons.get('END_OF_PERIOD', 0):>5}"
            f"{marker}"
        )

        if total_pnl > 0:
            positive_configs.append((name, total_pnl, len(trades)))

        if total_pnl > best_pnl:
            best_pnl = total_pnl
            best_config = name

        results.append(
            {
                "name": name,
                "portfolio": portfolio,
                "trades": len(trades),
                "pnl": total_pnl,
                "wr": wr,
                "avg_win": avg_win,
                "avg_loss": avg_loss,
                "wl_ratio": wl_ratio,
                "reasons": reasons,
            }
        )

    # =========================================================================
    # SUMMARY
    # =========================================================================
    print(f"\n{'='*110}")
    print(f"BEST: {best_config} with ${best_pnl:,.0f} P&L")
    if positive_configs:
        print(f"\nPOSITIVE P&L CONFIGS ({len(positive_configs)}):")
        for name, pnl, n_trades in sorted(positive_configs, key=lambda x: -x[1]):
            print(f"  {name:<25} ${pnl:>+9,.0f}  ({n_trades} trades)")
    else:
        print(f"Still negative. Gap to positive: ${abs(best_pnl):,.0f}")

    # =========================================================================
    # TOP 10 detailed breakdown
    # =========================================================================
    print(f"\n{'='*110}")
    print("TOP 10 CONFIGS (by P&L):")
    print(f"{'='*110}")
    top10 = sorted(results, key=lambda x: -x["pnl"])[:10]
    for r in top10:
        reasons_str = ", ".join(
            f"{k}:{v}" for k, v in sorted(r["reasons"].items(), key=lambda x: -x[1])
        )
        print(
            f"  {r['name']:<25} ${r['pnl']:>+9,.0f}  WR={r['wr']:.0f}%  "
            f"AvgW=${r['avg_win']:>+.0f}  AvgL=${r['avg_loss']:>+.0f}  "
            f"W/L={r['wl_ratio']:.2f}  [{reasons_str}]"
        )

    # =========================================================================
    # TRADE DIAGNOSTICS: Show first 10 trades from best config
    # =========================================================================
    print(f"\n{'='*110}")
    print(f"TRADE DIAGNOSTICS: {best_config}")
    print(f"{'='*110}")

    # Re-run best config to get trades
    best_result = next(r for r in results if r["name"] == best_config)
    best_sim_config = next(sc for name, _, sc in configs if name == best_config)
    best_trades = simulator.simulate(
        symbol_data_list, best_sim_config, best_result["portfolio"]
    )

    print("\nFirst 15 trades:")
    print(
        f"{'Symbol':<14} {'Dir':>5} {'Entry':>10} {'Exit':>10} {'Shares':>8} "
        f"{'Gross':>9} {'Comm':>7} {'Net':>9} {'Reason':<20}"
    )
    for t in best_trades[:15]:
        gross = t.pnl + (t.entry_commission or 0) + (t.exit_commission or 0)
        total_comm = (t.entry_commission or 0) + (t.exit_commission or 0)
        print(
            f"  {t.symbol:<12} {t.direction:>5} ${t.entry_price:>9,.2f} "
            f"${t.exit_price:>9,.2f} {t.shares:>7,.2f} "
            f"${gross:>+8,.2f} ${total_comm:>6,.2f} ${t.pnl:>+8,.2f} "
            f"{t.exit_reason}"
        )

    # Per-exit-reason P&L breakdown
    print("\nP&L by exit reason:")
    reason_pnl: dict[str, list[float]] = {}
    for t in best_trades:
        r = t.exit_reason.split(" ")[0] if t.exit_reason else "?"
        reason_pnl.setdefault(r, []).append(t.pnl)
    for reason, pnls in sorted(reason_pnl.items(), key=lambda x: sum(x[1])):
        total = sum(pnls)
        avg = total / len(pnls) if pnls else 0
        wins_r = sum(1 for p in pnls if p > 0)
        print(
            f"  {reason:<20} {len(pnls):>4} trades  "
            f"${total:>+9,.0f} total  ${avg:>+7,.0f} avg  "
            f"WR={wins_r/len(pnls)*100:.0f}%"
        )

    # Per-market P&L breakdown
    print("\nP&L by market:")
    market_pnl: dict[str, list[float]] = {}
    for t in best_trades:
        region = getattr(t, "region", "unknown") or "unknown"
        market_pnl.setdefault(region, []).append(t.pnl)
    for market, pnls in sorted(market_pnl.items(), key=lambda x: sum(x[1])):
        total = sum(pnls)
        avg = total / len(pnls) if pnls else 0
        print(
            f"  {market:<20} {len(pnls):>4} trades  "
            f"${total:>+9,.0f} total  ${avg:>+7,.0f} avg"
        )


if __name__ == "__main__":
    symbol_data_list = load_precomputed_symbols()
    run_sweep(symbol_data_list)
