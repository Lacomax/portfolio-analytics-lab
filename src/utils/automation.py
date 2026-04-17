"""
Automation Features Module (F1, F2)

F1: Adaptive ATR Multiplier - Adjusts trailing stop based on recent volatility
F2: Config Hot-Reload - Watches config.yaml for changes and reloads without restart
"""

import hashlib
import logging
import threading
from pathlib import Path

import pandas as pd
import yfinance as yf

from src.utils.timeout import run_with_timeout

logger = logging.getLogger(__name__)


# =============================================================================
# F1: ADAPTIVE ATR MULTIPLIER
# =============================================================================


def get_adaptive_atr_multiplier(
    symbol: str,
    base_multiplier: float,
    recent_window: int = 5,
    historical_window: int = 20,
    high_vol_ratio: float = 1.5,
    high_vol_adjustment: float = 1.3,
    low_vol_ratio: float = 0.7,
    low_vol_adjustment: float = 0.85,
) -> float:
    """
    Adjust ATR multiplier based on recent volatility (F1 feature).

    Compares recent volatility to historical volatility.
    - If recent volatility is significantly higher, widen the stop to avoid premature exits.
    - If recent volatility is lower, tighten the stop to lock in more profits.

    All thresholds are configurable via config.yaml exit.trailing_stop.adaptive.

    Args:
        symbol: The trading symbol
        base_multiplier: The base ATR multiplier from config
        recent_window: Days for recent volatility (default: 5)
        historical_window: Days for historical volatility (default: 20)
        high_vol_ratio: Ratio above which we widen stop (default: 1.5)
        high_vol_adjustment: Multiplier for widening (default: 1.3)
        low_vol_ratio: Ratio below which we tighten stop (default: 0.7)
        low_vol_adjustment: Multiplier for tightening (default: 0.85)

    Returns:
        Adjusted ATR multiplier
    """
    try:
        # NOTE: Direct yf.download() call -- bypasses HybridFetcher rate limiter/cache.
        # Acceptable here as this is a one-off CLI utility, not used in daemon loops.
        # F025: wrap in run_with_timeout so a slow/unreachable Yahoo does not
        # block the caller indefinitely (RequestTimeout default in yfinance
        # is None).
        data = run_with_timeout(
            lambda: yf.download(symbol, period="1mo", progress=False),
            timeout=30.0,
            label=f"automation.adaptive_atr {symbol}",
        )
        if data is None or data.empty or len(data) < historical_window:
            return base_multiplier

        # Handle MultiIndex columns if present
        if hasattr(data.columns, "nlevels") and data.columns.nlevels > 1:
            data.columns = data.columns.droplevel(1)

        # Calculate recent vs historical volatility
        close_col = "close" if "close" in data.columns else "Close"
        pct_change = data[close_col].pct_change().dropna()
        if len(pct_change) < historical_window:
            return base_multiplier

        recent_vol = pct_change.iloc[-recent_window:].std()
        hist_vol = pct_change.iloc[-historical_window:].std()

        if hist_vol == 0 or pd.isna(hist_vol) or pd.isna(recent_vol):
            return base_multiplier

        vol_ratio = recent_vol / hist_vol

        # If recent volatility is higher, widen the stop
        if vol_ratio > high_vol_ratio:
            adjusted = base_multiplier * high_vol_adjustment
            logger.info(
                f"{symbol}: High vol ({vol_ratio:.2f}x) - widening stop to {adjusted:.2f}x ATR"
            )
            return adjusted
        if vol_ratio < low_vol_ratio:
            adjusted = base_multiplier * low_vol_adjustment
            logger.info(
                f"{symbol}: Low vol ({vol_ratio:.2f}x) - tightening stop to {adjusted:.2f}x ATR"
            )
            return adjusted

        return base_multiplier

    except Exception as e:
        logger.debug(f"Error calculating adaptive ATR for {symbol}: {e}")
        return base_multiplier


# =============================================================================
# F2: CONFIG HOT-RELOAD
# =============================================================================


class ConfigWatcher:
    """
    Watch config.yaml for changes and reload without restart (F2 feature).

    Usage:
        watcher = ConfigWatcher()

        # In main loop (check every ~5 minutes):
        if watcher.check_and_reload():
            # Config was reloaded, update local references if needed
            pass
    """

    def __init__(self, config_path: str = "config.yaml"):
        self.config_path = Path(config_path)
        self._last_hash = self._get_hash()
        # MEDIUM-5 FIX (2026-01-20): Add thread lock for multi-threaded environments
        self._lock = threading.Lock()
        logger.info(f"ConfigWatcher initialized for {self.config_path}")

    def _get_hash(self) -> str:
        """Calculate MD5 hash of config file."""
        if self.config_path.exists():
            try:
                return hashlib.md5(self.config_path.read_bytes()).hexdigest()  # noqa: S324
            except Exception as e:
                logger.debug(f"Error hashing config file: {e}")
        return ""

    def check_and_reload(self) -> bool:
        """
        Check if config changed and reload.

        Returns:
            True if config was reloaded, False otherwise

        Note: Thread-safe via internal lock (MEDIUM-5 FIX 2026-01-20)
        """
        with self._lock:
            current_hash = self._get_hash()
            if current_hash and current_hash != self._last_hash:
                self._last_hash = current_hash
                self._reload_config()
                return True
            return False

    def _reload_config(self) -> None:
        """Reload configuration from disk."""
        try:
            from src.config import get_config

            # Force reload
            cfg = get_config(reload=True)
            logger.info("Configuration reloaded from config.yaml")

            # Log key values for verification
            logger.info(f"  - max_positions: {cfg.positions.max_total}")
            logger.info(f"  - breakeven_pct: {cfg.exit.breakeven_pct}")
            logger.info(f"  - trailing_stop.stock: {cfg.exit.trailing_stop.stock}")

        except Exception as e:
            logger.error(f"Failed to reload config: {e}")
