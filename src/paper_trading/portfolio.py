"""
Portfolio - Mutable State Container for Paper Trading
=====================================================

Manages a single portfolio with positions, trades, equity tracking,
drawdown calculation, and serialization to/from JSON.

Uses src.core.types.Position and src.core.types.Trade directly.
No inline dataclasses - all types come from core.

Extracted from paper_trader_v4.py (Phase 1 of Task #14).

Created: 2026-02-07
"""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING, Any

from src.core.asset_class import AssetClass
from src.core.constants import SECTOR_MAP
from src.core.symbol_registry import (
    ASIAN_SYMBOLS,
    EMERGING_SYMBOLS,
    EUROPEAN_SYMBOLS,
)
from src.core.types import PortfolioSnapshot, Position, Trade

if TYPE_CHECKING:
    from collections.abc import Set as AbstractSet
    from datetime import datetime

    from src.core.trading_config import TradingConfig

# =============================================================================
# ENUMS
# =============================================================================


class SignalQuality(Enum):
    """Signal quality levels for type-safe comparisons."""

    EXCELLENT = "EXCELLENT"
    GOOD = "GOOD"
    FAIR = "FAIR"
    POOR = "POOR"
    UNKNOWN = ""

    @classmethod
    def from_string(cls, value: str) -> SignalQuality:
        """Convert string to SignalQuality, defaulting to UNKNOWN."""
        try:
            return cls(value.upper() if value else "")
        except ValueError:
            return cls.UNKNOWN


# =============================================================================
# PORTFOLIO CLASS (uses core Position/Trade types)
# =============================================================================


class Portfolio:
    """Manages a single portfolio with positions and trades.

    Uses src.core.types.Position and src.core.types.Trade directly.
    No inline dataclasses - all types come from core.

    Args:
        name: Portfolio name (e.g., "CONSERVATIVE", "CARVER")
        initial_capital: Starting capital for this portfolio
        leveraged_etfs: Optional set of leveraged ETF symbols from config.
            If None, is_leveraged_etf() uses its built-in default set.
            In production, pass set(config.leveraged_etfs) for accuracy.
    """

    def __init__(
        self,
        name: str,
        initial_capital: float = 10000.0,
        leveraged_etfs: AbstractSet[str] | None = None,
    ):
        if initial_capital <= 0:
            raise ValueError(f"Initial capital must be positive, got {initial_capital}")
        self.name = name
        self.initial_capital = initial_capital
        self.cash = initial_capital
        self.positions: dict[str, Position] = {}
        self.trades: list[Trade] = []
        self.peak_equity = initial_capital
        self.total_commissions = 0.0
        self.recently_closed: dict[str, datetime] = {}
        # Cooling period after consecutive losses (B2 risk management)
        self.consecutive_losses: int = 0
        self.cooling_until: datetime | None = None
        # Time-windowed loss tracking: only losses within window count
        self.loss_times: list[datetime] = []
        # B4: Daily loss limit tracking. Empty date is a sentinel that forces
        # the first scan to reset day_start_equity to the real equity at that
        # moment, avoiding a "10000 vs current" trap when state is loaded with
        # a non-initial equity.
        self.day_start_equity: float = initial_capital
        self.day_start_date: str = ""
        # Leveraged ETF set (from config or default)
        self._leveraged_etfs = leveraged_etfs

    def get_equity(self) -> float:
        """Calculate total equity including position P&L (margin-aware).

        For margin instruments (futures/CFDs with margin_cost > 0):
          value = locked_margin + unrealized_P&L
        For stocks/crypto (margin_cost == 0):
          value = shares * current_price * multiplier (notional)
        """
        positions_value = 0.0
        for p in self.positions.values():
            if p.margin_cost > 0:
                # Margin instrument: locked margin + P&L
                d_sign = 1 if p.direction == "long" else -1
                pnl = p.shares * (p.current_price - p.entry_price) * p.multiplier * d_sign
                positions_value += p.margin_cost * p.shares + pnl
            elif p.direction == "long":
                positions_value += p.shares * p.current_price * p.multiplier
            else:
                positions_value += p.shares * (2 * p.entry_price - p.current_price) * p.multiplier
        return self.cash + positions_value

    def update_peak_equity(self) -> None:
        """Ratchet peak_equity upward if current equity exceeds it.

        Call this before get_drawdown() wherever the old mutation side-effect
        was expected (e.g., in the main trading loop, before serialization).
        """
        equity = self.get_equity()
        self.peak_equity = max(self.peak_equity, equity)

    def get_realized_equity(self) -> float:
        """Calculate equity from closed trades only (no unrealized P&L).

        realized_equity = initial_capital + sum(gross_pnl - fees) for all closed trades.
        Ignores open position fluctuations entirely.
        """
        return self.initial_capital + sum(
            t.pnl - t.entry_commission - t.exit_commission for t in self.trades
        )

    def get_drawdown(self) -> float:
        """Calculate realized drawdown percentage from initial_capital.

        Uses closed-trade P&L only — ignores unrealized gains/losses from
        open positions.  Returns 0.0 when realized equity >= initial capital
        (no negative drawdown).

        This prevents the "peak equity ratchet trap" where a big unrealized
        gain raises peak_equity, and a partial reversion triggers halt even
        though the portfolio is still profitable overall.
        """
        if self.initial_capital <= 0:
            return 0.0
        realized = self.get_realized_equity()
        dd = ((self.initial_capital - realized) / self.initial_capital) * 100
        return max(0.0, dd)

    def count_by_type(self) -> dict[str, int]:
        """Count positions by market type using core classifiers."""
        counts = {
            "stock": 0,
            "crypto": 0,
            "leveraged": 0,
            "us_stock": 0,
            "international": 0,
            "futures": 0,
            "forex": 0,
            "cfds": 0,
        }
        for symbol in self.positions:
            asset_class = AssetClass.for_symbol(symbol)
            if asset_class.is_crypto_like:
                counts["crypto"] += 1
            elif asset_class == AssetClass.FUTURES:
                counts["futures"] += 1
            elif asset_class == AssetClass.FOREX:
                counts["forex"] += 1
            elif asset_class == AssetClass.CFD_INDEX:
                counts["cfds"] += 1
            elif asset_class == AssetClass.LEVERAGED_ETF:
                counts["leveraged"] += 1
            elif (
                symbol in EUROPEAN_SYMBOLS
                or symbol in ASIAN_SYMBOLS
                or symbol in EMERGING_SYMBOLS
                or any(symbol.endswith(ext) for ext in [".BA", ".SN", ".JO", ".AX"])
            ):
                counts["international"] += 1
                counts["stock"] += 1
            else:
                counts["us_stock"] += 1
                counts["stock"] += 1
        return counts

    def get_sector_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for symbol in self.positions:
            sector = SECTOR_MAP.get(symbol, "other")
            counts[sector] = counts.get(sector, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        """Convert to dict - IDENTICAL JSON schema as v3 for compatibility."""
        self.update_peak_equity()
        equity = self.get_equity()
        total_pnl = equity - self.initial_capital
        # Exclude partial exits from win/loss count to avoid inflating win rate
        full_trades = [t for t in self.trades if not getattr(t, "is_partial", False)]
        wins = sum(1 for t in full_trades if t.pnl >= 0)

        return {
            "name": self.name,
            "initial_capital": self.initial_capital,
            "equity": equity,
            "cash": self.cash,
            "total_pnl": total_pnl,
            "pnl_pct": (total_pnl / self.initial_capital) * 100 if self.initial_capital else 0,
            "total_trades": len(self.trades),
            "wins": wins,
            "losses": len(full_trades) - wins,
            "win_rate": (wins / len(full_trades) * 100) if full_trades else 0,
            "max_drawdown": self.get_drawdown(),
            "total_commissions": self.total_commissions,
            "open_positions": len(self.positions),
            "consecutive_losses": self.consecutive_losses,
            "cooling_until": self.cooling_until.isoformat() if self.cooling_until else None,
            "loss_times": [dt.isoformat() for dt in self.loss_times],
            "peak_equity": self.peak_equity,
            "day_start_equity": self.day_start_equity,
            "day_start_date": self.day_start_date,
            "position_details": [
                {
                    "symbol": p.symbol,
                    "direction": p.direction,
                    "entry_price": p.entry_price,
                    "current_price": p.current_price,
                    "shares": p.shares,
                    "pnl": p.get_pnl(p.current_price) - p.entry_commission,
                    "pnl_pct": p.get_pnl_pct(p.current_price),
                    "stop_loss": p.stop_loss,
                    "trailing_stop": p.trailing_stop,
                    "target": p.target,
                    "entry_time": p.entry_time.isoformat() if p.entry_time else None,
                    "entry_commission": p.entry_commission,
                    "at_breakeven": p.at_breakeven,
                    "signal_quality": p.signal_quality,
                    "signal_score": p.signal_score,
                    "signal_price": p.signal_price,
                    "atr": p.atr,
                    "highest_price": p.highest_price,
                    "lowest_price": p.lowest_price,
                    "partial_exit_done": p.partial_exit_done,
                    "entry_volume_ratio": p.entry_volume_ratio,
                    "original_shares": p.original_shares,
                    "mae": p.mae,
                    "mfe": p.mfe,
                    "trailing_resets": p.trailing_resets,
                    "trailing_holds": p.trailing_holds,
                    "last_reset_time": p.last_reset_time.isoformat() if p.last_reset_time else None,
                    "multiplier": p.multiplier,
                    "contract_month": p.contract_month,
                    "margin_cost": p.margin_cost,
                    "ib_execution": p.ib_execution,
                }
                for p in self.positions.values()
            ],
            "trades_history": [
                {
                    "symbol": t.symbol,
                    "direction": t.direction,
                    "entry_price": t.entry_price,
                    "exit_price": t.exit_price,
                    "shares": t.shares,
                    "pnl": t.pnl,
                    "pnl_pct": t.pnl_pct,
                    "exit_reason": t.exit_reason,
                    "entry_time": t.entry_time.isoformat() if t.entry_time else None,
                    "exit_time": t.exit_time.isoformat() if t.exit_time else None,
                    "signal_quality": t.signal_quality,
                    "signal_score": t.signal_score,
                    "signal_price": t.signal_price,
                    "entry_commission": t.entry_commission,
                    "exit_commission": t.exit_commission,
                    "mae": t.mae,
                    "mfe": t.mfe,
                    "is_partial": t.is_partial,
                    "position_id": t.position_id,
                    "multiplier": t.multiplier,
                    "contract_month": t.contract_month,
                    "ib_execution": t.ib_execution,
                }
                for t in self.trades
            ],
            "recently_closed": {
                symbol: dt.isoformat() for symbol, dt in self.recently_closed.items()
            },
        }

    def to_snapshot(self, _config: TradingConfig) -> PortfolioSnapshot:
        """Create a PortfolioSnapshot for passing to core entry filter functions."""
        counts = self.count_by_type()
        return PortfolioSnapshot(
            name=self.name,
            equity=self.get_equity(),
            cash=self.cash,
            num_positions=len(self.positions),
            num_crypto=counts.get("crypto", 0),
            num_stocks=counts.get("stock", 0),
            num_us_stocks=counts.get("us_stock", 0),
            num_international=counts.get("international", 0),
            num_leveraged=counts.get("leveraged", 0),
            num_futures=counts.get("futures", 0),
            num_forex=counts.get("forex", 0),
            num_cfds=counts.get("cfds", 0),
            open_symbols=list(self.positions.keys()),
            open_positions=list(self.positions.values()),
            recent_trades=list(self.trades),
            recently_closed_symbols=dict(self.recently_closed.items()),
            peak_equity=self.peak_equity,
            consecutive_losses=self.consecutive_losses,
        )
