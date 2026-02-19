"""Market Regime Detection Module

Production uses MarketRegimeDetector (global SPY/VIX based) and SectorRegimeDetector
(per-symbol sector proxies). The per-symbol streaming RegimeDetector was archived
on 2026-02-05 as it was not used in production.
"""

from .market_regime import (
    CombinedRegimeState,
    MarketRegimeDetector,
    MarketRegimeState,
    SectorRegimeDetector,
    TrendRegime,
    VolatilityRegime,
)
from .sector_ranking import (
    SECTOR_CATEGORY_MAP,
    SECTOR_ETFS,
    SectorMomentumRanker,
    get_sector_ranker,
)
