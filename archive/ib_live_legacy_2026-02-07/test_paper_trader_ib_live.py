"""
Tests for the IBKR Independent Live Trader (paper_trader_ib_live.py).

Covers:
- Symbol parsing (_parse_symbol)
- Asset type checks (_is_crypto, _is_leveraged_etf, _get_atr_multiplier)
- Contract cache usage
- Protective stop placement
- Stop order modification (including sl_order_id=0 fix)
- Position reconciliation
- State persistence (save/load round-trip)
- Dataclass construction
"""

import json
from dataclasses import asdict
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

# Ensure project root on path
from paper_trader_ib_live import (
    CompletedTrade,
    IBKRLiveTrader,
    IBLiveState,
    IBPosition,
    PositionState,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def trader():
    """Create an IBKRLiveTrader in dry_run mode (no real IB connection needed)."""
    t = IBKRLiveTrader(dry_run=True)
    return t


@pytest.fixture
def sample_position():
    """Create a sample IBPosition for testing."""
    return IBPosition(
        symbol="AAPL",
        direction="long",
        entry_price=150.0,
        shares=10,
        atr=3.0,
        parent_order_id=100,
        sl_order_id=101,
        tp_order_id=102,
        state="OPEN",
        entry_time="2026-01-20T10:00:00",
        initial_stop=144.0,
        current_stop=144.0,
        target=159.0,
        highest_price=150.0,
        lowest_price=999999999.0,
        remaining_shares=10,
        signal_quality="GOOD",
        signal_score=55.0,
        price_source="IB_REALTIME",
    )


@pytest.fixture
def sample_trade():
    """Create a sample CompletedTrade for testing."""
    return CompletedTrade(
        symbol="AAPL",
        direction="long",
        entry_price=150.0,
        entry_time="2026-01-20T10:00:00",
        shares=10,
        exit_price=155.0,
        exit_time="2026-01-20T14:00:00",
        exit_reason="TARGET",
        gross_pnl=50.0,
        commission=2.0,
        net_pnl=48.0,
        pnl_pct=3.2,
        signal_quality="GOOD",
        signal_score=55.0,
    )


# ===========================================================================
# TestParseSymbol - Pure logic, no mocking needed
# ===========================================================================


class TestParseSymbol:
    """Test _parse_symbol() for all supported exchanges."""

    def test_us_stock(self, trader):
        """US stock without suffix -> STK/SMART/USD."""
        result = trader._parse_symbol("AAPL")
        assert result == {
            "symbol": "AAPL",
            "sec_type": "STK",
            "exchange": "SMART",
            "currency": "USD",
        }

    def test_us_stock_another(self, trader):
        """Another US stock to verify no false suffix detection."""
        result = trader._parse_symbol("PLTR")
        assert result["symbol"] == "PLTR"
        assert result["sec_type"] == "STK"
        assert result["currency"] == "USD"

    def test_lse_stock(self, trader):
        """LSE stock (BARC.L) -> STK/SMART/GBP, base symbol without period."""
        result = trader._parse_symbol("BARC.L")
        assert result == {
            "symbol": "BARC",
            "sec_type": "STK",
            "exchange": "SMART",
            "currency": "GBP",
        }

    def test_lse_stock_with_period_suffix(self, trader):
        """LSE stock needing period (BA.L) -> symbol becomes 'BA.'."""
        result = trader._parse_symbol("BA.L")
        assert result["symbol"] == "BA."
        assert result["exchange"] == "SMART"
        assert result["currency"] == "GBP"

    def test_lse_bp_period_suffix(self, trader):
        """LSE stock BP.L -> symbol becomes 'BP.'."""
        result = trader._parse_symbol("BP.L")
        assert result["symbol"] == "BP."
        assert result["currency"] == "GBP"

    def test_lse_vod_period_suffix(self, trader):
        """LSE stock VOD.L -> symbol becomes 'VOD.'."""
        result = trader._parse_symbol("VOD.L")
        assert result["symbol"] == "VOD."
        assert result["currency"] == "GBP"

    def test_xetra_stock(self, trader):
        """XETRA stock (SAP.DE) -> STK/SMART/EUR."""
        result = trader._parse_symbol("SAP.DE")
        assert result == {
            "symbol": "SAP",
            "sec_type": "STK",
            "exchange": "SMART",
            "currency": "EUR",
        }

    def test_euronext_paris(self, trader):
        """Euronext Paris (BNP.PA) -> STK/SMART/EUR."""
        result = trader._parse_symbol("BNP.PA")
        assert result == {
            "symbol": "BNP",
            "sec_type": "STK",
            "exchange": "SMART",
            "currency": "EUR",
        }

    def test_milan_stock(self, trader):
        """Milan (ENEL.MI) -> STK/SMART/EUR."""
        result = trader._parse_symbol("ENEL.MI")
        assert result == {
            "symbol": "ENEL",
            "sec_type": "STK",
            "exchange": "SMART",
            "currency": "EUR",
        }

    def test_madrid_stock(self, trader):
        """Madrid (TEF.MC) -> STK/SMART/EUR."""
        result = trader._parse_symbol("TEF.MC")
        assert result == {
            "symbol": "TEF",
            "sec_type": "STK",
            "exchange": "SMART",
            "currency": "EUR",
        }

    def test_tokyo_stock(self, trader):
        """Tokyo (9984.T) -> STK/TSEJ/JPY."""
        result = trader._parse_symbol("9984.T")
        assert result == {
            "symbol": "9984",
            "sec_type": "STK",
            "exchange": "TSEJ",
            "currency": "JPY",
        }

    def test_hong_kong_stock(self, trader):
        """Hong Kong (1810.HK) -> STK/SEHK/HKD."""
        result = trader._parse_symbol("1810.HK")
        assert result == {
            "symbol": "1810",
            "sec_type": "STK",
            "exchange": "SEHK",
            "currency": "HKD",
        }

    def test_singapore_stock(self, trader):
        """Singapore (D05.SI) -> STK/SGX/SGD."""
        result = trader._parse_symbol("D05.SI")
        assert result == {
            "symbol": "D05",
            "sec_type": "STK",
            "exchange": "SGX",
            "currency": "SGD",
        }

    def test_india_stock(self, trader):
        """India (TCS.NS) -> STK/NSE/INR."""
        result = trader._parse_symbol("TCS.NS")
        assert result == {
            "symbol": "TCS",
            "sec_type": "STK",
            "exchange": "NSE",
            "currency": "INR",
        }

    def test_swiss_stock(self, trader):
        """Swiss exchange (.SW) -> STK/SMART/CHF."""
        result = trader._parse_symbol("NESN.SW")
        assert result == {
            "symbol": "NESN",
            "sec_type": "STK",
            "exchange": "SMART",
            "currency": "CHF",
        }

    def test_amsterdam_stock(self, trader):
        """Amsterdam (.AS) -> STK/SMART/EUR."""
        result = trader._parse_symbol("ASML.AS")
        assert result == {
            "symbol": "ASML",
            "sec_type": "STK",
            "exchange": "SMART",
            "currency": "EUR",
        }

    def test_crypto_btc_paxos(self, trader):
        """BTC-USD -> CRYPTO/PAXOS/USD."""
        result = trader._parse_symbol("BTC-USD")
        assert result == {
            "symbol": "BTC",
            "sec_type": "CRYPTO",
            "exchange": "PAXOS",
            "currency": "USD",
        }

    def test_crypto_eth_paxos(self, trader):
        """ETH-USD -> CRYPTO/PAXOS/USD."""
        result = trader._parse_symbol("ETH-USD")
        assert result == {
            "symbol": "ETH",
            "sec_type": "CRYPTO",
            "exchange": "PAXOS",
            "currency": "USD",
        }

    def test_crypto_sol_zerohash(self, trader):
        """SOL-USD -> CRYPTO/ZEROHASH/USD (in zerohash set)."""
        result = trader._parse_symbol("SOL-USD")
        assert result == {
            "symbol": "SOL",
            "sec_type": "CRYPTO",
            "exchange": "ZEROHASH",
            "currency": "USD",
        }

    def test_crypto_doge_zerohash(self, trader):
        """DOGE-USD -> CRYPTO/ZEROHASH/USD."""
        result = trader._parse_symbol("DOGE-USD")
        assert result["exchange"] == "ZEROHASH"

    def test_crypto_avax_zerohash(self, trader):
        """AVAX-USD -> CRYPTO/ZEROHASH/USD."""
        result = trader._parse_symbol("AVAX-USD")
        assert result["exchange"] == "ZEROHASH"

    def test_crypto_link_zerohash(self, trader):
        """LINK-USD -> CRYPTO/ZEROHASH/USD."""
        result = trader._parse_symbol("LINK-USD")
        assert result["exchange"] == "ZEROHASH"

    def test_crypto_xrp_zerohash(self, trader):
        """XRP-USD -> CRYPTO/ZEROHASH/USD."""
        result = trader._parse_symbol("XRP-USD")
        assert result["exchange"] == "ZEROHASH"

    def test_crypto_ada_zerohash(self, trader):
        """ADA-USD -> CRYPTO/ZEROHASH/USD."""
        result = trader._parse_symbol("ADA-USD")
        assert result["exchange"] == "ZEROHASH"

    def test_crypto_sui_zerohash(self, trader):
        """SUI-USD -> CRYPTO/ZEROHASH/USD."""
        result = trader._parse_symbol("SUI-USD")
        assert result["exchange"] == "ZEROHASH"

    def test_crypto_atom_paxos(self, trader):
        """ATOM-USD -> CRYPTO/PAXOS/USD (not in zerohash set)."""
        result = trader._parse_symbol("ATOM-USD")
        assert result["exchange"] == "PAXOS"

    def test_crypto_dot_paxos(self, trader):
        """DOT-USD -> CRYPTO/PAXOS/USD (not in zerohash set)."""
        result = trader._parse_symbol("DOT-USD")
        assert result["exchange"] == "PAXOS"

    def test_unknown_suffix_defaults_to_smart_usd(self, trader):
        """Unknown suffix (.XX) -> exchange=SMART, currency=USD."""
        result = trader._parse_symbol("FAKE.XX")
        assert result["exchange"] == "SMART"
        assert result["currency"] == "USD"


# ===========================================================================
# TestAssetTypeChecks
# ===========================================================================


class TestAssetTypeChecks:
    """Test _is_crypto, _is_leveraged_etf, and _get_atr_multiplier."""

    def test_is_crypto_btc(self, trader):
        assert trader._is_crypto("BTC-USD") is True

    def test_is_crypto_eth(self, trader):
        assert trader._is_crypto("ETH-USD") is True

    def test_is_crypto_sol(self, trader):
        assert trader._is_crypto("SOL-USD") is True

    def test_is_not_crypto_stock(self, trader):
        assert trader._is_crypto("AAPL") is False

    def test_is_not_crypto_european(self, trader):
        assert trader._is_crypto("BA.L") is False

    def test_is_leveraged_etf_soxs(self, trader):
        assert trader._is_leveraged_etf("SOXS") is True

    def test_is_leveraged_etf_tza(self, trader):
        assert trader._is_leveraged_etf("TZA") is True

    def test_is_leveraged_etf_labd(self, trader):
        assert trader._is_leveraged_etf("LABD") is True

    def test_is_not_leveraged_etf_stock(self, trader):
        assert trader._is_leveraged_etf("AAPL") is False

    def test_is_not_leveraged_etf_crypto(self, trader):
        assert trader._is_leveraged_etf("BTC-USD") is False

    def test_atr_multiplier_stock(self, trader):
        """Regular stock should get stock ATR multiplier."""
        from paper_trader_ib_live import TRAILING_ATR_STOCK

        assert trader._get_atr_multiplier("AAPL") == TRAILING_ATR_STOCK

    def test_atr_multiplier_crypto(self, trader):
        """Crypto should get crypto ATR multiplier."""
        from paper_trader_ib_live import TRAILING_ATR_CRYPTO

        assert trader._get_atr_multiplier("BTC-USD") == TRAILING_ATR_CRYPTO

    def test_atr_multiplier_leveraged_etf(self, trader):
        """Leveraged ETF should get leveraged ATR multiplier."""
        from paper_trader_ib_live import TRAILING_ATR_LEVERAGED

        assert trader._get_atr_multiplier("SOXS") == TRAILING_ATR_LEVERAGED


# ===========================================================================
# TestContractCache
# ===========================================================================


class TestContractCache:
    """Test that _ib_contract_cache is checked before _parse_symbol."""

    def test_get_current_price_uses_cache_before_parse(self, trader):
        """_get_current_price should check _ib_contract_cache before _parse_symbol."""
        # Populate cache with custom contract info (e.g. RWE with EUR currency)
        trader._ib_contract_cache["RWE"] = {
            "symbol": "RWE",
            "sec_type": "STK",
            "exchange": "SMART",
            "currency": "EUR",
        }

        # Mock connector so we can verify which params are used
        mock_connector = MagicMock()
        mock_ib = MagicMock()
        mock_connector.ib = mock_ib
        trader.connector = mock_connector

        # Mock the ticker to return a valid price
        mock_ticker = MagicMock()
        mock_ticker.last = 45.0
        mock_ib.reqMktData.return_value = mock_ticker

        price, source = trader._get_current_price("RWE")

        # Verify create_contract was called with cached EUR currency, not USD
        call_args = mock_connector.create_contract.call_args
        assert call_args is not None
        assert call_args[0][3] == "EUR"  # currency parameter

    def test_get_historical_data_uses_yahoo_via_fetch_market_data(self, trader):
        """V2: _get_historical_data delegates to _fetch_market_data (Yahoo Finance)."""
        # Mock the HybridFetcher to return test data
        mock_fetcher = MagicMock()
        mock_df = pd.DataFrame(
            {
                "open": [100.0, 101.0],
                "high": [102.0, 103.0],
                "low": [99.0, 100.0],
                "close": [101.0, 102.0],
                "volume": [1000, 1100],
            }
        )
        mock_fetcher.fetch.return_value = mock_df
        trader.fetcher = mock_fetcher

        result = trader._get_historical_data("AAPL", "60 D", "1 day")

        # Verify fetch was called with converted parameters
        mock_fetcher.fetch.assert_called_once()
        call_args = mock_fetcher.fetch.call_args
        assert call_args[0][0] == "AAPL"
        assert call_args[1]["interval"] == "1d"
        assert call_args[1]["period"] == "60d"

        # Verify result is the DataFrame
        assert result is not None
        assert len(result) == 2

    def test_fetch_market_data_uses_yahoo_fetcher(self, trader):
        """V2: _fetch_market_data uses HybridFetcher (Yahoo Finance)."""
        mock_fetcher = MagicMock()
        mock_df = pd.DataFrame(
            {
                "open": [100.0],
                "high": [102.0],
                "low": [99.0],
                "close": [101.0],
                "volume": [1000],
            }
        )
        mock_fetcher.fetch.return_value = mock_df
        trader.fetcher = mock_fetcher

        result = trader._fetch_market_data("BTC-USD", interval="4h", period="30d")

        # Verify fetch was called correctly
        mock_fetcher.fetch.assert_called_once_with(
            "BTC-USD", interval="4h", period="30d"
        )
        assert result is not None


# ===========================================================================
# TestProtectiveStop
# ===========================================================================


class TestProtectiveStop:
    """Test _place_protective_stop and related logic."""

    def test_place_protective_stop_dry_run(self, trader, sample_position):
        """In dry_run mode, _place_protective_stop returns True without placing order."""
        mock_contract = MagicMock()
        result = trader._place_protective_stop(sample_position, mock_contract)
        assert result is True

    def test_place_protective_stop_no_order_manager(self, sample_position):
        """Without order_manager, _place_protective_stop returns False."""
        trader = IBKRLiveTrader(dry_run=False)
        trader.order_manager = None
        mock_contract = MagicMock()
        result = trader._place_protective_stop(sample_position, mock_contract)
        assert result is False

    def test_place_protective_stop_success(self, sample_position):
        """Successful protective stop placement updates sl_order_id."""
        trader = IBKRLiveTrader(dry_run=False)
        mock_om = MagicMock()
        mock_om.create_order.return_value = 999  # New SL order ID
        trader.order_manager = mock_om

        mock_contract = MagicMock()
        sample_position.sl_order_id = 0  # No existing SL
        sample_position.current_stop = 144.0

        result = trader._place_protective_stop(sample_position, mock_contract)

        assert result is True
        assert sample_position.sl_order_id == 999

        # Verify the order request
        call_args = mock_om.create_order.call_args
        order_req = call_args[0][0]
        assert order_req.action == "SELL"  # Long position -> SELL stop
        assert order_req.quantity == int(sample_position.remaining_shares)
        assert order_req.stop_price == 144.0

    def test_place_protective_stop_short_position(self):
        """For short position, protective stop action should be BUY."""
        trader = IBKRLiveTrader(dry_run=False)
        mock_om = MagicMock()
        mock_om.create_order.return_value = 888
        trader.order_manager = mock_om

        position = IBPosition(
            symbol="AAPL",
            direction="short",
            entry_price=150.0,
            shares=10,
            atr=3.0,
            remaining_shares=10,
            current_stop=156.0,
        )

        mock_contract = MagicMock()
        result = trader._place_protective_stop(position, mock_contract)

        assert result is True
        order_req = mock_om.create_order.call_args[0][0]
        assert order_req.action == "BUY"  # Short position -> BUY stop

    def test_place_protective_stop_failure(self, sample_position):
        """When create_order returns None, _place_protective_stop returns False."""
        trader = IBKRLiveTrader(dry_run=False)
        mock_om = MagicMock()
        mock_om.create_order.return_value = None
        trader.order_manager = mock_om

        mock_contract = MagicMock()
        result = trader._place_protective_stop(sample_position, mock_contract)

        assert result is False

    def test_modify_stop_order_with_zero_sl_id_places_protective(self, trader):
        """When sl_order_id is 0 (falsy), _modify_stop_order should place new protective stop."""
        # Set up trader with mocked connector and order manager
        trader.dry_run = False
        mock_connector = MagicMock()
        mock_om = MagicMock()
        mock_om.create_order.return_value = 777
        trader.connector = mock_connector
        trader.order_manager = mock_om

        position = IBPosition(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            atr=3.0,
            sl_order_id=0,  # No SL order
            remaining_shares=10,
            current_stop=144.0,
        )

        result = trader._modify_stop_order(position, 145.0)

        assert result is True
        # Verify protective stop was placed (create_order should have been called)
        assert mock_om.create_order.called

    def test_modify_stop_order_with_none_sl_id_places_protective(self, trader):
        """When sl_order_id is None, _modify_stop_order should place new protective stop."""
        trader.dry_run = False
        mock_connector = MagicMock()
        mock_om = MagicMock()
        mock_om.create_order.return_value = 555
        trader.connector = mock_connector
        trader.order_manager = mock_om

        position = IBPosition(
            symbol="SAP.DE",
            direction="long",
            entry_price=200.0,
            shares=5,
            atr=4.0,
            sl_order_id=None,
            remaining_shares=5,
            current_stop=192.0,
        )

        result = trader._modify_stop_order(position, 195.0)

        assert result is True
        assert mock_om.create_order.called

    def test_modify_stop_order_dry_run(self, trader, sample_position):
        """In dry_run mode, _modify_stop_order returns True without modifying."""
        result = trader._modify_stop_order(sample_position, 146.0)
        assert result is True

    def test_modify_stop_order_success(self):
        """Successful stop modification through order manager."""
        trader = IBKRLiveTrader(dry_run=False)
        mock_om = MagicMock()
        # Mock order status as active
        mock_status = MagicMock()
        mock_status.status = "Submitted"
        mock_om.get_order_status.return_value = mock_status
        mock_om.modify_order.return_value = True
        trader.order_manager = mock_om

        position = IBPosition(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            atr=3.0,
            sl_order_id=101,
            remaining_shares=10,
            current_stop=144.0,
        )

        result = trader._modify_stop_order(position, 146.0)

        assert result is True
        mock_om.modify_order.assert_called_once_with(101, new_stop_price=146.0)

    def test_modify_stop_order_inactive_order(self):
        """When SL order is filled/cancelled, modification should fail."""
        trader = IBKRLiveTrader(dry_run=False)
        mock_om = MagicMock()
        mock_status = MagicMock()
        mock_status.status = "Filled"
        mock_om.get_order_status.return_value = mock_status
        trader.order_manager = mock_om

        position = IBPosition(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            atr=3.0,
            sl_order_id=101,
            remaining_shares=10,
            current_stop=144.0,
        )

        result = trader._modify_stop_order(position, 146.0)
        assert result is False


# ===========================================================================
# TestReconciliation
# ===========================================================================


class TestReconciliation:
    """Test _reconcile_ib_positions()."""

    def test_reconcile_dry_run_skips(self, trader):
        """In dry_run mode, reconciliation is skipped entirely."""
        trader.positions["AAPL"] = IBPosition(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            atr=3.0,
        )
        trader._reconcile_ib_positions()
        # Position should still be there (no reconciliation happened)
        assert "AAPL" in trader.positions

    def test_reconcile_removes_stale_positions(self):
        """State positions not in IB should be removed."""
        trader = IBKRLiveTrader(dry_run=False)
        mock_connector = MagicMock()
        mock_connector.account_id = "DU12345"
        mock_connector.get_positions.return_value = []  # IB has no positions
        trader.connector = mock_connector
        trader.state.account_id = "DU12345"

        # State has a position that IB doesn't
        trader.positions["AAPL"] = IBPosition(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            atr=3.0,
        )

        # Patch _save_state to avoid file I/O
        with patch.object(trader, "_save_state"):
            trader._reconcile_ib_positions()

        assert "AAPL" not in trader.positions

    def test_reconcile_adds_ib_positions_to_state(self):
        """IB positions not in state should be added with conservative defaults."""
        trader = IBKRLiveTrader(dry_run=False)
        mock_connector = MagicMock()
        mock_connector.account_id = "DU12345"

        # IB has a position that state doesn't know about
        mock_contract = MagicMock()
        mock_contract.symbol = "MSFT"
        mock_contract.secType = "STK"
        mock_contract.currency = "USD"

        mock_connector.get_positions.return_value = [
            {
                "symbol": "MSFT",
                "position": 50,
                "avg_cost": 400.0,
                "contract": mock_contract,
            }
        ]
        trader.connector = mock_connector
        trader.order_manager = MagicMock()
        trader.order_manager.create_order.return_value = 999
        trader.state.account_id = "DU12345"

        with patch.object(trader, "_save_state"):
            trader._reconcile_ib_positions()

        assert "MSFT" in trader.positions
        pos = trader.positions["MSFT"]
        assert pos.direction == "long"
        assert pos.shares == 50
        assert pos.entry_price == 400.0
        assert pos.state == "OPEN"
        assert pos.signal_quality == "UNKNOWN"
        assert pos.price_source == "IB_RECONCILE"

    def test_reconcile_caches_contract_info(self):
        """Reconciliation should populate _ib_contract_cache."""
        trader = IBKRLiveTrader(dry_run=False)
        mock_connector = MagicMock()
        mock_connector.account_id = "DU12345"

        mock_contract = MagicMock()
        mock_contract.symbol = "RWE"
        mock_contract.secType = "STK"
        mock_contract.currency = "EUR"

        mock_connector.get_positions.return_value = [
            {
                "symbol": "RWE",
                "position": 20,
                "avg_cost": 35.0,
                "contract": mock_contract,
            }
        ]
        trader.connector = mock_connector
        trader.order_manager = MagicMock()
        trader.order_manager.create_order.return_value = 123
        trader.state.account_id = "DU12345"

        with patch.object(trader, "_save_state"):
            trader._reconcile_ib_positions()

        assert "RWE" in trader._ib_contract_cache
        cached = trader._ib_contract_cache["RWE"]
        assert cached["currency"] == "EUR"
        assert cached["symbol"] == "RWE"
        assert cached["exchange"] == "SMART"

    def test_reconcile_places_protective_stop_for_new_positions(self):
        """Reconciliation should place protective stops for newly discovered positions."""
        trader = IBKRLiveTrader(dry_run=False)
        mock_connector = MagicMock()
        mock_connector.account_id = "DU12345"

        mock_contract = MagicMock()
        mock_contract.symbol = "TSLA"
        mock_contract.secType = "STK"
        mock_contract.currency = "USD"

        mock_connector.get_positions.return_value = [
            {
                "symbol": "TSLA",
                "position": 10,
                "avg_cost": 250.0,
                "contract": mock_contract,
            }
        ]

        mock_om = MagicMock()
        mock_om.create_order.return_value = 444  # SL order ID
        trader.connector = mock_connector
        trader.order_manager = mock_om
        trader.state.account_id = "DU12345"

        with patch.object(trader, "_save_state"):
            trader._reconcile_ib_positions()

        # Verify create_order was called (protective stop placed)
        assert mock_om.create_order.called
        # Position should have updated sl_order_id
        assert trader.positions["TSLA"].sl_order_id == 444

    def test_reconcile_rejects_live_account(self):
        """Reconciliation should log critical error for live (non-DU) accounts.

        The RuntimeError is raised inside a try/except in _reconcile_ib_positions,
        so it is caught internally and logged, not propagated. We verify by checking
        that no positions are added (reconciliation aborted).
        """
        trader = IBKRLiveTrader(dry_run=False)
        mock_connector = MagicMock()
        mock_connector.account_id = "U12345"  # Live account (no DU prefix)
        mock_connector.get_positions.return_value = [
            {
                "symbol": "AAPL",
                "position": 10,
                "avg_cost": 150.0,
                "contract": MagicMock(),
            }
        ]
        trader.connector = mock_connector

        # Should not crash, but should refuse to reconcile
        trader._reconcile_ib_positions()

        # No positions should have been added
        assert len(trader.positions) == 0

    def test_reconcile_short_position_detected(self):
        """Negative IB position should be detected as short."""
        trader = IBKRLiveTrader(dry_run=False)
        mock_connector = MagicMock()
        mock_connector.account_id = "DU12345"

        mock_contract = MagicMock()
        mock_contract.symbol = "SOXS"
        mock_contract.secType = "STK"
        mock_contract.currency = "USD"

        mock_connector.get_positions.return_value = [
            {
                "symbol": "SOXS",
                "position": -15,  # Short position
                "avg_cost": 10.0,
                "contract": mock_contract,
            }
        ]
        trader.connector = mock_connector
        trader.order_manager = MagicMock()
        trader.order_manager.create_order.return_value = 555
        trader.state.account_id = "DU12345"

        with patch.object(trader, "_save_state"):
            trader._reconcile_ib_positions()

        pos = trader.positions["SOXS"]
        assert pos.direction == "short"
        assert pos.shares == 15


# ===========================================================================
# TestStatePersistence
# ===========================================================================


class TestStatePersistence:
    """Test state save and load round-trip."""

    def test_save_and_load_round_trip(self, tmp_path, sample_position, sample_trade):
        """Save state and load it back; positions and trades should match."""
        state_file = tmp_path / "test_state.json"

        trader = IBKRLiveTrader(dry_run=True)
        trader.positions["AAPL"] = sample_position
        trader.trades.append(sample_trade)
        trader.state.equity = 10500.0
        trader.state.total_trades = 1
        trader.state.winning_trades = 1

        # Patch file paths and save
        with patch("paper_trader_ib_live.IB_LIVE_STATE_FILE", state_file):
            trader._save_state()

        assert state_file.exists()

        # Load into a new trader
        trader2 = IBKRLiveTrader(dry_run=True)
        with (
            patch("paper_trader_ib_live.IB_LIVE_STATE_FILE", state_file),
            patch("paper_trader_ib_live.safe_read_json") as mock_read,
        ):
            # Read the actual file for round-trip
            with open(state_file) as f:
                mock_read.return_value = json.load(f)
            trader2._load_state()

        assert "AAPL" in trader2.positions
        loaded_pos = trader2.positions["AAPL"]
        assert loaded_pos.entry_price == 150.0
        assert loaded_pos.shares == 10
        assert loaded_pos.direction == "long"
        assert loaded_pos.signal_quality == "GOOD"
        assert loaded_pos.state == "OPEN"

        assert len(trader2.trades) == 1
        assert trader2.trades[0].symbol == "AAPL"
        assert trader2.trades[0].net_pnl == 48.0

        assert trader2.state.equity == 10500.0
        assert trader2.state.total_trades == 1

    def test_load_state_missing_file(self, tmp_path, trader):
        """Loading from non-existent file should not crash."""
        fake_path = tmp_path / "nonexistent.json"
        with patch("paper_trader_ib_live.IB_LIVE_STATE_FILE", fake_path):
            trader._load_state()
        # Should still have empty state
        assert len(trader.positions) == 0
        assert len(trader.trades) == 0

    def test_load_state_corrupt_file(self, tmp_path, trader):
        """Loading corrupt state file should not crash (graceful fallback)."""
        state_file = tmp_path / "corrupt.json"
        state_file.write_text("{invalid json!!!}")

        with (
            patch("paper_trader_ib_live.IB_LIVE_STATE_FILE", state_file),
            patch("paper_trader_ib_live.safe_read_json", return_value=None),
        ):
            trader._load_state()

        # Should still have empty state
        assert len(trader.positions) == 0

    def test_load_state_validates_position_state(self, tmp_path):
        """Invalid position state values should default to OPEN."""
        state_data = {
            "equity": 10000.0,
            "positions": {
                "AAPL": {
                    "symbol": "AAPL",
                    "direction": "long",
                    "entry_price": 150.0,
                    "shares": 10,
                    "atr": 3.0,
                    "state": "INVALID_STATE",  # Invalid state
                    "remaining_shares": 10,
                }
            },
            "trades": [],
        }

        state_file = tmp_path / "state.json"
        state_file.write_text(json.dumps(state_data))

        trader = IBKRLiveTrader(dry_run=True)
        with (
            patch("paper_trader_ib_live.IB_LIVE_STATE_FILE", state_file),
            patch("paper_trader_ib_live.safe_read_json", return_value=state_data),
        ):
            trader._load_state()

        assert trader.positions["AAPL"].state == "OPEN"

    def test_save_state_creates_backup(self, tmp_path):
        """Saving state should create a timestamped .backup file if state already exists."""
        state_file = tmp_path / "paper_trading_ib_live.json"

        # Create initial state file
        state_file.write_text('{"old": "data"}')

        trader = IBKRLiveTrader(dry_run=True)

        with patch("paper_trader_ib_live.IB_LIVE_STATE_FILE", state_file):
            trader._save_state()

        # Check for timestamped backup file (pattern: paper_trading_ib_live.{timestamp}.backup)
        backups = list(tmp_path.glob("paper_trading_ib_live.*.backup"))
        assert len(backups) == 1
        backup_content = backups[0].read_text()
        assert '"old"' in backup_content


# ===========================================================================
# TestDataclasses
# ===========================================================================


class TestDataclasses:
    """Test dataclass construction and serialization."""

    def test_position_state_enum_values(self):
        """PositionState enum should have expected values."""
        assert PositionState.PENDING.value == "PENDING"
        assert PositionState.OPEN.value == "OPEN"
        assert PositionState.PARTIAL.value == "PARTIAL"
        assert PositionState.CLOSED.value == "CLOSED"

    def test_ib_position_defaults(self):
        """IBPosition should have sensible defaults."""
        pos = IBPosition(
            symbol="TEST",
            direction="long",
            entry_price=100.0,
            shares=5,
            atr=2.0,
        )
        assert pos.state == "PENDING"
        assert pos.at_breakeven is False
        assert pos.partial_exit_done is False
        assert pos.remaining_shares == 0.0
        assert pos.entry_commission == 0.0

    def test_ib_position_serialization(self, sample_position):
        """IBPosition should be serializable via asdict."""
        d = asdict(sample_position)
        assert d["symbol"] == "AAPL"
        assert d["entry_price"] == 150.0
        assert isinstance(d, dict)

    def test_completed_trade_serialization(self, sample_trade):
        """CompletedTrade should be serializable via asdict."""
        d = asdict(sample_trade)
        assert d["exit_reason"] == "TARGET"
        assert d["net_pnl"] == 48.0

    def test_ib_live_state_defaults(self):
        """IBLiveState should have empty defaults."""
        state = IBLiveState()
        assert state.equity == 0.0
        assert state.positions == {}
        assert state.trades == []
        assert state.consecutive_losses == 0
        assert state.daily_loss_triggered is False

    def test_ib_live_state_serialization(self):
        """IBLiveState should be serializable via asdict."""
        state = IBLiveState(equity=10000.0, total_trades=5, winning_trades=3)
        d = asdict(state)
        assert d["equity"] == 10000.0
        assert d["total_trades"] == 5


# ===========================================================================
# TestTraderInit
# ===========================================================================


class TestTraderInit:
    """Test IBKRLiveTrader initialization."""

    def test_default_init(self, trader):
        """Trader should initialize with expected defaults."""
        assert trader.dry_run is True
        assert trader.scan_only is False
        assert trader.connector is None
        assert trader.order_manager is None
        assert isinstance(trader.positions, dict)
        assert isinstance(trader.trades, list)
        assert len(trader.positions) == 0
        assert len(trader.trades) == 0

    def test_custom_init_params(self):
        """Trader should accept custom parameters."""
        t = IBKRLiveTrader(
            host="10.0.0.1",
            port=4001,
            client_id=5,
            scan_interval=120,
            trailing_interval=30,
            dry_run=True,
            scan_only=True,
        )
        assert t.host == "10.0.0.1"
        assert t.port == 4001
        assert t.client_id == 5
        assert t.scan_interval == 120
        assert t.trailing_interval == 30
        assert t.scan_only is True

    def test_caches_initialized_empty(self, trader):
        """All caches should start empty."""
        assert trader._contract_cache == {}
        assert trader._ib_contract_cache == {}
        assert trader._historical_cache == {}

    def test_is_connected_without_connector(self, trader):
        """is_connected() should return falsy when no connector is set."""
        assert not trader.is_connected()


# ===========================================================================
# TestStabilityFeatures - Tests for 2026-02-03 stability fixes
# ===========================================================================


class TestStabilityFeatures:
    """Test stability features added to prevent daemon crashes."""

    def test_is_connection_healthy_no_connector(self, trader):
        """is_connection_healthy() should return False when no connector."""
        assert trader.is_connection_healthy() is False

    def test_is_connection_healthy_uses_connector_method(self):
        """is_connection_healthy() should use connector.is_connection_alive()."""
        trader = IBKRLiveTrader(dry_run=True)
        mock_connector = MagicMock()
        mock_connector.is_connection_alive.return_value = True
        trader.connector = mock_connector

        result = trader.is_connection_healthy()

        assert result is True
        mock_connector.is_connection_alive.assert_called_once()

    def test_is_connection_healthy_handles_exception(self):
        """is_connection_healthy() should return False on exception."""
        trader = IBKRLiveTrader(dry_run=True)
        mock_connector = MagicMock()
        mock_connector.is_connection_alive.side_effect = Exception("Connection error")
        trader.connector = mock_connector

        result = trader.is_connection_healthy()

        assert result is False

    def test_disconnect_handles_exception(self):
        """disconnect() should not crash on exception."""
        trader = IBKRLiveTrader(dry_run=True)
        mock_connector = MagicMock()
        mock_connector.disconnect.side_effect = Exception("Disconnect error")
        trader.connector = mock_connector

        # Should not raise
        trader.disconnect()

    def test_heartbeat_includes_status_param(self, tmp_path):
        """_write_heartbeat() should accept status parameter."""
        trader = IBKRLiveTrader(dry_run=True)
        heartbeat_file = tmp_path / "heartbeat_test.json"

        with patch("paper_trader_ib_live.HEARTBEAT_FILE", heartbeat_file):
            trader._write_heartbeat(status="reconnecting")

        data = json.loads(heartbeat_file.read_text())
        assert data["status"] == "reconnecting"

    def test_heartbeat_includes_error_param(self, tmp_path):
        """_write_heartbeat() should include error message when provided."""
        trader = IBKRLiveTrader(dry_run=True)
        heartbeat_file = tmp_path / "heartbeat_test.json"

        with patch("paper_trader_ib_live.HEARTBEAT_FILE", heartbeat_file):
            trader._write_heartbeat(status="error", error="Test error message")

        data = json.loads(heartbeat_file.read_text())
        assert data["status"] == "error"
        assert data["error"] == "Test error message"

    def test_heartbeat_truncates_long_errors(self, tmp_path):
        """_write_heartbeat() should truncate error messages longer than 200 chars."""
        trader = IBKRLiveTrader(dry_run=True)
        heartbeat_file = tmp_path / "heartbeat_test.json"
        long_error = "X" * 500

        with patch("paper_trader_ib_live.HEARTBEAT_FILE", heartbeat_file):
            trader._write_heartbeat(status="error", error=long_error)

        data = json.loads(heartbeat_file.read_text())
        assert len(data["error"]) == 200

    def test_heartbeat_includes_client_id(self, tmp_path):
        """_write_heartbeat() should include client_id for debugging."""
        trader = IBKRLiveTrader(dry_run=True, client_id=99)
        heartbeat_file = tmp_path / "heartbeat_test.json"

        with patch("paper_trader_ib_live.HEARTBEAT_FILE", heartbeat_file):
            trader._write_heartbeat()

        data = json.loads(heartbeat_file.read_text())
        assert data["client_id"] == 99
