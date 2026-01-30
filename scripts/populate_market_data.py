#!/usr/bin/env python3
"""
Market Data Cache Population Script
====================================
Pre-populates the SQLite cache with historical data for all validated symbols.

Usage:
    python scripts/populate_market_data.py                  # Populate all symbols
    python scripts/populate_market_data.py --symbols AAPL   # Specific symbol
    python scripts/populate_market_data.py --interval 5m    # Specific interval
    python scripts/populate_market_data.py --quick          # Quick test (10 symbols)
    python scripts/populate_market_data.py --dry-run        # Preview without fetching
    python scripts/populate_market_data.py --resume         # Resume from last checkpoint

Features:
- Rate-limited (respects API limits)
- Resumable (saves progress)
- Parallel fetching (configurable workers)
- Progress bar
- Error handling with retry

Example:
    # Full population (all symbols, all intervals)
    python scripts/populate_market_data.py

    # Quick test with 10 symbols
    python scripts/populate_market_data.py --quick

    # Crypto only
    python scripts/populate_market_data.py --crypto

    # Stocks only
    python scripts/populate_market_data.py --stocks
"""

import argparse
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from src.config import get_config
from src.market_data.hybrid_fetcher import HybridFetcher
from src.persistence.market_data_store import MarketDataStore

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Interval configuration for different symbol types
INTERVAL_CONFIG = {
    "crypto_4h": {
        "intervals": ["4h", "1d"],
        "periods": ["30d", "90d"],
        "description": "Crypto (4H timeframe)",
    },
    "stock_5m": {
        "intervals": ["5m", "15m", "1h", "1d"],
        "periods": ["7d", "7d", "30d", "90d"],
        "description": "US Stocks (5M timeframe)",
    },
    "europe_4h": {
        "intervals": ["4h", "1d"],
        "periods": ["30d", "90d"],
        "description": "European stocks (4H timeframe)",
    },
    "asia_1h": {
        "intervals": ["1h", "4h", "1d"],
        "periods": ["14d", "30d", "90d"],
        "description": "Asian stocks (1H timeframe)",
    },
    "emerging_1h": {
        "intervals": ["1h", "4h", "1d"],
        "periods": ["14d", "30d", "90d"],
        "description": "Emerging markets (1H timeframe)",
    },
}

# Checkpoint file to track progress
CHECKPOINT_FILE = Path("data/cache_population_checkpoint.json")


class ProgressTracker:
    """Track population progress."""

    def __init__(self, total_tasks: int):
        self.total_tasks = total_tasks
        self.completed = 0
        self.failed = 0
        self.skipped = 0
        self.start_time = time.time()

    def increment(self, status: str = "completed"):
        """Update progress."""
        if status == "completed":
            self.completed += 1
        elif status == "failed":
            self.failed += 1
        elif status == "skipped":
            self.skipped += 1

    def print_progress(self):
        """Print progress bar (Windows-safe)."""
        total_processed = self.completed + self.failed + self.skipped
        pct = (total_processed / self.total_tasks * 100) if self.total_tasks > 0 else 0
        elapsed = time.time() - self.start_time
        rate = total_processed / elapsed if elapsed > 0 else 0
        eta = (self.total_tasks - total_processed) / rate if rate > 0 else 0

        bar_length = 40
        filled = (
            int(bar_length * total_processed / self.total_tasks)
            if self.total_tasks > 0
            else 0
        )
        bar = "=" * filled + "-" * (bar_length - filled)

        print(
            f"\r{bar} {pct:5.1f}% | "
            f"OK:{self.completed} Err:{self.failed} Skip:{self.skipped} | "
            f"Rate:{rate:.1f}/s ETA:{eta/60:.1f}m",
            end="",
            flush=True,
        )


def load_validated_symbols() -> Dict[str, List[str]]:
    """Load validated symbols from watchlist."""
    watchlist_path = Path("data/validated_watchlist.json")

    if not watchlist_path.exists():
        logger.error(f"Validated watchlist not found at {watchlist_path}")
        return {}

    with open(watchlist_path) as f:
        data = json.load(f)

    return {
        "stock_5m": data.get("validated", []),
        "crypto_4h": data.get("validated_4h", []),
        "europe_4h": data.get("validated_europe_4h", []),
        "asia_1h": data.get("validated_asia_1h", []),
        "emerging_1h": data.get("validated_emerging_1h", []),
    }


def load_checkpoint() -> Set[str]:
    """Load completed tasks from checkpoint."""
    if not CHECKPOINT_FILE.exists():
        return set()

    try:
        with open(CHECKPOINT_FILE) as f:
            data = json.load(f)
            return set(data.get("completed", []))
    except Exception as e:
        logger.warning(f"Failed to load checkpoint: {e}")
        return set()


def save_checkpoint(completed: Set[str]):
    """Save progress checkpoint."""
    try:
        CHECKPOINT_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(CHECKPOINT_FILE, "w") as f:
            json.dump(
                {
                    "completed": list(completed),
                    "last_update": datetime.now().isoformat(),
                },
                f,
                indent=2,
            )
    except Exception as e:
        logger.warning(f"Failed to save checkpoint: {e}")


def fetch_and_store(
    symbol: str,
    interval: str,
    period: str,
    fetcher: HybridFetcher,
    store: MarketDataStore,
    dry_run: bool = False,
) -> Tuple[bool, str]:
    """
    Fetch data for a symbol and store in cache.

    Returns:
        Tuple of (success, message)
    """
    task_id = f"{symbol}_{interval}_{period}"

    try:
        if dry_run:
            logger.info(f"DRY-RUN: Would fetch {symbol} {interval} {period}")
            return True, "dry-run"

        # Check if already cached and fresh
        if store.is_data_fresh(symbol, interval):
            logger.debug(f"✓ Already cached: {symbol} {interval}")
            return True, "cached"

        # Fetch data
        df = fetcher.fetch(symbol, interval, period, use_cache=False)

        if df is None or df.empty:
            logger.warning(f"⚠️ No data: {symbol} {interval}")
            return False, "no_data"

        # Store in cache
        rows = store.store_ohlcv(symbol, interval, df)

        if rows > 0:
            logger.debug(f"✓ Stored {rows} bars: {symbol} {interval}")
            return True, f"stored_{rows}_bars"
        else:
            logger.warning(f"⚠️ No new bars: {symbol} {interval}")
            return True, "no_new_bars"

    except Exception as e:
        logger.error(f"❌ Error for {task_id}: {e}")
        return False, f"error_{type(e).__name__}"


def populate_cache(
    symbols_by_type: Dict[str, List[str]],
    fetcher: HybridFetcher,
    store: MarketDataStore,
    max_workers: int = 3,
    dry_run: bool = False,
    resume: bool = False,
    filter_symbols: Optional[List[str]] = None,
    filter_interval: Optional[str] = None,
    filter_type: Optional[str] = None,
) -> Dict[str, int]:
    """
    Populate cache with historical data.

    Args:
        symbols_by_type: Dictionary mapping symbol types to symbol lists
        fetcher: HybridFetcher instance
        store: MarketDataStore instance
        max_workers: Number of parallel workers
        dry_run: If True, only preview without fetching
        resume: If True, skip already completed tasks
        filter_symbols: Only process these symbols
        filter_interval: Only process this interval
        filter_type: Only process this symbol type

    Returns:
        Dictionary with statistics
    """
    # Load checkpoint if resuming
    completed = load_checkpoint() if resume else set()

    # Build task list
    tasks = []
    for symbol_type, symbols in symbols_by_type.items():
        # Apply type filter
        if filter_type and symbol_type != filter_type:
            continue

        config = INTERVAL_CONFIG.get(symbol_type, {})
        intervals = config.get("intervals", ["5m"])
        periods = config.get("periods", ["1d"])

        for symbol in symbols:
            # Apply symbol filter
            if filter_symbols and symbol not in filter_symbols:
                continue

            for interval, period in zip(intervals, periods):
                # Apply interval filter
                if filter_interval and interval != filter_interval:
                    continue

                task_id = f"{symbol}_{interval}_{period}"

                # Skip if already completed
                if task_id in completed:
                    logger.debug(f"⊘ Skipping completed: {task_id}")
                    continue

                tasks.append((symbol, interval, period))

    if not tasks:
        logger.warning("No tasks to process!")
        return {}

    logger.info(f"📋 Total tasks: {len(tasks)}")
    logger.info(f"👷 Workers: {max_workers}")
    logger.info(f"🔄 Resume mode: {resume}")

    # Initialize progress tracker
    progress = ProgressTracker(len(tasks))

    # Process tasks
    stats = {
        "total": len(tasks),
        "completed": 0,
        "failed": 0,
        "skipped": 0,
        "cached": 0,
        "no_data": 0,
    }

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        # Submit all tasks
        futures = {
            executor.submit(
                fetch_and_store, symbol, interval, period, fetcher, store, dry_run
            ): (symbol, interval, period)
            for symbol, interval, period in tasks
        }

        # Process results as they complete
        for future in as_completed(futures):
            symbol, interval, period = futures[future]
            task_id = f"{symbol}_{interval}_{period}"

            try:
                success, message = future.result()

                if success:
                    stats["completed"] += 1
                    progress.increment("completed")
                    completed.add(task_id)

                    if "cached" in message:
                        stats["cached"] += 1
                else:
                    stats["failed"] += 1
                    progress.increment("failed")

                    if "no_data" in message:
                        stats["no_data"] += 1

            except Exception as e:
                logger.error(f"❌ Task failed: {task_id}: {e}")
                stats["failed"] += 1
                progress.increment("failed")

            # Update progress
            progress.print_progress()

            # Save checkpoint every 10 tasks
            if (stats["completed"] + stats["failed"]) % 10 == 0:
                save_checkpoint(completed)

    # Final progress
    print()  # Newline after progress bar
    logger.info(f"✅ Completed: {stats['completed']}/{stats['total']}")
    logger.info(f"❌ Failed: {stats['failed']}")
    logger.info(f"📦 Already cached: {stats['cached']}")
    logger.info(f"⚠️  No data: {stats['no_data']}")

    # Save final checkpoint
    save_checkpoint(completed)

    return stats


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description="Populate market data cache")
    parser.add_argument("--symbols", nargs="+", help="Specific symbols to populate")
    parser.add_argument("--interval", help="Specific interval (5m, 1h, 4h, 1d)")
    parser.add_argument("--type", help="Symbol type (stock_5m, crypto_4h, etc.)")
    parser.add_argument("--crypto", action="store_true", help="Only crypto symbols")
    parser.add_argument("--stocks", action="store_true", help="Only stock symbols")
    parser.add_argument(
        "--workers", type=int, default=3, help="Number of parallel workers"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Preview without fetching"
    )
    parser.add_argument("--resume", action="store_true", help="Resume from checkpoint")
    parser.add_argument(
        "--quick", action="store_true", help="Quick test with 10 symbols"
    )
    parser.add_argument(
        "--clear-checkpoint", action="store_true", help="Clear checkpoint file"
    )

    args = parser.parse_args()

    # Clear checkpoint if requested
    if args.clear_checkpoint:
        if CHECKPOINT_FILE.exists():
            CHECKPOINT_FILE.unlink()
            logger.info("🗑️  Checkpoint cleared")
        return

    # Load configuration
    try:
        cfg = get_config()
        cache_cfg = cfg._raw.get("market_data_cache", {})

        if not cache_cfg.get("enabled", False):
            logger.error("❌ Cache is disabled in config.yaml!")
            logger.error("   Set market_data_cache.enabled: true to use cache")
            return

    except Exception as e:
        logger.error(f"Failed to load config: {e}")
        return

    # Initialize components
    logger.info("🚀 Initializing market data cache population...")

    try:
        store = MarketDataStore(db_path=cache_cfg.get("db_path"), config=cache_cfg)
        logger.info(f"✅ Cache store initialized: {store.db_path}")

        # Get cache stats before population
        stats_before = store.get_stats()
        logger.info(
            f"📊 Current cache: {stats_before.get('total_symbols', 0)} symbols, "
            f"{stats_before.get('db_size_mb', 0):.2f} MB"
        )

    except Exception as e:
        logger.error(f"Failed to initialize cache store: {e}")
        return

    try:
        fetcher = HybridFetcher(use_config=True)
        logger.info("✅ Data fetcher initialized")
    except Exception as e:
        logger.error(f"Failed to initialize fetcher: {e}")
        return

    # Load validated symbols
    symbols_by_type = load_validated_symbols()

    if not symbols_by_type:
        logger.error("No validated symbols found!")
        return

    # Apply filters
    if args.crypto:
        symbols_by_type = {k: v for k, v in symbols_by_type.items() if "crypto" in k}
    elif args.stocks:
        symbols_by_type = {
            k: v for k, v in symbols_by_type.items() if "crypto" not in k
        }

    if args.quick:
        # Limit to 10 symbols for quick test
        logger.info("🏃 Quick mode: limiting to 10 symbols")
        for key in symbols_by_type:
            symbols_by_type[key] = symbols_by_type[key][:10]

    total_symbols = sum(len(v) for v in symbols_by_type.values())
    logger.info(f"📈 Symbols to process: {total_symbols}")

    # Populate cache
    start_time = time.time()

    stats = populate_cache(
        symbols_by_type=symbols_by_type,
        fetcher=fetcher,
        store=store,
        max_workers=args.workers,
        dry_run=args.dry_run,
        resume=args.resume,
        filter_symbols=args.symbols,
        filter_interval=args.interval,
        filter_type=args.type,
    )

    elapsed = time.time() - start_time

    # Final statistics
    logger.info("\n" + "=" * 60)
    logger.info("📊 POPULATION COMPLETE")
    logger.info("=" * 60)
    logger.info(f"⏱️  Time: {elapsed/60:.1f} minutes")
    logger.info(f"✅ Completed: {stats['completed']}/{stats['total']}")
    logger.info(f"❌ Failed: {stats['failed']}")
    logger.info(f"📦 Already cached: {stats['cached']}")

    # Get final cache stats
    stats_after = store.get_stats()
    logger.info(f"\n📊 Cache size: {stats_after.get('db_size_mb', 0):.2f} MB")
    logger.info(f"📈 Total symbols: {stats_after.get('total_symbols', 0)}")

    for interval, data in stats_after.get("by_interval", {}).items():
        logger.info(
            f"  {interval:4}: {data['bars']:,} bars ({data['symbols']} symbols)"
        )

    logger.info("\n✨ Cache population complete!")


if __name__ == "__main__":
    main()
