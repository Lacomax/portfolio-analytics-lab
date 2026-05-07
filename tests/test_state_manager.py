"""
Tests for src.paper_trading.state_manager - State Persistence Layer.

Covers:
  - StateManager.load_state: valid state, missing file, corrupt JSON
  - StateManager.save_state: save and reload roundtrip, retry on failure
  - StateManager._load_positions: valid, missing fields, invalid values
  - StateManager._load_trades: valid, missing datetime, missing symbol
  - StateManager._migrate_state: v1 to v2 migration
  - StateManager._rotate_decisions_file: rotation trigger, backup creation
  - StateManager.write_heartbeat: heartbeat file creation
  - StateManager._validate_portfolio_integrity: negative cash, equity mismatch
  - StateManager helper methods: parse_datetime, safe_float
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest

from src.core.types import Position, Trade
from src.paper_trading.portfolio import Portfolio
from src.paper_trading.state_manager import StateManager

# =============================================================================
# Fixtures
# =============================================================================


@pytest.fixture
def state_paths(tmp_path: Path) -> dict[str, Path]:
    """Create temporary paths for all state files."""
    return {
        "state_file": tmp_path / "state.json",
        "decisions_file": tmp_path / "decisions.jsonl",
        "signals_file": tmp_path / "signals.json",
    }


@pytest.fixture
def sm(state_paths: dict[str, Path]) -> StateManager:
    """Create a StateManager with temporary file paths."""
    return StateManager(
        state_file=state_paths["state_file"],
        decisions_file=state_paths["decisions_file"],
        signals_file=state_paths["signals_file"],
    )


@pytest.fixture
def portfolios() -> dict[str, Portfolio]:
    """Create a set of test portfolios."""
    return {
        "conservative": Portfolio("CONSERVATIVE", initial_capital=10000.0),
        "carver": Portfolio("CARVER", initial_capital=10000.0),
    }


@pytest.fixture
def sample_state() -> dict:
    """A valid V4 state dict for testing."""
    return {
        "schema_version": 2,
        "version": "v4",
        "timestamp": datetime.now().isoformat(),
        "portfolios": {
            "conservative": {
                "name": "CONSERVATIVE",
                "initial_capital": 10000.0,
                "cash": 8500.0,
                "peak_equity": 10200.0,
                "total_commissions": 5.50,
                "consecutive_losses": 1,
                "cooling_until": None,
                "day_start_equity": 10000.0,
                "day_start_date": "2026-02-07",
                "position_details": [
                    {
                        "symbol": "AAPL",
                        "direction": "long",
                        "entry_price": 150.0,
                        "shares": 10.0,
                        "entry_time": "2026-02-07T10:30:00",
                        "stop_loss": 145.0,
                        "target": 160.0,
                        "atr": 2.5,
                        "current_price": 152.0,
                        "highest_price": 153.0,
                        "lowest_price": 149.0,
                        "trailing_stop": 147.0,
                        "at_breakeven": False,
                        "signal_quality": "GOOD",
                        "signal_score": 55.0,
                    }
                ],
                "trades_history": [
                    {
                        "symbol": "MSFT",
                        "direction": "long",
                        "entry_price": 300.0,
                        "exit_price": 310.0,
                        "shares": 5.0,
                        "entry_time": "2026-02-06T09:30:00",
                        "exit_time": "2026-02-06T15:45:00",
                        "pnl": 50.0,
                        "pnl_pct": 3.33,
                        "exit_reason": "TARGET",
                        "signal_quality": "EXCELLENT",
                        "signal_score": 65.0,
                    }
                ],
                "recently_closed": {
                    "MSFT": "2026-02-06T15:45:00",
                },
            },
            "carver": {
                "name": "CARVER",
                "initial_capital": 10000.0,
                "cash": 10000.0,
                "peak_equity": 10000.0,
                "total_commissions": 0.0,
                "consecutive_losses": 0,
                "cooling_until": None,
                "day_start_equity": 10000.0,
                "day_start_date": "2026-02-07",
                "position_details": [],
                "trades_history": [],
                "recently_closed": {},
            },
        },
        "metadata": {
            "scan_count": 42,
            "current_regime": "BULL",
            "crypto_regime": "SIDEWAYS",
            "current_vix": 18.5,
        },
    }


# =============================================================================
# Helper methods
# =============================================================================


class TestParseHelpers:
    def test_parse_datetime_valid_iso(self):
        result = StateManager.parse_datetime("2026-02-07T10:30:00")
        assert isinstance(result, datetime)
        assert result.year == 2026
        assert result.month == 2
        assert result.hour == 10

    def test_parse_datetime_none(self):
        assert StateManager.parse_datetime(None) is None

    def test_parse_datetime_already_datetime(self):
        dt = datetime(2026, 1, 1)
        assert StateManager.parse_datetime(dt) is dt

    def test_parse_datetime_invalid_string(self):
        assert StateManager.parse_datetime("not-a-date") is None

    def test_safe_float_valid(self):
        assert StateManager.safe_float(42.5) == 42.5
        assert StateManager.safe_float("99.9") == 99.9
        assert StateManager.safe_float(0) == 0.0

    def test_safe_float_none(self):
        assert StateManager.safe_float(None) == 0.0
        assert StateManager.safe_float(None, default=5.0) == 5.0

    def test_safe_float_invalid(self):
        assert StateManager.safe_float("abc") == 0.0
        assert StateManager.safe_float("abc", default=-1.0) == -1.0


# =============================================================================
# load_state
# =============================================================================


class TestLoadState:
    def test_load_valid_state(
        self, sm: StateManager, portfolios: dict, sample_state: dict, state_paths: dict
    ):
        """Load a complete valid state file."""
        state_paths["state_file"].write_text(json.dumps(sample_state), encoding="utf-8")

        metadata = sm.load_state(portfolios, initial_capital=10000.0)

        # Check metadata
        assert metadata["scan_count"] == 42
        assert metadata["current_regime"] == "BULL"
        assert metadata["crypto_regime"] == "SIDEWAYS"
        assert metadata["current_vix"] == 18.5

        # Check CON portfolio loaded
        con = portfolios["conservative"]
        assert con.cash == 8500.0
        assert con.peak_equity == 10200.0
        assert con.total_commissions == 5.50
        assert con.consecutive_losses == 1

        # Check position loaded
        assert "AAPL" in con.positions
        pos = con.positions["AAPL"]
        assert pos.entry_price == 150.0
        assert pos.shares == 10.0
        assert pos.stop_loss == 145.0
        assert pos.trailing_stop == 147.0

        # Check trade loaded
        assert len(con.trades) == 1
        assert con.trades[0].symbol == "MSFT"
        assert con.trades[0].pnl == 50.0

        # Check recently closed
        assert "MSFT" in con.recently_closed

    def test_load_missing_file_returns_defaults(self, sm: StateManager, portfolios: dict):
        """Missing state file returns default metadata."""
        metadata = sm.load_state(portfolios, initial_capital=10000.0)

        assert metadata["scan_count"] == 0
        assert metadata["current_regime"] == "UNKNOWN"
        assert metadata["current_vix"] == 0.0

        # Portfolios should remain at initial values
        assert portfolios["conservative"].cash == 10000.0
        assert len(portfolios["conservative"].positions) == 0

    def test_load_corrupt_json_returns_defaults(
        self, sm: StateManager, portfolios: dict, state_paths: dict
    ):
        """Corrupt JSON file triggers fresh start."""
        state_paths["state_file"].write_text("{bad json", encoding="utf-8")

        metadata = sm.load_state(portfolios, initial_capital=10000.0)

        assert metadata["scan_count"] == 0
        assert portfolios["conservative"].cash == 10000.0

    def test_load_empty_portfolios_section(
        self, sm: StateManager, portfolios: dict, state_paths: dict
    ):
        """State with empty portfolios section does not crash."""
        state = {"schema_version": 2, "portfolios": {}, "metadata": {}}
        state_paths["state_file"].write_text(json.dumps(state), encoding="utf-8")

        metadata = sm.load_state(portfolios, initial_capital=10000.0)
        assert metadata["scan_count"] == 0

    def test_load_unknown_portfolio_key_ignored(
        self, sm: StateManager, portfolios: dict, state_paths: dict
    ):
        """Portfolio key not in our portfolios dict is ignored."""
        state = {
            "schema_version": 2,
            "portfolios": {
                "unknown_portfolio": {"cash": 5000.0},
            },
            "metadata": {},
        }
        state_paths["state_file"].write_text(json.dumps(state), encoding="utf-8")

        # Should not crash
        sm.load_state(portfolios, initial_capital=10000.0)
        assert portfolios["conservative"].cash == 10000.0


# =============================================================================
# _load_positions
# =============================================================================


class TestLoadPositions:
    def test_valid_position(self, sm: StateManager):
        """Load a valid position."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        positions_data = [
            {
                "symbol": "AAPL",
                "direction": "long",
                "entry_price": 150.0,
                "shares": 10.0,
                "entry_time": "2026-02-07T10:30:00",
                "stop_loss": 145.0,
                "target": 160.0,
            }
        ]
        sm._load_positions(portfolio, positions_data)

        assert "AAPL" in portfolio.positions
        pos = portfolio.positions["AAPL"]
        assert pos.entry_price == 150.0
        assert pos.shares == 10.0

    def test_missing_required_field_skipped(self, sm: StateManager):
        """Position missing required fields is skipped."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        positions_data = [
            {
                "symbol": "AAPL",
                # Missing: direction, entry_price, shares, entry_time
            }
        ]
        sm._load_positions(portfolio, positions_data)
        assert len(portfolio.positions) == 0

    def test_invalid_price_skipped(self, sm: StateManager):
        """Position with zero/negative price is skipped."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        positions_data = [
            {
                "symbol": "AAPL",
                "direction": "long",
                "entry_price": 0.0,
                "shares": 10.0,
                "entry_time": "2026-02-07T10:30:00",
            }
        ]
        sm._load_positions(portfolio, positions_data)
        assert len(portfolio.positions) == 0

    def test_invalid_direction_skipped(self, sm: StateManager):
        """Position with invalid direction is skipped."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        positions_data = [
            {
                "symbol": "AAPL",
                "direction": "sideways",
                "entry_price": 150.0,
                "shares": 10.0,
                "entry_time": "2026-02-07T10:30:00",
            }
        ]
        sm._load_positions(portfolio, positions_data)
        assert len(portfolio.positions) == 0

    def test_invalid_entry_time_skipped(self, sm: StateManager):
        """Position with unparseable entry_time is skipped."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        positions_data = [
            {
                "symbol": "AAPL",
                "direction": "long",
                "entry_price": 150.0,
                "shares": 10.0,
                "entry_time": "not-a-date",
            }
        ]
        sm._load_positions(portfolio, positions_data)
        assert len(portfolio.positions) == 0

    def test_not_a_list_handled(self, sm: StateManager):
        """Non-list positions data is handled gracefully."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        sm._load_positions(portfolio, "invalid")
        assert len(portfolio.positions) == 0

    def test_non_dict_entry_skipped(self, sm: StateManager):
        """Non-dict items in positions list are skipped."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        sm._load_positions(portfolio, ["not a dict", 42, None])
        assert len(portfolio.positions) == 0

    def test_optional_fields_defaults(self, sm: StateManager):
        """Optional fields get defaults when missing."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        positions_data = [
            {
                "symbol": "BTC-USD",
                "direction": "long",
                "entry_price": 50000.0,
                "shares": 0.5,
                "entry_time": "2026-02-07T10:30:00",
                "stop_loss": 48000.0,
                "target": 55000.0,
            }
        ]
        sm._load_positions(portfolio, positions_data)
        pos = portfolio.positions["BTC-USD"]
        assert pos.atr == 0.0
        assert pos.signal_quality == ""
        assert pos.partial_exit_done is False

    def test_trailing_stop_falls_back_to_stop_loss(self, sm: StateManager):
        """When trailing_stop is None, falls back to stop_loss."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        positions_data = [
            {
                "symbol": "AAPL",
                "direction": "long",
                "entry_price": 150.0,
                "shares": 10.0,
                "entry_time": "2026-02-07T10:30:00",
                "stop_loss": 145.0,
                "target": 160.0,
                "trailing_stop": None,
            }
        ]
        sm._load_positions(portfolio, positions_data)
        pos = portfolio.positions["AAPL"]
        assert pos.trailing_stop == 145.0  # Falls back to stop_loss

    def test_multiple_positions_loaded(self, sm: StateManager):
        """Multiple valid positions all load successfully."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        positions_data = [
            {
                "symbol": "AAPL",
                "direction": "long",
                "entry_price": 150.0,
                "shares": 10.0,
                "entry_time": "2026-02-07T10:00:00",
                "stop_loss": 145.0,
                "target": 160.0,
            },
            {
                "symbol": "BTC-USD",
                "direction": "long",
                "entry_price": 50000.0,
                "shares": 0.1,
                "entry_time": "2026-02-07T11:00:00",
                "stop_loss": 48000.0,
                "target": 55000.0,
            },
        ]
        sm._load_positions(portfolio, positions_data)
        assert len(portfolio.positions) == 2


# =============================================================================
# _load_trades
# =============================================================================


class TestLoadTrades:
    def test_valid_trade(self, sm: StateManager):
        """Load a valid trade."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        trades_data = [
            {
                "symbol": "MSFT",
                "direction": "long",
                "entry_price": 300.0,
                "exit_price": 310.0,
                "shares": 5.0,
                "entry_time": "2026-02-06T09:30:00",
                "exit_time": "2026-02-06T15:45:00",
                "pnl": 50.0,
                "pnl_pct": 3.33,
                "exit_reason": "TARGET",
            }
        ]
        sm._load_trades(portfolio, trades_data)
        assert len(portfolio.trades) == 1
        assert portfolio.trades[0].pnl == 50.0

    def test_missing_entry_time_skipped(self, sm: StateManager):
        """Trade with invalid entry_time is skipped."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        trades_data = [
            {
                "symbol": "AAPL",
                "direction": "long",
                "entry_price": 150.0,
                "exit_price": 155.0,
                "shares": 10.0,
                "entry_time": "invalid",
                "exit_time": "2026-02-07T15:00:00",
                "pnl": 50.0,
            }
        ]
        sm._load_trades(portfolio, trades_data)
        assert len(portfolio.trades) == 0

    def test_missing_exit_time_skipped(self, sm: StateManager):
        """Trade with invalid exit_time is skipped."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        trades_data = [
            {
                "symbol": "AAPL",
                "direction": "long",
                "entry_price": 150.0,
                "exit_price": 155.0,
                "shares": 10.0,
                "entry_time": "2026-02-07T10:00:00",
                "exit_time": "",
                "pnl": 50.0,
            }
        ]
        sm._load_trades(portfolio, trades_data)
        assert len(portfolio.trades) == 0

    def test_not_a_list_handled(self, sm: StateManager):
        """Non-list trades data returns silently."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        sm._load_trades(portfolio, "invalid")
        assert len(portfolio.trades) == 0

    def test_missing_key_skipped(self, sm: StateManager):
        """Trade missing required key (symbol) is skipped."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        trades_data = [
            {
                # Missing 'symbol'
                "direction": "long",
                "entry_price": 150.0,
                "exit_price": 155.0,
                "shares": 10.0,
                "entry_time": "2026-02-07T10:00:00",
                "exit_time": "2026-02-07T15:00:00",
                "pnl": 50.0,
            }
        ]
        sm._load_trades(portfolio, trades_data)
        assert len(portfolio.trades) == 0

    def test_optional_trade_fields_defaults(self, sm: StateManager):
        """Optional trade fields get defaults when missing from source data."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        trades_data = [
            {
                "symbol": "AAPL",
                "direction": "long",
                "entry_price": 150.0,
                "exit_price": 155.0,
                "shares": 10.0,
                "entry_time": "2026-02-07T10:00:00",
                "exit_time": "2026-02-07T15:00:00",
                "pnl": 50.0,
                "pnl_pct": 3.33,
                "exit_reason": "TARGET",
                # entry_commission, is_partial, signal_quality all missing
                # Trade.from_dict uses dataclass defaults for these
            }
        ]
        sm._load_trades(portfolio, trades_data)
        trade = portfolio.trades[0]
        assert trade.exit_reason == "TARGET"
        assert trade.pnl_pct == 3.33
        assert trade.entry_commission == 0.0
        assert trade.is_partial is False
        assert trade.signal_quality == ""

    def test_missing_required_trade_fields_skipped(self, sm: StateManager):
        """Trade missing required fields (pnl_pct, exit_reason) is skipped."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        trades_data = [
            {
                "symbol": "AAPL",
                "direction": "long",
                "entry_price": 150.0,
                "exit_price": 155.0,
                "shares": 10.0,
                "entry_time": "2026-02-07T10:00:00",
                "exit_time": "2026-02-07T15:00:00",
                "pnl": 50.0,
                # Missing pnl_pct and exit_reason (required fields)
            }
        ]
        sm._load_trades(portfolio, trades_data)
        assert len(portfolio.trades) == 0  # Skipped due to missing required fields


# =============================================================================
# _migrate_state
# =============================================================================


class TestMigrateState:
    def test_v1_to_v2_adds_max_portfolio_stub(self, sm: StateManager):
        """v1->v2 migration ensures 'max' key awareness in portfolios."""
        state_v1 = {
            "schema_version": 1,
            "portfolios": {
                "conservative": {"cash": 10000},
                "carver": {"cash": 10000},
            },
        }
        result = sm._migrate_state(state_v1, from_version=1)
        assert result["schema_version"] == 2

    def test_already_v2_no_change(self, sm: StateManager):
        """State already at v2 is returned unchanged."""
        state_v2 = {
            "schema_version": 2,
            "portfolios": {
                "conservative": {"cash": 10000},
                "max": {"cash": 10000},
            },
        }
        result = sm._migrate_state(state_v2, from_version=2)
        # Still v2
        assert result["schema_version"] == 2


# =============================================================================
# save_state / _save_state_internal
# =============================================================================


class TestSaveState:
    def test_save_and_reload_roundtrip(self, sm: StateManager, portfolios: dict, state_paths: dict):
        """Save state, then load it back and verify data integrity."""
        # Add a position to conservative
        portfolios["conservative"].positions["AAPL"] = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10.0,
            stop_loss=145.0,
            target=160.0,
            entry_time=datetime(2026, 2, 7, 10, 30),
            current_price=152.0,
        )
        portfolios["conservative"].cash = 8500.0

        result = sm.save_state(
            portfolios=portfolios,
            scan_count=10,
            current_regime="BULL",
            crypto_regime="SIDEWAYS",
            current_vix=18.5,
            last_scan_time=datetime.now(),
        )
        assert result is True
        assert state_paths["state_file"].exists()

        # Reload into fresh portfolios
        fresh_portfolios = {
            "conservative": Portfolio("CONSERVATIVE", initial_capital=10000.0),
            "carver": Portfolio("CARVER", initial_capital=10000.0),
        }
        metadata = sm.load_state(fresh_portfolios, initial_capital=10000.0)

        assert metadata["scan_count"] == 10
        assert metadata["current_regime"] == "BULL"
        assert fresh_portfolios["conservative"].cash == 8500.0
        assert "AAPL" in fresh_portfolios["conservative"].positions

    def test_save_creates_backup(self, sm: StateManager, portfolios: dict, state_paths: dict):
        """Saving creates a backup of the previous state file."""
        # Create initial state
        state_paths["state_file"].write_text("{}", encoding="utf-8")

        sm.save_state(
            portfolios=portfolios,
            scan_count=1,
            current_regime="SIDEWAYS",
            crypto_regime="UNKNOWN",
            current_vix=20.0,
            last_scan_time=datetime.now(),
        )

        # Check that backup was created
        backups = list(state_paths["state_file"].parent.glob("*.backup"))
        assert len(backups) >= 1

    def test_save_returns_false_on_failure(self, sm: StateManager, portfolios: dict):
        """Save returns False when all retries fail."""
        with patch.object(sm, "_save_state_internal", side_effect=OSError("Disk full")):
            result = sm.save_state(
                portfolios=portfolios,
                scan_count=1,
                current_regime="SIDEWAYS",
                crypto_regime="UNKNOWN",
                current_vix=20.0,
                last_scan_time=datetime.now(),
                max_retries=2,
            )
        assert result is False

    def test_save_retries_on_os_error(self, sm: StateManager, portfolios: dict, state_paths: dict):
        """Save retries on OSError before succeeding."""
        call_count = 0
        original_save = sm._save_state_internal

        def flaky_save(**kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise OSError("Temporary failure")
            return original_save(**kwargs)

        with patch.object(sm, "_save_state_internal", side_effect=flaky_save):
            result = sm.save_state(
                portfolios=portfolios,
                scan_count=1,
                current_regime="SIDEWAYS",
                crypto_regime="UNKNOWN",
                current_vix=20.0,
                last_scan_time=datetime.now(),
                max_retries=3,
            )
        assert result is True
        assert call_count == 2

    def test_save_also_writes_to_statestore_shadow(
        self,
        sm: StateManager,
        portfolios: dict,
        state_paths: dict,
        tmp_path: Path,
        monkeypatch,
    ):
        """Task #9 C1: save writes both the legacy file AND a StateStore shadow.

        Legacy file remains the authoritative source for readers; StateStore
        is a parallel shadow that C2-C4 will flip readers over to.
        """
        from src.persistence import store as store_mod
        from src.persistence.store import StateStore

        monkeypatch.setattr(store_mod, "_DEFAULT_ROOT", tmp_path / "state")
        # State manager captures the store at import time — rebuild after patch
        monkeypatch.setattr("src.paper_trading.state_manager._PORTFOLIO_STORE", StateStore())

        portfolios["conservative"].cash = 7777.0
        sm.save_state(
            portfolios=portfolios,
            scan_count=3,
            current_regime="BULL",
            crypto_regime="UNKNOWN",
            current_vix=17.0,
            last_scan_time=datetime.now(),
        )

        # Legacy primary write
        assert state_paths["state_file"].exists()
        legacy = json.loads(state_paths["state_file"].read_text(encoding="utf-8"))
        assert legacy["portfolios"]["conservative"]["cash"] == 7777.0

        # StateStore shadow write
        shadow = StateStore().read("portfolio", "v4", schema_version=1)
        assert shadow is not None
        assert shadow["portfolios"]["conservative"]["cash"] == 7777.0
        assert shadow["metadata"]["scan_count"] == 3


# =============================================================================
# _validate_portfolio_integrity
# =============================================================================


class TestValidatePortfolioIntegrity:
    def test_negative_cash_raises_error(self, sm: StateManager):
        """Negative cash raises ValueError (bug #194 structural fix — no silent clip)."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        portfolio.cash = -500.0

        with pytest.raises(ValueError, match="negative cash"):
            sm._validate_portfolio_integrity(portfolio)

    def test_peak_equity_updated_if_below_current(self, sm: StateManager):
        """Peak equity is updated if below current equity."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        portfolio.peak_equity = 9000.0
        # cash=10000, no positions, equity=10000 > peak=9000

        sm._validate_portfolio_integrity(portfolio)
        assert portfolio.peak_equity == 10000.0

    def test_valid_portfolio_no_changes(self, sm: StateManager):
        """Valid portfolio passes integrity check without changes."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        original_cash = portfolio.cash
        original_peak = portfolio.peak_equity

        sm._validate_portfolio_integrity(portfolio)
        assert portfolio.cash == original_cash
        assert portfolio.peak_equity == original_peak


# =============================================================================
# _rotate_decisions_file
# =============================================================================


class TestRotateDecisionsFile:
    def test_no_rotation_under_limit(self, sm: StateManager, state_paths: dict):
        """File under 10MB is not rotated."""
        state_paths["decisions_file"].write_text("small content\n", encoding="utf-8")
        sm._rotate_decisions_file()
        # File should still have content
        assert state_paths["decisions_file"].read_text(encoding="utf-8") == "small content\n"

    def test_rotation_over_limit(self, sm: StateManager, state_paths: dict):
        """File over 10MB is rotated."""
        # Create a file just over 10MB
        content = "x" * (10 * 1024 * 1024 + 1)
        state_paths["decisions_file"].write_text(content, encoding="utf-8")

        sm._rotate_decisions_file()

        # Original file should be empty now
        assert state_paths["decisions_file"].read_text(encoding="utf-8") == ""
        # Backup should exist
        backup = state_paths["decisions_file"].with_suffix(".jsonl.bak")
        assert backup.exists()

    def test_rotation_nonexistent_file(self, sm: StateManager):
        """Rotation on nonexistent file does not crash."""
        sm._rotate_decisions_file()  # Should not raise


# =============================================================================
# write_heartbeat
# =============================================================================


class TestWriteHeartbeat:
    @pytest.fixture(autouse=True)
    def _isolate_heartbeats(self, tmp_path: Path, monkeypatch):
        """Point the heartbeats StateStore at tmp_path."""
        from src.persistence.store import StateStore
        from src.utils import heartbeats as hb_mod

        monkeypatch.setattr(hb_mod, "_STORE", StateStore(tmp_path / "state"))

    def _read_hb(self) -> dict:
        from src.utils.heartbeats import read_heartbeat

        hb = read_heartbeat("paper_v4")
        assert hb is not None
        return hb

    def test_heartbeat_creation(self, sm: StateManager, portfolios: dict):
        """Heartbeat entry is created with correct structure."""
        sm.write_heartbeat("running", portfolios)

        data = self._read_hb()
        assert data["daemon"] == "paper_trader_v4"
        assert data["status"] == "running"
        assert "timestamp" in data
        assert "conservative" in data
        assert "carver" in data
        assert data["conservative"]["positions"] == 0
        assert data["conservative"]["equity"] == 10000.0

    def test_heartbeat_with_positions(self, sm: StateManager, portfolios: dict):
        """Heartbeat includes position counts."""
        portfolios["conservative"].positions["AAPL"] = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10.0,
            stop_loss=145.0,
            target=160.0,
            entry_time=datetime.now(),
            current_price=152.0,
        )

        sm.write_heartbeat("running", portfolios)

        data = self._read_hb()
        assert data["conservative"]["positions"] == 1

    def test_heartbeat_ib_configured_preserves_prior_data(self, sm: StateManager, portfolios: dict):
        """When ib_configured=True but no executor, preserve prior heartbeat IB data."""
        from src.utils.heartbeats import write_heartbeat

        prior_ib = {
            "connected": True,
            "dry_run": False,
            "positions": [{"symbol": "ES", "shares": 1, "unrealized_pnl": 100.0}],
            "account": {"gross_position_value": 5200.0, "net_liquidation": 125000.0},
        }
        write_heartbeat(
            "paper_v4",
            {
                "daemon": "paper_trader_v4",
                "status": "running",
                "timestamp": datetime.now(tz=UTC).isoformat(),
                "ib_executor": prior_ib,
            },
        )

        # Now write heartbeat with ib_configured=True but no executor (disconnected)
        sm.write_heartbeat("running", portfolios, ib_configured=True)

        data = self._read_hb()
        assert "ib_executor" in data
        assert data["ib_executor"]["connected"] is False
        # Prior positions and account preserved
        assert len(data["ib_executor"]["positions"]) == 1
        assert data["ib_executor"]["positions"][0]["symbol"] == "ES"
        assert data["ib_executor"]["account"]["gross_position_value"] == 5200.0

    def test_heartbeat_ib_configured_no_prior_heartbeat(self, sm: StateManager, portfolios: dict):
        """When ib_configured=True, no prior heartbeat exists — returns empty."""
        sm.write_heartbeat("running", portfolios, ib_configured=True)

        data = self._read_hb()
        assert "ib_executor" in data
        assert data["ib_executor"]["connected"] is False
        assert data["ib_executor"]["positions"] == []
        assert data["ib_executor"]["account"] == {}


# =============================================================================
# save_signals / log_decision
# =============================================================================


class TestSignalsAndDecisions:
    def test_save_signals(self, sm: StateManager, tmp_path: Path, monkeypatch):
        """Signals are saved via StateStore (signals/v4)."""
        from src.persistence import store as store_mod
        from src.persistence.store import StateStore

        monkeypatch.setattr(store_mod, "_DEFAULT_ROOT", tmp_path / "state")

        signals = [
            {"symbol": "AAPL", "score": 55, "direction": "LONG"},
            {"symbol": "BTC-USD", "score": 60, "direction": "STRONG_LONG"},
        ]
        sm.save_signals(
            signals=signals,
            scan_count=5,
            current_regime="BULL",
            crypto_regime="SIDEWAYS",
            current_vix=18.0,
            total_scanned=79,
        )

        data = StateStore().read("signals", "v4", schema_version=1)
        assert data is not None
        assert data["scan_count"] == 5
        assert len(data["signals"]) == 2

    def test_log_decision(self, sm: StateManager, state_paths: dict):
        """Decisions are appended to JSONL file."""
        sm.log_decision(
            decision_type="ENTRY",
            portfolio_name="CONSERVATIVE",
            symbol="AAPL",
            reason="Score 55, quality GOOD",
            details={"price": 150.0},
        )

        assert state_paths["decisions_file"].exists()
        content = state_paths["decisions_file"].read_text(encoding="utf-8").strip()
        record = json.loads(content)
        assert record["type"] == "ENTRY"
        assert record["symbol"] == "AAPL"
        assert record["price"] == 150.0

    def test_log_multiple_decisions(self, sm: StateManager, state_paths: dict):
        """Multiple decisions are appended as separate lines."""
        sm.log_decision("ENTRY", "CON", "AAPL")
        sm.log_decision("EXIT", "CON", "AAPL")
        sm.log_decision("SKIP", "CARVER", "MSFT")

        lines = state_paths["decisions_file"].read_text(encoding="utf-8").strip().split("\n")
        assert len(lines) == 3


# =============================================================================
# _load_recently_closed
# =============================================================================


class TestLoadRecentlyClosed:
    def test_valid_recently_closed(self, sm: StateManager):
        """Valid recently closed entries are loaded."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        data = {
            "AAPL": "2026-02-07T10:00:00",
            "MSFT": "2026-02-06T15:00:00",
        }
        sm._load_recently_closed(portfolio, data)
        assert len(portfolio.recently_closed) == 2
        assert isinstance(portfolio.recently_closed["AAPL"], datetime)

    def test_invalid_datetime_skipped(self, sm: StateManager):
        """Invalid datetime strings are skipped."""
        portfolio = Portfolio("TEST", initial_capital=10000.0)
        data = {
            "AAPL": "2026-02-07T10:00:00",
            "BAD": "not-a-date",
        }
        sm._load_recently_closed(portfolio, data)
        assert "AAPL" in portfolio.recently_closed
        assert "BAD" not in portfolio.recently_closed


# =============================================================================
# V4-DB path: _load_state_from_db
# =============================================================================


class TestLoadStateFromDB:
    """StateManager.load_state V4-DB path — populates Portfolio objects from DB."""

    @pytest.fixture
    def db(self, tmp_path: Path):
        from src.persistence.trading_db import TradingDB

        d = TradingDB(path=tmp_path / "test.db")
        try:
            yield d
        finally:
            d.close()

    @pytest.fixture
    def sm_db(self, tmp_path: Path, db):
        """StateManager wired to a TradingDB instance."""
        return StateManager(
            state_file=tmp_path / "paper_trading_v4.json",
            decisions_file=tmp_path / "decisions.jsonl",
            signals_file=tmp_path / "signals.json",
            trading_db=db,
        )

    @pytest.fixture
    def all_portfolios(self):
        return {
            p: Portfolio(p, initial_capital=10000.0)
            for p in ("CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX")
        }

    def test_fresh_db_portfolios_get_initial_capital(self, sm_db, all_portfolios):
        """Fresh DB with no cash_events → all portfolios keep initial_capital cash."""
        metadata = sm_db.load_state(all_portfolios, initial_capital=10000.0)

        for name, portfolio in all_portfolios.items():
            assert portfolio.cash == 10000.0, f"{name} cash mismatch"
            assert portfolio.positions == {}, f"{name} should have no positions"

        # Metadata defaults
        assert metadata["scan_count"] == 0
        assert metadata["current_regime"] == "UNKNOWN"
        assert metadata["current_vix"] == 0.0

    def test_cash_events_sum_populates_cash(self, sm_db, all_portfolios, db):
        """Cash events SUM is reflected in portfolio.cash after load_state."""
        db.cash_events.record(portfolio="HYBRID", delta_cash=10000.0, reason="INITIAL")
        db.cash_events.record(portfolio="HYBRID", delta_cash=-1500.0, reason="ENTRY_FILL")

        sm_db.load_state(all_portfolios, initial_capital=10000.0)

        assert all_portfolios["HYBRID"].cash == 8500.0

    def test_positions_loaded_from_db(self, sm_db, all_portfolios, db):
        """Positions stored in DB are loaded into portfolio.positions."""
        from src.persistence.trading_db.dtos import PositionRow

        db.cash_events.record(portfolio="HYBRID", delta_cash=10000.0, reason="INITIAL")
        db.cash_events.record(portfolio="HYBRID", delta_cash=-1500.0, reason="ENTRY_FILL")
        db.positions.upsert(
            PositionRow(
                portfolio="HYBRID",
                symbol="AAPL",
                entry_time="2026-04-22T10:00:00+00:00",
                direction="long",
                entry_price=150.0,
                current_price=151.0,
                shares=10.0,
                original_shares=10.0,
                stop_loss=145.0,
                trailing_stop=145.0,
                target=160.0,
                entry_commission=1.0,
                at_breakeven=False,
                signal_quality="EXCELLENT",
                signal_score=60.0,
                atr=2.5,
                highest_price=151.0,
                lowest_price=149.0,
                partial_exit_done=False,
                mae=None,
                mfe=None,
                trailing_resets=0,
                multiplier=1.0,
                contract_month="",
                margin_cost=0.0,
                ib_execution=None,
                updated_at="2026-04-22T10:00:00+00:00",
            )
        )

        sm_db.load_state(all_portfolios, initial_capital=10000.0)

        assert "AAPL" in all_portfolios["HYBRID"].positions
        pos = all_portfolios["HYBRID"].positions["AAPL"]
        assert pos.shares == 10.0
        assert pos.entry_price == 150.0
        assert pos.stop_loss == 145.0
        assert all_portfolios["HYBRID"].cash == 8500.0

    def test_positions_absent_in_other_portfolios(self, sm_db, all_portfolios, db):
        """Position in HYBRID is not visible in other portfolios."""
        from src.persistence.trading_db.dtos import PositionRow

        db.positions.upsert(
            PositionRow(
                portfolio="HYBRID",
                symbol="MSFT",
                entry_time="2026-04-22T10:00:00+00:00",
                direction="long",
                entry_price=300.0,
                current_price=305.0,
                shares=5.0,
                original_shares=5.0,
                stop_loss=290.0,
                trailing_stop=290.0,
                target=330.0,
                entry_commission=1.0,
                at_breakeven=False,
                signal_quality="GOOD",
                signal_score=50.0,
                atr=4.0,
                highest_price=305.0,
                lowest_price=298.0,
                partial_exit_done=False,
                mae=None,
                mfe=None,
                trailing_resets=0,
                multiplier=1.0,
                contract_month="",
                margin_cost=0.0,
                ib_execution=None,
                updated_at="2026-04-22T10:00:00+00:00",
            )
        )

        sm_db.load_state(all_portfolios, initial_capital=10000.0)

        assert "MSFT" not in all_portfolios["CONSERVATIVE"].positions
        assert "MSFT" not in all_portfolios["SMART"].positions
        assert "MSFT" in all_portfolios["HYBRID"].positions

    def test_trailing_stop_fallback_to_stop_loss(self, sm_db, all_portfolios, db):
        """When trailing_stop is None in DB, it falls back to stop_loss."""
        from src.persistence.trading_db.dtos import PositionRow

        db.positions.upsert(
            PositionRow(
                portfolio="CONSERVATIVE",
                symbol="SPY",
                entry_time="2026-04-22T09:30:00+00:00",
                direction="long",
                entry_price=500.0,
                current_price=502.0,
                shares=2.0,
                original_shares=2.0,
                stop_loss=490.0,
                trailing_stop=None,  # intentionally absent
                target=520.0,
                entry_commission=1.0,
                at_breakeven=False,
                signal_quality="GOOD",
                signal_score=45.0,
                atr=3.0,
                highest_price=502.0,
                lowest_price=499.0,
                partial_exit_done=False,
                mae=None,
                mfe=None,
                trailing_resets=0,
                multiplier=1.0,
                contract_month="",
                margin_cost=0.0,
                ib_execution=None,
                updated_at="2026-04-22T09:30:00+00:00",
            )
        )

        sm_db.load_state(all_portfolios, initial_capital=10000.0)

        pos = all_portfolios["CONSERVATIVE"].positions["SPY"]
        assert pos.trailing_stop == 490.0  # fell back to stop_loss

    def test_legacy_json_path_unaffected_when_no_db(
        self, state_paths: dict, portfolios: dict, sample_state: dict
    ):
        """StateManager without trading_db still reads from JSON (legacy path)."""
        state_paths["state_file"].write_text(json.dumps(sample_state), encoding="utf-8")
        sm_json = StateManager(
            state_file=state_paths["state_file"],
            decisions_file=state_paths["decisions_file"],
            signals_file=state_paths["signals_file"],
            # trading_db intentionally omitted
        )
        metadata = sm_json.load_state(portfolios, initial_capital=10000.0)
        assert metadata["scan_count"] == 42
        assert portfolios["conservative"].cash == 8500.0
        assert "AAPL" in portfolios["conservative"].positions


# =============================================================================
# V4-DB path: save_state atomic + load_state trades (Task 6)
# =============================================================================


@pytest.fixture
def db(tmp_path: Path):
    """Module-level TradingDB fixture for Task 6 tests."""
    from src.persistence.trading_db import TradingDB

    d = TradingDB(path=tmp_path / "task6_test.db")
    try:
        yield d
    finally:
        d.close()


class TestSaveStateDB:
    """save_state writes snapshots + positions atomically via DB transaction."""

    def test_save_state_writes_db_atomically(self, db, tmp_path: Path):
        """save_state persists positions + snapshot via db.transaction()."""
        from src.paper_trading.portfolio import Portfolio

        sm = StateManager(
            state_file=tmp_path / "paper_trading_v4.json",
            decisions_file=tmp_path / "decisions.jsonl",
            signals_file=tmp_path / "signals.json",
            trading_db=db,
        )
        portfolios = {
            name: Portfolio(name=name, initial_capital=10000.0)
            for name in ("CONSERVATIVE", "HYBRID", "SMART", "CARVER", "MAX")
        }
        sm.load_state(portfolios, initial_capital=10000.0)
        portfolios["HYBRID"].cash = 9500.0
        portfolios["HYBRID"].peak_equity = 10000.0
        portfolios["HYBRID"].total_commissions = 5.0
        sm.save_state(
            portfolios,
            scan_count=1,
            current_regime="BULL",
            crypto_regime="UNKNOWN",
            current_vix=18.0,
            last_scan_time=None,
        )
        latest = db.snapshots.latest("HYBRID")
        assert latest is not None
        assert latest.cash == 9500.0
        # equity is computed from cash + positions (no positions → cash == equity)
        assert latest.equity == 9500.0

    def test_save_state_rolls_back_on_nan_equity(self, db, tmp_path: Path):
        """NaN equity in any portfolio raises ValueError before writing to DB."""
        from src.paper_trading.portfolio import Portfolio

        sm = StateManager(
            state_file=tmp_path / "paper_trading_v4.json",
            decisions_file=tmp_path / "decisions.jsonl",
            signals_file=tmp_path / "signals.json",
            trading_db=db,
        )
        portfolios = {
            name: Portfolio(name=name, initial_capital=10000.0)
            for name in ("CONSERVATIVE", "HYBRID")
        }
        sm.load_state(portfolios, initial_capital=10000.0)
        pre_latest = db.snapshots.latest("HYBRID")
        # Corrupt HYBRID equity by setting cash to NaN
        portfolios["HYBRID"].cash = float("nan")
        with pytest.raises(ValueError):
            sm._save_state_to_db(portfolios)
        post_latest = db.snapshots.latest("HYBRID")
        assert pre_latest == post_latest


class TestLoadStateTradesKelly:
    """_load_state_from_db populates portfolio.trades for CARVER Kelly continuity."""

    def test_load_state_restores_trades_for_kelly(self, db, tmp_path: Path):
        """portfolio.trades populated from db.trades so Kelly sizing works."""
        from src.paper_trading.portfolio import Portfolio
        from src.persistence.trading_db.dtos import TradeRow

        db.trades.insert(
            TradeRow(
                id=None,
                portfolio="HYBRID",
                symbol="AAPL",
                direction="long",
                entry_ts="2026-04-22T10:00:00+00:00",
                exit_ts="2026-04-22T12:00:00+00:00",
                duration_hours=2.0,
                entry_price=150.0,
                exit_price=155.0,
                shares=10.0,
                pnl_gross=50.0,
                fees=2.0,
                pnl_net=48.0,
                exit_reason="TAKE_PROFIT",
                mae=None,
                mfe=None,
                signal_score=None,
                signal_quality=None,
                multiplier=1.0,
                ib_execution=None,
                signal_id=None,
                created_at=None,
            )
        )
        sm = StateManager(
            state_file=tmp_path / "paper_trading_v4.json",
            decisions_file=tmp_path / "decisions.jsonl",
            signals_file=tmp_path / "signals.json",
            trading_db=db,
        )
        portfolios = {
            name: Portfolio(name=name, initial_capital=10000.0)
            for name in ("CONSERVATIVE", "HYBRID")
        }
        sm.load_state(portfolios, initial_capital=10000.0)
        assert len(portfolios["HYBRID"].trades) == 1
        trade = portfolios["HYBRID"].trades[0]
        # pnl_gross maps to Trade.pnl (gross); fees split to exit_commission
        assert trade.pnl == 50.0
        assert trade.exit_commission == 2.0
        # Net = pnl - entry_commission - exit_commission == 48.0
        assert trade.pnl - trade.entry_commission - trade.exit_commission == 48.0

    def test_load_state_no_trades_for_other_portfolios(self, db, tmp_path: Path):
        """Trades inserted for HYBRID are not visible in CONSERVATIVE."""
        from src.paper_trading.portfolio import Portfolio
        from src.persistence.trading_db.dtos import TradeRow

        db.trades.insert(
            TradeRow(
                id=None,
                portfolio="HYBRID",
                symbol="MSFT",
                direction="long",
                entry_ts="2026-04-22T10:00:00+00:00",
                exit_ts="2026-04-22T11:00:00+00:00",
                duration_hours=1.0,
                entry_price=300.0,
                exit_price=310.0,
                shares=5.0,
                pnl_gross=50.0,
                fees=2.0,
                pnl_net=48.0,
                exit_reason="TARGET",
                mae=None,
                mfe=None,
                signal_score=None,
                signal_quality=None,
                multiplier=1.0,
                ib_execution=None,
                signal_id=None,
                created_at=None,
            )
        )
        sm = StateManager(
            state_file=tmp_path / "paper_trading_v4.json",
            decisions_file=tmp_path / "decisions.jsonl",
            signals_file=tmp_path / "signals.json",
            trading_db=db,
        )
        portfolios = {
            name: Portfolio(name=name, initial_capital=10000.0)
            for name in ("CONSERVATIVE", "HYBRID")
        }
        sm.load_state(portfolios, initial_capital=10000.0)
        assert len(portfolios["CONSERVATIVE"].trades) == 0
        assert len(portfolios["HYBRID"].trades) == 1


class TestPersistTrade:
    """StateManager.persist_trade — write closed Trade to V4-DB trades table."""

    @pytest.fixture
    def db(self, tmp_path: Path):
        from src.persistence.trading_db import TradingDB

        d = TradingDB(path=tmp_path / "test.db")
        try:
            yield d
        finally:
            d.close()

    @staticmethod
    def _make_trade(**overrides) -> Trade:
        """Build a Trade with sensible defaults; overrides as kwargs."""
        defaults: dict = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "exit_price": 155.0,
            "shares": 10.0,
            "pnl": 50.0,  # GROSS contract
            "pnl_pct": 3.33,
            "exit_reason": "TARGET",
            "entry_time": datetime(2026, 4, 22, 10, 0, tzinfo=UTC),
            "exit_time": datetime(2026, 4, 22, 12, 30, tzinfo=UTC),
            "entry_commission": 1.0,
            "exit_commission": 1.0,
            "signal_quality": "GOOD",
            "signal_score": 55.0,
            "mae": -2.5,
            "mfe": 6.0,
            "multiplier": 1.0,
        }
        defaults.update(overrides)
        return Trade(**defaults)

    def test_persist_trade_no_op_without_db(self, tmp_path: Path):
        """When trading_db is None, persist_trade is a silent no-op."""
        sm = StateManager(
            state_file=tmp_path / "s.json",
            decisions_file=tmp_path / "d.jsonl",
            signals_file=tmp_path / "sig.json",
            trading_db=None,
        )
        # Should not raise even on a fully-formed Trade.
        sm.persist_trade(self._make_trade(), "HYBRID")

    def test_persist_trade_inserts_row(self, db, tmp_path: Path):
        """persist_trade writes a TradeRow with all core fields populated."""
        sm = StateManager(
            state_file=tmp_path / "s.json",
            decisions_file=tmp_path / "d.jsonl",
            signals_file=tmp_path / "sig.json",
            trading_db=db,
        )
        sm.persist_trade(self._make_trade(symbol="MSFT"), "CARVER")
        rows = db.trades.get_closed(portfolio="CARVER")
        assert len(rows) == 1
        row = rows[0]
        assert row.symbol == "MSFT"
        assert row.direction == "long"
        assert row.entry_price == 150.0
        assert row.exit_price == 155.0
        assert row.shares == 10.0
        assert row.exit_reason == "TARGET"
        assert row.duration_hours == pytest.approx(2.5)
        # Linkage marker: cash_event with source_table='trades', source_id=trade_id
        # must exist so check_trade_linkage reconcile invariant passes.
        events = db.cash_events.for_portfolio("CARVER")
        linked = [e for e in events if e.source_table == "trades" and e.source_id == row.id]
        assert len(linked) == 1
        assert linked[0].delta_cash == 0.0  # marker only — actual cash via RECONCILE
        assert linked[0].reason == "EXIT_FILL"

    def test_persist_trade_pnl_gross_contract(self, db, tmp_path: Path):
        """Trade.pnl (gross) maps to TradeRow.pnl_gross — NEVER pnl_net.

        Recurring bug pattern (memory: feedback_trade_pnl_contract.md, 3+
        occurrences). Adapter that stores net P&L in the gross column
        creates per-portfolio P&L divergence across surfaces.
        """
        sm = StateManager(
            state_file=tmp_path / "s.json",
            decisions_file=tmp_path / "d.jsonl",
            signals_file=tmp_path / "sig.json",
            trading_db=db,
        )
        # pnl=50 gross, fees=2 (1+1) → net=48
        sm.persist_trade(self._make_trade(pnl=50.0), "HYBRID")
        rows = db.trades.get_closed(portfolio="HYBRID")
        assert len(rows) == 1
        assert rows[0].pnl_gross == 50.0  # NOT 48
        assert rows[0].fees == 2.0
        assert rows[0].pnl_net == 48.0

    def test_persist_trade_multiplier_propagates(self, db, tmp_path: Path):
        """Futures multiplier (e.g. 5.0 for MES) lands in TradeRow.multiplier."""
        sm = StateManager(
            state_file=tmp_path / "s.json",
            decisions_file=tmp_path / "d.jsonl",
            signals_file=tmp_path / "sig.json",
            trading_db=db,
        )
        sm.persist_trade(
            self._make_trade(symbol="MES-FUT", multiplier=5.0),
            "MAX",
        )
        rows = db.trades.get_closed(portfolio="MAX")
        assert len(rows) == 1
        assert rows[0].multiplier == 5.0

    def test_persist_trade_swallow_db_errors(self, tmp_path: Path):
        """DB write failures must not raise — JSON shadow remains canonical."""
        from unittest.mock import MagicMock

        sm = StateManager(
            state_file=tmp_path / "s.json",
            decisions_file=tmp_path / "d.jsonl",
            signals_file=tmp_path / "sig.json",
            trading_db=None,
        )
        # Inject a broken db: trades.insert raises
        broken = MagicMock()
        broken.trades.insert.side_effect = RuntimeError("DB locked")
        sm._db = broken
        sm.persist_trade(self._make_trade(), "SMART")  # must NOT raise
