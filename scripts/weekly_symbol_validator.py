#!/usr/bin/env python3
"""
Weekly Symbol Validator
=======================
Validates symbols from all watchlist candidate files and updates the validated_watchlist.json.
Now includes per-portfolio validation for all 4 portfolios (CONSERVATIVE, HYBRID, SMART, CARVER).

NOTE: AGGRESSIVE portfolio was eliminated 2026-01-22 based on performance analysis.

Usage:
    python scripts/weekly_symbol_validator.py                    # Validate new symbols only
    python scripts/weekly_symbol_validator.py --revalidate-all   # Re-validate all symbols
    python scripts/weekly_symbol_validator.py --market crypto    # Only crypto
    python scripts/weekly_symbol_validator.py --market us        # Only US stocks
    python scripts/weekly_symbol_validator.py --market europe    # Only European stocks
    python scripts/weekly_symbol_validator.py --market asia      # Only Asian stocks
    python scripts/weekly_symbol_validator.py --market emerging  # Only emerging markets
    python scripts/weekly_symbol_validator.py --dry-run          # Don't update files
    python scripts/weekly_symbol_validator.py --notify           # Send Telegram report
    python scripts/weekly_symbol_validator.py --workers 4        # Parallel validation
    python scripts/weekly_symbol_validator.py --summary          # Show per-portfolio summary
    python scripts/weekly_symbol_validator.py --portfolio SMART  # Filter results for specific portfolio

Per-Portfolio Validation:
    Each symbol is validated against all 4 portfolios with their specific entry criteria:
    - CONSERVATIVE: EXCELLENT/GOOD, score > 40, no quantum stocks
    - HYBRID: Stocks use CARVER rules, Crypto uses SMART rules
    - SMART: CONSERVATIVE + momentum (2 bars) + volume (1.3x)
    - CARVER: Same as CONSERVATIVE (different position sizing)

Scheduled Execution (Windows Task Scheduler):
    schtasks /create /tn "TradingBot-WeeklyValidation" /tr "python scripts/weekly_symbol_validator.py --notify" /sc weekly /d SUN /st 02:00
"""

import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
import pandas as pd
import yfinance as yf

from src.config import get_config
from src.utils.file_io import safe_read_json, safe_write_json

# =============================================================================
# CONFIGURATION (C7 FIX: Load from config.yaml for parity with paper_trader_v3.py)
# =============================================================================

_cfg = get_config()

CANDIDATE_FILES = {
    "crypto": PROJECT_ROOT / "docs" / "crypto_watchlist_candidates.json",
    "us": PROJECT_ROOT / "docs" / "us_watchlist_candidates.json",
    "europe": PROJECT_ROOT / "docs" / "european_watchlist_candidates.json",
    "asia": PROJECT_ROOT / "docs" / "asian_watchlist_candidates.json",
    "emerging": PROJECT_ROOT / "docs" / "emerging_watchlist_candidates.json",
}

VALIDATED_WATCHLIST = PROJECT_ROOT / "data" / "validated_watchlist.json"

# Validation thresholds from config.yaml (or defaults if not present)
# These thresholds determine if a symbol passes validation for trading
_validation_cfg = _cfg._raw.get("validation", {})
MIN_PROFIT_FACTOR = _validation_cfg.get("min_profit_factor", 1.0)
MIN_WIN_RATE = _validation_cfg.get(
    "min_win_rate", 35.0
)  # Lowered from 45% - momentum strategies often have low WR but high PF
MIN_TRADES = _validation_cfg.get("min_trades", 10)
MAX_DRAWDOWN = _validation_cfg.get("max_drawdown", 25.0)

# Portfolio names for per-portfolio validation (AGGRESSIVE eliminated 2026-01-22)
PORTFOLIOS = ["CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX"]

# Quantum stocks excluded from CONSERVATIVE/SMART/CARVER/HYBRID
QUANTUM_STOCKS = ["IONQ", "RGTI", "QBTS", "ARQQ", "QUBT"]


# Portfolio-specific thresholds (C7 FIX: load from config.yaml for parity with paper_trader_v3.py)
def _build_portfolio_thresholds():
    """Build portfolio thresholds from config.yaml to ensure parity with paper_trader_v3."""
    thresholds = {}
    for portfolio in ["conservative", "hybrid", "smart", "carver", "max"]:
        min_quality, min_score = _cfg.get_entry_threshold(portfolio)
        # Map quality string to list (GOOD includes both EXCELLENT and GOOD)
        quality_list = ["EXCELLENT", "GOOD"] if min_quality == "GOOD" else ["EXCELLENT"]
        thresholds[portfolio.upper()] = {
            "quality": quality_list,
            "min_score": min_score,
        }
    return thresholds


PORTFOLIO_THRESHOLDS = _build_portfolio_thresholds()

# SMART portfolio A2/A3 filter settings (from config.yaml smart section)
_smart_cfg = _cfg._raw.get("smart", {})
SMART_MOMENTUM_BARS = _smart_cfg.get("momentum_bars", 0)  # A2: 0 = disabled per config
SMART_VOLUME_MULTIPLIER = _smart_cfg.get("volume_multiplier", 1.3)  # A3: Volume filter

# Market configurations
MARKET_CONFIG = {
    "crypto": {"interval": "4h", "suffix": "-USD", "months": 6},
    "us": {"interval": "5m", "suffix": None, "months": 2},
    "europe": {
        "interval": "4h",
        "suffix": [".L", ".DE", ".PA", ".MC", ".MI", ".AS"],
        "months": 6,
    },
    "asia": {"interval": "1h", "suffix": [".T", ".SI", ".HK", ".NS"], "months": 6},
    "emerging": {"interval": "1h", "suffix": None, "months": 6},
}

# =============================================================================
# DATA CLASSES
# =============================================================================


@dataclass
class ValidationResult:
    """Result of symbol validation."""

    symbol: str
    market: str
    interval: str
    passed: bool
    win_rate: float = 0.0
    profit_factor: float = 0.0
    trades: int = 0
    max_drawdown: float = 0.0
    error: str | None = None
    validation_date: str = field(default_factory=lambda: datetime.now().isoformat())
    # Per-portfolio validation results
    portfolio_results: dict[str, "PortfolioValidationResult"] = field(
        default_factory=dict
    )


@dataclass
class PortfolioValidationResult:
    """Result of validation for a specific portfolio."""

    portfolio: str
    passed: bool
    win_rate: float = 0.0
    profit_factor: float = 0.0
    trades: int = 0
    max_drawdown: float = 0.0
    reason: str | None = None  # Why it failed (if failed)


@dataclass
class ValidationReport:
    """Summary report of validation run."""

    timestamp: str
    total_symbols: int
    validated: int
    passed: int
    failed: int
    errors: int
    new_validated: list[str] = field(default_factory=list)
    failed_symbols: list[tuple[str, str]] = field(
        default_factory=list
    )  # (symbol, reason)
    status_changes: list[tuple[str, str, str]] = field(
        default_factory=list
    )  # (symbol, old, new)


# =============================================================================
# CANDIDATE EXTRACTION
# =============================================================================


def extract_symbols_from_file(filepath: Path, revalidate: bool = False) -> list[dict]:
    """
    Extract symbols to validate from a candidate file.

    Returns list of dicts with keys: symbol, market, validated, category
    """
    if not filepath.exists():
        print(f"[Warning] File not found: {filepath}")
        return []

    try:
        with open(filepath, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        print(f"[Error] Reading {filepath}: {e}")
        return []

    symbols = []

    # Determine market from filename
    filename = filepath.stem
    if "crypto" in filename:
        market = "crypto"
    elif "us" in filename:
        market = "us"
    elif "european" in filename:
        market = "europe"
    elif "asian" in filename:
        market = "asia"
    elif "emerging" in filename:
        market = "emerging"
    else:
        market = "unknown"

    # Keys to always skip
    skip_keys = {
        "metadata",
        "stablecoins_related",
        "correlation_matrix",
        "timing_considerations",
        "summary",
        "recommended_validation_batches",
        "sector_limits",
        "sector_limits_summary",
        "validation_commands",
        "trading_hours_notes",
        "indices_and_futures",
        "recommended_batches",
        "already_validated",
        "currently_validated",
    }

    # Skip 'crypto' category when processing non-crypto files
    if market != "crypto":
        skip_keys.add("crypto")

    # Recursively find all candidate entries
    def find_candidates(obj, category=""):
        if isinstance(obj, dict):
            # Check if this is a candidate entry
            if "symbol" in obj:
                validated = obj.get("validated", False)
                if revalidate or not validated:
                    symbols.append(
                        {
                            "symbol": obj["symbol"],
                            "market": market,
                            "validated": validated,
                            "category": category,
                            "name": obj.get("name", ""),
                        }
                    )
            else:
                # Recurse into dict
                for key, value in obj.items():
                    if key not in skip_keys:
                        find_candidates(value, key)
        elif isinstance(obj, list):
            for item in obj:
                find_candidates(item, category)

    find_candidates(data)
    return symbols


def load_all_candidates(
    markets: list[str] | None = None, revalidate: bool = False
) -> dict[str, list[dict]]:
    """Load candidates from all files, grouped by market."""
    result = {}

    for market, filepath in CANDIDATE_FILES.items():
        if markets and market not in markets:
            continue

        candidates = extract_symbols_from_file(filepath, revalidate)
        if candidates:
            result[market] = candidates
            print(f"[{market.upper()}] Found {len(candidates)} symbols to validate")

    return result


# =============================================================================
# VALIDATION LOGIC
# =============================================================================


def fetch_data(symbol: str, interval: str, months: int = 6) -> pd.DataFrame | None:
    """Fetch historical data for validation."""
    try:
        ticker = yf.Ticker(symbol)

        if interval == "5m":
            # 5m data limited to 60 days
            df = ticker.history(period="60d", interval="5m")
        elif interval == "1h":
            df = ticker.history(period="2y", interval="1h")
        elif interval == "4h":
            # 4h not directly supported, resample from 1h
            df = ticker.history(period="2y", interval="1h")
            if not df.empty:
                df = (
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
        else:
            df = ticker.history(period="2y", interval="1d")

        if df.empty:
            return None

        # Standardize column names
        df.columns = [c.lower() for c in df.columns]
        return df

    except Exception as e:
        print(f"    [Error] Fetching {symbol}: {e}")
        return None


def check_portfolio_entry_criteria(
    signal_quality: str,
    signal_score: float,
    symbol: str,
    portfolio: str,
    df: pd.DataFrame | None = None,
) -> tuple[bool, str]:
    """
    Check if a signal passes entry criteria for a specific portfolio.
    Replicates the logic from paper_trader_v3.py _can_enter_* functions.

    Args:
        signal_quality: Signal quality (EXCELLENT, GOOD, FAIR, POOR)
        signal_score: Signal score (-100 to +100)
        symbol: Trading symbol
        portfolio: Portfolio name (CONSERVATIVE, HYBRID, SMART, CARVER)
        df: DataFrame with price/volume data (needed for SMART momentum/volume)

    Returns:
        Tuple of (passed, reason)
    """
    is_crypto = symbol.endswith("-USD")
    abs_score = abs(signal_score)
    thresholds = PORTFOLIO_THRESHOLDS.get(
        portfolio, PORTFOLIO_THRESHOLDS["CONSERVATIVE"]
    )

    # CONSERVATIVE / CARVER: EXCELLENT/GOOD, score > 40, + quantum exclusion
    if portfolio in ["CONSERVATIVE", "CARVER"]:
        if signal_quality not in thresholds["quality"]:
            return False, f"Quality {signal_quality} not in {thresholds['quality']}"
        if abs_score <= thresholds["min_score"]:
            return False, f"Score {abs_score:.0f} <= {thresholds['min_score']}"
        # Quantum exclusion (stocks only)
        if symbol in QUANTUM_STOCKS:
            return False, "Quantum stock excluded"
        return True, "OK"

    # SMART: CONSERVATIVE filters + A2 momentum + A3 volume
    if portfolio == "SMART":
        # First check CONSERVATIVE criteria
        if signal_quality not in thresholds["quality"]:
            return False, f"Quality {signal_quality} not in {thresholds['quality']}"
        if abs_score <= thresholds["min_score"]:
            return False, f"Score {abs_score:.0f} <= {thresholds['min_score']}"
        if symbol in QUANTUM_STOCKS:
            return False, "Quantum stock excluded"

        # A2: Momentum confirmation (2 consecutive bars)
        if df is not None and len(df) >= SMART_MOMENTUM_BARS + 1:
            closes = df["close"].iloc[-(SMART_MOMENTUM_BARS + 1) :].values
            direction = "long" if signal_score > 0 else "short"
            if direction == "long":
                momentum_ok = all(
                    closes[i] > closes[i - 1] for i in range(1, len(closes))
                )
            else:
                momentum_ok = all(
                    closes[i] < closes[i - 1] for i in range(1, len(closes))
                )
            if not momentum_ok:
                return False, f"No {SMART_MOMENTUM_BARS}-bar momentum"

        # A3: Volume filter (1.3x average)
        if df is not None and len(df) >= 21:
            avg_volume = df["volume"].iloc[-21:-1].mean()
            current_volume = df["volume"].iloc[-1]
            if avg_volume > 0:
                volume_ratio = current_volume / avg_volume
                if volume_ratio < SMART_VOLUME_MULTIPLIER:
                    return (
                        False,
                        f"Low volume ({volume_ratio:.1f}x < {SMART_VOLUME_MULTIPLIER}x)",
                    )

        return True, "OK"

    # HYBRID: Stocks use CARVER criteria, Crypto uses SMART criteria
    if portfolio == "HYBRID":
        if is_crypto:
            return check_portfolio_entry_criteria(
                signal_quality, signal_score, symbol, "SMART", df
            )
        else:
            return check_portfolio_entry_criteria(
                signal_quality, signal_score, symbol, "CARVER", df
            )

    return False, f"Unknown portfolio: {portfolio}"


def run_simple_backtest(
    df: pd.DataFrame, symbol: str
) -> tuple[float, float, int, float]:
    """
    Run a simple backtest using the unified scorer.
    OPTIMIZED: Only checks every Nth bar to speed up validation.

    Returns: (win_rate, profit_factor, trades, max_drawdown)
    """
    try:
        from src.signals.unified_scorer import UnifiedSignalScorer

        scorer = UnifiedSignalScorer()
    except ImportError:
        print("    [Error] Cannot import UnifiedSignalScorer", flush=True)
        return 0, 0, 0, 0

    trades = []
    equity_curve = [10000.0]
    peak = 10000.0
    max_dd = 0.0

    # Walk through data
    min_bars = 50
    if len(df) < min_bars:
        return 0, 0, 0, 0

    # OPTIMIZATION: Only check every Nth bar (20 for 4h = ~3 days between checks)
    step = max(1, len(df) // 100)  # ~100 checkpoints max

    for i in range(min_bars, len(df) - 5, step):
        hist = df.iloc[:i]

        try:
            signal = scorer.generate_signal(hist, symbol)
        except Exception:
            continue

        if signal is None:
            continue

        # Only take GOOD or EXCELLENT signals with score >= 40
        if signal.entry_quality not in ["EXCELLENT", "GOOD"]:
            continue
        if abs(signal.score) < 40:
            continue

        # Simulate trade outcome (simplified)
        entry_price = df.iloc[i]["close"]
        exit_idx = min(i + 5, len(df) - 1)  # Hold for 5 bars max
        exit_price = df.iloc[exit_idx]["close"]

        if "LONG" in signal.direction:
            pnl_pct = (exit_price - entry_price) / entry_price * 100
        elif "SHORT" in signal.direction:
            pnl_pct = (entry_price - exit_price) / entry_price * 100
        else:
            continue

        # Apply realistic costs (~0.3% round trip)
        pnl_pct -= 0.3

        trades.append(pnl_pct)

        # Update equity curve
        new_equity = equity_curve[-1] * (1 + pnl_pct / 100)
        equity_curve.append(new_equity)

        # Track drawdown
        if new_equity > peak:
            peak = new_equity
        dd = (peak - new_equity) / peak * 100
        if dd > max_dd:
            max_dd = dd

    if len(trades) < MIN_TRADES:
        return 0, 0, len(trades), max_dd

    # Calculate metrics
    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t < 0]

    win_rate = len(wins) / len(trades) * 100 if trades else 0

    gross_profit = sum(wins) if wins else 0
    gross_loss = abs(sum(losses)) if losses else 0.001
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 999.99

    return win_rate, profit_factor, len(trades), max_dd


def calculate_atr(df: pd.DataFrame, period: int = 14) -> float:
    """Calculate Average True Range."""
    if len(df) < period + 1:
        return 0.0

    high = df["high"].values
    low = df["low"].values
    close = df["close"].values

    tr_list = []
    for i in range(1, len(df)):
        tr = max(
            high[i] - low[i], abs(high[i] - close[i - 1]), abs(low[i] - close[i - 1])
        )
        tr_list.append(tr)

    if len(tr_list) < period:
        return sum(tr_list) / len(tr_list) if tr_list else 0.0

    return sum(tr_list[-period:]) / period


def simulate_trade_with_stops(
    df: pd.DataFrame,
    entry_idx: int,
    entry_price: float,
    direction: str,
    stop_loss: float,
    target: float,
    max_bars: int = 50,
) -> tuple[float, int]:
    """
    Simulate a trade with stop loss, target, and trailing stop.

    Returns:
        Tuple of (pnl_pct, exit_idx)
    """
    is_long = direction == "long"
    current_stop = stop_loss
    breakeven_triggered = False
    breakeven_threshold = 0.0075  # 0.75% profit triggers breakeven

    for j in range(entry_idx + 1, min(entry_idx + max_bars, len(df))):
        bar = df.iloc[j]
        high = bar["high"]
        low = bar["low"]
        close = bar["close"]

        if is_long:
            # Check stop loss hit (use low)
            if low <= current_stop:
                exit_price = current_stop
                pnl_pct = (exit_price - entry_price) / entry_price * 100
                return pnl_pct, j

            # Check target hit (use high)
            if high >= target:
                exit_price = target
                pnl_pct = (exit_price - entry_price) / entry_price * 100
                return pnl_pct, j

            # Check breakeven (move stop to entry after +0.75%)
            current_profit = (close - entry_price) / entry_price
            if not breakeven_triggered and current_profit >= breakeven_threshold:
                current_stop = entry_price * 1.001  # Slightly above entry to cover fees
                breakeven_triggered = True

        else:  # SHORT
            # Check stop loss hit (use high)
            if high >= current_stop:
                exit_price = current_stop
                pnl_pct = (entry_price - exit_price) / entry_price * 100
                return pnl_pct, j

            # Check target hit (use low)
            if low <= target:
                exit_price = target
                pnl_pct = (entry_price - exit_price) / entry_price * 100
                return pnl_pct, j

            # Check breakeven
            current_profit = (entry_price - close) / entry_price
            if not breakeven_triggered and current_profit >= breakeven_threshold:
                current_stop = entry_price * 0.999  # Slightly below entry
                breakeven_triggered = True

    # Max bars reached, exit at close
    exit_price = df.iloc[min(entry_idx + max_bars - 1, len(df) - 1)]["close"]
    if is_long:
        pnl_pct = (exit_price - entry_price) / entry_price * 100
    else:
        pnl_pct = (entry_price - exit_price) / entry_price * 100

    return pnl_pct, min(entry_idx + max_bars - 1, len(df) - 1)


def run_portfolio_backtest(
    df: pd.DataFrame, symbol: str, portfolio: str
) -> PortfolioValidationResult:
    """
    Run backtest for a specific portfolio with REALISTIC stop loss and targets.

    Uses ATR-based stops like paper_trader_v3:
    - Stop Loss: 2x ATR
    - Target: 3x ATR
    - Breakeven at +0.75% profit

    Args:
        df: Historical price data
        symbol: Trading symbol
        portfolio: Portfolio name (CONSERVATIVE, HYBRID, SMART, CARVER)

    Returns:
        PortfolioValidationResult with metrics for this portfolio
    """
    try:
        from src.signals.unified_scorer import UnifiedSignalScorer

        scorer = UnifiedSignalScorer()
    except ImportError:
        return PortfolioValidationResult(
            portfolio=portfolio,
            passed=False,
            reason="Cannot import UnifiedSignalScorer",
        )

    trades = []
    equity_curve = [10000.0]
    peak = 10000.0
    max_dd = 0.0
    rejection_reasons = {}
    in_trade = False
    trade_exit_idx = 0

    # ATR multipliers (same as paper_trader_v3)
    symbol.endswith("-USD")
    stop_atr_mult = 2.0
    target_atr_mult = 3.0

    min_bars = 50
    if len(df) < min_bars:
        return PortfolioValidationResult(
            portfolio=portfolio,
            passed=False,
            reason=f"Insufficient data ({len(df)} bars)",
        )

    # Check more frequently for realistic simulation
    step = max(1, len(df) // 200)

    for i in range(min_bars, len(df) - 10, step):
        # Skip if we're still in a trade from previous signal
        if in_trade and i < trade_exit_idx:
            continue
        in_trade = False

        hist = df.iloc[:i]

        try:
            signal = scorer.generate_signal(hist, symbol)
        except Exception:
            continue

        if signal is None:
            continue

        # Apply portfolio-specific entry criteria
        can_enter, reason = check_portfolio_entry_criteria(
            signal_quality=signal.entry_quality,
            signal_score=signal.score,
            symbol=symbol,
            portfolio=portfolio,
            df=hist,
        )

        if not can_enter:
            rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1
            continue

        # Calculate ATR for stop/target
        atr = calculate_atr(hist)
        if atr <= 0:
            continue

        entry_price = df.iloc[i]["close"]

        # Determine direction
        if "LONG" in signal.direction:
            direction = "long"
            stop_loss = entry_price - (atr * stop_atr_mult)
            target = entry_price + (atr * target_atr_mult)
        elif "SHORT" in signal.direction:
            direction = "short"
            stop_loss = entry_price + (atr * stop_atr_mult)
            target = entry_price - (atr * target_atr_mult)
        else:
            continue

        # Simulate trade with realistic exits
        pnl_pct, exit_idx = simulate_trade_with_stops(
            df=df,
            entry_idx=i,
            entry_price=entry_price,
            direction=direction,
            stop_loss=stop_loss,
            target=target,
            max_bars=50,  # ~8 days for 4h, ~4 hours for 5m
        )

        # Apply realistic costs (~0.3% round trip)
        pnl_pct -= 0.3

        trades.append(pnl_pct)
        in_trade = True
        trade_exit_idx = exit_idx

        # Update equity curve
        new_equity = equity_curve[-1] * (1 + pnl_pct / 100)
        equity_curve.append(new_equity)

        # Track drawdown
        if new_equity > peak:
            peak = new_equity
        dd = (peak - new_equity) / peak * 100
        if dd > max_dd:
            max_dd = dd

    # Calculate metrics
    if len(trades) < MIN_TRADES:
        top_rejection = (
            max(rejection_reasons.items(), key=lambda x: x[1])[0]
            if rejection_reasons
            else "No signals"
        )
        return PortfolioValidationResult(
            portfolio=portfolio,
            passed=False,
            trades=len(trades),
            max_drawdown=max_dd,
            reason=f"Not enough trades ({len(trades)} < {MIN_TRADES}). Top rejection: {top_rejection}",
        )

    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t < 0]

    win_rate = len(wins) / len(trades) * 100 if trades else 0
    gross_profit = sum(wins) if wins else 0
    gross_loss = abs(sum(losses)) if losses else 0.001
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else 999.99

    # Check if passes thresholds
    passed = (
        profit_factor >= MIN_PROFIT_FACTOR
        and win_rate >= MIN_WIN_RATE
        and max_dd <= MAX_DRAWDOWN
    )

    reason = None
    if not passed:
        reasons = []
        if profit_factor < MIN_PROFIT_FACTOR:
            reasons.append(f"PF {profit_factor:.2f} < {MIN_PROFIT_FACTOR}")
        if win_rate < MIN_WIN_RATE:
            reasons.append(f"WR {win_rate:.1f}% < {MIN_WIN_RATE}%")
        if max_dd > MAX_DRAWDOWN:
            reasons.append(f"DD {max_dd:.1f}% > {MAX_DRAWDOWN}%")
        reason = ", ".join(reasons)

    return PortfolioValidationResult(
        portfolio=portfolio,
        passed=passed,
        win_rate=win_rate,
        profit_factor=profit_factor,
        trades=len(trades),
        max_drawdown=max_dd,
        reason=reason,
    )


def validate_for_all_portfolios(
    df: pd.DataFrame, symbol: str
) -> dict[str, PortfolioValidationResult]:
    """
    Validate a symbol for all 5 portfolios.

    Returns:
        Dict mapping portfolio name to PortfolioValidationResult
    """
    results = {}
    for portfolio in PORTFOLIOS:
        results[portfolio] = run_portfolio_backtest(df, symbol, portfolio)
    return results


def validate_symbol(symbol: str, market: str) -> ValidationResult:
    """Validate a single symbol for all portfolios."""
    config = MARKET_CONFIG.get(market, MARKET_CONFIG["us"])
    interval = config["interval"]
    months = config["months"]

    print(f"  Validating {symbol} ({market}, {interval})...", flush=True)

    # Fetch data
    df = fetch_data(symbol, interval, months)
    if df is None or len(df) < 100:
        return ValidationResult(
            symbol=symbol,
            market=market,
            interval=interval,
            passed=False,
            error=f"Insufficient data ({len(df) if df is not None else 0} bars)",
        )

    # Run simple backtest for overall metrics (backward compatibility)
    win_rate, profit_factor, trades, max_dd = run_simple_backtest(df, symbol)

    # Run per-portfolio validation
    portfolio_results = validate_for_all_portfolios(df, symbol)

    # Print per-portfolio summary
    passed_portfolios = [p for p, r in portfolio_results.items() if r.passed]
    failed_portfolios = [p for p, r in portfolio_results.items() if not r.passed]
    print(
        f"    Portfolios: {len(passed_portfolios)} passed, {len(failed_portfolios)} failed",
        flush=True,
    )
    if passed_portfolios:
        print(f"      PASS: {', '.join(passed_portfolios)}", flush=True)

    if trades < MIN_TRADES:
        return ValidationResult(
            symbol=symbol,
            market=market,
            interval=interval,
            passed=False,
            win_rate=win_rate,
            profit_factor=profit_factor,
            trades=trades,
            max_drawdown=max_dd,
            error=f"Not enough trades ({trades} < {MIN_TRADES})",
            portfolio_results=portfolio_results,
        )

    # Check thresholds (overall - backward compatibility)
    passed = (
        profit_factor >= MIN_PROFIT_FACTOR
        and win_rate >= MIN_WIN_RATE
        and max_dd <= MAX_DRAWDOWN
    )

    reason = None
    if not passed:
        reasons = []
        if profit_factor < MIN_PROFIT_FACTOR:
            reasons.append(f"PF {profit_factor:.2f} < {MIN_PROFIT_FACTOR}")
        if win_rate < MIN_WIN_RATE:
            reasons.append(f"WR {win_rate:.1f}% < {MIN_WIN_RATE}%")
        if max_dd > MAX_DRAWDOWN:
            reasons.append(f"DD {max_dd:.1f}% > {MAX_DRAWDOWN}%")
        reason = ", ".join(reasons)

    return ValidationResult(
        symbol=symbol,
        market=market,
        interval=interval,
        passed=passed,
        win_rate=win_rate,
        profit_factor=profit_factor,
        trades=trades,
        max_drawdown=max_dd,
        error=reason,
        portfolio_results=portfolio_results,
    )


def validate_batch(symbols: list[dict], workers: int = 1) -> list[ValidationResult]:
    """Validate a batch of symbols, optionally in parallel."""
    results = []

    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(validate_symbol, s["symbol"], s["market"]): s
                for s in symbols
            }
            for future in as_completed(futures):
                try:
                    result = future.result()
                    results.append(result)
                except Exception as e:
                    sym = futures[future]
                    results.append(
                        ValidationResult(
                            symbol=sym["symbol"],
                            market=sym["market"],
                            interval=MARKET_CONFIG[sym["market"]]["interval"],
                            passed=False,
                            error=str(e),
                        )
                    )
    else:
        for s in symbols:
            try:
                result = validate_symbol(s["symbol"], s["market"])
                results.append(result)
            except Exception as e:
                results.append(
                    ValidationResult(
                        symbol=s["symbol"],
                        market=s["market"],
                        interval=MARKET_CONFIG[s["market"]]["interval"],
                        passed=False,
                        error=str(e),
                    )
                )

    return results


# =============================================================================
# FILE UPDATES
# =============================================================================


def update_candidate_file(filepath: Path, results: list[ValidationResult]) -> int:
    """Update a candidate file with validation results. Returns count of updates.

    P2-3 FIX: Use safe_read_json/safe_write_json for FileLock protection.
    """
    if not filepath.exists():
        return 0

    # P2-3 FIX: Use safe_read_json with FileLock
    data = safe_read_json(filepath, timeout=10.0, default=None)
    if data is None:
        print(f"[Error] Reading {filepath}: could not read or parse file")
        return 0

    # Create lookup of results
    result_map = {r.symbol: r for r in results}
    updates = 0

    def update_candidates(obj):
        nonlocal updates
        if isinstance(obj, dict):
            if "symbol" in obj and obj["symbol"] in result_map:
                result = result_map[obj["symbol"]]
                obj.get("validated", False)
                obj["validated"] = bool(
                    result.passed
                )  # Convert to Python bool for JSON
                obj["last_validation"] = result.validation_date
                obj["validation_metrics"] = {
                    "win_rate": float(round(result.win_rate, 1)),
                    "profit_factor": float(round(result.profit_factor, 2)),
                    "trades": int(result.trades),
                    "max_drawdown": float(round(result.max_drawdown, 1)),
                }
                if result.error:
                    obj["validation_error"] = result.error
                elif "validation_error" in obj:
                    del obj["validation_error"]
                updates += 1
            else:
                for value in obj.values():
                    update_candidates(value)
        elif isinstance(obj, list):
            for item in obj:
                update_candidates(item)

    update_candidates(data)

    if updates > 0:
        # P2-3 FIX: Use safe_write_json with FileLock
        if not safe_write_json(filepath, data, timeout=10.0, indent=2):
            print(f"[Error] Writing {filepath}: failed to acquire lock or write error")
            return 0

    return updates


def update_validated_watchlist(results: list[ValidationResult]) -> None:
    """Update the main validated_watchlist.json with new results."""
    # P1-5 FIX: Use safe_read_json with FileLock to prevent race conditions
    watchlist = safe_read_json(VALIDATED_WATCHLIST, timeout=10.0, default={})
    if watchlist is None:
        watchlist = {}

    # FIRST: Remove symbols that FAILED revalidation from validated lists
    for result in results:
        if result.passed:
            continue  # Only process failed symbols here

        # Determine which list to remove from
        list_key = {
            "crypto": "validated_4h",
            "us": "validated",
            "europe": "validated_europe_4h",
            "asia": "validated_asia_1h",
            "emerging": "validated_emerging_1h",
        }.get(result.market)

        if list_key and list_key in watchlist:
            if result.symbol in watchlist[list_key]:
                watchlist[list_key].remove(result.symbol)
                print(
                    f"  [Removed] {result.symbol} from {list_key} (failed revalidation)"
                )

        # Also remove from excellent/good lists
        for quality_key in [
            "excellent",
            "good",
            "excellent_4h",
            "good_4h",
            "excellent_europe_4h",
            "good_europe_4h",
            "excellent_asia_1h",
            "good_asia_1h",
            "excellent_emerging_1h",
            "good_emerging_1h",
        ]:
            if quality_key in watchlist and result.symbol in watchlist[quality_key]:
                watchlist[quality_key].remove(result.symbol)

        # Remove from performance summaries
        perf_key = {
            "crypto": "performance_summary_4h",
            "us": "performance_summary",
            "europe": "performance_summary_europe_4h",
            "asia": "performance_summary_asia_1h",
            "emerging": "performance_summary_emerging_1h",
        }.get(result.market)

        if perf_key and perf_key in watchlist:
            if result.symbol in watchlist[perf_key]:
                del watchlist[perf_key][result.symbol]

    # SECOND: Update performance summaries for symbols that PASSED
    for result in results:
        if not result.passed:
            continue

        # Determine which summary to update
        if result.market == "crypto":
            key = "performance_summary_4h"
        elif result.market == "us":
            key = "performance_summary"
        elif result.market == "europe":
            key = "performance_summary_europe_4h"
        elif result.market == "asia":
            key = "performance_summary_asia_1h"
        elif result.market == "emerging":
            key = "performance_summary_emerging_1h"
        else:
            continue

        if key not in watchlist:
            watchlist[key] = {}

        watchlist[key][result.symbol] = {
            "win_rate": round(result.win_rate, 1),
            "profit_factor": round(result.profit_factor, 2),
            "timeframe": result.interval,
        }

        # Also add to validated lists
        list_key = {
            "crypto": "validated_4h",
            "us": "validated",
            "europe": "validated_europe_4h",
            "asia": "validated_asia_1h",
            "emerging": "validated_emerging_1h",
        }.get(result.market)

        if list_key:
            if list_key not in watchlist:
                watchlist[list_key] = []
            if result.symbol not in watchlist[list_key]:
                watchlist[list_key].append(result.symbol)

    # THIRD: Update per-portfolio validation results
    if "per_portfolio" not in watchlist:
        watchlist["per_portfolio"] = {
            p: {"passed": [], "failed": [], "details": {}} for p in PORTFOLIOS
        }

    # Initialize portfolio structures if missing
    for portfolio in PORTFOLIOS:
        if portfolio not in watchlist["per_portfolio"]:
            watchlist["per_portfolio"][portfolio] = {
                "passed": [],
                "failed": [],
                "details": {},
            }

    for result in results:
        if not result.portfolio_results:
            continue  # Skip results without portfolio data

        for portfolio, port_result in result.portfolio_results.items():
            port_data = watchlist["per_portfolio"][portfolio]

            # Remove from both lists first (for revalidation)
            if result.symbol in port_data["passed"]:
                port_data["passed"].remove(result.symbol)
            if result.symbol in port_data["failed"]:
                port_data["failed"].remove(result.symbol)

            # Add to appropriate list
            if port_result.passed:
                port_data["passed"].append(result.symbol)
            else:
                port_data["failed"].append(result.symbol)

            # Store details (convert numpy types to Python natives for JSON)
            port_data["details"][result.symbol] = {
                "passed": bool(port_result.passed),
                "win_rate": float(round(port_result.win_rate, 1)),
                "profit_factor": float(round(port_result.profit_factor, 2)),
                "trades": int(port_result.trades),
                "max_drawdown": float(round(port_result.max_drawdown, 1)),
                "reason": port_result.reason,
            }

    # Calculate validation summary
    watchlist["validation_summary"] = {
        "last_updated": datetime.now().isoformat(),
        "total_symbols": len({r.symbol for r in results}),
        "by_portfolio": {},
    }
    for portfolio in PORTFOLIOS:
        port_data = watchlist["per_portfolio"][portfolio]
        watchlist["validation_summary"]["by_portfolio"][portfolio] = {
            "passed": len(port_data["passed"]),
            "failed": len(port_data["failed"]),
        }

    watchlist["last_updated"] = datetime.now().isoformat()

    # P1-5 FIX: Use safe_write_json with FileLock to prevent race conditions
    if safe_write_json(VALIDATED_WATCHLIST, watchlist, timeout=10.0, indent=2):
        print(f"\n[Updated] {VALIDATED_WATCHLIST}")
    else:
        print("[Error] Writing watchlist: failed to acquire lock or write error")


# =============================================================================
# REPORTING
# =============================================================================


def generate_report(
    results: list[ValidationResult], candidates: dict[str, list[dict]]
) -> ValidationReport:
    """Generate a summary report."""
    total = len(results)
    passed = [r for r in results if r.passed]
    failed = [r for r in results if not r.passed and not r.error]
    errors = [r for r in results if r.error and not r.passed]

    # Find new validations (were not validated before)
    all_candidates = []
    for market_candidates in candidates.values():
        all_candidates.extend(market_candidates)

    previously_validated = {
        c["symbol"] for c in all_candidates if c.get("validated", False)
    }
    new_validated = [r.symbol for r in passed if r.symbol not in previously_validated]

    failed_symbols = [
        (r.symbol, r.error or f"PF:{r.profit_factor:.2f} WR:{r.win_rate:.1f}%")
        for r in results
        if not r.passed
    ]

    return ValidationReport(
        timestamp=datetime.now().isoformat(),
        total_symbols=total,
        validated=len([r for r in results if r.passed or r.trades > 0]),
        passed=len(passed),
        failed=len(failed) + len(errors),
        errors=len(errors),
        new_validated=new_validated,
        failed_symbols=failed_symbols,
    )


def print_report(report: ValidationReport) -> None:
    """Print report to console."""
    print("\n" + "=" * 60)
    print("WEEKLY VALIDATION REPORT")
    print("=" * 60)
    print(f"Timestamp: {report.timestamp}")
    print(f"\nTotal symbols processed: {report.total_symbols}")
    print(f"  Passed: {report.passed}")
    print(f"  Failed: {report.failed}")
    print(f"  Errors: {report.errors}")

    if report.new_validated:
        print(f"\n NEW VALIDATED ({len(report.new_validated)}):")
        for sym in report.new_validated:
            print(f"    {sym}")

    if report.failed_symbols:
        print(f"\n FAILED ({len(report.failed_symbols)}):")
        for sym, reason in report.failed_symbols[:10]:  # Limit to 10
            print(f"    {sym}: {reason}")
        if len(report.failed_symbols) > 10:
            print(f"    ... and {len(report.failed_symbols) - 10} more")

    print("=" * 60)


def format_telegram_report(report: ValidationReport) -> str:
    """Format report for Telegram."""
    msg = f" VALIDACION SEMANAL - {datetime.now().strftime('%Y-%m-%d')}\n\n"

    if report.new_validated:
        msg += f" Nuevos validados: {len(report.new_validated)}\n"
        msg += "   " + ", ".join(report.new_validated[:5])
        if len(report.new_validated) > 5:
            msg += f" +{len(report.new_validated) - 5} mas"
        msg += "\n\n"

    if report.failed_symbols:
        msg += f" Fallaron: {len(report.failed_symbols)}\n"
        for sym, reason in report.failed_symbols[:3]:
            msg += f"   {sym}: {reason}\n"
        if len(report.failed_symbols) > 3:
            msg += f"   ... +{len(report.failed_symbols) - 3} mas\n"
        msg += "\n"

    msg += f" Total procesados: {report.total_symbols}\n"
    msg += f" Pasaron: {report.passed} | Fallaron: {report.failed}"

    return msg


async def send_telegram_notification(report: ValidationReport) -> bool:
    """Send report via Telegram."""
    try:
        import telegram

        token = os.getenv("TELEGRAM_BOT_TOKEN")
        chat_id = os.getenv("TELEGRAM_CHAT_ID")

        if not token or not chat_id:
            print("[Warning] Telegram credentials not configured")
            return False

        bot = telegram.Bot(token=token)
        msg = format_telegram_report(report)
        await bot.send_message(chat_id=chat_id, text=msg)
        print("[Telegram] Report sent successfully")
        return True

    except ImportError:
        print("[Warning] python-telegram-bot not installed")
        return False
    except Exception as e:
        print(f"[Error] Sending Telegram: {e}")
        return False


# =============================================================================
# MAIN
# =============================================================================


def print_portfolio_summary() -> None:
    """Print current per-portfolio validation summary from watchlist."""
    # P1-5 FIX: Use safe_read_json with FileLock to prevent race conditions
    watchlist = safe_read_json(VALIDATED_WATCHLIST, timeout=10.0, default=None)
    if watchlist is None:
        print("[Error] Reading watchlist: file not found or read error")
        return

    print("\n" + "=" * 70)
    print("PER-PORTFOLIO VALIDATION SUMMARY")
    print("=" * 70)

    if "validation_summary" in watchlist:
        summary = watchlist["validation_summary"]
        print(f"Last updated: {summary.get('last_updated', 'Unknown')}")
        print(f"Total symbols: {summary.get('total_symbols', 'Unknown')}")
        print()

    if "per_portfolio" not in watchlist:
        print("[Info] No per-portfolio data available. Run validation first.")
        return

    # Table header
    print(f"{'Portfolio':<14} {'Passed':>8} {'Failed':>8} {'Pass Rate':>10}")
    print("-" * 42)

    for portfolio in PORTFOLIOS:
        if portfolio in watchlist["per_portfolio"]:
            data = watchlist["per_portfolio"][portfolio]
            passed = len(data.get("passed", []))
            failed = len(data.get("failed", []))
            total = passed + failed
            rate = f"{passed / total * 100:.1f}%" if total > 0 else "N/A"
            print(f"{portfolio:<14} {passed:>8} {failed:>8} {rate:>10}")

    print("=" * 70)

    # Show details for each portfolio
    for portfolio in PORTFOLIOS:
        if portfolio in watchlist["per_portfolio"]:
            data = watchlist["per_portfolio"][portfolio]
            passed = data.get("passed", [])
            failed = data.get("failed", [])

            print(f"\n[{portfolio}]")
            if passed:
                print(f"  Passed ({len(passed)}): {', '.join(passed[:10])}")
                if len(passed) > 10:
                    print(f"         ... and {len(passed) - 10} more")
            if failed:
                print(f"  Failed ({len(failed)}): {', '.join(failed[:5])}")
                if len(failed) > 5:
                    print(f"         ... and {len(failed) - 5} more")


def main():
    parser = argparse.ArgumentParser(description="Weekly Symbol Validator")
    parser.add_argument(
        "--revalidate-all",
        action="store_true",
        help="Re-validate all symbols, not just new ones",
    )
    parser.add_argument(
        "--market",
        type=str,
        choices=["crypto", "us", "europe", "asia", "emerging"],
        help="Only validate specific market",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Do not update any files"
    )
    parser.add_argument(
        "--notify", action="store_true", help="Send Telegram notification"
    )
    parser.add_argument(
        "--workers", type=int, default=1, help="Number of parallel workers (default: 1)"
    )
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Show per-portfolio validation summary and exit",
    )
    parser.add_argument(
        "--portfolio",
        type=str,
        choices=PORTFOLIOS,
        help="Show results for specific portfolio only",
    )

    args = parser.parse_args()

    # Handle --summary flag
    if args.summary:
        print_portfolio_summary()
        return

    print("=" * 60)
    print("WEEKLY SYMBOL VALIDATOR")
    print("=" * 60)
    print(f"Timestamp: {datetime.now().isoformat()}")
    print(f"Mode: {'Re-validate ALL' if args.revalidate_all else 'New symbols only'}")
    if args.market:
        print(f"Market filter: {args.market}")
    if args.dry_run:
        print("DRY RUN - No files will be updated")
    print()

    # Load candidates
    markets = [args.market] if args.market else None
    candidates = load_all_candidates(markets, args.revalidate_all)

    if not candidates:
        print("[Info] No symbols to validate")
        return

    # Flatten all symbols
    all_symbols = []
    for market_symbols in candidates.values():
        all_symbols.extend(market_symbols)

    print(f"\nTotal symbols to validate: {len(all_symbols)}")
    print("-" * 40)

    # Validate
    results = validate_batch(all_symbols, args.workers)

    # Generate report
    report = generate_report(results, candidates)
    print_report(report)

    # Update files (unless dry run)
    if not args.dry_run:
        print("\nUpdating files...")

        for market, filepath in CANDIDATE_FILES.items():
            if markets and market not in markets:
                continue
            market_results = [r for r in results if r.market == market]
            if market_results:
                updates = update_candidate_file(filepath, market_results)
                print(f"  [{market.upper()}] Updated {updates} entries")

        update_validated_watchlist(results)

    # Send notification
    if args.notify:
        import asyncio

        asyncio.run(send_telegram_notification(report))

    print("\nDone!")


if __name__ == "__main__":
    main()
