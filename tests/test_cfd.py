"""
Tests for CFD Index Trading expansion (v3.45.0).

Covers all phases:
  - CFD registry (10 indices, lookup functions, frozen dataclass)
  - Symbol classification (is_cfd_index, classify_asset, get_region)
  - Position sizing (margin-percentage model)
  - Commission model (spread-based)
  - Config three-file sync (PositionLimits.max_cfds, CfdLimits, TradingConfig.cfd)
  - Correlation pairs (CFD <-> futures)
  - Position counting (num_cfds in PortfolioSnapshot)
  - Watchlist (validated_cfds_4h)
  - Telegram display (get_market, get_market_prefix)
  - IB symbol router (CFD sec_type, exchange from registry)
  - Data fetching (Yahoo ticker translation)
  - ATR trailing (cfd.trailing_atr_multiplier)
"""

import json
from pathlib import Path

import pytest

from src.config import CfdConfig
from src.core import Position
from src.core.commission import calculate_commission
from src.core.futures_registry import (
    CFD_REGISTRY,
    get_all_cfd_symbols,
    get_cfd_spec,
    get_contract_spec,
)
from src.core.position_sizer import calculate_cfd_size, calculate_futures_size
from src.core.symbol_classifier import AssetType, classify_asset
from src.core.trading_config import CfdLimits, PositionLimits, TradingConfig
from src.core.types import PortfolioSnapshot
from src.ibkr.symbol_router import parse_symbol
from src.market_data.hybrid_fetcher import HybridFetcher
from src.telegram.formatters import get_market, get_market_prefix
from src.utils.symbol_utils import (
    CORRELATED_PAIRS,
    get_region,
    is_cfd_index,
    is_us_stock,
)

# =============================================================================
# CFD Registry
# =============================================================================


class TestCfdRegistry:
    """Test CfdIndexSpec and registry lookups."""

    def test_all_10_cfds_present(self):
        """Registry contains exactly the 10 global index CFDs."""
        expected = {
            "IBUS500-CFD",
            "IBUS30-CFD",
            "IBUST100-CFD",
            "IBDE40-CFD",
            "IBGB100-CFD",
            "IBFR40-CFD",
            "IBES35-CFD",
            "IBAU200-CFD",
            "IBJP225-CFD",
            "IBHK50-CFD",
        }
        assert set(CFD_REGISTRY.keys()) == expected

    def test_get_cfd_spec_ibus500(self):
        spec = get_cfd_spec("IBUS500-CFD")
        assert spec is not None
        assert spec.ib_symbol == "IBUS500"
        assert spec.ib_exchange == "SMART"
        assert spec.currency == "USD"
        assert spec.multiplier == 1.0
        assert spec.margin_pct == 5.0
        assert spec.yahoo_ticker == "^GSPC"
        assert spec.region == "us"

    def test_get_cfd_spec_ibde40(self):
        spec = get_cfd_spec("IBDE40-CFD")
        assert spec is not None
        assert spec.ib_symbol == "IBDE40"
        assert spec.currency == "EUR"
        assert spec.yahoo_ticker == "^GDAXI"
        assert spec.region == "eu"

    def test_get_cfd_spec_ibjp225(self):
        spec = get_cfd_spec("IBJP225-CFD")
        assert spec is not None
        assert spec.currency == "JPY"
        assert spec.yahoo_ticker == "^N225"
        assert spec.region == "asia"

    def test_get_cfd_spec_not_found(self):
        """Non-CFD or unknown CFD symbol -> None."""
        assert get_cfd_spec("FAKE-CFD") is None
        assert get_cfd_spec("AAPL") is None

    def test_get_cfd_spec_case_insensitive(self):
        """Lookup normalizes to uppercase internally."""
        assert get_cfd_spec("ibus500-cfd") is not None

    def test_get_all_cfd_symbols(self):
        symbols = get_all_cfd_symbols()
        assert len(symbols) == 10
        assert "IBUS500-CFD" in symbols
        assert "IBHK50-CFD" in symbols

    def test_cfd_spec_is_frozen(self):
        spec = get_cfd_spec("IBUS500-CFD")
        with pytest.raises(AttributeError):
            spec.margin_pct = 10.0

    def test_all_cfds_have_yahoo_ticker(self):
        """Every CFD maps to a Yahoo index ticker (^prefix)."""
        for sym, spec in CFD_REGISTRY.items():
            assert spec.yahoo_ticker, f"{sym} missing yahoo_ticker"
            assert spec.yahoo_ticker.startswith(
                "^"
            ), f"{sym} yahoo_ticker should start with ^"

    def test_all_cfds_have_valid_margin(self):
        """Margin percentage must be realistic (1-20%)."""
        for sym, spec in CFD_REGISTRY.items():
            assert (
                1.0 <= spec.margin_pct <= 20.0
            ), f"{sym} margin_pct out of range: {spec.margin_pct}"

    def test_all_cfds_multiplier_is_one(self):
        """CFDs trade at 1:1 index value (multiplier=1.0)."""
        for sym, spec in CFD_REGISTRY.items():
            assert spec.multiplier == 1.0, f"{sym} multiplier should be 1.0"


# =============================================================================
# Symbol Classification
# =============================================================================


class TestCfdClassification:
    """Test is_cfd_index(), classify_asset(), get_region()."""

    def test_is_cfd_index_true(self):
        assert is_cfd_index("IBUS500-CFD") is True
        assert is_cfd_index("IBDE40-CFD") is True
        assert is_cfd_index("IBHK50-CFD") is True

    def test_is_cfd_index_false(self):
        assert is_cfd_index("AAPL") is False
        assert is_cfd_index("BTC-USD") is False
        assert is_cfd_index("MES-FUT") is False
        assert is_cfd_index("EURUSD-FX") is False

    def test_classify_asset_cfd(self):
        assert classify_asset("IBUS500-CFD") == AssetType.CFD_INDEX
        assert classify_asset("IBDE40-CFD") == AssetType.CFD_INDEX

    def test_classify_asset_not_cfd(self):
        assert classify_asset("AAPL") == AssetType.US_STOCK
        assert classify_asset("MES-FUT") == AssetType.FUTURES

    def test_get_region_cfd(self):
        assert get_region("IBUS500-CFD") == "cfd_index"
        assert get_region("IBDE40-CFD") == "cfd_index"

    def test_is_us_stock_excludes_cfd(self):
        assert is_us_stock("IBUS500-CFD") is False

    def test_asset_type_enum_has_cfd(self):
        assert hasattr(AssetType, "CFD_INDEX")
        assert AssetType.CFD_INDEX.value == "cfd_index"


# =============================================================================
# Position Sizing
# =============================================================================


class TestCfdSizing:
    """Test calculate_cfd_size() dual-cap model (margin + notional)."""

    def test_margin_only_no_notional_cap(self):
        """Very high notional cap -> margin-only sizing (pre-v3.45.6 behavior)."""
        # $10K equity, S&P at 6000, 20% max, 5% margin
        # margin: int(2000 / 300) = 6
        result = calculate_cfd_size(
            equity=10000,
            price=6000,
            max_position_pct=20.0,
            margin_pct=5.0,
            max_notional_pct=10000.0,
        )
        assert result == 6

    def test_notional_cap_limits_contracts(self):
        """Notional cap constrains contracts below margin-only result (bug #33 fix)."""
        # $10K equity, S&P at 6000, 100% notional cap
        # margin: int(2000 / 300) = 6
        # notional: int(10000 / 6000) = 1
        # result = min(6, 1) = 1
        result = calculate_cfd_size(
            equity=10000,
            price=6000,
            max_position_pct=20.0,
            margin_pct=5.0,
            max_notional_pct=100.0,
        )
        assert result == 1

    def test_default_notional_cap_100pct(self):
        """Default 100% notional cap prevents 20:1 leverage."""
        result = calculate_cfd_size(
            equity=10000,
            price=6000,
            max_position_pct=20.0,
            margin_pct=5.0,
        )
        assert result == 1  # Notional cap: int(10000/6000) = 1

    def test_cheap_index_notional_caps(self):
        """Cheap indices (Nikkei) get more contracts but capped by notional."""
        # margin: int(2000 / 19.3) = 103
        # notional: int(10000 / 386) = 25
        # result = min(103, 25) = 25
        result = calculate_cfd_size(
            equity=10000,
            price=386.0,
            max_position_pct=20.0,
            margin_pct=5.0,
        )
        assert result == 25

    def test_zero_equity(self):
        """Zero equity -> 0 contracts (no division by zero)."""
        assert calculate_cfd_size(equity=0, price=6000) == 0

    def test_zero_price(self):
        """Zero price -> 0 contracts (no division by zero)."""
        assert calculate_cfd_size(equity=10000, price=0) == 0

    def test_zero_margin(self):
        """Zero margin_pct -> 0 contracts (no division by zero)."""
        assert calculate_cfd_size(equity=10000, price=6000, margin_pct=0) == 0

    def test_negative_equity(self):
        """Negative equity (margin call) -> 0 contracts."""
        assert calculate_cfd_size(equity=-5000, price=6000) == 0

    def test_returns_integer(self):
        result = calculate_cfd_size(equity=10000, price=5000, margin_pct=5.0)
        assert isinstance(result, int)

    def test_expensive_index_zero_contracts(self):
        """Dow at $42K exceeds $10K equity -> 0 contracts."""
        result = calculate_cfd_size(
            equity=10000,
            price=42000,
            max_position_pct=20.0,
            margin_pct=5.0,
        )
        assert result == 0

    def test_higher_notional_pct_allows_more(self):
        """200% notional cap relaxes the dual-cap constraint."""
        # S&P at 6000: notional cap = int(20000/6000) = 3
        result = calculate_cfd_size(
            equity=10000,
            price=6000,
            max_position_pct=20.0,
            margin_pct=5.0,
            max_notional_pct=200.0,
        )
        assert result == 3


# =============================================================================
# Commission
# =============================================================================


class TestCfdCommission:
    """Test CFD spread-based commission model."""

    def test_cfd_commission_ibus500(self):
        # 6 contracts * $6000 = $36000 notional, 0.5 bps spread
        comm = calculate_commission(6, 6000, "IBUS500-CFD")
        expected = 36000 * (0.5 / 10000)  # $1.80
        assert abs(comm - expected) < 0.01

    def test_cfd_commission_ibde40(self):
        # 2 contracts * 18000 EUR = 36000 notional, 1.0 bps
        comm = calculate_commission(2, 18000, "IBDE40-CFD")
        expected = 36000 * (1.0 / 10000)  # $3.60
        assert abs(comm - expected) < 0.01

    def test_cfd_commission_unknown_fallback(self):
        """Unknown CFD symbol -> fallback to 1 bps spread."""
        comm = calculate_commission(1, 10000, "UNKNOWN-CFD")
        expected = 10000 * 0.0001  # $1.00
        assert abs(comm - expected) < 0.01

    def test_cfd_commission_zero_value(self):
        comm = calculate_commission(0, 6000, "IBUS500-CFD")
        assert comm == 0.0


# =============================================================================
# Config Three-File Sync
# =============================================================================


class TestCfdConfigSync:
    """Test config.yaml / src/config.py / src/core/trading_config.py sync."""

    def test_position_limits_has_max_cfds(self):
        limits = PositionLimits()
        assert hasattr(limits, "max_cfds")
        assert limits.max_cfds == 3

    def test_cfd_limits_frozen(self):
        cfg = CfdLimits()
        with pytest.raises(AttributeError):
            cfg.mode = "live"

    def test_cfd_limits_defaults(self):
        cfg = CfdLimits()
        assert cfg.mode == "paper"
        assert cfg.max_hold_hours == 720
        assert cfg.margin_buffer == 1.2
        assert cfg.trailing_atr_multiplier == 2.0

    def test_trading_config_has_cfd(self):
        config = TradingConfig()
        assert hasattr(config, "cfd")
        assert config.cfd.max_hold_hours == 720

    def test_trading_config_from_raw_dict(self):
        raw = {
            "positions": {"max_cfds": 5},
            "cfd": {"max_hold_hours": 72, "margin_buffer": 1.5},
        }
        config = TradingConfig._from_raw_dict(raw)
        assert config.positions.max_cfds == 5
        assert config.cfd.max_hold_hours == 72
        assert config.cfd.margin_buffer == 1.5

    def test_runtime_config_has_cfd(self):
        cfg = CfdConfig()
        assert cfg.mode == "paper"
        assert cfg.max_hold_hours == 720

    @pytest.mark.integration
    def test_config_yaml_has_max_cfds(self):
        """Verify config.yaml positions section includes max_cfds."""
        import yaml

        config_path = Path(__file__).parent.parent / "config.yaml"
        with open(config_path) as f:
            raw = yaml.safe_load(f)
        assert "max_cfds" in raw.get("positions", {})
        assert raw["positions"]["max_cfds"] == 3

    @pytest.mark.integration
    def test_config_yaml_has_cfd_section(self):
        """Verify config.yaml has cfd section."""
        import yaml

        config_path = Path(__file__).parent.parent / "config.yaml"
        with open(config_path) as f:
            raw = yaml.safe_load(f)
        assert "cfd" in raw
        assert raw["cfd"]["max_hold_hours"] == 720


# =============================================================================
# Correlation Pairs
# =============================================================================


class TestCfdCorrelations:
    """Test CFD <-> futures correlation pairs."""

    def test_ibus500_correlates_with_mes(self):
        """S&P CFD <-> S&P Micro Future bidirectional link."""
        assert "IBUS500-CFD" in CORRELATED_PAIRS
        assert "MES-FUT" in CORRELATED_PAIRS["IBUS500-CFD"]

    def test_mes_correlates_with_ibus500(self):
        """Reverse direction: MES -> IBUS500 also listed."""
        assert "IBUS500-CFD" in CORRELATED_PAIRS["MES-FUT"]

    def test_ibust100_correlates_with_mnq(self):
        """Nasdaq CFD <-> Nasdaq Micro Future."""
        assert "IBUST100-CFD" in CORRELATED_PAIRS
        assert "MNQ-FUT" in CORRELATED_PAIRS["IBUST100-CFD"]

    def test_ibde40_correlates_with_fesx(self):
        """DAX CFD <-> Euro Stoxx Future."""
        assert "IBDE40-CFD" in CORRELATED_PAIRS
        assert "FESX-FUT" in CORRELATED_PAIRS["IBDE40-CFD"]

    def test_fesx_correlates_with_ibde40(self):
        """Reverse: FESX -> IBDE40 also listed."""
        assert "IBDE40-CFD" in CORRELATED_PAIRS["FESX-FUT"]

    def test_correlated_pairs_are_sets(self):
        """CORRELATED_PAIRS values must be sets for N-way clusters (bug #17)."""
        for sym, pairs in CORRELATED_PAIRS.items():
            assert isinstance(
                pairs, set
            ), f"{sym} pairs should be set, got {type(pairs)}"


# =============================================================================
# Position Counting (PortfolioSnapshot)
# =============================================================================


class TestCfdPositionCounting:
    """Test num_cfds in PortfolioSnapshot."""

    def test_snapshot_has_num_cfds(self):
        snap = PortfolioSnapshot(
            name="test", equity=10000, cash=5000, num_positions=1, num_cfds=2
        )
        assert snap.num_cfds == 2

    def test_snapshot_num_cfds_default(self):
        snap = PortfolioSnapshot(name="test", equity=10000, cash=5000, num_positions=0)
        assert snap.num_cfds == 0


# =============================================================================
# Watchlist
# =============================================================================


class TestCfdWatchlist:
    """Test validated_watchlist.json includes CFDs."""

    @pytest.mark.integration
    def test_watchlist_has_cfds_key(self):
        watchlist_path = (
            Path(__file__).parent.parent / "data" / "validated_watchlist.json"
        )
        with open(watchlist_path) as f:
            data = json.load(f)
        assert "validated_cfds_4h" in data

    @pytest.mark.integration
    def test_watchlist_has_10_cfds(self):
        watchlist_path = (
            Path(__file__).parent.parent / "data" / "validated_watchlist.json"
        )
        with open(watchlist_path) as f:
            data = json.load(f)
        cfds = data["validated_cfds_4h"]
        assert len(cfds) == 10

    @pytest.mark.integration
    def test_watchlist_cfd_symbols_match_registry(self):
        watchlist_path = (
            Path(__file__).parent.parent / "data" / "validated_watchlist.json"
        )
        with open(watchlist_path) as f:
            data = json.load(f)
        watchlist_cfds = set(data["validated_cfds_4h"])
        registry_cfds = get_all_cfd_symbols()
        assert watchlist_cfds == registry_cfds


# =============================================================================
# Telegram Display
# =============================================================================


class TestCfdTelegramDisplay:
    """Test get_market() and get_market_prefix() for CFDs."""

    def test_get_market_cfd(self):
        assert get_market("IBUS500-CFD") == "cfds"
        assert get_market("IBDE40-CFD") == "cfds"
        assert get_market("IBJP225-CFD") == "cfds"

    def test_get_market_not_cfd(self):
        assert get_market("AAPL") == "us"
        assert get_market("MES-FUT") == "futures"

    def test_get_market_prefix_cfd(self):
        assert get_market_prefix("IBUS500-CFD") == "CF"
        assert get_market_prefix("IBDE40-CFD") == "CF"


# =============================================================================
# IB Symbol Router
# =============================================================================


class TestCfdSymbolRouter:
    """Test parse_symbol() for CFD indices."""

    def test_parse_ibus500(self):
        params = parse_symbol("IBUS500-CFD")
        assert params["symbol"] == "IBUS500"
        assert params["sec_type"] == "CFD"
        assert params["exchange"] == "SMART"
        assert params["currency"] == "USD"

    def test_parse_ibde40(self):
        params = parse_symbol("IBDE40-CFD")
        assert params["symbol"] == "IBDE40"
        assert params["sec_type"] == "CFD"
        assert params["currency"] == "EUR"

    def test_parse_ibjp225(self):
        params = parse_symbol("IBJP225-CFD")
        assert params["symbol"] == "IBJP225"
        assert params["sec_type"] == "CFD"
        assert params["currency"] == "JPY"

    def test_parse_unknown_cfd_fallback(self):
        """Unknown CFD -> defaults to SMART exchange, USD currency."""
        params = parse_symbol("UNKNOWN-CFD")
        assert params["sec_type"] == "CFD"
        assert params["exchange"] == "SMART"
        assert params["currency"] == "USD"

    def test_cfd_no_last_trade_date(self):
        """CFDs don't expire, so no last_trade_date key."""
        params = parse_symbol("IBUS500-CFD")
        assert "last_trade_date" not in params


# =============================================================================
# Data Fetching (Yahoo Ticker Translation)
# =============================================================================


class TestCfdYahooMapping:
    """Test _to_yahoo_ticker() for CFDs in HybridFetcher."""

    def test_cfd_to_yahoo_ibus500(self):
        assert HybridFetcher._to_yahoo_ticker("IBUS500-CFD") == "^GSPC"

    def test_cfd_to_yahoo_ibde40(self):
        assert HybridFetcher._to_yahoo_ticker("IBDE40-CFD") == "^GDAXI"

    def test_cfd_to_yahoo_unknown_fallback(self):
        """Unknown CFD -> passthrough (no crash)."""
        assert HybridFetcher._to_yahoo_ticker("FAKE-CFD") == "FAKE-CFD"

    def test_non_cfd_unchanged(self):
        assert HybridFetcher._to_yahoo_ticker("AAPL") == "AAPL"


# =============================================================================
# ATR Trailing Stop
# =============================================================================


class TestCfdAtrTrailing:
    """Test TradingConfig.get_atr_trail_multiplier() for CFDs."""

    def test_cfd_uses_cfd_trailing(self):
        config = TradingConfig(cfd=CfdLimits(trailing_atr_multiplier=2.5))
        assert config.get_atr_trail_multiplier("IBUS500-CFD") == 2.5

    def test_cfd_default_trailing(self):
        config = TradingConfig()
        assert config.get_atr_trail_multiplier("IBUS500-CFD") == 2.0

    def test_futures_still_uses_stock_trailing(self):
        """Non-crypto futures use stock trailing, not CFD trailing."""
        config = TradingConfig()
        assert config.get_atr_trail_multiplier("MES-FUT") == 2.0


# =============================================================================
# Margin-Based Cash Accounting (Bug Prevention #26)
# =============================================================================


class TestMarginCashAccounting:
    """Test that CFDs/futures use margin for cash checks, not notional."""

    def test_position_has_margin_cost_field(self):
        pos = Position(
            symbol="IBUS500-CFD",
            direction="long",
            entry_price=6000.0,
            shares=6,
            stop_loss=5900.0,
            target=6200.0,
            multiplier=1.0,
            margin_cost=300.0,
        )
        assert pos.margin_cost == 300.0

    def test_position_margin_cost_defaults_zero(self):
        pos = Position(
            symbol="AAPL",
            direction="long",
            entry_price=150.0,
            shares=10,
            stop_loss=145.0,
            target=160.0,
        )
        assert pos.margin_cost == 0.0

    def test_position_from_dict_with_margin_cost(self):
        data = {
            "symbol": "IBUS500-CFD",
            "direction": "long",
            "entry_price": 6000.0,
            "shares": 6,
            "stop_loss": 5900.0,
            "target": 6200.0,
            "margin_cost": 300.0,
        }
        pos = Position.from_dict(data)
        assert pos.margin_cost == 300.0

    def test_position_from_dict_without_margin_cost(self):
        """Old positions without margin_cost field should default to 0."""
        data = {
            "symbol": "AAPL",
            "direction": "long",
            "entry_price": 150.0,
            "shares": 10,
            "stop_loss": 145.0,
            "target": 160.0,
        }
        pos = Position.from_dict(data)
        assert pos.margin_cost == 0.0

    def test_cfd_margin_cost_calculation(self):
        """CFD margin_cost should be price * multiplier * margin_pct/100."""
        spec = get_cfd_spec("IBUS500-CFD")
        assert spec is not None
        price = 6000.0
        # margin_cost per contract = price * multiplier * margin_pct/100
        expected = price * spec.multiplier * (spec.margin_pct / 100)
        assert expected == pytest.approx(300.0, rel=0.5)  # ~5% of 6000

    def test_cfd_sizing_fits_in_margin_budget(self):
        """calculate_cfd_size should produce contracts whose margin fits in equity cap."""
        spec = get_cfd_spec("IBUS500-CFD")
        equity = 10_000
        contracts = calculate_cfd_size(
            equity=equity,
            price=6000.0,
            max_position_pct=20.0,
            margin_pct=spec.margin_pct,
        )
        margin_per_contract = 6000.0 * (spec.margin_pct / 100)
        total_margin = contracts * margin_per_contract
        max_budget = equity * 0.20
        assert total_margin <= max_budget
        assert contracts >= 1  # Should get at least 1 contract

    def test_futures_sizing_fits_in_margin_budget(self):
        """calculate_futures_size should produce contracts whose margin fits in equity cap."""
        spec = get_contract_spec("MES-FUT")
        assert spec is not None
        equity = 10_000
        contracts = calculate_futures_size(
            equity=equity,
            price=6000.0,
            max_position_pct=20.0,
            multiplier=spec.multiplier,
            margin_per_contract=spec.margin_per_contract,
        )
        total_margin = contracts * spec.margin_per_contract
        max_budget = equity * 0.20
        assert total_margin <= max_budget
        assert contracts >= 1  # MES margin ~$1900, budget $2000 -> 1 contract

    def test_margin_cash_return_matches_pnl(self):
        """Verify margin-based entry/exit produces correct net P&L."""
        # Simulate: enter CFD at 6000, exit at 6100 (100 point profit), 6 contracts
        margin_cost = 300.0  # per contract
        shares = 6
        entry_price = 6000.0
        exit_price = 6100.0
        multiplier = 1.0
        entry_commission = 1.0
        exit_commission = 1.0

        # Entry: deduct margin + commission
        cash = 10_000.0
        cash -= shares * margin_cost + entry_commission  # 10000 - 1801 = 8199

        # Exit: release margin + P&L - commission
        d_sign = 1  # long
        pnl = shares * (exit_price - entry_price) * multiplier * d_sign
        cash += margin_cost * shares + pnl - exit_commission

        # Net P&L should be shares * price_change - commissions
        expected_pnl = (
            shares * (exit_price - entry_price) * multiplier
            - entry_commission
            - exit_commission
        )
        actual_pnl = cash - 10_000.0
        assert actual_pnl == pytest.approx(expected_pnl)

    def test_margin_cash_return_short(self):
        """Verify margin-based short exit produces correct net P&L."""
        margin_cost = 300.0
        shares = 6
        entry_price = 6000.0
        exit_price = 5900.0  # 100 point profit on short
        multiplier = 1.0
        entry_commission = 1.0
        exit_commission = 1.0

        cash = 10_000.0
        cash -= shares * margin_cost + entry_commission

        d_sign = -1  # short
        pnl = shares * (exit_price - entry_price) * multiplier * d_sign  # 6 * 100 = 600
        cash += margin_cost * shares + pnl - exit_commission

        expected_pnl = (
            shares * (entry_price - exit_price) * multiplier
            - entry_commission
            - exit_commission
        )
        actual_pnl = cash - 10_000.0
        assert actual_pnl == pytest.approx(expected_pnl)
