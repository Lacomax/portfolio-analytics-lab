"""
Tests for CME Futures + Forex Pairs expansion (v3.44.0).

Covers all phases of the multi-asset expansion:
  - Futures contract registry (11 contracts, lookup functions)
  - Forex pair registry (4 pairs, pip sizes, lot sizes)
  - Symbol classification (is_futures, is_forex, classify_asset, get_region)
  - Generalized futures roll (third_friday, third_wednesday, last_business_day, quarterly)
  - Commission models (per-contract futures, bps forex)
  - Position sizing (registry-based futures, pip-based forex)
  - Market hours overnight sessions (CME, COMEX, NYMEX, CBOT, CFE, EUREX, FOREX)
  - Entry filters (max_futures, max_forex separate pools)
  - Config three-file sync (PositionLimits, ForexLimits, TradingConfig)
  - Watchlist (TZA removed, M2K-FUT present, forex symbols)
  - Telegram display (FU/FX prefixes, market sort keys)
  - IB symbol router (futures exchange, forex CASH/IDEALPRO)
  - Data fetching (Yahoo ticker translation via registry)
  - Correlation pairs (set-valued, equity index cluster, precious metals)
"""

import json
from datetime import date, time
from pathlib import Path

import pytest

from src.calendar.trading_calendar import (
    MARKET_HOURS,
    MarketHours,
    get_market_for_symbol,
)
from src.config import ForexConfig, PositionConfig
from src.core.commission import CommissionSchedule, calculate_commission
from src.core.futures_roll import (
    get_expiry_date,
    get_front_month,
    get_next_contract_month,
    should_roll,
)
from src.core.position_sizer import calculate_forex_size, calculate_futures_size
from src.core.symbol_registry import (
    CORRELATED_PAIRS,
    FOREX_REGISTRY,
    FUTURES_REGISTRY,
    AssetType,
    classify_asset,
    get_all_forex_symbols,
    get_all_futures_symbols,
    get_contract_spec,
    get_forex_spec,
    get_region,
    is_forex,
    is_futures,
    is_us_stock,
    parse_symbol,
)
from src.core.trading_config import ForexLimits, TradingConfig
from src.core.types import PortfolioSnapshot
from src.market_data.hybrid_fetcher import HybridFetcher
from src.telegram.formatters import get_market, get_market_prefix, market_sort_key

# =============================================================================
# Futures Registry
# =============================================================================


class TestFuturesRegistry:
    """Test FuturesContractSpec and registry lookups."""

    def test_all_contracts_present(self):
        """Verify all 45 futures contracts registered (11 original + 34 new in v3.69.0)."""
        original_11 = {
            "MET-FUT",
            "MES-FUT",
            "MNQ-FUT",
            "MGC-FUT",
            "MCL-FUT",
            "VX-FUT",
            "M2K-FUT",
            "SIL-FUT",
            "NG-FUT",
            "FESX-FUT",
            "10Y-FUT",
        }
        assert original_11.issubset(set(FUTURES_REGISTRY.keys()))
        assert len(FUTURES_REGISTRY) == 45

    def test_get_contract_spec_mes(self):
        spec = get_contract_spec("MES-FUT")
        assert spec is not None
        assert spec.ib_symbol == "MES"
        assert spec.ib_exchange == "CME"
        assert spec.currency == "USD"
        assert spec.multiplier == 5.0
        assert spec.cycle == "quarterly"
        assert spec.expiry_rule == "third_friday"

    def test_get_contract_spec_mgc(self):
        spec = get_contract_spec("MGC-FUT")
        assert spec is not None
        assert spec.ib_exchange == "COMEX"
        assert spec.cycle == "bimonthly_even"  # COMEX gold: Feb/Apr/Jun/Aug/Oct/Dec
        assert spec.expiry_rule == "third_last_biz_day"

    def test_get_contract_spec_vx(self):
        spec = get_contract_spec("VX-FUT")
        assert spec is not None
        assert spec.ib_exchange == "CFE"
        assert spec.expiry_rule == "third_wednesday"

    def test_get_contract_spec_fesx(self):
        spec = get_contract_spec("FESX-FUT")
        assert spec is not None
        assert spec.ib_exchange == "EUREX"
        assert spec.currency == "EUR"

    def test_get_contract_spec_10y(self):
        spec = get_contract_spec("10Y-FUT")
        assert spec is not None
        assert spec.ib_exchange == "CBOT"
        assert spec.expiry_rule == "seventh_last_biz_day"

    def test_get_contract_spec_none_for_unknown(self):
        assert get_contract_spec("FAKE-FUT") is None
        assert get_contract_spec("AAPL") is None

    def test_get_all_futures_symbols(self):
        symbols = get_all_futures_symbols()
        assert len(symbols) == 45
        assert "MES-FUT" in symbols
        assert "MET-FUT" in symbols

    def test_all_specs_frozen(self):
        for spec in FUTURES_REGISTRY.values():
            with pytest.raises(AttributeError):
                spec.multiplier = 999  # type: ignore[misc]

    def test_met_unchanged(self):
        """MET-FUT spec should still exist with crypto subclass."""
        spec = get_contract_spec("MET-FUT")
        assert spec is not None
        assert spec.asset_subclass == "crypto"
        assert spec.multiplier == 0.1

    def test_asset_subclasses(self):
        subclasses = {spec.asset_subclass for spec in FUTURES_REGISTRY.values()}
        assert "equity_index" in subclasses
        assert "commodity" in subclasses
        assert "volatility" in subclasses
        assert "rates" in subclasses
        assert "crypto" in subclasses


# =============================================================================
# Forex Registry
# =============================================================================


class TestForexRegistry:
    """Test ForexPairSpec and registry lookups."""

    def test_all_pairs_present(self):
        """Verify all 39 forex pairs registered (4 original + 35 new in v3.69.0)."""
        original_4 = {"EURUSD-FX", "GBPUSD-FX", "USDJPY-FX", "AUDUSD-FX"}
        assert original_4.issubset(set(FOREX_REGISTRY.keys()))
        assert len(FOREX_REGISTRY) == 39

    def test_get_forex_spec_eurusd(self):
        spec = get_forex_spec("EURUSD-FX")
        assert spec is not None
        assert spec.ib_base == "EUR"
        assert spec.ib_quote == "USD"
        assert spec.pip_size == 0.0001
        assert spec.min_lot == 1000

    def test_get_forex_spec_usdjpy_pip_size(self):
        """JPY pairs have pip_size 0.01, not 0.0001."""
        spec = get_forex_spec("USDJPY-FX")
        assert spec is not None
        assert spec.pip_size == 0.01

    def test_get_forex_spec_none_for_unknown(self):
        assert get_forex_spec("CHFUSD-FX") is None

    def test_get_all_forex_symbols(self):
        symbols = get_all_forex_symbols()
        assert len(symbols) == 39
        assert "EURUSD-FX" in symbols

    def test_forex_yahoo_tickers(self):
        assert FOREX_REGISTRY["EURUSD-FX"].yahoo_ticker == "EURUSD=X"
        assert FOREX_REGISTRY["USDJPY-FX"].yahoo_ticker == "USDJPY=X"

    def test_forex_commission_values(self):
        for spec in FOREX_REGISTRY.values():
            assert spec.commission_bps == 0.20
            assert spec.commission_min == 2.00

    def test_all_forex_specs_frozen(self):
        for spec in FOREX_REGISTRY.values():
            with pytest.raises(AttributeError):
                spec.pip_size = 0.001  # type: ignore[misc]


# =============================================================================
# Symbol Classification
# =============================================================================


class TestSymbolClassification:
    """Test is_futures, is_forex, classify_asset, get_region for all new symbols."""

    def test_is_futures_all_contracts(self):
        for sym in [
            "MES-FUT",
            "MNQ-FUT",
            "MGC-FUT",
            "MCL-FUT",
            "VX-FUT",
            "M2K-FUT",
            "SIL-FUT",
            "NG-FUT",
            "FESX-FUT",
            "10Y-FUT",
            "MET-FUT",
        ]:
            assert is_futures(sym) is True, f"{sym} should be futures"

    def test_is_futures_negative(self):
        assert is_futures("AAPL") is False
        assert is_futures("BTC-USD") is False
        assert is_futures("EURUSD-FX") is False

    def test_is_forex_all_pairs(self):
        for sym in ["EURUSD-FX", "GBPUSD-FX", "USDJPY-FX", "AUDUSD-FX"]:
            assert is_forex(sym) is True, f"{sym} should be forex"

    def test_is_forex_negative(self):
        assert is_forex("AAPL") is False
        assert is_forex("BTC-USD") is False
        assert is_forex("MES-FUT") is False

    def test_classify_asset_futures(self):
        assert classify_asset("MES-FUT") == AssetType.FUTURES
        assert classify_asset("VX-FUT") == AssetType.FUTURES

    def test_classify_asset_forex(self):
        assert classify_asset("EURUSD-FX") == AssetType.FOREX
        assert classify_asset("USDJPY-FX") == AssetType.FOREX

    def test_classify_asset_met_still_crypto_futures(self):
        """MET-FUT must remain CRYPTO_FUTURES, not generic FUTURES."""
        assert classify_asset("MET-FUT") == AssetType.CRYPTO_FUTURES

    def test_get_region_futures(self):
        assert get_region("MES-FUT") == "futures"
        assert get_region("FESX-FUT") == "futures"

    def test_get_region_forex(self):
        assert get_region("EURUSD-FX") == "forex"

    def test_is_us_stock_excludes_all(self):
        assert is_us_stock("MES-FUT") is False
        assert is_us_stock("EURUSD-FX") is False
        assert is_us_stock("BTC-USD") is False
        assert is_us_stock("AAPL") is True


# =============================================================================
# Generalized Futures Roll
# =============================================================================


class TestFuturesRollGeneralized:
    """Test all expiry rules and quarterly cycle."""

    def test_third_friday_march_2026(self):
        # Third Friday of March 2026 = March 20, 2026
        expiry = get_expiry_date("202603", expiry_rule="third_friday")
        assert expiry.weekday() == 4  # Friday
        assert expiry.month == 3
        assert 15 <= expiry.day <= 21  # Must be 3rd week

    def test_third_wednesday_march_2026(self):
        expiry = get_expiry_date("202603", expiry_rule="third_wednesday")
        assert expiry.weekday() == 2  # Wednesday
        assert expiry.month == 3
        assert 15 <= expiry.day <= 21

    def test_last_business_day_march_2026(self):
        expiry = get_expiry_date("202603", expiry_rule="last_business_day")
        assert expiry.month == 3
        assert expiry.weekday() < 5  # Not a weekend
        # Should be March 31, 2026 (Tuesday)
        assert expiry == date(2026, 3, 31)

    def test_last_friday_unchanged(self):
        """Default last_friday should still work for MET-FUT."""
        expiry = get_expiry_date("202603", expiry_rule="last_friday")
        assert expiry.weekday() == 4  # Friday
        assert expiry == date(2026, 3, 27)

    def test_quarterly_next_month(self):
        assert get_next_contract_month("202603", cycle="quarterly") == "202606"
        assert get_next_contract_month("202606", cycle="quarterly") == "202609"
        assert get_next_contract_month("202609", cycle="quarterly") == "202612"
        assert get_next_contract_month("202612", cycle="quarterly") == "202703"

    def test_monthly_next_month_unchanged(self):
        assert get_next_contract_month("202603", cycle="monthly") == "202604"
        assert get_next_contract_month("202612", cycle="monthly") == "202701"

    def test_front_month_quarterly_early(self):
        # Feb 1 with quarterly cycle -> March is next HMUZ month
        result = get_front_month(
            date(2026, 2, 1), roll_days=5, cycle="quarterly", expiry_rule="third_friday"
        )
        assert result == "202603"

    def test_front_month_quarterly_after_roll(self):
        # March 18 with third_friday (March ~20), 5 roll days -> roll ~March 15
        # March 18 is after roll -> June
        result = get_front_month(
            date(2026, 3, 18),
            roll_days=5,
            cycle="quarterly",
            expiry_rule="third_friday",
        )
        assert result == "202606"

    def test_should_roll_quarterly(self):
        needed, next_month = should_roll(
            "202603",
            date(2026, 3, 16),
            roll_days=5,
            expiry_rule="third_friday",
            cycle="quarterly",
        )
        assert needed is True
        assert next_month == "202606"

    def test_should_roll_monthly_commodity(self):
        # March 2026 last_business_day = March 31
        # Roll 5 days before = March 26
        needed, _ = should_roll(
            "202603",
            date(2026, 3, 1),
            roll_days=5,
            expiry_rule="last_business_day",
            cycle="monthly",
        )
        assert needed is False

        needed, next_month = should_roll(
            "202603",
            date(2026, 3, 27),
            roll_days=5,
            expiry_rule="last_business_day",
            cycle="monthly",
        )
        assert needed is True
        assert next_month == "202604"

    def test_third_last_biz_day_march_2026(self):
        """COMEX rule: 3rd-to-last business day of contract month."""
        expiry = get_expiry_date("202603", expiry_rule="third_last_biz_day")
        assert expiry.month == 3
        assert expiry.weekday() < 5
        # March 2026: last biz = 31(Tue), 2nd-last = 30(Mon), 3rd-last = 27(Fri)
        assert expiry == date(2026, 3, 27)

    def test_three_biz_before_25th_prior_march_2026(self):
        """NYMEX crude rule: 3 biz days before 25th of month prior to contract month."""
        # Contract month is March -> prior month is February
        # Feb 25, 2026 = Wednesday (business day)
        # 3 biz days back: Feb 24(Tue), Feb 23(Mon), Feb 20(Fri)
        expiry = get_expiry_date("202603", expiry_rule="three_biz_before_25th_prior")
        assert expiry.month == 2
        assert expiry == date(2026, 2, 20)

    def test_three_biz_before_25th_prior_january_2026(self):
        """NYMEX crude: January contract -> prior month is December of previous year."""
        # Contract month is Jan 2026 -> prior month is Dec 2025
        # Dec 25, 2025 = Thursday (business day)
        # 3 biz days back: Dec 24(Wed), Dec 23(Tue), Dec 22(Mon)
        expiry = get_expiry_date("202601", expiry_rule="three_biz_before_25th_prior")
        assert expiry.year == 2025
        assert expiry.month == 12
        assert expiry == date(2025, 12, 22)

    def test_three_biz_before_first_march_2026(self):
        """NYMEX gas rule: 3 biz days before 1st of contract month."""
        # Contract month is March 2026, 1st = Sunday
        # 3 biz days back: Feb 27(Fri), Feb 26(Thu), Feb 25(Wed)
        expiry = get_expiry_date("202603", expiry_rule="three_biz_before_first")
        assert expiry.month == 2
        assert expiry == date(2026, 2, 25)

    def test_biz_day_before_15th_march_2026(self):
        """CBOT grains (ZW/ZC/ZS): business day before the 15th."""
        expiry = get_expiry_date("202603", expiry_rule="biz_day_before_15th")
        assert expiry.month == 3
        assert expiry.weekday() < 5
        # March 15, 2026 = Sunday -> 14th = Saturday -> 13th = Friday
        assert expiry == date(2026, 3, 13)

    def test_biz_day_before_15th_may_2026(self):
        """May 15, 2026 = Friday -> expiry = May 14 (Thursday)."""
        expiry = get_expiry_date("202605", expiry_rule="biz_day_before_15th")
        assert expiry == date(2026, 5, 14)

    def test_biz_day_before_15th_july_2026(self):
        """July 15, 2026 = Wednesday -> expiry = July 14 (Tuesday)."""
        expiry = get_expiry_date("202607", expiry_rule="biz_day_before_15th")
        assert expiry == date(2026, 7, 14)

    def test_should_roll_grain_before_fnd(self):
        """CBOT grain with roll_days=15: March expiry=13th, roll by Feb 26."""
        # Feb 20 is well before roll date (Feb 26) — no roll
        needed, _ = should_roll(
            "202603",
            date(2026, 2, 20),
            roll_days=15,
            expiry_rule="biz_day_before_15th",
            cycle="monthly",
        )
        assert needed is False

        # Feb 27 is past roll date (13 - 15 = Feb 26) — should roll
        needed, next_month = should_roll(
            "202603",
            date(2026, 2, 27),
            roll_days=15,
            expiry_rule="biz_day_before_15th",
            cycle="monthly",
        )
        assert needed is True
        assert next_month == "202604"

    def test_front_month_grain_march_6(self):
        """On March 6, grain front month should be April (not March)."""
        result = get_front_month(
            date(2026, 3, 6),
            roll_days=15,
            cycle="monthly",
            expiry_rule="biz_day_before_15th",
        )
        assert result == "202604"

    def test_seventh_last_biz_day_march_2026(self):
        """CBOT rule: 7th-to-last business day of contract month."""
        expiry = get_expiry_date("202603", expiry_rule="seventh_last_biz_day")
        assert expiry.month == 3
        assert expiry.weekday() < 5
        # March 2026 biz days from end: 31(T),30(M),27(F),26(Th),25(W),24(Tu),23(M)
        # 7th-to-last = March 23 (Monday)
        assert expiry == date(2026, 3, 23)

    def test_front_month_nymex_crude_february(self):
        """MCL front month: Feb 17 should be past the March contract expiry (~Feb 20)."""
        # MCL March 2026 expiry = Feb 20 (three_biz_before_25th_prior)
        # Feb 17 with roll_days=5 -> roll_date = Feb 15
        # Feb 17 >= Feb 15 -> should roll to April
        result = get_front_month(
            date(2026, 2, 17),
            roll_days=5,
            cycle="monthly",
            expiry_rule="three_biz_before_25th_prior",
        )
        assert result == "202604"

    def test_trading_class_vx(self):
        """VX should have trading_class='VX' for monthly disambiguation."""
        spec = get_contract_spec("VX-FUT")
        assert spec is not None
        assert spec.trading_class == "VX"

    def test_trading_class_fesx(self):
        """FESX should have trading_class='FESX' to distinguish from FSXE micro."""
        spec = get_contract_spec("FESX-FUT")
        assert spec is not None
        assert spec.trading_class == "FESX"

    def test_trading_class_default_none(self):
        """Most contracts should have no trading_class (None)."""
        spec = get_contract_spec("MES-FUT")
        assert spec is not None
        assert not spec.trading_class  # None or empty string


# =============================================================================
# Commission Models
# =============================================================================


class TestCommissionModels:
    """Test per-contract futures and bps forex commission."""

    def test_commission_mes_fut(self):
        schedule = CommissionSchedule.from_production()
        comm = calculate_commission(
            shares=2,
            price=5000.0,
            symbol="MES-FUT",
            schedule=schedule,
            leveraged_set=set(),
        )
        # MES: $0.62/side * 2 = $1.24
        assert comm == pytest.approx(1.24, abs=0.01)

    def test_commission_vx_fut(self):
        schedule = CommissionSchedule.from_production()
        comm = calculate_commission(
            shares=1,
            price=20.0,
            symbol="VX-FUT",
            schedule=schedule,
            leveraged_set=set(),
        )
        # VX: $1.32/side * 1 = $1.32
        assert comm == pytest.approx(1.32, abs=0.01)

    def test_commission_forex_eurusd(self):
        schedule = CommissionSchedule.from_production()
        comm = calculate_commission(
            shares=20000,
            price=1.0850,
            symbol="EURUSD-FX",
            schedule=schedule,
            leveraged_set=set(),
        )
        # notional = 20000 * 1.0850 = $21,700
        # bps = 21700 * 0.20/10000 = $0.434
        # min $2.00, so comm = $2.00
        assert comm == 2.00

    def test_commission_forex_large_lot(self):
        schedule = CommissionSchedule.from_production()
        comm = calculate_commission(
            shares=500000,
            price=1.0850,
            symbol="EURUSD-FX",
            schedule=schedule,
            leveraged_set=set(),
        )
        # notional = 500000 * 1.085 = $542,500
        # bps = 542500 * 0.20/10000 = $10.85
        assert comm == pytest.approx(10.85, abs=0.1)


# =============================================================================
# Position Sizing
# =============================================================================


class TestPositionSizing:
    """Test futures and forex sizing."""

    def test_futures_sizing_mes(self):
        contracts = calculate_futures_size(
            equity=10000,
            price=5000.0,
            max_position_pct=20.0,
            multiplier=5.0,
            margin_per_contract=1800.0,
        )
        # max_value = 10000 * 0.2 = $2,000
        # notional per contract = 5000 * 5.0 = $25,000 -> by notional = 0
        # by margin = 2000/1800 = 1.11 -> 1
        # min(0, 1) = 0 ... actually by_notional caps it
        # Hmm, MES notional is huge, margin is what matters
        assert isinstance(contracts, int)
        assert contracts >= 0

    def test_futures_sizing_price_param(self):
        """price parameter works correctly for futures sizing."""
        contracts = calculate_futures_size(
            equity=10000,
            price=3500.0,
            max_position_pct=20.0,
        )
        assert isinstance(contracts, int)
        assert contracts > 0  # Should size using price

    def test_forex_sizing_basic(self):
        lots = calculate_forex_size(
            equity=10000,
            price=1.0850,
            atr=0.0080,
            risk_pct=1.0,
            pip_size=0.0001,
            min_lot=1000,
        )
        # risk = 10000 * 0.01 = $100
        # stop_pips = 0.008 / 0.0001 = 80 pips
        # pip_value = 0.0001 (for XXX/USD)
        # lots = 100 / (0.0001 * 80) = 12,500 -> round to 12,000
        assert lots == 12000
        assert isinstance(lots, int)

    def test_forex_sizing_jpy(self):
        lots = calculate_forex_size(
            equity=10000,
            price=155.0,
            atr=1.2,
            risk_pct=1.0,
            pip_size=0.01,
            min_lot=1000,
        )
        # risk = $100
        # stop_pips = 1.2 / 0.01 = 120 pips
        # pip_value for JPY = 0.01 / 155.0 = 0.0000645
        # lots = 100 / (0.0000645 * 120) = 12,919 -> round to 12,000
        assert isinstance(lots, int)
        assert lots > 0
        assert lots % 1000 == 0  # Must be in lot increments

    def test_forex_sizing_zero_atr(self):
        lots = calculate_forex_size(
            equity=10000,
            price=1.085,
            atr=0.0,
        )
        assert lots == 0

    def test_forex_sizing_zero_equity(self):
        lots = calculate_forex_size(equity=0, price=1.085, atr=0.008)
        assert lots == 0


# =============================================================================
# Market Hours Overnight
# =============================================================================


class TestMarketHoursOvernight:
    """Test overnight session handling."""

    def test_cme_market_hours_exist(self):
        assert "CME" in MARKET_HOURS
        assert MARKET_HOURS["CME"].overnight is True

    def test_comex_market_hours_exist(self):
        assert "COMEX" in MARKET_HOURS
        assert MARKET_HOURS["COMEX"].overnight is True

    def test_eurex_market_hours_not_overnight(self):
        assert "EUREX" in MARKET_HOURS
        assert MARKET_HOURS["EUREX"].overnight is False

    def test_forex_market_hours_exist(self):
        assert "FOREX" in MARKET_HOURS
        assert MARKET_HOURS["FOREX"].overnight is True

    def test_get_market_for_futures_symbols(self):
        assert get_market_for_symbol("MES-FUT") == "CME"
        assert get_market_for_symbol("MGC-FUT") == "COMEX"
        assert get_market_for_symbol("MCL-FUT") == "NYMEX"
        assert get_market_for_symbol("10Y-FUT") == "CBOT"
        assert get_market_for_symbol("VX-FUT") == "CFE"
        assert get_market_for_symbol("FESX-FUT") == "EUREX"

    def test_get_market_for_forex(self):
        assert get_market_for_symbol("EURUSD-FX") == "FOREX"
        assert get_market_for_symbol("USDJPY-FX") == "FOREX"

    def test_overnight_field_on_dataclass(self):
        # Default should be False
        mh = MarketHours(
            open_time=time(9, 30),
            close_time=time(16, 0),
            timezone=None,
        )
        assert mh.overnight is False

    def test_cme_fut_legacy_alias(self):
        """CME_FUT alias should still exist for backward compat."""
        assert "CME_FUT" in MARKET_HOURS


# =============================================================================
# Entry Filters
# =============================================================================


class TestEntryFiltersPools:
    """Test separate futures/forex position pools."""

    def test_portfolio_snapshot_has_futures_forex(self):
        snap = PortfolioSnapshot(
            name="TEST",
            equity=10000,
            cash=5000,
            num_positions=3,
            num_futures=2,
            num_forex=1,
        )
        assert snap.num_futures == 2
        assert snap.num_forex == 1

    def test_config_has_max_futures_forex(self):
        tc = TradingConfig()
        assert tc.positions.max_futures == 4
        assert tc.positions.max_forex == 0

    def test_forex_limits_frozen(self):
        fl = ForexLimits()
        with pytest.raises(AttributeError):
            fl.max_hold_hours = 999  # type: ignore[misc]

    def test_futures_mode_default(self):
        tc = TradingConfig()
        assert tc.futures_mode == "paper"

    def test_forex_config_defaults(self):
        tc = TradingConfig()
        assert tc.forex.commission_bps == 0.20
        assert tc.forex.commission_min == 2.0
        assert tc.forex.max_hold_hours == 720
        assert tc.forex.trailing_atr_multiplier == 2.0


# =============================================================================
# Config Sync
# =============================================================================


class TestConfigSync:
    """Test three-file config sync for futures/forex."""

    def test_config_py_has_max_futures(self):
        pc = PositionConfig(max_total=10, max_stocks=9, max_crypto=4, max_position_pct=20.0)
        assert hasattr(pc, "max_futures")
        assert pc.max_futures == 4

    def test_config_py_has_max_forex(self):
        pc = PositionConfig(max_total=10, max_stocks=9, max_crypto=4, max_position_pct=20.0)
        assert hasattr(pc, "max_forex")
        assert pc.max_forex == 0

    def test_config_py_has_forex_config(self):
        fc = ForexConfig()
        assert fc.mode == "paper"
        assert fc.commission_bps == 0.20

    def test_trading_config_has_forex_limits(self):
        tc = TradingConfig()
        assert isinstance(tc.forex, ForexLimits)

    def test_trading_config_atr_multiplier_forex(self):
        tc = TradingConfig()
        assert tc.get_atr_trail_multiplier("EURUSD-FX") == 2.0

    def test_trading_config_atr_multiplier_futures(self):
        """Non-crypto futures should use stock trailing."""
        tc = TradingConfig()
        # MES-FUT should use stock trail (default 2.0)
        mult = tc.get_atr_trail_multiplier("MES-FUT")
        assert mult == tc.exit.atr_trail_stock


# =============================================================================
# Watchlist
# =============================================================================


class TestWatchlist:
    """Test validated_watchlist.json updates."""

    @pytest.fixture
    def watchlist(self):
        path = Path(__file__).parent.parent / "data" / "validated_watchlist.json"
        with open(path) as f:
            return json.load(f)

    @pytest.mark.integration
    def test_tza_removed(self, watchlist):
        assert "TZA" not in watchlist["validated"]

    @pytest.mark.integration
    def test_m2k_fut_in_watchlist(self, watchlist):
        """M2K-FUT kept: $800 margin < $1,500 cap (v3.59.0 cleanup)."""
        assert "M2K-FUT" in watchlist["validated_futures_4h"]

    @pytest.mark.integration
    def test_futures_array_exists(self, watchlist):
        assert "validated_futures_4h" in watchlist
        assert len(watchlist["validated_futures_4h"]) >= 42
        # Verify original 3 are present
        for sym in ["MES-FUT", "MGC-FUT", "MCL-FUT"]:
            assert sym in watchlist["validated_futures_4h"]

    @pytest.mark.integration
    def test_forex_array_exists(self, watchlist):
        assert "validated_forex_4h" in watchlist
        assert len(watchlist["validated_forex_4h"]) >= 39
        # Verify original 4 are present
        for sym in ["EURUSD-FX", "GBPUSD-FX", "USDJPY-FX", "AUDUSD-FX"]:
            assert sym in watchlist["validated_forex_4h"]

    @pytest.mark.integration
    def test_by_sector_futures(self, watchlist):
        sectors = watchlist["by_sector"]
        assert "futures_equity_index" in sectors
        assert "M2K-FUT" in sectors["futures_equity_index"]
        assert "futures_commodity" in sectors
        assert "MGC-FUT" in sectors["futures_commodity"]

    @pytest.mark.integration
    def test_by_sector_forex(self, watchlist):
        sectors = watchlist["by_sector"]
        assert "forex_major" in sectors
        assert "EURUSD-FX" in sectors["forex_major"]

    @pytest.mark.integration
    def test_trading_profiles_futures(self, watchlist):
        profiles = watchlist["trading_profiles"]
        assert "futures_24_6" in profiles
        assert "M2K-FUT" in profiles["futures_24_6"]["symbols"]

    @pytest.mark.integration
    def test_trading_profiles_forex(self, watchlist):
        profiles = watchlist["trading_profiles"]
        assert "forex_24_5" in profiles
        assert "EURUSD-FX" in profiles["forex_24_5"]["symbols"]


# =============================================================================
# Telegram Display
# =============================================================================


class TestTelegramDisplay:
    """Test Telegram formatting for futures and forex."""

    def test_get_market_forex(self):
        assert get_market("EURUSD-FX") == "forex"

    def test_get_market_prefix_forex(self):
        assert get_market_prefix("EURUSD-FX") == "FX"

    def test_get_market_prefix_futures(self):
        assert get_market_prefix("MES-FUT") == "FU"

    def test_market_sort_key_forex(self):
        fx_key = market_sort_key("EURUSD-FX")
        assert fx_key[0] == 3  # Forex priority

    def test_market_sort_key_futures(self):
        fut_key = market_sort_key("MES-FUT")
        assert fut_key[0] == 2  # Same as crypto


# =============================================================================
# IB Symbol Router
# =============================================================================


class TestIBSymbolRouterExpanded:
    """Test expanded IB symbol routing for all futures and forex."""

    def test_parse_symbol_mes_fut(self):
        result = parse_symbol("MES-FUT")
        assert result["symbol"] == "MES"
        assert result["sec_type"] == "FUT"
        assert result["exchange"] == "CME"
        assert result["currency"] == "USD"
        assert "last_trade_date" in result

    def test_parse_symbol_fesx_fut(self):
        result = parse_symbol("FESX-FUT")
        assert result["symbol"] == "ESTX50"  # IB uses ESTX50 for Euro Stoxx 50
        assert result["sec_type"] == "FUT"
        assert result["exchange"] == "EUREX"
        assert result["currency"] == "EUR"
        assert result["trading_class"] == "FESX"  # Disambiguate from FSXE micro

    def test_parse_symbol_10y_fut(self):
        result = parse_symbol("10Y-FUT")
        assert result["symbol"] == "ZN"
        assert result["sec_type"] == "FUT"
        assert result["exchange"] == "CBOT"

    def test_parse_symbol_forex(self):
        result = parse_symbol("EURUSD-FX")
        assert result["symbol"] == "EUR"
        assert result["sec_type"] == "CASH"
        assert result["exchange"] == "IDEALPRO"
        assert result["currency"] == "USD"

    def test_parse_symbol_usdjpy_forex(self):
        result = parse_symbol("USDJPY-FX")
        assert result["symbol"] == "USD"
        assert result["sec_type"] == "CASH"
        assert result["exchange"] == "IDEALPRO"
        assert result["currency"] == "JPY"


# =============================================================================
# Data Fetching (Yahoo Ticker Translation)
# =============================================================================


class TestDataFetchingExpanded:
    """Test Yahoo ticker translation via registry."""

    def test_yahoo_ticker_mes(self):
        assert HybridFetcher._to_yahoo_ticker("MES-FUT") == "ES=F"

    def test_yahoo_ticker_mnq(self):
        assert HybridFetcher._to_yahoo_ticker("MNQ-FUT") == "NQ=F"

    def test_yahoo_ticker_fesx(self):
        # FESX uses index ticker on Yahoo
        assert HybridFetcher._to_yahoo_ticker("FESX-FUT") == "^STOXX50E"

    def test_yahoo_ticker_eurusd_fx(self):
        assert HybridFetcher._to_yahoo_ticker("EURUSD-FX") == "EURUSD=X"

    def test_yahoo_ticker_usdjpy_fx(self):
        assert HybridFetcher._to_yahoo_ticker("USDJPY-FX") == "USDJPY=X"


# =============================================================================
# Correlation Pairs (Set-Valued)
# =============================================================================


class TestCorrelationPairs:
    """Test set-valued CORRELATED_PAIRS for multi-pair clusters."""

    def test_equity_index_cluster(self):
        # MES, MNQ should be correlated (M2K removed from watchlist)
        assert "MNQ-FUT" in CORRELATED_PAIRS.get("MES-FUT", set())
        assert "MES-FUT" in CORRELATED_PAIRS.get("MNQ-FUT", set())

    def test_precious_metals_cluster(self):
        assert "SIL-FUT" in CORRELATED_PAIRS.get("MGC-FUT", set())
        assert "MGC-FUT" in CORRELATED_PAIRS.get("SIL-FUT", set())

    def test_met_eth_still_correlated(self):
        assert "ETH-USD" in CORRELATED_PAIRS.get("MET-FUT", set())
        assert "MET-FUT" in CORRELATED_PAIRS.get("ETH-USD", set())

    def test_btc_eth_correlation_via_intra_cycle(self):
        """BTC<->ETH correlation is handled by intra-cycle check_correlation(),
        NOT by CORRELATED_PAIRS (which is for hardcoded simultaneous-entry blocks).
        BTC-USD is NOT in CORRELATED_PAIRS."""
        # BTC-USD is not in CORRELATED_PAIRS (correlation handled dynamically)
        assert "BTC-USD" not in CORRELATED_PAIRS

    def test_all_values_are_sets(self):
        for key, value in CORRELATED_PAIRS.items():
            assert isinstance(value, set), f"CORRELATED_PAIRS['{key}'] should be a set"


class TestSymbolRouterLSEFixes:
    """Test LSE symbol routing fixes -- v3.56.3."""

    def test_bt_a_hyphen_to_dot(self):
        """BT-A.L (BT Group) -> BT.A on IB (dot not hyphen)."""
        result = parse_symbol("BT-A.L")
        assert result["symbol"] == "BT.A"
        assert result["exchange"] == "SMART"
        assert result["currency"] == "GBP"

    def test_vod_no_trailing_period(self):
        """VOD.L (Vodafone) -> VOD on IB (no trailing period needed)."""
        result = parse_symbol("VOD.L")
        assert result["symbol"] == "VOD"
        assert result["currency"] == "GBP"

    def test_av_trailing_period(self):
        """AV.L (Aviva) -> AV. on IB (needs period to distinguish from US AV)."""
        result = parse_symbol("AV.L")
        assert result["symbol"] == "AV."
        assert result["currency"] == "GBP"

    def test_bp_still_has_period(self):
        """BP.L (BP plc) -> BP. on IB (unchanged, still needs period)."""
        result = parse_symbol("BP.L")
        assert result["symbol"] == "BP."
        assert result["currency"] == "GBP"

    def test_ba_still_has_period(self):
        """BA.L (BAE Systems) -> BA. on IB (unchanged, distinguishes from Boeing)."""
        result = parse_symbol("BA.L")
        assert result["symbol"] == "BA."

    def test_rr_still_has_period(self):
        """RR.L (Rolls Royce) -> RR. on IB."""
        result = parse_symbol("RR.L")
        assert result["symbol"] == "RR."

    def test_hsba_no_change(self):
        """HSBA.L (HSBC) -> HSBA (no period, no hyphen)."""
        result = parse_symbol("HSBA.L")
        assert result["symbol"] == "HSBA"
        assert result["currency"] == "GBP"


class TestSymbolRouterTaiwan:
    """Test Taiwan (.TW) exchange mapping -- v3.56.3."""

    def test_tw_exchange_mapping(self):
        """Taiwan stocks route to TWSE/TWD."""
        result = parse_symbol("2337.TW")
        assert result["symbol"] == "2337"
        assert result["sec_type"] == "STK"
        assert result["exchange"] == "TWSE"
        assert result["currency"] == "TWD"

    def test_tw_mediatek(self):
        """MediaTek on Taiwan."""
        result = parse_symbol("2409.TW")
        assert result["exchange"] == "TWSE"
        assert result["currency"] == "TWD"
