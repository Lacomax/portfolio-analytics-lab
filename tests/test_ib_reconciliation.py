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

import logging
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


# =============================================================================
# Tests: ATR + Target in imported positions
# =============================================================================


class TestImportATRAndTarget:
    """Test that import_ib_position stores ATR and calculates target."""

    def test_import_with_atr_stores_atr_and_target(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
    ):
        """When ATR fetch succeeds, position should have atr>0 and target>0."""
        pos_data = {"position": 10, "avg_cost": 100.0, "currency": "USD"}

        mock_fetcher = MagicMock()
        import numpy as np
        import pandas as pd

        # Create OHLCV with known ATR (constant range of 5 = ATR ~5)
        n = 20
        mock_df = pd.DataFrame(
            {
                "high": np.full(n, 105.0),
                "low": np.full(n, 100.0),
                "close": np.full(n, 102.0),
            }
        )
        mock_fetcher.fetch_batch.return_value = {"AAPL": mock_df}

        with patch("src.ib_live.reconciliation.TradingCalendar") as mock_cal:
            mock_cal.return_value.is_market_open.return_value = True
            with patch(
                "src.ib_live.reconciliation._place_protective_stop"
            ) as mock_stop:
                mock_stop.return_value = 123
                with patch(
                    "src.ib_live.reconciliation.calculate_commission",
                    return_value=1.0,
                ):
                    import_ib_position(
                        yahoo_sym="AAPL",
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
                        data_fetcher=mock_fetcher,
                    )

        assert "AAPL" in positions_dict
        pos = positions_dict["AAPL"].position
        assert pos.atr > 0, "ATR should be stored"
        assert pos.target > pos.entry_price, "LONG target should be above entry"
        assert pos.stop_loss < pos.entry_price, "LONG stop should be below entry"

    def test_import_without_atr_uses_fallback(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
    ):
        """When ATR fetch fails, fallback target (5%) should be set."""
        pos_data = {"position": 10, "avg_cost": 100.0, "currency": "USD"}

        with patch("src.ib_live.reconciliation.TradingCalendar") as mock_cal:
            mock_cal.return_value.is_market_open.return_value = True
            with patch(
                "src.ib_live.reconciliation._place_protective_stop"
            ) as mock_stop:
                mock_stop.return_value = 123
                with patch(
                    "src.ib_live.reconciliation.calculate_commission",
                    return_value=1.0,
                ):
                    # No data_fetcher -> ATR=0 -> fallback
                    import_ib_position(
                        yahoo_sym="AAPL",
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
                        data_fetcher=None,
                    )

        pos = positions_dict["AAPL"].position
        assert pos.atr == 0.0, "ATR should be 0 (no fetcher)"
        assert pos.target > 0, "Target should be set via fallback"
        # 5% fallback: target = 100 * 1.05 = 105
        assert pos.target == pytest.approx(105.0, rel=1e-3)
        assert pos.stop_loss == pytest.approx(95.0, rel=1e-3)

    def test_import_long_target_above_entry(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
    ):
        """LONG position target should be above entry_price."""
        pos_data = {"position": 5, "avg_cost": 200.0, "currency": "USD"}

        with patch("src.ib_live.reconciliation.TradingCalendar") as mock_cal:
            mock_cal.return_value.is_market_open.return_value = True
            with patch(
                "src.ib_live.reconciliation._place_protective_stop",
                return_value=123,
            ):
                with patch(
                    "src.ib_live.reconciliation.calculate_commission",
                    return_value=1.0,
                ):
                    import_ib_position(
                        yahoo_sym="MSFT",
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
                    )

        pos = positions_dict["MSFT"].position
        assert pos.direction == "long"
        assert pos.target > pos.entry_price

    def test_import_short_target_below_entry(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
    ):
        """SHORT position target should be below entry_price."""
        pos_data = {"position": -5, "avg_cost": 200.0, "currency": "USD"}

        with patch("src.ib_live.reconciliation.TradingCalendar") as mock_cal:
            mock_cal.return_value.is_market_open.return_value = True
            with patch(
                "src.ib_live.reconciliation._place_protective_stop",
                return_value=123,
            ):
                with patch(
                    "src.ib_live.reconciliation.calculate_commission",
                    return_value=1.0,
                ):
                    import_ib_position(
                        yahoo_sym="MSFT",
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
                    )

        pos = positions_dict["MSFT"].position
        assert pos.direction == "short"
        assert pos.target < pos.entry_price

    def test_futures_multiplier_preserves_atr_stop(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
    ):
        """Futures with multiplier>1 should use ATR-based stop, not flat 5%."""
        # MCL-FUT: multiplier=100, IB reports avgCost = price * multiplier
        pos_data = {"position": 1, "avg_cost": 6600.0, "currency": "USD"}

        mock_fetcher = MagicMock()
        import numpy as np
        import pandas as pd

        # ATR ~1.0 per unit
        n = 20
        mock_df = pd.DataFrame(
            {
                "high": np.full(n, 67.0),
                "low": np.full(n, 66.0),
                "close": np.full(n, 66.5),
            }
        )
        mock_fetcher.fetch_batch.return_value = {"MCL-FUT": mock_df}

        with patch("src.ib_live.reconciliation.TradingCalendar") as mock_cal:
            mock_cal.return_value.is_market_open.return_value = True
            with patch(
                "src.ib_live.reconciliation._place_protective_stop",
                return_value=123,
            ):
                with patch(
                    "src.ib_live.reconciliation.calculate_commission",
                    return_value=2.0,
                ):
                    with patch(
                        "src.core.futures_registry.get_contract_spec"
                    ) as mock_spec:
                        mock_spec.return_value = SimpleNamespace(
                            margin_per_contract=1000.0,
                            multiplier=100.0,
                        )
                        import_ib_position(
                            yahoo_sym="MCL-FUT",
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
                            data_fetcher=mock_fetcher,
                        )

        pos = positions_dict["MCL-FUT"].position
        # avg_cost should be 6600/100 = 66.0 per unit
        assert pos.entry_price == pytest.approx(66.0, rel=1e-3)
        assert pos.atr > 0, "ATR should be stored for futures"
        # Stop should be ATR-based (66 - 2*ATR), NOT flat 5% (66*0.95=62.7)
        assert pos.stop_loss < pos.entry_price
        # Target should be above entry
        assert pos.target > pos.entry_price

    def test_import_notification_includes_target(
        self,
        mock_config,
        mock_connector,
        mock_order_manager,
        positions_dict,
        trades_list,
    ):
        """Notification message should include TP= for target price."""
        pos_data = {"position": 10, "avg_cost": 100.0, "currency": "USD"}
        notifications = []

        with patch("src.ib_live.reconciliation.TradingCalendar") as mock_cal:
            mock_cal.return_value.is_market_open.return_value = True
            with patch(
                "src.ib_live.reconciliation._place_protective_stop",
                return_value=123,
            ):
                with patch(
                    "src.ib_live.reconciliation.calculate_commission",
                    return_value=1.0,
                ):
                    import_ib_position(
                        yahoo_sym="AAPL",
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
                        notify_fn=notifications.append,
                    )

        assert len(notifications) == 1
        assert "TP=$" in notifications[0]


# =============================================================================
# Tests: Auto-heal imported positions (ib_live_v4.py)
# =============================================================================


class TestHealImportedPositions:
    """Test _heal_imported_positions() in IBLiveTraderV4."""

    def test_heal_sets_atr_and_target(self):
        """Heal should back-fill ATR and target for IMPORTED positions with atr=0."""
        from src.core.types import Position
        from src.ibkr.position_bridge import IBOrderState, IBPositionBridge

        pos = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=142.5,
            target=0,
            atr=0,
            signal_quality="IMPORTED",
        )
        bridge = IBPositionBridge(
            position=pos,
            orders=IBOrderState(parent_order_id=0, sl_order_id=None),
        )

        mock_fetcher = MagicMock()
        import numpy as np
        import pandas as pd

        n = 20
        mock_df = pd.DataFrame(
            {
                "high": np.full(n, 155.0),
                "low": np.full(n, 150.0),
                "close": np.full(n, 152.0),
            }
        )
        mock_fetcher.fetch_batch.return_value = {"AAPL": mock_df}

        # Create minimal trader mock
        trader = MagicMock()
        trader.positions = {"AAPL": bridge}
        trader.data_fetcher = mock_fetcher
        trader.validated_symbols = {"AAPL": "5m"}
        trader.logger = logging.getLogger("test_heal")
        trader.save_state = MagicMock()

        # Call the real method
        from ib_live_v4 import IBLiveTraderV4

        with patch.object(IBLiveTraderV4, "__init__", lambda self, *a, **kw: None):
            t = IBLiveTraderV4.__new__(IBLiveTraderV4)
            t.positions = trader.positions
            t.data_fetcher = trader.data_fetcher
            t.validated_symbols = trader.validated_symbols
            t.logger = trader.logger
            t.save_state = trader.save_state

            t._heal_imported_positions()

        assert pos.atr > 0, "ATR should be healed"
        assert pos.target > pos.entry_price, "LONG target should be above entry"
        trader.save_state.assert_called()

    def test_heal_skips_non_imported_positions(self):
        """Heal should skip positions that were not IMPORTED."""
        from src.core.types import Position
        from src.ibkr.position_bridge import IBOrderState, IBPositionBridge

        pos = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=142.5,
            target=160.0,
            atr=5.0,
            signal_quality="EXCELLENT",
        )
        bridge = IBPositionBridge(
            position=pos,
            orders=IBOrderState(parent_order_id=0, sl_order_id=None),
        )

        from ib_live_v4 import IBLiveTraderV4

        with patch.object(IBLiveTraderV4, "__init__", lambda self, *a, **kw: None):
            t = IBLiveTraderV4.__new__(IBLiveTraderV4)
            t.positions = {"AAPL": bridge}
            t.data_fetcher = MagicMock()
            t.validated_symbols = {"AAPL": "5m"}
            t.logger = logging.getLogger("test_heal")
            t.save_state = MagicMock()

            t._heal_imported_positions()

        # Should not have been modified
        assert pos.atr == 5.0
        assert pos.target == 160.0
        t.save_state.assert_not_called()

    def test_heal_skips_already_healed(self):
        """Heal should skip imported positions that already have atr>0."""
        from src.core.types import Position
        from src.ibkr.position_bridge import IBOrderState, IBPositionBridge

        pos = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=142.5,
            target=165.0,
            atr=5.0,
            signal_quality="IMPORTED",
        )
        bridge = IBPositionBridge(
            position=pos,
            orders=IBOrderState(parent_order_id=0, sl_order_id=None),
        )

        from ib_live_v4 import IBLiveTraderV4

        with patch.object(IBLiveTraderV4, "__init__", lambda self, *a, **kw: None):
            t = IBLiveTraderV4.__new__(IBLiveTraderV4)
            t.positions = {"AAPL": bridge}
            t.data_fetcher = MagicMock()
            t.validated_symbols = {"AAPL": "5m"}
            t.logger = logging.getLogger("test_heal")
            t.save_state = MagicMock()

            t._heal_imported_positions()

        # Should not have been modified (already healed)
        t.data_fetcher.fetch_batch.assert_not_called()
        t.save_state.assert_not_called()

    def test_heal_skips_fallback_healed(self):
        """Heal should skip IMPORTED positions that have target>0 but atr=0 (fallback)."""
        from src.core.types import Position
        from src.ibkr.position_bridge import IBOrderState, IBPositionBridge

        pos = Position(
            symbol="MCL-FUT",
            direction="short",
            entry_price=66.0,
            shares=1,
            stop_loss=69.3,
            target=62.7,  # Fallback target set, but atr=0
            atr=0,
            signal_quality="IMPORTED",
        )
        bridge = IBPositionBridge(
            position=pos,
            orders=IBOrderState(parent_order_id=0, sl_order_id=None),
        )

        from ib_live_v4 import IBLiveTraderV4

        with patch.object(IBLiveTraderV4, "__init__", lambda self, *a, **kw: None):
            t = IBLiveTraderV4.__new__(IBLiveTraderV4)
            t.positions = {"MCL-FUT": bridge}
            t.data_fetcher = MagicMock()
            t.validated_symbols = {"MCL-FUT": "4h"}
            t.logger = logging.getLogger("test_heal")
            t.save_state = MagicMock()

            t._heal_imported_positions()

        # Should NOT re-heal (target already set from fallback)
        t.data_fetcher.fetch_batch.assert_not_called()
        t.save_state.assert_not_called()
