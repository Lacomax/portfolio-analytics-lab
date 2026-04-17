#!/usr/bin/env python3
"""
Sector Momentum Ranking

Ranks sectors by momentum to prioritize symbols in hot sectors.
Integrates with the existing sector_mapping.py for symbol-to-sector lookups.

Usage:
    from src.regime.sector_ranking import get_sector_ranker

    ranker = get_sector_ranker()
    ranking = ranker.get_sector_ranking()  # [(sector, momentum_score), ...]
    signals = ranker.prioritize_signals(signals)  # Sort by sector momentum
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd
import yfinance as yf

from src.regime.sector_mapping import get_sector
from src.utils.timeout import run_with_timeout

logger = logging.getLogger(__name__)

# Sector ETF proxies for momentum calculation
# These are the main tradeable proxies for each broad sector category
SECTOR_ETFS: dict[str, str] = {
    "Technology": "XLK",
    "Semiconductors": "SOXX",
    "Financials": "XLF",
    "Healthcare": "XLV",
    "Energy": "XLE",
    "Consumer": "XLY",
    "Industrials": "XLI",
    "Materials": "XLB",
    "Utilities": "XLU",
    "Real Estate": "XLRE",
    "Communication": "XLC",
    "Crypto": "BITO",
    "Gold Miners": "GDX",
    "Biotech": "XBI",
    "Small Cap": "IWM",
    "Emerging Markets": "EEM",
    "Europe Financials": "EUFN",
    "Asia Tech": "KWEB",
    "Japan": "EWJ",
}

# Map internal sector names to broader categories for momentum ranking
# This bridges sector_mapping.py sectors to SECTOR_ETFS
SECTOR_CATEGORY_MAP: dict[str, str] = {
    # US Stocks
    "quantum": "Semiconductors",
    "semiconductors": "Semiconductors",
    "gold_miners": "Gold Miners",
    "biotech": "Biotech",
    "small_cap": "Small Cap",
    "natural_gas": "Energy",
    "fintech": "Financials",
    "space": "Small Cap",
    "crypto_stocks": "Crypto",
    # Crypto
    "crypto_layer1": "Crypto",
    "crypto_defi": "Crypto",
    "crypto_meme": "Crypto",
    "crypto_legacy": "Crypto",
    # European
    "eu_banking": "Europe Financials",
    "eu_defense_aerospace": "Industrials",
    "eu_mining": "Materials",
    "eu_telecom": "Communication",
    "eu_energy": "Energy",
    # Asian
    "asia_banking": "Financials",
    "asia_tech": "Asia Tech",
    "asia_conglomerate": "Japan",
    "asia_telecom": "Japan",
    "asia_auto_ev": "Consumer",
    "asia_industrial": "Japan",
    "asia_delivery": "Asia Tech",
    # Emerging
    "emerging_mining": "Emerging Markets",
}


class SectorMomentumRanker:
    """Ranks sectors by momentum for trade prioritization."""

    def __init__(self, lookback_days: int = 20):
        """
        Initialize the sector momentum ranker.

        Args:
            lookback_days: Number of days to calculate momentum over (default 20)
        """
        self.lookback_days = lookback_days
        self._cache: dict[str, float] = {}
        self._cache_time: datetime | None = None
        self._cache_ttl = timedelta(hours=1)

    def get_sector_momentum(self) -> dict[str, float]:
        """
        Get momentum score for each sector.

        Returns:
            Dict mapping sector name to momentum score (weighted % change)
        """
        # Check cache
        if self._cache_time and datetime.now(tz=UTC) - self._cache_time < self._cache_ttl:
            return self._cache.copy()

        momentum: dict[str, float] = {}

        # Batch download all sector ETFs in one call for efficiency
        all_etfs = list(SECTOR_ETFS.values())

        try:
            batch_data = run_with_timeout(
                lambda: yf.download(all_etfs, period="1mo", progress=False, group_by="ticker"),
                timeout=45.0,
                label="sector ETF batch download",
            )
            batch_ok = batch_data is not None and not batch_data.empty
        except Exception as e:
            logger.warning(f"Batch sector download failed, falling back to sequential: {e}")
            batch_ok = False
            batch_data = None

        for sector, etf in SECTOR_ETFS.items():
            try:
                # Extract per-ETF data from batch or fall back to individual download
                if batch_ok and batch_data is not None and len(all_etfs) > 1:
                    try:
                        etf_data = batch_data[etf]
                    except (KeyError, TypeError):
                        etf_data = None
                elif batch_ok and len(all_etfs) == 1:
                    etf_data = batch_data
                else:
                    etf_data = None

                if etf_data is None or etf_data.empty:
                    # Sequential fallback for missing ETFs
                    etf_data = run_with_timeout(
                        lambda e=etf: yf.download(e, period="1mo", progress=False),
                        timeout=30.0,
                        label=f"sector ETF {etf}",
                    )

                if etf_data is None or etf_data.empty:
                    logger.warning(f"No data returned for sector ETF {etf}")
                    momentum[sector] = 0.0
                    continue

                # Handle MultiIndex columns from yfinance
                if hasattr(etf_data.columns, "nlevels") and etf_data.columns.nlevels > 1:
                    close_raw = etf_data["Close"]
                    close: pd.Series = (
                        pd.Series(close_raw.iloc[:, 0])
                        if isinstance(close_raw, pd.DataFrame)
                        else pd.Series(close_raw)
                    )
                else:
                    close = pd.Series(etf_data["Close"])

                if len(close) < 5:
                    logger.warning(f"Insufficient data for {etf}: {len(close)} rows")
                    momentum[sector] = 0.0
                    continue

                # Calculate momentum as weighted % change over different periods
                current_price = float(close.iloc[-1])
                # F020: NaN last close (stale data) would poison every pct_*d
                # calculation below and produce momentum[sector] = NaN, which
                # then sorts arbitrarily in sector_rank. Skip cleanly.
                if pd.isna(current_price) or current_price <= 0:
                    logger.warning("Invalid current_price for %s: %s", etf, current_price)
                    momentum[sector] = 0.0
                    continue

                # 5-day change (weight: 50%)
                pct_5d = 0.0
                if len(close) >= 5:
                    price_5d = float(close.iloc[-5])
                    if price_5d > 0:
                        pct_5d = ((current_price / price_5d) - 1) * 100

                # 10-day change (weight: 30%)
                pct_10d = 0.0
                if len(close) >= 10:
                    price_10d = float(close.iloc[-10])
                    if price_10d > 0:
                        pct_10d = ((current_price / price_10d) - 1) * 100

                # 20-day change (weight: 20%)
                pct_20d = 0.0
                if len(close) >= 20:
                    price_20d = float(close.iloc[-20])
                    if price_20d > 0:
                        pct_20d = ((current_price / price_20d) - 1) * 100

                # Weighted momentum score
                momentum[sector] = pct_5d * 0.5 + pct_10d * 0.3 + pct_20d * 0.2
                logger.debug(
                    f"{sector} ({etf}): 5d={pct_5d:.2f}%, 10d={pct_10d:.2f}%, 20d={pct_20d:.2f}%, score={momentum[sector]:.2f}"
                )

            except Exception as e:
                logger.warning(f"Failed to get momentum for {sector} ({etf}): {e}")
                momentum[sector] = 0.0

        self._cache = momentum.copy()
        self._cache_time = datetime.now(tz=UTC)
        return momentum

    def get_sector_ranking(self) -> list[tuple[str, float]]:
        """
        Get sectors ranked by momentum (hottest first).

        Returns:
            List of (sector_name, momentum_score) tuples, sorted descending
        """
        momentum = self.get_sector_momentum()
        return sorted(momentum.items(), key=lambda x: x[1], reverse=True)

    def get_symbol_sector_category(self, symbol: str) -> str | None:
        """
        Get the broad sector category for a symbol.

        Args:
            symbol: Stock/crypto symbol

        Returns:
            Sector category name or None if not mapped
        """
        # Get the detailed sector from sector_mapping.py
        detailed_sector = get_sector(symbol)
        if detailed_sector is None:
            return None

        # Map to broad category
        return SECTOR_CATEGORY_MAP.get(detailed_sector)

    def get_sector_rank(self, symbol: str) -> int:
        """
        Get the rank of a symbol's sector (1 = hottest).

        Args:
            symbol: Stock/crypto symbol

        Returns:
            Sector rank (1-based), or 999 for unknown sectors
        """
        category = self.get_symbol_sector_category(symbol)
        if not category:
            return 999  # Unknown sector, low priority

        ranking = self.get_sector_ranking()
        for i, (sector, _) in enumerate(ranking, 1):
            if sector == category:
                return i
        return 999

    def filter_by_hot_sectors(self, symbols: list[str], top_n: int = 5) -> list[str]:
        """
        Filter symbols to only include those in top N sectors.

        Args:
            symbols: List of symbols to filter
            top_n: Number of top sectors to include (default 5)

        Returns:
            Filtered list of symbols in hot sectors
        """
        ranking = self.get_sector_ranking()
        hot_sectors = {sector for sector, _ in ranking[:top_n]}

        return [sym for sym in symbols if self.get_symbol_sector_category(sym) in hot_sectors]

    def prioritize_signals(self, signals: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """
        Sort signals by sector momentum (hot sectors first).

        This allows the paper trader to process signals from the hottest
        sectors first, improving the odds of taking high-momentum trades.

        Args:
            signals: List of signal dicts (must have 'symbol' key)

        Returns:
            Sorted list of signals with '_sector_rank' added
        """
        for signal in signals:
            symbol = signal.get("symbol", "")
            signal["_sector_rank"] = self.get_sector_rank(symbol)
            signal["_sector_category"] = self.get_symbol_sector_category(symbol) or "Unknown"

        return sorted(signals, key=lambda x: x.get("_sector_rank", 999))

    def clear_cache(self) -> None:
        """Clear the momentum cache to force refresh on next call."""
        self._cache = {}
        self._cache_time = None
        logger.info("Sector momentum cache cleared")


# Module-level singleton instance
_ranker: SectorMomentumRanker | None = None


def get_sector_ranker(lookback_days: int = 20) -> SectorMomentumRanker:
    """
    Get the singleton SectorMomentumRanker instance.

    Recreates the instance if the requested lookback_days differs from
    the cached ranker's value.

    Args:
        lookback_days: Lookback period for momentum calculation

    Returns:
        SectorMomentumRanker instance
    """
    global _ranker
    if _ranker is None or _ranker.lookback_days != lookback_days:
        _ranker = SectorMomentumRanker(lookback_days=lookback_days)
    return _ranker


def print_sector_ranking() -> None:
    """Print current sector ranking for debugging."""
    ranker = get_sector_ranker()
    ranking = ranker.get_sector_ranking()

    print("\n" + "=" * 60)
    print("SECTOR MOMENTUM RANKING")
    print("=" * 60)
    print(f"{'Rank':<6}{'Sector':<25}{'Momentum Score':<15}")
    print("-" * 60)

    for i, (sector, score) in enumerate(ranking, 1):
        trend = "UP" if score > 1 else ("DOWN" if score < -1 else "FLAT")
        print(f"{i:<6}{sector:<25}{score:>+8.2f}%  ({trend})")

    print("=" * 60)
    print(f"Updated: {datetime.now(tz=UTC).strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)


if __name__ == "__main__":
    # Run standalone for testing
    logging.basicConfig(level=logging.INFO)
    print_sector_ranking()

    # Test symbol lookups
    test_symbols = ["IONQ", "BTC-USD", "NVDA", "BA.L", "VALE", "UNKNOWN"]
    print("\nTest symbol sector lookups:")
    ranker = get_sector_ranker()
    for symbol in test_symbols:
        category = ranker.get_symbol_sector_category(symbol)
        rank = ranker.get_sector_rank(symbol)
        print(f"  {symbol}: category={category}, rank={rank}")
