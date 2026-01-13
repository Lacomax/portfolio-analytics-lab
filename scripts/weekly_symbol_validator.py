#!/usr/bin/env python3
"""
Weekly Symbol Validator
=======================
Validates symbols from all 5 watchlist candidate files and updates the validated_watchlist.json.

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

Scheduled Execution (Windows Task Scheduler):
    schtasks /create /tn "TradingBot-WeeklyValidation" /tr "python scripts/weekly_symbol_validator.py --notify" /sc weekly /d SUN /st 02:00
"""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
import yfinance as yf

# =============================================================================
# CONFIGURATION
# =============================================================================

CANDIDATE_FILES = {
    'crypto': PROJECT_ROOT / 'docs' / 'crypto_watchlist_candidates.json',
    'us': PROJECT_ROOT / 'docs' / 'us_watchlist_candidates.json',
    'europe': PROJECT_ROOT / 'docs' / 'european_watchlist_candidates.json',
    'asia': PROJECT_ROOT / 'docs' / 'asian_watchlist_candidates.json',
    'emerging': PROJECT_ROOT / 'docs' / 'emerging_watchlist_candidates.json',
}

VALIDATED_WATCHLIST = PROJECT_ROOT / 'data' / 'validated_watchlist.json'

# Validation thresholds
MIN_PROFIT_FACTOR = 1.0
MIN_WIN_RATE = 45.0
MIN_TRADES = 10
MAX_DRAWDOWN = 25.0

# Market configurations
MARKET_CONFIG = {
    'crypto': {'interval': '4h', 'suffix': '-USD', 'months': 6},
    'us': {'interval': '5m', 'suffix': None, 'months': 2},
    'europe': {'interval': '4h', 'suffix': ['.L', '.DE', '.PA', '.MC', '.MI', '.AS'], 'months': 6},
    'asia': {'interval': '1h', 'suffix': ['.T', '.SI', '.HK', '.NS'], 'months': 6},
    'emerging': {'interval': '1h', 'suffix': None, 'months': 6},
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
    error: Optional[str] = None
    validation_date: str = field(default_factory=lambda: datetime.now().isoformat())

@dataclass
class ValidationReport:
    """Summary report of validation run."""
    timestamp: str
    total_symbols: int
    validated: int
    passed: int
    failed: int
    errors: int
    new_validated: List[str] = field(default_factory=list)
    failed_symbols: List[Tuple[str, str]] = field(default_factory=list)  # (symbol, reason)
    status_changes: List[Tuple[str, str, str]] = field(default_factory=list)  # (symbol, old, new)

# =============================================================================
# CANDIDATE EXTRACTION
# =============================================================================

def extract_symbols_from_file(filepath: Path, revalidate: bool = False) -> List[Dict]:
    """
    Extract symbols to validate from a candidate file.

    Returns list of dicts with keys: symbol, market, validated, category
    """
    if not filepath.exists():
        print(f"[Warning] File not found: {filepath}")
        return []

    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception as e:
        print(f"[Error] Reading {filepath}: {e}")
        return []

    symbols = []

    # Determine market from filename
    filename = filepath.stem
    if 'crypto' in filename:
        market = 'crypto'
    elif 'us' in filename:
        market = 'us'
    elif 'european' in filename:
        market = 'europe'
    elif 'asian' in filename:
        market = 'asia'
    elif 'emerging' in filename:
        market = 'emerging'
    else:
        market = 'unknown'

    # Keys to always skip
    skip_keys = {'metadata', 'stablecoins_related', 'correlation_matrix',
                 'timing_considerations', 'summary', 'recommended_validation_batches',
                 'sector_limits', 'sector_limits_summary', 'validation_commands',
                 'trading_hours_notes', 'indices_and_futures', 'recommended_batches',
                 'already_validated', 'currently_validated'}

    # Skip 'crypto' category when processing non-crypto files
    if market != 'crypto':
        skip_keys.add('crypto')

    # Recursively find all candidate entries
    def find_candidates(obj, category=''):
        if isinstance(obj, dict):
            # Check if this is a candidate entry
            if 'symbol' in obj:
                validated = obj.get('validated', False)
                if revalidate or not validated:
                    symbols.append({
                        'symbol': obj['symbol'],
                        'market': market,
                        'validated': validated,
                        'category': category,
                        'name': obj.get('name', ''),
                    })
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

def load_all_candidates(markets: Optional[List[str]] = None, revalidate: bool = False) -> Dict[str, List[Dict]]:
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

def fetch_data(symbol: str, interval: str, months: int = 6) -> Optional[pd.DataFrame]:
    """Fetch historical data for validation."""
    try:
        ticker = yf.Ticker(symbol)

        if interval == '5m':
            # 5m data limited to 60 days
            df = ticker.history(period="60d", interval="5m")
        elif interval == '1h':
            df = ticker.history(period="2y", interval="1h")
        elif interval == '4h':
            # 4h not directly supported, resample from 1h
            df = ticker.history(period="2y", interval="1h")
            if not df.empty:
                df = df.resample('4h').agg({
                    'Open': 'first',
                    'High': 'max',
                    'Low': 'min',
                    'Close': 'last',
                    'Volume': 'sum'
                }).dropna()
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

def run_simple_backtest(df: pd.DataFrame, symbol: str) -> Tuple[float, float, int, float]:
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
        if signal.entry_quality not in ['EXCELLENT', 'GOOD']:
            continue
        if abs(signal.score) < 40:
            continue

        # Simulate trade outcome (simplified)
        entry_price = df.iloc[i]['close']
        exit_idx = min(i + 5, len(df) - 1)  # Hold for 5 bars max
        exit_price = df.iloc[exit_idx]['close']

        if 'LONG' in signal.direction:
            pnl_pct = (exit_price - entry_price) / entry_price * 100
        elif 'SHORT' in signal.direction:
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

def validate_symbol(symbol: str, market: str) -> ValidationResult:
    """Validate a single symbol."""
    config = MARKET_CONFIG.get(market, MARKET_CONFIG['us'])
    interval = config['interval']
    months = config['months']

    print(f"  Validating {symbol} ({market}, {interval})...", flush=True)

    # Fetch data
    df = fetch_data(symbol, interval, months)
    if df is None or len(df) < 100:
        return ValidationResult(
            symbol=symbol,
            market=market,
            interval=interval,
            passed=False,
            error=f"Insufficient data ({len(df) if df is not None else 0} bars)"
        )

    # Run backtest
    win_rate, profit_factor, trades, max_dd = run_simple_backtest(df, symbol)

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
            error=f"Not enough trades ({trades} < {MIN_TRADES})"
        )

    # Check thresholds
    passed = (
        profit_factor >= MIN_PROFIT_FACTOR and
        win_rate >= MIN_WIN_RATE and
        max_dd <= MAX_DRAWDOWN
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
        error=reason
    )

def validate_batch(symbols: List[Dict], workers: int = 1) -> List[ValidationResult]:
    """Validate a batch of symbols, optionally in parallel."""
    results = []

    if workers > 1:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(validate_symbol, s['symbol'], s['market']): s
                for s in symbols
            }
            for future in as_completed(futures):
                try:
                    result = future.result()
                    results.append(result)
                except Exception as e:
                    sym = futures[future]
                    results.append(ValidationResult(
                        symbol=sym['symbol'],
                        market=sym['market'],
                        interval=MARKET_CONFIG[sym['market']]['interval'],
                        passed=False,
                        error=str(e)
                    ))
    else:
        for s in symbols:
            try:
                result = validate_symbol(s['symbol'], s['market'])
                results.append(result)
            except Exception as e:
                results.append(ValidationResult(
                    symbol=s['symbol'],
                    market=s['market'],
                    interval=MARKET_CONFIG[s['market']]['interval'],
                    passed=False,
                    error=str(e)
                ))

    return results

# =============================================================================
# FILE UPDATES
# =============================================================================

def update_candidate_file(filepath: Path, results: List[ValidationResult]) -> int:
    """Update a candidate file with validation results. Returns count of updates."""
    if not filepath.exists():
        return 0

    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except Exception as e:
        print(f"[Error] Reading {filepath}: {e}")
        return 0

    # Create lookup of results
    result_map = {r.symbol: r for r in results}
    updates = 0

    def update_candidates(obj):
        nonlocal updates
        if isinstance(obj, dict):
            if 'symbol' in obj and obj['symbol'] in result_map:
                result = result_map[obj['symbol']]
                old_validated = obj.get('validated', False)
                obj['validated'] = bool(result.passed)  # Convert to Python bool for JSON
                obj['last_validation'] = result.validation_date
                obj['validation_metrics'] = {
                    'win_rate': float(round(result.win_rate, 1)),
                    'profit_factor': float(round(result.profit_factor, 2)),
                    'trades': int(result.trades),
                    'max_drawdown': float(round(result.max_drawdown, 1)),
                }
                if result.error:
                    obj['validation_error'] = result.error
                elif 'validation_error' in obj:
                    del obj['validation_error']
                updates += 1
            else:
                for value in obj.values():
                    update_candidates(value)
        elif isinstance(obj, list):
            for item in obj:
                update_candidates(item)

    update_candidates(data)

    if updates > 0:
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"[Error] Writing {filepath}: {e}")
            return 0

    return updates

def update_validated_watchlist(results: List[ValidationResult]) -> None:
    """Update the main validated_watchlist.json with new results."""
    try:
        with open(VALIDATED_WATCHLIST, 'r', encoding='utf-8') as f:
            watchlist = json.load(f)
    except Exception:
        watchlist = {}

    # FIRST: Remove symbols that FAILED revalidation from validated lists
    for result in results:
        if result.passed:
            continue  # Only process failed symbols here

        # Determine which list to remove from
        list_key = {
            'crypto': 'validated_4h',
            'us': 'validated',
            'europe': 'validated_europe_4h',
            'asia': 'validated_asia_1h',
            'emerging': 'validated_emerging_1h',
        }.get(result.market)

        if list_key and list_key in watchlist:
            if result.symbol in watchlist[list_key]:
                watchlist[list_key].remove(result.symbol)
                print(f"  [Removed] {result.symbol} from {list_key} (failed revalidation)")

        # Also remove from excellent/good lists
        for quality_key in ['excellent', 'good', 'excellent_4h', 'good_4h',
                            'excellent_europe_4h', 'good_europe_4h',
                            'excellent_asia_1h', 'good_asia_1h',
                            'excellent_emerging_1h', 'good_emerging_1h']:
            if quality_key in watchlist and result.symbol in watchlist[quality_key]:
                watchlist[quality_key].remove(result.symbol)

        # Remove from performance summaries
        perf_key = {
            'crypto': 'performance_summary_4h',
            'us': 'performance_summary',
            'europe': 'performance_summary_europe_4h',
            'asia': 'performance_summary_asia_1h',
            'emerging': 'performance_summary_emerging_1h',
        }.get(result.market)

        if perf_key and perf_key in watchlist:
            if result.symbol in watchlist[perf_key]:
                del watchlist[perf_key][result.symbol]

    # SECOND: Update performance summaries for symbols that PASSED
    for result in results:
        if not result.passed:
            continue

        # Determine which summary to update
        if result.market == 'crypto':
            key = 'performance_summary_4h'
        elif result.market == 'us':
            key = 'performance_summary'
        elif result.market == 'europe':
            key = 'performance_summary_europe_4h'
        elif result.market == 'asia':
            key = 'performance_summary_asia_1h'
        elif result.market == 'emerging':
            key = 'performance_summary_emerging_1h'
        else:
            continue

        if key not in watchlist:
            watchlist[key] = {}

        watchlist[key][result.symbol] = {
            'win_rate': round(result.win_rate, 1),
            'profit_factor': round(result.profit_factor, 2),
            'timeframe': result.interval,
        }

        # Also add to validated lists
        list_key = {
            'crypto': 'validated_4h',
            'us': 'validated',
            'europe': 'validated_europe_4h',
            'asia': 'validated_asia_1h',
            'emerging': 'validated_emerging_1h',
        }.get(result.market)

        if list_key:
            if list_key not in watchlist:
                watchlist[list_key] = []
            if result.symbol not in watchlist[list_key]:
                watchlist[list_key].append(result.symbol)

    watchlist['last_updated'] = datetime.now().isoformat()

    try:
        with open(VALIDATED_WATCHLIST, 'w', encoding='utf-8') as f:
            json.dump(watchlist, f, indent=2, ensure_ascii=False)
        print(f"\n[Updated] {VALIDATED_WATCHLIST}")
    except Exception as e:
        print(f"[Error] Writing watchlist: {e}")

# =============================================================================
# REPORTING
# =============================================================================

def generate_report(results: List[ValidationResult], candidates: Dict[str, List[Dict]]) -> ValidationReport:
    """Generate a summary report."""
    total = len(results)
    passed = [r for r in results if r.passed]
    failed = [r for r in results if not r.passed and not r.error]
    errors = [r for r in results if r.error and not r.passed]

    # Find new validations (were not validated before)
    all_candidates = []
    for market_candidates in candidates.values():
        all_candidates.extend(market_candidates)

    previously_validated = {c['symbol'] for c in all_candidates if c.get('validated', False)}
    new_validated = [r.symbol for r in passed if r.symbol not in previously_validated]

    failed_symbols = [(r.symbol, r.error or f"PF:{r.profit_factor:.2f} WR:{r.win_rate:.1f}%")
                      for r in results if not r.passed]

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

        token = os.getenv('TELEGRAM_BOT_TOKEN')
        chat_id = os.getenv('TELEGRAM_CHAT_ID')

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

def main():
    parser = argparse.ArgumentParser(description='Weekly Symbol Validator')
    parser.add_argument('--revalidate-all', action='store_true',
                        help='Re-validate all symbols, not just new ones')
    parser.add_argument('--market', type=str, choices=['crypto', 'us', 'europe', 'asia', 'emerging'],
                        help='Only validate specific market')
    parser.add_argument('--dry-run', action='store_true',
                        help='Do not update any files')
    parser.add_argument('--notify', action='store_true',
                        help='Send Telegram notification')
    parser.add_argument('--workers', type=int, default=1,
                        help='Number of parallel workers (default: 1)')

    args = parser.parse_args()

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

if __name__ == '__main__':
    main()
