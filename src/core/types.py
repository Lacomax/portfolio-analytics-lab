"""
Unified Position, Trade, and PortfolioSnapshot dataclasses.

Superset of all fields used across production (paper_trader_v3.py) and
21 backtest files. Supports both time-based (production) and bar-based
(backtest) indexing via Optional fields.

Design decisions:
    - All optional fields have sensible defaults so backtests only set
      what they need (e.g. a minimal backtest ignores mae/mfe).
    - entry_time and entry_bar are both Optional: production sets entry_time,
      backtests set entry_bar (or both for parametric).
    - Methods (get_pnl, update_mae_mfe) are pure and work regardless of
      which optional fields are populated.
"""

import functools
from dataclasses import dataclass, field, fields
from datetime import datetime
from enum import Enum
from typing import Any, NotRequired, TypedDict


def _parse_datetime(value: object) -> datetime | None:
    """Parse datetime from string or return as-is if already datetime.

    Pure function (no I/O, no logging). Returns None on failure.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except (ValueError, TypeError):
        return None


# Fields that should be parsed as datetime in from_dict()
_POSITION_DATETIME_FIELDS = {"entry_time", "last_reset_time"}
_TRADE_DATETIME_FIELDS = {"entry_time", "exit_time"}


class SignalDict(TypedDict):
    """In-flight trading signal shape as it flows through the pipeline.

    Built by the scanner's ``_fetch_and_score_signals``, then consumed by
    ``entry_filters`` and ``entry_pipeline``. Required keys are present
    *after* ``validate_signal()`` passes (scanner.py:650) — before that
    point the dict is partially built, but that transient phase is private
    to the scanner.

    **Required fields** are the ones that must exist before any entry
    filter or entry pipeline function is called. **NotRequired fields**
    are optional enrichments (price from current quote, scanner-local
    caching fields, forex-only signal_price, etc.).

    **Not included by design**:
      - Scanner workspace fields (``_df``, ``_cache_time``): these leak
        pandas into the type layer and are only read inside the scanner.
        Callers that set them do so via dict subscript on a superset type.

    Replacement of ``dict[str, Any]`` parameter annotations in
    ``src/core/entry_filters.py`` — each key's type is now visible to
    type-checkers, eliminating the need for ``Any`` in signal signatures.
    """

    # Required after scanner's TradingSignal -> dict build (line 633 in scanner.py)
    symbol: str
    score: float
    direction: str  # "STRONG_LONG" / "LONG" / "NEUTRAL" / "SHORT" / "STRONG_SHORT"
    entry_quality: str  # "EXCELLENT" / "GOOD" / "FAIR" / "POOR"
    entry_price: float  # Price at which the signal was generated
    stop_loss: float
    target: float
    risk_reward: float
    # Required after the scanner's ER + ATR augmentation (lines 645-647)
    efficiency_ratio: float
    atr: float
    # Optional — populated only if get_current_price() returned a quote
    price: NotRequired[float]
    # Optional — scanner may set for forex symbols
    signal_price: NotRequired[float]
    # Optional — set by entry_pipeline during sizing
    shares: NotRequired[float]
    # Optional — set by the TradingSignal when known, absent otherwise
    confidence: NotRequired[float]
    volatility_regime: NotRequired[str]  # "HIGH" / "NORMAL" / "LOW"
    timestamp: NotRequired[datetime | str | None]


class ExitReason(str, Enum):  # noqa: UP042
    """Canonical exit reason strings used across production and backtests."""

    STOP_LOSS = "STOP_LOSS"
    TRAILING_STOP = "TRAILING_STOP"
    TARGET = "TARGET"
    TIME_EXIT = "TIME_EXIT"
    PARTIAL_PROFIT = "PARTIAL_PROFIT"
    EOD_CLOSE = "EOD_CLOSE"
    SIGNAL_EXIT = "SIGNAL_EXIT"
    MANUAL = "MANUAL"
    # Overnight holding strategy exits (2026-01-31)
    FRIDAY_CLOSE = "FRIDAY_CLOSE"  # Close stocks on Friday (weekend gap risk)
    PROTECTIVE_CLOSE = "PROTECTIVE_CLOSE"  # Close losing+volatile or flat positions


@dataclass
class ExitDecision:
    """Result of evaluate_exit(): whether to exit, at what price, and why."""

    should_exit: bool
    exit_reason: str | None = None
    exit_price: float | None = None
    # For partial exits (SMART A1)
    is_partial: bool = False
    partial_shares: float = 0.0


@dataclass
class Position:
    """
    Open position - unified across production and backtests.

    Core fields (required):
        symbol, direction, entry_price, shares, stop_loss, target

    Time indexing (at least one should be set):
        entry_time  - datetime (production, some backtests)
        entry_bar   - int (most backtests)

    All other fields are optional with sensible defaults.
    """

    # --- Core (required) ---
    symbol: str
    direction: str  # 'long' or 'short'
    entry_price: float
    shares: float
    stop_loss: float
    target: float

    # --- Time indexing (at least one) ---
    entry_time: datetime | None = None
    entry_bar: int | None = None

    # --- Commission ---
    entry_commission: float = 0.0

    # --- Volatility ---
    atr: float = 0.0

    # --- Price tracking ---
    current_price: float = 0.0
    highest_price: float = 0.0
    lowest_price: float = 0.0

    # --- Trailing stop ---
    trailing_stop: float | None = None
    at_breakeven: bool = False

    # --- Signal info ---
    signal_quality: str = ""
    signal_score: float = 0.0
    signal_price: float = 0.0  # Price at signal generation (before live update)

    # --- SMART portfolio (A1, A3) ---
    partial_exit_done: bool = False
    entry_volume_ratio: float = 1.0
    original_shares: float = 0.0
    # NOTE: initial_shares removed as field (was always == original_shares).
    # Now a property alias. Constructor still accepts initial_shares= kwarg
    # via _patch_position_init() wrapper for backward compatibility.

    # --- MAE/MFE tracking (Ralph Vince) ---
    mae: float = 0.0  # Maximum Adverse Excursion (%)
    mfe: float = 0.0  # Maximum Favorable Excursion (%)

    # --- Signal-aware trailing (HYBRID/SMART/CARVER) ---
    trailing_resets: int = 0  # V1: reset count
    trailing_holds: int = 0  # V2: hold count
    last_reset_time: datetime | None = None  # production
    last_reset_bar: int = -999  # backtests

    # --- Backtest metadata ---
    portfolio: str = ""  # portfolio name (used by multi-portfolio backtests)
    is_crypto: bool = False  # pre-classified asset type
    region: str = ""  # regional classification

    # --- Futures metadata ---
    contract_month: str = ""  # CME contract month (e.g. "202603" for Mar 2026)
    multiplier: float = 1.0  # Contract multiplier (e.g. 0.1 MET-FUT, 5.0 MES, 1.0 stocks/crypto)
    margin_cost: float = 0.0  # Per-contract margin (CFD/futures; 0 = use notional)

    # --- Signal component analysis (for score optimizer backtest) ---
    components: dict[str, float] | None = None  # Individual component scores

    # --- IB execution data (dual tracking: paper + IB fill details) ---
    ib_execution: dict[str, Any] | None = None  # IB fill data for TCA comparison

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Position":
        """Create Position from dict, filtering unknown fields and parsing datetimes.

        Handles JSON deserialization gracefully:
        - Unknown keys are silently dropped (forward compatibility)
        - Datetime strings are parsed via fromisoformat()
        - Missing optional fields use dataclass defaults
        """
        valid_fields = {f.name for f in fields(cls)}
        filtered = {}
        for k, v in data.items():
            if k not in valid_fields:
                continue
            if k in _POSITION_DATETIME_FIELDS:
                filtered[k] = _parse_datetime(v)
            else:
                filtered[k] = v
        return cls(**filtered)  # type: ignore[arg-type]

    @property
    def initial_shares(self) -> float:
        """Deprecated alias for original_shares (kept for backward compatibility)."""
        return self.original_shares

    @initial_shares.setter
    def initial_shares(self, value: float) -> None:
        self.original_shares = value

    def __post_init__(self) -> None:
        """Initialize derived fields after dataclass creation."""
        import math

        # NaN guard (Bug Prevention #11): IEEE 754 NaN comparisons return False
        if math.isnan(self.entry_price):
            msg = f"NaN entry_price for {self.symbol}"
            raise ValueError(msg)
        if math.isnan(self.shares):
            msg = f"NaN shares for {self.symbol}"
            raise ValueError(msg)

        if self.lowest_price <= 0 or math.isnan(self.lowest_price):
            self.lowest_price = self.entry_price
        if self.highest_price <= 0 or math.isnan(self.highest_price):
            self.highest_price = self.entry_price
        if self.current_price <= 0 or math.isnan(self.current_price):
            self.current_price = self.entry_price
        if self.original_shares <= 0 and self.shares > 0:
            self.original_shares = self.shares

    def update_mae_mfe(self, current_price: float) -> None:
        """Update MAE/MFE based on current price movement.

        MAE: Maximum Adverse Excursion - worst drawdown during trade (negative %)
        MFE: Maximum Favorable Excursion - best unrealized P&L during trade (positive %)
        """
        if self.entry_price <= 0:
            return

        if self.direction == "long":
            current_pct = (current_price - self.entry_price) / self.entry_price * 100
        else:
            current_pct = (self.entry_price - current_price) / self.entry_price * 100

        self.mfe = max(self.mfe, current_pct)
        self.mae = min(self.mae, current_pct)

    def get_pnl(self, price: float) -> float:
        """Calculate P&L for given price (multiplier-aware for futures)."""
        if self.direction == "long":
            return (price - self.entry_price) * self.shares * self.multiplier
        return (self.entry_price - price) * self.shares * self.multiplier

    def get_pnl_pct(self, price: float) -> float:
        """Calculate P&L percentage for given price (price-based, not margin-aware).

        For margin-aware ROI on invested capital, use :meth:`get_roi_pct`.
        """
        if self.entry_price <= 0:
            return 0.0
        if self.direction == "long":
            return ((price - self.entry_price) / self.entry_price) * 100
        return ((self.entry_price - price) / self.entry_price) * 100

    def get_roi_pct(self, price: float) -> float:
        """Calculate return on invested capital (margin-aware).

        For standard instruments (margin_cost == 0), returns same as
        :meth:`get_pnl_pct`.  For margin instruments (futures/CFDs),
        returns P&L as percentage of margin deposited, which reflects
        actual leverage.  E.g. 1% price move on 5% margin = 20% ROI.
        """
        if self.margin_cost > 0 and self.shares > 0:
            total_margin = self.margin_cost * self.shares
            if total_margin <= 0:
                return 0.0
            pnl = self.get_pnl(price)
            return (pnl / total_margin) * 100
        return self.get_pnl_pct(price)

    def update_price_tracking(self, price: float) -> None:
        """Update current, highest, lowest prices and MAE/MFE."""
        self.current_price = price
        self.highest_price = max(self.highest_price, price)
        self.lowest_price = min(self.lowest_price, price)
        self.update_mae_mfe(price)


# Patch Position.__init__ to accept initial_shares= kwarg for backward
# compatibility (backtests/unified_engine.py passes it as a constructor arg).
# Routes it to original_shares so the property alias works.
_position_original_init = Position.__init__


@functools.wraps(_position_original_init)
def _position_patched_init(
    self: Position, *args: Any, initial_shares: float = 0.0, **kwargs: Any
) -> None:
    _position_original_init(self, *args, **kwargs)
    if initial_shares > 0 and self.original_shares <= 0:
        self.original_shares = initial_shares


Position.__init__ = _position_patched_init  # type: ignore[method-assign]


@dataclass
class Trade:
    """
    Closed trade record - unified across production and backtests.

    Core fields (required):
        symbol, direction, entry_price, exit_price, shares, pnl, pnl_pct, exit_reason

    All other fields are optional.
    """

    # --- Core (required) ---
    symbol: str
    direction: str
    entry_price: float
    exit_price: float
    shares: float
    pnl: float
    pnl_pct: float
    exit_reason: str

    # --- Time indexing ---
    entry_time: datetime | None = None
    exit_time: datetime | None = None
    bars_held: int = 0  # bar-based duration (backtests)

    # --- Commission ---
    entry_commission: float = 0.0
    exit_commission: float = 0.0

    # --- Signal info ---
    signal_quality: str = ""
    signal_score: float = 0.0
    signal_price: float = 0.0  # Price at signal generation (for slippage analysis)

    # --- MAE/MFE tracking ---
    mae: float = 0.0
    mfe: float = 0.0

    # --- Stop/Target levels (captured at exit time) ---
    stop_loss: float = 0.0
    target: float = 0.0

    # --- Backtest metadata ---
    portfolio: str = ""
    is_crypto: bool = False
    region: str = ""

    # --- Futures metadata ---
    contract_month: str = ""  # CME contract month (e.g. "202603" for Mar 2026)
    multiplier: float = 1.0  # Contract multiplier (preserved from Position for P&L verification)

    # --- Partial exit tracking (FIX: combine for accurate WR) ---
    is_partial: bool = False  # True if this is a partial exit (not final)
    position_id: str = ""  # Links partial + final exits for same position

    # --- Signal component analysis (for score optimizer backtest) ---
    components: dict[str, float] | None = None  # Individual component scores

    # --- IB execution data (dual tracking: paper + IB fill details) ---
    ib_execution: dict[str, Any] | None = None  # IB fill data for TCA comparison

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Trade":
        """Create Trade from dict, filtering unknown fields and parsing datetimes.

        Handles JSON deserialization gracefully:
        - Unknown keys are silently dropped (forward compatibility)
        - Datetime strings are parsed via fromisoformat()
        - Missing optional fields use dataclass defaults
        """
        valid_fields = {f.name for f in fields(cls)}
        filtered = {}
        for k, v in data.items():
            if k not in valid_fields:
                continue
            if k in _TRADE_DATETIME_FIELDS:
                filtered[k] = _parse_datetime(v)
            else:
                filtered[k] = v
        return cls(**filtered)  # type: ignore[arg-type]

    def to_dict(self) -> dict[str, Any]:
        """Serialize Trade to a JSON-safe dict.

        Datetime fields are converted to ISO format strings.
        """
        d: dict[str, Any] = {}
        for f in fields(self):
            val = getattr(self, f.name)
            if isinstance(val, datetime):
                d[f.name] = val.isoformat()
            elif val is None and f.name in _TRADE_DATETIME_FIELDS:
                d[f.name] = None
            else:
                d[f.name] = val
        return d


@dataclass
class PortfolioSnapshot:
    """
    Lightweight portfolio state for passing to pure functions.

    Instead of passing the full Portfolio object (which has I/O methods),
    entry filters and sizing functions receive this snapshot.
    """

    name: str
    equity: float
    cash: float
    num_positions: int
    num_crypto: int = 0
    num_stocks: int = 0
    num_us_stocks: int = 0
    num_international: int = 0
    num_leveraged: int = 0
    num_futures: int = 0
    num_forex: int = 0
    num_cfds: int = 0
    open_symbols: list[str] = field(default_factory=list)
    open_positions: list["Position"] = field(default_factory=list)  # For daily limit
    recent_trades: list["Trade"] = field(default_factory=list)  # For Kelly calc
    recently_closed_symbols: dict[str, datetime] = field(
        default_factory=dict
    )  # symbol -> close_time
    peak_equity: float = 0.0
    daily_pnl: float = 0.0
    weekly_pnl: float = 0.0
    consecutive_losses: int = 0
    last_loss_time: datetime | None = None
