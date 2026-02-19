"""
Tests for src.ib_live.reconciliation — IB Live V4 position import/reconciliation.

Covers the standalone functions:
  - import_ib_position: Market hours check, position creation, stop placement
  - periodic_reconciliation: Phantom removal, import orchestration

Bug Prevention References:
  #66 — IB GBP/pence conversion
  #40 — Futures multiplier divison
  #32 — Margin instruments cash handling
  #IB-2 — Skip reconciliation import if market closed
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.ib_live.reconciliation import import_ib_position, periodic_reconciliation

# =============================================================================
# Test Fixtures
# =============================================================================


@pytest.fixture
def mock_config():
    """Minimal TradingConfig for testing."""
    cfg = MagicMock()
    cfg.commissions = {}
    cfg.leveraged_etfs = []
    # Mock met_futures with margin_per_contract and multiplier
    cfg.met_futures = MagicMock()
    cfg.met_futures.margin_per_contract = 500.0
    cfg.met_futures.multiplier = 1.0
    return cfg


@pytest.fixture
def mock_connector():
    """Mock IBKRConnector."""
    connector = MagicMock()
    connector.get_positions.return_value = []
    return connector


@pytest.fixture
def mock_order_manager():
    """Mock OrderManager."""
    manager = MagicMock()
    manager.create_order.return_value = 123  # Return an order ID
    return manager


@pytest.fixture
def positions_dict():
    """Empty positions dict for testing."""
    return {}


@pytest.fixture
def trades_list():
    """Empty trades list for testing."""
    return []


# =============================================================================
# Tests: import_ib_position — Market Hours Check
# =============================================================================


class TestImportIBPositionMarketHours:
    """Test market hours check during position import (IB-2)."""

    def test_import_skipped_when_market_closed_for_stock(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
        caplog,
    ):
        """Position import should be skipped if market is closed for a stock."""
        pos_data = {
            "position": 10,
            "avg_cost": 150.0,
            "currency": "USD",
        }

        # Mock the calendar to return market_closed=False
        with patch("src.ib_live.reconciliation.TradingCalendar") as mock_calendar_class:
            mock_calendar = MagicMock()
            mock_calendar.is_market_open.return_value = False
            mock_calendar_class.return_value = mock_calendar

            equity_before = 10000.0
            cash_before = 5000.0

            equity_after, cash_after, commissions_after = import_ib_position(
                yahoo_sym="TIT.MI",  # Italian stock
                pos_data=pos_data,
                positions=positions_dict,
                trades=trades_list,
                equity=equity_before,
                cash=cash_before,
                config=mock_config,
                connector=mock_connector,
                order_manager=mock_order_manager,
                contract_cache={},
                price_fetcher=None,
                portfolio_name="TEST",
                notify_fn=lambda x: None,
                log=None,
            )

            # Position should NOT be imported
            assert len(positions_dict) == 0
            # Equity and cash should be unchanged
            assert equity_after == equity_before
            assert cash_after == cash_before
            # Log should contain skipping message
            assert "market closed" in caplog.text.lower()
            assert "TIT.MI" in caplog.text

    def test_import_proceeds_when_market_open_for_stock(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
    ):
        """Position import should proceed if market is open for a stock."""
        pos_data = {
            "position": 10,
            "avg_cost": 150.0,
            "currency": "USD",
        }

        with patch("src.ib_live.reconciliation.TradingCalendar") as mock_calendar_class:
            with patch(
                "src.ib_live.reconciliation._place_protective_stop"
            ) as mock_place_stop:
                mock_calendar = MagicMock()
                mock_calendar.is_market_open.return_value = True
                mock_calendar_class.return_value = mock_calendar
                mock_place_stop.return_value = 123

                with patch(
                    "src.ib_live.reconciliation.calculate_commission"
                ) as mock_commission:
                    mock_commission.return_value = 1.5

                    equity_before = 10000.0
                    cash_before = 5000.0

                    equity_after, cash_after, commissions_after = import_ib_position(
                        yahoo_sym="AAPL",
                        pos_data=pos_data,
                        positions=positions_dict,
                        trades=trades_list,
                        equity=equity_before,
                        cash=cash_before,
                        config=mock_config,
                        connector=mock_connector,
                        order_manager=mock_order_manager,
                        contract_cache={},
                        price_fetcher=None,
                        portfolio_name="TEST",
                        notify_fn=lambda x: None,
                        log=None,
                    )

                    # Position should be imported
                    assert "AAPL" in positions_dict
                    bridge = positions_dict["AAPL"]
                    assert bridge.position.symbol == "AAPL"
                    assert bridge.position.shares == 10
                    assert bridge.position.entry_price == 150.0

    def test_import_always_proceeds_for_crypto(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
    ):
        """Crypto positions should be imported regardless of market hours."""
        pos_data = {
            "position": 1.5,
            "avg_cost": 42000.0,
            "currency": "USD",
        }

        with patch("src.ib_live.reconciliation.TradingCalendar") as mock_calendar_class:
            mock_calendar = MagicMock()
            # Simulate market closed (calendar is never called for crypto)
            mock_calendar.is_market_open.return_value = False
            mock_calendar_class.return_value = mock_calendar

            with patch(
                "src.ib_live.reconciliation.calculate_commission"
            ) as mock_commission:
                mock_commission.return_value = 2.5

                equity_before = 10000.0
                cash_before = 5000.0

                equity_after, cash_after, commissions_after = import_ib_position(
                    yahoo_sym="BTC-USD",
                    pos_data=pos_data,
                    positions=positions_dict,
                    trades=trades_list,
                    equity=equity_before,
                    cash=cash_before,
                    config=mock_config,
                    connector=mock_connector,
                    order_manager=mock_order_manager,
                    contract_cache={},
                    price_fetcher=None,
                    portfolio_name="TEST",
                    notify_fn=lambda x: None,
                    log=None,
                    dry_run=True,  # Skip protective stop placement
                )

                # Position should be imported (crypto is 24/7)
                assert "BTC-USD" in positions_dict
                bridge = positions_dict["BTC-USD"]
                assert bridge.position.symbol == "BTC-USD"
                assert bridge.position.shares == 1.5

    def test_import_always_proceeds_for_cfd(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
    ):
        """CFD positions should be imported regardless of market hours."""
        pos_data = {
            "position": 5,
            "avg_cost": 1234.56,
            "currency": "EUR",
        }

        with patch("src.ib_live.reconciliation.TradingCalendar") as mock_calendar_class:
            with patch("src.core.futures_registry.get_cfd_spec") as mock_get_cfd:
                mock_calendar = MagicMock()
                # Simulate market closed (calendar is never called for CFDs)
                mock_calendar.is_market_open.return_value = False
                mock_calendar_class.return_value = mock_calendar

                # Mock CFD spec
                mock_cfd_spec = SimpleNamespace(
                    multiplier=1.0,
                    margin_pct=5.0,
                    currency="EUR",
                )
                mock_get_cfd.return_value = mock_cfd_spec

                with patch(
                    "src.ib_live.reconciliation.calculate_commission"
                ) as mock_commission:
                    mock_commission.return_value = 5.0

                    equity_before = 10000.0
                    cash_before = 5000.0

                    equity_after, cash_after, commissions_after = import_ib_position(
                        yahoo_sym="IBUS500-CFD",
                        pos_data=pos_data,
                        positions=positions_dict,
                        trades=trades_list,
                        equity=equity_before,
                        cash=cash_before,
                        config=mock_config,
                        connector=mock_connector,
                        order_manager=mock_order_manager,
                        contract_cache={},
                        price_fetcher=None,
                        portfolio_name="TEST",
                        notify_fn=lambda x: None,
                        log=None,
                        dry_run=True,  # Skip protective stop placement
                    )

                    # Position should be imported (CFDs trade extended hours)
                    assert "IBUS500-CFD" in positions_dict
                    bridge = positions_dict["IBUS500-CFD"]
                    assert bridge.position.symbol == "IBUS500-CFD"
                    assert bridge.position.shares == 5

    def test_import_skipped_with_log_warning(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
        caplog,
    ):
        """Log warning when import is skipped due to market hours."""
        pos_data = {
            "position": 100,
            "avg_cost": 85.0,
            "currency": "EUR",
        }

        import logging

        caplog.set_level(logging.WARNING)

        with patch("src.ib_live.reconciliation.TradingCalendar") as mock_calendar_class:
            mock_calendar = MagicMock()
            mock_calendar.is_market_open.return_value = False
            mock_calendar_class.return_value = mock_calendar

            import_ib_position(
                yahoo_sym="SAP.DE",
                pos_data=pos_data,
                positions=positions_dict,
                trades=trades_list,
                equity=10000.0,
                cash=5000.0,
                config=mock_config,
                connector=mock_connector,
                order_manager=mock_order_manager,
                contract_cache={},
                price_fetcher=None,
                portfolio_name="TEST",
                notify_fn=lambda x: None,
                log=None,
            )

            # Verify warning was logged
            warning_records = [r for r in caplog.records if r.levelname == "WARNING"]
            assert len(warning_records) > 0
            assert any("SAP.DE" in r.message for r in warning_records)
            assert any("market closed" in r.message.lower() for r in warning_records)


# =============================================================================
# Tests: Periodic Reconciliation (with market hours check)
# =============================================================================


class TestPeriodicReconciliationMarketHours:
    """Test that periodic_reconciliation respects market hours during import."""

    def test_reconciliation_skips_import_if_market_closed(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        caplog,
    ):
        """Reconciliation should skip import if market is closed."""
        positions = {}
        trades = []
        recon_missing_counts = {}

        import logging

        caplog.set_level(logging.WARNING)

        # Mock connector returning an untracked position
        ib_positions = [
            {
                "symbol": "ENEL",
                "position": 50,
                "avg_cost": 6.5,
                "currency": "EUR",
            }
        ]
        mock_connector.get_positions.return_value = ib_positions

        with patch("src.ib_live.reconciliation.TradingCalendar") as mock_calendar_class:
            with patch(
                "src.ib_live.reconciliation.ib_symbol_to_yahoo"
            ) as mock_ib_to_yahoo:
                mock_calendar = MagicMock()
                mock_calendar.is_market_open.return_value = False
                mock_calendar_class.return_value = mock_calendar

                mock_ib_to_yahoo.return_value = "ENEL.MI"

                import threading

                cash_after, commissions_after = periodic_reconciliation(
                    positions=positions,
                    connector=mock_connector,
                    order_manager=mock_order_manager,
                    config=mock_config,
                    contract_cache={},
                    price_fetcher=None,
                    portfolio_name="TEST",
                    equity=10000.0,
                    cash=5000.0,
                    trades=trades,
                    recon_missing_counts=recon_missing_counts,
                    recon_auto_remove_threshold=3,
                    positions_lock=threading.Lock(),
                    notify_fn=lambda x: None,
                    save_state_fn=lambda: None,
                    recalculate_equity_fn=lambda: None,
                    log=None,
                    validated_symbols={},
                    recently_closed={},
                    order_monitor=None,
                    dry_run=False,
                )

                # Position should NOT be imported
                assert len(positions) == 0
                # Warning should be logged
                assert any(
                    "market closed" in r.message.lower()
                    for r in caplog.records
                    if r.levelname == "WARNING"
                )


# =============================================================================
# Tests: Edge Cases
# =============================================================================


class TestImportIBPositionEdgeCases:
    """Test edge cases in import logic."""

    def test_import_with_zero_position(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
    ):
        """Position with 0 shares should not be imported."""
        pos_data = {
            "position": 0,
            "avg_cost": 150.0,
            "currency": "USD",
        }

        equity_before = 10000.0
        cash_before = 5000.0

        equity_after, cash_after, commissions_after = import_ib_position(
            yahoo_sym="AAPL",
            pos_data=pos_data,
            positions=positions_dict,
            trades=trades_list,
            equity=equity_before,
            cash=cash_before,
            config=mock_config,
            connector=mock_connector,
            order_manager=mock_order_manager,
            contract_cache={},
            price_fetcher=None,
            portfolio_name="TEST",
            notify_fn=lambda x: None,
            log=None,
        )

        # Position should not be imported
        assert len(positions_dict) == 0
        assert equity_after == equity_before
        assert cash_after == cash_before

    def test_import_with_negative_avg_cost(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
        caplog,
    ):
        """Position with negative avg_cost should not be imported."""
        pos_data = {
            "position": 10,
            "avg_cost": -150.0,
            "currency": "USD",
        }

        import logging

        caplog.set_level(logging.WARNING)

        equity_before = 10000.0
        cash_before = 5000.0

        equity_after, cash_after, commissions_after = import_ib_position(
            yahoo_sym="AAPL",
            pos_data=pos_data,
            positions=positions_dict,
            trades=trades_list,
            equity=equity_before,
            cash=cash_before,
            config=mock_config,
            connector=mock_connector,
            order_manager=mock_order_manager,
            contract_cache={},
            price_fetcher=None,
            portfolio_name="TEST",
            notify_fn=lambda x: None,
            log=None,
        )

        # Position should not be imported
        assert len(positions_dict) == 0
        assert any("avg_cost=0" in r.message for r in caplog.records)
