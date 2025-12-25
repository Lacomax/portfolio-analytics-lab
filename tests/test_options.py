"""
Tests for Options Analytics Module
==================================
Comprehensive tests for options pricing and Greeks.
"""

import pytest
import numpy as np
from datetime import datetime, timedelta
from src.options import (
    OptionType,
    OptionContract,
    OptionGreeks,
    BlackScholes,
    ImpliedVolatility,
    OptionPayoff,
    OptionStrategy,
    OptionsAnalyzer,
)


class TestOptionType:
    """Tests for OptionType enum"""

    def test_enum_values(self):
        assert OptionType.CALL.value == "call"
        assert OptionType.PUT.value == "put"


class TestOptionContract:
    """Tests for OptionContract dataclass"""

    @pytest.fixture
    def sample_contract(self):
        return OptionContract(
            symbol="AAPL240119C150",
            option_type=OptionType.CALL,
            strike=150.0,
            expiry=datetime(2024, 1, 19),
            underlying_price=155.0,
            bid=6.50,
            ask=6.70,
            last=6.60,
            volume=1000,
            open_interest=5000,
            implied_volatility=0.25
        )

    def test_create_contract(self, sample_contract):
        assert sample_contract.strike == 150.0
        assert sample_contract.option_type == OptionType.CALL

    def test_mid_price(self, sample_contract):
        assert sample_contract.mid == 6.60

    def test_spread(self, sample_contract):
        assert sample_contract.spread == pytest.approx(0.20)

    def test_spread_pct(self, sample_contract):
        expected = 0.20 / 6.60 * 100
        assert sample_contract.spread_pct == pytest.approx(expected)

    def test_is_itm_call_true(self, sample_contract):
        # Strike 150, underlying 155
        assert sample_contract.is_itm is True

    def test_is_itm_call_false(self):
        contract = OptionContract(
            symbol="AAPL", option_type=OptionType.CALL,
            strike=160.0, expiry=datetime(2024, 1, 19),
            underlying_price=155.0, bid=2.0, ask=2.20,
            last=2.10, volume=100, open_interest=500
        )
        assert contract.is_itm is False

    def test_is_itm_put(self):
        contract = OptionContract(
            symbol="AAPL", option_type=OptionType.PUT,
            strike=160.0, expiry=datetime(2024, 1, 19),
            underlying_price=155.0, bid=5.0, ask=5.20,
            last=5.10, volume=100, open_interest=500
        )
        assert contract.is_itm is True

    def test_moneyness(self, sample_contract):
        assert sample_contract.moneyness == pytest.approx(155 / 150)

    def test_to_dict(self, sample_contract):
        d = sample_contract.to_dict()
        assert d["type"] == "call"
        assert d["strike"] == 150.0
        assert d["is_itm"] is True


class TestOptionGreeks:
    """Tests for OptionGreeks dataclass"""

    def test_create_greeks(self):
        greeks = OptionGreeks(
            delta=0.55,
            gamma=0.02,
            theta=-0.05,
            vega=0.15,
            rho=0.10
        )
        assert greeks.delta == 0.55
        assert greeks.gamma == 0.02

    def test_to_dict(self):
        greeks = OptionGreeks(0.55, 0.02, -0.05, 0.15, 0.10)
        d = greeks.to_dict()
        assert d["delta"] == 0.55
        assert d["theta"] == -0.05


class TestBlackScholes:
    """Tests for Black-Scholes pricing"""

    def test_call_price_itm(self):
        # ITM call should be worth at least intrinsic
        price = BlackScholes.call_price(S=110, K=100, T=0.25, r=0.05, sigma=0.2)
        assert price >= 10  # At least intrinsic value

    def test_call_price_otm(self):
        # OTM call has only time value
        price = BlackScholes.call_price(S=90, K=100, T=0.25, r=0.05, sigma=0.2)
        assert 0 < price < 10  # Positive but less than strike diff

    def test_call_price_atm(self):
        price = BlackScholes.call_price(S=100, K=100, T=0.25, r=0.05, sigma=0.2)
        assert 0 < price < 20

    def test_put_price_itm(self):
        # ITM put: intrinsic = K - S = 10, but with discounting may be slightly less
        price = BlackScholes.put_price(S=90, K=100, T=0.25, r=0.05, sigma=0.2)
        assert price >= 9.5  # Close to intrinsic

    def test_put_price_otm(self):
        price = BlackScholes.put_price(S=110, K=100, T=0.25, r=0.05, sigma=0.2)
        assert 0 < price < 10

    def test_put_call_parity(self):
        S, K, T, r, sigma = 100, 100, 0.25, 0.05, 0.2
        call = BlackScholes.call_price(S, K, T, r, sigma)
        put = BlackScholes.put_price(S, K, T, r, sigma)
        # C - P = S - K*exp(-rT)
        parity = call - put
        expected = S - K * np.exp(-r * T)
        assert parity == pytest.approx(expected, rel=0.01)

    def test_expired_call(self):
        price = BlackScholes.call_price(S=110, K=100, T=0, r=0.05, sigma=0.2)
        assert price == 10  # Just intrinsic

    def test_expired_put(self):
        price = BlackScholes.put_price(S=90, K=100, T=0, r=0.05, sigma=0.2)
        assert price == 10

    def test_delta_call_itm(self):
        delta = BlackScholes.delta(OptionType.CALL, S=110, K=100, T=0.25, r=0.05, sigma=0.2)
        assert 0.5 < delta < 1.0

    def test_delta_call_otm(self):
        delta = BlackScholes.delta(OptionType.CALL, S=90, K=100, T=0.25, r=0.05, sigma=0.2)
        assert 0 < delta < 0.5

    def test_delta_put_itm(self):
        delta = BlackScholes.delta(OptionType.PUT, S=90, K=100, T=0.25, r=0.05, sigma=0.2)
        assert -1.0 < delta < -0.5

    def test_delta_put_otm(self):
        delta = BlackScholes.delta(OptionType.PUT, S=110, K=100, T=0.25, r=0.05, sigma=0.2)
        assert -0.5 < delta < 0

    def test_gamma_positive(self):
        gamma = BlackScholes.gamma(S=100, K=100, T=0.25, r=0.05, sigma=0.2)
        assert gamma > 0

    def test_gamma_highest_atm(self):
        gamma_atm = BlackScholes.gamma(S=100, K=100, T=0.25, r=0.05, sigma=0.2)
        gamma_otm = BlackScholes.gamma(S=90, K=100, T=0.25, r=0.05, sigma=0.2)
        assert gamma_atm > gamma_otm

    def test_theta_call_negative(self):
        theta = BlackScholes.theta(OptionType.CALL, S=100, K=100, T=0.25, r=0.05, sigma=0.2)
        assert theta < 0

    def test_theta_put_negative(self):
        theta = BlackScholes.theta(OptionType.PUT, S=100, K=100, T=0.25, r=0.05, sigma=0.2)
        assert theta < 0

    def test_vega_positive(self):
        vega = BlackScholes.vega(S=100, K=100, T=0.25, r=0.05, sigma=0.2)
        assert vega > 0

    def test_rho_call_positive(self):
        rho = BlackScholes.rho(OptionType.CALL, S=100, K=100, T=0.25, r=0.05, sigma=0.2)
        assert rho > 0

    def test_rho_put_negative(self):
        rho = BlackScholes.rho(OptionType.PUT, S=100, K=100, T=0.25, r=0.05, sigma=0.2)
        assert rho < 0

    def test_greeks_returns_all(self):
        greeks = BlackScholes.greeks(OptionType.CALL, S=100, K=100, T=0.25, r=0.05, sigma=0.2)
        assert isinstance(greeks, OptionGreeks)
        assert greeks.delta > 0
        assert greeks.gamma > 0
        assert greeks.theta < 0
        assert greeks.vega > 0


class TestImpliedVolatility:
    """Tests for Implied Volatility calculation"""

    def test_solve_call(self):
        # First calculate a known price
        S, K, T, r, sigma = 100, 100, 0.25, 0.05, 0.25
        price = BlackScholes.call_price(S, K, T, r, sigma)

        # Then solve for IV
        iv = ImpliedVolatility.solve(OptionType.CALL, price, S, K, T, r)
        assert iv is not None
        assert iv == pytest.approx(sigma, rel=0.01)

    def test_solve_put(self):
        S, K, T, r, sigma = 100, 100, 0.25, 0.05, 0.30
        price = BlackScholes.put_price(S, K, T, r, sigma)

        iv = ImpliedVolatility.solve(OptionType.PUT, price, S, K, T, r)
        assert iv is not None
        assert iv == pytest.approx(sigma, rel=0.01)

    def test_solve_expired(self):
        iv = ImpliedVolatility.solve(OptionType.CALL, 10, 100, 100, 0, 0.05)
        assert iv is None

    def test_solve_negative_price(self):
        iv = ImpliedVolatility.solve(OptionType.CALL, -1, 100, 100, 0.25, 0.05)
        assert iv is None

    def test_solve_below_intrinsic(self):
        # Price below intrinsic should return None
        iv = ImpliedVolatility.solve(OptionType.CALL, 5, 110, 100, 0.25, 0.05)
        assert iv is None

    def test_newton_raphson(self):
        S, K, T, r, sigma = 100, 100, 0.25, 0.05, 0.25
        price = BlackScholes.call_price(S, K, T, r, sigma)

        iv = ImpliedVolatility.newton_raphson(OptionType.CALL, price, S, K, T, r)
        assert iv is not None
        assert iv == pytest.approx(sigma, rel=0.05)


class TestOptionPayoff:
    """Tests for option payoff calculations"""

    @pytest.fixture
    def price_range(self):
        return list(range(80, 121))

    def test_long_call_payoff(self, price_range):
        payoffs = OptionPayoff.single_option(
            OptionType.CALL, strike=100, premium=5,
            underlying_prices=price_range, is_long=True
        )

        # At 80: max(0, 80-100) - 5 = -5
        assert payoffs[0] == -5

        # At 100: max(0, 100-100) - 5 = -5
        assert payoffs[20] == -5

        # At 120: max(0, 120-100) - 5 = 15
        assert payoffs[40] == 15

    def test_short_call_payoff(self, price_range):
        payoffs = OptionPayoff.single_option(
            OptionType.CALL, strike=100, premium=5,
            underlying_prices=price_range, is_long=False
        )

        # At 80: -(max(0, 80-100) - 5) = 5
        assert payoffs[0] == 5

        # At 120: -(max(0, 120-100) - 5) = -15
        assert payoffs[40] == -15

    def test_long_put_payoff(self, price_range):
        payoffs = OptionPayoff.single_option(
            OptionType.PUT, strike=100, premium=5,
            underlying_prices=price_range, is_long=True
        )

        # At 80: max(0, 100-80) - 5 = 15
        assert payoffs[0] == 15

        # At 120: max(0, 100-120) - 5 = -5
        assert payoffs[40] == -5

    def test_vertical_spread(self, price_range):
        payoffs = OptionPayoff.vertical_spread(
            OptionType.CALL,
            long_strike=100, short_strike=110,
            long_premium=5, short_premium=2,
            underlying_prices=price_range
        )

        # Max loss at low prices: premium paid
        assert payoffs[0] == -3  # -5 + 2

        # Max profit at high prices: spread width - premium
        assert payoffs[40] == 7  # 10 - 3

    def test_straddle(self, price_range):
        payoffs = OptionPayoff.straddle(
            strike=100, call_premium=5, put_premium=5,
            underlying_prices=price_range, is_long=True
        )

        # Max loss at strike
        assert payoffs[20] == -10

        # Profit at 80: (100-80) - 10 = 10
        assert payoffs[0] == 10

        # Profit at 120: (120-100) - 10 = 10
        assert payoffs[40] == 10

    def test_iron_condor(self, price_range):
        payoffs = OptionPayoff.iron_condor(
            put_long_strike=85, put_short_strike=90,
            call_short_strike=110, call_long_strike=115,
            put_long_premium=1, put_short_premium=2,
            call_short_premium=2, call_long_premium=1,
            underlying_prices=price_range
        )

        # Max profit in middle: net credit
        assert payoffs[20] > 0

        # Max loss at wings
        assert payoffs[0] < 0
        assert payoffs[40] < 0


class TestOptionStrategy:
    """Tests for option strategy analysis"""

    @pytest.fixture
    def sample_payoffs(self):
        return [-5, -5, -5, -3, -1, 2, 5, 10, 15]

    @pytest.fixture
    def sample_prices(self):
        return [90, 92, 94, 96, 98, 100, 102, 104, 106]

    def test_max_profit(self, sample_payoffs):
        assert OptionStrategy.max_profit(sample_payoffs) == 15

    def test_max_loss(self, sample_payoffs):
        assert OptionStrategy.max_loss(sample_payoffs) == -5

    def test_breakeven_prices(self, sample_payoffs, sample_prices):
        breakevens = OptionStrategy.breakeven_prices(sample_payoffs, sample_prices)
        assert len(breakevens) == 1
        # Cross from -1 to 2 between prices 98 and 100
        assert 98 < breakevens[0] < 100

    def test_risk_reward_ratio(self, sample_payoffs):
        ratio = OptionStrategy.risk_reward_ratio(sample_payoffs)
        assert ratio == pytest.approx(5 / 15)

    def test_probability_of_profit(self, sample_payoffs, sample_prices):
        pop = OptionStrategy.probability_of_profit(
            sample_payoffs, sample_prices,
            current_price=100, volatility=0.2, days_to_expiry=30
        )
        assert 0 <= pop <= 1


class TestOptionsAnalyzer:
    """Tests for comprehensive OptionsAnalyzer"""

    @pytest.fixture
    def analyzer(self):
        return OptionsAnalyzer(risk_free_rate=0.05)

    @pytest.fixture
    def sample_contract(self):
        return OptionContract(
            symbol="SPY240119C500",
            option_type=OptionType.CALL,
            strike=500.0,
            expiry=datetime.now() + timedelta(days=30),
            underlying_price=505.0,
            bid=10.0,
            ask=10.50,
            last=10.25,
            volume=5000,
            open_interest=20000,
            implied_volatility=0.18
        )

    def test_init(self, analyzer):
        assert analyzer.risk_free_rate == 0.05

    def test_price_option(self, analyzer, sample_contract):
        price, greeks = analyzer.price_option(sample_contract)
        assert price > 0
        assert greeks.delta > 0

    def test_calculate_iv(self, analyzer, sample_contract):
        iv = analyzer.calculate_iv(sample_contract)
        # May or may not solve depending on exact values
        assert iv is None or iv > 0

    def test_analyze_strategy(self, analyzer):
        payoffs = [-5, -5, -5, 0, 5, 10, 15]
        prices = [90, 95, 100, 105, 110, 115, 120]

        analysis = analyzer.analyze_strategy(
            payoffs, prices,
            current_price=100, volatility=0.2, days_to_expiry=30
        )

        assert "max_profit" in analysis
        assert "max_loss" in analysis
        assert "breakevens" in analysis
        assert "prob_profit" in analysis

    def test_expected_move(self, analyzer):
        lower, upper = analyzer.expected_move(
            price=100, volatility=0.2, days=30
        )
        assert lower < 100 < upper
        assert upper - lower > 0

    def test_iv_percentile(self, analyzer):
        historical = [0.15, 0.18, 0.20, 0.22, 0.25, 0.30]
        pct = analyzer.iv_percentile(0.22, historical)
        assert pct == pytest.approx(66.67, abs=1)

    def test_iv_percentile_empty(self, analyzer):
        assert analyzer.iv_percentile(0.2, []) == 50.0

    def test_skew_analysis(self, analyzer):
        skew = analyzer.skew_analysis(
            otm_put_iv=0.25,
            atm_iv=0.20,
            otm_call_iv=0.18
        )
        assert skew["put_skew"] == pytest.approx(0.05)
        assert skew["call_skew"] == pytest.approx(-0.02)
        assert skew["skew_direction"] == "put_heavy"

    def test_term_structure_contango(self, analyzer):
        ivs = {
            datetime.now() + timedelta(days=30): 0.20,
            datetime.now() + timedelta(days=60): 0.22,
            datetime.now() + timedelta(days=90): 0.24,
        }
        result = analyzer.term_structure(ivs)
        assert result["structure"] == "contango"

    def test_term_structure_backwardation(self, analyzer):
        ivs = {
            datetime.now() + timedelta(days=30): 0.30,
            datetime.now() + timedelta(days=60): 0.25,
            datetime.now() + timedelta(days=90): 0.20,
        }
        result = analyzer.term_structure(ivs)
        assert result["structure"] == "backwardation"


class TestOptionsIntegration:
    """Integration tests for options analysis"""

    def test_full_analysis_workflow(self):
        analyzer = OptionsAnalyzer()

        # Create contract
        contract = OptionContract(
            symbol="AAPL240119C180",
            option_type=OptionType.CALL,
            strike=180.0,
            expiry=datetime.now() + timedelta(days=45),
            underlying_price=175.0,
            bid=3.50,
            ask=3.70,
            last=3.60,
            volume=2000,
            open_interest=10000,
            implied_volatility=0.28
        )

        # Price and get Greeks
        price, greeks = analyzer.price_option(contract)
        assert price > 0
        assert -1 < greeks.delta < 1

        # Analyze payoff
        prices = list(range(160, 201, 5))
        payoffs = OptionPayoff.single_option(
            OptionType.CALL, 180, contract.mid, prices, True
        )

        analysis = analyzer.analyze_strategy(
            payoffs, prices, 175, 0.28, 45
        )

        assert analysis["max_loss"] == pytest.approx(-contract.mid)
        assert analysis["prob_profit"] > 0


class TestOptionsEdgeCases:
    """Edge case tests"""

    def test_zero_volatility(self):
        # Should handle gracefully
        price = BlackScholes.call_price(S=100, K=100, T=0.25, r=0.05, sigma=0)
        assert price >= 0

    def test_very_high_volatility(self):
        price = BlackScholes.call_price(S=100, K=100, T=0.25, r=0.05, sigma=5.0)
        assert price > 0

    def test_deep_itm_call(self):
        price = BlackScholes.call_price(S=200, K=100, T=0.25, r=0.05, sigma=0.2)
        assert price >= 100  # At least intrinsic

    def test_deep_otm_call(self):
        price = BlackScholes.call_price(S=50, K=100, T=0.25, r=0.05, sigma=0.2)
        assert price > 0  # Still has time value
        assert price < 1  # Very small

    def test_long_dated_option(self):
        price = BlackScholes.call_price(S=100, K=100, T=5.0, r=0.05, sigma=0.2)
        assert price > BlackScholes.call_price(S=100, K=100, T=0.25, r=0.05, sigma=0.2)

    def test_zero_rate(self):
        price = BlackScholes.call_price(S=100, K=100, T=0.25, r=0, sigma=0.2)
        assert price > 0

    def test_negative_rate(self):
        # Should still work
        price = BlackScholes.call_price(S=100, K=100, T=0.25, r=-0.01, sigma=0.2)
        assert price > 0
