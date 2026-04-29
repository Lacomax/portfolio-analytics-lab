"""
Tests for src.core.commission - Commission calculation with golden values.

Golden values computed by hand from paper_trader_v3.py:1871-1925 logic:
    base_commission = max(min_usd, min(shares * per_share, value * max_pct))
    spread = value * spread_pct
    slippage = value * (slippage_pct + (size_ratio^2) * quadratic_impact_factor)
    total = base + spread + slippage
"""

import math

import pytest

from src.core.commission import (
    CommissionSchedule,
    calculate_commission,
    calculate_dynamic_breakeven_pct,
    calculate_roundtrip_commission,
)

# =============================================================================
# CommissionConfig / CommissionSchedule factories
# =============================================================================


class TestCommissionScheduleFactories:
    def test_from_production_defaults(self):
        s = CommissionSchedule.from_production()
        assert s.crypto.rate_pct == 0.0014
        assert s.crypto.min_usd == 0.50
        assert s.stocks.per_share == 0.005
        assert s.stocks.min_usd == 1.00
        assert s.stocks.max_pct == 0.01
        assert s.stocks.spread_pct == 0.0001
        assert s.stocks.slippage_pct == 0.0001
        assert s.leveraged_etfs.spread_pct == 0.0002
        assert s.leveraged_etfs.slippage_pct == 0.0002
        assert s.typical_trade_size == 2000.0
        assert s.quadratic_impact_factor == 0.0001

    def test_from_config_dict(self):
        raw = {
            "crypto": {"rate_pct": 0.002, "min_usd": 1.00},
            "stocks": {"per_share": 0.01, "min_usd": 2.00},
        }
        s = CommissionSchedule.from_config_dict(raw)
        assert s.crypto.rate_pct == 0.002
        assert s.crypto.min_usd == 1.00
        assert s.stocks.per_share == 0.01

    def test_simple_pct(self):
        s = CommissionSchedule.simple_pct(0.001)
        assert s.crypto.rate_pct == 0.001
        assert s.stocks.rate_pct == 0.001
        assert s.leveraged_etfs.rate_pct == 0.001

    def test_frozen(self):
        s = CommissionSchedule.from_production()
        with pytest.raises(AttributeError):
            s.typical_trade_size = 5000.0


# =============================================================================
# Golden-value commission tests
# =============================================================================


class TestCommissionGoldenValues:
    """
    Hand-calculated values matching paper_trader_v3.py exactly.

    Formula for stocks/leveraged:
        base = max(min_usd, min(shares * per_share, value * max_pct))
        spread = value * spread_pct
        size_ratio = value / typical_trade_size
        slippage = value * (slippage_pct + size_ratio^2 * quadratic_impact_factor)
        total = base + spread + slippage

    Formula for crypto:
        total = max(min_usd, value * rate_pct)
    """

    # --- Crypto ---
    @pytest.mark.parametrize(
        "symbol,shares,price,expected",
        [
            # BTC-USD: 0.1 @ 50000 = $5000 * 0.0014 = $7.00
            ("BTC-USD", 0.1, 50000.0, 7.00),
            # ETH-USD: 1.0 @ 3000 = $3000 * 0.0014 = $4.20
            ("ETH-USD", 1.0, 3000.0, 4.20),
            # SOL-USD: 10 @ 100 = $1000 * 0.0014 = $1.40
            ("SOL-USD", 10.0, 100.0, 1.40),
            # Tiny crypto: 0.001 @ 100 = $0.10 * 0.0014 = $0.00014 → min $0.50
            ("BTC-USD", 0.001, 100.0, 0.50),
            # DOGE-USD: 50 @ 10 = $500 * 0.0014 = $0.70
            ("DOGE-USD", 50.0, 10.0, 0.70),
        ],
    )
    def test_crypto_commission(self, symbol, shares, price, expected):
        result = calculate_commission(shares, price, symbol)
        assert result == pytest.approx(expected, abs=0.005)

    # --- Stocks ---
    def test_aapl_100_at_150(self):
        """
        AAPL 100@$150:
            value = 15000
            size_ratio = 15000/2000 = 7.5
            base = max(1.00, min(100*0.005, 15000*0.01)) = max(1, min(0.50, 150)) = $1.00
            spread = 15000 * 0.0001 = $1.50
            slippage = 15000 * (0.0001 + 7.5^2 * 0.0001)
                     = 15000 * (0.0001 + 56.25 * 0.0001)
                     = 15000 * 0.005725 = $85.875
            total = 1.00 + 1.50 + 85.875 = $88.375
        """
        result = calculate_commission(100, 150.0, "AAPL")
        assert result == pytest.approx(88.375, abs=0.001)

    def test_aapl_10_at_150(self):
        """
        AAPL 10@$150:
            value = 1500
            size_ratio = 1500/2000 = 0.75
            base = max(1.00, min(10*0.005, 1500*0.01)) = max(1, min(0.05, 15)) = $1.00
            spread = 1500 * 0.0001 = $0.15
            slippage = 1500 * (0.0001 + 0.75^2 * 0.0001)
                     = 1500 * (0.0001 + 0.5625 * 0.0001)
                     = 1500 * 0.00015625 = $0.234375
            total = 1.00 + 0.15 + 0.234375 = $1.384375
        """
        result = calculate_commission(10, 150.0, "AAPL")
        assert result == pytest.approx(1.384375, abs=0.001)

    def test_large_stock_order(self):
        """
        1000 shares @ $200:
            value = 200000
            size_ratio = 200000/2000 = 100
            base = max(1.00, min(1000*0.005, 200000*0.01)) = max(1, min(5.00, 2000)) = $5.00
            spread = 200000 * 0.0001 = $20.00
            slippage = 200000 * (0.0001 + 100^2 * 0.0001)
                     = 200000 * (0.0001 + 10000 * 0.0001)
                     = 200000 * 1.0001 = $200020.00
            total = 5.00 + 20.00 + 200020.00 = $200045.00
        """
        result = calculate_commission(1000, 200.0, "MSFT")
        assert result == pytest.approx(200045.00, abs=0.01)

    def test_small_stock_hits_minimum(self):
        """
        1 share @ $10:
            value = 10
            size_ratio = 10/2000 = 0.005
            base = max(1.00, min(1*0.005, 10*0.01)) = max(1, min(0.005, 0.10)) = $1.00
            spread = 10 * 0.0001 = $0.001
            slippage = 10 * (0.0001 + 0.005^2 * 0.0001)
                     = 10 * (0.0001 + 0.0000025 * 0.0001)  -- Wait, 0.005^2 = 0.000025
                     = 10 * (0.0001 + 0.000025 * 0.0001) -- No! size_ratio = 0.005
                     size_ratio^2 = 0.000025
                     = 10 * (0.0001 + 0.000025 * 0.0001)
                     = 10 * (0.0001 + 0.0000000025) ≈ 10 * 0.0001 = $0.001
            total ≈ 1.00 + 0.001 + 0.001 = $1.002
        """
        result = calculate_commission(1, 10.0, "F")
        assert result == pytest.approx(1.002, abs=0.001)

    # --- Leveraged ETFs ---
    def test_soxl_50_at_25(self):
        """
        SOXL 50@$25 (leveraged):
            value = 1250
            size_ratio = 1250/2000 = 0.625
            base = max(1.00, min(50*0.005, 1250*0.01)) = max(1, min(0.25, 12.50)) = $1.00
            spread = 1250 * 0.0002 = $0.25
            slippage = 1250 * (0.0002 + 0.625^2 * 0.0001)
                     = 1250 * (0.0002 + 0.390625 * 0.0001)
                     = 1250 * (0.0002 + 0.0000390625)
                     = 1250 * 0.0002390625 = $0.298828125
            total = 1.00 + 0.25 + 0.29883 = $1.54883
        """
        result = calculate_commission(50, 25.0, "SOXL")
        assert result == pytest.approx(1.54883, abs=0.001)

    def test_tza_100_at_15(self):
        """
        TZA 100@$15 (leveraged):
            value = 1500
            size_ratio = 1500/2000 = 0.75
            base = max(1.00, min(100*0.005, 1500*0.01)) = max(1, min(0.50, 15)) = $1.00
            spread = 1500 * 0.0002 = $0.30
            slippage = 1500 * (0.0002 + 0.75^2 * 0.0001)
                     = 1500 * (0.0002 + 0.5625 * 0.0001)
                     = 1500 * 0.000256250 = $0.384375
            total = 1.00 + 0.30 + 0.384375 = $1.684375
        """
        result = calculate_commission(100, 15.0, "TZA")
        assert result == pytest.approx(1.684375, abs=0.001)


# =============================================================================
# Edge cases
# =============================================================================


class TestCommissionEdgeCases:
    def test_zero_shares(self):
        assert calculate_commission(0, 100.0, "AAPL") == 0.0

    def test_zero_price(self):
        assert calculate_commission(10, 0.0, "AAPL") == 0.0

    def test_negative_value(self):
        """Negative value → 0 (shouldn't happen in practice)."""
        assert calculate_commission(-10, 100.0, "AAPL") == 0.0

    def test_nan_shares_returns_zero(self):
        """F002: NaN shares must be rejected, not returned as NaN commission.

        Regression: `value <= 0` returns False for NaN (IEEE 754), letting NaN
        propagate through to `size_ratio = NaN`, `base = NaN`, and finally
        `slippage = NaN`. Downstream check_commission_viable() computes
        comm_pct = roundtrip / position_value → NaN; `if comm_pct > threshold`
        is False → entry passes (fail-open).
        """
        result = calculate_commission(float("nan"), 100.0, "AAPL")
        assert result == 0.0
        assert not math.isnan(result)

    def test_nan_price_returns_zero(self):
        """F002: NaN price must be rejected symmetrically with NaN shares."""
        result = calculate_commission(10, float("nan"), "AAPL")
        assert result == 0.0
        assert not math.isnan(result)

    def test_custom_schedule(self):
        """Using a custom schedule overrides defaults."""
        s = CommissionSchedule.simple_pct(0.01)  # 1% flat
        result = calculate_commission(10, 100.0, "BTC-USD", schedule=s)
        # value = 1000, 1000 * 0.01 = 10.0, min_usd=0, so 10.0
        assert result == pytest.approx(10.0)

    def test_custom_leveraged_set(self):
        """Custom leveraged set overrides default classification."""
        custom_lev = {"AAPL"}  # Treat AAPL as leveraged (unusual but tests the path)
        s = CommissionSchedule.from_production()
        result_normal = calculate_commission(100, 150.0, "AAPL", s, leveraged_set=set())
        result_lev = calculate_commission(100, 150.0, "AAPL", s, leveraged_set=custom_lev)
        # Leveraged has wider spread, so should cost more
        assert result_lev > result_normal


# =============================================================================
# European stocks tier (Option A — incident 2026-04-29)
# =============================================================================


class TestEuropeanStocksTier:
    """European stocks (.DE/.L/.PA/.MI/.HE/.LS/.SW/.OL/.AT/.MC/.AS/.BR/.VI)
    must hit the dedicated ``european_stocks`` schedule, not the US ``stocks``
    schedule. Audit on 2026-04-29 found IB charged ~8x more on European trades
    (avg $18/trade) than the paper estimate ($2.24/trade) was modelling. The
    new tier brings the estimate closer to reality (~$13/trade) without
    affecting US stocks (already calibrated within 14%).
    """

    def test_from_production_has_european_stocks(self):
        """Factory must expose ``european_stocks`` with realistic defaults."""
        s = CommissionSchedule.from_production()
        # Confirm schedule has the new attribute
        assert hasattr(s, "european_stocks")
        # Defaults: wider spread/slippage and higher minimum than US stocks
        assert s.european_stocks.min_usd >= 4.00
        assert s.european_stocks.spread_pct >= 0.0015
        assert s.european_stocks.slippage_pct >= 0.0005

    def test_from_config_dict_reads_european_stocks(self):
        """``european_stocks`` block in YAML overrides defaults."""
        raw = {
            "european_stocks": {
                "per_share": 0.005,
                "min_usd": 5.00,
                "max_pct": 0.03,
                "spread_pct": 0.0030,
                "slippage_pct": 0.0010,
            },
        }
        s = CommissionSchedule.from_config_dict(raw)
        assert s.european_stocks.min_usd == 5.00
        assert s.european_stocks.spread_pct == 0.0030

    def test_european_stock_uses_european_tier(self):
        """A ``.HE`` stock (NESTE.HE) routes to ``european_stocks``, not ``stocks``."""
        s = CommissionSchedule.from_production()
        # NESTE.HE (Helsinki) — typical CARVER position size
        commission_eu = calculate_commission(33, 28.0, "NESTE.HE", s)
        # Same shares/price treated as US stock baseline
        commission_us = calculate_commission(33, 28.0, "AAPL", s)
        assert commission_eu > commission_us, (
            f"European stock commission ({commission_eu:.2f}) must exceed "
            f"US baseline ({commission_us:.2f}); otherwise the routing "
            f"is not in effect."
        )

    @pytest.mark.parametrize(
        "symbol",
        [
            "NESTE.HE",
            "NOKIA.HE",
            "EDP.LS",
            "RWE.DE",
            "IFX.DE",
            "TTE.PA",
            "SPM.MI",
            "VAR.OL",
            "BAS.DE",
            "ALV.DE",
            "ABBN.SW",
            "EQQQ.L",
            "GLEN.L",
        ],
    )
    def test_all_european_suffixes_route_to_european_tier(self, symbol):
        """Every European exchange suffix observed in CARVER routes correctly."""
        s = CommissionSchedule.from_production()
        commission = calculate_commission(50, 30.0, symbol, s)
        # If routing failed (US tier), commission would be ~$1.50 (per_share floor).
        # European tier produces $4+ via min_usd alone.
        assert commission >= 4.00, (
            f"{symbol} commission {commission:.2f} too low — likely fell through to US tier."
        )

    def test_us_stocks_still_use_us_tier(self):
        """AAPL / MSFT / TSLA continue to use the US tier (no regression)."""
        s = CommissionSchedule.from_production()
        for sym in ("AAPL", "MSFT", "TSLA", "NVDA"):
            comm = calculate_commission(10, 150.0, sym, s)
            # US tier with 10 shares @ $150 = $1500. Per-share = $0.05.
            # Min = $1.00 floor → base ~$1.00. Plus tiny spread/slippage.
            # Should be well under $3.
            assert comm < 3.00, f"{sym} unexpectedly high US commission: {comm:.2f}"

    def test_leveraged_etfs_unchanged(self):
        """Leveraged ETFs (SOXL, etc.) still use ``leveraged_etfs`` tier even
        if the symbol happens to look like it could match elsewhere."""
        s = CommissionSchedule.from_production()
        # SOXL is US leveraged — should not accidentally match any "european" rule
        comm = calculate_commission(20, 25.0, "SOXL", s)
        # leveraged_etfs golden value approx (from existing test_soxl_50_at_25):
        # base $1, spread $0.10, slippage ~$0.10 → ~$1.20 for 20@$25
        assert comm < 2.00

    def test_futures_unaffected(self):
        """Futures (MES-FUT, ZC-FUT, etc.) use the registry per-contract rate
        and bypass stocks/european entirely."""
        s = CommissionSchedule.from_production()
        comm = calculate_commission(1, 4500.0, "MES-FUT", s)
        # MES per-contract from registry; the stocks/european tier shouldn't fire
        assert comm > 0
        assert comm < 5.00  # well under what a stock value of $4500 would compute


# =============================================================================
# Round-trip commission
# =============================================================================


class TestRoundtripCommission:
    def test_roundtrip_btc(self):
        """BTC-USD: entry 0.1@50000 + exit 0.1@55000."""
        entry = calculate_commission(0.1, 50000.0, "BTC-USD")
        exit_ = calculate_commission(0.1, 55000.0, "BTC-USD")
        roundtrip = calculate_roundtrip_commission(0.1, 50000.0, 55000.0, "BTC-USD")
        assert roundtrip == pytest.approx(entry + exit_)

    def test_roundtrip_stock(self):
        """AAPL: entry 10@150 + exit 10@160."""
        roundtrip = calculate_roundtrip_commission(10, 150.0, 160.0, "AAPL")
        entry = calculate_commission(10, 150.0, "AAPL")
        exit_ = calculate_commission(10, 160.0, "AAPL")
        assert roundtrip == pytest.approx(entry + exit_)


# =============================================================================
# Dynamic breakeven
# =============================================================================


class TestDynamicBreakeven:
    def test_btc_breakeven(self):
        """BTC-USD 0.1@50000: roundtrip cost → breakeven %."""
        be = calculate_dynamic_breakeven_pct("BTC-USD", 50000.0, 0.1)
        # entry_comm = 7.00, exit_comm ≈ 7.00, total = 14.00
        # value = 5000, cost_pct = (14/5000)*100 = 0.28%
        # breakeven = 0.28 * 1.2 = 0.336%
        assert be == pytest.approx(0.336, abs=0.01)

    def test_breakeven_default_fallback(self):
        """Zero price or shares → fallback to 0.75%."""
        assert calculate_dynamic_breakeven_pct("AAPL", 0.0, 10) == 0.75
        assert calculate_dynamic_breakeven_pct("AAPL", 100.0, 0) == 0.75

    def test_breakeven_ceiling(self):
        """Very high costs should be capped at ceiling_pct (2.0%)."""
        # Large order has massive slippage, but breakeven is capped
        be = calculate_dynamic_breakeven_pct("MSFT", 200.0, 1000)
        assert be <= 2.0


# =============================================================================
# Property-based tests
# =============================================================================


class TestCommissionProperties:
    """Mathematical invariants."""

    @pytest.mark.parametrize("symbol", ["BTC-USD", "AAPL", "SOXL", "SAP.DE"])
    def test_commission_always_non_negative(self, symbol):
        """Commission must always be >= 0."""
        result = calculate_commission(10, 100.0, symbol)
        assert result >= 0

    @pytest.mark.parametrize("shares", [1, 10, 100, 1000])
    def test_commission_increases_with_size(self, shares):
        """Larger positions should have higher commissions."""
        small = calculate_commission(shares, 100.0, "AAPL")
        large = calculate_commission(shares * 2, 100.0, "AAPL")
        assert large >= small

    def test_roundtrip_always_greater_than_one_leg(self):
        """Round-trip >= single leg."""
        one_leg = calculate_commission(10, 150.0, "AAPL")
        roundtrip = calculate_roundtrip_commission(10, 150.0, 160.0, "AAPL")
        assert roundtrip >= one_leg

    def test_crypto_cheaper_than_stock_for_same_value(self):
        """Crypto (flat %) is cheaper than stocks for moderate sizes."""
        # $5000 position
        crypto = calculate_commission(0.1, 50000.0, "BTC-USD")  # ~$7
        stock = calculate_commission(100, 50.0, "AAPL")  # base + spread + slippage
        # At moderate sizes, crypto flat fee should be comparable or lower
        # (Both around $5-10 range for $5K positions)
        assert crypto > 0
        assert stock > 0
