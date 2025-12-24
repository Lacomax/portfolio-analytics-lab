#!/usr/bin/env python3
"""
Tests for Options Trading Module
================================
Comprehensive tests for Black-Scholes pricing and Greeks calculation.
"""

import pytest
import math
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.options.greeks import GreeksCalculator, Greeks, OptionType


class TestBlackScholesPricing:
    """Tests for Black-Scholes option pricing"""

    @pytest.fixture
    def calculator(self):
        return GreeksCalculator(risk_free_rate=0.05)

    def test_call_price_atm(self, calculator):
        """ATM call should have significant time value"""
        price = calculator.calculate_price(
            OptionType.CALL,
            spot=100,
            strike=100,
            time_to_expiry=0.25,  # 3 months
            volatility=0.20
        )
        # ATM call with 3 months, 20% vol should be around $4-5
        assert 3.0 < price < 7.0

    def test_put_price_atm(self, calculator):
        """ATM put should have significant time value"""
        price = calculator.calculate_price(
            OptionType.PUT,
            spot=100,
            strike=100,
            time_to_expiry=0.25,
            volatility=0.20
        )
        assert 2.0 < price < 6.0

    def test_put_call_parity(self, calculator):
        """Put-Call Parity: C - P = S - K*e^(-rT)"""
        spot = 100
        strike = 100
        time_to_expiry = 0.25
        volatility = 0.20
        r = calculator.risk_free_rate

        call = calculator.calculate_price(OptionType.CALL, spot, strike, time_to_expiry, volatility)
        put = calculator.calculate_price(OptionType.PUT, spot, strike, time_to_expiry, volatility)

        lhs = call - put
        rhs = spot - strike * math.exp(-r * time_to_expiry)

        assert lhs == pytest.approx(rhs, rel=0.01)

    def test_deep_itm_call(self, calculator):
        """Deep ITM call should be close to intrinsic value"""
        price = calculator.calculate_price(
            OptionType.CALL,
            spot=150,
            strike=100,
            time_to_expiry=0.1,
            volatility=0.20
        )
        intrinsic = 50
        assert price >= intrinsic
        assert price < intrinsic + 5

    def test_deep_otm_call(self, calculator):
        """Deep OTM call should be close to zero"""
        price = calculator.calculate_price(
            OptionType.CALL,
            spot=50,
            strike=100,
            time_to_expiry=0.1,
            volatility=0.20
        )
        assert price < 0.01

    def test_at_expiration_call_itm(self, calculator):
        """At expiration, ITM call equals intrinsic value"""
        price = calculator.calculate_price(
            OptionType.CALL,
            spot=110,
            strike=100,
            time_to_expiry=0,
            volatility=0.20
        )
        assert price == pytest.approx(10.0)

    def test_at_expiration_call_otm(self, calculator):
        """At expiration, OTM call equals zero"""
        price = calculator.calculate_price(
            OptionType.CALL,
            spot=90,
            strike=100,
            time_to_expiry=0,
            volatility=0.20
        )
        assert price == pytest.approx(0.0)

    def test_at_expiration_put_itm(self, calculator):
        """At expiration, ITM put equals intrinsic value"""
        price = calculator.calculate_price(
            OptionType.PUT,
            spot=90,
            strike=100,
            time_to_expiry=0,
            volatility=0.20
        )
        assert price == pytest.approx(10.0)

    def test_at_expiration_put_otm(self, calculator):
        """At expiration, OTM put equals zero"""
        price = calculator.calculate_price(
            OptionType.PUT,
            spot=110,
            strike=100,
            time_to_expiry=0,
            volatility=0.20
        )
        assert price == pytest.approx(0.0)

    def test_higher_volatility_increases_call_price(self, calculator):
        """Higher volatility should increase call price"""
        low_vol_price = calculator.calculate_price(
            OptionType.CALL, spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.10
        )
        high_vol_price = calculator.calculate_price(
            OptionType.CALL, spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.40
        )
        assert high_vol_price > low_vol_price

    def test_higher_volatility_increases_put_price(self, calculator):
        """Higher volatility should increase put price"""
        low_vol_price = calculator.calculate_price(
            OptionType.PUT, spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.10
        )
        high_vol_price = calculator.calculate_price(
            OptionType.PUT, spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.40
        )
        assert high_vol_price > low_vol_price

    def test_longer_expiry_increases_price(self, calculator):
        """Longer time to expiry should increase option price"""
        short_expiry = calculator.calculate_price(
            OptionType.CALL, spot=100, strike=100,
            time_to_expiry=0.1, volatility=0.20
        )
        long_expiry = calculator.calculate_price(
            OptionType.CALL, spot=100, strike=100,
            time_to_expiry=1.0, volatility=0.20
        )
        assert long_expiry > short_expiry

    def test_call_price_increases_with_spot(self, calculator):
        """Call price should increase as spot increases"""
        low_spot = calculator.calculate_price(
            OptionType.CALL, spot=95, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        high_spot = calculator.calculate_price(
            OptionType.CALL, spot=105, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert high_spot > low_spot

    def test_put_price_decreases_with_spot(self, calculator):
        """Put price should decrease as spot increases"""
        low_spot = calculator.calculate_price(
            OptionType.PUT, spot=95, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        high_spot = calculator.calculate_price(
            OptionType.PUT, spot=105, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert low_spot > high_spot


class TestGreeksCalculation:
    """Tests for Greeks calculation"""

    @pytest.fixture
    def calculator(self):
        return GreeksCalculator(risk_free_rate=0.05)

    def test_call_delta_bounds(self, calculator):
        """Call delta should be between 0 and 1"""
        greeks = calculator.calculate_greeks(
            OptionType.CALL,
            spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert 0 < greeks.delta < 1

    def test_put_delta_bounds(self, calculator):
        """Put delta should be between -1 and 0"""
        greeks = calculator.calculate_greeks(
            OptionType.PUT,
            spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert -1 < greeks.delta < 0

    def test_call_put_delta_relationship(self, calculator):
        """Call delta minus Put delta should equal 1"""
        call_greeks = calculator.calculate_greeks(
            OptionType.CALL, spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        put_greeks = calculator.calculate_greeks(
            OptionType.PUT, spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert call_greeks.delta - put_greeks.delta == pytest.approx(1.0, rel=0.01)

    def test_atm_call_delta_approximately_half(self, calculator):
        """ATM call delta should be approximately 0.5"""
        greeks = calculator.calculate_greeks(
            OptionType.CALL,
            spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert 0.48 < greeks.delta < 0.60

    def test_deep_itm_call_delta_near_one(self, calculator):
        """Deep ITM call delta should approach 1"""
        greeks = calculator.calculate_greeks(
            OptionType.CALL,
            spot=150, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert greeks.delta > 0.95

    def test_deep_otm_call_delta_near_zero(self, calculator):
        """Deep OTM call delta should approach 0"""
        greeks = calculator.calculate_greeks(
            OptionType.CALL,
            spot=50, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert greeks.delta < 0.05

    def test_gamma_positive(self, calculator):
        """Gamma should be positive for long options"""
        greeks = calculator.calculate_greeks(
            OptionType.CALL,
            spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert greeks.gamma > 0

    def test_gamma_same_for_call_and_put(self, calculator):
        """Gamma should be the same for calls and puts"""
        call_greeks = calculator.calculate_greeks(
            OptionType.CALL, spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        put_greeks = calculator.calculate_greeks(
            OptionType.PUT, spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert call_greeks.gamma == pytest.approx(put_greeks.gamma, rel=0.01)

    def test_gamma_highest_at_atm(self, calculator):
        """Gamma should be highest at ATM"""
        atm = calculator.calculate_greeks(
            OptionType.CALL, spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        ).gamma
        itm = calculator.calculate_greeks(
            OptionType.CALL, spot=115, strike=100,
            time_to_expiry=0.25, volatility=0.20
        ).gamma
        otm = calculator.calculate_greeks(
            OptionType.CALL, spot=85, strike=100,
            time_to_expiry=0.25, volatility=0.20
        ).gamma

        assert atm > itm
        assert atm > otm

    def test_theta_negative_for_long_call(self, calculator):
        """Theta should be negative (time decay)"""
        greeks = calculator.calculate_greeks(
            OptionType.CALL,
            spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert greeks.theta < 0

    def test_theta_negative_for_long_put(self, calculator):
        """Theta should be negative for puts"""
        greeks = calculator.calculate_greeks(
            OptionType.PUT,
            spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert greeks.theta < 0

    def test_theta_accelerates_near_expiration(self, calculator):
        """Theta should accelerate near expiration"""
        long_term = abs(calculator.calculate_greeks(
            OptionType.CALL, spot=100, strike=100,
            time_to_expiry=1.0, volatility=0.20
        ).theta)
        short_term = abs(calculator.calculate_greeks(
            OptionType.CALL, spot=100, strike=100,
            time_to_expiry=0.05, volatility=0.20
        ).theta)

        assert short_term > long_term

    def test_vega_positive(self, calculator):
        """Vega should be positive for long options"""
        greeks = calculator.calculate_greeks(
            OptionType.CALL,
            spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert greeks.vega > 0

    def test_vega_same_for_call_and_put(self, calculator):
        """Vega should be same for calls and puts"""
        call_greeks = calculator.calculate_greeks(
            OptionType.CALL, spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        put_greeks = calculator.calculate_greeks(
            OptionType.PUT, spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert call_greeks.vega == pytest.approx(put_greeks.vega, rel=0.01)

    def test_vega_higher_for_longer_term(self, calculator):
        """Longer-dated options have higher vega"""
        short = calculator.calculate_greeks(
            OptionType.CALL, spot=100, strike=100,
            time_to_expiry=0.1, volatility=0.20
        ).vega
        long = calculator.calculate_greeks(
            OptionType.CALL, spot=100, strike=100,
            time_to_expiry=1.0, volatility=0.20
        ).vega

        assert long > short

    def test_rho_positive_for_call(self, calculator):
        """Rho positive for calls"""
        greeks = calculator.calculate_greeks(
            OptionType.CALL,
            spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert greeks.rho > 0

    def test_rho_negative_for_put(self, calculator):
        """Rho negative for puts"""
        greeks = calculator.calculate_greeks(
            OptionType.PUT,
            spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        assert greeks.rho < 0

    def test_greeks_at_expiration(self, calculator):
        """At expiration, gamma/theta/vega should be zero"""
        greeks = calculator.calculate_greeks(
            OptionType.CALL,
            spot=100, strike=100,
            time_to_expiry=0, volatility=0.20
        )
        assert greeks.gamma == 0
        assert greeks.theta == 0
        assert greeks.vega == 0

    def test_itm_call_delta_at_expiration(self, calculator):
        """ITM call at expiration has delta of 1"""
        greeks = calculator.calculate_greeks(
            OptionType.CALL,
            spot=110, strike=100,
            time_to_expiry=0, volatility=0.20
        )
        assert greeks.delta == 1.0

    def test_otm_call_delta_at_expiration(self, calculator):
        """OTM call at expiration has delta of 0"""
        greeks = calculator.calculate_greeks(
            OptionType.CALL,
            spot=90, strike=100,
            time_to_expiry=0, volatility=0.20
        )
        assert greeks.delta == 0.0

    def test_itm_put_delta_at_expiration(self, calculator):
        """ITM put at expiration has delta of -1"""
        greeks = calculator.calculate_greeks(
            OptionType.PUT,
            spot=90, strike=100,
            time_to_expiry=0, volatility=0.20
        )
        assert greeks.delta == -1.0

    def test_greeks_to_dict(self, calculator):
        """Greeks conversion to dictionary"""
        greeks = calculator.calculate_greeks(
            OptionType.CALL,
            spot=100, strike=100,
            time_to_expiry=0.25, volatility=0.20
        )
        d = greeks.to_dict()
        assert "delta" in d
        assert "gamma" in d
        assert "theta" in d
        assert "vega" in d
        assert "rho" in d
        assert isinstance(d["delta"], float)


class TestImpliedVolatility:
    """Tests for implied volatility calculation"""

    @pytest.fixture
    def calculator(self):
        return GreeksCalculator(risk_free_rate=0.05)

    def test_iv_recovery(self, calculator):
        """Calculate price then recover IV gives same volatility"""
        original_iv = 0.25
        spot = 100
        strike = 100
        time_to_expiry = 0.25

        price = calculator.calculate_price(
            OptionType.CALL, spot, strike, time_to_expiry, original_iv
        )
        recovered_iv = calculator.calculate_implied_volatility(
            OptionType.CALL, price, spot, strike, time_to_expiry
        )

        assert recovered_iv == pytest.approx(original_iv, rel=0.02)

    def test_iv_recovery_different_vols(self, calculator):
        """IV recovery works across volatility levels"""
        spot = 100
        strike = 100
        time_to_expiry = 0.25

        for vol in [0.10, 0.20, 0.30, 0.50]:
            price = calculator.calculate_price(
                OptionType.CALL, spot, strike, time_to_expiry, vol
            )
            recovered = calculator.calculate_implied_volatility(
                OptionType.CALL, price, spot, strike, time_to_expiry
            )
            assert recovered == pytest.approx(vol, rel=0.02)

    def test_iv_put(self, calculator):
        """IV works for puts"""
        original_iv = 0.30
        spot = 100
        strike = 105
        time_to_expiry = 0.5

        price = calculator.calculate_price(
            OptionType.PUT, spot, strike, time_to_expiry, original_iv
        )
        recovered_iv = calculator.calculate_implied_volatility(
            OptionType.PUT, price, spot, strike, time_to_expiry
        )

        assert recovered_iv == pytest.approx(original_iv, rel=0.02)

    def test_iv_returns_none_at_expiration(self, calculator):
        """IV returns None at expiration"""
        iv = calculator.calculate_implied_volatility(
            OptionType.CALL,
            market_price=5.0,
            spot=100, strike=100,
            time_to_expiry=0
        )
        assert iv is None


class TestPortfolioGreeks:
    """Tests for portfolio-level Greeks"""

    @pytest.fixture
    def calculator(self):
        return GreeksCalculator(risk_free_rate=0.05)

    def test_single_call_position(self, calculator):
        """Single call has positive delta"""
        positions = [
            {"type": "CALL", "strike": 100, "dte": 30, "quantity": 1}
        ]
        result = calculator.analyze_position_greeks(positions, spot=100, volatility=0.20)

        assert result["total_delta"] > 0
        assert result["total_gamma"] > 0
        assert result["total_theta"] < 0
        assert result["total_vega"] > 0
        assert "delta_dollars" in result

    def test_single_put_position(self, calculator):
        """Single put has negative delta"""
        positions = [
            {"type": "PUT", "strike": 100, "dte": 30, "quantity": 1}
        ]
        result = calculator.analyze_position_greeks(positions, spot=100, volatility=0.20)

        assert result["total_delta"] < 0
        assert result["total_gamma"] > 0

    def test_straddle_near_zero_delta(self, calculator):
        """ATM straddle has near-zero delta"""
        positions = [
            {"type": "CALL", "strike": 100, "dte": 30, "quantity": 1},
            {"type": "PUT", "strike": 100, "dte": 30, "quantity": 1}
        ]
        result = calculator.analyze_position_greeks(positions, spot=100, volatility=0.20)

        assert abs(result["total_delta"]) < 10

    def test_straddle_double_gamma_vega(self, calculator):
        """Straddle doubles gamma and vega"""
        single_call = [{"type": "CALL", "strike": 100, "dte": 30, "quantity": 1}]
        straddle = [
            {"type": "CALL", "strike": 100, "dte": 30, "quantity": 1},
            {"type": "PUT", "strike": 100, "dte": 30, "quantity": 1}
        ]

        call_result = calculator.analyze_position_greeks(single_call, spot=100)
        straddle_result = calculator.analyze_position_greeks(straddle, spot=100)

        assert straddle_result["total_gamma"] == pytest.approx(2 * call_result["total_gamma"], rel=0.01)
        assert straddle_result["total_vega"] == pytest.approx(2 * call_result["total_vega"], rel=0.01)

    def test_short_position_reverses_signs(self, calculator):
        """Short position reverses Greek signs"""
        long_pos = [{"type": "CALL", "strike": 100, "dte": 30, "quantity": 1}]
        short_pos = [{"type": "CALL", "strike": 100, "dte": 30, "quantity": -1}]

        long_result = calculator.analyze_position_greeks(long_pos, spot=100)
        short_result = calculator.analyze_position_greeks(short_pos, spot=100)

        assert short_result["total_delta"] == pytest.approx(-long_result["total_delta"], rel=0.01)
        assert short_result["total_gamma"] == pytest.approx(-long_result["total_gamma"], rel=0.01)
        assert short_result["total_theta"] == pytest.approx(-long_result["total_theta"], rel=0.01)
        assert short_result["total_vega"] == pytest.approx(-long_result["total_vega"], rel=0.01)

    def test_multiple_contracts_scales(self, calculator):
        """Multiple contracts scale Greeks"""
        single = [{"type": "CALL", "strike": 100, "dte": 30, "quantity": 1}]
        triple = [{"type": "CALL", "strike": 100, "dte": 30, "quantity": 3}]

        single_result = calculator.analyze_position_greeks(single, spot=100)
        triple_result = calculator.analyze_position_greeks(triple, spot=100)

        assert triple_result["total_delta"] == pytest.approx(3 * single_result["total_delta"], rel=0.01)

    def test_delta_dollars_calculation(self, calculator):
        """Delta dollars equals delta times spot"""
        positions = [{"type": "CALL", "strike": 100, "dte": 30, "quantity": 1}]
        spot = 100

        result = calculator.analyze_position_greeks(positions, spot=spot)

        expected = result["total_delta"] * spot
        assert result["delta_dollars"] == pytest.approx(expected, rel=0.01)


class TestNormalDistribution:
    """Test internal normal distribution functions"""

    @pytest.fixture
    def calculator(self):
        return GreeksCalculator()

    def test_norm_cdf_bounds(self, calculator):
        """CDF bounded by 0 and 1"""
        assert 0 <= calculator._norm_cdf(-10) < 0.001
        assert 0.999 < calculator._norm_cdf(10) <= 1
        assert calculator._norm_cdf(0) == pytest.approx(0.5)

    def test_norm_cdf_symmetry(self, calculator):
        """CDF symmetric: N(x) + N(-x) = 1"""
        for x in [-2, -1, 0, 1, 2]:
            assert calculator._norm_cdf(x) + calculator._norm_cdf(-x) == pytest.approx(1.0)

    def test_norm_pdf_properties(self, calculator):
        """PDF has expected properties"""
        assert calculator._norm_pdf(0) > calculator._norm_pdf(1)
        assert calculator._norm_pdf(0) > calculator._norm_pdf(-1)
        assert calculator._norm_pdf(1) == pytest.approx(calculator._norm_pdf(-1))
        assert calculator._norm_pdf(0) > 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
