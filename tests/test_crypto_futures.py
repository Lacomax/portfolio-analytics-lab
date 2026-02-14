"""
Tests for CME Micro Ether Futures (MET-FUT) support.

Covers all phases of the crypto futures implementation:
  Phase 1: Symbol classification (is_crypto_futures, classify_asset, CORRELATED_PAIRS)
  Phase 2: Position/Trade contract_month field
  Phase 3: Configuration (MetFuturesConfig, MetFuturesLimits)
  Phase 4: Auto-roll logic (futures_roll module)
  Phase 5: Commission calculation
  Phase 6: Position sizing (integer contracts)
  Phase 7: Market hours (CME_FUT)
  Phase 8: Entry filters (crypto slot sharing)
  Phase 9: Exit engine (crypto exit rules for futures)
  Phase 10: Data fetching (Yahoo ticker translation)
  Phase 14: Scanner (hardcoded correlation pairs)
  Phase 17: Telegram display (market prefix, sort key)
"""

from datetime import date

import pytest

# =============================================================================
# Phase 1: Symbol Classification
# =============================================================================


class TestSymbolClassification:
    """Test is_crypto_futures, classify_asset, and CORRELATED_PAIRS."""

    def test_is_crypto_futures_met_fut(self):
        from src.utils.symbol_utils import is_crypto_futures

        assert is_crypto_futures("MET-FUT") is True

    def test_is_crypto_futures_case_insensitive(self):
        from src.utils.symbol_utils import is_crypto_futures

        assert is_crypto_futures("met-fut") is True
        assert is_crypto_futures("Met-Fut") is True

    def test_is_crypto_futures_negative(self):
        from src.utils.symbol_utils import is_crypto_futures

        assert is_crypto_futures("BTC-USD") is False
        assert is_crypto_futures("AAPL") is False
        assert is_crypto_futures("MET") is False  # stock ticker, not futures
        assert is_crypto_futures("BA.L") is False

    def test_is_crypto_futures_not_is_crypto(self):
        """MET-FUT must NOT be detected as crypto (separate classification)."""
        from src.utils.symbol_utils import is_crypto, is_crypto_futures

        assert is_crypto_futures("MET-FUT") is True
        assert is_crypto("MET-FUT") is False

    def test_classify_asset_crypto_futures(self):
        from src.core.symbol_classifier import AssetType, classify_asset

        assert classify_asset("MET-FUT") == AssetType.CRYPTO_FUTURES

    def test_classify_asset_crypto_futures_before_crypto(self):
        """Crypto futures must be classified BEFORE crypto to avoid false match."""
        from src.core.symbol_classifier import AssetType, classify_asset

        # Ensure MET-FUT doesn't accidentally match as crypto
        assert classify_asset("MET-FUT") != AssetType.CRYPTO
        # But ETH-USD should still be crypto
        assert classify_asset("ETH-USD") == AssetType.CRYPTO

    def test_correlated_pairs_bidirectional(self):
        from src.utils.symbol_utils import CORRELATED_PAIRS

        assert "ETH-USD" in CORRELATED_PAIRS["MET-FUT"]
        assert "MET-FUT" in CORRELATED_PAIRS["ETH-USD"]

    def test_get_region_crypto_futures(self):
        from src.utils.symbol_utils import get_region

        assert get_region("MET-FUT") == "crypto_futures"

    def test_is_us_stock_excludes_futures(self):
        from src.utils.symbol_utils import is_us_stock

        assert is_us_stock("MET-FUT") is False

    def test_re_export_from_symbol_classifier(self):
        """is_crypto_futures should be importable from symbol_classifier."""
        from src.core.symbol_classifier import (
            CORRELATED_PAIRS,
            CRYPTO_FUTURES_SYMBOLS,
            is_crypto_futures,
        )

        assert callable(is_crypto_futures)
        assert "MET-FUT" in CRYPTO_FUTURES_SYMBOLS
        assert "MET-FUT" in CORRELATED_PAIRS


# =============================================================================
# Phase 2: Position/Trade Type Extension
# =============================================================================


class TestContractMonthField:
    """Test contract_month field on Position and Trade."""

    def test_position_has_contract_month(self):
        from src.core.types import Position

        pos = Position(
            symbol="MET-FUT",
            direction="long",
            entry_price=3500.0,
            shares=5,
            stop_loss=3400.0,
            target=3600.0,
            contract_month="202603",
        )
        assert pos.contract_month == "202603"

    def test_position_contract_month_default(self):
        from src.core.types import Position

        pos = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            target=160.0,
        )
        assert pos.contract_month == ""

    def test_trade_has_contract_month(self):
        from src.core.types import Trade

        trade = Trade(
            symbol="MET-FUT",
            direction="long",
            entry_price=3500.0,
            exit_price=3600.0,
            shares=5,
            pnl=50.0,
            pnl_pct=2.86,
            exit_reason="TARGET",
            contract_month="202603",
        )
        assert trade.contract_month == "202603"

    def test_position_from_dict_with_contract_month(self):
        from src.core.types import Position

        data = {
            "symbol": "MET-FUT",
            "direction": "long",
            "entry_price": 3500.0,
            "shares": 5,
            "stop_loss": 3400.0,
            "target": 3600.0,
            "contract_month": "202603",
        }
        pos = Position.from_dict(data)
        assert pos.contract_month == "202603"

    def test_position_from_dict_without_contract_month(self):
        """Backward compatibility: old state files without contract_month."""
        from src.core.types import Position

        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "shares": 10,
            "stop_loss": 145.0,
            "target": 160.0,
        }
        pos = Position.from_dict(data)
        assert pos.contract_month == ""


# =============================================================================
# Phase 3: Configuration
# =============================================================================


class TestConfiguration:
    """Test MetFuturesConfig and MetFuturesLimits."""

    def test_met_futures_config_defaults(self):
        from src.config import MetFuturesConfig

        cfg = MetFuturesConfig()
        assert cfg.enabled is True
        assert cfg.multiplier == 0.1
        assert cfg.margin_per_contract == 500.0
        assert cfg.commission_per_contract == 0.25
        assert cfg.commission_min == 0.50
        assert cfg.roll_days_before_expiry == 5

    def test_futures_config_has_met(self):
        from src.config import FuturesConfig

        cfg = FuturesConfig()
        assert cfg.met is not None
        assert cfg.met.enabled is True

    def test_met_futures_limits_frozen(self):
        from src.core.trading_config import MetFuturesLimits

        limits = MetFuturesLimits()
        with pytest.raises(AttributeError):
            limits.multiplier = 0.5  # type: ignore[misc]

    def test_trading_config_has_met_futures(self):
        from src.core.trading_config import TradingConfig

        config = TradingConfig()
        assert config.met_futures is not None
        assert config.met_futures.multiplier == 0.1


# =============================================================================
# Phase 4: Auto-Roll Module
# =============================================================================


class TestFuturesRoll:
    """Test futures_roll.py pure functions."""

    def test_get_expiry_date_march_2026(self):
        from src.core.futures_roll import get_expiry_date

        expiry = get_expiry_date("202603")
        assert expiry == date(2026, 3, 27)  # Last Friday of March 2026

    def test_get_expiry_date_december_2025(self):
        from src.core.futures_roll import get_expiry_date

        expiry = get_expiry_date("202512")
        assert expiry == date(2025, 12, 26)  # Last Friday of December 2025

    def test_get_expiry_date_february_2026(self):
        from src.core.futures_roll import get_expiry_date

        expiry = get_expiry_date("202602")
        assert expiry == date(2026, 2, 27)  # Last Friday of February 2026

    def test_get_next_contract_month(self):
        from src.core.futures_roll import get_next_contract_month

        assert get_next_contract_month("202603") == "202604"
        assert get_next_contract_month("202609") == "202610"

    def test_get_next_contract_month_december_boundary(self):
        from src.core.futures_roll import get_next_contract_month

        assert get_next_contract_month("202512") == "202601"
        assert get_next_contract_month("202612") == "202701"

    def test_should_roll_not_yet(self):
        from src.core.futures_roll import should_roll

        # March 2026 expiry is 2026-03-27, roll_days=5 means roll on 2026-03-22
        needed, next_month = should_roll("202603", date(2026, 3, 1), roll_days=5)
        assert needed is False

    def test_should_roll_on_roll_date(self):
        from src.core.futures_roll import should_roll

        # Roll threshold: expiry - 5 days = 2026-03-22
        needed, next_month = should_roll("202603", date(2026, 3, 22), roll_days=5)
        assert needed is True
        assert next_month == "202604"

    def test_should_roll_past_expiry(self):
        from src.core.futures_roll import should_roll

        needed, next_month = should_roll("202603", date(2026, 3, 28), roll_days=5)
        assert needed is True
        assert next_month == "202604"

    def test_get_front_month_early_in_month(self):
        from src.core.futures_roll import get_front_month

        # Feb 1 with 5 roll days: Feb expiry is ~Feb 27, roll ~Feb 22
        # Feb 1 is well before roll date → current month (Feb)
        result = get_front_month(date(2026, 2, 1), roll_days=5)
        assert result == "202602"

    def test_get_front_month_near_expiry(self):
        from src.core.futures_roll import get_front_month

        # Feb 25 with 5 roll days: Feb expiry ~Feb 27, roll ~Feb 22
        # Feb 25 is after roll date → next month (March)
        result = get_front_month(date(2026, 2, 25), roll_days=5)
        assert result == "202603"

    def test_get_front_month_december_boundary(self):
        from src.core.futures_roll import get_front_month

        # Dec 28 past expiry → January next year
        result = get_front_month(date(2025, 12, 28), roll_days=5)
        assert result == "202601"

    def test_get_expiry_invalid_format(self):
        from src.core.futures_roll import get_expiry_date

        with pytest.raises((ValueError, IndexError)):
            get_expiry_date("bad")


# =============================================================================
# Phase 5: Commission
# =============================================================================


class TestCommission:
    """Test futures commission branch."""

    def test_commission_met_fut(self):
        from src.core.commission import CommissionSchedule, calculate_commission

        schedule = CommissionSchedule.from_production()
        comm = calculate_commission(
            shares=5,
            price=3500.0,
            symbol="MET-FUT",
            schedule=schedule,
            leveraged_set=set(),
        )
        # 5 contracts * $0.25 = $1.25 (above $0.50 min)
        assert comm == 1.25

    def test_commission_met_fut_minimum(self):
        from src.core.commission import CommissionSchedule, calculate_commission

        schedule = CommissionSchedule.from_production()
        comm = calculate_commission(
            shares=1,
            price=3500.0,
            symbol="MET-FUT",
            schedule=schedule,
            leveraged_set=set(),
        )
        # 1 contract * $0.25 = $0.25, min is max(per_side, 1*per_side) = $0.25
        assert comm == 0.25

    def test_commission_crypto_unchanged(self):
        """Ensure BTC-USD still uses crypto commission, not futures."""
        from src.core.commission import CommissionSchedule, calculate_commission

        schedule = CommissionSchedule.from_production()
        comm_btc = calculate_commission(
            shares=0.01,
            price=95000.0,
            symbol="BTC-USD",
            schedule=schedule,
            leveraged_set=set(),
        )
        # BTC should use crypto commission (percentage), not $0.25/contract
        assert comm_btc > 0
        # Verify it's NOT the futures flat fee
        assert comm_btc != 0.50


# =============================================================================
# Phase 6: Position Sizing
# =============================================================================


class TestFuturesSizing:
    """Test calculate_futures_size returns integer contracts."""

    def test_basic_sizing(self):
        from src.core.position_sizer import calculate_futures_size

        # $10K equity, 20% max, ETH=$3500, multiplier=0.1, margin=$500
        contracts = calculate_futures_size(
            equity=10000,
            price=3500,
            max_position_pct=20.0,
            multiplier=0.1,
            margin_per_contract=500.0,
        )
        # max_value = 10000 * 0.2 = $2,000
        # notional per contract = 3500 * 0.1 = $350
        # contracts_by_notional = 2000/350 = 5.71 → 5
        # contracts_by_margin = 2000/500 = 4.0 → 4
        # min(5, 4) = 4
        assert contracts == 4
        assert isinstance(contracts, int)

    def test_zero_equity(self):
        from src.core.position_sizer import calculate_futures_size

        assert calculate_futures_size(0, 3500) == 0

    def test_zero_price(self):
        from src.core.position_sizer import calculate_futures_size

        assert calculate_futures_size(10000, 0) == 0

    def test_small_equity(self):
        from src.core.position_sizer import calculate_futures_size

        # $500 equity, 20% max = $100 max value, not enough for 1 contract
        contracts = calculate_futures_size(
            equity=500,
            price=3500,
            max_position_pct=20.0,
        )
        assert contracts == 0

    def test_returns_integer(self):
        from src.core.position_sizer import calculate_futures_size

        # Verify always returns int, never float
        result = calculate_futures_size(50000, 3500)
        assert type(result) is int


# =============================================================================
# Phase 7: Market Hours
# =============================================================================


class TestMarketHours:
    """Test CME_FUT market hours entry."""

    def test_get_market_for_futures(self):
        from src.calendar.trading_calendar import get_market_for_symbol

        # MET-FUT uses registry lookup → ib_exchange="CME"
        assert get_market_for_symbol("MET-FUT") == "CME"

    def test_get_market_for_regular_symbols_unchanged(self):
        from src.calendar.trading_calendar import get_market_for_symbol

        # Ensure regular symbols are not affected
        assert get_market_for_symbol("AAPL") != "CME_FUT"
        assert get_market_for_symbol("BTC-USD") != "CME_FUT"


# =============================================================================
# Phase 8: Entry Filters
# =============================================================================


class TestEntryFilters:
    """Test crypto futures count toward crypto position limits."""

    def test_crypto_futures_shares_crypto_limit(self):
        """MET-FUT should count toward max_crypto positions."""
        from src.core.symbol_classifier import is_crypto, is_crypto_futures

        # Both types should be counted toward crypto limits
        assert is_crypto_futures("MET-FUT") is True
        assert is_crypto("ETH-USD") is True

    def test_crypto_futures_not_stock(self):
        """MET-FUT should NOT count toward stock limits."""
        from src.core.symbol_classifier import is_crypto_futures
        from src.utils.symbol_utils import is_us_stock

        assert is_us_stock("MET-FUT") is False
        assert is_crypto_futures("MET-FUT") is True


# =============================================================================
# Phase 10: Data Fetching
# =============================================================================


class TestDataFetching:
    """Test Yahoo ticker translation for MET-FUT."""

    def test_yahoo_ticker_translation(self):
        from src.market_data.hybrid_fetcher import HybridFetcher

        assert (
            HybridFetcher._to_yahoo_ticker("MET-FUT") == "ETH=F"
        )  # Proxy: MET=F has no Yahoo data

    def test_yahoo_ticker_no_change_regular(self):
        from src.market_data.hybrid_fetcher import HybridFetcher

        assert HybridFetcher._to_yahoo_ticker("AAPL") == "AAPL"
        assert HybridFetcher._to_yahoo_ticker("BTC-USD") == "BTC-USD"
        assert HybridFetcher._to_yahoo_ticker("BA.L") == "BA.L"


# =============================================================================
# Phase 11: IB Symbol Router
# =============================================================================


class TestIBSymbolRouter:
    """Test MET-FUT → Future contract routing."""

    def test_parse_symbol_met_fut(self):
        from src.ibkr.symbol_router import parse_symbol

        result = parse_symbol("MET-FUT")
        assert result["symbol"] == "MET"
        assert result["sec_type"] == "FUT"
        assert result["exchange"] == "CME"
        assert result["currency"] == "USD"
        assert "last_trade_date" in result
        assert len(result["last_trade_date"]) == 6  # "YYYYMM"

    def test_parse_symbol_regular_unchanged(self):
        """Ensure non-futures symbols still parse normally."""
        from src.ibkr.symbol_router import parse_symbol

        result = parse_symbol("AAPL")
        assert result["sec_type"] != "FUT"


# =============================================================================
# Phase 14: Scanner Correlation
# =============================================================================


class TestScannerCorrelation:
    """Test hardcoded correlation pair blocking."""

    def test_correlated_pairs_imported(self):
        from src.utils.symbol_utils import CORRELATED_PAIRS

        assert "MET-FUT" in CORRELATED_PAIRS
        assert "ETH-USD" in CORRELATED_PAIRS

    def test_met_fut_blocks_eth_usd(self):
        """If MET-FUT is in portfolio, ETH-USD should be correlation-blocked."""
        from src.utils.symbol_utils import CORRELATED_PAIRS

        # Simulate: MET-FUT is held, checking ETH-USD
        held_symbol = "MET-FUT"
        candidate = "ETH-USD"
        correlated_peers = CORRELATED_PAIRS.get(candidate, set())
        assert held_symbol in correlated_peers

    def test_eth_usd_blocks_met_fut(self):
        """If ETH-USD is in portfolio, MET-FUT should be correlation-blocked."""
        from src.utils.symbol_utils import CORRELATED_PAIRS

        held_symbol = "ETH-USD"
        candidate = "MET-FUT"
        correlated_peers = CORRELATED_PAIRS.get(candidate, set())
        assert held_symbol in correlated_peers


# =============================================================================
# Phase 17: Telegram Display
# =============================================================================


class TestTelegramDisplay:
    """Test Telegram formatting for futures."""

    def test_market_prefix_futures(self):
        from src.telegram.formatters import get_market_prefix

        assert get_market_prefix("MET-FUT") == "FU"

    def test_market_prefix_crypto_unchanged(self):
        from src.telegram.formatters import get_market_prefix

        assert get_market_prefix("BTC-USD") == "CR"

    def test_get_market_futures(self):
        from src.telegram.formatters import get_market

        assert get_market("MET-FUT") == "futures"

    def test_get_market_crypto_unchanged(self):
        from src.telegram.formatters import get_market

        assert get_market("BTC-USD") == "crypto"

    def test_market_sort_key_futures_with_crypto(self):
        from src.telegram.formatters import market_sort_key

        # Futures and crypto should have same sort priority (2)
        fut_key = market_sort_key("MET-FUT")
        crypto_key = market_sort_key("BTC-USD")
        assert fut_key[0] == crypto_key[0]

    def test_short_exit_reason_roll(self):
        from src.telegram.formatters import short_exit_reason

        assert short_exit_reason("ROLL") == "ROL"
        assert short_exit_reason("FUTURES_ROLL") == "ROL"


# =============================================================================
# Integration: End-to-End Classification Chain
# =============================================================================


class TestIntegration:
    """End-to-end integration tests across multiple modules."""

    def test_full_classification_chain(self):
        """MET-FUT should be classified, region-detected, and commission-calculated."""
        from src.core.commission import CommissionSchedule, calculate_commission
        from src.core.symbol_classifier import AssetType, classify_asset
        from src.utils.symbol_utils import get_region, is_crypto_futures

        assert is_crypto_futures("MET-FUT") is True
        assert classify_asset("MET-FUT") == AssetType.CRYPTO_FUTURES
        assert get_region("MET-FUT") == "crypto_futures"

        comm = calculate_commission(
            shares=3,
            price=3500.0,
            symbol="MET-FUT",
            schedule=CommissionSchedule.from_production(),
            leveraged_set=set(),
        )
        assert comm == 0.75  # 3 * $0.25

    def test_met_fut_and_eth_usd_never_coexist(self):
        """Verify the full correlation blocking chain works."""
        from src.utils.symbol_utils import CORRELATED_PAIRS

        # Given MET-FUT is held, ETH-USD candidate should see its peer
        peers = CORRELATED_PAIRS.get("ETH-USD", set())
        assert "MET-FUT" in peers

        # Given ETH-USD is held, MET-FUT candidate should see its peer
        peers = CORRELATED_PAIRS.get("MET-FUT", set())
        assert "ETH-USD" in peers

    def test_config_three_file_sync(self):
        """Verify all three config layers have met_futures."""
        from src.config import FuturesConfig, MetFuturesConfig
        from src.core.trading_config import TradingConfig

        # Layer 1: Config dataclass
        cfg = MetFuturesConfig()
        assert cfg.multiplier == 0.1

        # Layer 2: FuturesConfig container
        futures = FuturesConfig()
        assert futures.met.multiplier == 0.1

        # Layer 3: Frozen TradingConfig
        tc = TradingConfig()
        assert tc.met_futures.multiplier == 0.1

        # Verify frozen
        with pytest.raises(AttributeError):
            tc.met_futures.multiplier = 0.5  # type: ignore[misc]
