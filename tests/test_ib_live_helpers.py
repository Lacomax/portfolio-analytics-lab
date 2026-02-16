"""
Tests for src.ib_live.helpers and src.ib_live.state_manager.

Covers pure logic and file-based functions from the IB Live V4 extracted modules.

helpers.py:
  - recalculate_equity: stocks/crypto, margin instruments, short positions, mixed
  - get_current_price: success, failure, international USD conversion
  - get_contract: cache hit, cache miss (no connector), cache miss (connector)
  - ib_symbol_to_yahoo: direct match, crypto fallback, not found
  - get_timeframe: delegation to shared utility

state_manager.py:
  - load_state: fresh start, roundtrip, corrupt JSON, partial fields
  - save_state: serialization, backup creation, backup rotation
  - log_decision: basic write, rotation on 10MB, details field
  - write_heartbeat: basic, with circuit breaker, with cooling
  - count_positions: all instrument types, mixed portfolio
  - build_snapshot: PortfolioSnapshot field mapping
  - process_close_requests: found, not found, empty file
"""

import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from src.core.types import PortfolioSnapshot, Position, Trade
from src.ib_live.helpers import (
    get_contract,
    get_current_price,
    get_timeframe,
    ib_symbol_to_yahoo,
    recalculate_equity,
)
from src.ib_live.state_manager import (
    build_snapshot,
    count_positions,
    load_state,
    log_decision,
    process_close_requests,
    save_state,
    write_heartbeat,
)
from src.ibkr.position_bridge import IBOrderState, IBPositionBridge

# =============================================================================
# Helpers — factory functions for test data
# =============================================================================


def _make_position(
    symbol: str = "AAPL",
    direction: str = "long",
    entry_price: float = 150.0,
    shares: float = 10.0,
    current_price: float = 155.0,
    multiplier: float = 1.0,
    margin_cost: float = 0.0,
    stop_loss: float = 145.0,
    target: float = 165.0,
) -> Position:
    return Position(
        symbol=symbol,
        direction=direction,
        entry_price=entry_price,
        shares=shares,
        current_price=current_price,
        multiplier=multiplier,
        margin_cost=margin_cost,
        stop_loss=stop_loss,
        target=target,
    )


def _make_bridge(
    symbol: str = "AAPL",
    direction: str = "long",
    entry_price: float = 150.0,
    shares: float = 10.0,
    current_price: float = 155.0,
    multiplier: float = 1.0,
    margin_cost: float = 0.0,
    state: str = "OPEN",
    stop_loss: float = 145.0,
    target: float = 165.0,
) -> IBPositionBridge:
    pos = _make_position(
        symbol=symbol,
        direction=direction,
        entry_price=entry_price,
        shares=shares,
        current_price=current_price,
        multiplier=multiplier,
        margin_cost=margin_cost,
        stop_loss=stop_loss,
        target=target,
    )
    orders = IBOrderState(parent_order_id=100, sl_order_id=101, state=state)
    return IBPositionBridge(position=pos, orders=orders)


def _make_trade(
    symbol: str = "AAPL",
    pnl: float = 50.0,
    pnl_pct: float = 3.3,
    exit_reason: str = "TRAILING_STOP",
) -> Trade:
    return Trade(
        symbol=symbol,
        direction="long",
        entry_price=150.0,
        exit_price=155.0,
        shares=10.0,
        pnl=pnl,
        pnl_pct=pnl_pct,
        exit_reason=exit_reason,
        entry_time=datetime(2026, 2, 10, 10, 0, 0),
        exit_time=datetime(2026, 2, 10, 14, 0, 0),
    )


# =============================================================================
# HELPERS.PY — recalculate_equity
# =============================================================================


class TestRecalculateEquity:
    """Tests for recalculate_equity (margin-aware, bug prevention #31)."""

    def test_empty_positions(self):
        """Equity = cash when no positions are open."""
        equity, eq2 = recalculate_equity(
            positions={},
            cash=10000.0,
            total_commissions=0.0,
            initial_capital=10000.0,
        )
        assert equity == 10000.0
        assert eq2 == equity

    def test_long_stock_profit(self):
        """Stock long: positions_value = shares * current_price."""
        bridge = _make_bridge(
            entry_price=150.0,
            shares=10.0,
            current_price=160.0,
        )
        # Cash was reduced by notional at entry: 10000 - 150*10 = 8500
        cash = 8500.0
        equity, _ = recalculate_equity(
            positions={"AAPL": bridge},
            cash=cash,
            total_commissions=0.0,
            initial_capital=10000.0,
        )
        # positions_value = 10 * 160 = 1600
        assert equity == pytest.approx(8500.0 + 1600.0)

    def test_long_stock_loss(self):
        """Stock long at a loss: equity < initial_capital."""
        bridge = _make_bridge(
            entry_price=150.0,
            shares=10.0,
            current_price=140.0,
        )
        cash = 8500.0  # 10000 - 1500 (entry cost)
        equity, _ = recalculate_equity(
            positions={"AAPL": bridge},
            cash=cash,
            total_commissions=0.0,
            initial_capital=10000.0,
        )
        # positions_value = 10 * 140 = 1400
        assert equity == pytest.approx(8500.0 + 1400.0)

    def test_short_stock(self):
        """Short stock: value = shares * (2*entry - current)."""
        bridge = _make_bridge(
            direction="short",
            entry_price=150.0,
            shares=10.0,
            current_price=140.0,
        )
        cash = 11500.0  # 10000 + 1500 from short sale proceeds
        equity, _ = recalculate_equity(
            positions={"AAPL": bridge},
            cash=cash,
            total_commissions=0.0,
            initial_capital=10000.0,
        )
        # short positions_value = 10 * (2*150 - 140) = 10 * 160 = 1600
        expected_val = 10.0 * (2 * 150.0 - 140.0)
        assert equity == pytest.approx(cash + expected_val)

    def test_margin_long_profit(self):
        """Margin instrument long: value = margin_deposited + PnL."""
        # CFD: entry=100, current=105, shares=5, multiplier=10, margin=50/contract
        bridge = _make_bridge(
            symbol="IBUS500-CFD",
            entry_price=100.0,
            shares=5.0,
            current_price=105.0,
            multiplier=10.0,
            margin_cost=50.0,
        )
        # Cash was reduced by margin: 10000 - (50*5) = 9750
        cash = 9750.0
        equity, _ = recalculate_equity(
            positions={"IBUS500-CFD": bridge},
            cash=cash,
            total_commissions=0.0,
            initial_capital=10000.0,
        )
        # pnl = (105-100)*5*10 = 250
        # positions_value = 50*5 + 250 = 500
        assert equity == pytest.approx(9750.0 + 500.0)

    def test_margin_long_loss(self):
        """Margin instrument long at a loss: PnL is negative."""
        bridge = _make_bridge(
            symbol="MES",
            entry_price=5000.0,
            shares=2.0,
            current_price=4950.0,
            multiplier=5.0,
            margin_cost=1500.0,
        )
        # Cash reduced by margin: 10000 - (1500*2) = 7000
        cash = 7000.0
        equity, _ = recalculate_equity(
            positions={"MES": bridge},
            cash=cash,
            total_commissions=0.0,
            initial_capital=10000.0,
        )
        # pnl = (4950-5000)*2*5 = -500
        # positions_value = 1500*2 + (-500) = 2500
        assert equity == pytest.approx(7000.0 + 2500.0)

    def test_margin_short(self):
        """Margin instrument short: PnL reverses direction."""
        bridge = _make_bridge(
            symbol="MES",
            direction="short",
            entry_price=5000.0,
            shares=1.0,
            current_price=4900.0,
            multiplier=5.0,
            margin_cost=1500.0,
        )
        cash = 8500.0  # 10000 - 1500
        equity, _ = recalculate_equity(
            positions={"MES": bridge},
            cash=cash,
            total_commissions=0.0,
            initial_capital=10000.0,
        )
        # short pnl = (5000-4900)*1*5 = 500
        # positions_value = 1500*1 + 500 = 2000
        assert equity == pytest.approx(8500.0 + 2000.0)

    def test_closed_positions_excluded(self):
        """Positions with state=CLOSED should not contribute to equity."""
        bridge = _make_bridge(
            entry_price=150.0,
            shares=10.0,
            current_price=200.0,
            state="CLOSED",
        )
        equity, _ = recalculate_equity(
            positions={"AAPL": bridge},
            cash=10000.0,
            total_commissions=0.0,
            initial_capital=10000.0,
        )
        assert equity == 10000.0

    def test_mixed_positions(self):
        """Mixed stock + margin instrument portfolio."""
        stock = _make_bridge(
            symbol="AAPL",
            entry_price=150.0,
            shares=10.0,
            current_price=155.0,
        )
        cfd = _make_bridge(
            symbol="IBUS500-CFD",
            entry_price=5000.0,
            shares=2.0,
            current_price=5050.0,
            multiplier=1.0,
            margin_cost=500.0,
        )
        cash = 7000.0  # after stock and CFD margin
        equity, _ = recalculate_equity(
            positions={"AAPL": stock, "IBUS500-CFD": cfd},
            cash=cash,
            total_commissions=0.0,
            initial_capital=10000.0,
        )
        # Stock: 10*155 = 1550
        # CFD: margin=500*2=1000, pnl=(5050-5000)*2*1=100 -> 1100
        assert equity == pytest.approx(7000.0 + 1550.0 + 1100.0)

    def test_closing_position_included_in_equity(self):
        """CLOSING positions must be counted — close order submitted but not filled.

        Bug fix: HUBS short in CLOSING state was excluded, causing equity to
        drop by full position value ($17,522) since cash wasn't returned yet.
        """
        # Short position: cash reduced by entry notional at open.
        # When CLOSING (unfilled close), cash still reflects the short.
        short_bridge = _make_bridge(
            symbol="HUBS",
            direction="short",
            entry_price=243.0,
            shares=72.0,
            current_price=243.0,
            state="CLOSING",
        )
        # Short value = shares * (2*entry - current) = 72 * 243 = 17496
        equity, _ = recalculate_equity(
            positions={"HUBS": short_bridge},
            cash=-7496.0,  # 10000 - 17496 (short entry cash impact)
            total_commissions=0.0,
            initial_capital=10000.0,
        )
        assert equity == pytest.approx(10000.0)

    def test_closed_position_excluded(self):
        """Fully CLOSED positions should not be counted."""
        closed_bridge = _make_bridge(state="CLOSED")
        equity, _ = recalculate_equity(
            positions={"AAPL": closed_bridge},
            cash=10000.0,
            total_commissions=0.0,
            initial_capital=10000.0,
        )
        assert equity == 10000.0

    def test_return_tuple_matches(self):
        """Both elements of the returned tuple should be identical."""
        equity, eq2 = recalculate_equity(
            positions={},
            cash=12345.67,
            total_commissions=50.0,
            initial_capital=10000.0,
        )
        assert equity == eq2


# =============================================================================
# HELPERS.PY — get_current_price
# =============================================================================


class TestGetCurrentPrice:
    """Tests for get_current_price with mocked price_fetcher."""

    def test_successful_price(self):
        fetcher = MagicMock()
        fetcher.get_price.return_value = 155.50
        price = get_current_price("AAPL", fetcher)
        assert price == pytest.approx(155.50)
        fetcher.get_price.assert_called_once_with("AAPL")

    def test_none_price(self):
        fetcher = MagicMock()
        fetcher.get_price.return_value = None
        price = get_current_price("AAPL", fetcher)
        assert price == 0.0

    def test_zero_price(self):
        fetcher = MagicMock()
        fetcher.get_price.return_value = 0
        price = get_current_price("AAPL", fetcher)
        assert price == 0.0

    def test_negative_price(self):
        fetcher = MagicMock()
        fetcher.get_price.return_value = -5.0
        price = get_current_price("AAPL", fetcher)
        assert price == 0.0

    def test_no_fetcher(self):
        price = get_current_price("AAPL", None)
        assert price == 0.0

    def test_fetcher_exception(self):
        fetcher = MagicMock()
        fetcher.get_price.side_effect = ConnectionError("timeout")
        price = get_current_price("AAPL", fetcher)
        assert price == 0.0

    @patch("src.ib_live.helpers.get_price_in_usd")
    def test_international_usd_conversion(self, mock_conv):
        """International stocks should be converted to USD."""
        mock_conv.return_value = 12.50
        fetcher = MagicMock()
        fetcher.get_price.return_value = 1800.0  # JPY price
        price = get_current_price("8306.T", fetcher)
        mock_conv.assert_called_once_with(1800.0, "8306.T")
        assert price == 12.50


# =============================================================================
# HELPERS.PY — get_contract (cache behavior)
# =============================================================================


class TestGetContract:
    """Tests for get_contract cache hit/miss logic."""

    def test_cache_hit(self):
        cache = {"AAPL": MagicMock(name="aapl_contract")}
        result = get_contract("AAPL", cache, connector=None)
        assert result is cache["AAPL"]

    def test_no_connector_returns_none(self):
        result = get_contract("AAPL", {}, connector=None)
        assert result is None

    @patch("src.ib_live.helpers.create_ib_contract")
    def test_cache_miss_with_connector(self, mock_create):
        mock_contract = MagicMock(name="new_contract")
        mock_create.return_value = mock_contract
        connector = MagicMock()
        cache: dict = {}
        result = get_contract("AAPL", cache, connector)
        assert result is mock_contract
        assert cache["AAPL"] is mock_contract
        mock_create.assert_called_once_with("AAPL", connector)

    @patch("src.ib_live.helpers.create_ib_contract")
    def test_cache_miss_create_fails(self, mock_create):
        mock_create.return_value = None
        connector = MagicMock()
        cache: dict = {}
        result = get_contract("BAD", cache, connector)
        assert result is None
        assert "BAD" not in cache


# =============================================================================
# HELPERS.PY — ib_symbol_to_yahoo
# =============================================================================


class TestIbSymbolToYahoo:
    """Tests for ib_symbol_to_yahoo reverse mapping."""

    @patch("src.ib_live.helpers.parse_symbol")
    def test_direct_match(self, mock_parse):
        """IB symbol matches a parsed Yahoo symbol."""
        mock_parse.side_effect = lambda s: {"symbol": s.split(".")[0]}
        validated = {"ENEL.MI": "5m", "AAPL": "5m"}
        result = ib_symbol_to_yahoo("ENEL", {}, validated)
        assert result == "ENEL.MI"

    @patch("src.ib_live.helpers.parse_symbol")
    def test_crypto_fallback(self, mock_parse):
        """IB crypto 'BTC' should map to 'BTC-USD'."""
        mock_parse.side_effect = lambda s: {"symbol": s.replace("-USD", "")}
        validated = {"AAPL": "5m", "BTC-USD": "4h"}
        # parse_symbol("AAPL") returns {"symbol": "AAPL"} -- no match
        # parse_symbol("BTC-USD") returns {"symbol": "BTC"} -- match!
        result = ib_symbol_to_yahoo("BTC", {}, validated)
        assert result == "BTC-USD"

    @patch("src.ib_live.helpers.parse_symbol")
    def test_not_found(self, mock_parse):
        mock_parse.side_effect = lambda s: {"symbol": s}
        validated = {"AAPL": "5m", "MSFT": "5m"}
        result = ib_symbol_to_yahoo("UNKNOWN", {}, validated)
        assert result is None


# =============================================================================
# HELPERS.PY — get_timeframe
# =============================================================================


class TestGetTimeframe:
    """Tests for get_timeframe delegation."""

    @patch("src.ib_live.helpers._get_timeframe_shared")
    def test_delegates_to_shared(self, mock_tf):
        mock_tf.return_value = "4h"
        result = get_timeframe("MES", {"MES": "4h"})
        mock_tf.assert_called_once_with("MES", {"MES": "4h"})
        assert result == "4h"

    @patch("src.ib_live.helpers._get_timeframe_shared")
    def test_none_symbols_becomes_empty_dict(self, mock_tf):
        mock_tf.return_value = "5m"
        get_timeframe("AAPL", None)
        mock_tf.assert_called_once_with("AAPL", {})


# =============================================================================
# STATE_MANAGER.PY — load_state
# =============================================================================


class TestLoadState:
    """Tests for load_state file deserialization."""

    def test_missing_file_returns_defaults(self, tmp_path):
        """No state file -> fresh start defaults."""
        positions: dict[str, IBPositionBridge] = {}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        result = load_state(
            tmp_path / "nonexistent.json",
            positions,
            trades,
            recently_closed,
            initial_capital=10000.0,
        )
        assert result["equity"] == 10000.0
        assert result["cash"] == 10000.0
        assert result["total_commissions"] == 0.0
        assert result["peak_equity"] == 10000.0
        assert result["consecutive_losses"] == 0
        assert len(positions) == 0
        assert len(trades) == 0

    def test_empty_json_returns_defaults(self, tmp_path):
        """Empty JSON file -> defaults."""
        state_file = tmp_path / "state.json"
        state_file.write_text("{}")
        positions: dict[str, IBPositionBridge] = {}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        result = load_state(
            state_file,
            positions,
            trades,
            recently_closed,
            initial_capital=10000.0,
        )
        assert result["equity"] == 10000.0

    def test_roundtrip(self, tmp_path):
        """Save -> load roundtrip preserves all fields."""
        state_file = tmp_path / "state.json"
        bridge = _make_bridge(
            symbol="AAPL",
            entry_price=150.0,
            shares=10.0,
            current_price=155.0,
        )
        trade = _make_trade(symbol="MSFT", pnl=75.0)
        closed_time = datetime(2026, 2, 10, 12, 0, 0)

        # Save
        save_state(
            state_file=state_file,
            portfolio_name="CARVER",
            equity=10500.0,
            cash=9000.0,
            total_commissions=25.0,
            peak_equity=10600.0,
            consecutive_losses=2,
            day_start_equity=10400.0,
            day_start_date="2026-02-10",
            positions={"AAPL": bridge},
            trades=[trade],
            recently_closed={"MSFT": closed_time},
            loss_times=[datetime(2026, 2, 10, 11, 0, 0)],
        )

        # Load
        loaded_positions: dict[str, IBPositionBridge] = {}
        loaded_trades: list[Trade] = []
        loaded_closed: dict[str, datetime] = {}
        result = load_state(
            state_file,
            loaded_positions,
            loaded_trades,
            loaded_closed,
            initial_capital=10000.0,
        )

        assert result["equity"] == pytest.approx(10500.0)
        assert result["cash"] == pytest.approx(9000.0)
        assert result["total_commissions"] == pytest.approx(25.0)
        assert result["peak_equity"] == pytest.approx(10600.0)
        assert result["consecutive_losses"] == 2
        assert result["day_start_equity"] == pytest.approx(10400.0)
        assert result["day_start_date"] == "2026-02-10"
        assert "AAPL" in loaded_positions
        assert loaded_positions["AAPL"].position.entry_price == 150.0
        assert loaded_positions["AAPL"].position.shares == 10.0
        assert len(loaded_trades) == 1
        assert loaded_trades[0].symbol == "MSFT"
        assert loaded_trades[0].pnl == pytest.approx(75.0)
        assert "MSFT" in loaded_closed

    def test_corrupt_json_returns_defaults(self, tmp_path):
        """Corrupt JSON -> defaults (no crash)."""
        state_file = tmp_path / "state.json"
        state_file.write_text("{{{bad json!!!")
        positions: dict[str, IBPositionBridge] = {}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        result = load_state(
            state_file,
            positions,
            trades,
            recently_closed,
            initial_capital=10000.0,
        )
        assert result["equity"] == 10000.0
        assert len(positions) == 0

    def test_partial_state_fills_defaults(self, tmp_path):
        """State with only equity -> other fields get defaults."""
        state_file = tmp_path / "state.json"
        state_file.write_text(json.dumps({"equity": 11000.0}))
        positions: dict[str, IBPositionBridge] = {}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        result = load_state(
            state_file,
            positions,
            trades,
            recently_closed,
            initial_capital=10000.0,
        )
        assert result["equity"] == 11000.0
        # cash defaults to equity when missing
        assert result["cash"] == 11000.0
        assert result["total_commissions"] == 0.0
        assert result["peak_equity"] == 11000.0

    def test_loss_times_restored(self, tmp_path):
        """loss_times ISO strings should be parsed back to datetimes."""
        state_file = tmp_path / "state.json"
        state_file.write_text(
            json.dumps(
                {
                    "equity": 10000.0,
                    "loss_times": ["2026-02-10T11:00:00", "2026-02-10T12:30:00"],
                }
            )
        )
        positions: dict[str, IBPositionBridge] = {}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        result = load_state(
            state_file,
            positions,
            trades,
            recently_closed,
            initial_capital=10000.0,
        )
        assert len(result["loss_times"]) == 2
        assert isinstance(result["loss_times"][0], datetime)

    def test_invalid_position_skipped(self, tmp_path):
        """A corrupt position entry is skipped, not crashing load."""
        state_file = tmp_path / "state.json"
        state_file.write_text(
            json.dumps(
                {
                    "equity": 10000.0,
                    "positions": {
                        "BAD": {"no_position_key": True},  # Missing 'position' key
                    },
                }
            )
        )
        positions: dict[str, IBPositionBridge] = {}
        trades: list[Trade] = []
        recently_closed: dict[str, datetime] = {}
        load_state(
            state_file,
            positions,
            trades,
            recently_closed,
            initial_capital=10000.0,
        )
        assert "BAD" not in positions


# =============================================================================
# STATE_MANAGER.PY — save_state
# =============================================================================


class TestSaveState:
    """Tests for save_state serialization and backups."""

    def test_creates_valid_json(self, tmp_path):
        """Saved file should be valid JSON with required keys."""
        state_file = tmp_path / "state.json"
        save_state(
            state_file=state_file,
            portfolio_name="CARVER",
            equity=10000.0,
            cash=10000.0,
            total_commissions=0.0,
            peak_equity=10000.0,
            consecutive_losses=0,
            day_start_equity=10000.0,
            day_start_date="2026-02-10",
            positions={},
            trades=[],
            recently_closed={},
        )
        data = json.loads(state_file.read_text())
        assert data["schema_version"] == 1
        assert data["version"] == "ib_live_v4"
        assert data["portfolio"] == "CARVER"
        assert data["equity"] == 10000.0
        assert "timestamp" in data
        assert isinstance(data["positions"], dict)
        assert isinstance(data["trades"], list)

    def test_creates_backup(self, tmp_path):
        """Second save should create a backup of the first."""
        state_file = tmp_path / "state.json"
        # First save
        save_state(
            state_file=state_file,
            portfolio_name="CARVER",
            equity=10000.0,
            cash=10000.0,
            total_commissions=0.0,
            peak_equity=10000.0,
            consecutive_losses=0,
            day_start_equity=10000.0,
            day_start_date="2026-02-10",
            positions={},
            trades=[],
            recently_closed={},
        )
        # Second save
        save_state(
            state_file=state_file,
            portfolio_name="CARVER",
            equity=10500.0,
            cash=9500.0,
            total_commissions=10.0,
            peak_equity=10500.0,
            consecutive_losses=0,
            day_start_equity=10000.0,
            day_start_date="2026-02-10",
            positions={},
            trades=[],
            recently_closed={},
        )
        backups = list(tmp_path.glob("ib_live_v4.*.backup"))
        assert len(backups) >= 1

    def test_trades_truncated_to_100(self, tmp_path):
        """Only last 100 trades should be serialized."""
        state_file = tmp_path / "state.json"
        many_trades = [_make_trade(symbol=f"SYM{i}") for i in range(150)]
        save_state(
            state_file=state_file,
            portfolio_name="CARVER",
            equity=10000.0,
            cash=10000.0,
            total_commissions=0.0,
            peak_equity=10000.0,
            consecutive_losses=0,
            day_start_equity=10000.0,
            day_start_date="2026-02-10",
            positions={},
            trades=many_trades,
            recently_closed={},
        )
        data = json.loads(state_file.read_text())
        assert len(data["trades"]) == 100

    def test_loss_times_serialized(self, tmp_path):
        """loss_times datetimes should serialize as ISO strings."""
        state_file = tmp_path / "state.json"
        loss_times = [datetime(2026, 2, 10, 11, 0), datetime(2026, 2, 10, 12, 30)]
        save_state(
            state_file=state_file,
            portfolio_name="CARVER",
            equity=10000.0,
            cash=10000.0,
            total_commissions=0.0,
            peak_equity=10000.0,
            consecutive_losses=0,
            day_start_equity=10000.0,
            day_start_date="2026-02-10",
            positions={},
            trades=[],
            recently_closed={},
            loss_times=loss_times,
        )
        data = json.loads(state_file.read_text())
        assert len(data["loss_times"]) == 2
        assert data["loss_times"][0] == "2026-02-10T11:00:00"

    def test_positions_serialized(self, tmp_path):
        """Open positions should round-trip through JSON."""
        state_file = tmp_path / "state.json"
        bridge = _make_bridge(symbol="MSFT", entry_price=400.0, shares=5.0)
        save_state(
            state_file=state_file,
            portfolio_name="SMART",
            equity=10000.0,
            cash=8000.0,
            total_commissions=5.0,
            peak_equity=10000.0,
            consecutive_losses=0,
            day_start_equity=10000.0,
            day_start_date="2026-02-10",
            positions={"MSFT": bridge},
            trades=[],
            recently_closed={},
        )
        data = json.loads(state_file.read_text())
        assert "MSFT" in data["positions"]
        pos_data = data["positions"]["MSFT"]["position"]
        assert pos_data["entry_price"] == 400.0
        assert pos_data["shares"] == 5.0


# =============================================================================
# STATE_MANAGER.PY — log_decision
# =============================================================================


class TestLogDecision:
    """Tests for log_decision JSONL appender."""

    def test_basic_write(self, tmp_path):
        """Writes a single decision line to JSONL file."""
        decisions_file = tmp_path / "decisions.jsonl"
        log_decision(
            decisions_file,
            portfolio_name="CARVER",
            dtype="ENTRY",
            symbol="AAPL",
            reason="Score 65, EXCELLENT",
        )
        assert decisions_file.exists()
        lines = decisions_file.read_text().strip().splitlines()
        assert len(lines) == 1
        record = json.loads(lines[0])
        assert record["type"] == "ENTRY"
        assert record["portfolio"] == "CARVER"
        assert record["symbol"] == "AAPL"
        assert "timestamp" in record

    def test_with_details(self, tmp_path):
        """Details dict should be included in the record."""
        decisions_file = tmp_path / "decisions.jsonl"
        log_decision(
            decisions_file,
            portfolio_name="CARVER",
            dtype="SKIP",
            symbol="TSLA",
            reason="Correlation block",
            details={"correlated_with": "NVDA", "coeff": 0.85},
        )
        lines = decisions_file.read_text().strip().splitlines()
        record = json.loads(lines[0])
        assert record["details"]["correlated_with"] == "NVDA"
        assert record["details"]["coeff"] == 0.85

    def test_multiple_appends(self, tmp_path):
        """Multiple calls append separate lines."""
        decisions_file = tmp_path / "decisions.jsonl"
        for i in range(5):
            log_decision(
                decisions_file,
                portfolio_name="CARVER",
                dtype="SKIP",
                symbol=f"SYM{i}",
                reason="test",
            )
        lines = decisions_file.read_text().strip().splitlines()
        assert len(lines) == 5

    def test_rotation_on_large_file(self, tmp_path):
        """File > 10MB should be rotated with .bak backup."""
        decisions_file = tmp_path / "decisions.jsonl"
        # Create a file slightly over 10MB
        decisions_file.write_text("x" * (10 * 1024 * 1024 + 100))
        log_decision(
            decisions_file,
            portfolio_name="CARVER",
            dtype="ENTRY",
            symbol="AAPL",
            reason="test",
        )
        backup = decisions_file.with_suffix(".jsonl.bak")
        assert backup.exists()


# =============================================================================
# STATE_MANAGER.PY — write_heartbeat
# =============================================================================


class TestWriteHeartbeat:
    """Tests for write_heartbeat monitoring file."""

    def test_basic_heartbeat(self, tmp_path):
        hb_file = tmp_path / "heartbeat.json"
        write_heartbeat(
            hb_file,
            portfolio_name="CARVER",
            equity=10500.0,
            positions={},
            dry_run=False,
        )
        data = json.loads(hb_file.read_text())
        assert data["portfolio"] == "CARVER"
        assert data["equity"] == 10500.0
        assert data["positions"] == 0
        assert data["dry_run"] is False
        assert data["status"] == "running"
        assert "pid" in data
        assert "timestamp" in data

    def test_with_circuit_breaker(self, tmp_path):
        hb_file = tmp_path / "heartbeat.json"
        write_heartbeat(
            hb_file,
            portfolio_name="CARVER",
            equity=9500.0,
            positions={},
            dry_run=False,
            cb_notified=True,
            cb_reason="Daily loss -2.1%",
        )
        data = json.loads(hb_file.read_text())
        assert data["circuit_breaker"] == "Daily loss -2.1%"

    def test_with_cooling(self, tmp_path):
        hb_file = tmp_path / "heartbeat.json"
        cooling_end = datetime.now() + timedelta(minutes=15)
        write_heartbeat(
            hb_file,
            portfolio_name="CARVER",
            equity=10000.0,
            positions={},
            dry_run=False,
            cooling_notified=True,
            cooling_until=cooling_end,
        )
        data = json.loads(hb_file.read_text())
        assert "cooling_minutes" in data
        assert data["cooling_minutes"] >= 14  # Allow small timing variance

    def test_no_cooling_when_not_notified(self, tmp_path):
        """cooling_until without cooling_notified should not appear."""
        hb_file = tmp_path / "heartbeat.json"
        write_heartbeat(
            hb_file,
            portfolio_name="CARVER",
            equity=10000.0,
            positions={},
            dry_run=False,
            cooling_notified=False,
            cooling_until=datetime.now() + timedelta(minutes=10),
        )
        data = json.loads(hb_file.read_text())
        assert "cooling_minutes" not in data

    def test_positions_count(self, tmp_path):
        hb_file = tmp_path / "heartbeat.json"
        bridge1 = _make_bridge(symbol="AAPL")
        bridge2 = _make_bridge(symbol="MSFT")
        positions = {"AAPL": bridge1, "MSFT": bridge2}
        write_heartbeat(
            hb_file,
            portfolio_name="CARVER",
            equity=10000.0,
            positions=positions,
            dry_run=False,
        )
        data = json.loads(hb_file.read_text())
        assert data["positions"] == 2


# =============================================================================
# STATE_MANAGER.PY — count_positions
# =============================================================================


class TestCountPositions:
    """Tests for count_positions by market type."""

    def test_empty(self):
        counts = count_positions({})
        assert all(v == 0 for v in counts.values())

    def test_us_stock(self):
        counts = count_positions({"AAPL": _make_bridge(symbol="AAPL")})
        assert counts["us_stocks"] == 1
        assert counts["stocks"] == 1
        assert counts["crypto"] == 0

    def test_crypto(self):
        counts = count_positions({"BTC-USD": _make_bridge(symbol="BTC-USD")})
        assert counts["crypto"] == 1
        assert counts["stocks"] == 0

    def test_crypto_futures(self):
        counts = count_positions({"MET-FUT": _make_bridge(symbol="MET-FUT")})
        assert counts["crypto"] == 1

    def test_futures(self):
        counts = count_positions({"MES-FUT": _make_bridge(symbol="MES-FUT")})
        assert counts["futures"] == 1
        assert counts["stocks"] == 0

    def test_forex(self):
        counts = count_positions({"EURUSD-FX": _make_bridge(symbol="EURUSD-FX")})
        assert counts["forex"] == 1

    def test_cfd(self):
        counts = count_positions(
            {
                "IBUS500-CFD": _make_bridge(symbol="IBUS500-CFD"),
            }
        )
        assert counts["cfds"] == 1

    def test_european(self):
        counts = count_positions({"ENEL.MI": _make_bridge(symbol="ENEL.MI")})
        assert counts["international"] == 1
        assert counts["stocks"] == 1

    def test_leveraged_etf(self):
        counts = count_positions(
            {"TQQQ": _make_bridge(symbol="TQQQ")},
            leveraged_etfs={"TQQQ", "SQQQ"},
        )
        assert counts["leveraged"] == 1
        assert counts["stocks"] == 1

    def test_mixed_portfolio(self):
        positions = {
            "AAPL": _make_bridge(symbol="AAPL"),
            "BTC-USD": _make_bridge(symbol="BTC-USD"),
            "MES-FUT": _make_bridge(symbol="MES-FUT"),
            "EURUSD-FX": _make_bridge(symbol="EURUSD-FX"),
            "IBUS500-CFD": _make_bridge(symbol="IBUS500-CFD"),
            "BP.L": _make_bridge(symbol="BP.L"),
        }
        counts = count_positions(positions)
        assert counts["us_stocks"] == 1
        assert counts["crypto"] == 1
        assert counts["futures"] == 1
        assert counts["forex"] == 1
        assert counts["cfds"] == 1
        assert counts["international"] == 1
        assert counts["stocks"] == 2  # US + international


# =============================================================================
# STATE_MANAGER.PY — build_snapshot
# =============================================================================


class TestBuildSnapshot:
    """Tests for build_snapshot PortfolioSnapshot construction."""

    def test_basic_snapshot(self):
        bridge = _make_bridge(symbol="AAPL")
        snap = build_snapshot(
            portfolio_name="CARVER",
            equity=10500.0,
            cash=9000.0,
            positions={"AAPL": bridge},
            trades=[_make_trade()],
            recently_closed={"MSFT": datetime(2026, 2, 10, 12, 0)},
            peak_equity=10600.0,
            day_start_equity=10400.0,
            consecutive_losses=1,
        )
        assert isinstance(snap, PortfolioSnapshot)
        assert snap.name == "CARVER"
        assert snap.equity == 10500.0
        assert snap.cash == 9000.0
        assert snap.num_positions == 1
        assert snap.peak_equity == 10600.0
        assert snap.consecutive_losses == 1
        assert snap.daily_pnl == pytest.approx(100.0)  # 10500 - 10400
        assert "AAPL" in snap.open_symbols
        assert len(snap.recent_trades) == 1
        assert "MSFT" in snap.recently_closed_symbols

    def test_empty_portfolio(self):
        snap = build_snapshot(
            portfolio_name="MAX",
            equity=10000.0,
            cash=10000.0,
            positions={},
            trades=[],
            recently_closed={},
            peak_equity=10000.0,
            day_start_equity=10000.0,
            consecutive_losses=0,
        )
        assert snap.num_positions == 0
        assert snap.num_crypto == 0
        assert snap.daily_pnl == 0.0

    def test_recent_trades_limited_to_20(self):
        """Only last 20 trades should appear in snapshot."""
        trades = [_make_trade(symbol=f"SYM{i}") for i in range(50)]
        snap = build_snapshot(
            portfolio_name="CARVER",
            equity=10000.0,
            cash=10000.0,
            positions={},
            trades=trades,
            recently_closed={},
            peak_equity=10000.0,
            day_start_equity=10000.0,
            consecutive_losses=0,
        )
        assert len(snap.recent_trades) == 20

    def test_position_counts_propagated(self):
        """count_positions results should map to snapshot fields."""
        positions = {
            "BTC-USD": _make_bridge(symbol="BTC-USD"),
            "EURUSD-FX": _make_bridge(symbol="EURUSD-FX"),
            "IBUS500-CFD": _make_bridge(symbol="IBUS500-CFD"),
        }
        snap = build_snapshot(
            portfolio_name="SMART",
            equity=10000.0,
            cash=8000.0,
            positions=positions,
            trades=[],
            recently_closed={},
            peak_equity=10000.0,
            day_start_equity=10000.0,
            consecutive_losses=0,
        )
        assert snap.num_crypto == 1
        assert snap.num_forex == 1
        assert snap.num_cfds == 1
        assert snap.num_positions == 3


# =============================================================================
# STATE_MANAGER.PY — process_close_requests
# =============================================================================


class TestProcessCloseRequests:
    """Tests for process_close_requests Telegram IPC."""

    def test_no_file(self, tmp_path):
        """No close_requests file -> no action."""
        state_file = tmp_path / "ib_live_v4.json"
        mock_exit = MagicMock(return_value=True)
        process_close_requests(state_file, {}, None, mock_exit)
        mock_exit.assert_not_called()

    def test_empty_requests(self, tmp_path):
        """Empty requests list -> no action."""
        state_file = tmp_path / "ib_live_v4.json"
        close_file = tmp_path / "ib_close_requests.json"
        close_file.write_text("[]")
        mock_exit = MagicMock(return_value=True)
        process_close_requests(state_file, {}, None, mock_exit)
        mock_exit.assert_not_called()

    def test_found_position_closed(self, tmp_path):
        """Matching symbol triggers execute_full_exit."""
        state_file = tmp_path / "ib_live_v4.json"
        close_file = tmp_path / "ib_close_requests.json"
        close_file.write_text(
            json.dumps(
                [
                    {"symbol": "AAPL", "reason": "MANUAL"},
                ]
            )
        )
        bridge = _make_bridge(symbol="AAPL", current_price=155.0)
        positions = {"AAPL": bridge}
        mock_exit = MagicMock(return_value=True)
        process_close_requests(state_file, positions, None, mock_exit)
        mock_exit.assert_called_once()
        # First arg should be the bridge, second "MANUAL_TELEGRAM", third price
        call_args = mock_exit.call_args
        assert call_args[0][0] is bridge
        assert call_args[0][1] == "MANUAL_TELEGRAM"

    def test_not_found_position(self, tmp_path):
        """Symbol not in positions -> no exit call (just warning)."""
        state_file = tmp_path / "ib_live_v4.json"
        close_file = tmp_path / "ib_close_requests.json"
        close_file.write_text(
            json.dumps(
                [
                    {"symbol": "UNKNOWN", "reason": "MANUAL"},
                ]
            )
        )
        mock_exit = MagicMock(return_value=True)
        process_close_requests(state_file, {}, None, mock_exit)
        mock_exit.assert_not_called()

    def test_file_cleared_after_processing(self, tmp_path):
        """Close requests file should be emptied after reading."""
        state_file = tmp_path / "ib_live_v4.json"
        close_file = tmp_path / "ib_close_requests.json"
        close_file.write_text(
            json.dumps(
                [
                    {"symbol": "AAPL", "reason": "MANUAL"},
                ]
            )
        )
        bridge = _make_bridge(symbol="AAPL")
        mock_exit = MagicMock(return_value=True)
        process_close_requests(
            state_file,
            {"AAPL": bridge},
            None,
            mock_exit,
        )
        # File should now be empty array
        data = json.loads(close_file.read_text())
        assert data == []

    def test_price_fetcher_used_when_available(self, tmp_path):
        """If price_fetcher is provided, its price should be used."""
        state_file = tmp_path / "ib_live_v4.json"
        close_file = tmp_path / "ib_close_requests.json"
        close_file.write_text(
            json.dumps(
                [
                    {"symbol": "AAPL", "reason": "MANUAL"},
                ]
            )
        )
        bridge = _make_bridge(symbol="AAPL", current_price=150.0)
        fetcher = MagicMock()
        fetcher.get_price.return_value = 160.0
        mock_exit = MagicMock(return_value=True)
        process_close_requests(
            state_file,
            {"AAPL": bridge},
            fetcher,
            mock_exit,
        )
        # Should use fetched price (160.0) rather than stored (150.0)
        call_args = mock_exit.call_args
        assert call_args[0][2] == pytest.approx(160.0)
